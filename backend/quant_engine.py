import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .form_records import form_records
from .intel_fetcher import compute_external_odds_metrics
from .sporttery_client import ALL_CRS_KEYS, HAFU_KEYS, TTG_KEYS

MAX_GOALS = 8  # Score matrix 0..8 goals per team

HAD_LABELS = {"H": "主胜", "D": "平局", "A": "客胜"}
HHAD_LABELS = {"H": "让胜", "D": "让平", "A": "让负"}

CRS_SCORE_MAP = {
    code: tuple(map(int, label.split(":")))
    for code, label in ALL_CRS_KEYS
    if ":" in label
}


def power_devig(odds_map: Dict[str, float]) -> Tuple[Dict[str, float], float]:
    """
    Power-method devigging: solves sum((1/o_i)^k) = 1 for k >= 1.
    Eliminates favorite-longshot bias far better than naive linear normalization.
    """
    valid = {k: float(v) for k, v in odds_map.items() if v and float(v) > 1.0}
    if not valid:
        return {}, 0.0
    inv = {k: 1.0 / v for k, v in valid.items()}
    overround = sum(inv.values())
    return_rate = 1.0 / overround if overround > 0 else 0.0

    if overround <= 1.0001:
        total = sum(inv.values())
        return {k: v / total for k, v in inv.items()}, return_rate

    lo, hi = 1.0, 4.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        s = sum(p ** mid for p in inv.values())
        if s > 1.0:
            lo = mid
        else:
            hi = mid
    k_exp = 0.5 * (lo + hi)
    raw = {k: p ** k_exp for k, p in inv.items()}
    s = sum(raw.values())
    return {k: v / s for k, v in raw.items()}, return_rate


def _poisson_pmf(lam: float, k: int) -> float:
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def build_dc_score_matrix(lam_h: float, lam_a: float, rho: float = -0.08) -> np.ndarray:
    """
    Build Dixon-Coles adjusted bivariate Poisson score matrix M[i, j] = P(H=i, A=j)
    for i, j in 0..MAX_GOALS.
    """
    lam_h = max(0.22, min(4.8, lam_h))
    lam_a = max(0.22, min(4.5, lam_a))
    # Clamp rho to preserve non-negativity
    max_neg = -min(1.0 / (lam_h * lam_a + 1e-6), 1.0 / (lam_h + 1e-6), 1.0 / (lam_a + 1e-6), 0.25)
    rho = max(max_neg * 0.85, min(0.15, rho))

    ph = np.array([_poisson_pmf(lam_h, i) for i in range(MAX_GOALS + 1)], dtype=float)
    pa = np.array([_poisson_pmf(lam_a, j) for j in range(MAX_GOALS + 1)], dtype=float)
    mat = np.outer(ph, pa)

    # Dixon-Coles low-score correlation adjustment
    mat[0, 0] *= max(0.1, 1.0 - lam_h * lam_a * rho)
    mat[0, 1] *= max(0.1, 1.0 + lam_h * rho)
    mat[1, 0] *= max(0.1, 1.0 + lam_a * rho)
    mat[1, 1] *= max(0.1, 1.0 - rho)

    total = float(mat.sum())
    if total > 0:
        mat /= total
    return mat


def build_bvp_dc_score_matrix(lam_h, lam_a, lam3=0.08, rho=-0.07, max_goals=8):
    """Add a common Poisson variate to both independent scores, then correct corners."""
    if (min(lam_h, lam_a) < 0 or max_goals < 1 or
            not all(math.isfinite(v) for v in (lam_h, lam_a, lam3, rho))):
        raise ValueError("比分矩阵参数无效")
    shared = min(max(0., lam3), .35 * min(lam_h, lam_a))
    size = max_goals + 1
    def pmf(mu):
        return np.array([_poisson_pmf(mu, x) for x in range(size)])
    independent = np.outer(pmf(lam_h - shared), pmf(lam_a - shared))
    result = np.zeros_like(independent)
    for common, weight in enumerate(pmf(shared)):
        result[common:, common:] += weight * independent[:size-common, :size-common]
    result[:2, :2] *= np.maximum(0., [[1-lam_h*lam_a*rho, 1+lam_h*rho],
                                      [1+lam_a*rho, 1-rho]])
    total = result.sum()
    if not 0 < total < float("inf"):
        raise ValueError("比分矩阵无法归一化")
    return result / total


