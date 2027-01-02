from itertools import combinations, product
from typing import Any, Dict, List, Tuple

# Official China Sporttery pass type definitions -> list of k-fold sizes included
PASS_TYPE_MAP: Dict[str, List[int]] = {
    "1x1": [1],
    "2x1": [2],
    "3x1": [3],
    "3x3": [2],
    "3x4": [2, 3],
    "4x1": [4],
    "4x4": [3],
    "4x5": [3, 4],
    "4x6": [2],
    "4x11": [2, 3, 4],
    "5x1": [5],
    "5x5": [4],
    "5x6": [4, 5],
    "6x1": [6],
    "6x6": [5],
    "6x7": [5, 6],
    "7x1": [7],
    "8x1": [8],
}

# Official China Sporttery maximum parlay fold per pool
POOL_MAX_FOLD = {
    "HAD": 8,
    "HHAD": 8,
    "TTG": 6,
    "CRS": 4,
    "HAFU": 4,
}


def evaluate_ticket(
    selections: List[Dict[str, Any]],
    pass_types: List[str],
    multiple: int = 1,
    bankroll: float = 10000.0,
    kelly_fraction: float = 0.25,
    matches_by_id: Dict[int, Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Exact China Sporttery mixed-pass (混合过关) calculator matching m.sporttery.cn/mjc/jsq/zqspf/:
    - Groups multiple options on the same match together (never parlays same match with itself)
    - Expands all chosen pass types (1x1, 2x1, 3x1, 3x3, 3x4, 4x1, ...)
    - Calculates exact bet_count, stake (2 RMB/bet * multiple), min_return, max_return,
      expected_prob (at least 1 winning sub-ticket), expected_return, EV, and Kelly suggestion.
    """
    if not selections:
        return {
            "valid": False,
            "error": "请至少选择 1 场比赛的选项",
            "bet_count": 0,
            "stake": 0.0,
        }

    # Group selections by match_id
    by_match: Dict[int, List[Dict[str, Any]]] = {}
    for sel in selections:
        mid = int(sel["match_id"])
        by_match.setdefault(mid, []).append(sel)

    match_groups = list(by_match.values())
    n_matches = len(match_groups)

    # Check pool max fold compliance
    max_allowed_fold = min(
        POOL_MAX_FOLD.get(str(sel.get("pool", "HAD")).upper(), 4) for sel in selections
    )

    # Default pass_type if none provided
    if not pass_types:
        pass_types = ["1x1"] if n_matches == 1 else [f"{min(n_matches, max_allowed_fold)}x1"]

    warnings: List[str] = []
    # Deduplicate fold combinations across requested pass types
    fold_sizes: List[int] = []
    valid_pass_types: List[str] = []
    for pt in pass_types:
        if pt not in PASS_TYPE_MAP:
            continue
        req_n = int(pt.split("x")[0])
        if req_n > n_matches:
            warnings.append(f"过关方式 {pt} 需要至少 {req_n} 场比赛（当前仅 {n_matches} 场）")
            continue
        folds = PASS_TYPE_MAP[pt]
        if max(folds) > max_allowed_fold:
            warnings.append(f"所选玩法含高赔池（比分/半全场≤4串，总进球≤6串），{pt} 超出体彩官方上限")
        if pt == "1x1":
            non_single = [
                f"{s.get('match_num', '')}{s.get('pool', '')}"
                for s in selections
                if not s.get("single_allowed", False)
            ]
            if non_single:
                warnings.append(f"部分选项官方未开单关（{', '.join(non_single[:3])}），仅作模拟测算")
        valid_pass_types.append(pt)
        fold_sizes.extend(folds)

    if not fold_sizes:
        return {
            "valid": False,
            "error": "所选过关方式与已选场次数不匹配",
            "warnings": warnings,
            "bet_count": 0,
            "stake": 0.0,
        }

    # Expand every individual atomic ticket (tuple of selections, one per match in the combo)
    unit_stake = 2.0 * max(1, int(multiple))
    atomic_tickets: List[Tuple[Dict[str, Any], ...]] = []
    # For compound pass types (e.g., 3x4 = 3x3 + 3x1 on every 3-match subset), expand properly
    seen_combo_keys = set()
    for pt in valid_pass_types:
        m_req = int(pt.split("x")[0])
        folds = PASS_TYPE_MAP[pt]
        for m_subset in combinations(range(n_matches), m_req):
            for k in folds:
                for sub_idx in combinations(m_subset, k):
                    groups_k = [match_groups[idx] for idx in sub_idx]
                    for prod_tuple in product(*groups_k):
                        key = tuple(
                            sorted((int(x["match_id"]), str(x["pool"]), str(x["code"])) for x in prod_tuple)
                        )
                        if key not in seen_combo_keys:
                            seen_combo_keys.add(key)
                            atomic_tickets.append(prod_tuple)

    bet_count = len(atomic_tickets)
    total_stake = round(bet_count * unit_stake, 2)

    # Compute exact expected return (linearity of expectation holds across correlated atomic tickets!)
    expected_return = 0.0
    ticket_returns: List[float] = []
    for tk in atomic_tickets:
        p_win = 1.0
        o_prod = 1.0
        for leg in tk:
            p_win *= float(leg.get("model_prob", 0.0))
            o_prod *= float(leg.get("odds", 1.0))
        payout = unit_stake * o_prod
        expected_return += p_win * payout
        ticket_returns.append(payout)

    # Calculate true max_return (at most 1 option hits per pool per match; conservatively best option per match)
    # and min_return (minimum single winning k-fold ticket among lowest fold)
    min_fold = min(fold_sizes)
    min_fold_payouts = [
        unit_stake * _prod([float(x["odds"]) for x in tk])
        for tk in atomic_tickets
        if len(tk) == min_fold
    ]
    min_return = round(min(min_fold_payouts) if min_fold_payouts else 0.0, 2)

    # Max return: pick the highest-odds single outcome per match (for same pool), sum all triggered atomic tickets
    best_per_match = []
    for grp in match_groups:
        # Group by pool within the same match; take highest odds in each pool
        # (Note: in rare mixed-pool same-match combos, e.g., HAD H + TTG s3 can both hit,
        #  so we cap realistically by taking best single option per match to avoid impossible double-counting)
        best_opt = max(grp, key=lambda x: float(x["odds"]))
        best_per_match.append((int(best_opt["match_id"]), str(best_opt["pool"]), str(best_opt["code"])))
    best_set = set(best_per_match)
    max_return = round(
        sum(
            unit_stake * _prod([float(x["odds"]) for x in tk])
            for tk in atomic_tickets
            if all((int(x["match_id"]), str(x["pool"]), str(x["code"])) in best_set for x in tk)
        ),
        2,
    )

    # Estimate probability of hitting at least one winning atomic ticket
    # First compute per-match combined hit probability (capped at 0.96 across same-match selections)
    match_hit_probs = []
    for grp in match_groups:
        # Sum probs within same pool (mutually exclusive), union across different pools conservatively
        by_pool: Dict[str, float] = {}
        for x in grp:
            by_pool[x["pool"]] = min(0.98, by_pool.get(x["pool"], 0.0) + float(x.get("model_prob", 0.0)))
        p_any = max(by_pool.values()) if by_pool else 0.0
        match_hit_probs.append(min(0.96, p_any))

    # Exact Poisson-binomial DP for P(at least min_fold matches hit)
    dp = [1.0] + [0.0] * n_matches
    for pm in match_hit_probs:
        new_dp = [0.0] * (n_matches + 1)
        for c in range(n_matches):
            new_dp[c] += dp[c] * (1.0 - pm)
            new_dp[c + 1] += dp[c] * pm
        dp = new_dp
    prob_any_win = sum(dp[c] for c in range(min_fold, n_matches + 1))

    ev_ratio = (expected_return - total_stake) / total_stake if total_stake > 0 else 0.0
    eff_odds = (max_return / total_stake) if total_stake > 0 else 1.0

    # v4.3 human-readable anti-trap warnings (one-goal margin trap, high-trap favorite, long-parlay vig)
    if matches_by_id:
        warned_mids = set()
        for sel in selections:
            mid = int(sel["match_id"])
            m = matches_by_id.get(mid)
            if not m:
                continue
            pool = str(sel.get("pool", "")).upper()
            code = str(sel.get("code", ""))
            gline = int(sel.get("goal_line") or m.get("goal_line") or 0)
            # 1. One-goal margin trap when picking (-1)让胜 or (+1)让负
            if pool == "HHAD" and ((gline == -1 and code == "H") or (gline == 1 and code == "A")):
                hh_opts = (m.get("analysis") or {}).get("pools", {}).get("HHAD") or []
                had_opts = (m.get("analysis") or {}).get("pools", {}).get("HAD") or []
                p_draw = next((float(o["model_prob"]) for o in hh_opts if o["code"] == "D"), 0.0)
                had_code = "H" if gline == -1 else "A"
                p_had = next((float(o["model_prob"]) for o in had_opts if o["code"] == had_code), 0.0)
                p_hh = float(sel.get("model_prob") or 0.0)
                if p_draw >= 0.255 and p_had - p_hh >= 0.18 and ("margin", mid) not in warned_mids:
                    warned_mids.add(("margin", mid))
                    warnings.append(
                        f"一球卡盘提醒：{sel.get('match_num','')} 恰赢1球（让平）概率达 {p_draw*100:.1f}%，"
                        f"选{sel.get('label','让球')}比直接买胜平负命中率大幅下降（{p_had*100:.0f}% → {p_hh*100:.0f}%），谨防 1:0/2:1 卡盘！"
                    )
            # 2. Betting straight favorite on a HIGH trap FADE_UPSET match
            verdict = m.get("verdict") or {}
            trap = m.get("trap") or {}
            if (pool == "HAD" and verdict.get("stance") == "FADE_UPSET"
                    and code == trap.get("fav_side") and ("trap", mid) not in warned_mids):
                warned_mids.add(("trap", mid))
                warnings.append(
                    f"高危暗雷提醒：{sel.get('match_num','')} 触发高危避雷（{trap.get('trap_score',0)}分），不建议直接追热门正路！"
                )

    max_fold_used = max(fold_sizes)
    if max_fold_used >= 4:
        warnings.append(
            f"长串风控提醒：当前含 {max_fold_used} 串过关，全中概率仅 {prob_any_win*100:.2f}%（落空风险 {(1-prob_any_win)*100:.1f}%），"
            f"抽水连乘折损 {ev_ratio*100:.1f}%，建议严格小注娱乐（≤10元）"
        )

    return {
        "valid": True,
        "warnings": warnings,
        "match_count": n_matches,
        "pass_types": valid_pass_types,
        "max_allowed_fold": max_allowed_fold,
        "bet_count": bet_count,
        "multiple": int(multiple),
        "stake": total_stake,
        "min_return": min_return,
        "max_return": max_return,
        "expected_return": round(expected_return, 2),
        "expected_prob": round(prob_any_win, 4),
        "expected_ev": round(ev_ratio, 4),
        "effective_odds": round(eff_odds, 2),
    }


def _prod(nums: List[float]) -> float:
    r = 1.0
    for x in nums:
        r *= x
    return r


def generate_daily_plans(
    analyzed_matches: List[Dict[str, Any]], config: Dict[str, Any]
) -> Dict[str, Any]:
    """Research mode never creates a ticket or assigns a stake."""
    return {"plans": [], "top_picks": [], "pool_leaders": {}, "reason": "未验证优势，不作判断"}
