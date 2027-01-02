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
from .injury_impact import adjustments
from .quant_engine import build_bvp_dc_score_matrix, power_devig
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


def hhad_anchor(options):
    odds = {o["code"]: float(o["odds"]) for o in options}
    if set(odds) != set("HDA") or min(odds.values()) <= 1:
        return None
    power = power_devig(odds)[0]
    total = sum(1 / v for v in odds.values())
    return {k: .75 / odds[k] / total + .25 * power[k] for k in "HDA"}


def btts_index(fundamentals, same):
    # Convert each goal mean to the probability of scoring at least once.
    rates = []
    goals = fundamentals.get("goals_10") or {}
    for key in ("home_ga", "away_gf"):
        try:
            mean = float(goals[key])
        except (KeyError, ValueError, TypeError):
            continue
        if 0 <= mean <= 20:
            rates.append(1 - np.exp(-mean))
    historical = same.get("score_structure", {}).get("btts_rate")
    if historical is not None:
        rates.append(historical)
    return float(np.mean(rates)) if rates else .5


def calibrated_hhad(anchor, line, surface):
    # Applying trust to the historical capacity ONCE is equivalent to using
    # .72 market + .18 already-shrunk history + .10 score probability.
    n = line.get("n_eff", 0.) if line.get("raw_probs") else 0.
    empirical = .18 * n / (n + 80.)
    weights = dict(market=.90-empirical, history=empirical, score=.10)
    raw = line.get("raw_probs") or anchor
    return ({k: weights["market"] * anchor[k] + empirical * raw[k] + .10 * surface[k]
             for k in "HDA"}, weights)


def _reconcile_hhad_to_had(fused_had_map: Dict[str, float], hhad_p: Dict[str, float], gline: int) -> Dict[str, float]:
    """Enforce exact probability equivalence between HAD and +/-1 HHAD on the same match."""
    if gline == -1:
        p_win = max(1e-6, min(1.0 - 1e-6, float(fused_had_map["H"])))
        split_denom = max(1e-9, float(hhad_p["H"]) + float(hhad_p["D"]))
        return {
            "H": p_win * float(hhad_p["H"]) / split_denom,
            "D": p_win * float(hhad_p["D"]) / split_denom,
            "A": 1.0 - p_win,
        }
    if gline == 1:
        p_win = max(1e-6, min(1.0 - 1e-6, float(fused_had_map["A"])))
        split_denom = max(1e-9, float(hhad_p["D"]) + float(hhad_p["A"]))
        return {
            "H": 1.0 - p_win,
            "D": p_win * float(hhad_p["D"]) / split_denom,
            "A": p_win * float(hhad_p["A"]) / split_denom,
        }
    return hhad_p