def matrix_to_had(mat: np.ndarray) -> Dict[str, float]:
    n = mat.shape[0]
    p_h = float(np.sum([mat[i, j] for i in range(n) for j in range(n) if i > j]))
    p_d = float(np.trace(mat))
    p_a = float(np.sum([mat[i, j] for i in range(n) for j in range(n) if i < j]))
    s = p_h + p_d + p_a
    return {"H": p_h / s, "D": p_d / s, "A": p_a / s}


def matrix_to_hhad(mat: np.ndarray, goal_line: int) -> Dict[str, float]:
    n = mat.shape[0]
    p_h = p_d = p_a = 0.0
    for i in range(n):
        for j in range(n):
            diff = i + goal_line - j
            if diff > 0:
                p_h += float(mat[i, j])
            elif diff == 0:
                p_d += float(mat[i, j])
            else:
                p_a += float(mat[i, j])
    s = p_h + p_d + p_a
    return {"H": p_h / s, "D": p_d / s, "A": p_a / s}


def matrix_to_ttg(mat: np.ndarray) -> Dict[str, float]:
    n = mat.shape[0]
    probs = {f"s{k}": 0.0 for k in range(8)}
    for i in range(n):
        for j in range(n):
            g = i + j
            key = f"s{g}" if g <= 6 else "s7"
            probs[key] += float(mat[i, j])
    s = sum(probs.values())
    return {k: v / s for k, v in probs.items()}


def matrix_to_crs(mat: np.ndarray) -> Dict[str, float]:
    n = mat.shape[0]
    probs = {code: 0.0 for code, _ in ALL_CRS_KEYS}
    rev_map = {score: code for code, score in CRS_SCORE_MAP.items()}
    for i in range(n):
        for j in range(n):
            p = float(mat[i, j])
            if (i, j) in rev_map:
                probs[rev_map[(i, j)]] += p
            elif i > j:
                probs["s-1sh"] += p
            elif i == j:
                probs["s-1sd"] += p
            else:
                probs["s-1sa"] += p
    s = sum(probs.values())
    return {k: v / s for k, v in probs.items()}


def build_hafu_probs(lam_h: float, lam_a: float, ht_share: float = 0.44, rho: float = -0.06) -> Dict[str, float]:
    """
    Exact half-time / full-time convolution using independent Poisson increments:
    HT ~ DC_Poisson(tau * lam_h, tau * lam_a)
    2H ~ Poisson((1 - tau) * lam_h, (1 - tau) * lam_a)
    """
    tau = max(0.35, min(0.52, ht_share))
    mat_ht = build_dc_score_matrix(lam_h * tau, lam_a * tau, rho=rho * 0.6)
    mat_2h = build_dc_score_matrix(lam_h * (1.0 - tau), lam_a * (1.0 - tau), rho=0.0)

    # Cap at 6 goals per half for fast exact convolution
    k_max = 6
    m1 = mat_ht[:k_max, :k_max]
    m2 = mat_2h[:k_max, :k_max]
    m1 = m1 / m1.sum()
    m2 = m2 / m2.sum()

    res = {code: 0.0 for code, _ in HAFU_KEYS}
    # Vectorized accumulation over (h1, a1) x (h2, a2)
    for h1 in range(k_max):
        for a1 in range(k_max):
            p1 = float(m1[h1, a1])
            if p1 < 1e-7:
                continue
            ht_c = "h" if h1 > a1 else ("d" if h1 == a1 else "a")
            for h2 in range(k_max):
                for a2 in range(k_max):
                    p2 = float(m2[h2, a2])
                    if p2 < 1e-7:
                        continue
                    fh, fa = h1 + h2, a1 + a2
                    ft_c = "h" if fh > fa else ("d" if fh == fa else "a")
                    res[ht_c + ft_c] += p1 * p2
    s = sum(res.values())
    return {k: v / s for k, v in res.items()}


