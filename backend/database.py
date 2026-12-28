import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("SQ_DATA_DIR") or os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "jingzu.db")

DEFAULT_WEIGHTS: Dict[str, Any] = {
    "w_market": 0.45,
    "w_same_odds": 0.08,
    "w_strength_5y": 0.08,
    "w_poisson": 0.25,
    "w_form": 0.14,
    "w_odds_move": 0.08,
    "w_intel": 0.08,
    "dc_rho": -0.08,
    "home_advantage": 1.12,
    "ht_goal_share": 0.44,
    "kelly_fraction": 0.25,
    "max_single_stake_pct": 0.08,
    "bankroll": 10000.0,
    "llm_api_base": "",
    "llm_api_key": "",
    "llm_model": "gpt-4o-mini",
}


def init_db() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS api_cache (
                cache_key TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS match_overrides (
                match_id INTEGER PRIMARY KEY,
                home_intel_score REAL DEFAULT 0.0,
                away_intel_score REAL DEFAULT 0.0,
                manual_bias REAL DEFAULT 0.0,
                tempo_bias REAL DEFAULT 0.0,
                ext_odds_h REAL,
                ext_odds_d REAL,
                ext_odds_a REAL,
                ext_kelly_var REAL,
                intel_notes TEXT DEFAULT '',
                intel_tags TEXT DEFAULT '[]',
                news_items TEXT DEFAULT '[]',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS model_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sim_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                tier TEXT NOT NULL,
                pass_types TEXT NOT NULL,
                legs_json TEXT NOT NULL,
                bet_count INTEGER NOT NULL,
                multiple INTEGER NOT NULL DEFAULT 1,
                stake REAL NOT NULL,
                expected_prob REAL NOT NULL,
                expected_ev REAL NOT NULL,
                min_return REAL NOT NULL,
                max_return REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                actual_return REAL DEFAULT 0.0,
                profit REAL DEFAULT 0.0,
                settled_at TEXT,
                note TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS odds_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                had_h REAL,
                had_d REAL,
                had_a REAL,
                hhad_line TEXT,
                hhad_h REAL,
                hhad_d REAL,
                hhad_a REAL
            );
            CREATE INDEX IF NOT EXISTS idx_odds_snap_mid ON odds_snapshots(match_id, captured_at);
            """
        )
        now = datetime.now().isoformat(timespec="seconds")
        for k, v in DEFAULT_WEIGHTS.items():
            conn.execute(
                "INSERT OR IGNORE INTO model_config(key, value, updated_at) VALUES (?, ?, ?)",
                (k, json.dumps(v, ensure_ascii=False), now),
            )


@contextmanager
def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_cache(cache_key: str, max_age_seconds: int = 300) -> Optional[Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT payload, updated_at FROM api_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        updated_at = datetime.fromisoformat(row["updated_at"])
        age = (datetime.now() - updated_at).total_seconds()
        if age <= max_age_seconds:
            return json.loads(row["payload"])
    return None


def set_cache(cache_key: str, payload: Any) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO api_cache(cache_key, payload, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at
            """,
            (cache_key, json.dumps(payload, ensure_ascii=False), now),
        )


def get_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_WEIGHTS)
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM model_config").fetchall()
        for r in rows:
            try:
                cfg[r["key"]] = json.loads(r["value"])
            except Exception:
                cfg[r["key"]] = r["value"]
    return cfg


def update_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        for k, v in updates.items():
            if k in DEFAULT_WEIGHTS:
                conn.execute(
                    """
                    INSERT INTO model_config(key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                    """,
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
    return get_config()


def get_override(match_id: int) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM match_overrides WHERE match_id = ?", (match_id,)
        ).fetchone()
        if not row:
            return {
                "match_id": match_id,
                "home_intel_score": 0.0,
                "away_intel_score": 0.0,
                "manual_bias": 0.0,
                "tempo_bias": 0.0,
                "ext_odds_h": None,
                "ext_odds_d": None,
                "ext_odds_a": None,
                "ext_kelly_var": None,
                "intel_notes": "",
                "intel_tags": [],
                "news_items": [],
            }
        d = dict(row)
        d["intel_tags"] = json.loads(d.get("intel_tags") or "[]")
        d["news_items"] = json.loads(d.get("news_items") or "[]")
        return d


def get_all_overrides() -> Dict[int, Dict[str, Any]]:
    res: Dict[int, Dict[str, Any]] = {}
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM match_overrides").fetchall()
        for r in rows:
            d = dict(r)
            d["intel_tags"] = json.loads(d.get("intel_tags") or "[]")
            d["news_items"] = json.loads(d.get("news_items") or "[]")
            res[int(d["match_id"])] = d
    return res


