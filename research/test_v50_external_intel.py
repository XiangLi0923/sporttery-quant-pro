"""Unit tests for v5.0 external intelligence, bounded fusion weights, trap signals & smart parlay builder."""
from datetime import datetime, timedelta
import unittest

from backend import external_intel as ei
from backend.optimizer import evaluate_ticket
from backend.parlay_builder import build_smart_parlays
from backend.trap_radar import radar
from research.collect import TZ


def _make_match(
    mid, num, had_odds, had_probs, hhad_probs, gline=-1, exp_goals=2.70,
    stance="LEAN_STRAIGHT", badge="正路可搏", ttg_probs=None, external=None, trap=None,
):
    now = datetime.now(TZ)
    ko = now + timedelta(hours=3)
    latest = now - timedelta(minutes=10)
    had_opts = [
        {"match_id": mid, "match_num": num, "home_team": f"主{mid}", "away_team": f"客{mid}",
         "pool": "HAD", "code": c, "label": l, "odds": had_odds[i], "model_prob": had_probs[i],
         "market_prob": had_probs[i], "ev": round(had_probs[i] * had_odds[i] - 1.0, 4),
         "edge": 0.0, "single_allowed": True, "goal_line": 0}
        for i, (c, l) in enumerate([("H", "主胜"), ("D", "平局"), ("A", "客胜")])
    ]
    hh_odds = [2.40, 3.60, 1.72]
    hh_opts = [
        {"match_id": mid, "match_num": num, "home_team": f"主{mid}", "away_team": f"客{mid}",
         "pool": "HHAD", "code": c, "label": f"({gline:+d}){l}", "odds": hh_odds[i], "model_prob": hhad_probs[i],
         "market_prob": hhad_probs[i], "ev": round(hhad_probs[i] * hh_odds[i] - 1.0, 4),
         "edge": 0.0, "single_allowed": True, "goal_line": gline}
        for i, (c, l) in enumerate([("H", "让胜"), ("D", "让平"), ("A", "让负")])
    ]
    ttg_probs = ttg_probs or [0.08, 0.19, 0.27, 0.23, 0.12, 0.06, 0.03, 0.02]
    ttg_odds = [8.5, 4.1, 3.1, 3.5, 5.2, 9.0, 16.0, 26.0]
    ttg_opts = [
        {"match_id": mid, "match_num": num, "home_team": f"主{mid}", "away_team": f"客{mid}",
         "pool": "TTG", "code": f"s{k}", "label": f"{k}球" if k < 7 else "7+球",
         "odds": ttg_odds[k], "model_prob": ttg_probs[k], "market_prob": ttg_probs[k],
         "ev": round(ttg_probs[k] * ttg_odds[k] - 1.0, 4), "edge": 0.0, "single_allowed": True, "goal_line": 0}
        for k in range(8)
    ]
    rec = had_opts[0] if stance == "LEAN_STRAIGHT" else (hh_opts[2] if stance == "FADE_UPSET" else None)
    return {
        "match_id": mid, "match_num": num, "league": "英超",
        "business_date": ko.strftime("%Y-%m-%d"),
        "match_date": ko.strftime("%Y-%m-%d"),
        "match_time": ko.strftime("%H:%M:%S"),
        "home_team": f"主{mid}", "away_team": f"客{mid}",
        "goal_line": gline, "goal_line_str": f"{gline:+d}",
        "pool_flags": {
            "HAD": {"status": "Selling", "single": True, "all_up": True},
            "HHAD": {"status": "Selling", "single": True, "all_up": True},
            "TTG": {"status": "Selling", "single": True, "all_up": True},
        },
        "analysis": {
            "expected_total_goals": exp_goals,
            "pools": {"HAD": had_opts, "HHAD": hh_opts, "TTG": ttg_opts},
        },
        "review": {
            "latest": latest.isoformat(),
            "scheduled": ko.isoformat(),
            "conflicts": [],
        },
        "fundamentals": {"injuries": {"available": False}},
        "fusion": {"same_odds_detail": {}, "strength_detail": {"available": False}},
        "trap": trap,
        "verdict": {"stance": stance, "badge": badge, "recommended": rec, "counter": rec if stance == "FADE_UPSET" else None},
        "external": external or {},
    }


