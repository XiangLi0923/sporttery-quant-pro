"""
Full 5-Endpoint Official Sporttery Pre-Match Enrichment & Cold-Boot Seed Hydration.

Collects and caches all public pre-match dimensions for active fixtures:
  1. getMatchCalculatorV1  (5-pool live odds, single/allup flags)
  2. getFixedBonusV1       (5-pool opening -> current tick-by-tick oddsHistory)
  3. getMatchFeatureV1     (recent-10 attack/defense goalAvg/lossGoalAvg, overall/home-away/H2H form)
  4. getMatchTablesV1      (official league table standings, ranking, points, played, W/D/L)
  5. getInjurySuspensionV1 (official home & away injury / suspension player roster)

Also manages compact numerical bootstrap seeds (`study-20261225/bootstrap-5y.gz` and
`study-20261225/bootstrap-live.json.gz`) so ephemeral cloud containers (Render Free) hydrate
all 21,651+ 5-year historical matches and the latest enriched pre-match snapshot in < 0.5s on cold boot.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timedelta
import gzip
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import history_db as hdb
from .form_records import form_records
from .injury_impact import injury_impact
from .sporttery_client import BASE_URL, SportteryClient
from research.collect import ROOT, STUDY, TZ, now

SEED_5Y = STUDY / "bootstrap-5y.gz"
SEED_LIVE = STUDY / "bootstrap-live.json.gz"
DETAIL_TTL_SEC = 1500  # 25 minutes refresh cycle for per-match feature/tables/injuries/bonus


def ensure_detail_table(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS match_details (
            mid INTEGER PRIMARY KEY,
            updated_at TEXT NOT NULL,
            payload TEXT NOT NULL
        )
        """
    )


