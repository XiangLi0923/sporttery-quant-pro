"""
v5.0 Multi-Source External Intelligence Engine (Zero-Key Ready + Optional Pinnacle Plug-in).

Collects, aligns, and caches four strictly pre-match external signals:
  1. International Low-Vig Odds (`ext_odds`):
     - Free ESPN Soccer API (`pickcenter` / DraftKings 3-way moneyline, Asian spread, Over/Under totals)
     - Optional `THE_ODDS_API_KEY` plug-in for Pinnacle + multi-book consensus (auto-enabled when env var set)
     - Computes de-vigged `p_ext_had`, Poisson-implied `ext_mu_total`, and cross-market Sporttery `clv_edge`
  2. Schedule Fatigue & Rest Days (`fatigue`):
     - Local 5-year SQLite archive (`matches_5y`) + ESPN `lastFiveGames` timestamps
     - Exact rest days since prior match, rest-day differential, and 14-day match congestion
  3. Shot-Quality Expected Goals Proxy (`xg_proxy`):
     - Recent finished ESPN boxscores (`totalShots`, `shotsOnTarget`, `blockedShots`, `penaltyKickShots`)
     - Caley-style shot-quality xG/xGA & luck residual (`actual_goals - s_xg`) to spot fake favorites
  4. Official Lineups & Kickoff Venue Weather (`lineup`, `weather`):
     - ESPN pre-kickoff `rosters` (formation + 11 starters, cross-checked against Sporttery injury list)
     - Open-Meteo free hourly weather at exact kickoff hour (precipitation & wind speed -> `weather_goal_mult`)

Hard Safety Guarantees:
  - Offline / unit-test safe: NEVER hits network unless `allow_network=True` and real `SportteryClient`.
  - All outbound requests use strict timeouts and graceful fallback (partial failure never breaks dashboard).
  - SQLite-cached (`external_intel`, `espn_boxscore_cache`, `venue_geo_cache`) and synced to Render via relay.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
import os
import sqlite3
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from . import history_db as hdb
from .quant_engine import power_devig
from .sporttery_client import SportteryClient
from research.collect import TZ, now

USER_AGENT = "SportteryQuantPro/5.0"
EXT_TTL_SEC = 1200         # 20 minutes normal cache
EXT_NEAR_KO_TTL_SEC = 480  # 8 minutes within 80 min of kickoff (captures official lineups)

# Sporttery Chinese league short name -> ESPN soccer league slug
LEAGUE_TO_ESPN: Dict[str, str] = {
    "英超": "eng.1",
    "英冠": "eng.2",
    "英甲": "eng.3",
    "英足总杯": "eng.fa",
    "英联杯": "eng.league_cup",
    "意甲": "ita.1",
    "意乙": "ita.2",
    "意杯": "ita.coppa_italia",
    "西甲": "esp.1",
    "西乙": "esp.2",
    "国王杯": "esp.copa_del_rey",
    "德甲": "ger.1",
    "德乙": "ger.2",
    "德国杯": "ger.dfb_pokal",
    "法甲": "fra.1",
    "法乙": "fra.2",
    "法国杯": "fra.coupe_de_france",
    "葡超": "por.1",
    "荷甲": "ned.1",
    "澳超": "aus.1",
    "美职": "usa.1",
    "苏超": "sco.1",
    "日职": "jpn.1",
    "欧冠": "uefa.champions",
    "欧罗巴": "uefa.europa",
    "欧协联": "uefa.europa.conf",
}

# Optional The Odds API sport key mapping (used only when THE_ODDS_API_KEY env var is present)
LEAGUE_TO_ODDS_API: Dict[str, str] = {
    "英超": "soccer_epl",
    "英冠": "soccer_efl_champ",
    "意甲": "soccer_italy_serie_a",
    "西甲": "soccer_spain_la_liga",
    "德甲": "soccer_germany_bundesliga",
    "法甲": "soccer_france_ligue_one",
    "葡超": "soccer_portugal_primeira_liga",
    "荷甲": "soccer_netherlands_eredivisie",
    "澳超": "soccer_australia_aleague",
    "美职": "soccer_usa_mls",
    "欧冠": "soccer_uefa_champs_league",
    "欧罗巴": "soccer_uefa_europa_league",
}

# Sporttery Chinese team short names -> lowercase English matching tokens
TEAM_ALIASES: Dict[str, List[str]] = {
    # EPL & Championship
    "阿森纳": ["arsenal"], "伊普斯": ["ipswich"], "布伦特": ["brentford"], "水晶宫": ["crystal palace"],
    "桑德兰": ["sunderland"], "赫尔城": ["hull"], "利物浦": ["liverpool"], "考文垂": ["coventry"],
    "诺丁汉": ["nottingham", "forest"], "富勒姆": ["fulham"], "伯恩茅斯": ["bournemouth"],
    "维拉": ["aston villa", "villa"], "切尔西": ["chelsea"], "纽卡斯尔": ["newcastle"],
    "曼城": ["manchester city", "man city"], "热刺": ["tottenham", "spurs"], "曼联": ["manchester united", "man utd"],
    "布莱顿": ["brighton"], "埃弗顿": ["everton"], "利兹联": ["leeds"], "西汉姆": ["west ham"],
    "狼队": ["wolverhampton", "wolves"], "伯恩利": ["burnley"], "莱斯特": ["leicester"],
    "南安普顿": ["southampton"], "谢菲联": ["sheffield united"], "米德尔斯": ["middlesbrough"],
    "诺维奇": ["norwich"], "西布罗姆": ["west brom"], "斯托克城": ["stoke"], "德比郡": ["derby"],
    "布莱克本": ["blackburn"], "沃特福德": ["watford"], "米尔沃尔": ["millwall"], "普雷斯顿": ["preston"],
    "布里斯托": ["bristol city"], "女王巡游": ["qpr", "queens park"], "斯旺西": ["swansea"],
    "加的夫": ["cardiff"], "朴茨茅斯": ["portsmouth"], "牛津联": ["oxford"], "普利茅斯": ["plymouth"],
    "卢顿": ["luton"], "谢周三": ["sheffield wednesday"],
    # Serie A
    "卡利亚里": ["cagliari"], "热那亚": ["genoa"], "佛罗伦萨": ["fiorentina"], "拉齐奥": ["lazio"],
    "都灵": ["torino"], "威尼斯": ["venezia", "venice"], "罗马": ["roma"], "弗洛西诺": ["frosinone"],
    "蒙扎": ["monza"], "AC米兰": ["ac milan", "milan"], "国际米兰": ["inter", "internazionale"],
    "萨索洛": ["sassuolo"], "乌迪内斯": ["udinese"], "亚特兰大": ["atalanta"], "科莫": ["como"],
    "莱切": ["lecce"], "帕尔马": ["parma"], "那不勒斯": ["napoli"], "博洛尼亚": ["bologna"],
    "尤文图斯": ["juventus"], "维罗纳": ["verona"], "恩波利": ["empoli"], "萨勒尼塔": ["salernitana"],
    "克雷莫纳": ["cremonese"], "斯佩齐亚": ["spezia"], "比萨": ["pisa"],
    # La Liga
    "巴列卡诺": ["rayo vallecano", "vallecano"], "马竞": ["atletico madrid", "atletico"],
    "莱万特": ["levante"], "巴伦西亚": ["valencia"], "皇家社会": ["real sociedad", "sociedad"],
    "奥萨苏纳": ["osasuna"], "西班牙人": ["espanyol"], "巴萨": ["barcelona"],
    "比利亚雷": ["villarreal"], "塞维利亚": ["sevilla"], "桑坦德": ["racing santander", "santander"],
    "毕尔巴鄂": ["athletic club", "athletic bilbao", "bilbao"], "马拉加": ["malaga"], "埃尔切": ["elche"],
    "塞尔塔": ["celta"], "拉科": ["deportivo", "coruna"], "贝蒂斯": ["betis"], "阿拉维斯": ["alaves"],
    "皇马": ["real madrid"], "赫罗纳": ["girona"], "赫塔费": ["getafe"], "马洛卡": ["mallorca"],
    "拉斯帕尔": ["las palmas"], "莱加内斯": ["leganes"], "巴拉多利": ["valladolid"],
    "格拉纳达": ["granada"], "阿尔梅里": ["almeria"], "加的斯": ["cadiz"], "奥维耶多": ["oviedo"],
    # Ligue 1 & Ligue 2
    "布雷斯特": ["brest"], "马赛": ["marseille"], "图卢兹": ["toulouse"], "昂热": ["angers"],
    "特鲁瓦": ["troyes"], "雷恩": ["rennes"], "洛里昂": ["lorient"], "欧塞尔": ["auxerre"],
    "摩纳哥": ["monaco"], "尼斯": ["nice"], "勒芒": ["le mans"], "里昂": ["lyon"],
    "巴黎FC": ["paris fc"], "勒阿弗尔": ["le havre"], "里尔": ["lille"], "斯特拉斯": ["strasbourg"],
    "朗斯": ["lens"], "巴黎圣曼": ["paris saint", "psg"], "南特": ["nantes"], "蒙彼利埃": ["montpellier"],
    "阿纳西": ["annecy"], "圣埃蒂安": ["st etienne", "saint-etienne", "saint etienne"],
    "梅斯": ["metz"], "南锡": ["nancy"], "兰斯": ["reims"], "拉瓦勒": ["laval"],
    "甘冈": ["guingamp"], "亚眠": ["amiens"], "格勒诺布": ["grenoble"], "巴斯蒂亚": ["bastia"],
    "敦刻尔克": ["dunkerque"], "罗德兹": ["rodez"], "克莱蒙": ["clermont"], "波城": ["pau"],
    "卡昂": ["caen"], "阿雅克肖": ["ajaccio"], "红星": ["red star"], "马蒂格": ["martigues"],
    # Primeira Liga
    "里斯本": ["sporting cp", "sporting lisbon", "sporting"], "圣克拉拉": ["santa clara"],
    "摩雷伦斯": ["moreirense"], "维塞乌": ["viseu", "academico"], "吉马良斯": ["vitoria", "guimaraes"],
    "里奥阿维": ["rio ave"], "埃斯托里": ["estoril"], "马里迪莫": ["maritimo"],
    "波尔图": ["porto"], "本菲卡": ["benfica"], "布拉加": ["braga"], "法马利康": ["famalicao"],
    "卡萨皮亚": ["casa pia"], "阿罗卡": ["arouca"], "吉尔维森": ["gil vicente"],
    "博阿维斯": ["boavista"], "国民": ["nacional"], "法伦斯": ["farense"], "阿维什": ["avs"],
    "阿马多拉": ["estrela"], "通德拉": ["tondela"],
    # A-League
    "悉尼FC": ["sydney"], "布里斯班": ["brisbane"], "墨胜利": ["melbourne victory", "victory"],
    "珀斯": ["perth"], "墨尔本城": ["melbourne city"], "西悉尼": ["western sydney", "wanderers"],
    "中央海岸": ["central coast", "mariners"], "阿德莱德": ["adelaide"], "惠灵顿": ["wellington"],
    "奥克兰FC": ["auckland"], "纽卡喷气": ["newcastle jets", "jets"], "麦克阿瑟": ["macarthur"],
    "西部联": ["western united"],
    # Bundesliga & Eredivisie
    "拜仁": ["bayern"], "多特蒙德": ["dortmund"], "勒沃库森": ["leverkusen"], "莱比锡": ["leipzig"],
    "斯图加特": ["stuttgart"], "法兰克福": ["frankfurt"], "弗赖堡": ["freiburg"], "美因茨": ["mainz"],
    "门兴": ["monchengladbach", "gladbach"], "沃尔夫斯": ["wolfsburg"], "不来梅": ["werder", "bremen"],
    "奥格斯堡": ["augsburg"], "霍芬海姆": ["hoffenheim"], "柏林联合": ["union berlin"],
    "圣保利": ["st. pauli", "st pauli"], "海登海姆": ["heidenheim"], "波鸿": ["bochum"], "基尔": ["kiel"],
    "阿贾克斯": ["ajax"], "埃因霍温": ["psv", "eindhoven"], "费耶诺德": ["feyenoord"], "阿尔克马": ["az alkmaar"],
    "特温特": ["twente"], "乌得勒支": ["utrecht"],
}


def ensure_external_tables(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS external_intel (
            mid INTEGER PRIMARY KEY,
            updated_at TEXT NOT NULL,
            payload TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS espn_boxscore_cache (
            espn_id TEXT PRIMARY KEY,
            fetched_at TEXT NOT NULL,
            payload TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS venue_geo_cache (
            city_key TEXT PRIMARY KEY,
            lat REAL NOT NULL,
            lon REAL NOT NULL
        )
        """
    )


