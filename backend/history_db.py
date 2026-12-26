"""
5-Year Official Sporttery Football Historical Database & Same-Odds / Causal Strength Engine.
Persists 5 years of Sporttery football match results & official HAD fixed-bonus odds in SQLite
(`data/history_5y.sqlite3`), supports resumable chunk sync and automatic incremental updates,
and guarantees strict chronological causality (only matches strictly prior to cutoff date).
"""
import json
import math
import os
import re
import sqlite3
import threading
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .quant_engine import build_dc_score_matrix, matrix_to_had, power_devig
from .sporttery_client import BASE_URL, SportteryClient

TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]
HISTORY_DB = Path(os.environ.get("SQ_DATA_DIR") or (ROOT / "data")) / "history_5y.sqlite3"
DB_LOCK = threading.RLock()

SCORE_RE = re.compile(r"^(\d+):(\d+)$")


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def connect_history(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = Path(db_path or HISTORY_DB)
    target.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(target, timeout=20)
    cx.row_factory = sqlite3.Row
    cx.executescript(
        """
        CREATE TABLE IF NOT EXISTS matches_5y (
            match_id INTEGER PRIMARY KEY,
            match_date TEXT NOT NULL,
            sale_date TEXT NOT NULL,
            match_num TEXT,
            league_id INTEGER,
            league_name TEXT,
            home_team_id INTEGER,
            home_team TEXT,
            away_team_id INTEGER,
            away_team TEXT,
            had_h REAL,
            had_d REAL,
            had_a REAL,
            mkt_h REAL,
            mkt_d REAL,
            mkt_a REAL,
            return_rate REAL,
            goal_line INTEGER DEFAULT 0,
            single INTEGER DEFAULT 0,
            ht_home INTEGER,
            ht_away INTEGER,
            ft_home INTEGER,
            ft_away INTEGER,
            outcome INTEGER,
            total_goals INTEGER,
            pool_status TEXT,
            result_status TEXT,
            captured_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_m5y_match_date ON matches_5y(match_date);
        CREATE INDEX IF NOT EXISTS idx_m5y_sale_date ON matches_5y(sale_date);
        CREATE INDEX IF NOT EXISTS idx_m5y_league_date ON matches_5y(league_id, match_date);

        CREATE TABLE IF NOT EXISTS sync_chunks (
            chunk_key TEXT PRIMARY KEY,
            begin_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            total_rows INTEGER NOT NULL,
            synced_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS odds_movements (
            match_id INTEGER PRIMARY KEY,
            open_h REAL,
            open_d REAL,
            open_a REAL,
            close_h REAL,
            close_d REAL,
            close_a REAL,
            changes INTEGER DEFAULT 0,
            source TEXT
        );
        """
    )
    return cx


def _infer_sale_date(match_date_str: str, match_num: Any) -> str:
    try:
        d = date.fromisoformat(match_date_str)
        s = str(match_num or "")
        if s and s[0].isdigit():
            w = int(s[0])
            if 1 <= w <= 7:
                return str(d - timedelta(days=(d.isoweekday() - w) % 7))
    except Exception:
        pass
    return match_date_str


def _parse_pos_odds(v: Any) -> Optional[float]:
    try:
        if v in (None, "", "-"):
            return None
        f = float(v)
        return f if 1.0 < f < 1000.0 and math.isfinite(f) else None
    except Exception:
        return None


def _parse_int(v: Any, default: int = 0) -> int:
    try:
        if v in (None, "", "-"):
            return default
        return int(float(str(v).strip()))
    except Exception:
        return default


def parse_result_row(r: Dict[str, Any], captured_at: Optional[str] = None) -> Optional[Tuple]:
    mid = r.get("matchId")
    mdate = str(r.get("matchDate") or "").strip()
    if not mid or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", mdate):
        return None
    mid = int(mid)
    sdate = _infer_sale_date(mdate, r.get("matchNum"))
    h = _parse_pos_odds(r.get("h"))
    d = _parse_pos_odds(r.get("d"))
    a = _parse_pos_odds(r.get("a"))

    mkt_h = mkt_d = mkt_a = rr = None
    if h and d and a:
        probs, rr_val = power_devig({"H": h, "D": d, "A": a})
        if probs:
            mkt_h, mkt_d, mkt_a = round(probs["H"], 6), round(probs["D"], 6), round(probs["A"], 6)
            rr = round(rr_val, 6)

    gline = _parse_int(r.get("goalLine"), 0)
    single = 1 if _parse_int(r.get("bettingSingle"), 0) == 1 else 0

    ht_m = SCORE_RE.match(str(r.get("sectionsNo1") or "").strip())
    ht_h, ht_a = (int(ht_m.group(1)), int(ht_m.group(2))) if ht_m else (None, None)

    ft_m = SCORE_RE.match(str(r.get("sectionsNo999") or "").strip())
    pool_status = str(r.get("poolStatus") or "")
    res_status = str(r.get("matchResultStatus") or "")
    ft_h = ft_a = outcome = tot_goals = None
    if ft_m and res_status == "2" and pool_status not in ("Refund", "Cancel"):
        ft_h, ft_a = int(ft_m.group(1)), int(ft_m.group(2))
        outcome = 0 if ft_h > ft_a else (1 if ft_h == ft_a else 2)
        tot_goals = ft_h + ft_a

    return (
        mid,
        mdate,
        sdate,
        str(r.get("matchNumStr") or r.get("matchNum") or ""),
        _parse_int(r.get("leagueId"), 0),
        str(r.get("leagueNameAbbr") or r.get("leagueName") or ""),
        _parse_int(r.get("homeTeamId"), 0),
        str(r.get("homeTeam") or r.get("allHomeTeam") or ""),
        _parse_int(r.get("awayTeamId"), 0),
        str(r.get("awayTeam") or r.get("allAwayTeam") or ""),
        h,
        d,
        a,
        mkt_h,
        mkt_d,
        mkt_a,
        rr,
        gline,
        single,
        ht_h,
        ht_a,
        ft_h,
        ft_a,
        outcome,
        tot_goals,
        pool_status,
        res_status,
        captured_at or now_iso(),
    )


UPSERT_SQL = """
INSERT INTO matches_5y VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(match_id) DO UPDATE SET
    match_date=excluded.match_date,
    sale_date=excluded.sale_date,
    match_num=excluded.match_num,
    league_id=excluded.league_id,
    league_name=excluded.league_name,
    home_team_id=excluded.home_team_id,
    home_team=excluded.home_team,
    away_team_id=excluded.away_team_id,
    away_team=excluded.away_team,
    had_h=COALESCE(excluded.had_h, matches_5y.had_h),
    had_d=COALESCE(excluded.had_d, matches_5y.had_d),
    had_a=COALESCE(excluded.had_a, matches_5y.had_a),
    mkt_h=COALESCE(excluded.mkt_h, matches_5y.mkt_h),
    mkt_d=COALESCE(excluded.mkt_d, matches_5y.mkt_d),
    mkt_a=COALESCE(excluded.mkt_a, matches_5y.mkt_a),
    return_rate=COALESCE(excluded.return_rate, matches_5y.return_rate),
    goal_line=excluded.goal_line,
    single=excluded.single,
    ht_home=COALESCE(excluded.ht_home, matches_5y.ht_home),
    ht_away=COALESCE(excluded.ht_away, matches_5y.ht_away),
    ft_home=COALESCE(excluded.ft_home, matches_5y.ft_home),
    ft_away=COALESCE(excluded.ft_away, matches_5y.ft_away),
    outcome=COALESCE(excluded.outcome, matches_5y.outcome),
    total_goals=COALESCE(excluded.total_goals, matches_5y.total_goals),
    pool_status=excluded.pool_status,
    result_status=excluded.result_status,
    captured_at=excluded.captured_at
"""


def ingest_local_caches(db_path: Optional[Path] = None) -> Dict[str, int]:
    """Seed from already-downloaded local files before hitting network."""
    raw_dir = ROOT / "study-20261225" / "raw"
    rows_added = 0
    moves_added = 0
    with DB_LOCK, closing(connect_history(db_path)) as cx, cx:
        if raw_dir.exists():
            for p in sorted(list(raw_dir.glob("prior-*.json")) + list(raw_dir.glob("results-*.json"))):
                try:
                    doc = json.loads(p.read_text("utf8"))
                    cap = doc.get("captured") or now_iso()
                    batch = [
                        parsed
                        for item in (doc.get("value", {}).get("matchResult") or [])
                        if (parsed := parse_result_row(item, cap)) is not None
                    ]
                    cx.executemany(UPSERT_SQL, batch)
                    rows_added += len(batch)
                except Exception:
                    continue

            for p in sorted(raw_dir.glob("*.json")):
                if not p.stem.isdigit():
                    continue
                try:
                    doc = json.loads(p.read_text("utf8"))
                    oh = doc.get("value", {}).get("oddsHistory") or {}
                    hl = oh.get("hadList") or []
                    if hl:
                        o0, o1 = hl[0], hl[-1]
                        oh0, od0, oa0 = _parse_pos_odds(o0.get("h")), _parse_pos_odds(o0.get("d")), _parse_pos_odds(o0.get("a"))
                        ch1, cd1, ca1 = _parse_pos_odds(o1.get("h")), _parse_pos_odds(o1.get("d")), _parse_pos_odds(o1.get("a"))
                        if oh0 and od0 and oa0 and ch1 and cd1 and ca1:
                            cx.execute(
                                "INSERT OR REPLACE INTO odds_movements VALUES (?,?,?,?,?,?,?,?,?)",
                                (int(p.stem), oh0, od0, oa0, ch1, cd1, ca1, len(hl) - 1, "study-raw"),
                            )
                            moves_added += 1
                except Exception:
                    continue

        mr_db = ROOT / "match-replay" / "data" / "jingzu.db"
        if mr_db.exists():
            try:
                with sqlite3.connect(f"file:{mr_db}?mode=ro", uri=True) as rcx:
                    for key, payload in rcx.execute(
                        "SELECT cache_key, payload FROM api_cache WHERE cache_key LIKE 'fixed_bonus_%'"
                    ):
                        mid = int(key.split("_")[-1])
                        oh = (json.loads(payload) or {}).get("oddsHistory") or {}
                        hl = oh.get("hadList") or []
                        if hl:
                            o0, o1 = hl[0], hl[-1]
                            oh0, od0, oa0 = _parse_pos_odds(o0.get("h")), _parse_pos_odds(o0.get("d")), _parse_pos_odds(o0.get("a"))
                            ch1, cd1, ca1 = _parse_pos_odds(o1.get("h")), _parse_pos_odds(o1.get("d")), _parse_pos_odds(o1.get("a"))
                            if oh0 and od0 and oa0 and ch1 and cd1 and ca1:
                                cx.execute(
                                    "INSERT OR IGNORE INTO odds_movements VALUES (?,?,?,?,?,?,?,?,?)",
                                    (mid, oh0, od0, oa0, ch1, cd1, ca1, len(hl) - 1, "match-replay"),
                                )
                                moves_added += 1
            except Exception:
                pass

    invalidate_memory_cache()
    return {"seeded_rows": rows_added, "seeded_movements": moves_added}


def fetch_range(
    client: SportteryClient,
    begin: date,
    end: date,
    sleep_sec: float = 0.32,
    db_path: Optional[Path] = None,
    force: bool = False,
) -> int:
    """Fetch a date range of official Sporttery football match results & HAD odds."""
    chunk_key = f"{begin}..{end}"
    with DB_LOCK, closing(connect_history(db_path)) as cx:
        if not force:
            done = cx.execute("SELECT total_rows FROM sync_chunks WHERE chunk_key=?", (chunk_key,)).fetchone()
            if done is not None:
                return int(done["total_rows"])

    page = 1
    collected: List[Tuple] = []
    while True:
        time.sleep(sleep_sec)
        resp = client.session.get(
            f"{BASE_URL}/getUniformMatchResultV1.qry",
            params={
                "matchBeginDate": str(begin),
                "matchEndDate": str(end),
                "leagueId": "",
                "pageSize": "100",
                "pageNo": str(page),
                "isFix": "0",
                "matchPage": "1",
                "pcOrWap": "1",
            },
            timeout=(5, 18),
        )
        resp.raise_for_status()
        doc = resp.json()
        if not doc.get("success"):
            raise RuntimeError(f"Sporttery error on {chunk_key} p{page}: {doc.get('errorMessage')}")
        val = doc.get("value") or {}
        batch = val.get("matchResult") or []
        cap = now_iso()
        for item in batch:
            parsed = parse_result_row(item, cap)
            if parsed is not None:
                collected.append(parsed)
        pages = int(val.get("pages") or 1)
        if page >= pages or not batch:
            break
        page += 1

    with DB_LOCK, closing(connect_history(db_path)) as cx, cx:
        cx.executemany(UPSERT_SQL, collected)
        # Only seal historical chunks whose end_date is strictly before yesterday
        if end <= datetime.now(TZ).date() - timedelta(days=2):
            cx.execute(
                "INSERT OR REPLACE INTO sync_chunks VALUES (?,?,?,?,?)",
                (chunk_key, str(begin), str(end), len(collected), now_iso()),
            )
    invalidate_memory_cache()
    return len(collected)


def sync_five_years(
    client: Optional[SportteryClient] = None,
    years: int = 5,
    chunk_days: int = 60,
    sleep_sec: float = 0.30,
    db_path: Optional[Path] = None,
    progress: bool = True,
) -> Dict[str, Any]:
    """Resumable 5-year official Sporttery football archive builder."""
    c = client or SportteryClient()
    seed = ingest_local_caches(db_path)
    today = datetime.now(TZ).date()
    start = today - timedelta(days=365 * years + 1)
    cursor = start
    chunks = 0
    fetched_rows = 0
    while cursor <= today:
        chunk_end = min(today, cursor + timedelta(days=chunk_days - 1))
        n = fetch_range(c, cursor, chunk_end, sleep_sec=sleep_sec, db_path=db_path, force=False)
        chunks += 1
        fetched_rows += n
        if progress:
            print(f"[{chunks:02d}] {cursor} .. {chunk_end} -> {n} rows", flush=True)
        cursor = chunk_end + timedelta(days=1)

    summary = get_archive_summary(db_path)
    summary.update(seed)
    return summary


def sync_recent_history(client: SportteryClient, days: int = 12, db_path: Optional[Path] = None) -> int:
    """Lightweight incremental refresh for the past N days (used by live server)."""
    today = datetime.now(TZ).date()
    begin = today - timedelta(days=max(2, days))
    return fetch_range(client, begin, today, sleep_sec=0.15, db_path=db_path, force=True)


def get_archive_summary(db_path: Optional[Path] = None) -> Dict[str, Any]:
    target = Path(db_path or HISTORY_DB)
    if not target.exists():
        return {"available": False, "total_matches": 0, "completed_with_had": 0}
    with closing(connect_history(target)) as cx:
        row = cx.execute(
            """
            SELECT
                COUNT(*) AS total_matches,
                SUM(CASE WHEN outcome IS NOT NULL THEN 1 ELSE 0 END) AS completed,
                SUM(CASE WHEN outcome IS NOT NULL AND mkt_h IS NOT NULL THEN 1 ELSE 0 END) AS completed_with_had,
                MIN(match_date) AS min_date,
                MAX(match_date) AS max_date,
                COUNT(DISTINCT league_id) AS leagues
            FROM matches_5y
            """
        ).fetchone()
        moves = cx.execute("SELECT COUNT(*) AS c FROM odds_movements").fetchone()["c"]
    return {
        "available": int(row["completed_with_had"] or 0) > 0,
        "total_matches": int(row["total_matches"] or 0),
        "completed": int(row["completed"] or 0),
        "completed_with_had": int(row["completed_with_had"] or 0),
        "min_date": row["min_date"],
        "max_date": row["max_date"],
        "leagues": int(row["leagues"] or 0),
        "movements": int(moves or 0),
    }


# ==============================================================================
# IN-MEMORY VECTORIZED CORPUS & CAUSAL TEAM STRENGTH CACHE
# ==============================================================================
_CACHE_LOCK = threading.Lock()
_CORPUS_CACHE: Dict[str, Any] = {}


def invalidate_memory_cache() -> None:
    with _CACHE_LOCK:
        _CORPUS_CACHE.clear()


def _wilson_ci(k: int, n: int, z: float = 1.96) -> Optional[List[float]]:
    if n <= 0:
        return None
    p = k / n
    denom = 1.0 + z * z / n
    center = p + z * z / (2.0 * n)
    rad = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)
    return [round(max(0.0, (center - rad) / denom), 4), round(min(1.0, (center + rad) / denom), 4)]


