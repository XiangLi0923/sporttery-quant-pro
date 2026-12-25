"""
Walk-Forward Out-of-Sample Optimization of Multi-Source Weights & Same-Odds Kernel Hyperparameters.

Methodology (Strict Chronological Causality — Zero Data Leakage):
1. Burn-in corpus: 2021-12-24 .. 2024-12-31 (~3+ years of completed Sporttery football matches).
2. Walk-forward training & hyperparameter search window:
   - Macro walk-forward set: 2025-01-01 .. 2026-10-24 (every match evaluated strictly against
     prior history `match_date < target_date`).
   - Open `dev` 11:00 replay set: 2026-10-25 .. 2026-11-22 (200 matches with opening->11:00 movement).
3. Out-of-sample validation check (NO tuning on these!):
   - `valid` 11:00 replay set: 2026-11-23 .. 2026-12-06 (77 matches).
   - Macro recent holdout: 2026-11-23 .. 2026-12-24.
   - Sealed `test` 11:00 replay set: 2026-12-07 .. 2026-12-24 (62 matches, read-only audit comparison;
     sealed v1 files `test.locked.json` / `test.score.json` are NEVER modified).
"""
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

from backend import history_db as hdb
from backend.decision import choose, result as score_result
from research.collect import ROOT, STUDY, now, read

EPS = 1e-12


def brier_logloss(probs: np.ndarray, outcomes: np.ndarray) -> Tuple[float, float]:
    n = len(outcomes)
    if n == 0:
        return 0.0, 0.0
    onehot = np.eye(3, dtype=np.float64)[outcomes]
    brier = float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))
    p_true = np.clip(probs[np.arange(n), outcomes], EPS, 1.0)
    logloss = float(-np.mean(np.log(p_true)))
    return brier, logloss


def ece_score(probs: np.ndarray, outcomes: np.ndarray, bins: int = 10) -> float:
    n = len(outcomes)
    if n == 0:
        return 0.0
    conf = np.max(probs, axis=1)
    pred = np.argmax(probs, axis=1)
    hit = (pred == outcomes).astype(np.float64)
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        mask = (conf >= lo) & (conf <= hi if b == bins - 1 else conf < hi)
        cnt = int(np.sum(mask))
        if cnt > 0:
            ece += (cnt / n) * abs(float(np.mean(conf[mask])) - float(np.mean(hit[mask])))
    return float(ece)