def _fetch_json(url: str, timeout: int = 8) -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def american_to_decimal(ml: Any) -> Optional[float]:
    if ml is None or ml == "":
        return None
    try:
        val = float(str(ml).replace("+", "").strip())
    except (ValueError, TypeError):
        return None
    if val == 0:
        return None
    if val > 0:
        return round(1.0 + val / 100.0, 4)
    return round(1.0 + 100.0 / abs(val), 4)


def _poisson_over_prob(mu: float, line: float) -> float:
    """Exact P(Goals > line) under Poisson(mu), supporting .0, .25, .5, .75 Asian totals."""
    if mu <= 0.05:
        return 0.0
    frac = round(line - math.floor(line), 2)
    if abs(frac - 0.25) < 0.05:
        return 0.5 * (_poisson_over_prob(mu, line - 0.25) + _poisson_over_prob(mu, line + 0.25))
    if abs(frac - 0.75) < 0.05:
        return 0.5 * (_poisson_over_prob(mu, line - 0.25) + _poisson_over_prob(mu, line + 0.25))
    k_int = int(math.floor(line))
    # For whole line (e.g. 2.0 or 3.0), Asian push refunds exact hit; effective win prob = P(>k) / (1 - P(=k))
    cdf = sum(math.exp(-mu) * (mu ** k) / math.factorial(k) for k in range(k_int + 1))
    p_over = max(0.0, min(1.0, 1.0 - cdf))
    if abs(frac) < 0.05:
        p_push = math.exp(-mu) * (mu ** k_int) / math.factorial(k_int)
        denom = max(1e-6, 1.0 - p_push)
        return p_over / denom
    return p_over


