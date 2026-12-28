"""Single non-contradictory pre-match stance shared by homepage, combos, and pools board."""
from typing import Any, Dict, Optional

OUTCOMES = ("主胜", "平局", "客胜")
CODES = "HDA"


def _ranked_pool(m: Dict[str, Any], pool: str):
    if (m.get("pool_flags") or {}).get(pool, {}).get("status") != "Selling":
        return []
    opts = (m.get("analysis") or {}).get("pools", {}).get(pool) or []
    return sorted(
        (o for o in opts if isinstance(o.get("model_prob"), (int, float)) and float(o.get("odds") or 0) > 1.0),
        key=lambda x: (-float(x["model_prob"]), -float(x.get("ev") or -1.0)),
    )


def counter_pick(m: Dict[str, Any], fav_code: str) -> Optional[Dict[str, Any]]:
    """Select the coherent anti-favorite option (+1/+2 handicap cover first, else HAD draw)."""
    hhad = _ranked_pool(m, "HHAD")
    gline = int(m.get("goal_line") or 0)
    if fav_code == "H" and gline < 0:
        opt = next((o for o in hhad if o["code"] == "A"), None)
        if opt:
            return opt
    elif fav_code == "A" and gline > 0:
        opt = next((o for o in hhad if o["code"] == "H"), None)
        if opt:
            return opt
    had = _ranked_pool(m, "HAD")
    return next((o for o in had if o["code"] == "D"), None)


def judge_match(m: Dict[str, Any], available: bool = True) -> Dict[str, Any]:
    """Produce exactly one actionable stance for a match so sections never contradict each other."""
    review = m.get("review") or {}
    had_opts = _ranked_pool(m, "HAD")
    hhad_opts = _ranked_pool(m, "HHAD")
    gline = int(m.get("goal_line") or 0)
    gline_str = m.get("goal_line_str") or (f"{gline:+d}" if gline else "0")

    if not available or review.get("conflicts") or (review.get("age") or 0) > 1440:
        reason = "赛前证据有冲突" if review.get("conflicts") else "盘口未更新或离线，暂停判断"
        return {
            "stance": "PAUSED",
            "badge": "暂停判断",
            "tone": "skip",
            "buy": False,
            "summary": reason,
            "recommended": None,
            "counter": None,
        }

    # Case 1: Official HAD not open, only HHAD + auxiliary pools selling (e.g. Porto -2)
    if not had_opts:
        top_hh = hhad_opts[0] if hhad_opts else None
        lbl_hh = top_hh.get("label") or top_hh.get("code", "让球")
        summary = (
            f"官方未开单胜平负，主推让球 {lbl_hh} @{top_hh['odds']:.2f}（率{top_hh['model_prob']*100:.0f}%）"
            if top_hh
            else "官方未开单胜平负"
        )
        return {
            "stance": "HHAD_ONLY",
            "badge": f"单开让球({gline_str})",
            "tone": "deep",
            "buy": bool(top_hh and top_hh.get("edge", 0.0) >= 0.012 and top_hh["model_prob"] >= 0.40),
            "summary": summary,
            "recommended": top_hh,
            "counter": None,
        }

    trap = m.get("trap") or {}
    trap_level = trap.get("level")
    fav_opt = min(had_opts, key=lambda x: float(x["odds"]))
    top_opt = had_opts[0]
    second_prob = had_opts[1]["model_prob"] if len(had_opts) > 1 else 0.0
    lead = float(top_opt["model_prob"]) - float(second_prob)
    mkt_top_p = float(top_opt.get("market_prob", top_opt["model_prob"]))
    edge = float(top_opt["edge"]) if "edge" in top_opt and top_opt["edge"] is not None else (float(top_opt["model_prob"]) - mkt_top_p)

    # Case 2: High trap -> hard veto straight favorite, pivot to anti-favorite handicap
    if trap_level == "HIGH":
        anti = counter_pick(m, trap.get("fav_side") or fav_opt["code"])
        anti_lbl = (anti.get("label") or anti.get("code", "防冷")) if anti else ""
        anti_txt = (
            f"反搏 {anti_lbl} @{anti['odds']:.2f}（率{anti['model_prob']*100:.0f}%）"
            if anti
            else "放弃不碰"
        )
        return {
            "stance": "FADE_UPSET",
            "badge": "禁正路·搏受让",
            "tone": "fade",
            "buy": bool(anti),
            "summary": f"热门 {trap.get('team','')} @{fav_opt['odds']:.2f} 触发高危暗雷，禁买正路，{anti_txt}",
            "recommended": anti,
            "counter": anti,
        }

    # Case 3: Medium trap OR overheated mosquito odds (<1.50 with negative model edge) -> skip completely
    if trap_level == "MEDIUM" or (float(top_opt["odds"]) < 1.50 and edge <= -0.015):
        return {
            "stance": "SKIP_OVERHEATED",
            "badge": "虚高不买",
            "tone": "skip",
            "buy": False,
            "summary": f"热门 @{top_opt['odds']:.2f} 赔率偏热且抽水折损重，正路无肉、搏冷依据不足，建议直接跳过",
            "recommended": None,
            "counter": None,
        }

    # Case 4: Check straight qualification (solid consensus OR mid-odds positive value edge)
    probs = (review.get("probabilities") or {})
    so_had = (probs.get("same_odds") or {}).get("HAD")
    st_had = (probs.get("strength_5y") or {}).get("HAD")
    top_idx = CODES.index(top_opt["code"])
    mkt_top_code = max(had_opts, key=lambda x: float(x["market_prob"]))["code"]
    corroborated = (
        (isinstance(st_had, list) and len(st_had) == 3 and st_had.index(max(st_had)) == top_idx)
        or (isinstance(so_had, list) and len(so_had) == 3 and so_had.index(max(so_had)) == top_idx)
    )

    solid_consensus = (
        top_opt["code"] == mkt_top_code
        and float(top_opt["model_prob"]) >= 0.55
        and lead >= 0.15 - 1e-9
        and edge >= -0.015
    )
    mid_odds_value = (
        1.58 <= float(top_opt["odds"]) <= 2.45
        and float(top_opt["model_prob"]) >= 0.45
        and lead >= 0.10 - 1e-9
        and edge >= 0.018
        and corroborated
    )

    top_lbl = top_opt.get("label") or top_opt.get("code", "首选")
    if solid_consensus or mid_odds_value:
        tag = "中赔正价值" if mid_odds_value and not solid_consensus else "正路可搏"
        return {
            "stance": "LEAN_STRAIGHT",
            "badge": tag,
            "tone": "good",
            "buy": True,
            "summary": f"无显著暗雷，{top_lbl} @{top_opt['odds']:.2f} 预计命中率 {top_opt['model_prob']*100:.1f}%",
            "recommended": top_opt,
            "counter": None,
        }

    # Case 5: Split / no-edge match -> watch / skip
    return {
        "stance": "SKIP_SPLIT",
        "badge": "胶着观望",
        "tone": "skip",
        "buy": False,
        "summary": f"最高项 {top_lbl} 仅 {top_opt['model_prob']*100:.0f}% 且无超额优势，盘面分歧大，建议观望",
        "recommended": None,
        "counter": None,
    }
