from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from itertools import combinations, product
from typing import Any, Dict, List, Optional, Tuple

from .database import list_tickets, update_ticket_partial_legs, update_ticket_settlement
from .optimizer import PASS_TYPE_MAP
from .quant_engine import QuantEngine
from .sporttery_client import ALL_CRS_KEYS, HAFU_KEYS, TTG_KEYS, SportteryClient

CRS_LABEL_TO_CODE = {lbl: code for code, lbl in ALL_CRS_KEYS}


def _parse_score(score_str: str) -> Optional[Tuple[int, int]]:
    if not score_str or ":" not in str(score_str):
        return None
    try:
        a, b = str(score_str).strip().split(":")
        return int(a), int(b)
    except Exception:
        return None


def resolve_winning_codes(
    ft_score: Tuple[int, int], ht_score: Optional[Tuple[int, int]], goal_line: int
) -> Dict[str, str]:
    """Derive official winning outcome codes for ALL 5 pools from half-time & full-time scores."""
    fh, fa = ft_score
    out: Dict[str, str] = {}

    # HAD
    out["HAD"] = "H" if fh > fa else ("D" if fh == fa else "A")

    # HHAD
    diff = fh + goal_line - fa
    out["HHAD"] = "H" if diff > 0 else ("D" if diff == 0 else "A")

    # TTG
    tot = fh + fa
    out["TTG"] = f"s{tot}" if tot <= 6 else "s7"

    # CRS
    lbl = f"{fh}:{fa}"
    if lbl in CRS_LABEL_TO_CODE:
        out["CRS"] = CRS_LABEL_TO_CODE[lbl]
    elif fh > fa:
        out["CRS"] = "s-1sh"
    elif fh == fa:
        out["CRS"] = "s-1sd"
    else:
        out["CRS"] = "s-1sa"

    # HAFU
    if ht_score is not None:
        hh, ha = ht_score
        ht_c = "h" if hh > ha else ("d" if hh == ha else "a")
        ft_c = "h" if fh > fa else ("d" if fh == fa else "a")
        out["HAFU"] = ht_c + ft_c

    return out


