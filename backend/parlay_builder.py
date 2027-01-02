"""
v5.0 Smart Budget & Fault-Tolerant Parlay Builder (「以小博大智能配单器」).

Automatically constructs clean, anti-trap 5x1, 6x1, and fault-tolerant 5x6/4x5 tickets
from live v5.0 matches while enforcing strict risk hygiene:
  1. Never includes mosquito odds (< 1.25) that add upset risk for negligible payout gain.
  2. Never includes FADE_UPSET straight favorites, PAUSED matches, or GK-out favorites.
  3. Never includes one-goal margin trap handicaps (让平 >= 25.5% & prob drop >= 18%).
  4. Rewards external-market positive CLV alignment and four-dimensional TTG resonance.
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .optimizer import evaluate_ticket
from .verdict import judge_match


def _is_one_goal_trap(m: Dict[str, Any], opt: Dict[str, Any]) -> bool:
    if str(opt.get("pool", "")).upper() != "HHAD":
        return False
    code = str(opt.get("code", ""))
    gline = int(opt.get("goal_line") or m.get("goal_line") or 0)
    if not ((gline == -1 and code == "H") or (gline == 1 and code == "A")):
        return False
    hh_opts = (m.get("analysis") or {}).get("pools", {}).get("HHAD") or []
    had_opts = (m.get("analysis") or {}).get("pools", {}).get("HAD") or []
    p_draw = next((float(o["model_prob"]) for o in hh_opts if o["code"] == "D"), 0.0)
    had_code = "H" if gline == -1 else "A"
    p_had = next((float(o["model_prob"]) for o in had_opts if o["code"] == had_code), 0.0)
    p_hh = float(opt.get("model_prob") or 0.0)
    return p_draw >= 0.255 and (p_had - p_hh) >= 0.18


def _pool_allup_ready(m: Dict[str, Any], pool: str) -> bool:
    flags = (m.get("pool_flags") or {}).get(pool) or {}
    return flags.get("status") == "Selling" and bool(flags.get("all_up"))


def _best_single_candidate(m: Dict[str, Any]) -> Optional[Tuple[float, Dict[str, Any], str]]:
    """Return (score, option_dict, reason_tag) for the best clean single-pick leg on match m."""
    verdict = m.get("verdict") or judge_match(m, True)
    stance = verdict.get("stance")
    if stance == "PAUSED":
        return None
    trap = m.get("trap") or {}
    inj = (m.get("fundamentals") or {}).get("injuries") or {}
    ext = m.get("external") or {}
    clv_edges = (ext.get("clv") or {}).get("edges") or {}

    cands: List[Tuple[float, Dict[str, Any], str]] = []

    # 1. Recommended verdict leg (LEAN_STRAIGHT, FADE_UPSET counter, or HHAD_ONLY)
    rec = verdict.get("recommended")
    if isinstance(rec, dict) and _pool_allup_ready(m, rec.get("pool", "")):
        odds = float(rec.get("odds") or 0.0)
        prob = float(rec.get("model_prob") or 0.0)
        ev = float(rec.get("ev") or -0.5)
        if odds >= 1.28 and prob >= 0.43 and ev >= -0.11 and not _is_one_goal_trap(m, rec):
            bonus = 0.08 if stance == "LEAN_STRAIGHT" else (0.05 if stance == "FADE_UPSET" else 0.02)
            clv_b = max(-0.03, min(0.05, float(clv_edges.get(rec.get("code", ""), 0.0)))) if rec.get("pool") == "HAD" else 0.0
            sc = prob + 0.35 * max(-0.15, ev) + bonus + clv_b
            tag = verdict.get("badge") or "主推单选"
            cands.append((sc, rec, tag))

    # 2. Clean high-probability HAD or受让 HHAD options (when not colliding with FADE_UPSET/SKIP_OVERHEATED fav)
    if _pool_allup_ready(m, "HAD") and stance not in ("FADE_UPSET", "SKIP_OVERHEATED", "SHOOTOUT_WATCH"):
        for opt in (m.get("analysis") or {}).get("pools", {}).get("HAD") or []:
            odds = float(opt.get("odds") or 0.0)
            prob = float(opt.get("model_prob") or 0.0)
            ev = float(opt.get("ev") or -0.5)
            side = "home" if opt.get("code") == "H" else ("away" if opt.get("code") == "A" else "")
            if side and (inj.get(side + "_summary") or {}).get("key_gk_out"):
                continue
            if 1.32 <= odds <= 2.35 and prob >= 0.48 and ev >= -0.09:
                clv_b = max(-0.03, min(0.05, float(clv_edges.get(opt.get("code", ""), 0.0))))
                sc = prob + 0.35 * max(-0.15, ev) + clv_b
                cands.append((sc, opt, "稳健胜平负"))

    if _pool_allup_ready(m, "HHAD"):
        for opt in (m.get("analysis") or {}).get("pools", {}).get("HHAD") or []:
            odds = float(opt.get("odds") or 0.0)
            prob = float(opt.get("model_prob") or 0.0)
            ev = float(opt.get("ev") or -0.5)
            if _is_one_goal_trap(m, opt):
                continue
            # Prefer solid受让 covers (p >= 49%, odds 1.45~2.35, clean EV >= -9.5%)
            if 1.45 <= odds <= 2.35 and prob >= 0.49 and ev >= -0.095:
                # Never pick favorite deep cover if match is HIGH trap
                if trap.get("level") == "HIGH" and opt.get("code") == trap.get("fav_side"):
                    continue
                sc = prob + 0.35 * max(-0.15, ev) + 0.01
                cands.append((sc, opt, "受让稳胆"))

    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0]


def _best_ttg_double(m: Dict[str, Any]) -> Optional[Tuple[float, List[Dict[str, Any]], float, str]]:
    """Return (score, top2_opts, top2_prob, pair_label) for a high-concentration TTG double-pick."""
    if not _pool_allup_ready(m, "TTG"):
        return None
    verdict = m.get("verdict") or judge_match(m, True)
    if verdict.get("stance") == "PAUSED":
        return None
    ttg = sorted(
        (o for o in ((m.get("analysis") or {}).get("pools", {}).get("TTG") or [])
         if isinstance(o.get("model_prob"), (int, float)) and float(o.get("odds") or 0) > 1.0),
        key=lambda x: (-float(x["model_prob"]), -float(x.get("ev") or -1.0)),
    )
    if len(ttg) < 2:
        return None
    top2 = ttg[:2]
    top2_p = float(top2[0]["model_prob"]) + float(top2[1]["model_prob"])
    if top2_p < 0.465:
        return None
    avg_ev = (float(top2[0]["model_prob"]) * float(top2[0]["odds"]) + float(top2[1]["model_prob"]) * float(top2[1]["odds"])) / 2.0 - 1.0
    nums = sorted(int(o["code"][1:]) for o in top2)
    pair_label = f"{nums[0]}~{nums[1]}{'+' if nums[1] == 7 else ''}球" if nums[1] == nums[0] + 1 else "/".join(o["label"] for o in top2)
    # Bonus if external O/U or xG agrees with our expected goals
    ext = m.get("external") or {}
    ext_mu = (ext.get("ext_odds") or {}).get("ext_mu_total")
    exp_g = float((m.get("analysis") or {}).get("expected_total_goals") or 2.70)
    agree_bonus = 0.02 if (ext_mu is not None and abs(float(ext_mu) - exp_g) <= 0.35) else 0.0
    return (top2_p + 0.15 * max(-0.25, avg_ev) + agree_bonus, top2, round(top2_p, 4), pair_label)


def _format_plan(
    key: str,
    tag: str,
    title: str,
    subtitle: str,
    pass_types: List[str],
    entries: List[Tuple[Dict[str, Any], List[Dict[str, Any]], str]],
    by_id: Dict[int, Dict[str, Any]],
) -> Dict[str, Any]:
    entries_sorted = sorted(entries, key=lambda e: (e[0].get("match_date", ""), e[0].get("match_time", ""), e[0].get("match_id", 0)))
    legs = [o for _, opts, _ in entries_sorted for o in opts]
    ticket = evaluate_ticket(legs, pass_types, multiple=1, matches_by_id=by_id)
    summaries = []
    for m, opts, why in entries_sorted:
        if len(opts) == 1:
            o = opts[0]
            lbl = f"{o['label']} @{o['odds']:.2f}"
            prob = round(float(o["model_prob"]), 4)
        else:
            lbl = " + ".join(f"{o['label']}@{o['odds']:.2f}" for o in opts)
            prob = round(sum(float(o["model_prob"]) for o in opts), 4)
        summaries.append({
            "match_id": m["match_id"],
            "match_num": m["match_num"],
            "league": m["league"],
            "business_date": m["business_date"],
            "kickoff": f"{m['match_date'][5:]} {m['match_time'][:5]}",
            "home_team": m["home_team"],
            "away_team": m["away_team"],
            "pool": opts[0]["pool"],
            "label": lbl,
            "prob": prob,
            "reason": why,
        })
    return {
        "key": key,
        "tag": tag,
        "title": title,
        "subtitle": subtitle,
        "pass_types": pass_types,
        "bet_count": ticket["bet_count"],
        "stake": ticket["stake"],
        "min_return": ticket["min_return"],
        "max_return": ticket["max_return"],
        "hit_prob": ticket["expected_prob"],
        "miss_prob": round(1.0 - ticket["expected_prob"], 4),
        "expected_ev": ticket["expected_ev"],
        "warnings": ticket.get("warnings") or [],
        "legs": legs,
        "leg_summaries": summaries,
    }


def build_smart_parlays(
    matches: List[Dict[str, Any]],
    now_dt: datetime,
    target_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Build up to 4 clean anti-trap small-stake parlays (5x1 dual, 5x1 pure, 6x1 dual, fault-tolerant 5x6/4x5)."""
    eligible = []
    for m in matches:
        r = m.get("review") or {}
        if not r.get("latest") or not r.get("scheduled") or r.get("conflicts"):
            continue
        latest = datetime.fromisoformat(r["latest"])
        if latest <= now_dt < min(datetime.fromisoformat(r["scheduled"]), latest + timedelta(hours=24)):
            eligible.append(m)

    if not eligible:
        return []

    # Prefer target sales day if it has >= 5 eligible matches; otherwise span active window
    day_pool = [m for m in eligible if target_date and m.get("business_date") == target_date]
    if len(day_pool) < 5:
        first_day = min(m.get("business_date", "") for m in eligible)
        day_pool = [m for m in eligible if m.get("business_date") == first_day]
    working = day_pool if len(day_pool) >= 5 else eligible
    by_id = {int(m["match_id"]): m for m in eligible}

    singles: List[Tuple[float, Dict[str, Any], Dict[str, Any], str]] = []
    ttgs: List[Tuple[float, Dict[str, Any], List[Dict[str, Any]], float, str]] = []
    for m in working:
        sc_opt = _best_single_candidate(m)
        if sc_opt:
            singles.append((sc_opt[0], m, sc_opt[1], sc_opt[2]))
        ttg_opt = _best_ttg_double(m)
        if ttg_opt:
            ttgs.append((ttg_opt[0], m, ttg_opt[1], ttg_opt[2], ttg_opt[3]))

    # If single day doesn't yield enough clean candidates, expand to all active days
    if len(singles) < 5 and len(working) < len(eligible):
        seen_s = {m["match_id"] for _, m, _, _ in singles}
        seen_t = {m["match_id"] for _, m, _, _, _ in ttgs}
        for m in eligible:
            if m["match_id"] not in seen_s:
                sc_opt = _best_single_candidate(m)
                if sc_opt:
                    singles.append((sc_opt[0], m, sc_opt[1], sc_opt[2]))
            if m["match_id"] not in seen_t:
                ttg_opt = _best_ttg_double(m)
                if ttg_opt:
                    ttgs.append((ttg_opt[0], m, ttg_opt[1], ttg_opt[2], ttg_opt[3]))

    singles.sort(key=lambda x: x[0], reverse=True)
    ttgs.sort(key=lambda x: x[0], reverse=True)

    plans: List[Dict[str, Any]] = []

    def _assemble_dual(target_n: int) -> Optional[List[Tuple[Dict[str, Any], List[Dict[str, Any]], str]]]:
        chosen_ttg = ttgs[:2]
        ttg_mids = {m["match_id"] for _, m, _, _, _ in chosen_ttg}
        chosen_singles = [x for x in singles if x[1]["match_id"] not in ttg_mids][: max(0, target_n - len(chosen_ttg))]
        if len(chosen_ttg) + len(chosen_singles) < target_n:
            return None
        entries = [(m, [opt], why) for _, m, opt, why in chosen_singles]
        entries += [(m, opts, f"总进球{pair_lbl}") for _, m, opts, _, pair_lbl in chosen_ttg]
        return entries

    # 1. Dual-Core 5x1 (8 RMB / 4 bets)
    e5_dual = _assemble_dual(5)
    if e5_dual:
        plans.append(_format_plan(
            "smart_5x1_dual", "双核5串1", "以小博大 · 5串1（双核混双）",
            "自动剔除低性价比超低赔与一球卡盘，稳胆 + 王牌总进球双选",
            ["5x1"], e5_dual, by_id,
        ))

    # 2. Pure Single-Pick 5x1 (2 RMB / 1 bet, lowest vig!)
    if len(singles) >= 5:
        e5_pure = [(m, [opt], why) for _, m, opt, why in singles[:5]]
        plans.append(_format_plan(
            "smart_5x1_pure", "2元纯单5串1", "极简低抽水 · 5串1（2元1注）",
            "纯单选不翻倍本金，长串抽水折损显著低于复式",
            ["5x1"], e5_pure, by_id,
        ))

    # 3. Dual-Core 6x1 (8 RMB / 4 bets)
    e6_dual = _assemble_dual(6)
    if e6_dual:
        plans.append(_format_plan(
            "smart_6x1_dual", "冲奖6串1", "以小博大 · 6串1（高倍冲奖）",
            "精选 6 关零雷区组合，严格建议 8 元 1 倍娱乐",
            ["6x1"], e6_dual, by_id,
        ))

    # 4. Fault-Tolerant 5x6 (12 RMB / 6 bets, allows 1 miss!) or 4x5 (10 RMB / 5 bets)
    if len(singles) >= 5:
        e5_safe = [(m, [opt], why) for _, m, opt, why in singles[:5]]
        plans.append(_format_plan(
            "smart_5x6_safe", "容错5串6", "错1关也能中 · 容错 5串6（12元）",
            "包含 5 注 4串1 + 1 注 5串1，专治长串差一场全黑",
            ["5x6"], e5_safe, by_id,
        ))
    elif len(singles) >= 4:
        e4_safe = [(m, [opt], why) for _, m, opt, why in singles[:4]]
        plans.append(_format_plan(
            "smart_4x5_safe", "容错4串5", "错1关也能中 · 容错 4串5（10元）",
            "包含 4 注 3串1 + 1 注 4串1，容错保底不差一场全黑",
            ["4x5"], e4_safe, by_id,
        ))

    return plans