class TestV50ExternalIntel(unittest.TestCase):
    def test_american_to_decimal(self):
        self.assertAlmostEqual(ei.american_to_decimal(165), 2.65, places=3)
        self.assertAlmostEqual(ei.american_to_decimal(-180), 1.5556, places=3)
        self.assertAlmostEqual(ei.american_to_decimal("+100"), 2.0, places=3)
        self.assertIsNone(ei.american_to_decimal(0))
        self.assertIsNone(ei.american_to_decimal(None))

    def test_solve_ou_expected_goals(self):
        # Heavy Under 2.5 -> mu clearly below 2.5
        mu_low = ei.solve_ou_expected_goals(2.5, 2.40, 1.5556)
        self.assertIsNotNone(mu_low)
        self.assertLess(mu_low, 2.35)
        self.assertGreater(mu_low, 2.0)
        # Heavy Over 2.5 -> mu clearly above 2.8
        mu_hi = ei.solve_ou_expected_goals(2.5, 1.645, 2.15)
        self.assertGreater(mu_hi, 2.85)
        # Quarter line 2.75 even odds -> near 2.75-2.9
        mu_q = ei.solve_ou_expected_goals(2.75, 1.92, 1.92)
        self.assertTrue(2.60 <= mu_q <= 3.15)

    def test_shot_xg_calibration(self):
        # Typical match: 14 shots, 5 on target, 3 blocked, 0 PK -> ~1.32 xG (Opta mean)
        xg = ei.compute_shot_xg({"totalShots": 14, "shotsOnTarget": 5, "blockedShots": 3, "penaltyKickShots": 0})
        self.assertTrue(1.15 <= xg <= 1.50)
        # Penalty adds ~0.76
        xg_pk = ei.compute_shot_xg({"totalShots": 1, "shotsOnTarget": 1, "blockedShots": 0, "penaltyKickShots": 1})
        self.assertAlmostEqual(xg_pk, 0.76, places=2)

    def test_weather_multiplier(self):
        self.assertEqual(ei.compute_weather_multiplier(0.0, 12.0)[0], 1.0)
        self.assertEqual(ei.compute_weather_multiplier(2.2, 15.0)[0], 0.95)
        self.assertEqual(ei.compute_weather_multiplier(0.0, 32.0)[0], 0.95)
        self.assertEqual(ei.compute_weather_multiplier(5.0, 10.0)[0], 0.90)
        self.assertEqual(ei.compute_weather_multiplier(0.0, 42.0)[0], 0.90)

    def test_clv_edge_positive_value(self):
        clv = ei.compute_clv_edge({"p_ext_had": [0.58, 0.24, 0.18]}, {"H": 1.80, "D": 3.50, "A": 4.40})
        self.assertTrue(clv["available"])
        self.assertEqual(clv["best_code"], "H")
        self.assertAlmostEqual(clv["best_edge"], 0.044, places=3)
        self.assertTrue(clv["positive_value"])

    def test_trap_radar_v50_external_signals(self):
        m = _make_match(
            101, "周六099", [1.50, 4.00, 5.50], [0.62, 0.22, 0.16], [0.35, 0.27, 0.38],
            external={
                "ext_odds": {"p_ext_had": [0.55, 0.25, 0.20]},
                "fatigue": {"available": True, "fatigued_side": "H", "home_rest_days": 3, "away_rest_days": 7, "summary": "主队仅休3天"},
                "xg_proxy": {"available": True, "home": {"n": 3, "luck_total": 2.8, "xg_net": -0.35}, "away": {"n": 3, "luck_total": 0.0, "xg_net": 0.1}},
            },
        )
        tr = radar(m)
        self.assertIsNotNone(tr)
        # 12 (外盘看淡) + 10 (魔鬼赛程疲劳) + 10 (射门质量虚高) = 32 -> MEDIUM
        self.assertGreaterEqual(tr["trap_score"], 32)
        texts = " ".join(r["reason"] for r in tr["reasons"])
        self.assertIn("外盘", texts)
        self.assertIn("赛程", texts)
        self.assertIn("射门质量", texts)

    def test_fault_tolerant_5x6_and_6x7(self):
        legs = [
            {"match_id": i, "match_num": f"周六00{i}", "pool": "HAD", "code": "H", "label": "主胜",
             "odds": 1.60, "model_prob": 0.56, "single_allowed": True}
            for i in range(1, 7)
        ]
        r56 = evaluate_ticket(legs[:5], ["5x6"], multiple=1)
        self.assertTrue(r56["valid"])
        self.assertEqual(r56["bet_count"], 6)
        self.assertEqual(r56["stake"], 12.0)
        self.assertGreater(r56["expected_prob"], 0.20)  # 4/5 or 5/5 far higher than pure 5/5!

        r67 = evaluate_ticket(legs, ["6x7"], multiple=1)
        self.assertTrue(r67["valid"])
        self.assertEqual(r67["bet_count"], 7)
        self.assertEqual(r67["stake"], 14.0)

    def test_smart_parlay_builder_filters_mosquito_and_traps(self):
        now = datetime.now(TZ)
        matches = [
            # Mosquito 1.12 odds -> must NOT be chosen as a straight leg!
            _make_match(1, "周六001", [1.12, 7.50, 14.0], [0.83, 0.11, 0.06], [0.40, 0.22, 0.38], gline=-2, stance="SKIP_OVERHEATED"),
            # One-goal trap (-1)让胜 with 让平=29% -> HHAD H must be filtered, HAD H @1.52 ok
            _make_match(2, "周六002", [1.52, 3.80, 5.50], [0.62, 0.22, 0.16], [0.33, 0.29, 0.38], gline=-1, stance="LEAN_STRAIGHT"),
            # Clean straight picks + TTG candidates
            _make_match(3, "周六003", [1.46, 4.10, 5.80], [0.63, 0.21, 0.16], [0.36, 0.26, 0.38], gline=-1, stance="LEAN_STRAIGHT"),
            _make_match(4, "周六004", [1.73, 3.55, 4.20], [0.53, 0.25, 0.22], [0.28, 0.25, 0.47], gline=-1, stance="LEAN_STRAIGHT"),
            _make_match(5, "周六005", [1.80, 3.30, 3.90], [0.51, 0.26, 0.23], [0.24, 0.25, 0.51], gline=-1, stance="SKIP_SPLIT",
                        ttg_probs=[0.09, 0.24, 0.28, 0.20, 0.10, 0.05, 0.02, 0.02]),
            _make_match(6, "周六006", [1.70, 3.50, 4.20], [0.50, 0.26, 0.24], [0.24, 0.26, 0.50], gline=-1, stance="FADE_UPSET",
                        trap={"level": "HIGH", "fav_side": "H", "trap_score": 48},
                        ttg_probs=[0.08, 0.22, 0.27, 0.22, 0.11, 0.05, 0.03, 0.02]),
            _make_match(7, "周六007", [1.95, 3.25, 3.50], [0.49, 0.26, 0.25], [0.22, 0.24, 0.54], gline=-1, stance="SKIP_SPLIT"),
        ]
        plans = build_smart_parlays(matches, now)
        keys = [p["key"] for p in plans]
        self.assertIn("smart_5x1_dual", keys)
        self.assertIn("smart_5x1_pure", keys)
        self.assertIn("smart_6x1_dual", keys)
        self.assertIn("smart_5x6_safe", keys)
        for p in plans:
            for leg in p["legs"]:
                # Never mosquito odds < 1.25
                self.assertGreaterEqual(leg["odds"], 1.25)
                # Never FADE_UPSET favorite HAD H on match 6
                self.assertFalse(leg["match_id"] == 6 and leg["pool"] == "HAD" and leg["code"] == "H")


if __name__ == "__main__":
    unittest.main()