def settle_pending_tickets(client: SportteryClient) -> Dict[str, Any]:
    """
    Synchronize official Sporttery historical match results and automatically settle
    all PENDING simulated tickets in SQLite.
    """
    tickets = list_tickets()
    pending = [t for t in tickets if t["status"] == "PENDING"]
    if not pending:
        return {"checked": 0, "settled": 0, "message": "当前没有待开奖的模拟方案"}

    results_map = client.fetch_recent_results_map(days=14, force_refresh=True)
    settled_count = 0

    for tk in pending:
        legs = tk["legs"]
        all_finished = True
        updated_legs = []

        for lg in legs:
            mid = int(lg["match_id"])
            res = results_map.get(mid)
            if not res or not _parse_score(res.get("sectionsNo999") or ""):
                all_finished = False
                updated_legs.append(lg)
                continue

            ft = _parse_score(res["sectionsNo999"])
            ht = _parse_score(res.get("sectionsNo1") or "")
            gline_str = str(res.get("goalLine") or lg.get("goal_line") or "0")
            try:
                gline = int(float(gline_str))
            except Exception:
                gline = 0
            winners = resolve_winning_codes(ft, ht, gline)
            pool = str(lg["pool"]).upper()
            hit = winners.get(pool) == str(lg["code"])

            lg_copy = dict(lg)
            lg_copy["actual_ft"] = res["sectionsNo999"]
            lg_copy["actual_ht"] = res.get("sectionsNo1") or ""
            lg_copy["won"] = hit
            updated_legs.append(lg_copy)

        if not all_finished:
            # Check if EVERY atomic sub-ticket already contains a confirmed lost leg (mathematically dead parlay)
            by_match_partial: Dict[int, List[Dict[str, Any]]] = {}
            for lg in updated_legs:
                by_match_partial.setdefault(int(lg["match_id"]), []).append(lg)
            p_groups = list(by_match_partial.values())
            n_p = len(p_groups)
            any_alive = False
            has_valid_pt = False
            for pt in tk["pass_types"]:
                if pt not in PASS_TYPE_MAP:
                    continue
                m_req = int(pt.split("x")[0])
                if m_req > n_p:
                    continue
                has_valid_pt = True
                for m_subset in combinations(range(n_p), m_req):
                    for k in PASS_TYPE_MAP[pt]:
                        for sub_idx in combinations(m_subset, k):
                            groups_k = [p_groups[idx] for idx in sub_idx]
                            for prod_tuple in product(*groups_k):
                                if all(x.get("won") is not False for x in prod_tuple):
                                    any_alive = True
                                    break
                            if any_alive:
                                break
                        if any_alive:
                            break
                    if any_alive:
                        break
                if any_alive:
                    break
            if has_valid_pt and not any_alive:
                profit = round(-float(tk["stake"]), 2)
                update_ticket_settlement(tk["id"], "LOST", 0.0, profit, updated_legs)
                settled_count += 1
            elif updated_legs != legs:
                update_ticket_partial_legs(tk["id"], updated_legs)
            continue

        # Re-expand exact atomic tickets to calculate official settled payout
        by_match: Dict[int, List[Dict[str, Any]]] = {}
        for lg in updated_legs:
            by_match.setdefault(int(lg["match_id"]), []).append(lg)
        match_groups = list(by_match.values())
        n_matches = len(match_groups)

        unit_stake = 2.0 * max(1, int(tk.get("multiple", 1)))
        seen_keys = set()
        actual_return = 0.0

        for pt in tk["pass_types"]:
            if pt not in PASS_TYPE_MAP:
                continue
            m_req = int(pt.split("x")[0])
            if m_req > n_matches:
                continue
            for m_subset in combinations(range(n_matches), m_req):
                for k in PASS_TYPE_MAP[pt]:
                    for sub_idx in combinations(m_subset, k):
                        groups_k = [match_groups[idx] for idx in sub_idx]
                        for prod_tuple in product(*groups_k):
                            key = tuple(
                                sorted((int(x["match_id"]), str(x["pool"]), str(x["code"])) for x in prod_tuple)
                            )
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)
                            if all(x.get("won") for x in prod_tuple):
                                o_prod = 1.0
                                for x in prod_tuple:
                                    o_prod *= float(x["odds"])
                                actual_return += unit_stake * o_prod

        actual_return = round(actual_return, 2)
        profit = round(actual_return - float(tk["stake"]), 2)
        status = "WON" if actual_return > 0 else "LOST"
        update_ticket_settlement(tk["id"], status, actual_return, profit, updated_legs)
        settled_count += 1

    return {
        "checked": len(pending),
        "settled": settled_count,
        "message": f"核对 {len(pending)} 张待开奖方案，成功结算 {settled_count} 张",
    }