def solve_ou_expected_goals(line: float, over_dec: float, under_dec: float) -> Optional[float]:
    """Invert de-vigged Asian/Euro Over/Under line into Poisson expected total goals mu."""
    if not (0.5 <= line <= 6.5 and over_dec > 1.01 and under_dec > 1.01):
        return None
    probs = power_devig({"O": over_dec, "U": under_dec})[0]
    p_over = float(probs.get("O", 0.5))
    p_over = max(0.05, min(0.95, p_over))
    lo, hi = 0.6, 6.2
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        if _poisson_over_prob(mid, line) < p_over:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 3)


def compute_shot_xg(stats_map: Dict[str, float]) -> float:
    """Opta-calibrated non-penalty shot-quality xG proxy from official match boxscore (~1.35/team mean)."""
    shots = max(0.0, float(stats_map.get("totalShots", 0.0)))
    sot = max(0.0, float(stats_map.get("shotsOnTarget", 0.0)))
    blocked = max(0.0, float(stats_map.get("blockedShots", 0.0)))
    pk = max(0.0, float(stats_map.get("penaltyKickShots", 0.0)))
    non_pk_sot = max(0.0, sot - pk)
    off_target = max(0.0, shots - sot - blocked)
    xg = 0.21 * non_pk_sot + 0.035 * off_target + 0.02 * blocked + 0.76 * pk
    return round(max(0.05, min(4.8, xg)), 3)


def compute_weather_multiplier(precip_mm: Optional[float], wind_kmh: Optional[float]) -> Tuple[float, str, str]:
    """Map hourly precipitation (mm/h) and wind speed (km/h) to total-goals tempo multiplier."""
    p = float(precip_mm or 0.0)
    w = float(wind_kmh or 0.0)
    if p >= 4.0 or w >= 38.0:
        label = "大雨降球" if p >= 4.0 else "强风降球"
        return 0.90, "SEVERE", label
    if p >= 1.5 or w >= 28.0:
        label = "中雨略降球" if p >= 1.5 else "大风略降球"
        return 0.95, "MODERATE", label
    return 1.00, "CLEAR", "天气正常"


def _team_matches_cn(cn_name: str, en_name: str) -> bool:
    if not cn_name or not en_name:
        return False
    en_l = en_name.lower()
    aliases = TEAM_ALIASES.get(cn_name) or []
    for tok in aliases:
        if tok in en_l:
            return True
    # Substring fallback for partial CN match in TEAM_ALIASES keys
    for k, toks in TEAM_ALIASES.items():
        if (k in cn_name or cn_name in k) and any(t in en_l for t in toks):
            return True
    return False