def _clean_injury_side(block: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(block, dict):
        return []
    team_name = str(block.get("teamShortName") or "")
    out: List[Dict[str, Any]] = []
    for p in block.get("injuriesAndSuspensionsList") or []:
        if not isinstance(p, dict):
            continue
        kind = "+".join(label for key, label in (("injuryFlag", "伤停"), ("suspensionFlag", "停赛"))
                        if str(p.get(key)) == "1")
        if not kind:
            continue
        out.append(
            {
                "team": team_name,
                "name": str(p.get("personName") or "").strip(),
                "no": str(p.get("uniformNo") or "").strip(),
                "pos": str(p.get("playerPositionDesc") or p.get("playerPositionCode") or "").strip(),
                "apps": int(p.get("appearanceCnt") or 0),
                "starts": int(p.get("startedMatchCnt") or 0),
                "kind": kind,
            }
        )
    return out


def fetch_one_match_detail(client: SportteryClient, mid: int) -> Dict[str, Any]:
    bonus = client.fetch_fixed_bonus(mid, force_refresh=True)
    feature = client.fetch_match_feature(mid, force_refresh=True)
    tables = client.fetch_match_tables(mid, force_refresh=True)
    inj_raw: Dict[str, Any] = {}
    try:
        inj_raw = client._get_json("getInjurySuspensionV1.qry", {"sportteryMatchId": str(mid)}, timeout=8)
    except Exception:
        inj_raw = {}

    oh = (bonus.get("oddsHistory") or {}) if isinstance(bonus, dict) else {}
    slim_oh = {
        k: (oh.get(k) or [])
        for k in ("hadList", "hhadList", "ttgList", "crsList", "hafuList")
        if oh.get(k)
    }
    slim_feat = {}
    if isinstance(feature, dict):
        for k in ("goalAvg", "lossGoalAvg", "last", "eachHomeAway", "sameHomeAway", "eachSameHomeAway"):
            if isinstance(feature.get(k), dict):
                slim_feat[k] = feature[k]

    slim_tables = []
    if isinstance(tables, dict):
        for row in tables.get("tables") or []:
            if isinstance(row, dict):
                slim_tables.append(
                    {
                        k: row.get(k)
                        for k in (
                            "sportteryTeamId",
                            "teamShortName",
                            "ranking",
                            "points",
                            "totalLegCnt",
                            "winGoalMatchCnt",
                            "drawMatchCnt",
                            "lossGoalMatchCnt",
                            "winProbability",
                            "phaseName",
                            "groupName",
                        )
                    }
                )

    injuries = {
        "available": all(isinstance(inj_raw.get(s), dict) for s in ("home", "away")),
        "home": _clean_injury_side(inj_raw.get("home")),
        "away": _clean_injury_side(inj_raw.get("away")),
    }
    return {
        "mid": int(mid),
        "odds_history": slim_oh,
        "feature": slim_feat,
        "tables": {"tables": slim_tables} if slim_tables else {},
        "injuries": injuries,
    }


def load_or_fetch_details(
    db: sqlite3.Connection,
    client: Any,
    mids: List[int],
    allow_network: bool = True,
) -> Dict[int, Dict[str, Any]]:
    """Load cached match details from SQLite and fetch missing/stale ones when running live."""
    ensure_detail_table(db)
    if not mids:
        return {}
    placeholders = ",".join("?" * len(mids))
    rows = db.execute(
        f"SELECT mid, updated_at, payload FROM match_details WHERE mid IN ({placeholders})",
        tuple(mids),
    ).fetchall()

    now_dt = datetime.now(TZ)
    result: Dict[int, Dict[str, Any]] = {}
    to_fetch: List[int] = []

    cached_map = {int(mid): (upd, payload) for mid, upd, payload in rows}
    for mid in mids:
        entry = cached_map.get(int(mid))
        if entry:
            upd_str, payload_str = entry
            try:
                parsed = json.loads(payload_str)
                parsed.setdefault("observed_at", upd_str)
                result[int(mid)] = parsed
                upd_dt = datetime.fromisoformat(parsed["observed_at"])
                if (now_dt - upd_dt).total_seconds() > DETAIL_TTL_SEC:
                    to_fetch.append(int(mid))
                continue
            except Exception:
                pass
        to_fetch.append(int(mid))

    # Only hit live network when `client` is a real SportteryClient instance (never during Mock unit tests!)
    if allow_network and to_fetch and isinstance(client, SportteryClient):
        fetched: List[Tuple[int, Dict[str, Any]]] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {ex.submit(fetch_one_match_detail, client, mid): mid for mid in to_fetch}
            for fut in as_completed(futs):
                mid = futs[fut]
                try:
                    det = fut.result()
                    if det.get("feature") or det.get("odds_history") or det.get("tables"):
                        fetched.append((mid, det))
                except Exception:
                    continue
        stamp_str = now()
        for mid, det in fetched:
            det["observed_at"] = stamp_str
            result[mid] = det
            db.execute(
                "INSERT OR REPLACE INTO match_details(mid, updated_at, payload) VALUES (?, ?, ?)",
                (mid, stamp_str, json.dumps(det, ensure_ascii=False, separators=(",", ":"))),
            )
            # Also sync official injury items into evidence table if not already present
            for side in ("home", "away"):
                for p in (det.get("injuries") or {}).get(side) or []:
                    claim = f"{p['team']} {p['name']} {p['kind']}".strip()
                    pos_info = f"（{p['no'] + '号 ' if p['no'] else ''}{p['pos']}，出场{p['apps']}/首发{p['starts']}）" if (p["pos"] or p["apps"]) else ""
                    url = f"{BASE_URL}/getInjurySuspensionV1.qry?sportteryMatchId={mid}"
                    ev_item = {
                        "kind": "事实",
                        "origin": "中国竞彩网",
                        "type": p["kind"],
                        "claim": claim,
                        "grade": "A",
                        "url": url,
                        "published": "",
                        "observed": stamp_str,
                        "summary": f"{claim}{pos_info}，原始记录仅供核对，折损按当期去重名单计算。",
                        "stance": "确认",
                    }
                    db.execute(
                        "INSERT OR IGNORE INTO evidence(mid, body) VALUES (?, ?)",
                        (mid, json.dumps(ev_item, ensure_ascii=False)),
                    )

    return result


def store_relayed_details(db: sqlite3.Connection, details_map: Dict[str, Any], at_iso: str) -> None:
    """Persist sanitized match details received via relay or cold-boot seed."""
    if not isinstance(details_map, dict):
        return
    ensure_detail_table(db)
    for k, det in details_map.items():
        try:
            mid = int(k)
        except (ValueError, TypeError):
            continue
        if not isinstance(det, dict):
            continue
        clean_det = {
            "mid": mid,
            "observed_at": det.get("observed_at") or at_iso,
            "odds_history": det.get("odds_history") or {},
            "feature": det.get("feature") or {},
            "tables": det.get("tables") or {},
            "injuries": det.get("injuries") or {"home": [], "away": []},
        }
        db.execute(
            "INSERT OR REPLACE INTO match_details(mid, updated_at, payload) VALUES (?, ?, ?)",
            (mid, at_iso, json.dumps(clean_det, ensure_ascii=False, separators=(",", ":"))),
        )
        for side in ("home", "away"):
            for p in clean_det["injuries"].get(side) or []:
                if not isinstance(p, dict) or not p.get("name"):
                    continue
                claim = f"{p.get('team','')} {p['name']} {p.get('kind','伤停')}".strip()
                pos_info = (
                    f"（{p.get('no','') + '号 ' if p.get('no') else ''}{p.get('pos','')}，出场{p.get('apps',0)}/首发{p.get('starts',0)}）"
                    if (p.get("pos") or p.get("apps"))
                    else ""
                )
                url = f"{BASE_URL}/getInjurySuspensionV1.qry?sportteryMatchId={mid}"
                ev_item = {
                    "kind": "事实",
                    "origin": "中国竞彩网",
                    "type": p.get("kind") if p.get("kind") in ("伤停", "停赛", "伤停+停赛") else "伤停",
                    "claim": claim,
                    "grade": "A",
                    "url": url,
                    "published": "",
                    "observed": at_iso,
                    "summary": f"{claim}{pos_info}，原始记录仅供核对，折损按当期去重名单计算。",
                    "stance": "确认",
                }
                db.execute(
                    "INSERT OR IGNORE INTO evidence(mid, body) VALUES (?, ?)",
                    (mid, json.dumps(ev_item, ensure_ascii=False)),
                )


def build_fundamentals_view(
    m: Dict[str, Any], detail: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """Build clean frontend-ready summary of standings, recent-10 goals/form, H2H, odds drift & injuries."""
    det = detail or {}
    feat = det.get("feature") or {}
    tabs = (det.get("tables") or {}).get("tables") or []

    hid = m.get("home_team_id")
    aid = m.get("away_team_id")

    def _team_standing(tid: Any, tname: str) -> Optional[Dict[str, Any]]:
        for row in tabs:
            if (tid and str(row.get("sportteryTeamId")) == str(tid)) or (tname and row.get("teamShortName") == tname):
                played = int(row.get("totalLegCnt") or 0)
                pts = row.get("points")
                pts_f = float(pts) if pts not in (None, "", "-") else None
                rk = row.get("ranking")
                return {
                    "rank": int(rk) if str(rk or "").isdigit() else None,
                    "points": int(float(pts)) if pts_f is not None else None,
                    "played": played,
                    "w": int(row.get("winGoalMatchCnt") or 0),
                    "d": int(row.get("drawMatchCnt") or 0),
                    "l": int(row.get("lossGoalMatchCnt") or 0),
                    "win_rate": str(row.get("winProbability") or ""),
                    "ppg": round(pts_f / played, 2) if (pts_f is not None and played > 0) else None,
                }
        return None

    h_st = _team_standing(hid, m.get("home_team") or "")
    a_st = _team_standing(aid, m.get("away_team") or "")
    if h_st and h_st["rank"] and not m.get("home_rank"):
        m["home_rank"] = h_st["rank"]
    if a_st and a_st["rank"] and not m.get("away_rank"):
        m["away_rank"] = a_st["rank"]

    g_avg = feat.get("goalAvg") or {}
    l_avg = feat.get("lossGoalAvg") or {}

    records = form_records(feat)

    def _fmt_block(blk: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not blk.get("totalLegCnt"):
            return None
        n = int(blk["totalLegCnt"])
        # Do not invent zero losses or award radar points for a partial row.
        def wdl(side):
            values = [str(blk.get(side + key)) for key in
                      ("WinGoalMatchCnt", "DrawMatchCnt", "LossGoalMatchCnt")]
            if not all(v.isdecimal() for v in values):
                return None
            counts = tuple(map(int, values))
            return counts if sum(counts) == n else None

        home, away = wdl("home"), wdl("away")
        if home is None or away is None:
            return None
        return {
            "n": n,
            "home_unbeaten": (home[0] + home[1]) / n,
            "home_wdl": "{}胜{}平{}负".format(*home),
            "away_wdl": "{}胜{}平{}负".format(*away),
            "home_ratio": str(blk.get("homeScoreRatio") or ""),
            "away_ratio": str(blk.get("awayScoreRatio") or ""),
        }

    fb = (m.get("analysis") or {}).get("formula_breakdown") or {}
    move = fb.get("odds_movement") or {}
    oh_had = (det.get("odds_history") or {}).get("hadList") or []
    open_had = current_had = None
    if oh_had:
        try:
            open_had = [float(oh_had[0]["h"]), float(oh_had[0]["d"]), float(oh_had[0]["a"])]
            current_had = [float(oh_had[-1]["h"]), float(oh_had[-1]["d"]), float(oh_had[-1]["a"])]
        except Exception:
            pass

    return {
        "has_standings": bool(h_st or a_st),
        "standings": {"home": h_st, "away": a_st},
        "goals_10": {
            "available": bool(g_avg and l_avg),
            "home_gf": g_avg.get("homeGoalAvgCnt"),
            "home_ga": l_avg.get("homeLossGoalAvgCnt"),
            "away_gf": g_avg.get("awayGoalAvgCnt"),
            "away_ga": l_avg.get("awayLossGoalAvgCnt"),
        },
        "records": {
            "last10": _fmt_block(records["overall"]),
            "venue10": _fmt_block(records["venue"]),
            "h2h": _fmt_block(records["venue_meetings"]),
        },
        "odds_track": {
            "ticks": len(oh_had),
            "open_had": open_had,
            "current_had": current_had,
            "has_move": bool(move.get("has_move")),
            "changes": int(move.get("changes") or max(0, len(oh_had) - 1)),
            "delta_prob": move.get("delta_prob"),
        },
        "injuries": injury_impact(det, {"home": h_st, "away": a_st}),
        "observed_at": det.get("observed_at"),
    }


def export_seed_files(client: Optional[SportteryClient] = None) -> Dict[str, Any]:
    """Generate compact cold-boot seeds for 5Y history and full enriched live calendar."""
    from . import observatory as obs, relay

    c = client or SportteryClient()
    SEED_5Y.parent.mkdir(parents=True, exist_ok=True)
    digest, blob_5y = relay.export_history(hdb.HISTORY_DB)
    SEED_5Y.write_bytes(blob_5y)

    with obs.LOCK, closing(obs.connect()) as db, db:
        at, val, status = obs.fetch(db, c, True)
        if status == "离线":
            raise RuntimeError("Cannot export live seed while Sporttery calendar is offline")
        cal = relay.calendar(val)
        mids = [int(m["matchId"]) for m in obs.listed(cal)]
        details = load_or_fetch_details(db, c, mids, allow_network=True)

    live_payload = {
        "at": at,
        "value": cal,
        "details": {str(k): v for k, v in details.items()},
    }
    raw_live = json.dumps(live_payload, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    SEED_LIVE.write_bytes(gzip.compress(raw_live, compresslevel=6, mtime=0))
    return {
        "seed_5y_kb": round(len(blob_5y) / 1024, 1),
        "seed_5y_digest": digest[:16],
        "seed_live_kb": round(SEED_LIVE.stat().st_size / 1024, 1),
        "matches": len(mids),
        "enriched": len(details),
        "captured_at": at,
    }


def hydrate_seed_if_empty() -> Dict[str, Any]:
    """
    Hydrate 5-year history and live pre-match snapshot from bundled seeds on cold boot
    whenever the container starts with empty ephemeral SQLite databases.
    """
    from . import observatory as obs, relay
    import hashlib

    status = {"hydrated_5y": False, "hydrated_live": False}
    seed_digest = None
    try:
        if SEED_5Y.is_file():
            seed_bytes = SEED_5Y.read_bytes()
            seed_digest = hashlib.sha256(seed_bytes).hexdigest()
            if hdb.get_archive_summary().get("completed_with_had", 0) < 5000:
                relay.install_history(seed_bytes)
                status["hydrated_5y"] = True
    except Exception:
        pass

    try:
        with obs.LOCK, closing(obs.connect()) as db, db:
            if seed_digest:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS sync_watermark(kind TEXT PRIMARY KEY,seq INTEGER,at TEXT,digest TEXT)"
                )
                db.execute(
                    "INSERT OR IGNORE INTO sync_watermark VALUES('history', 0, ?, ?)",
                    (now(), seed_digest),
                )
            if SEED_LIVE.is_file():
                has_feed = db.execute("SELECT 1 FROM feeds LIMIT 1").fetchone()
                if not has_feed:
                    doc = json.loads(gzip.decompress(SEED_LIVE.read_bytes()).decode("utf8"))
                    at = doc["at"]
                    val = relay.calendar(doc["value"])
                    db.execute(
                        "INSERT INTO feeds(at, body) VALUES (?, ?)",
                        (at, json.dumps(val, ensure_ascii=False, separators=(",", ":"))),
                    )
                    store_relayed_details(db, doc.get("details") or {}, at)
                    status["hydrated_live"] = True
    except Exception:
        pass

    return status


if __name__ == "__main__":
    info = export_seed_files()
    print("Exported complete bootstrap seeds:", json.dumps(info, ensure_ascii=False))
