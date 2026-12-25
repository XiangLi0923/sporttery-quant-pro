import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import requests

from .database import get_cache, record_odds_snapshot, set_cache

BASE_URL = "https://webapi.sporttery.cn/gateway/uniform/football"
HEADERS = {
    "Referer": "https://www.sporttery.cn/",
    "Origin": "https://www.sporttery.cn",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

# Standard CRS code -> display score label mapping
CRS_HOME_KEYS = [
    ("s01s00", "1:0"), ("s02s00", "2:0"), ("s02s01", "2:1"), ("s03s00", "3:0"),
    ("s03s01", "3:1"), ("s03s02", "3:2"), ("s04s00", "4:0"), ("s04s01", "4:1"),
    ("s04s02", "4:2"), ("s05s00", "5:0"), ("s05s01", "5:1"), ("s05s02", "5:2"),
    ("s-1sh", "胜其它"),
]
CRS_DRAW_KEYS = [
    ("s00s00", "0:0"), ("s01s01", "1:1"), ("s02s02", "2:2"), ("s03s03", "3:3"),
    ("s-1sd", "平其它"),
]
CRS_AWAY_KEYS = [
    ("s00s01", "0:1"), ("s00s02", "0:2"), ("s01s02", "1:2"), ("s00s03", "0:3"),
    ("s01s03", "1:3"), ("s02s03", "2:3"), ("s00s04", "0:4"), ("s01s04", "1:4"),
    ("s02s04", "2:4"), ("s00s05", "0:5"), ("s01s05", "1:5"), ("s02s05", "2:5"),
    ("s-1sa", "负其它"),
]
ALL_CRS_KEYS = CRS_HOME_KEYS + CRS_DRAW_KEYS + CRS_AWAY_KEYS

TTG_KEYS = [
    ("s0", "0球"), ("s1", "1球"), ("s2", "2球"), ("s3", "3球"),
    ("s4", "4球"), ("s5", "5球"), ("s6", "6球"), ("s7", "7+球"),
]

HAFU_KEYS = [
    ("hh", "胜胜"), ("hd", "胜平"), ("ha", "胜负"),
    ("dh", "平胜"), ("dd", "平平"), ("da", "平负"),
    ("ah", "负胜"), ("ad", "负平"), ("aa", "负负"),
]


class SportteryClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def _get_json(self, path: str, params: Dict[str, Any], timeout: int = 12) -> Dict[str, Any]:
        url = f"{BASE_URL}/{path}"
        last_err: Optional[Exception] = None
        for attempt in range(2):
            try:
                resp = self.session.get(url, params=params, timeout=timeout)
                resp.raise_for_status()
                data = resp.json()
                if data.get("success"):
                    return data.get("value") or {}
                last_err = RuntimeError(f"Sporttery error {data.get('errorCode')}: {data.get('errorMessage')}")
            except Exception as e:
                last_err = e
                time.sleep(0.35 * (attempt + 1))
        raise RuntimeError(f"Failed to fetch {path}: {last_err}")

    def fetch_calculator_matches(self, force_refresh: bool = False) -> Dict[str, Any]:
        cache_key = "calc_all_pools"
        if not force_refresh:
            cached = get_cache(cache_key, max_age_seconds=90)
            if cached:
                return cached
        val = self._get_json(
            "getMatchCalculatorV1.qry",
            {"poolCode": "had,hhad,crs,ttg,hafu", "channel": "c"},
        )
        set_cache(cache_key, val)
        return val

    def fetch_fixed_bonus(self, match_id: int, force_refresh: bool = False, cache_ttl: int = 180) -> Dict[str, Any]:
        cache_key = f"fixed_bonus_{match_id}"
        if not force_refresh:
            cached = get_cache(cache_key, max_age_seconds=cache_ttl)
            if cached is not None:
                return cached
        try:
            val = self._get_json(
                "getFixedBonusV1.qry",
                {"clientCode": "3001", "matchId": str(match_id)},
            )
            set_cache(cache_key, val)
            return val
        except Exception:
            return {}

    def fetch_match_feature(self, match_id: int, force_refresh: bool = False, cache_ttl: int = 1800) -> Dict[str, Any]:
        cache_key = f"feature_{match_id}"
        if not force_refresh:
            cached = get_cache(cache_key, max_age_seconds=cache_ttl)
            if cached is not None:
                return cached
        try:
            val = self._get_json(
                "getMatchFeatureV1.qry",
                {"sportteryMatchId": str(match_id), "termLimits": "10"},
            )
            set_cache(cache_key, val)
            return val
        except Exception:
            return {}

    def fetch_match_tables(self, match_id: int, force_refresh: bool = False, cache_ttl: int = 3600) -> Dict[str, Any]:
        cache_key = f"tables_{match_id}"
        if not force_refresh:
            cached = get_cache(cache_key, max_age_seconds=cache_ttl)
            if cached is not None:
                return cached
        try:
            val = self._get_json(
                "getMatchTablesV1.qry",
                {"sportteryMatchId": str(match_id)},
            )
            set_cache(cache_key, val)
            return val
        except Exception:
            return {}

    def fetch_match_results(
        self,
        begin_date: str,
        end_date: str,
        page_size: int = 30,
        max_pages: int = 4,
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        cache_key = f"results_{begin_date}_{end_date}_{page_size}_{max_pages}"
        if not force_refresh:
            cached = get_cache(cache_key, max_age_seconds=300)
            if cached is not None:
                return cached
        results: List[Dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            val = self._get_json(
                "getUniformMatchResultV1.qry",
                {
                    "matchBeginDate": begin_date,
                    "matchEndDate": end_date,
                    "leagueId": "",
                    "pageSize": str(page_size),
                    "pageNo": str(page),
                    "isFix": "0",
                    "matchPage": "1",
                    "pcOrWap": "1",
                },
            )
            batch = val.get("matchResult") or []
            results.extend(batch)
            total_pages = int(val.get("pages") or 1)
            if page >= total_pages or not batch:
                break
        set_cache(cache_key, results)
        return results

    @staticmethod
    def _parse_float(val: Any) -> Optional[float]:
        try:
            if val in (None, "", "-"):
                return None
            f = float(val)
            return f if f > 1.0 else None
        except Exception:
            return None

    @staticmethod
    def _parse_rank(rank_str: str) -> Optional[int]:
        if not rank_str:
            return None
        m = re.search(r"(\d+)", str(rank_str))
        return int(m.group(1)) if m else None

    def normalize_match(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        match_id = int(raw["matchId"])
        had_raw = raw.get("had") or {}
        hhad_raw = raw.get("hhad") or {}
        ttg_raw = raw.get("ttg") or {}
        crs_raw = raw.get("crs") or {}
        hafu_raw = raw.get("hafu") or {}

        # Pool availability & single-bet flags directly from official poolList
        pool_flags: Dict[str, Dict[str, Any]] = {}
        for p in raw.get("poolList") or []:
            code = str(p.get("poolCode") or "").upper()
            if not code:
                continue
            pool_flags[code] = {
                "single": int(p.get("bettingSingle") or 0) == 1,
                "all_up": int(p.get("bettingAllup") or p.get("allUp") or 0) == 1,
                "status": str(p.get("poolStatus") or "Selling"),
            }

        had = {}
        if had_raw:
            h, d, a = self._parse_float(had_raw.get("h")), self._parse_float(had_raw.get("d")), self._parse_float(had_raw.get("a"))
            if h and d and a:
                had = {"H": h, "D": d, "A": a}

        hhad = {}
        goal_line = 0
        goal_line_str = ""
        if hhad_raw:
            h, d, a = self._parse_float(hhad_raw.get("h")), self._parse_float(hhad_raw.get("d")), self._parse_float(hhad_raw.get("a"))
            goal_line_str = str(hhad_raw.get("goalLine") or "")
            try:
                goal_line = int(float(goal_line_str)) if goal_line_str else 0
            except Exception:
                goal_line = 0
            if h and d and a:
                hhad = {"H": h, "D": d, "A": a}

        ttg = {}
        for k, label in TTG_KEYS:
            v = self._parse_float(ttg_raw.get(k))
            if v:
                ttg[k] = {"code": k, "label": label, "odds": v}

        crs = {}
        for k, label in ALL_CRS_KEYS:
            v = self._parse_float(crs_raw.get(k))
            if v:
                crs[k] = {"code": k, "label": label, "odds": v}

        hafu = {}
        for k, label in HAFU_KEYS:
            v = self._parse_float(hafu_raw.get(k))
            if v:
                hafu[k] = {"code": k, "label": label, "odds": v}

        record_odds_snapshot(match_id, had_raw, hhad_raw)

        return {
            "match_id": match_id,
            "match_num": raw.get("matchNumStr") or str(raw.get("matchNum") or ""),
            "business_date": raw.get("businessDate") or "",
            "match_date": raw.get("matchDate") or "",
            "match_time": raw.get("matchTime") or "",
            "league": raw.get("leagueAbbName") or raw.get("leagueAllName") or "",
            "league_full": raw.get("leagueAllName") or "",
            "league_color": raw.get("backColor") or "336699",
            "home_team": raw.get("homeTeamAbbName") or raw.get("homeTeamAllName") or "",
            "home_team_full": raw.get("homeTeamAllName") or "",
            "away_team": raw.get("awayTeamAbbName") or raw.get("awayTeamAllName") or "",
            "away_team_full": raw.get("awayTeamAllName") or "",
            "home_team_id": raw.get("homeTeamId"),
            "away_team_id": raw.get("awayTeamId"),
            "home_rank_raw": raw.get("homeRank") or "",
            "away_rank_raw": raw.get("awayRank") or "",
            "home_rank": self._parse_rank(raw.get("homeRank") or ""),
            "away_rank": self._parse_rank(raw.get("awayRank") or ""),
            "is_hot": int(raw.get("isHot") or 0) == 1,
            "goal_line": goal_line,
            "goal_line_str": goal_line_str or ("+0" if goal_line == 0 else str(goal_line)),
            "pool_flags": pool_flags,
            "pools": {
                "HAD": had,
                "HHAD": hhad,
                "TTG": ttg,
                "CRS": crs,
                "HAFU": hafu,
            },
        }

    def fetch_enriched_matches(
        self, force_refresh: bool = False, include_details: bool = True
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        calc = self.fetch_calculator_matches(force_refresh=force_refresh)
        raw_matches: List[Dict[str, Any]] = []
        for group in calc.get("matchInfoList") or []:
            for sub in group.get("subMatchList") or []:
                raw_matches.append(sub)

        matches = [self.normalize_match(m) for m in raw_matches]
        meta = {
            "total_count": len(matches),
            "last_update_time": calc.get("lastUpdateTime") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "leagues": calc.get("leagueList") or [],
            "dates": sorted(list({m["business_date"] for m in matches if m["business_date"]})),
        }

        if not include_details or not matches:
            return matches, meta

        def _enrich_one(m: Dict[str, Any]) -> None:
            mid = m["match_id"]
            bonus = self.fetch_fixed_bonus(mid, force_refresh=force_refresh)
            feature = self.fetch_match_feature(mid, force_refresh=force_refresh)
            tables = self.fetch_match_tables(mid, force_refresh=force_refresh)
            m["odds_history"] = (bonus.get("oddsHistory") or {}) if isinstance(bonus, dict) else {}
            m["feature"] = feature if isinstance(feature, dict) else {}
            m["tables"] = tables if isinstance(tables, dict) else {}

        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(_enrich_one, m) for m in matches]
            for fut in as_completed(futs):
                try:
                    fut.result()
                except Exception:
                    pass

        return matches, meta

    def fetch_recent_results_map(self, days: int = 10, force_refresh: bool = False) -> Dict[int, Dict[str, Any]]:
        today = datetime.now()
        begin = (today - timedelta(days=days)).strftime("%Y-%m-%d")
        end = (today + timedelta(days=1)).strftime("%Y-%m-%d")
        rows = self.fetch_match_results(begin, end, page_size=50, max_pages=5, force_refresh=force_refresh)
        return {int(r["matchId"]): r for r in rows if r.get("matchId")}
