"""De-bloated low-odds risk checks with v4.3 goal-tempo split (>=3.2 shootout vs <3.2 tight)."""
from math import isfinite


def radar(match):
    pools = match["analysis"]["pools"]
    options = pools.get("HAD") or []
    if len(options) != 3:
        return None
    fav = min(options, key=lambda x: x["odds"])
    if fav["code"] not in ("H", "A") or not 1 < fav["odds"] <= 1.72:
        return None
    side, other = ("home", "away") if fav["code"] == "H" else ("away", "home")
    f = match.get("fusion") or {}
    fd = match.get("fundamentals") or {}
    same = f.get("same_odds_detail") or {}
    exp_goals = float((match.get("analysis") or {}).get("expected_total_goals") or 2.70)
    tempo_shootout = exp_goals >= 3.20
    reasons = []

    def flag(points, reason):
        reasons.append(dict(points=points, reason=reason))

    # Empirical 376-match audit: >=3.20 shootout favorites win 67.7% & cover -1 44.1% (+11.5% vs <3.20).
    # Do not apply generic low-scoring same-odds upset penalties to shootout favorites.
    cohort = (same.get("cohorts") or {}).get("all") or {}
    if not tempo_shootout and cohort.get("n", 0) >= 40 and cohort.get("rates"):
        rate = cohort["rates"][0 if side == "home" else 2]
        gap = fav.get("market_prob", 0.0) - rate
        if gap >= .055 - 1e-10:
            flag(30, f"同赔{cohort['n']}场，热门胜率{rate:.1%}，显著低于市场{fav['market_prob']:.1%}")
        elif gap >= .035 - 1e-10:
            flag(20, f"同赔{cohort['n']}场，热门胜率{rate:.1%}，低于市场{fav['market_prob']:.1%}")

    inj = fd.get("injuries") or {}
    if inj.get("available"):
        own, rival = inj[side+"_summary"], inj[other+"_summary"]
        if own["key_gk_out"]:
            flag(32, "主力门将缺阵")
        elif own["impact_score"] - rival["impact_score"] >= 1:
            flag(24, "主力伤停折损比对手高至少 1 分")

    if side == "away":
        for k, label in (("venue10", "主队主场"), ("h2h", "主队交锋")):
            record = (fd.get("records") or {}).get(k) or {}
            if record.get("n", 0) >= 3 and (record.get("home_unbeaten") or 0) >= .65:
                flag(22, f"{label}{record['n']}场 {record['home_wdl']}")
                break

    strength = f.get("strength_detail") or {}
    try:
        conceded = float((fd.get("goals_10") or {}).get(side+"_ga"))
    except (ValueError, TypeError):
        conceded = None
    if strength.get("available") and strength[side+"_elo"] - strength[other+"_elo"] < 65:
        flag(25, "热门方 Elo 领先不足 65 分")
    elif conceded is not None and isfinite(conceded) and conceded >= 1.8:
        flag(25, f"近况场均失球 {conceded:g}")

    if fav.get("market_prob") and fav.get("model_prob") and (fav["market_prob"] - fav["model_prob"]) >= .035:
        flag(18, "多源融合概率显著低于盘口预期")

    # v5.0 External Intelligence Risk Signals (bounded & additive)
    # Note: Sporttery 14% vig naturally compresses favorite odds ~3.5-4.5% vs 5% vig international books;
    # require >= 6.0% gap so only genuine cross-market fading triggers a trap warning.
    ext = match.get("external") or {}
    ext_had = (ext.get("ext_odds") or {}).get("p_ext_had")
    if isinstance(ext_had, list) and len(ext_had) == 3:
        ext_fav_p = float(ext_had[0 if side == "home" else 2])
        if fav.get("market_prob") and (float(fav["market_prob"]) - ext_fav_p) >= .060:
            flag(12, f"外盘胜率 {ext_fav_p:.1%} 显著低于体彩 {fav['market_prob']:.1%}（外盘看淡）")

    fat = ext.get("fatigue") or {}
    if fat.get("available") and fat.get("fatigued_side") == fav["code"]:
        own_r = fat.get(side + "_rest_days")
        oth_r = fat.get(other + "_rest_days")
        if own_r is not None and own_r <= 3 and (oth_r is None or (oth_r - own_r) >= 2):
            flag(10, f"热门方魔鬼赛程疲劳（{fat.get('summary') or f'仅休{own_r}天'}）")

    xg_blk = ext.get("xg_proxy") or {}
    if xg_blk.get("available") and isinstance(xg_blk.get(side), dict):
        own_xg = xg_blk[side]
        if float(own_xg.get("luck_total") or 0.0) >= 2.2 and float(own_xg.get("xg_net") or 0.0) < 0.0:
            flag(10, f"近{own_xg.get('n', 3)}场射门质量虚高（实际比预期多进 +{own_xg['luck_total']:.1f} 球）")

    score = sum(item["points"] for item in reasons)
    return dict(fav_side=fav["code"], team=match[side+"_team"], odds=fav["odds"],
                trap_score=score, level="HIGH" if score >= 42 else "MEDIUM" if score >= 20 else "LOW",
                tempo_shootout=tempo_shootout, exp_goals=round(exp_goals, 2),
                reasons=reasons)
