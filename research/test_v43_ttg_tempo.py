"""Verification of v4.3 goal-tempo split, injury/fundamental straight lanes, TTG hero & slip warnings."""
import unittest
from datetime import datetime, timedelta

from backend import daily, decision
from backend.optimizer import evaluate_ticket
from backend.trap_radar import radar
from backend.verdict import judge_match
from research.collect import TZ


class V43TtgAndTempoTests(unittest.TestCase):
    def test_shootout_tempo_does_not_penalize_same_odds_or_fade_handicap(self):
        m = {
            "match_id": 1,
            "match_num": "周五001",
            "home_team": "西悉尼",
            "away_team": "麦克阿瑟",
            "goal_line": -1,
            "goal_line_str": "-1",
            "review": {"age": 10, "conflicts": [], "probabilities": {}},
            "pool_flags": {
                "HAD": {"status": "Selling", "single": False, "all_up": True},
                "HHAD": {"status": "Selling", "single": False, "all_up": True},
            },
            "analysis": {
                "expected_total_goals": 3.45,
                "pools": {
                    "HAD": [
                        {"code": "H", "label": "主胜", "odds": 1.50, "market_prob": 0.625, "model_prob": 0.601, "ev": -0.098},
                        {"code": "D", "label": "平局", "odds": 4.16, "market_prob": 0.200, "model_prob": 0.203, "ev": -0.156},
                        {"code": "A", "label": "客胜", "odds": 4.30, "market_prob": 0.175, "model_prob": 0.196, "ev": -0.158},
                    ],
                    "HHAD": [
                        {"code": "A", "label": "(-1)让负", "odds": 2.20, "market_prob": 0.399, "model_prob": 0.399, "ev": -0.123},
                        {"code": "H", "label": "(-1)让胜", "odds": 2.48, "market_prob": 0.354, "model_prob": 0.354, "ev": -0.122},
                        {"code": "D", "label": "(-1)让平", "odds": 3.55, "market_prob": 0.247, "model_prob": 0.247, "ev": -0.122},
                    ],
                },
            },
            "fusion": {
                "same_odds_detail": {"cohorts": {"all": {"n": 500, "rates": [0.560, 0.230, 0.210]}}},
                "strength_detail": {"available": True, "home_elo": 1520, "away_elo": 1490},
            },
            "fundamentals": {},
        }
        # In >=3.20 shootout, generic 5Y same-odds penalty is suppressed; only Elo<65 (+25) fires
        t = radar(m)
        self.assertTrue(t["tempo_shootout"])
        self.assertEqual(t["trap_score"], 25)
        self.assertEqual(t["level"], "MEDIUM")

        # Even if hard GK injury pushes shootout into HIGH, verdict must be SHOOTOUT_WATCH (no counter fade!)
        m["fundamentals"] = {
            "injuries": {
                "available": True,
                "home_summary": {"key_gk_out": True, "impact_score": 2.5, "core": ["G1"]},
                "away_summary": {"key_gk_out": False, "impact_score": 0.0, "core": []},
            }
        }
        m["trap"] = radar(m)
        self.assertEqual(m["trap"]["level"], "HIGH")
        v = judge_match(m, True)
        self.assertEqual(v["stance"], "SHOOTOUT_WATCH")
        self.assertIsNone(v["counter"])

    def test_injury_dominance_exemption_and_strong_fundamental_mid_lane(self):
        # Like Lorient (0020): 20-pt MEDIUM same-odds gap, but rival missing 5 core starters -> QUALIFIES!
        r_lorient = {
            "id": 20,
            "age_min": 15,
            "conflict": False,
            "trap_level": "MEDIUM",
            "trap_score": 20,
            "fav_inj_adv": 3.3,
            "rival_core": 5,
            "own_gk_out": False,
            "elo_fav_diff": 221.0,
            "odds": {"H": 1.52, "D": 3.45, "A": 5.22},
            "models": {
                "fusion": {"HAD": [0.633, 0.232, 0.135]},
                "market": {"HAD": [0.610, 0.240, 0.150]},
                "strength_5y": {"HAD": [0.650, 0.220, 0.130]},
            },
        }
        # Like Lazio (0004): 0-trap mid-odds @1.77, p=52%, Elo +202, corroborated by strength_5y -> QUALIFIES!
        r_lazio = {
            "id": 4,
            "age_min": 15,
            "conflict": False,
            "trap_level": None,
            "trap_score": 0,
            "fav_inj_adv": 0.0,
            "rival_core": 1,
            "own_gk_out": False,
            "elo_fav_diff": 202.0,
            "odds": {"H": 3.33, "D": 3.65, "A": 1.77},
            "models": {
                "fusion": {"HAD": [0.248, 0.232, 0.520]},
                "market": {"HAD": [0.260, 0.235, 0.505]},
                "strength_5y": {"HAD": [0.210, 0.230, 0.560]},
            },
        }
        out = decision.choose([r_lazio, r_lorient])
        self.assertEqual(out["qualified"], 2)
        self.assertEqual(out["calls"]["main"], [20, 0])
        self.assertEqual(decision.assess(r_lazio)["mode"], "strong_fundamental")
        self.assertEqual(decision.assess(r_lorient)["mode"], "injury_dominance")

    def test_slip_one_goal_margin_and_long_parlay_warnings(self):
        m_lorient = {
            "match_id": 20,
            "match_num": "周六020",
            "goal_line": -1,
            "verdict": {"stance": "LEAN_STRAIGHT"},
            "trap": None,
            "analysis": {
                "pools": {
                    "HAD": [
                        {"match_id": 20, "match_num": "周六020", "pool": "HAD", "code": "H", "label": "主胜", "odds": 1.52, "model_prob": 0.633, "goal_line": 0},
                    ],
                    "HHAD": [
                        {"match_id": 20, "match_num": "周六020", "pool": "HHAD", "code": "H", "label": "(-1)让胜", "odds": 2.82, "model_prob": 0.339, "goal_line": -1},
                        {"match_id": 20, "match_num": "周六020", "pool": "HHAD", "code": "D", "label": "(-1)让平", "odds": 3.15, "model_prob": 0.295, "goal_line": -1},
                    ],
                }
            },
        }
        leg_hh = m_lorient["analysis"]["pools"]["HHAD"][0]
        other_legs = [
            {"match_id": 100 + i, "match_num": f"周六00{i}", "pool": "HAD", "code": "H", "label": "主胜", "odds": 1.80, "model_prob": 0.50, "goal_line": 0}
            for i in range(1, 4)
        ]
        res = evaluate_ticket([leg_hh] + other_legs, ["4x1"], multiple=1, matches_by_id={20: m_lorient})
        joined = " | ".join(res["warnings"])
        self.assertIn("一球卡盘提醒", joined)
        self.assertIn("长串风控提醒", joined)


if __name__ == "__main__":
    unittest.main()