def _infer_market_lambdas(
    had_probs: Dict[str, float],
    hhad_probs: Dict[str, float],
    goal_line: int,
    ttg_probs: Dict[str, float],
    crs_probs: Dict[str, float],
) -> Tuple[float, float]:
    """
    Invert Sporttery official odds (TTG + HAD/HHAD + CRS) into market-implied
    expected goals (lam_h_mkt, lam_a_mkt).
    """
    # 1. Estimate expected total goals from TTG odds (or CRS fallback)
    mu_total = 2.65
    if ttg_probs:
        weights = {"s0": 0.0, "s1": 1.0, "s2": 2.0, "s3": 3.0, "s4": 4.0, "s5": 5.0, "s6": 6.0, "s7": 7.6}
        mu_total = sum(ttg_probs.get(k, 0.0) * w for k, w in weights.items())
        mu_total = max(1.45, min(4.6, mu_total))
    elif crs_probs:
        mu_total = sum(
            crs_probs.get(code, 0.0) * (sc[0] + sc[1]) for code, sc in CRS_SCORE_MAP.items()
        )
        mu_total = max(1.6, min(4.4, mu_total))

    # 2. Estimate home share s in [0.15, 0.85] by minimizing squared error against HAD or HHAD
    target_probs = had_probs if had_probs else hhad_probs
    use_hhad = not bool(had_probs) and bool(hhad_probs)

    if not target_probs:
        return mu_total * 0.54, mu_total * 0.46

    best_share = 0.52
    best_loss = 1e9
    for step in range(15, 86):
        share = step / 100.0
        lh = mu_total * share
        la = mu_total * (1.0 - share)
        mat = build_dc_score_matrix(lh, la, rho=-0.07)
        pred = matrix_to_hhad(mat, goal_line) if use_hhad else matrix_to_had(mat)
        loss = sum((pred[k] - target_probs[k]) ** 2 for k in ("H", "D", "A"))
        if loss < best_loss:
            best_loss = loss
            best_share = share

    # Fine-grained local refinement around best_share
    for delta in range(-9, 10):
        share = max(0.12, min(0.88, best_share + delta * 0.002))
        lh = mu_total * share
        la = mu_total * (1.0 - share)
        mat = build_dc_score_matrix(lh, la, rho=-0.07)
        pred = matrix_to_hhad(mat, goal_line) if use_hhad else matrix_to_had(mat)
        loss = sum((pred[k] - target_probs[k]) ** 2 for k in ("H", "D", "A"))
        if loss < best_loss:
            best_loss = loss
            best_share = share

    return mu_total * best_share, mu_total * (1.0 - best_share)