def save_override(match_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    existing = get_override(match_id)
    merged = {**existing, **data, "match_id": match_id}
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO match_overrides(
                match_id, home_intel_score, away_intel_score, manual_bias, tempo_bias,
                ext_odds_h, ext_odds_d, ext_odds_a, ext_kelly_var,
                intel_notes, intel_tags, news_items, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(match_id) DO UPDATE SET
                home_intel_score=excluded.home_intel_score,
                away_intel_score=excluded.away_intel_score,
                manual_bias=excluded.manual_bias,
                tempo_bias=excluded.tempo_bias,
                ext_odds_h=excluded.ext_odds_h,
                ext_odds_d=excluded.ext_odds_d,
                ext_odds_a=excluded.ext_odds_a,
                ext_kelly_var=excluded.ext_kelly_var,
                intel_notes=excluded.intel_notes,
                intel_tags=excluded.intel_tags,
                news_items=excluded.news_items,
                updated_at=excluded.updated_at
            """,
            (
                match_id,
                float(merged.get("home_intel_score") or 0.0),
                float(merged.get("away_intel_score") or 0.0),
                float(merged.get("manual_bias") or 0.0),
                float(merged.get("tempo_bias") or 0.0),
                merged.get("ext_odds_h"),
                merged.get("ext_odds_d"),
                merged.get("ext_odds_a"),
                merged.get("ext_kelly_var"),
                str(merged.get("intel_notes") or ""),
                json.dumps(merged.get("intel_tags") or [], ensure_ascii=False),
                json.dumps(merged.get("news_items") or [], ensure_ascii=False),
                now,
            ),
        )
    return get_override(match_id)


def record_odds_snapshot(match_id: int, had: Dict[str, Any], hhad: Dict[str, Any]) -> None:
    def _f(v):
        try:
            return float(v) if v not in (None, "", "-") else None
        except Exception:
            return None

    now = datetime.now().isoformat(timespec="seconds")
    h, d, a = _f((had or {}).get("h")), _f((had or {}).get("d")), _f((had or {}).get("a"))
    hh, hd, ha = _f((hhad or {}).get("h")), _f((hhad or {}).get("d")), _f((hhad or {}).get("a"))
    gline = str((hhad or {}).get("goalLine") or "")
    with get_conn() as conn:
        last = conn.execute(
            "SELECT had_h, had_d, had_a, hhad_h, hhad_d, hhad_a FROM odds_snapshots WHERE match_id=? ORDER BY id DESC LIMIT 1",
            (match_id,),
        ).fetchone()
        if last and (
            last["had_h"] == h
            and last["had_d"] == d
            and last["had_a"] == a
            and last["hhad_h"] == hh
            and last["hhad_d"] == hd
            and last["hhad_a"] == ha
        ):
            return
        conn.execute(
            """
            INSERT INTO odds_snapshots(match_id, captured_at, had_h, had_d, had_a, hhad_line, hhad_h, hhad_d, hhad_a)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (match_id, now, h, d, a, gline, hh, hd, ha),
        )


def create_ticket(ticket: Dict[str, Any]) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO sim_tickets(
                created_at, title, tier, pass_types, legs_json,
                bet_count, multiple, stake, expected_prob, expected_ev,
                min_return, max_return, status, note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                now,
                ticket["title"],
                ticket.get("tier", "custom"),
                json.dumps(ticket["pass_types"], ensure_ascii=False),
                json.dumps(ticket["legs"], ensure_ascii=False),
                int(ticket["bet_count"]),
                int(ticket.get("multiple", 1)),
                float(ticket["stake"]),
                float(ticket.get("expected_prob", 0.0)),
                float(ticket.get("expected_ev", 0.0)),
                float(ticket.get("min_return", 0.0)),
                float(ticket.get("max_return", 0.0)),
                str(ticket.get("note", "")),
            ),
        )
        return int(cur.lastrowid)


def list_tickets() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM sim_tickets ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["pass_types"] = json.loads(d["pass_types"])
            d["legs"] = json.loads(d["legs_json"])
            del d["legs_json"]
            out.append(d)
        return out


def update_ticket_settlement(
    ticket_id: int, status: str, actual_return: float, profit: float, legs: List[Dict[str, Any]]
) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE sim_tickets
            SET status=?, actual_return=?, profit=?, settled_at=?, legs_json=?
            WHERE id=?
            """,
            (status, float(actual_return), float(profit), now, json.dumps(legs, ensure_ascii=False), ticket_id),
        )


def find_recent_duplicate_ticket(
    pass_types: List[str], multiple: int, legs: List[Dict[str, Any]], within_seconds: int = 15
) -> Optional[int]:
    sig = sorted((int(x["match_id"]), str(x["pool"]), str(x["code"])) for x in legs)
    pt_sig = sorted(str(x) for x in pass_types)
    now_dt = datetime.now()
    with get_conn() as conn:
        rows = conn.execute("SELECT id, created_at, pass_types, multiple, legs_json FROM sim_tickets ORDER BY id DESC LIMIT 10").fetchall()
        for r in rows:
            try:
                age = (now_dt - datetime.fromisoformat(r["created_at"])).total_seconds()
            except Exception:
                continue
            if age < 0 or age > within_seconds:
                continue
            if int(r["multiple"]) != int(multiple):
                continue
            if sorted(str(x) for x in json.loads(r["pass_types"])) != pt_sig:
                continue
            r_sig = sorted((int(x["match_id"]), str(x["pool"]), str(x["code"])) for x in json.loads(r["legs_json"]))
            if r_sig == sig:
                return int(r["id"])
    return None


def update_ticket_partial_legs(ticket_id: int, legs: List[Dict[str, Any]]) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE sim_tickets SET legs_json=? WHERE id=?",
            (json.dumps(legs, ensure_ascii=False), ticket_id),
        )


def delete_ticket(ticket_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM sim_tickets WHERE id = ?", (ticket_id,))