def enrich_match_with_fusion(
    m: Dict[str, Any],
    league_id: int,
    cutoff_date: str,
    config: Optional[Dict[str, Any]] = None,
    db_path: Optional[Path] = None,
    reconcile_hhad: bool = False,
) -> Dict[str, Any]:
    """
    Enrich a live or replay match dict with 5-Year Sporttery Same-Odds & Causal Team Strength,
    compute dynamic multi-source weight allocation, and update both `review.probabilities.fusion`
    and the 5-pool `analysis.pools` probabilities/EVs. Supports HHAD-only deep-handicap matches.
    """
    spec = load_learned_spec()
    k_params = spec["kernel_params"]
    alloc_spec = spec["allocation"]
    cfg = config or {}

    review = m.get("review") or {}
    probs_block = review.get("probabilities") or {}
    mkt_list = probs_block.get("market", {}).get("HAD")
    orig_list = probs_block.get("original", {}).get("HAD")
    gline = int(m.get("goal_line") or 0)
    before_date = min(str(cutoff_date)[:10], str(m.get("business_date") or cutoff_date)[:10], str(m.get("match_date") or cutoff_date)[:10])
    anchor_hh = hhad_anchor(m.get("analysis", {}).get("pools", {}).get("HHAD") or [])

    if not mkt_list or not orig_list:
        if not anchor_hh:
            return m
        st = hdb.causal_strength_prediction(
            m.get("home_team_id"),
            m.get("away_team_id"),
            before_date=before_date,
            home_adv=float(cfg.get("home_advantage", 1.12)),
            rho=float(cfg.get("dc_rho", -0.08)),
            db_path=db_path,
        )
        analysis = m.get("analysis") or {}
        lh_orig = float(analysis.get("lambda_home", 1.65))
        la_orig = float(analysis.get("lambda_away", 0.85))
        rel_str = float(st.get("reliability", 0.0)) if st.get("available") else 0.0
        w_st = round(0.10 * rel_str, 4)
        lh_f = (1.0 - w_st) * lh_orig + w_st * float(st.get("lam_h") or lh_orig)
        la_f = (1.0 - w_st) * la_orig + w_st * float(st.get("lam_a") or la_orig)
        ext = m.get("external") or {}
        ext_mu = (ext.get("ext_odds") or {}).get("ext_mu_total")
        xg_mu = (ext.get("xg_proxy") or {}).get("mu_xg")
        wx_mult = float((ext.get("weather") or {}).get("mult") or 1.0)
        if ext_mu or xg_mu or abs(wx_mult - 1.0) > 1e-4:
            cur_tot = max(0.5, lh_f + la_f)
            w_ou = 0.25 if ext_mu else 0.0
            w_xg = 0.10 if xg_mu else 0.0
            tgt_tot = ((1.0 - w_ou - w_xg) * cur_tot + w_ou * float(ext_mu or cur_tot) + w_xg * float(xg_mu or cur_tot)) * wx_mult
            tgt_tot = max(1.35, min(5.40, tgt_tot))
            scale_g = tgt_tot / cur_tot
            lh_f, la_f = lh_f * scale_g, la_f * scale_g
        fundamentals = m.get("fundamentals") or {}
        impact = fundamentals.get("injuries") or {}
        dh, da = adjustments(impact, cfg.get("w_starter_inj", 1.))
        if dh or da:
            lh_f, la_f = max(0.22, lh_f * (1.0 + dh)), max(0.22, la_f * (1.0 + da))
        rho = float(cfg.get("dc_rho", -0.08))
        ht_share = float(cfg.get("ht_goal_share", 0.44))
        index = btts_index(fundamentals, {})
        shared = min(.35 * min(lh_f, la_f), max(.02, min(.16, .05 + .06 * (index - .50))))
        mat_f = build_bvp_dc_score_matrix(lh_f, la_f, shared)
        implied_had = matrix_to_had(mat_f)
        hhad_dc_raw = matrix_to_hhad(mat_f, gline)
        hhad_dc_f = {k: 0.78 * anchor_hh[k] + 0.22 * hhad_dc_raw[k] for k in "HDA"}
        s_hh = sum(hhad_dc_f.values()) or 1.0
        hhad_dc_f = {k: v / s_hh for k, v in hhad_dc_f.items()}
        ttg_dc_f = matrix_to_ttg(mat_f)
        crs_dc_f = matrix_to_crs(mat_f)
        hafu_dc_f = build_hafu_probs(lh_f, la_f, ht_share=ht_share, rho=rho)
        analysis["lambda_home"] = round(lh_f, 3)
        analysis["lambda_away"] = round(la_f, 3)
        analysis["expected_total_goals"] = round(lh_f + la_f, 2)
        pool_surfaces = {"HHAD": hhad_dc_f, "TTG": ttg_dc_f, "CRS": crs_dc_f, "HAFU": hafu_dc_f}
        mkt_blend = {"HHAD": 0.0, "TTG": 0.52, "CRS": 0.48, "HAFU": 0.50}
        for pcode, opts in (analysis.get("pools") or {}).items():
            if not opts or pcode not in pool_surfaces:
                continue
            surf = pool_surfaces[pcode]
            anchor = mkt_blend[pcode]
            raw_p = {}
            for opt in opts:
                c = opt["code"]
                if pcode == "HHAD":
                    opt["market_prob"] = anchor_hh[c]
                p_m = float(opt["market_prob"])
                p_s = float(surf.get(c, p_m))
                raw_p[c] = (1.0 - anchor) * p_s + anchor * p_m
            tot_p = sum(raw_p.values()) or 1.0
            for opt in opts:
                p_new = raw_p[opt["code"]] / tot_p
                opt["model_prob"] = round(p_new, 4)
                opt["ev"] = round(p_new * float(opt["odds"]) - 1.0, 4)
                opt["edge"] = round(p_new - float(opt["market_prob"]), 4)
            opts.sort(key=lambda x: x["ev"], reverse=True)
        if analysis.get("pools", {}).get("CRS"):
            analysis["top_scores"] = sorted(analysis["pools"]["CRS"], key=lambda x: x["model_prob"], reverse=True)[:4]
        probs_block["fusion"] = {
            "HHAD": [hhad_dc_f[k] for k in "HDA"],
            "HAD_IMPLIED": [implied_had[k] for k in "HDA"],
        }
        if st.get("available"):
            probs_block["strength_5y"] = {"HAD": [st["probs"]["H"], st["probs"]["D"], st["probs"]["A"]]}
        review["uncertainty"] = 1.0 - max(hhad_dc_f.values())
        eff_w = {"market": round(0.78 * (1.0 - w_st), 4), "same_odds": 0.0, "strength_5y": w_st, "aux_surface": round(1.0 - w_st - 0.78 * (1.0 - w_st), 4)}
        m["fusion"] = {
            "version": "v5.0.0",
            "hhad_only": True,
            "implied_had": {k: round(implied_had[k], 4) for k in "HDA"},
            "injury_adjustment": {"available": bool(impact.get("available")), "home": dh, "away": da},
            "hhad_weights": {"market": 0.78, "empirical": 0.0, "surface": 0.22},
            "hhad_market": anchor_hh,
            "btts_index": index,
            "lambda3": shared,
            "before_date": before_date,
            "corpus_size": 0,
            "weights_base": {"market": 0.80, "same_odds": 0.08, "strength_5y": 0.08, "aux_surface": 0.04},
            "weights_effective": eff_w,
            "reliabilities": {"same_odds": 0.0, "strength_5y": round(rel_str, 4), "aux_surface": 0.65},
            "components": {
                "fusion": [round(implied_had[k], 4) for k in "HDA"],
                "market": None,
                "same_odds": None,
                "same_odds_raw": None,
                "strength_5y": [round(st["probs"][k], 4) for k in "HDA"] if st.get("available") else None,
                "original": [round(implied_had[k], 4) for k in "HDA"],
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
                "hhad_same_line": {},
                "score_structure": {},
                "available": False,
                "n_eff": 0.0,
                "trust": 0.0,
                "tight_tol": 0.025,
                "tight_n": 0,
                "emp_total_goals": None,
                "cohorts": None,
                "goal_buckets": None,
                "top_scores": [],
                "samples": [],
            },
        }
        return m

    had_opts = m.get("analysis", {}).get("pools", {}).get("HAD") or []
    had_odds = {o["code"]: float(o["odds"]) for o in had_opts}
    is_single = bool(m.get("pool_flags", {}).get("HAD", {}).get("single", False))
    so = hdb.query_same_odds(
        had_odds,
        before_date=before_date,
        goal_line=gline,
        single=is_single,
        league_id=int(league_id or 0),
        params=k_params,
        include_samples=True,
        hhad_market=anchor_hh,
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

    # v5.0 Bounded External Multi-Source Gating (100% no-op when external intel unavailable)
    ext = m.get("external") or {}
    ext_odds = ext.get("ext_odds") or {}
    ext_had = ext_odds.get("p_ext_had")
    w_ext_used = 0.0
    if isinstance(ext_had, list) and len(ext_had) == 3 and abs(sum(ext_had) - 1.0) < 0.05:
        w_ext_used = 0.22 if ext_odds.get("has_pinnacle") else 0.16
        fused_had = [(1.0 - w_ext_used) * fused_had[i] + w_ext_used * float(ext_had[i]) for i in range(3)]

    # Bounded fatigue & s-xG luck micro-adjustments (capped +/-0.020 each, +/-0.030 total)
    fat = ext.get("fatigue") or {}
    xg_blk = ext.get("xg_proxy") or {}
    had_shift_h = 0.0
    if fat.get("available") and fat.get("fatigued_side") in ("H", "A"):
        h_r = fat.get("home_rest_days")
        a_r = fat.get("away_rest_days")
        if h_r is not None and a_r is not None:
            if fat["fatigued_side"] == "H" and h_r <= 3 and (a_r - h_r) >= 2:
                had_shift_h -= 0.018
            elif fat["fatigued_side"] == "A" and a_r <= 3 and (h_r - a_r) >= 2:
                had_shift_h += 0.018
    if xg_blk.get("available") and xg_blk.get("home") and xg_blk.get("away"):
        hx, ax = xg_blk["home"], xg_blk["away"]
        xg_net_diff = float(hx.get("xg_net", 0.0)) - float(ax.get("xg_net", 0.0))
        raw_net_diff = (float(hx.get("gf", 0.0)) - float(hx.get("ga", 0.0))) - (float(ax.get("gf", 0.0)) - float(ax.get("ga", 0.0)))
        delta_q = xg_net_diff - raw_net_diff
        if abs(delta_q) >= 0.45:
            had_shift_h += max(-0.020, min(0.020, delta_q * 0.015))
    had_shift_h = max(-0.030, min(0.030, had_shift_h))
    if abs(had_shift_h) > 1e-6:
        fused_had = [
            max(0.02, fused_had[0] + had_shift_h),
            max(0.02, fused_had[1]),
            max(0.02, fused_had[2] - had_shift_h),
        ]
        s_fh = sum(fused_had) or 1.0
        fused_had = [x / s_fh for x in fused_had]

    probs_block["fusion"] = {"HAD": fused_had}
    probs_block["same_odds"] = {"HAD": p_same_shrunk}
    if isinstance(ext_had, list) and len(ext_had) == 3:
        probs_block["external_odds"] = {"HAD": [float(x) for x in ext_had]}
    if st.get("available"):
        probs_block["strength_5y"] = {"HAD": p_str}

    # Propagate 5-year fusion + v5.0 four-dimensional goal resonance (Sporttery 65% + Ext O/U 25% + s-xG 10%) * weather
    analysis = m.get("analysis") or {}
    mu_orig = float(analysis.get("lambda_home", 1.38)) + float(analysis.get("lambda_away", 1.18))
    mu_same = float(so.get("emp_total_goals") or mu_orig) if so.get("available") else mu_orig
    mu_str = float(st["lam_h"] + st["lam_a"]) if st.get("available") else mu_orig
    mu_fused = (
        (eff_w["market"] + eff_w["aux_surface"]) * mu_orig
        + eff_w["same_odds"] * mu_same
        + eff_w["strength_5y"] * mu_str
    )
    ext_mu = ext_odds.get("ext_mu_total")
    xg_mu = xg_blk.get("mu_xg") if xg_blk.get("available") else None
    wx_mult = float((ext.get("weather") or {}).get("mult") or 1.0)
    if ext_mu or xg_mu or abs(wx_mult - 1.0) > 1e-4:
        w_ou = 0.25 if ext_mu else 0.0
        w_xg = 0.10 if xg_mu else 0.0
        mu_fused = (
            (1.0 - w_ou - w_xg) * mu_fused
            + w_ou * float(ext_mu or mu_fused)
            + w_xg * float(xg_mu or mu_fused)
        ) * wx_mult
        mu_fused = max(1.35, min(5.20, mu_fused))
    rho = float(cfg.get("dc_rho", -0.08))
    ht_share = float(cfg.get("ht_goal_share", 0.44))
    fused_had_map = {"H": fused_had[0], "D": fused_had[1], "A": fused_had[2]}
    lh_f, la_f = _fit_lambdas_to_had(fused_had_map, mu_fused, rho=rho)
    fundamentals = m.get("fundamentals") or {}
    impact = fundamentals.get("injuries") or {}
    dh, da = adjustments(impact, cfg.get("w_starter_inj", 1.))
    if dh or da:
        before = matrix_to_had(build_dc_score_matrix(lh_f, la_f, rho=rho))
        lh_f, la_f = lh_f * (1 + dh), la_f * (1 + da)
        after = matrix_to_had(build_dc_score_matrix(lh_f, la_f, rho=rho))
        delta = {k: after[k] - before[k] for k in before}
        scale = min([1., .035 / max(1e-12, max(map(abs, delta.values())))] +
                    [fused_had_map[k] / -d for k, d in delta.items() if d < 0])
        fused_had_map = {k: fused_had_map[k] + scale * delta[k] for k in "HDA"}
        fused_had = [fused_had_map[k] for k in "HDA"]
        probs_block["fusion"]["HAD"] = fused_had
    index = btts_index(fundamentals, so)
    shared = min(.35 * min(lh_f, la_f), max(.02, min(.16, .05 + .06 * (index - .50))))
    mat_f = build_bvp_dc_score_matrix(lh_f, la_f, shared)

    # Blend 5-pool probability surfaces with market anchor for non-HAD pools
    hhad_dc_f = matrix_to_hhad(mat_f, gline)
    line = so.get("hhad_same_line", {})
    hh_weights = None
    if anchor_hh:
        hhad_dc_f, hh_weights = calibrated_hhad(anchor_hh, line, hhad_dc_f)
        if reconcile_hhad and abs(gline) == 1:
            hhad_dc_f = _reconcile_hhad_to_had(fused_had_map, hhad_dc_f, gline)
        probs_block["fusion"]["HHAD"] = [hhad_dc_f[k] for k in "HDA"]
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
    mkt_blend = {"HAD": 0.0, "HHAD": 0.0, "TTG": 0.52, "CRS": 0.48, "HAFU": 0.50}

    for pcode, opts in (analysis.get("pools") or {}).items():
        if not opts or pcode not in pool_surfaces:
            continue
        surf = pool_surfaces[pcode]
        anchor = mkt_blend[pcode]
        raw_p = {}
        for opt in opts:
            c = opt["code"]
            if pcode == "HHAD" and anchor_hh:
                opt["market_prob"] = anchor_hh[c]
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
        "version": "v5.0.0",
        "external_blend": {
            "w_ext_had": w_ext_used,
            "had_shift_h": round(had_shift_h, 4),
            "ext_mu_total": ext_mu,
            "xg_mu": xg_mu,
            "weather_mult": wx_mult,
        },
        "injury_adjustment": {"available": bool(impact.get("available")), "home": dh, "away": da},
        "hhad_weights": hh_weights, "hhad_market": anchor_hh,
        "btts_index": index, "lambda3": shared,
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
            "hhad_same_line": line,
            "score_structure": so.get("score_structure", {}),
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
