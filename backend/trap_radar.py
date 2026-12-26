"""Five independent checks. Missing evidence does not earn points."""
from math import isfinite


def radar(match):
    pools = match["analysis"]["pools"]
    options = pools.get("HAD") or []
    if len(options) != 3:
        return None
    fav = min(options, key=lambda x: x["odds"])
    if fav["code"] not in ("H", "A") or not 1 < fav["odds"] <= 1.68:
        return None
    side, other = ("home", "away") if fav["code"] == "H" else ("away", "home")
    f = match.get("fusion") or {}
    fd = match.get("fundamentals") or {}
    same = f.get("same_odds_detail") or {}
    reasons = []

    def flag(points, reason):
        reasons.append(dict(points=points, reason=reason))

    cohort = (same.get("cohorts") or {}).get("all") or {}
    if cohort.get("n", 0) >= 30 and cohort.get("rates"):
        rate = cohort["rates"][0 if side == "home" else 2]
        if fav["market_prob"] - rate >= .02 - 1e-10:
            flag(28, f"同赔{cohort['n']}场，热门胜率{rate:.1%}，低于市场{fav['market_prob']:.1%}")
    line = (same.get("hhad_same_line") or {}).get("raw_probs") or {}
    draw = next((x["model_prob"] for x in pools.get("HHAD", []) if x["code"] == "D"), 0.)
    if line.get("D", 0.) >= .255 or draw >= .245:
        goals = abs(match.get("goal_line") or 0)
        if goals:
            flag(22, f"让平偏高，恰好净胜{goals}球")
    inj = fd.get("injuries") or {}
    if inj.get("available"):
        own, rival = inj[side+"_summary"], inj[other+"_summary"]
        if own["key_gk_out"]:
            flag(30, "主力门将缺阵")
        elif own["impact_score"] - rival["impact_score"] >= 1:
            flag(25, "主力伤停折损比对手高至少 1 分")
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
    if strength.get("available") and strength[side+"_elo"] - strength[other+"_elo"] < 75:
        flag(25, "热门方 Elo 领先不足 75 分")
    elif conceded is not None and isfinite(conceded) and conceded >= 1.8:
        flag(25, f"近况场均失球 {conceded:g}")
    score = sum(item["points"] for item in reasons)
    return dict(fav_side=fav["code"], team=match[side+"_team"], odds=fav["odds"],
                trap_score=score, level="HIGH" if score >= 45 else "MEDIUM" if score >= 25 else "LOW",
                reasons=reasons)