def _extract_fundamental_signals(match: Dict[str, Any], home_adv: float = 1.12) -> Dict[str, Any]:
    """
    Extract quantitative fundamental factors from Sporttery's official
    getMatchFeatureV1 & getMatchTablesV1 payloads.
    """
    feat = match.get("feature") or {}
    tabs = match.get("tables") or {}

    def _f(v: Any, default: Optional[float] = None) -> Optional[float]:
        try:
            if v in (None, "", "-"):
                return default
            return float(str(v).replace("%", ""))
        except Exception:
            return default

    # 1. Goals attack / defense averages
    g_avg = feat.get("goalAvg") or {}
    l_avg = feat.get("lossGoalAvg") or {}
    h_gf = _f(g_avg.get("homeGoalAvgCnt"))
    a_gf = _f(g_avg.get("awayGoalAvgCnt"))
    h_ga = _f(l_avg.get("homeLossGoalAvgCnt"))
    a_ga = _f(l_avg.get("awayLossGoalAvgCnt"))

    has_goal_stats = all(x is not None for x in (h_gf, a_gf, h_ga, a_ga))
    if has_goal_stats:
        lam_h_stat = (0.55 * h_gf + 0.45 * a_ga) * (home_adv ** 0.5)
        lam_a_stat = (0.55 * a_gf + 0.45 * h_ga) / (home_adv ** 0.5)
    else:
        lam_h_stat = 1.42
        lam_a_stat = 1.18

    # 2. Recent form (last 10 overall), home/away form, H2H
    records = form_records(feat)

    def _ratio_diff(block: Dict[str, Any]) -> Optional[float]:
        hr = _f(block.get("homeScoreRatio"))
        ar = _f(block.get("awayScoreRatio"))
        if hr is None or ar is None or not (0 <= hr <= 100 and 0 <= ar <= 100):
            return None
        return (hr - ar) / 100.0  # in [-1, 1]

    diff_last = _ratio_diff(records["overall"])
    diff_ha = _ratio_diff(records["venue"])
    diff_h2h = _ratio_diff(records["meetings"])
    diff_same_h2h = _ratio_diff(records["venue_meetings"])

    # 3. Standings table points-per-game & rank diff
    h_rank = match.get("home_rank")
    a_rank = match.get("away_rank")
    h_ppg = a_ppg = None
    for row in tabs.get("tables") or []:
        tid = row.get("sportteryTeamId")
        pts = _f(row.get("points"))
        legs = _f(row.get("totalLegCnt"))
        rk = _f(row.get("ranking"))
        if tid == match.get("home_team_id"):
            if legs and legs > 0 and pts is not None:
                h_ppg = pts / legs
            if rk:
                h_rank = int(rk)
        elif tid == match.get("away_team_id"):
            if legs and legs > 0 and pts is not None:
                a_ppg = pts / legs
            if rk:
                a_rank = int(rk)

    diff_ppg = ((h_ppg - a_ppg) / 3.0) if (h_ppg is not None and a_ppg is not None) else None
    diff_rank = (
        max(-1.0, min(1.0, (a_rank - h_rank) / 18.0))
        if (h_rank is not None and a_rank is not None)
        else None
    )

    # Weighted form & strength index in [-1, 1]
    components: List[Tuple[float, float]] = []
    if diff_ha is not None:
        components.append((diff_ha, 0.34))
    if diff_last is not None:
        components.append((diff_last, 0.26))
    if diff_ppg is not None:
        components.append((diff_ppg, 0.20))
    elif diff_rank is not None:
        components.append((diff_rank, 0.16))
    if diff_h2h is not None:
        components.append((diff_h2h, 0.12))
    if diff_same_h2h is not None:
        components.append((diff_same_h2h, 0.08))

    if components:
        w_sum = sum(w for _, w in components)
        form_index = sum(v * w for v, w in components) / w_sum
        data_completeness = min(1.0, w_sum + (0.2 if has_goal_stats else 0.0))
    else:
        form_index = 0.0
        data_completeness = 0.25

    return {
        "has_goal_stats": has_goal_stats,
        "home_goal_avg": h_gf,
        "away_goal_avg": a_gf,
        "home_loss_avg": h_ga,
        "away_loss_avg": a_ga,
        "lam_h_stat": round(lam_h_stat, 3),
        "lam_a_stat": round(lam_a_stat, 3),
        "home_rank": h_rank,
        "away_rank": a_rank,
        "home_ppg": round(h_ppg, 2) if h_ppg is not None else None,
        "away_ppg": round(a_ppg, 2) if a_ppg is not None else None,
        "diff_last": round(diff_last, 3) if diff_last is not None else None,
        "diff_ha": round(diff_ha, 3) if diff_ha is not None else None,
        "diff_h2h": round(diff_h2h, 3) if diff_h2h is not None else None,
        "form_index": round(form_index, 4),
        "data_completeness": round(data_completeness, 3),
    }


