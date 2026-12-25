"""
Multi-Source Dynamic Weight Allocation & 5-Year Sporttery Fusion Engine.

Fuses 4 strictly causal, pre-match Sporttery data dimensions:
  1. Official Multi-Pool De-vigged Market Anchor (`market`)
  2. 5-Year Sporttery Empirical Same-Odds & Same-Structure Distribution (`same_odds`,
     dynamically gated by Kish effective sample size N_eff / (N_eff + kappa))
  3. 5-Year Chronological Team Strength Elo + Attack/Defense Dixon-Coles (`strength_5y`,
     dynamically gated by minimum historical games played by both teams)
  4. Intraday Opening->Current Odds Movement & Multi-Pool Goal Surface (`aux_surface`,
     dynamically gated by presence of live odds movement & TTG/CRS pools)

Unused weight from any low-sample or unavailable dimension automatically reallocates back to
the Market Anchor, preventing small-sample overconfidence while allowing high-evidence historical
biases (draw skew, single-bet flag bias, league home-advantage skew, team strength) to act on
both the front-page Daily Recommendation and all 5 playable pools.
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from . import history_db as hdb
from .quant_engine import (
    ALL_CRS_KEYS,
    HAD_LABELS,
    HAFU_KEYS,
    HHAD_LABELS,
    TTG_KEYS,
    _kelly_fraction_calc,
    _shannon_certainty,
    build_dc_score_matrix,
    build_hafu_probs,
    matrix_to_crs,
    matrix_to_had,
    matrix_to_hhad,
    matrix_to_ttg,
)

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_FILE = ROOT / "study-20261225" / "fusion-5y-weights.json"

DEFAULT_LEARNED = {
    "kernel_params": {
        "sigma": 0.032,
        "struct_boost": 1.85,
        "single_boost": 1.45,
        "league_boost": 1.75,
        "half_life_days": 730.0,
        "shrink_kappa": 55.0,
        "tight_tol": 0.025,
    },
    "allocation": {
        "mode": "linear",
        "temp": 1.0,
        "shrink_kappa": 55.0,
        "base_weights": {
            "w_market": 0.56,
            "w_same_odds": 0.20,
            "w_strength_5y": 0.12,
            "w_aux_surface": 0.12,
        },
    },
}


@lru_cache(maxsize=1)
def load_learned_spec() -> Dict[str, Any]:
    if WEIGHTS_FILE.exists():
        try:
            return json.loads(WEIGHTS_FILE.read_text("utf8"))
        except Exception:
            pass
    return DEFAULT_LEARNED


def reload_learned_spec() -> Dict[str, Any]:
    load_learned_spec.cache_clear()
    return load_learned_spec()


def resolve_base_weights(config: Optional[Dict[str, Any]] = None) -> Tuple[float, float, float, float]:
    """
    Derive normalized 4-source base capacity weights (w_mkt, w_same, w_str, w_aux)
    anchored at the walk-forward learned optimum (0.80, 0.08, 0.08, 0.04) when user
    sliders are at their defaults, while responding smoothly to user slider changes.
    """
    spec = load_learned_spec()["allocation"]["base_weights"]
    cfg = config or {}
    opt_mkt = float(spec.get("w_market", 0.80))
    opt_same = float(spec.get("w_same_odds", 0.08))
    opt_str = float(spec.get("w_strength_5y", 0.08))
    opt_aux = float(spec.get("w_aux_surface", 0.04))

    # Scale w_mkt around learned 0.80 relative to QuantEngine's default slider 0.45
    slider_mkt = float(cfg.get("w_market", 0.45))
    w_mkt = opt_mkt * (slider_mkt / 0.45) if "w_fusion_market" not in cfg else float(cfg["w_fusion_market"])
    w_same = float(cfg.get("w_same_odds", opt_same))
    w_str = float(cfg.get("w_strength_5y", opt_str))
    if "w_aux_surface" in cfg:
        w_aux = float(cfg["w_aux_surface"])
    else:
        move_form = float(cfg.get("w_odds_move", 0.08)) + float(cfg.get("w_form", 0.14))
        w_aux = opt_aux * (move_form / 0.22)

    tot = max(1e-6, w_mkt + w_same + w_str + w_aux)
    return (w_mkt / tot, w_same / tot, w_str / tot, w_aux / tot)


def allocate_and_fuse(
    p_mkt: List[float],
    p_same_raw: List[float],
    n_eff: float,
    p_str: List[float],
    rel_str: float,
    p_aux: List[float],
    rel_aux: float,
    base_weights: Tuple[float, float, float, float],
    kappa: float = 55.0,
    mode: str = "linear",
    temp: float = 1.0,
) -> Tuple[List[float], Dict[str, float], Dict[str, float]]:
    w_mkt, w_same, w_str, w_aux = base_weights
    rho_same = float(n_eff / (n_eff + kappa)) if n_eff > 0 else 0.0
    rho_str = max(0.0, min(1.0, float(rel_str)))
    rho_aux = max(0.0, min(1.0, float(rel_aux)))

    eff_same = w_same * rho_same
    eff_str = w_str * rho_str
    eff_aux = w_aux * rho_aux
    eff_mkt = (
        w_mkt
        + w_same * (1.0 - rho_same)
        + w_str * (1.0 - rho_str)
        + w_aux * (1.0 - rho_aux)
    )
    tot = max(1e-9, eff_mkt + eff_same + eff_str + eff_aux)
    a_mkt = eff_mkt / tot
    a_same = eff_same / tot
    a_str = eff_str / tot
    a_aux = eff_aux / tot

    arr_mkt = np.asarray(p_mkt, dtype=np.float64)
    arr_same = np.asarray(p_same_raw, dtype=np.float64)
    arr_str = np.asarray(p_str, dtype=np.float64)
    arr_aux = np.asarray(p_aux, dtype=np.float64)

    if mode == "log":
        logits = (
            a_mkt * np.log(np.clip(arr_mkt, 1e-6, 1.0))
            + a_same * np.log(np.clip(arr_same, 1e-6, 1.0))
            + a_str * np.log(np.clip(arr_str, 1e-6, 1.0))
            + a_aux * np.log(np.clip(arr_aux, 1e-6, 1.0))
        ) / max(0.25, temp)
        logits -= np.max(logits)
        ep = np.exp(logits)
        fused = ep / np.sum(ep)
    else:
        lin = a_mkt * arr_mkt + a_same * arr_same + a_str * arr_str + a_aux * arr_aux
        lin = np.clip(lin, 1e-6, 1.0)
        if abs(temp - 1.0) > 1e-4:
            logits = np.log(lin) / max(0.25, temp)
            logits -= np.max(logits)
            ep = np.exp(logits)
            fused = ep / np.sum(ep)
        else:
            fused = lin / np.sum(lin)

    probs = [float(x) for x in fused]
    # Exact sum-to-1 normalization
    s = sum(probs)
    probs = [x / s for x in probs]

    eff_weights = {
        "market": round(a_mkt, 4),
        "same_odds": round(a_same, 4),
        "strength_5y": round(a_str, 4),
        "aux_surface": round(a_aux, 4),
    }
    rels = {
        "same_odds": round(rho_same, 4),
        "strength_5y": round(rho_str, 4),
        "aux_surface": round(rho_aux, 4),
    }
    return probs, eff_weights, rels


def _fit_lambdas_to_had(
    target_had: Dict[str, float], mu_total: float, rho: float = -0.08
) -> Tuple[float, float]:
    """Find (lam_h, lam_a) with lam_h + lam_a = mu_total best matching fused HAD probabilities."""
    mu = max(1.50, min(4.50, mu_total))
    best_share = 0.52
    best_loss = 1e9
    for step in range(14, 87, 2):
        sh = step / 100.0
        mat = build_dc_score_matrix(mu * sh, mu * (1.0 - sh), rho=rho)
        pr = matrix_to_had(mat)
        loss = (pr["H"] - target_had["H"]) ** 2 + (pr["D"] - target_had["D"]) ** 2 + (pr["A"] - target_had["A"]) ** 2
        if loss < best_loss:
            best_loss = loss
            best_share = sh
    for d in range(-6, 7):
        sh = max(0.11, min(0.89, best_share + d * 0.003))
        mat = build_dc_score_matrix(mu * sh, mu * (1.0 - sh), rho=rho)
        pr = matrix_to_had(mat)
        loss = (pr["H"] - target_had["H"]) ** 2 + (pr["D"] - target_had["D"]) ** 2 + (pr["A"] - target_had["A"]) ** 2
        if loss < best_loss:
            best_loss = loss
            best_share = sh
    return mu * best_share, mu * (1.0 - best_share)


def enrich_match_with_fusion(
    m: Dict[str, Any],
    league_id: int,
    cutoff_date: str,
    config: Optional[Dict[str, Any]] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Enrich a live or replay match dict with 5-Year Sporttery Same-Odds & Causal Team Strength,
    compute dynamic multi-source weight allocation, and update both `review.probabilities.fusion`
    and the 5-pool `analysis.pools` probabilities/EVs.
    """
    spec = load_learned_spec()
    k_params = spec["kernel_params"]
    alloc_spec = spec["allocation"]
    cfg = config or {}

    review = m.get("review") or {}
    probs_block = review.get("probabilities") or {}
    mkt_list = probs_block.get("market", {}).get("HAD")
    orig_list = probs_block.get("original", {}).get("HAD")
    if not mkt_list or not orig_list:
        return m

    had_opts = m.get("analysis", {}).get("pools", {}).get("HAD") or []
    had_odds = {o["code"]: float(o["odds"]) for o in had_opts}
    gline = int(m.get("goal_line") or 0)
    is_single = bool(m.get("pool_flags", {}).get("HAD", {}).get("single", False))
    before_date = min(str(cutoff_date)[:10], str(m.get("business_date") or cutoff_date)[:10], str(m.get("match_date") or cutoff_date)[:10])

    so = hdb.query_same_odds(
        had_odds,
        before_date=before_date,
        goal_line=gline,
        single=is_single,
        league_id=int(league_id or 0),
        params=k_params,
        include_samples=True,
        db_path=db_path,
    )
    st = hdb.causal_strength_prediction(
        m.get("home_team_id"),
        m.get("away_team_id"),
        before_date=before_date,
        home_adv=float(cfg.get("home_advantage", 1.12)),
        rho=float(cfg.get("dc_rho", -0.08)),
        db_path=db_path,
    )

    p_same_raw = (
        [so["raw_probs"]["H"], so["raw_probs"]["D"], so["raw_probs"]["A"]]
        if so.get("available")
        else list(mkt_list)
    )
    p_same_shrunk = (
        [so["shrunk_probs"]["H"], so["shrunk_probs"]["D"], so["shrunk_probs"]["A"]]
        if so.get("available")
        else list(mkt_list)
    )
    n_eff = float(so.get("n_eff", 0.0)) if so.get("available") else 0.0
    p_str = [st["probs"]["H"], st["probs"]["D"], st["probs"]["A"]]
    rel_str = float(st.get("reliability", 0.0))

    fb = m.get("analysis", {}).get("formula_breakdown") or {}
    has_move = bool((fb.get("odds_movement") or {}).get("has_move"))
    has_multi = bool(m.get("analysis", {}).get("pools", {}).get("TTG"))
    rel_aux = 1.0 if (has_move and has_multi) else (0.65 if (has_move or has_multi) else 0.30)

    base_w = resolve_base_weights(cfg)
    kappa = float(alloc_spec.get("shrink_kappa", 55.0))
    fused_had, eff_w, rels = allocate_and_fuse(
        p_mkt=mkt_list,
        p_same_raw=p_same_raw,
        n_eff=n_eff,
        p_str=p_str,
        rel_str=rel_str,
        p_aux=orig_list,
        rel_aux=rel_aux,
        base_weights=base_w,
        kappa=kappa,
        mode=str(alloc_spec.get("mode", "linear")),
        temp=float(alloc_spec.get("temp", 1.0)),
    )

    probs_block["fusion"] = {"HAD": fused_had}
    probs_block["same_odds"] = {"HAD": p_same_shrunk}
    if st.get("available"):
        probs_block["strength_5y"] = {"HAD": p_str}

    # Propagate 5-year fusion into expected goals & 5-pool option probabilities/EVs
    analysis = m.get("analysis") or {}
    mu_orig = float(analysis.get("lambda_home", 1.38)) + float(analysis.get("lambda_away", 1.18))
    mu_same = float(so.get("emp_total_goals") or mu_orig) if so.get("available") else mu_orig
    mu_str = float(st["lam_h"] + st["lam_a"]) if st.get("available") else mu_orig
    mu_fused = (
        (eff_w["market"] + eff_w["aux_surface"]) * mu_orig
        + eff_w["same_odds"] * mu_same
        + eff_w["strength_5y"] * mu_str
    )
    rho = float(cfg.get("dc_rho", -0.08))
    ht_share = float(cfg.get("ht_goal_share", 0.44))
    fused_had_map = {"H": fused_had[0], "D": fused_had[1], "A": fused_had[2]}
    lh_f, la_f = _fit_lambdas_to_had(fused_had_map, mu_fused, rho=rho)
    mat_f = build_dc_score_matrix(lh_f, la_f, rho=rho)

    # Blend 5-pool probability surfaces with market anchor for non-HAD pools
    hhad_dc_f = matrix_to_hhad(mat_f, gline)
    ttg_dc_f = matrix_to_ttg(mat_f)
    crs_dc_f = matrix_to_crs(mat_f)
    hafu_dc_f = build_hafu_probs(lh_f, la_f, ht_share=ht_share, rho=rho)

    analysis["lambda_home"] = round(lh_f, 3)
    analysis["lambda_away"] = round(la_f, 3)
    analysis["expected_total_goals"] = round(lh_f + la_f, 2)

    pool_surfaces = {
        "HAD": fused_had_map,
        "HHAD": hhad_dc_f,
        "TTG": ttg_dc_f,
        "CRS": crs_dc_f,
        "HAFU": hafu_dc_f,
    }
    mkt_blend = {"HAD": 0.0, "HHAD": 0.50, "TTG": 0.52, "CRS": 0.48, "HAFU": 0.50}

    for pcode, opts in (analysis.get("pools") or {}).items():
        if not opts or pcode not in pool_surfaces:
            continue
        surf = pool_surfaces[pcode]
        anchor = mkt_blend[pcode]
        raw_p = {}
        for opt in opts:
            c = opt["code"]
            p_m = float(opt["market_prob"])
            p_s = float(surf.get(c, p_m))
            raw_p[c] = p_s if pcode == "HAD" else ((1.0 - anchor) * p_s + anchor * p_m)
        tot_p = sum(raw_p.values()) or 1.0
        for opt in opts:
            p_new = raw_p[opt["code"]] / tot_p
            ev_new = p_new * float(opt["odds"]) - 1.0
            edge_new = p_new - float(opt["market_prob"])
            opt["model_prob"] = round(p_new, 4)
            opt["ev"] = round(ev_new, 4)
            opt["edge"] = round(edge_new, 4)
        opts.sort(key=lambda x: x["ev"], reverse=True)

    if analysis.get("pools", {}).get("CRS"):
        analysis["top_scores"] = sorted(
            analysis["pools"]["CRS"], key=lambda x: x["model_prob"], reverse=True
        )[:4]

    # Attach signal badge if 5-year historical same-odds shows notable divergence vs market
    signals = list(analysis.get("signals") or [])
    if so.get("available") and so.get("tight_n", 0) >= 15:
        diffs = [p_same_shrunk[i] - mkt_list[i] for i in range(3)]
        best_i = int(np.argmax(np.abs(diffs)))
        if abs(diffs[best_i]) >= 0.015:
            lbl = ("主胜", "平局", "客胜")[best_i]
            dir_word = "偏高" if diffs[best_i] > 0 else "偏冷"
            badge = f"5年同赔{so['tight_n']}场{lbl}{dir_word}({diffs[best_i]*100:+.1f}%)"
            if badge not in signals:
                signals.append(badge)
    analysis["signals"] = signals

    review["uncertainty"] = 1.0 - max(fused_had)

    m["fusion"] = {
        "version": spec.get("version", "fusion-5y-v1"),
        "before_date": before_date,
        "corpus_size": so.get("corpus_before", 0),
        "weights_base": {
            "market": round(base_w[0], 4),
            "same_odds": round(base_w[1], 4),
            "strength_5y": round(base_w[2], 4),
            "aux_surface": round(base_w[3], 4),
        },
        "weights_effective": eff_w,
        "reliabilities": rels,
        "components": {
            "fusion": [round(x, 4) for x in fused_had],
            "market": [round(x, 4) for x in mkt_list],
            "same_odds": [round(x, 4) for x in p_same_shrunk],
            "same_odds_raw": [round(x, 4) for x in p_same_raw],
            "strength_5y": [round(x, 4) for x in p_str] if st.get("available") else None,
            "original": [round(x, 4) for x in orig_list],
        },
        "strength_detail": {
            "available": st.get("available", False),
            "home_elo": st.get("home_elo"),
            "away_elo": st.get("away_elo"),
            "elo_diff": st.get("elo_diff"),
            "home_games": st.get("home_games", 0),
            "away_games": st.get("away_games", 0),
            "lam_h": st.get("lam_h"),
            "lam_a": st.get("lam_a"),
        },
        "same_odds_detail": {
            "available": so.get("available", False),
            "n_eff": so.get("n_eff", 0.0),
            "trust": so.get("trust", 0.0),
            "tight_tol": so.get("tight_tol", 0.025),
            "tight_n": so.get("tight_n", 0),
            "emp_total_goals": so.get("emp_total_goals"),
            "cohorts": so.get("cohorts"),
            "goal_buckets": so.get("goal_buckets"),
            "top_scores": so.get("top_scores", []),
            "samples": so.get("samples", []),
        },
    }
    return m