def _load_corpus(db_path: Optional[Path] = None) -> Dict[str, Any]:
    target = Path(db_path or HISTORY_DB)
    key = str(target.resolve())
    mtime = target.stat().st_mtime_ns if target.exists() else -1
    with _CACHE_LOCK:
        cached = _CORPUS_CACHE.get(key)
        if cached and cached["mtime"] == mtime:
            return cached

    if not target.exists():
        empty = {"mtime": -1, "n": 0}
        with _CACHE_LOCK:
            _CORPUS_CACHE[key] = empty
        return empty

    with closing(sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)) as cx:
        cx.row_factory = sqlite3.Row
        rows = cx.execute(
            """
            SELECT match_id, match_date, sale_date, match_num, league_id, league_name,
                   home_team_id, home_team, away_team_id, away_team,
                   had_h, had_d, had_a, mkt_h, mkt_d, mkt_a,
                   goal_line, single, ft_home, ft_away, outcome, total_goals, ht_home, ht_away
            FROM matches_5y
            WHERE outcome IS NOT NULL
            ORDER BY match_date ASC, match_id ASC
            """
        ).fetchall()

    # 1. Build chronological causal Elo + rolling attack/defense snapshots BEFORE each match
    #    and retain the post-archive latest team ratings with dated history checkpoints!
    elo: Dict[int, float] = defaultdict(lambda: 1500.0)
    atk: Dict[int, float] = defaultdict(lambda: 1.35)
    dfn: Dict[int, float] = defaultdict(lambda: 1.35)
    games_played: Dict[int, int] = defaultdict(int)
    # Team checkpoint history: team_id -> list of (match_date, elo, atk, dfn, games)
    team_hist: Dict[int, List[Tuple[str, float, float, float, int]]] = defaultdict(list)
    league_goals: Dict[int, List[Tuple[str, int, int]]] = defaultdict(list)

    had_rows = []
    for r in rows:
        mdate = r["match_date"]
        lid = int(r["league_id"] or 0)
        hid = int(r["home_team_id"] or 0)
        aid = int(r["away_team_id"] or 0)
        fth = int(r["ft_home"])
        fta = int(r["ft_away"])

        # Update Elo & attack/defense AFTER recording pre-match state
        eh, ea = elo[hid], elo[aid]
        exp_h = 1.0 / (1.0 + 10.0 ** ((ea - (eh + 55.0)) / 400.0))
        actual_h = 1.0 if fth > fta else (0.5 if fth == fta else 0.0)
        margin_mult = 1.0 + 0.18 * min(3, abs(fth - fta) - 1) if fth != fta else 1.0
        k_fac = 22.0 * margin_mult
        elo[hid] = eh + k_fac * (actual_h - exp_h)
        elo[aid] = ea + k_fac * ((1.0 - actual_h) - (1.0 - exp_h))

        alpha = 0.12
        atk[hid] = (1.0 - alpha) * atk[hid] + alpha * min(5.0, fth / 1.06)
        dfn[hid] = (1.0 - alpha) * dfn[hid] + alpha * min(5.0, fta * 1.06)
        atk[aid] = (1.0 - alpha) * atk[aid] + alpha * min(5.0, fta * 1.06)
        dfn[aid] = (1.0 - alpha) * dfn[aid] + alpha * min(5.0, fth / 1.06)
        games_played[hid] += 1
        games_played[aid] += 1

        if hid:
            team_hist[hid].append((mdate, elo[hid], atk[hid], dfn[hid], games_played[hid]))
        if aid:
            team_hist[aid].append((mdate, elo[aid], atk[aid], dfn[aid], games_played[aid]))
        if lid:
            league_goals[lid].append((mdate, fth, fta))

        if r["mkt_h"] is not None and r["had_h"] is not None:
            had_rows.append(r)

    n = len(had_rows)
    if n == 0:
        corpus = {"mtime": mtime, "n": 0, "team_hist": dict(team_hist)}
        with _CACHE_LOCK:
            _CORPUS_CACHE[key] = corpus
        return corpus

    dates_arr = np.array([r["match_date"] for r in had_rows], dtype="U10")
    days_epoch = np.array(
        [(date.fromisoformat(r["match_date"]) - date(2020, 1, 1)).days for r in had_rows],
        dtype=np.float64,
    )
    odds_arr = np.array([[r["had_h"], r["had_d"], r["had_a"]] for r in had_rows], dtype=np.float64)
    mkt_arr = np.array([[r["mkt_h"], r["mkt_d"], r["mkt_a"]] for r in had_rows], dtype=np.float64)
    outcome_arr = np.array([r["outcome"] for r in had_rows], dtype=np.int32)
    onehot_arr = np.eye(3, dtype=np.float64)[outcome_arr]
    league_arr = np.array([int(r["league_id"] or 0) for r in had_rows], dtype=np.int64)
    gline_arr = np.array([int(r["goal_line"] or 0) for r in had_rows], dtype=np.int32)
    single_arr = np.array([int(r["single"] or 0) for r in had_rows], dtype=np.int32)
    goals_arr = np.array([int(r["total_goals"] or 0) for r in had_rows], dtype=np.int32)

    corpus = {
        "mtime": mtime,
        "n": n,
        "total_completed": len(rows),
        "min_date": str(dates_arr[0]),
        "max_date": str(dates_arr[-1]),
        "rows": had_rows,
        "dates": dates_arr,
        "days_epoch": days_epoch,
        "odds": odds_arr,
        "mkt": mkt_arr,
        "outcome": outcome_arr,
        "onehot": onehot_arr,
        "league": league_arr,
        "gline": gline_arr,
        "single": single_arr,
        "goals": goals_arr,
        "margin": np.array([r["ft_home"] - r["ft_away"] for r in had_rows]),
        "half": np.array([np.sign(r["ht_home"] - r["ht_away"]) if
                          r["ht_home"] is not None and r["ht_away"] is not None else 9 for r in had_rows]),
        "team_hist": dict(team_hist),
    }
    with _CACHE_LOCK:
        _CORPUS_CACHE[key] = corpus
    return corpus