def _extract_odds_movement(match: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze official Sporttery opening-to-current odds changes from getFixedBonusV1.
    Negative odds delta (odds shortening) = positive probability inflow (steam).
    """
    oh = match.get("odds_history") or {}
    had_list = oh.get("hadList") or []
    hhad_list = oh.get("hhadList") or []

    def _calc_move(lst: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if len(lst) < 2:
            return None
        first, last = lst[0], lst[-1]
        try:
            o0 = {"H": float(first["h"]), "D": float(first["d"]), "A": float(first["a"])}
            o1 = {"H": float(last["h"]), "D": float(last["d"]), "A": float(last["a"])}
            p0, _ = power_devig(o0)
            p1, _ = power_devig(o1)
            dp = {k: round(p1[k] - p0[k], 4) for k in ("H", "D", "A")}
            return {
                "changes": len(lst) - 1,
                "open": o0,
                "current": o1,
                "delta_prob": dp,
                "steam_side": max(dp, key=lambda k: dp[k]),
                "steam_mag": round(max(dp.values()), 4),
            }
        except Exception:
            return None

    had_move = _calc_move(had_list)
    hhad_move = _calc_move(hhad_list)
    active = had_move or hhad_move
    if not active:
        return {"has_move": False, "delta_prob": {"H": 0.0, "D": 0.0, "A": 0.0}, "net_home_steam": 0.0, "changes": 0}

    dp = active["delta_prob"]
    net_home = round(dp["H"] - dp["A"], 4)
    return {
        "has_move": True,
        "source": "HAD" if had_move else "HHAD",
        "changes": active["changes"],
        "open": active["open"],
        "current": active["current"],
        "delta_prob": dp,
        "steam_side": active["steam_side"],
        "steam_mag": active["steam_mag"],
        "net_home_steam": net_home,
    }


def _kelly_fraction_calc(prob: float, odds: float, kelly_mult: float, max_stake_pct: float) -> float:
    if odds <= 1.01 or prob <= 0.0:
        return 0.0
    b = odds - 1.0
    f = (prob * odds - 1.0) / b
    if f <= 0.0:
        return 0.0
    return round(min(max_stake_pct, f * kelly_mult), 4)


def _shannon_certainty(probs: List[float]) -> float:
    """Normalized certainty in [0, 1]; 1 = concentrated outcome, 0 = uniform entropy."""
    clean = [p for p in probs if p > 1e-9]
    if len(clean) <= 1:
        return 1.0
    h = -sum(p * math.log(p) for p in clean)
    h_max = math.log(len(clean))
    return max(0.0, min(1.0, 1.0 - h / h_max))


class QuantEngine:
    """
    Six-Dimensional Quantitative Football Prediction Engine:
    1. Market Implied True Probability (Power-method devigged across all 5 pools)
    2. Dixon-Coles Bivariate Poisson Goal Model (unified probability surface for HAD/HHAD/TTG/CRS/HAFU)
    3. Official Fundamental Form & Standings (recent 10, home/away split, H2H, PPG, rank)
    4. Official Odds Movement / Steam Momentum (opening -> current SP drift)
    5. News / Injury / Motivation Intelligence + External Market Odds / Kelly Variance
    6. User Manual Micro-Calibration (real-time interactive bias & tempo adjustments)
    """

    def __init__(self, config: Dict[str, Any]) -> None:
        self.cfg = config

    def analyze_match(
        self, match: Dict[str, Any], override: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        ov = override or {}
        pools = match.get("pools") or {}
        had_odds = pools.get("HAD") or {}
        hhad_odds = pools.get("HHAD") or {}
        ttg_odds = {k: v["odds"] for k, v in (pools.get("TTG") or {}).items()}
        crs_odds = {k: v["odds"] for k, v in (pools.get("CRS") or {}).items()}
        hafu_odds = {k: v["odds"] for k, v in (pools.get("HAFU") or {}).items()}
        goal_line = int(match.get("goal_line") or 0)

        # Step 1: Devig all 5 official Sporttery pools
        had_mkt, had_rr = power_devig(had_odds)
        hhad_mkt, hhad_rr = power_devig(hhad_odds)
        ttg_mkt, ttg_rr = power_devig(ttg_odds)
        crs_mkt, crs_rr = power_devig(crs_odds)
        hafu_mkt, hafu_rr = power_devig(hafu_odds)

        # Step 2: Fundamentals, Odds Movement, External Odds & Intel
        fund = _extract_fundamental_signals(match, home_adv=float(self.cfg.get("home_advantage", 1.12)))
        move = _extract_odds_movement(match)
        ext = compute_external_odds_metrics(
            had_odds, ov.get("ext_odds_h"), ov.get("ext_odds_d"), ov.get("ext_odds_a")
        )

        home_intel = float(ov.get("home_intel_score") or 0.0)
        away_intel = float(ov.get("away_intel_score") or 0.0)
        intel_diff = max(-1.5, min(1.5, home_intel - away_intel))
        manual_bias = max(-1.0, min(1.0, float(ov.get("manual_bias") or 0.0)))
        tempo_bias = max(-0.5, min(0.5, float(ov.get("tempo_bias") or 0.0)))

        # Step 3: Invert market lambdas & fuse with statistical lambdas
        lam_h_mkt, lam_a_mkt = _infer_market_lambdas(had_mkt, hhad_mkt, goal_line, ttg_mkt, crs_mkt)

        w_mkt = float(self.cfg.get("w_market", 0.45))
        w_poi = float(self.cfg.get("w_poisson", 0.25))
        w_form = float(self.cfg.get("w_form", 0.14))
        w_move = float(self.cfg.get("w_odds_move", 0.08))
        w_intel = float(self.cfg.get("w_intel", 0.08))

        # Blend baseline expected goals (market vs fundamental attack/defense)
        stat_weight = (w_poi / (w_mkt + w_poi + 1e-6)) if fund["has_goal_stats"] else 0.12
        lam_h_base = (1.0 - stat_weight) * lam_h_mkt + stat_weight * fund["lam_h_stat"]
        lam_a_base = (1.0 - stat_weight) * lam_a_mkt + stat_weight * fund["lam_a_stat"]

        # Exponential shift from form, odds steam, intel, manual bias, and tempo
        net_shift = (
            0.22 * (w_form / 0.14) * fund["form_index"]
            + 0.45 * (w_move / 0.08) * move["net_home_steam"]
            + 0.18 * (w_intel / 0.08) * intel_diff
            + 0.28 * manual_bias
        )
        net_shift = max(-0.55, min(0.55, net_shift))
        tempo_mult = math.exp(0.28 * tempo_bias)

        lam_h = max(0.25, min(4.6, lam_h_base * math.exp(net_shift) * tempo_mult))
        lam_a = max(0.25, min(4.2, lam_a_base * math.exp(-net_shift) * tempo_mult))

        # Step 4: Unified Dixon-Coles Score Matrix -> ALL 5 POOLS
        rho = float(self.cfg.get("dc_rho", -0.08))
        ht_share = float(self.cfg.get("ht_goal_share", 0.44))
        score_mat = build_dc_score_matrix(lam_h, lam_a, rho=rho)

        had_dc = matrix_to_had(score_mat)
        hhad_dc = matrix_to_hhad(score_mat, goal_line)
        ttg_dc = matrix_to_ttg(score_mat)
        crs_dc = matrix_to_crs(score_mat)
        hafu_dc = build_hafu_probs(lam_h, lam_a, ht_share=ht_share, rho=rho)

        # Cross-pool consistency check: compare CRS-implied HAD vs official HAD
        crs_implied_had = {"H": 0.0, "D": 0.0, "A": 0.0}
        if crs_mkt:
            for code, p in crs_mkt.items():
                if code == "s-1sh":
                    crs_implied_had["H"] += p
                elif code == "s-1sd":
                    crs_implied_had["D"] += p
                elif code == "s-1sa":
                    crs_implied_had["A"] += p
                elif code in CRS_SCORE_MAP:
                    hi, aj = CRS_SCORE_MAP[code]
                    crs_implied_had["H" if hi > aj else ("D" if hi == aj else "A")] += p

        # Step 5: Calibrated Bayesian fusion of Model Surface + Market Anchor + External Odds
        # (Prevents extreme model overconfidence while preserving real mathematical value edges)
        def _fuse_3way(
            dc_p: Dict[str, float],
            mkt_p: Dict[str, float],
            ext_p: Optional[Dict[str, float]] = None,
            anchor_w: float = 0.42,
        ) -> Dict[str, float]:
            if not mkt_p:
                return dc_p
            out = {}
            for k in ("H", "D", "A"):
                if ext_p:
                    # External sharp market (e.g. Pinnacle/Avg) gets high trust weight
                    val = 0.36 * dc_p[k] + 0.24 * mkt_p[k] + 0.40 * ext_p[k]
                else:
                    val = (1.0 - anchor_w) * dc_p[k] + anchor_w * mkt_p[k]
                out[k] = max(0.005, val)
            s = sum(out.values())
            return {k: v / s for k, v in out.items()}

        ext_had_p = ext.get("ext_probs") if ext.get("available") else None
        mkt_anchor = max(0.20, min(0.68, w_mkt / max(0.1, w_mkt + w_poi + w_form + w_move + w_intel)))

        had_final = _fuse_3way(had_dc, had_mkt, ext_p=ext_had_p, anchor_w=mkt_anchor)
        hhad_final = _fuse_3way(hhad_dc, hhad_mkt, ext_p=None, anchor_w=mkt_anchor * 0.92)

        def _fuse_multi(dc_p: Dict[str, float], mkt_p: Dict[str, float], anchor: float) -> Dict[str, float]:
            if not mkt_p:
                return dc_p
            keys = set(dc_p.keys()) & set(mkt_p.keys())
            out = {k: (1.0 - anchor) * dc_p[k] + anchor * mkt_p[k] for k in keys}
            s = sum(out.values()) or 1.0
            return {k: v / s for k, v in out.items()}

        ttg_final = _fuse_multi(ttg_dc, ttg_mkt, anchor=mkt_anchor * 0.85)
        crs_final = _fuse_multi(crs_dc, crs_mkt, anchor=mkt_anchor * 0.78)
        hafu_final = _fuse_multi(hafu_dc, hafu_mkt, anchor=mkt_anchor * 0.80)

        # Step 6: Compute Confidence, EV, Edge, Kelly Stake for every selectable option across ALL 5 pools
        kelly_mult = float(self.cfg.get("kelly_fraction", 0.25))
        max_stake_pct = float(self.cfg.get("max_single_stake_pct", 0.08))
        bankroll = float(self.cfg.get("bankroll", 10000.0))

        # Match-level alignment & stability score (0..100)
        had_certainty = _shannon_certainty(list(had_final.values()))
        # Check resonance between fundamental direction and market direction
        mkt_dir = (had_mkt.get("H", 0.33) - had_mkt.get("A", 0.33)) if had_mkt else (
            hhad_mkt.get("H", 0.33) - hhad_mkt.get("A", 0.33) if hhad_mkt else 0.0
        )
        resonance = 1.0 if (mkt_dir * fund["form_index"] >= -0.02) else 0.72
        kelly_var_penalty = 0.0
        if ov.get("ext_kelly_var") is not None:
            kv = float(ov["ext_kelly_var"])
            kelly_var_penalty = min(15.0, max(0.0, (kv - 0.01) * 400.0))

        match_stability = (
            48.0
            + 24.0 * had_certainty
            + 16.0 * fund["data_completeness"]
            + 12.0 * resonance
            - kelly_var_penalty
        )
        match_stability = round(max(25.0, min(96.0, match_stability)), 1)

        pool_flags = match.get("pool_flags") or {}

        def _build_options(
            pool_code: str,
            odds_dict: Dict[str, float],
            model_probs: Dict[str, float],
            mkt_probs: Dict[str, float],
            label_lookup: Dict[str, str],
        ) -> List[Dict[str, Any]]:
            single_ok = bool((pool_flags.get(pool_code) or {}).get("single", False))
            items: List[Dict[str, Any]] = []
            for code, odds in odds_dict.items():
                if code not in model_probs:
                    continue
                p_mod = float(model_probs[code])
                p_mkt = float(mkt_probs.get(code, 1.0 / odds))
                ev = p_mod * odds - 1.0
                edge = p_mod - p_mkt
                kelly_pct = _kelly_fraction_calc(p_mod, odds, kelly_mult, max_stake_pct)

                # Confidence score combines match stability, hit probability, and positive edge
                conf = (
                    0.45 * match_stability
                    + 42.0 * (p_mod ** 0.65)
                    + 45.0 * max(-0.15, min(0.25, ev))
                )
                conf = round(max(12.0, min(98.0, conf)), 1)

                # Composite score for ranking picks across tiers
                value_score = round(
                    100.0 * (0.55 * ev + 0.35 * edge + 0.10 * (conf / 100.0)), 2
                )

                items.append(
                    {
                        "match_id": match["match_id"],
                        "match_num": match["match_num"],
                        "league": match["league"],
                        "home_team": match["home_team"],
                        "away_team": match["away_team"],
                        "match_date": match["match_date"],
                        "match_time": match["match_time"],
                        "pool": pool_code,
                        "goal_line": goal_line if pool_code == "HHAD" else 0,
                        "goal_line_str": match["goal_line_str"] if pool_code == "HHAD" else "",
                        "code": code,
                        "label": (
                            f"({match['goal_line_str']}){label_lookup[code]}"
                            if pool_code == "HHAD"
                            else label_lookup[code]
                        ),
                        "odds": round(float(odds), 2),
                        "model_prob": round(p_mod, 4),
                        "market_prob": round(p_mkt, 4),
                        "ev": round(ev, 4),
                        "edge": round(edge, 4),
                        "confidence": conf,
                        "value_score": value_score,
                        "kelly_pct": kelly_pct,
                        "kelly_stake": round(bankroll * kelly_pct, 1),
                        "single_allowed": single_ok,
                    }
                )
            items.sort(key=lambda x: x["ev"], reverse=True)
            return items

        ttg_labels = {k: lbl for k, lbl in TTG_KEYS}
        crs_labels = {k: lbl for k, lbl in ALL_CRS_KEYS}
        hafu_labels = {k: lbl for k, lbl in HAFU_KEYS}

        evaluated_pools = {
            "HAD": _build_options("HAD", had_odds, had_final, had_mkt, HAD_LABELS),
            "HHAD": _build_options("HHAD", hhad_odds, hhad_final, hhad_mkt, HHAD_LABELS),
            "TTG": _build_options("TTG", ttg_odds, ttg_final, ttg_mkt, ttg_labels),
            "CRS": _build_options("CRS", crs_odds, crs_final, crs_mkt, crs_labels),
            "HAFU": _build_options("HAFU", hafu_odds, hafu_final, hafu_mkt, hafu_labels),
        }

        # Pick top recommendations per match (1 primary safe/main pick + 1 best high-EV pick across all 5 pools)
        main_candidates = evaluated_pools["HAD"] + evaluated_pools["HHAD"]
        all_candidates = (
            evaluated_pools["HAD"]
            + evaluated_pools["HHAD"]
            + evaluated_pools["TTG"]
            + evaluated_pools["CRS"]
            + evaluated_pools["HAFU"]
        )

        primary_pick = (
            max(main_candidates, key=lambda x: x["model_prob"] * 0.55 + x["ev"] * 0.45)
            if main_candidates
            else (all_candidates[0] if all_candidates else None)
        )
        best_value_pick = (
            max(all_candidates, key=lambda x: x["ev"] * (0.4 + 0.6 * min(1.0, x["model_prob"] * 3.0)))
            if all_candidates
            else None
        )
        top_scores = sorted(evaluated_pools["CRS"], key=lambda x: x["model_prob"], reverse=True)[:4]

        # Build human-readable key signal badges
        signals: List[str] = []
        if abs(fund["form_index"]) >= 0.18:
            signals.append(f"{'主队' if fund['form_index'] > 0 else '客队'}基本面占优({fund['form_index']:+.2f})")
        if move["has_move"] and move["steam_mag"] >= 0.015:
            side_txt = {"H": "主胜", "D": "平局", "A": "客胜"}.get(move["steam_side"], "")
            signals.append(f"临场降水→{side_txt}({move['steam_mag']*100:+.1f}%)")
        if lam_h + lam_a >= 3.1:
            signals.append(f"大球预期({lam_h+lam_a:.2f}球)")
        elif lam_h + lam_a <= 2.15:
            signals.append(f"小球防守战({lam_h+lam_a:.2f}球)")
        if ext.get("available"):
            best_ext_k = max(ext["jc_vs_ext_edge"], key=lambda k: ext["jc_vs_ext_edge"][k]) if ext.get("jc_vs_ext_edge") else None
            if best_ext_k and ext["jc_vs_ext_edge"][best_ext_k] > 0.02:
                signals.append(f"相对外围高估({HAD_LABELS[best_ext_k]}+{ext['jc_vs_ext_edge'][best_ext_k]*100:.1f}%)")
        if abs(intel_diff) >= 0.12:
            signals.append(f"情报倾向{'主队' if intel_diff > 0 else '客队'}({intel_diff:+.2f})")
        if abs(manual_bias) >= 0.05:
            signals.append(f"人工微调({manual_bias:+.2f})")
        if (pool_flags.get("HAD") or {}).get("single") or (pool_flags.get("HHAD") or {}).get("single"):
            signals.append("支持单关")

        return {
            **match,
            "override": ov,
            "analysis": {
                "lambda_home": round(lam_h, 3),
                "lambda_away": round(lam_a, 3),
                "expected_total_goals": round(lam_h + lam_a, 2),
                "match_stability": match_stability,
                "signals": signals,
                "return_rates": {
                    "HAD": round(had_rr, 4),
                    "HHAD": round(hhad_rr, 4),
                    "TTG": round(ttg_rr, 4),
                    "CRS": round(crs_rr, 4),
                    "HAFU": round(hafu_rr, 4),
                },
                "formula_breakdown": {
                    "lam_h_market": round(lam_h_mkt, 3),
                    "lam_a_market": round(lam_a_mkt, 3),
                    "lam_h_stat": fund["lam_h_stat"],
                    "lam_a_stat": fund["lam_a_stat"],
                    "net_shift": round(net_shift, 4),
                    "fundamentals": fund,
                    "odds_movement": move,
                    "external_odds": ext,
                    "intel_diff": round(intel_diff, 3),
                    "manual_bias": round(manual_bias, 3),
                    "tempo_bias": round(tempo_bias, 3),
                    "crs_implied_had": {k: round(v, 4) for k, v in crs_implied_had.items()},
                    "had_dc_raw": {k: round(v, 4) for k, v in had_dc.items()},
                    "had_market": {k: round(v, 4) for k, v in had_mkt.items()},
                    "had_final": {k: round(v, 4) for k, v in had_final.items()},
                },
                "pools": evaluated_pools,
                "primary_pick": primary_pick,
                "best_value_pick": best_value_pick,
                "top_scores": top_scores,
            },
        }