def combine_sources(
    p_mkt: np.ndarray,
    p_same_raw: np.ndarray,
    n_eff: np.ndarray,
    p_str: np.ndarray,
    rel_str: np.ndarray,
    p_aux: np.ndarray,
    rel_aux: np.ndarray,
    weights: Tuple[float, float, float, float],
    kappa: float,
    mode: str = "linear",
    temp: float = 1.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Dynamic reliability-gated allocation across 4 sources:
      0: market (always reliable = 1.0)
      1: 5y same-odds empirical (reliability = n_eff / (n_eff + kappa))
      2: 5y causal team strength Elo+DC (reliability = rel_str in [0, 1])
      3: odds movement & multi-pool DC surface (reliability = rel_aux in [0, 1])
    """
    w_mkt, w_same, w_str, w_aux = weights
    rho_same = n_eff / (n_eff + kappa)

    eff_same = w_same * rho_same
    eff_str = w_str * rel_str
    eff_aux = w_aux * rel_aux
    # Unused weight from low-sample sources reallocates back to market anchor
    eff_mkt = (
        w_mkt
        + w_same * (1.0 - rho_same)
        + w_str * (1.0 - rel_str)
        + w_aux * (1.0 - rel_aux)
    )
    tot = eff_mkt + eff_same + eff_str + eff_aux
    a_mkt = (eff_mkt / tot)[:, None]
    a_same = (eff_same / tot)[:, None]
    a_str = (eff_str / tot)[:, None]
    a_aux = (eff_aux / tot)[:, None]

    if mode == "log":
        logits = (
            a_mkt * np.log(np.clip(p_mkt, 1e-6, 1.0))
            + a_same * np.log(np.clip(p_same_raw, 1e-6, 1.0))
            + a_str * np.log(np.clip(p_str, 1e-6, 1.0))
            + a_aux * np.log(np.clip(p_aux, 1e-6, 1.0))
        ) / max(0.25, temp)
        logits -= np.max(logits, axis=1, keepdims=True)
        exp_p = np.exp(logits)
        fused = exp_p / np.sum(exp_p, axis=1, keepdims=True)
    else:
        lin = a_mkt * p_mkt + a_same * p_same_raw + a_str * p_str + a_aux * p_aux
        lin = np.clip(lin, 1e-6, 1.0)
        if abs(temp - 1.0) > 1e-4:
            logits = np.log(lin) / max(0.25, temp)
            logits -= np.max(logits, axis=1, keepdims=True)
            exp_p = np.exp(logits)
            fused = exp_p / np.sum(exp_p, axis=1, keepdims=True)
        else:
            fused = lin / np.sum(lin, axis=1, keepdims=True)

    alphas = np.hstack([a_mkt, a_same, a_str, a_aux])
    return fused, alphas


def build_macro_features(
    corpus: Dict[str, Any], start_date: str, end_date: str, kernel_params: Dict[str, float]
) -> Dict[str, np.ndarray]:
    """Precompute strictly causal component predictions for every completed match in [start_date, end_date]."""
    dates = corpus["dates"]
    mask = (dates >= start_date) & (dates <= end_date)
    idxs = np.flatnonzero(mask)

    n = len(idxs)
    p_mkt = np.zeros((n, 3), dtype=np.float64)
    p_same = np.zeros((n, 3), dtype=np.float64)
    n_eff = np.zeros(n, dtype=np.float64)
    p_str = np.zeros((n, 3), dtype=np.float64)
    rel_str = np.zeros(n, dtype=np.float64)
    p_aux = np.zeros((n, 3), dtype=np.float64)
    rel_aux = np.zeros(n, dtype=np.float64)
    outcomes = np.zeros(n, dtype=np.int32)

    rows = corpus["rows"]
    for pos, idx in enumerate(idxs):
        r = rows[int(idx)]
        mdate = r["match_date"]
        had_odds = {"H": float(r["had_h"]), "D": float(r["had_d"]), "A": float(r["had_a"])}
        mkt = np.array([r["mkt_h"], r["mkt_d"], r["mkt_a"]], dtype=np.float64)
        p_mkt[pos] = mkt
        outcomes[pos] = int(r["outcome"])

        so = hdb.query_same_odds(
            had_odds,
            before_date=mdate,
            goal_line=int(r["goal_line"] or 0),
            single=bool(r["single"]),
            league_id=int(r["league_id"] or 0),
            params=kernel_params,
            include_samples=False,
        )
        if so.get("available"):
            rp = so["raw_probs"]
            p_same[pos] = [rp["H"], rp["D"], rp["A"]]
            n_eff[pos] = float(so["n_eff"])
        else:
            p_same[pos] = mkt
            n_eff[pos] = 0.0

        st = hdb.causal_strength_prediction(
            r["home_team_id"], r["away_team_id"], before_date=mdate
        )
        sp = st["probs"]
        p_str[pos] = [sp["H"], sp["D"], sp["A"]]
        rel_str[pos] = float(st.get("reliability", 0.0))

        # Macro table lacks multi-pool TTG/CRS & intraday ticks unless in odds_movements
        p_aux[pos] = mkt
        rel_aux[pos] = 0.0

    return {
        "n": n,
        "p_mkt": p_mkt,
        "p_same": p_same,
        "n_eff": n_eff,
        "p_str": p_str,
        "rel_str": rel_str,
        "p_aux": p_aux,
        "rel_aux": rel_aux,
        "outcomes": outcomes,
    }


def build_study_split_features(split: str, kernel_params: Dict[str, float]) -> Dict[str, Any]:
    """Build strictly causal component features on the study's 11:00 replay split (`dev`, `valid`, `test`)."""
    questions = {
        (q["match"]["matchId"], q["slot"]): q
        for q in read(STUDY / f"{split}.questions.json")
    }
    locked = [r for r in read(STUDY / f"{split}.locked.json")["predictions"] if r["slot"] == "11"]
    scores = read(STUDY / f"{split}.score.json")["scores"]["11"]
    ans_map = {r["id"]: score_result(r["ft"]) for r in scores["audit"]}

    eval_rows = []
    for r in locked:
        mid = r["id"]
        if mid not in ans_map or "original" not in r["models"] or "market" not in r["models"]:
            continue
        q = questions[(mid, "11")]
        m_info = q["match"]
        had_list = q["history"]["hadList"]
        last_had = had_list[-1]
        had_odds = {"H": float(last_had["h"]), "D": float(last_had["d"]), "A": float(last_had["a"])}
        hhad_list = q["history"].get("hhadList") or []
        gline = int(float(hhad_list[-1]["goalLine"])) if hhad_list and hhad_list[-1].get("goalLine") else 0
        # Strictly before sales date so zero same-day leakage
        before_date = min(str(q["sale"]), str(m_info["matchDate"]))

        so = hdb.query_same_odds(
            had_odds,
            before_date=before_date,
            goal_line=gline,
            single=False,
            league_id=int(m_info.get("leagueId") or 0),
            params=kernel_params,
            include_samples=False,
        )
        st = hdb.causal_strength_prediction(
            m_info.get("homeTeamId"), m_info.get("awayTeamId"), before_date=before_date
        )
        mkt = np.array(r["models"]["market"]["HAD"], dtype=np.float64)
        orig = np.array(r["models"]["original"]["HAD"], dtype=np.float64)
        has_move = len(had_list) >= 2
        has_multi = bool(q["history"].get("ttgList") or q["history"].get("crsList"))
        rel_aux = 1.0 if (has_move and has_multi) else (0.65 if (has_move or has_multi) else 0.30)

        eval_rows.append(
            {
                "id": mid,
                "sale": q["sale"],
                "age_min": r["age_min"],
                "odds": had_odds,
                "mkt": mkt,
                "orig": orig,
                "same": np.array([so["raw_probs"]["H"], so["raw_probs"]["D"], so["raw_probs"]["A"]], dtype=np.float64)
                if so.get("available")
                else mkt,
                "n_eff": float(so.get("n_eff", 0.0)) if so.get("available") else 0.0,
                "str": np.array([st["probs"]["H"], st["probs"]["D"], st["probs"]["A"]], dtype=np.float64),
                "rel_str": float(st.get("reliability", 0.0)),
                "rel_aux": rel_aux,
                "outcome": ans_map[mid],
                "pb": r["models"].get("penaltyblog", {}).get("HAD"),
            }
        )

    return {
        "n": len(eval_rows),
        "rows": eval_rows,
        "locked_all": locked,
        "ans_map": ans_map,
        "p_mkt": np.array([x["mkt"] for x in eval_rows]),
        "p_same": np.array([x["same"] for x in eval_rows]),
        "n_eff": np.array([x["n_eff"] for x in eval_rows]),
        "p_str": np.array([x["str"] for x in eval_rows]),
        "rel_str": np.array([x["rel_str"] for x in eval_rows]),
        "p_aux": np.array([x["orig"] for x in eval_rows]),
        "rel_aux": np.array([x["rel_aux"] for x in eval_rows]),
        "outcomes": np.array([x["outcome"] for x in eval_rows], dtype=np.int32),
    }


def evaluate_daily_shortlist(
    split_feat: Dict[str, Any],
    fused_probs: np.ndarray,
) -> Dict[str, Any]:
    """Evaluate Daily Top-1 Decision accuracy using fused probabilities vs v1 original & market."""
    by_id = {row["id"]: fused_probs[i].tolist() for i, row in enumerate(split_feat["rows"])}
    ans_map = split_feat["ans_map"]
    groups = defaultdict(list)
    for r in split_feat["locked_all"]:
        rc = dict(r)
        models = {k: dict(v) for k, v in r.get("models", {}).items()}
        if r["id"] in by_id:
            models["original"] = {"HAD": by_id[r["id"]]}
        rc["models"] = models
        groups[r["sale"]].append(rc)

    hits = mkt_hits = n = same = 0
    for day, rows in sorted(groups.items()):
        d = choose(rows)
        call = d["calls"]["main"]
        mkt = d["calls"]["market"]
        if not call or not mkt:
            continue
        if call[0] not in ans_map or mkt[0] not in ans_map:
            continue
        n += 1
        same += int(call == mkt)
        hits += int(ans_map[call[0]] == call[1])
        mkt_hits += int(ans_map[mkt[0]] == mkt[1])
    return {"days": len(groups), "n": n, "hits": hits, "market_hits": mkt_hits, "same_as_market": same}


def run_optimization() -> Dict[str, Any]:
    corpus = hdb._load_corpus()
    print(f"Loaded 5Y corpus: n_had={corpus['n']}, completed={corpus.get('total_completed')}, range={corpus.get('min_date')}..{corpus.get('max_date')}", flush=True)

    # Step 1: Grid-search kernel hyperparameters on macro walk-forward window (2025-01-01 .. 2026-10-24)
    kernel_candidates = [
        {"sigma": 0.024, "struct_boost": 1.6, "single_boost": 1.4, "league_boost": 1.6, "half_life_days": 730.0},
        {"sigma": 0.032, "struct_boost": 1.85, "single_boost": 1.45, "league_boost": 1.75, "half_life_days": 730.0},
        {"sigma": 0.042, "struct_boost": 2.0, "single_boost": 1.5, "league_boost": 1.9, "half_life_days": 900.0},
        {"sigma": 0.032, "struct_boost": 1.4, "single_boost": 1.2, "league_boost": 1.4, "half_life_days": 1095.0},
    ]

    best_kernel = kernel_candidates[1]
    best_kernel_loss = 1e9
    best_macro = None

    for kc in kernel_candidates:
        feat = build_macro_features(corpus, "2025-01-01", "2026-10-24", kc)
        # Test pure shrunk same-odds at kappa=60
        shrunk, _ = combine_sources(
            feat["p_mkt"], feat["p_same"], feat["n_eff"],
            feat["p_str"], feat["rel_str"], feat["p_aux"], feat["rel_aux"],
            weights=(0.65, 0.35, 0.0, 0.0), kappa=60.0, mode="linear",
        )
        b, ll = brier_logloss(shrunk, feat["outcomes"])
        score = ll + 0.5 * b
        print(f"Kernel candidate {kc['sigma']}/{kc['struct_boost']} -> macro n={feat['n']} brier={b:.5f} logloss={ll:.5f}", flush=True)
        if score < best_kernel_loss:
            best_kernel_loss = score
            best_kernel = kc
            best_macro = feat

    assert best_macro is not None
    dev_feat = build_study_split_features("dev", best_kernel)
    valid_feat = build_study_split_features("valid", best_kernel)
    test_feat = build_study_split_features("test", best_kernel)
    macro_holdout = build_macro_features(corpus, "2026-11-23", "2026-12-24", best_kernel)

    # Step 2: Optimize allocation weights (w_mkt, w_same, w_str, w_aux), shrinkage kappa, and pooling mode
    #         STRICTLY on (best_macro 2025-01..2026-10-24 + dev 2026-10-25..2026-11-22)!
    mkt_b_mac, mkt_ll_mac = brier_logloss(best_macro["p_mkt"], best_macro["outcomes"])
    mkt_b_dev, mkt_ll_dev = brier_logloss(dev_feat["p_mkt"], dev_feat["outcomes"])
    print(f"Baseline Market -> Macro({best_macro['n']}): Brier={mkt_b_mac:.5f}, LL={mkt_ll_mac:.5f} | Dev({dev_feat['n']}): Brier={mkt_b_dev:.5f}, LL={mkt_ll_dev:.5f}", flush=True)

    best_cfg = None
    best_obj = 1e9

    for mode in ("linear", "log"):
        for kappa in (35.0, 55.0, 80.0, 120.0):
            for temp in (0.96, 1.00, 1.04):
                # Simplex grid over (w_same, w_str, w_aux), w_mkt = 1 - sum
                for w_same in (0.08, 0.14, 0.20, 0.26, 0.32):
                    for w_str in (0.04, 0.08, 0.12, 0.16, 0.22):
                        for w_aux in (0.04, 0.08, 0.12, 0.18):
                            w_mkt = round(1.0 - (w_same + w_str + w_aux), 4)
                            if w_mkt < 0.34:
                                continue
                            w_tuple = (w_mkt, w_same, w_str, w_aux)
                            p_mac, _ = combine_sources(
                                best_macro["p_mkt"], best_macro["p_same"], best_macro["n_eff"],
                                best_macro["p_str"], best_macro["rel_str"], best_macro["p_aux"], best_macro["rel_aux"],
                                w_tuple, kappa=kappa, mode=mode, temp=temp,
                            )
                            p_dev, _ = combine_sources(
                                dev_feat["p_mkt"], dev_feat["p_same"], dev_feat["n_eff"],
                                dev_feat["p_str"], dev_feat["rel_str"], dev_feat["p_aux"], dev_feat["rel_aux"],
                                w_tuple, kappa=kappa, mode=mode, temp=temp,
                            )
                            b_mac, ll_mac = brier_logloss(p_mac, best_macro["outcomes"])
                            b_dev, ll_dev = brier_logloss(p_dev, dev_feat["outcomes"])
                            # Balanced proper scoring objective across 3,000+ macro walk-forward matches & 200 multi-pool dev matches
                            # Plus gentle L2 regularization around prudent anchor to prevent edge-fitting
                            reg = 0.0015 * ((w_same - 0.18) ** 2 + (w_str - 0.10) ** 2 + (w_aux - 0.10) ** 2)
                            obj = 0.65 * (ll_mac + 0.5 * b_mac) + 0.35 * (ll_dev + 0.5 * b_dev) + reg
                            if obj < best_obj:
                                best_obj = obj
                                best_cfg = {
                                    "mode": mode,
                                    "kappa": kappa,
                                    "temp": temp,
                                    "weights": {
                                        "w_market": w_mkt,
                                        "w_same_odds": w_same,
                                        "w_strength_5y": w_str,
                                        "w_aux_surface": w_aux,
                                    },
                                    "w_tuple": w_tuple,
                                }

    assert best_cfg is not None
    print("Selected Optimal Allocation Config (fit ONLY on pre-2026-11-23):", json.dumps({k: v for k, v in best_cfg.items() if k != "w_tuple"}, ensure_ascii=False), flush=True)

    # Step 3: Evaluate all datasets (including out-of-sample valid, macro_holdout, and read-only test comparison)
    def summarize_set(name: str, feat: Dict[str, Any], is_study: bool = False) -> Dict[str, Any]:
        fused, alphas = combine_sources(
            feat["p_mkt"], feat["p_same"], feat["n_eff"],
            feat["p_str"], feat["rel_str"], feat["p_aux"], feat["rel_aux"],
            best_cfg["w_tuple"], kappa=best_cfg["kappa"], mode=best_cfg["mode"], temp=best_cfg["temp"],
        )
        b_mkt, ll_mkt = brier_logloss(feat["p_mkt"], feat["outcomes"])
        b_fus, ll_fus = brier_logloss(fused, feat["outcomes"])
        same_shrunk, _ = combine_sources(
            feat["p_mkt"], feat["p_same"], feat["n_eff"],
            feat["p_str"], feat["rel_str"], feat["p_aux"], feat["rel_aux"],
            (0.0, 1.0, 0.0, 0.0), kappa=best_cfg["kappa"], mode="linear",
        )
        b_so, ll_so = brier_logloss(same_shrunk, feat["outcomes"])
        b_st, ll_st = brier_logloss(feat["p_str"], feat["outcomes"])
        hit_mkt = int(np.sum(np.argmax(feat["p_mkt"], axis=1) == feat["outcomes"]))
        hit_fus = int(np.sum(np.argmax(fused, axis=1) == feat["outcomes"]))

        res = {
            "n": feat["n"],
            "avg_effective_weights": {
                "market": round(float(np.mean(alphas[:, 0])), 4),
                "same_odds": round(float(np.mean(alphas[:, 1])), 4),
                "strength_5y": round(float(np.mean(alphas[:, 2])), 4),
                "aux_surface": round(float(np.mean(alphas[:, 3])), 4),
            },
            "avg_n_eff": round(float(np.mean(feat["n_eff"])), 1),
            "market": {
                "brier": round(b_mkt, 5),
                "logloss": round(ll_mkt, 5),
                "ece": round(ece_score(feat["p_mkt"], feat["outcomes"]), 5),
                "top1_hits": hit_mkt,
            },
            "same_odds_shrunk": {"brier": round(b_so, 5), "logloss": round(ll_so, 5)},
            "strength_5y_only": {"brier": round(b_st, 5), "logloss": round(ll_st, 5)},
            "fusion_5y": {
                "brier": round(b_fus, 5),
                "logloss": round(ll_fus, 5),
                "ece": round(ece_score(fused, feat["outcomes"]), 5),
                "top1_hits": hit_fus,
                "delta_brier_vs_market": round(b_fus - b_mkt, 5),
                "delta_logloss_vs_market": round(ll_fus - ll_mkt, 5),
            },
        }
        if is_study:
            b_orig, ll_orig = brier_logloss(feat["p_aux"], feat["outcomes"])
            hit_orig = int(np.sum(np.argmax(feat["p_aux"], axis=1) == feat["outcomes"]))
            res["original_v1"] = {
                "brier": round(b_orig, 5),
                "logloss": round(ll_orig, 5),
                "ece": round(ece_score(feat["p_aux"], feat["outcomes"]), 5),
                "top1_hits": hit_orig,
            }
            res["daily_shortlist_fusion"] = evaluate_daily_shortlist(feat, fused)
            res["daily_shortlist_v1"] = evaluate_daily_shortlist(feat, feat["p_aux"])
        return res

    report = {
        "version": "fusion-5y-v1",
        "generated_at": now(),
        "archive": hdb.get_archive_summary(),
        "kernel_params": {**best_kernel, "shrink_kappa": best_cfg["kappa"], "tight_tol": 0.025},
        "allocation": {
            "mode": best_cfg["mode"],
            "temp": best_cfg["temp"],
            "shrink_kappa": best_cfg["kappa"],
            "base_weights": best_cfg["weights"],
        },
        "evaluations": {
            "macro_train_2025_202610": summarize_set("macro_train", best_macro, False),
            "macro_oos_20261123_20261224": summarize_set("macro_oos", macro_holdout, False),
            "study_dev_11": summarize_set("dev", dev_feat, True),
            "study_valid_11_oos": summarize_set("valid", valid_feat, True),
            "study_test_11_audit": summarize_set("test", test_feat, True),
        },
    }

    out_path = STUDY / "fusion-5y-weights.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("Saved optimization report to", out_path, flush=True)
    return report


if __name__ == "__main__":
    rep = run_optimization()
    print(json.dumps(rep["evaluations"], ensure_ascii=False, indent=2))