def lookup_team_state(
    team_hist: Dict[int, List[Tuple[str, float, float, float, int]]],
    team_id: int,
    before_date: str,
) -> Tuple[float, float, float, int]:
    """Strictly causal team state lookup: latest state with match_date < before_date."""
    arr = team_hist.get(int(team_id or 0))
    if not arr:
        return 1500.0, 1.35, 1.35, 0
    # Binary search for rightmost entry with entry_date < before_date
    lo, hi = 0, len(arr) - 1
    idx = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if arr[mid][0] < before_date:
            idx = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if idx < 0:
        return 1500.0, 1.35, 1.35, 0
    _, e, a, d, g = arr[idx]
    return e, a, d, g


def causal_strength_prediction(
    home_team_id: Any,
    away_team_id: Any,
    before_date: str,
    home_adv: float = 1.12,
    rho: float = -0.08,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Predict HAD & expected goals purely from 5-year chronological Sporttery match scores
    strictly prior to `before_date` (Elo + rolling attack/defense Dixon-Coles).
    """
    corpus = _load_corpus(db_path)
    th = corpus.get("team_hist") or {}
    eh, ah, dh, gh = lookup_team_state(th, _parse_int(home_team_id, 0), before_date)
    ea, aa, da, ga = lookup_team_state(th, _parse_int(away_team_id, 0), before_date)
    min_games = min(gh, ga)
    if min_games == 0:
        return {
            "available": False,
            "min_games": 0,
            "home_games": gh,
            "away_games": ga,
            "elo_diff": 0.0,
            "lam_h": 1.42,
            "lam_a": 1.18,
            "probs": {"H": 0.435, "D": 0.265, "A": 0.300},
        }

    elo_diff = (eh + 55.0) - ea
    elo_shift = max(-0.48, min(0.48, elo_diff / 620.0))
    lam_h_raw = 0.52 * ah + 0.48 * da
    lam_a_raw = 0.52 * aa + 0.48 * dh
    lam_h = max(0.30, min(4.2, lam_h_raw * (home_adv ** 0.5) * math.exp(0.55 * elo_shift)))
    lam_a = max(0.28, min(3.9, lam_a_raw / (home_adv ** 0.5) * math.exp(-0.55 * elo_shift)))
    mat = build_dc_score_matrix(lam_h, lam_a, rho=rho)
    had = matrix_to_had(mat)
    # Reliability weight scales smoothly with sample depth of both teams (0..1)
    reliability = min(1.0, min_games / 12.0)
    return {
        "available": min_games >= 3,
        "reliability": round(reliability, 4),
        "min_games": min_games,
        "home_games": gh,
        "away_games": ga,
        "home_elo": round(eh, 1),
        "away_elo": round(ea, 1),
        "elo_diff": round(elo_diff, 1),
        "lam_h": round(lam_h, 3),
        "lam_a": round(lam_a, 3),
        "probs": {k: round(had[k], 6) for k in ("H", "D", "A")},
    }


def query_same_odds(
    had_odds: Dict[str, float],
    before_date: str,
    goal_line: int = 0,
    single: bool = False,
    league_id: int = 0,
    params: Optional[Dict[str, float]] = None,
    include_samples: bool = True,
    db_path: Optional[Path] = None,
    hhad_market: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Query 5-year official Sporttery historical database strictly before `before_date` (`match_date < before_date`).
    Computes:
      1. Distance-weighted kernel empirical distribution with structure (goal_line + single),
         same-league, and exponential time-decay weights + Empirical-Bayes shrinkage by N_eff.
      2. Transparent tight-tolerance cohort statistics (all-Sporttery, same-structure, same-league)
         with exact counts, 95% Wilson CIs, flat-stake ROI, goal ranges, and recent historical games.
    """
    if not had_odds or not all(had_odds.get(k, 0) > 1.0 for k in ("H", "D", "A")):
        return {"available": False, "n_eff": 0.0, "tight_n": 0}

    mkt_map, _ = power_devig(had_odds)
    if not mkt_map:
        return {"available": False, "n_eff": 0.0, "tight_n": 0}
    target_mkt = np.array([mkt_map["H"], mkt_map["D"], mkt_map["A"]], dtype=np.float64)
    target_odds = np.array([had_odds["H"], had_odds["D"], had_odds["A"]], dtype=np.float64)

    corpus = _load_corpus(db_path)
    if corpus.get("n", 0) == 0:
        return {"available": False, "n_eff": 0.0, "tight_n": 0}

    # Strict chronological cutoff: match_date < before_date
    cut_idx = int(np.searchsorted(corpus["dates"], before_date, side="left"))
    if cut_idx < 25:
        return {"available": False, "n_eff": 0.0, "tight_n": 0, "corpus_before": cut_idx}

    p = params or {}
    sigma = float(p.get("sigma", 0.032))
    struct_boost = float(p.get("struct_boost", 1.85))
    single_boost = float(p.get("single_boost", 1.45))
    league_boost = float(p.get("league_boost", 1.75))
    half_life_days = float(p.get("half_life_days", 730.0))
    shrink_kappa = float(p.get("shrink_kappa", 65.0))
    tight_tol = float(p.get("tight_tol", 0.025))

    mkt_sub = corpus["mkt"][:cut_idx]
    onehot_sub = corpus["onehot"][:cut_idx]
    outcome_sub = corpus["outcome"][:cut_idx]
    gline_sub = corpus["gline"][:cut_idx]
    single_sub = corpus["single"][:cut_idx]
    league_sub = corpus["league"][:cut_idx]
    goals_sub = corpus["goals"][:cut_idx]
    days_sub = corpus["days_epoch"][:cut_idx]

    diff = mkt_sub - target_mkt
    dist_sq = np.sum(diff * diff, axis=1)
    max_abs_diff = np.max(np.abs(diff), axis=1)

    # Gaussian kernel in devigged probability simplex
    w = np.exp(-dist_sq / (2.0 * sigma * sigma))

    # Zero out completely dissimilar matches (> 4.5 * sigma) for speed & cleanliness
    mask_rel = dist_sq <= (4.5 * sigma) ** 2
    if not np.any(mask_rel):
        return {"available": False, "n_eff": 0.0, "tight_n": 0, "corpus_before": cut_idx}

    w = np.where(mask_rel, w, 0.0)
    same_gline = gline_sub == int(goal_line)
    same_single = single_sub == (1 if single else 0)
    if struct_boost != 1.0:
        w = np.where(same_gline, w * struct_boost, w)
    if single_boost != 1.0:
        w = np.where(same_single, w * single_boost, w)
    if league_id and league_boost != 1.0:
        w = np.where(league_sub == int(league_id), w * league_boost, w)
    if half_life_days > 0:
        ref_day = (date.fromisoformat(before_date[:10]) - date(2020, 1, 1)).days
        age_days = np.maximum(0.0, ref_day - days_sub)
        w = w * np.exp(-math.log(2.0) * age_days / half_life_days)

    w_sum = float(np.sum(w))
    w_sq_sum = float(np.sum(w * w))
    if w_sum <= 1e-12 or w_sq_sum <= 1e-18:
        return {"available": False, "n_eff": 0.0, "tight_n": 0, "corpus_before": cut_idx}

    n_eff = (w_sum * w_sum) / w_sq_sum
    raw_emp = (w @ onehot_sub) / w_sum
    raw_emp = np.clip(raw_emp, 1e-4, 1.0)
    raw_emp /= np.sum(raw_emp)

    # Empirical-Bayes shrinkage toward devigged market based on effective sample size N_eff
    trust = n_eff / (n_eff + shrink_kappa)
    shrunk = trust * raw_emp + (1.0 - trust) * target_mkt
    shrunk /= np.sum(shrunk)

    # Weighted expected total goals from empirical neighbors
    emp_total_goals = float(np.dot(w, goals_sub) / w_sum)

    margin = corpus["margin"][:cut_idx]
    half = corpus["half"][:cut_idx]
    line_w = np.where(same_gline & (goal_line != 0), w, 0.)
    line_mass = float(line_w.sum())
    line = {"n": int(np.count_nonzero(line_w)), "n_eff": 0., "raw_probs": None,
            "shrunk_probs": hhad_market, "goal_line": goal_line}
    if line_mass > 0:
        line_w /= line_mass
        line_eff = 1. / float(line_w @ line_w)
        raw = {k: float(line_w[np.sign(margin + goal_line) == sign].sum())
               for k, sign in zip("HDA", (1, 0, -1))}
        line.update(n_eff=line_eff, raw_probs=raw)
        if hhad_market:
            line["shrunk_probs"] = {k: (line_eff * raw[k] + 80 * hhad_market[k]) /
                                    (line_eff + 80) for k in raw}
    # HAFU excludes missing half-time scores, never interpret them as draws.
    known = half != 9
    mass = float(w[known].sum())
    hafu = []
    if mass:
        ids = (1 - half[known]) * 3 + outcome_sub[known]
        sums = np.bincount(ids.astype(int), weights=w[known], minlength=9)
        hafu = sorted([(a+b, float(x / mass)) for (a, b), x in
                       zip(((a,b) for a in "胜平负" for b in "胜平负"), sums) if x],
                      key=lambda pair: -pair[1])[:3]
    fav = int(np.sign(target_mkt[0] - target_mkt[2]))
    structure = {"btts_rate": float(w[goals_sub > abs(margin)].sum() / w_sum),
                 "one_goal_fav_win_rate": float(w[margin == fav].sum() / w_sum) if fav else None,
                 "top_hafu": hafu, "half_known": int(np.count_nonzero(known & mask_rel))}

    # Tight transparent cohort (max probability difference <= tight_tol, default 2.5pp)
    tight_mask = max_abs_diff <= tight_tol
    tight_idx = np.flatnonzero(tight_mask)

    def _cohort_summary(idxs: np.ndarray) -> Dict[str, Any]:
        cnt = int(len(idxs))
        if cnt == 0:
            return {"n": 0, "counts": [0, 0, 0], "rates": None, "ci95": [None, None, None], "roi": None}
        outs = outcome_sub[idxs]
        counts = [int(np.sum(outs == 0)), int(np.sum(outs == 1)), int(np.sum(outs == 2))]
        rates = [round(c / cnt, 4) for c in counts]
        cis = [_wilson_ci(c, cnt) for c in counts]
        # Historical flat-stake ROI if betting today's Sporttery odds on those historical outcomes
        rois = [round((counts[i] * float(target_odds[i]) / cnt) - 1.0, 4) for i in range(3)]
        return {"n": cnt, "counts": counts, "rates": rates, "ci95": cis, "roi": rois}

    all_cohort = _cohort_summary(tight_idx)
    struct_idx = np.flatnonzero(tight_mask & same_gline & same_single)
    struct_cohort = _cohort_summary(struct_idx)
    league_idx = np.flatnonzero(tight_mask & (league_sub == int(league_id))) if league_id else np.array([], dtype=int)
    league_cohort = _cohort_summary(league_idx)

    # Goal buckets & top exact scores on tight cohort
    goal_buckets = {"0-1": 0, "2-3": 0, "4-6": 0, "7+": 0}
    top_scores: List[Tuple[str, int]] = []
    samples: List[Dict[str, Any]] = []
    if len(tight_idx) > 0:
        tg = goals_sub[tight_idx]
        goal_buckets["0-1"] = int(np.sum(tg <= 1))
        goal_buckets["2-3"] = int(np.sum((tg >= 2) & (tg <= 3)))
        goal_buckets["4-6"] = int(np.sum((tg >= 4) & (tg <= 6)))
        goal_buckets["7+"] = int(np.sum(tg >= 7))

        if include_samples:
            score_counter: Dict[str, int] = defaultdict(int)
            rows_ref = corpus["rows"]
            for idx in tight_idx:
                r = rows_ref[int(idx)]
                sc = f"{r['ft_home']}:{r['ft_away']}"
                score_counter[sc] += 1
            top_scores = sorted(score_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:3]

            # Top 8 closest & recent matches for user auditability
            ranked = sorted(
                tight_idx.tolist(),
                key=lambda idx: (float(dist_sq[idx]) - (0.00015 if (same_gline[idx] and same_single[idx]) else 0.0), -idx),
            )[:8]
            for idx in ranked:
                r = rows_ref[int(idx)]
                samples.append(
                    {
                        "id": int(r["match_id"]),
                        "date": r["match_date"],
                        "league": r["league_name"],
                        "home": r["home_team"],
                        "away": r["away_team"],
                        "odds": [r["had_h"], r["had_d"], r["had_a"]],
                        "line": int(r["goal_line"] or 0),
                        "single": bool(r["single"]),
                        "ft": f"{r['ft_home']}:{r['ft_away']}",
                        "outcome": int(r["outcome"]),
                    }
                )

    return {
        "available": n_eff >= 5.0,
        "hhad_same_line": line,
        "score_structure": structure,
        "corpus_before": cut_idx,
        "n_eff": round(n_eff, 1),
        "trust": round(trust, 4),
        "raw_probs": {k: round(float(raw_emp[i]), 6) for i, k in enumerate(("H", "D", "A"))},
        "shrunk_probs": {k: round(float(shrunk[i]), 6) for i, k in enumerate(("H", "D", "A"))},
        "emp_total_goals": round(emp_total_goals, 3),
        "tight_tol": tight_tol,
        "tight_n": all_cohort["n"],
        "cohorts": {
            "all": all_cohort,
            "structure": struct_cohort,
            "league": league_cohort,
        },
        "goal_buckets": goal_buckets,
        "top_scores": top_scores,
        "samples": samples,
    }


if __name__ == "__main__":
    info = sync_five_years(progress=True)
    print("5-Year Archive Ready:", json.dumps(info, ensure_ascii=False))