def _reconstruct_historical_match(
    res_row: Dict[str, Any], bonus: Dict[str, Any], feature: Dict[str, Any], tables: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    Reconstruct a historical match object using ONLY pre-match closing/opening SP odds
    from getFixedBonusV1.oddsHistory (no look-ahead bias!).
    """
    oh = (bonus or {}).get("oddsHistory") or {}
    had_list = oh.get("hadList") or []
    hhad_list = oh.get("hhadList") or []
    ttg_list = oh.get("ttgList") or []
    crs_list = oh.get("crsList") or []
    hafu_list = oh.get("hafuList") or []

    if not had_list and not hhad_list:
        return None

    def _f(v):
        try:
            x = float(v)
            return x if x > 1.0 else None
        except Exception:
            return None

    had = {}
    if had_list:
        last_had = had_list[-1]
        h, d, a = _f(last_had.get("h")), _f(last_had.get("d")), _f(last_had.get("a"))
        if h and d and a:
            had = {"H": h, "D": d, "A": a}

    hhad = {}
    goal_line = 0
    goal_line_str = str(res_row.get("goalLine") or "")
    if hhad_list:
        last_hh = hhad_list[-1]
        goal_line_str = str(last_hh.get("goalLine") or goal_line_str)
        h, d, a = _f(last_hh.get("h")), _f(last_hh.get("d")), _f(last_hh.get("a"))
        if h and d and a:
            hhad = {"H": h, "D": d, "A": a}
    try:
        goal_line = int(float(goal_line_str)) if goal_line_str else 0
    except Exception:
        goal_line = 0

    ttg = {}
    if ttg_list:
        last_t = ttg_list[-1]
        for k, lbl in TTG_KEYS:
            v = _f(last_t.get(k))
            if v:
                ttg[k] = {"code": k, "label": lbl, "odds": v}

    crs = {}
    if crs_list:
        last_c = crs_list[-1]
        for k, lbl in ALL_CRS_KEYS:
            v = _f(last_c.get(k))
            if v:
                crs[k] = {"code": k, "label": lbl, "odds": v}

    hafu = {}
    if hafu_list:
        last_hf = hafu_list[-1]
        for k, lbl in HAFU_KEYS:
            v = _f(last_hf.get(k))
            if v:
                hafu[k] = {"code": k, "label": lbl, "odds": v}

    return {
        "match_id": int(res_row["matchId"]),
        "match_num": res_row.get("matchNumStr") or "",
        "business_date": res_row.get("matchDate") or "",
        "match_date": res_row.get("matchDate") or "",
        "match_time": "",
        "league": res_row.get("leagueNameAbbr") or res_row.get("leagueName") or "",
        "league_full": res_row.get("leagueName") or "",
        "league_color": res_row.get("leagueBackColor") or "336699",
        "home_team": res_row.get("homeTeam") or res_row.get("allHomeTeam") or "",
        "away_team": res_row.get("awayTeam") or res_row.get("allAwayTeam") or "",
        "home_team_id": res_row.get("homeTeamId"),
        "away_team_id": res_row.get("awayTeamId"),
        "home_rank": None,
        "away_rank": None,
        "goal_line": goal_line,
        "goal_line_str": goal_line_str or str(goal_line),
        "pool_flags": {
            "HAD": {"single": bool(res_row.get("bettingSingle")), "all_up": True},
            "HHAD": {"single": bool(res_row.get("bettingSingle")), "all_up": True},
            "TTG": {"single": True, "all_up": True},
            "CRS": {"single": True, "all_up": True},
            "HAFU": {"single": True, "all_up": True},
        },
        "pools": {"HAD": had, "HHAD": hhad, "TTG": ttg, "CRS": crs, "HAFU": hafu},
        "odds_history": oh,
        "feature": feature or {},
        "tables": tables or {},
    }


def run_historical_backtest(
    client: SportteryClient,
    config: Dict[str, Any],
    days: int = 7,
    max_matches: int = 36,
) -> Dict[str, Any]:
    """
    Run genuine historical backtesting on finished official Sporttery matches
    from the past N days using the active QuantEngine formula & weights.
    Evaluates:
      - Conservative single picks (High-prob main pool)
      - Value EV picks (Positive/Best EV main pool)
      - All-5-Pool Best Value picks
      - Daily 2x1 parlay simulation
      - Brier Score probability calibration vs Market odds
    """
    days = max(3, min(30, int(days)))
    max_matches = max(8, min(60, int(max_matches)))
    today = datetime.now()
    begin = (today - timedelta(days=days)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")

    raw_results = client.fetch_match_results(begin, end, page_size=30, max_pages=3)
    finished = [
        r for r in raw_results
        if _parse_score(r.get("sectionsNo999") or "") is not None
    ][:max_matches]

    if not finished:
        return {"ok": False, "error": "所选时间范围内未获取到官方完赛数据"}

    # Fetch historical bonus/feature/tables concurrently (heavily cached in SQLite!)
    enriched_rows: List[Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]] = []

    def _load(row: Dict[str, Any]):
        mid = int(row["matchId"])
        b = client.fetch_fixed_bonus(mid, cache_ttl=86400 * 30)
        f = client.fetch_match_feature(mid, cache_ttl=86400 * 30)
        t = client.fetch_match_tables(mid, cache_ttl=86400 * 30)
        return row, b, f, t

    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_load, r) for r in finished]
        for fut in as_completed(futs):
            try:
                enriched_rows.append(fut.result())
            except Exception:
                pass

    # Sort chronologically by date + matchNum
    enriched_rows.sort(key=lambda x: (x[0].get("matchDate") or "", x[0].get("matchNum") or ""))

    engine = QuantEngine(config)

    # Track 4 backtest strategies (100 RMB flat stake per bet for apples-to-apples ROI)
    flat_stake = 100.0
    strategies = {
        "conservative_main": {"name": "🛡️ 稳健主选 (HAD/HHAD)", "bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0, "curve": []},
        "value_main": {"name": "⚖️ EV价值主选 (HAD/HHAD)", "bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0, "curve": []},
        "all_pool_ev": {"name": "🎯 全5玩法EV精选", "bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0, "curve": []},
        "high_odds": {"name": "🔥 高赔搏冷 (>=2.8)", "bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0, "curve": []},
    }
    pool_stats = {p: {"bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0} for p in ("HAD", "HHAD", "TTG", "CRS", "HAFU")}
    brier_model_sum = 0.0
    brier_market_sum = 0.0
    brier_cnt = 0

    details: List[Dict[str, Any]] = []
    by_date_safe: Dict[str, List[Tuple[Dict[str, Any], bool]]] = {}

    for row, bonus, feat, tabs in enriched_rows:
        hist_m = _reconstruct_historical_match(row, bonus, feat, tabs)
        if not hist_m:
            continue
        analyzed = engine.analyze_match(hist_m)
        ft = _parse_score(row["sectionsNo999"])
        ht = _parse_score(row.get("sectionsNo1") or "")
        winners = resolve_winning_codes(ft, ht, hist_m["goal_line"])

        pools = analyzed["analysis"]["pools"]
        main_opts = pools["HAD"] + pools["HHAD"]
        all_opts = main_opts + pools["TTG"] + pools["CRS"] + pools["HAFU"]
        if not main_opts:
            continue

        # Brier score on HAD if available
        if pools["HAD"]:
            actual_had = winners["HAD"]
            for opt in pools["HAD"]:
                y = 1.0 if opt["code"] == actual_had else 0.0
                brier_model_sum += (opt["model_prob"] - y) ** 2
                brier_market_sum += (opt["market_prob"] - y) ** 2
            brier_cnt += 1

        # Pool-level accuracy for top-probability pick per pool
        for pcode in ("HAD", "HHAD", "TTG", "CRS", "HAFU"):
            if pools[pcode]:
                top_p = max(pools[pcode], key=lambda x: x["model_prob"])
                hit = winners.get(pcode) == top_p["code"]
                pool_stats[pcode]["bets"] += 1
                pool_stats[pcode]["stake"] += flat_stake
                if hit:
                    pool_stats[pcode]["wins"] += 1
                    pool_stats[pcode]["ret"] += flat_stake * top_p["odds"]

        def _record(skey: str, opt: Dict[str, Any]) -> bool:
            hit = winners.get(opt["pool"]) == opt["code"]
            st = strategies[skey]
            st["bets"] += 1
            st["stake"] += flat_stake
            ret = flat_stake * opt["odds"] if hit else 0.0
            if hit:
                st["wins"] += 1
                st["ret"] += ret
            cum_profit = round(st["ret"] - st["stake"], 2)
            st["curve"].append({"date": hist_m["match_date"], "match": hist_m["match_num"], "profit": cum_profit})
            return hit

        # Strategy 1: Conservative Main (highest prob*0.6 + ev*0.4)
        c_pick = max(main_opts, key=lambda x: x["model_prob"] * 0.60 + x["ev"] * 0.40)
        c_hit = _record("conservative_main", c_pick)
        by_date_safe.setdefault(hist_m["match_date"], []).append((c_pick, c_hit))

        # Strategy 2: Value Main (highest EV in HAD/HHAD with prob >= 25%)
        v_cands = [x for x in main_opts if x["model_prob"] >= 0.25] or main_opts
        v_pick = max(v_cands, key=lambda x: x["ev"])
        v_hit = _record("value_main", v_pick)

        # Strategy 3: All-5-Pool EV pick (prob >= 15%)
        a_cands = [x for x in all_opts if x["model_prob"] >= 0.15] or all_opts
        a_pick = max(a_cands, key=lambda x: x["ev"])
        a_hit = _record("all_pool_ev", a_pick)

        # Strategy 4: High-Odds Upset (>= 2.8)
        h_cands = [x for x in all_opts if x["odds"] >= 2.80 and x["model_prob"] >= 0.10]
        h_pick = max(h_cands, key=lambda x: x["ev"]) if h_cands else None
        h_hit = _record("high_odds", h_pick) if h_pick else None

        details.append(
            {
                "match_date": hist_m["match_date"],
                "match_num": hist_m["match_num"],
                "league": hist_m["league"],
                "home_team": hist_m["home_team"],
                "away_team": hist_m["away_team"],
                "ft_score": row["sectionsNo999"],
                "ht_score": row.get("sectionsNo1") or "",
                "goal_line": hist_m["goal_line_str"],
                "conservative_pick": f"[{c_pick['pool']}]{c_pick['label']} @{c_pick['odds']}",
                "conservative_hit": c_hit,
                "value_pick": f"[{v_pick['pool']}]{v_pick['label']} @{v_pick['odds']} (EV {v_pick['ev']*100:+.1f}%)",
                "value_hit": v_hit,
                "all_pool_pick": f"[{a_pick['pool']}]{a_pick['label']} @{a_pick['odds']}",
                "all_pool_hit": a_hit,
            }
        )

    # Simulate daily 2x1 parlay from top 2 conservative picks per day
    parlay_2x1 = {"name": "🏆 每日稳健2串1实盘回测", "bets": 0, "wins": 0, "stake": 0.0, "ret": 0.0, "curve": []}
    for dt, items in sorted(by_date_safe.items()):
        if len(items) < 2:
            continue
        items_sorted = sorted(items, key=lambda x: x[0]["model_prob"] * 0.6 + x[0]["ev"] * 0.4, reverse=True)
        leg1, hit1 = items_sorted[0]
        leg2, hit2 = items_sorted[1]
        parlay_2x1["bets"] += 1
        parlay_2x1["stake"] += flat_stake
        if hit1 and hit2:
            parlay_2x1["wins"] += 1
            parlay_2x1["ret"] += flat_stake * leg1["odds"] * leg2["odds"]
        parlay_2x1["curve"].append(
            {"date": dt, "match": f"{dt} 2串1", "profit": round(parlay_2x1["ret"] - parlay_2x1["stake"], 2)}
        )

    strategies["daily_2x1"] = parlay_2x1

    summary_strategies = []
    for k, st in strategies.items():
        profit = round(st["ret"] - st["stake"], 2)
        roi = round((profit / st["stake"]) * 100, 2) if st["stake"] > 0 else 0.0
        hit_rate = round((st["wins"] / st["bets"]) * 100, 1) if st["bets"] > 0 else 0.0
        summary_strategies.append(
            {
                "key": k,
                "name": st["name"],
                "bets": st["bets"],
                "wins": st["wins"],
                "hit_rate": hit_rate,
                "stake": round(st["stake"], 2),
                "return": round(st["ret"], 2),
                "profit": profit,
                "roi": roi,
                "curve": st["curve"],
            }
        )

    pool_summary = []
    for pcode, ps in pool_stats.items():
        profit = round(ps["ret"] - ps["stake"], 2)
        roi = round((profit / ps["stake"]) * 100, 2) if ps["stake"] > 0 else 0.0
        hr = round((ps["wins"] / ps["bets"]) * 100, 1) if ps["bets"] > 0 else 0.0
        pool_summary.append({"pool": pcode, "bets": ps["bets"], "wins": ps["wins"], "hit_rate": hr, "roi": roi})

    return {
        "ok": True,
        "range": {"begin": begin, "end": end, "days": days},
        "total_matches": len(details),
        "brier_model": round(brier_model_sum / brier_cnt, 4) if brier_cnt else None,
        "brier_market": round(brier_market_sum / brier_cnt, 4) if brier_cnt else None,
        "strategies": summary_strategies,
        "pool_summary": pool_summary,
        "details": details[::-1],
    }