def _parse_kickoff_utc(m: Dict[str, Any]) -> Optional[datetime]:
    try:
        dt_bj = datetime.strptime(f"{m['match_date']} {m['match_time'][:8]}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        return dt_bj.astimezone(timezone.utc)
    except Exception:
        return None


def _parse_espn_dt(s: str) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def compute_local_fatigue(m: Dict[str, Any], espn_l5: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    Strictly causal rest-days & 14-day congestion from local 5Y archive + ESPN lastFiveGames.
    Works 100% offline using matches_5y even when ESPN is unavailable.
    """
    ko_utc = _parse_kickoff_utc(m)
    match_date = str(m.get("match_date") or "")
    hid = m.get("home_team_id")
    aid = m.get("away_team_id")

    def _dates_from_5y(tid: Any) -> List[datetime]:
        if not tid or not match_date:
            return []
        try:
            with closing(hdb.connect_history()) as hconn:
                rows = hconn.execute(
                    """
                    SELECT match_date FROM matches_5y
                    WHERE (home_team_id = ? OR away_team_id = ?)
                      AND match_date < ?
                      AND match_date >= date(?, '-21 days')
                    ORDER BY match_date DESC
                    LIMIT 6
                    """,
                    (int(tid), int(tid), match_date, match_date),
                ).fetchall()
            out = []
            for (d_str,) in rows:
                try:
                    out.append(datetime.strptime(d_str, "%Y-%m-%d").replace(tzinfo=TZ).astimezone(timezone.utc))
                except Exception:
                    pass
            return out
        except Exception:
            return []

    def _dates_from_espn(side_idx: int) -> List[datetime]:
        if not espn_l5 or side_idx >= len(espn_l5):
            return []
        out = []
        for ev in (espn_l5[side_idx].get("events") or []):
            dt = _parse_espn_dt(ev.get("gameDate", ""))
            if dt and ko_utc and dt < ko_utc - timedelta(hours=6):
                out.append(dt)
        return out

    def _summarize(dates: List[datetime]) -> Tuple[Optional[int], int]:
        if not dates or not ko_utc:
            return None, 0
        # Deduplicate dates within 18 hours of each other (same match from 2 sources)
        dates_sorted = sorted(dates, reverse=True)
        uniq: List[datetime] = []
        for dt in dates_sorted:
            if not uniq or abs((uniq[-1] - dt).total_seconds()) > 18 * 3600:
                uniq.append(dt)
        rest_days = max(1, int(round((ko_utc - uniq[0]).total_seconds() / 86400.0)))
        c14 = sum(1 for dt in uniq if (ko_utc - dt).total_seconds() <= 14.5 * 86400.0)
        return rest_days, c14

    h_dates = _dates_from_5y(hid) + _dates_from_espn(0)
    a_dates = _dates_from_5y(aid) + _dates_from_espn(1)
    h_rest, h_14d = _summarize(h_dates)
    a_rest, a_14d = _summarize(a_dates)

    rest_diff = (h_rest - a_rest) if (h_rest is not None and a_rest is not None) else None
    fatigued_side = None
    summary = ""
    if h_rest is not None and h_rest <= 3 and (a_rest is None or a_rest - h_rest >= 2):
        fatigued_side = "H"
        summary = f"主队仅休{h_rest}天" + (f"（客队休{a_rest}天）" if a_rest else "")
    elif a_rest is not None and a_rest <= 3 and (h_rest is None or h_rest - a_rest >= 2):
        fatigued_side = "A"
        summary = f"客队仅休{a_rest}天" + (f"（主队休{h_rest}天）" if h_rest else "")
    elif h_rest is not None and a_rest is not None and abs(h_rest - a_rest) >= 3:
        fatigued_side = "H" if h_rest < a_rest else "A"
        summary = f"{'主队' if fatigued_side == 'H' else '客队'}少休{abs(h_rest - a_rest)}天（主{h_rest}天 vs 客{a_rest}天）"

    return {
        "available": (h_rest is not None or a_rest is not None),
        "home_rest_days": h_rest,
        "away_rest_days": a_rest,
        "rest_diff": rest_diff,
        "home_games_14d": h_14d,
        "away_games_14d": a_14d,
        "fatigued_side": fatigued_side,
        "summary": summary,
    }


def _extract_pickcenter_odds(summary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    pcs = summary.get("pickcenter") or summary.get("odds") or []
    if not pcs:
        return None
    pc = pcs[0] if isinstance(pcs[0], dict) else {}
    provider = ((pc.get("provider") or {}).get("name") or "ESPN/DraftKings").strip()

    h_ml = (pc.get("homeTeamOdds") or {}).get("moneyLine")
    a_ml = (pc.get("awayTeamOdds") or {}).get("moneyLine")
    d_ml = (pc.get("drawOdds") or {}).get("moneyLine")
    # Fallback to nested moneyline.close.odds if top-level missing
    ml_blk = pc.get("moneyline") or {}
    if h_ml is None:
        h_ml = ((ml_blk.get("home") or {}).get("close") or {}).get("odds")
    if a_ml is None:
        a_ml = ((ml_blk.get("away") or {}).get("close") or {}).get("odds")
    if d_ml is None:
        d_ml = ((ml_blk.get("draw") or {}).get("close") or {}).get("odds")

    h_dec = american_to_decimal(h_ml)
    d_dec = american_to_decimal(d_ml)
    a_dec = american_to_decimal(a_ml)

    p_ext_had = None
    vig = None
    if h_dec and d_dec and a_dec:
        vig = round((1.0 / h_dec + 1.0 / d_dec + 1.0 / a_dec) - 1.0, 4)
        pd = power_devig({"H": h_dec, "D": d_dec, "A": a_dec})[0]
        p_ext_had = [round(pd["H"], 4), round(pd["D"], 4), round(pd["A"], 4)]

    ou_line = pc.get("overUnder")
    ov_dec = american_to_decimal(pc.get("overOdds"))
    un_dec = american_to_decimal(pc.get("underOdds"))
    ext_mu_total = None
    ou_over_prob = None
    if ou_line is not None and ov_dec and un_dec:
        try:
            ou_f = float(ou_line)
            ext_mu_total = solve_ou_expected_goals(ou_f, ov_dec, un_dec)
            ou_over_prob = round(float(power_devig({"O": ov_dec, "U": un_dec})[0].get("O", 0.5)), 4)
        except Exception:
            ou_f = None
    else:
        ou_f = float(ou_line) if ou_line is not None else None

    spread = pc.get("spread")
    return {
        "available": bool(p_ext_had or ext_mu_total is not None),
        "provider": provider,
        "has_pinnacle": "pinnacle" in provider.lower(),
        "had_decimal": [h_dec, d_dec, a_dec] if (h_dec and d_dec and a_dec) else None,
        "p_ext_had": p_ext_had,
        "vig": vig,
        "over_under": ou_f,
        "over_decimal": ov_dec,
        "under_decimal": un_dec,
        "ou_over_prob": ou_over_prob,
        "ext_mu_total": ext_mu_total,
        "spread": float(spread) if spread is not None else None,
    }


def _extract_lineup(summary: Dict[str, Any]) -> Dict[str, Any]:
    rosters = summary.get("rosters") or []
    home_starters: List[str] = []
    away_starters: List[str] = []
    home_form = ""
    away_form = ""
    for r in rosters:
        if not isinstance(r, dict):
            continue
        ha = r.get("homeAway")
        items = r.get("roster") or []
        starters = [
            str((x.get("athlete") or {}).get("displayName") or "").strip()
            for x in items
            if isinstance(x, dict) and x.get("starter")
        ]
        starters = [s for s in starters if s]
        if ha == "home":
            home_starters = starters
            home_form = str(r.get("formation") or "")
        elif ha == "away":
            away_starters = starters
            away_form = str(r.get("formation") or "")
    confirmed = len(home_starters) >= 10 and len(away_starters) >= 10
    return {
        "confirmed": confirmed,
        "home_formation": home_form,
        "away_formation": away_form,
        "home_starters": home_starters[:11],
        "away_starters": away_starters[:11],
    }


def _fetch_espn_boxscore_http(league_slug: str, espn_id: str) -> Optional[Dict[str, Dict[str, float]]]:
    """Pure HTTP helper (thread-safe): fetch finished ESPN match boxscore and compute s-xG."""
    sm = _fetch_json(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league_slug}/summary?event={espn_id}", timeout=6)
    if not sm:
        return None
    teams = (sm.get("boxscore") or {}).get("teams") or []
    comp = ((sm.get("header") or {}).get("competitions") or [{}])[0]
    scores_by_tid: Dict[str, float] = {}
    for c in comp.get("competitors") or []:
        tid = str((c.get("team") or {}).get("id") or "")
        if tid:
            try:
                scores_by_tid[tid] = float(c.get("score") or 0.0)
            except Exception:
                scores_by_tid[tid] = 0.0

    out: Dict[str, Dict[str, float]] = {}
    for t in teams:
        tid = str((t.get("team") or {}).get("id") or "")
        if not tid:
            continue
        st_map: Dict[str, float] = {}
        for s in t.get("statistics") or []:
            try:
                st_map[str(s.get("name") or "")] = float(str(s.get("displayValue") or "0").replace("%", ""))
            except Exception:
                continue
        if "totalShots" not in st_map and "shotsOnTarget" not in st_map:
            continue
        out[tid] = {
            "xg": compute_shot_xg(st_map),
            "goals": scores_by_tid.get(tid, 0.0),
            "shots": st_map.get("totalShots", 0.0),
            "sot": st_map.get("shotsOnTarget", 0.0),
        }
    return out if len(out) == 2 else None


def _assemble_xg_proxy(
    box_map: Dict[str, Dict[str, Dict[str, float]]],
    summary: Dict[str, Any],
    home_tid: str,
    away_tid: str,
) -> Dict[str, Any]:
    """Compute recent 3-match shot-quality s-xG / s-xGA per side from pre-fetched boxscores."""
    l5 = summary.get("lastFiveGames") or []
    side_events: Dict[str, List[str]] = {home_tid: [], away_tid: []}
    for blk in l5:
        tid = str((blk.get("team") or {}).get("id") or "")
        if tid in side_events:
            side_events[tid] = [str(ev.get("id")) for ev in (blk.get("events") or []) if ev.get("id")][:3]

    def _agg(tid: str) -> Optional[Dict[str, float]]:
        xg_f = xg_a = gf = ga = 0.0
        n = 0
        for eid in side_events.get(tid, []):
            b = box_map.get(eid)
            if not b or tid not in b or len(b) != 2:
                continue
            opp_tid = next(k for k in b if k != tid)
            xg_f += b[tid]["xg"]
            xg_a += b[opp_tid]["xg"]
            gf += b[tid]["goals"]
            ga += b[opp_tid]["goals"]
            n += 1
        if n == 0:
            return None
        return {
            "n": n,
            "xg_for": round(xg_f / n, 2),
            "xg_against": round(xg_a / n, 2),
            "gf": round(gf / n, 2),
            "ga": round(ga / n, 2),
            "luck_total": round(gf - xg_f, 2),
            "xg_net": round((xg_f - xg_a) / n, 2),
        }

    h_xg = _agg(home_tid)
    a_xg = _agg(away_tid)
    mu_xg = None
    if h_xg and a_xg:
        mu_xg = round(0.5 * (h_xg["xg_for"] + a_xg["xg_against"] + a_xg["xg_for"] + h_xg["xg_against"]), 2)
    return {
        "available": bool(h_xg and a_xg),
        "home": h_xg,
        "away": a_xg,
        "mu_xg": mu_xg,
    }


SLUG_COUNTRY_CODE: Dict[str, str] = {
    "eng": "GB", "sco": "GB", "ita": "IT", "esp": "ES", "ger": "DE",
    "fra": "FR", "por": "PT", "ned": "NL", "aus": "AU", "usa": "US", "jpn": "JP",
}


def _geocode_city_http(city: str, country: str, league_slug: str = "") -> Optional[Tuple[float, float]]:
    q = urllib.parse.urlencode({"name": city, "count": 10, "language": "en", "format": "json"})
    geo = _fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}", timeout=5)
    results = (geo or {}).get("results") or []
    prefix = (league_slug.split(".")[0] if league_slug else "").lower()
    want_cc = SLUG_COUNTRY_CODE.get(prefix, "")
    chosen = None
    if want_cc:
        for r in results:
            if str(r.get("country_code") or "").upper() == want_cc:
                chosen = r
                break
    if not chosen and country:
        for r in results:
            if country.lower() in str(r.get("country") or "").lower():
                chosen = r
                break
    chosen = chosen or (results[0] if results else None)
    if chosen and chosen.get("latitude") is not None:
        return float(chosen["latitude"]), float(chosen["longitude"])
    return None


def _fetch_weather_http(lat: float, lon: float, date_s: str) -> Optional[Dict[str, Any]]:
    wx_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
        f"&hourly=temperature_2m,precipitation,wind_speed_10m&start_date={date_s}&end_date={date_s}&timezone=UTC"
    )
    return _fetch_json(wx_url, timeout=5)


def _fetch_the_odds_api_league(sport_key: str, api_key: str) -> List[Dict[str, Any]]:
    """Optional Pinnacle + sharp consensus feed when THE_ODDS_API_KEY env var is configured."""
    url = (
        f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/"
        f"?apiKey={urllib.parse.quote(api_key)}&regions=eu,uk&markets=h2h,totals&oddsFormat=decimal"
    )
    data = _fetch_json(url, timeout=10)
    return data if isinstance(data, list) else []


def _merge_odds_api_event(ext_odds: Optional[Dict[str, Any]], m: Dict[str, Any], events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not events:
        return ext_odds
    ko_utc = _parse_kickoff_utc(m)
    matched = None
    for ev in events:
        dt = _parse_espn_dt(ev.get("commence_time", ""))
        if ko_utc and dt and abs((dt - ko_utc).total_seconds()) > 2400:
            continue
        if _team_matches_cn(m.get("home_team", ""), ev.get("home_team", "")) or _team_matches_cn(m.get("away_team", ""), ev.get("away_team", "")):
            matched = ev
            break
    if not matched:
        return ext_odds

    bms = matched.get("bookmakers") or []
    pin = next((b for b in bms if b.get("key") == "pinnacle"), None)
    chosen_bms = [pin] if pin else bms[:4]
    h_list, d_list, a_list = [], [], []
    ou_mu_list = []
    ou_line_ref = None
    home_en = matched.get("home_team", "")
    away_en = matched.get("away_team", "")
    for bm in chosen_bms:
        for mk in bm.get("markets") or []:
            if mk.get("key") == "h2h":
                outs = {o.get("name"): float(o.get("price", 0)) for o in (mk.get("outcomes") or [])}
                if outs.get(home_en, 0) > 1.01 and outs.get("Draw", 0) > 1.01 and outs.get(away_en, 0) > 1.01:
                    h_list.append(outs[home_en])
                    d_list.append(outs["Draw"])
                    a_list.append(outs[away_en])
            elif mk.get("key") == "totals":
                ov = next((o for o in (mk.get("outcomes") or []) if o.get("name") == "Over"), None)
                un = next((o for o in (mk.get("outcomes") or []) if o.get("name") == "Under"), None)
                if ov and un and ov.get("point") is not None:
                    mu = solve_ou_expected_goals(float(ov["point"]), float(ov["price"]), float(un["price"]))
                    if mu:
                        ou_mu_list.append(mu)
                        ou_line_ref = float(ov["point"])
    if not h_list and not ou_mu_list:
        return ext_odds
    out = dict(ext_odds or {})
    if h_list:
        hd, dd, ad = sum(h_list) / len(h_list), sum(d_list) / len(d_list), sum(a_list) / len(a_list)
        out["provider"] = "Pinnacle" if pin else f"多外盘共识({len(h_list)}家)"
        out["has_pinnacle"] = bool(pin)
        out["had_decimal"] = [round(hd, 3), round(dd, 3), round(ad, 3)]
        pd = power_devig({"H": hd, "D": dd, "A": ad})[0]
        out["p_ext_had"] = [round(pd["H"], 4), round(pd["D"], 4), round(pd["A"], 4)]
        out["vig"] = round(1.0 / hd + 1.0 / dd + 1.0 / ad - 1.0, 4)
        out["available"] = True
    if ou_mu_list:
        out["ext_mu_total"] = round(sum(ou_mu_list) / len(ou_mu_list), 3)
        out["over_under"] = ou_line_ref
        out["available"] = True
    return out


def compute_clv_edge(ext_odds: Optional[Dict[str, Any]], had_pool: Dict[str, Any]) -> Dict[str, Any]:
    """Cross-market edge: external de-vigged true prob * Sporttery fixed odds - 1."""
    if not ext_odds or not ext_odds.get("p_ext_had") or not had_pool:
        return {"available": False}
    p_ext = ext_odds["p_ext_had"]
    edges = {}
    best_code = None
    best_edge = -9.0
    for idx, code in enumerate(("H", "D", "A")):
        odd = float(had_pool.get(code) or 0.0)
        if odd > 1.0:
            edge = round(p_ext[idx] * odd - 1.0, 4)
            edges[code] = edge
            if edge > best_edge:
                best_edge = edge
                best_code = code
    return {
        "available": bool(edges),
        "edges": edges,
        "best_code": best_code,
        "best_edge": round(best_edge, 4) if best_code else None,
        "positive_value": bool(best_code and best_edge >= 0.015),
    }


def load_or_fetch_external_intel(
    db: sqlite3.Connection,
    client: Any,
    matches: List[Dict[str, Any]],
    allow_network: bool = True,
) -> Dict[int, Dict[str, Any]]:
    """
    Load cached v5.0 external intel for active matches and refresh stale/missing entries live.
    Strictly zero outbound calls when `allow_network=False` or `client` is not a real SportteryClient.
    """
    ensure_external_tables(db)
    if not matches:
        return {}

    mids = [int(m["match_id"]) for m in matches]
    placeholders = ",".join("?" * len(mids))
    rows = db.execute(
        f"SELECT mid, updated_at, payload FROM external_intel WHERE mid IN ({placeholders})",
        tuple(mids),
    ).fetchall()
    cached = {int(mid): (upd, payload) for mid, upd, payload in rows}
    now_dt = datetime.now(TZ)

    result: Dict[int, Dict[str, Any]] = {}
    to_fetch: List[Dict[str, Any]] = []

    for m in matches:
        mid = int(m["match_id"])
        ko_utc = _parse_kickoff_utc(m)
        mins_to_ko = ((ko_utc - now_dt.astimezone(timezone.utc)).total_seconds() / 60.0) if ko_utc else 999.0
        ttl = EXT_NEAR_KO_TTL_SEC if (-15 <= mins_to_ko <= 80) else EXT_TTL_SEC

        entry = cached.get(mid)
        if entry:
            upd_str, payload_str = entry
            try:
                parsed = json.loads(payload_str)
                parsed["clv"] = compute_clv_edge(parsed.get("ext_odds"), (m.get("pools") or {}).get("HAD") or {})
                result[mid] = parsed
                upd_dt = datetime.fromisoformat(upd_str)
                if (now_dt - upd_dt).total_seconds() <= ttl:
                    continue
            except Exception:
                pass
        to_fetch.append(m)

    # Always compute offline local fatigue for matches not yet cached
    if not (allow_network and to_fetch and isinstance(client, SportteryClient)):
        for m in to_fetch:
            mid = int(m["match_id"])
            if mid not in result:
                result[mid] = {
                    "mid": mid,
                    "available": False,
                    "ext_odds": {"available": False},
                    "clv": {"available": False},
                    "fatigue": compute_local_fatigue(m, None),
                    "xg_proxy": {"available": False},
                    "lineup": {"confirmed": False},
                    "weather": {"available": False, "mult": 1.0, "severity": "UNKNOWN", "label": ""},
                    "observed_at": now(),
                }
        return result

    # 1. Fetch ESPN scoreboards grouped by (league_slug, single yyyymmdd) in parallel
    # Note: ESPN soccer scoreboard accepts single YYYYMMDD (range A-B returns empty on some leagues)
    sb_jobs: List[Tuple[str, str]] = []
    seen_jobs = set()
    for m in to_fetch:
        slug = LEAGUE_TO_ESPN.get(str(m.get("league") or ""))
        ko_utc = _parse_kickoff_utc(m)
        if slug and ko_utc:
            for delta in (0, -1, 1):
                ds = (ko_utc + timedelta(days=delta)).strftime("%Y%m%d")
                if (slug, ds) not in seen_jobs:
                    seen_jobs.add((slug, ds))
                    sb_jobs.append((slug, ds))

    espn_events_by_league: Dict[str, List[Dict[str, Any]]] = {}
    seen_ev_ids: Dict[str, set] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {
            ex.submit(
                _fetch_json,
                f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={ds}",
                8,
            ): slug
            for slug, ds in sb_jobs
        }
        for fut in as_completed(futs):
            slug = futs[fut]
            sb = fut.result()
            if sb and isinstance(sb.get("events"), list):
                bucket = espn_events_by_league.setdefault(slug, [])
                seen_ids = seen_ev_ids.setdefault(slug, set())
                for ev in sb["events"]:
                    eid = str(ev.get("id") or "")
                    if eid and eid not in seen_ids:
                        seen_ids.add(eid)
                        bucket.append(ev)

    # Optional The Odds API fetch if key configured
    odds_api_key = os.environ.get("THE_ODDS_API_KEY", "").strip()
    odds_api_by_league: Dict[str, List[Dict[str, Any]]] = {}
    if odds_api_key:
        for lg in sorted(set(str(m.get("league") or "") for m in to_fetch)):
            sk = LEAGUE_TO_ODDS_API.get(lg)
            if sk:
                odds_api_by_league[lg] = _fetch_the_odds_api_league(sk, odds_api_key)

    # 2. Match each Sporttery fixture -> ESPN event ID
    matched_espn: Dict[int, Tuple[str, str, Dict[str, Any]]] = {}
    for m in to_fetch:
        mid = int(m["match_id"])
        slug = LEAGUE_TO_ESPN.get(str(m.get("league") or ""))
        if not slug or slug not in espn_events_by_league:
            continue
        ko_utc = _parse_kickoff_utc(m)
        if not ko_utc:
            continue
        best_ev = None
        best_score = 0
        for ev in espn_events_by_league[slug]:
            ev_dt = _parse_espn_dt(ev.get("date", ""))
            if not ev_dt or abs((ev_dt - ko_utc).total_seconds()) > 2100:
                continue
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            h_en = next(((c.get("team") or {}).get("displayName", "") for c in comps if c.get("homeAway") == "home"), "")
            a_en = next(((c.get("team") or {}).get("displayName", "") for c in comps if c.get("homeAway") == "away"), "")
            sc = (2 if _team_matches_cn(m.get("home_team", ""), h_en) else 0) + (
                2 if _team_matches_cn(m.get("away_team", ""), a_en) else 0
            )
            if sc > best_score:
                best_score = sc
                best_ev = ev
        if best_ev and best_score >= 2:
            matched_espn[mid] = (slug, str(best_ev["id"]), best_ev)

    # 3. Fetch ESPN summaries in parallel
    summaries: Dict[int, Dict[str, Any]] = {}
    if matched_espn:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {
                ex.submit(
                    _fetch_json,
                    f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/summary?event={eid}",
                    8,
                ): mid
                for mid, (slug, eid, _) in matched_espn.items()
            }
            for fut in as_completed(futs):
                mid = futs[fut]
                sm = fut.result()
                if sm:
                    summaries[mid] = sm

    # 4. Batch-collect all needed ESPN recent boxscores & venue weather keys and fetch in parallel
    needed_box: Dict[str, str] = {}   # espn_event_id -> league_slug
    needed_cities: Dict[str, Tuple[str, str, str]] = {}  # city_key -> (city, country, slug)
    match_venue_info: Dict[int, Tuple[str, str, str, str, Optional[datetime]]] = {}  # mid -> (venue_name, city, country, slug, ko_utc)
    match_team_ids: Dict[int, Tuple[str, str]] = {}

    for m in to_fetch:
        mid = int(m["match_id"])
        sm = summaries.get(mid)
        meta = matched_espn.get(mid)
        if not sm or not meta:
            continue
        slug, _, ev = meta
        comp = (ev.get("competitions") or [{}])[0]
        comps = comp.get("competitors") or []
        h_tid = next((str((c.get("team") or {}).get("id") or "") for c in comps if c.get("homeAway") == "home"), "")
        a_tid = next((str((c.get("team") or {}).get("id") or "") for c in comps if c.get("homeAway") == "away"), "")
        if h_tid and a_tid:
            match_team_ids[mid] = (h_tid, a_tid)
            for blk in sm.get("lastFiveGames") or []:
                tid = str((blk.get("team") or {}).get("id") or "")
                if tid in (h_tid, a_tid):
                    for pe in (blk.get("events") or [])[:3]:
                        peid = str(pe.get("id") or "")
                        if peid:
                            needed_box.setdefault(peid, slug)
        ven = comp.get("venue") or (sm.get("gameInfo") or {}).get("venue") or {}
        vname = str(ven.get("fullName") or "")
        addr = ven.get("address") or {}
        city = str(addr.get("city") or "")
        country = str(addr.get("country") or "")
        ko_utc = _parse_kickoff_utc(m)
        match_venue_info[mid] = (vname, city, country, slug, ko_utc)
        if city:
            ck = f"{city.strip().lower()}|{slug.split('.')[0]}|{country.strip().lower()}"
            needed_cities.setdefault(ck, (city, country, slug))

    # 4a. Load cached boxscores from SQLite and parallel-fetch only missing ones
    box_map: Dict[str, Dict[str, Dict[str, float]]] = {}
    if needed_box:
        eids = list(needed_box.keys())
        ph = ",".join("?" * len(eids))
        for eid, payload in db.execute(f"SELECT espn_id, payload FROM espn_boxscore_cache WHERE espn_id IN ({ph})", tuple(eids)):
            try:
                box_map[str(eid)] = json.loads(payload)
            except Exception:
                pass
        missing_eids = [(eid, needed_box[eid]) for eid in eids if eid not in box_map]
        if missing_eids:
            with ThreadPoolExecutor(max_workers=12) as ex:
                futs = {ex.submit(_fetch_espn_boxscore_http, slug, eid): eid for eid, slug in missing_eids}
                stamp_box = now()
                for fut in as_completed(futs):
                    eid = futs[fut]
                    res = fut.result()
                    if res:
                        box_map[eid] = res
                        try:
                            db.execute(
                                "INSERT OR REPLACE INTO espn_boxscore_cache(espn_id, fetched_at, payload) VALUES (?, ?, ?)",
                                (eid, stamp_box, json.dumps(res, separators=(",", ":"))),
                            )
                        except Exception:
                            pass

    # 4b. Load cached venue coords, parallel-geocode missing ones, then parallel-fetch weather
    geo_map: Dict[str, Tuple[float, float]] = {}
    if needed_cities:
        cks = list(needed_cities.keys())
        ph = ",".join("?" * len(cks))
        for ck, lat, lon in db.execute(f"SELECT city_key, lat, lon FROM venue_geo_cache WHERE city_key IN ({ph})", tuple(cks)):
            geo_map[str(ck)] = (float(lat), float(lon))
        missing_cks = [ck for ck in cks if ck not in geo_map]
        if missing_cks:
            with ThreadPoolExecutor(max_workers=10) as ex:
                futs = {
                    ex.submit(_geocode_city_http, needed_cities[ck][0], needed_cities[ck][1], needed_cities[ck][2]): ck
                    for ck in missing_cks
                }
                for fut in as_completed(futs):
                    ck = futs[fut]
                    res = fut.result()
                    if res:
                        geo_map[ck] = res
                        try:
                            db.execute("INSERT OR REPLACE INTO venue_geo_cache VALUES (?, ?, ?)", (ck, res[0], res[1]))
                        except Exception:
                            pass

    wx_jobs: Dict[Tuple[str, str], Tuple[float, float]] = {}
    for mid, (_, city, country, slug, ko_utc) in match_venue_info.items():
        if city and ko_utc:
            ck = f"{city.strip().lower()}|{slug.split('.')[0]}|{country.strip().lower()}"
            if ck in geo_map:
                wx_jobs[(ck, ko_utc.strftime("%Y-%m-%d"))] = geo_map[ck]

    wx_raw_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if wx_jobs:
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(_fetch_weather_http, lat, lon, ds): (ck, ds) for (ck, ds), (lat, lon) in wx_jobs.items()}
            for fut in as_completed(futs):
                key = futs[fut]
                res = fut.result()
                if res:
                    wx_raw_map[key] = res

    # 5. Assemble full external_intel per match and persist in SQLite
    stamp = now()
    for m in to_fetch:
        mid = int(m["match_id"])
        sm = summaries.get(mid)
        meta = matched_espn.get(mid)
        ext_odds = _extract_pickcenter_odds(sm) if sm else {"available": False}
        if odds_api_by_league.get(m.get("league", "")):
            ext_odds = _merge_odds_api_event(ext_odds, m, odds_api_by_league[m["league"]])
        lineup = _extract_lineup(sm) if sm else {"confirmed": False}
        fatigue = compute_local_fatigue(m, (sm.get("lastFiveGames") if sm else None))

        xg_proxy: Dict[str, Any] = {"available": False}
        if sm and mid in match_team_ids:
            h_tid, a_tid = match_team_ids[mid]
            xg_proxy = _assemble_xg_proxy(box_map, sm, h_tid, a_tid)

        weather: Dict[str, Any] = {"available": False, "mult": 1.0, "severity": "UNKNOWN", "label": ""}
        venue_name = ""
        if mid in match_venue_info:
            venue_name, city, country, slug, ko_utc = match_venue_info[mid]
            if city and ko_utc:
                ck = f"{city.strip().lower()}|{slug.split('.')[0]}|{country.strip().lower()}"
                wx = wx_raw_map.get((ck, ko_utc.strftime("%Y-%m-%d")))
                hourly = (wx or {}).get("hourly") or {}
                times = hourly.get("time") or []
                target_hour = ko_utc.strftime("%Y-%m-%dT%H:00")
                if target_hour in times:
                    idx = times.index(target_hour)
                    temp = (hourly.get("temperature_2m") or [None])[idx]
                    precip = (hourly.get("precipitation") or [0.0])[idx]
                    wind = (hourly.get("wind_speed_10m") or [0.0])[idx]
                    mult, sev, label = compute_weather_multiplier(precip, wind)
                    weather = {
                        "available": True,
                        "city": city,
                        "temp_c": round(float(temp), 1) if temp is not None else None,
                        "precip_mm": round(float(precip or 0.0), 2),
                        "wind_kmh": round(float(wind or 0.0), 1),
                        "mult": mult,
                        "severity": sev,
                        "label": label,
                    }

        clv = compute_clv_edge(ext_odds, (m.get("pools") or {}).get("HAD") or {})
        intel = {
            "mid": mid,
            "available": bool((ext_odds or {}).get("available") or xg_proxy.get("available") or weather.get("available") or lineup.get("confirmed")),
            "espn_event_id": meta[1] if meta else None,
            "venue": venue_name,
            "ext_odds": ext_odds or {"available": False},
            "clv": clv,
            "fatigue": fatigue,
            "xg_proxy": xg_proxy,
            "lineup": lineup,
            "weather": weather,
            "observed_at": stamp,
        }
        result[mid] = intel
        try:
            db.execute(
                "INSERT OR REPLACE INTO external_intel(mid, updated_at, payload) VALUES (?, ?, ?)",
                (mid, stamp, json.dumps(intel, ensure_ascii=False, separators=(",", ":"))),
            )
        except Exception:
            pass

    return result


def store_relayed_external(db: sqlite3.Connection, ext_map: Dict[str, Any], at_iso: str) -> None:
    if not isinstance(ext_map, dict):
        return
    ensure_external_tables(db)
    for k, intel in ext_map.items():
        try:
            mid = int(k)
        except (ValueError, TypeError):
            continue
        if not isinstance(intel, dict):
            continue
        db.execute(
            "INSERT OR REPLACE INTO external_intel(mid, updated_at, payload) VALUES (?, ?, ?)",
            (mid, str(intel.get("observed_at") or at_iso), json.dumps(intel, ensure_ascii=False, separators=(",", ":"))),
        )


def export_external_for_relay(db: sqlite3.Connection, mids: List[int]) -> Dict[str, Any]:
    ensure_external_tables(db)
    if not mids:
        return {}
    placeholders = ",".join("?" * len(mids))
    rows = db.execute(
        f"SELECT mid, payload FROM external_intel WHERE mid IN ({placeholders})",
        tuple(mids),
    ).fetchall()
    out: Dict[str, Any] = {}
    for mid, payload in rows:
        try:
            out[str(mid)] = json.loads(payload)
        except Exception:
            pass
    return out
