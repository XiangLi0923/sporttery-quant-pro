"""Verification of v4.2 unified verdict, de-bloated radar, HHAD-only support, and anti-dup ledger."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
from backend import backtester, daily, database as db, decision, fusion, observatory as o, personal as p
from backend.trap_radar import radar
from backend.verdict import judge_match
from research.collect import TZ
from research.test_workbench import _synthetic_fixture


class UnifiedVerdictV42Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.patches = [
            patch.object(db, "DB_PATH", self.dir / "sim.db"),
            patch.object(p, "DB", self.dir / "personal.db"),
            patch.object(o, "DB", self.dir / "obs.db"),
        ]
        for pt in self.patches:
            pt.start()
        db.init_db()
        self.s = Mock()
        self.p_client = patch.object(app, "client", self.s)
        self.p_client.start()
        self.c = app.app.test_client()

    def tearDown(self):
        self.p_client.stop()
        for pt in reversed(self.patches):
            pt.stop()
        self._tmp.cleanup()

    def test_debloated_radar_does_not_cry_wolf_on_1goal_handicap(self):
        # Clean 1.48 favorite with normal 26% 1-goal handicap draw and only 2.1% 5Y gap -> 0 points (LOW)
        m = {
            "home_team": "甲",
            "away_team": "乙",
            "goal_line": -1,
            "analysis": {
                "pools": {
                    "HAD": [
                        {"code": "H", "odds": 1.48, "market_prob": 0.634, "model_prob": 0.625},
                        {"code": "D", "odds": 3.90, "market_prob": 0.220, "model_prob": 0.225},
                        {"code": "A", "odds": 5.40, "market_prob": 0.146, "model_prob": 0.150},
                    ],
                    "HHAD": [
                        {"code": "H", "odds": 2.40, "model_prob": 0.365},
                        {"code": "D", "odds": 3.35, "model_prob": 0.260},
                        {"code": "A", "odds": 2.35, "model_prob": 0.375},
                    ],
                }
            },
            "fusion": {
                "same_odds_detail": {
                    "cohorts": {"all": {"n": 400, "rates": [0.613, 0.220, 0.167]}},
                    "hhad_same_line": {"raw_probs": {"D": 0.265}},
                }
            },
            "fundamentals": {},
        }
        t = radar(m)
        self.assertEqual(t["trap_score"], 0)
        self.assertEqual(t["level"], "LOW")

        # Moderate 4.0% 5Y gap alone -> 20 points (MEDIUM: skip straight, not HIGH alarm)
        m["fusion"]["same_odds_detail"]["cohorts"]["all"]["rates"] = [0.594, 0.230, 0.176]
        t_med = radar(m)
        self.assertEqual(t_med["trap_score"], 20)
        self.assertEqual(t_med["level"], "MEDIUM")

        # Severe 6.5% gap (30) + GK out (32) -> 62 points (HIGH: veto straight & counter-bet)
        m["fusion"]["same_odds_detail"]["cohorts"]["all"]["rates"] = [0.569, 0.240, 0.191]
        m["fundamentals"] = {
            "injuries": {
                "available": True,
                "home_summary": {"key_gk_out": True, "impact_score": 2.0},
                "away_summary": {"key_gk_out": False, "impact_score": 0.0},
            }
        }
        t_hi = radar(m)
        self.assertEqual(t_hi["trap_score"], 62)
        self.assertEqual(t_hi["level"], "HIGH")

    def test_trap_vetoes_daily_recommendation_and_mid_odds_value_qualifies(self):
        # Match 101: 1.44 heavy favorite with MEDIUM trap (like Braga) -> MUST BE VETOED
        r_braga = {
            "id": 101,
            "age_min": 20,
            "conflict": False,
            "trap_level": "MEDIUM",
            "odds": {"H": 5.72, "D": 3.70, "A": 1.44},
            "models": {
                "fusion": {"HAD": [0.150, 0.226, 0.624]},
                "market": {"HAD": [0.130, 0.217, 0.653]},
                "same_odds": {"HAD": [0.160, 0.227, 0.613]},
            },
        }
        # Match 102: 1.33 favorite with HIGH trap (like Liverpool) -> MUST BE VETOED
        r_liv = dict(r_braga, id=102, trap_level="HIGH", odds={"H": 6.8, "D": 4.3, "A": 1.33})
        out_empty = decision.choose([r_braga, r_liv])
        self.assertIsNone(out_empty["pick"])
        self.assertEqual(out_empty["qualified"], 0)

        # Match 103: 1.88 mid-odds match where model has +2.5% positive edge corroborated by 5Y strength -> QUALIFIES!
        r_val = {
            "id": 103,
            "age_min": 15,
            "conflict": False,
            "trap_level": None,
            "odds": {"H": 1.88, "D": 3.30, "A": 3.60},
            "models": {
                "fusion": {"HAD": [0.515, 0.265, 0.220]},
                "market": {"HAD": [0.485, 0.275, 0.240]},
                "strength_5y": {"HAD": [0.530, 0.250, 0.220]},
            },
        }
        out_val = decision.choose([r_braga, r_liv, r_val])
        self.assertEqual(out_val["calls"]["main"], [103, 0])

    def _fresh_fixture(self):
        r = _synthetic_fixture()
        now_dt = datetime.now(TZ)
        upd = now_dt - timedelta(minutes=10)
        r["matchDate"] = r["businessDate"] = (now_dt.date() + timedelta(days=1)).isoformat()
        for pool in ("had", "hhad", "ttg", "crs", "hafu"):
            if r.get(pool):
                r[pool] = dict(r[pool], updateDate=upd.date().isoformat(), updateTime=upd.strftime("%H:%M:%S"))
        return r

    def test_hhad_only_porto_and_had_hhad_equivalence(self):
        porto = self._fresh_fixture()
        porto["matchId"] = 2043707
        porto["matchNumStr"] = "周一004"
        porto["homeTeamAbbName"] = "波尔图"
        porto["awayTeamAbbName"] = "葡国民"
        porto["had"] = {}
        porto["poolList"] = [x for x in porto["poolList"] if x["poolCode"] != "HAD"]
        porto["hhad"] = dict(porto["hhad"], goalLine="-2", h="1.87", d="3.35", a="3.27")

        normal = self._fresh_fixture()
        normal["matchId"] = 2043705
        normal["matchNumStr"] = "周一002"
        normal["hhad"] = dict(normal["hhad"], goalLine="-1", h="2.45", d="3.30", a="2.32")

        self.s.session.get.return_value.json.return_value = {
            "success": True,
            "value": {"lastUpdateTime": "", "matchInfoList": [{"subMatchList": [normal, porto]}]},
        }
        dash = self.c.get("/api/dashboard?refresh=1").json
        by_id = {m["match_id"]: m for m in dash["matches"]}
        self.assertIn(2043707, by_id)
        m_porto = by_id[2043707]
        self.assertEqual(m_porto["verdict"]["stance"], "HHAD_ONLY")
        self.assertEqual(m_porto["analysis"]["pools"]["HAD"], [])
        self.assertEqual(len(m_porto["analysis"]["pools"]["HHAD"]), 3)
        self.assertTrue(m_porto["fusion"]["hhad_only"])

        # Verify exact HAD <-> (-1) HHAD equivalence on normal match
        m_norm = by_id[2043705]
        p_had = {o["code"]: o["model_prob"] for o in m_norm["analysis"]["pools"]["HAD"]}
        p_hh = {o["code"]: o["model_prob"] for o in m_norm["analysis"]["pools"]["HHAD"]}
        self.assertAlmostEqual(p_had["H"], p_hh["H"] + p_hh["D"], delta=0.001)
        self.assertAlmostEqual(1.0 - p_had["H"], p_hh["A"], delta=0.001)

    def test_anti_duplicate_ticket_and_early_dead_parlay_settlement(self):
        r1 = _synthetic_fixture()
        r1["matchId"] = 9001
        r1["matchNumStr"] = "周六004"
        r2 = _synthetic_fixture()
        r2["matchId"] = 9002
        r2["matchNumStr"] = "周一002"
        self.s.session.get.return_value.json.return_value = {
            "success": True,
            "value": {"lastUpdateTime": "", "matchInfoList": [{"subMatchList": [r1, r2]}]},
        }
        dash = self.c.get("/api/dashboard?refresh=1").json
        leg1 = dash["matches"][0]["analysis"]["pools"]["HHAD"][0]
        leg2 = dash["matches"][1]["analysis"]["pools"]["HAD"][0]
        payload = {"title": "双关测试", "legs": [leg1, leg2], "pass_types": ["2x1"], "multiple": 2}

        res1 = self.c.post("/api/tickets", json=payload)
        self.assertEqual(res1.status_code, 200)
        tid = res1.json["ticket_id"]

        # Immediate duplicate submission within 15s must be rejected (400)
        res_dup = self.c.post("/api/tickets", json=payload)
        self.assertEqual(res_dup.status_code, 400)
        self.assertIn("请勿重复提交", res_dup.json["error"])

        # Only match 9001 finishes and loses (e.g. pick code != actual winner), 9002 still unplayed -> 2x1 settles LOST immediately!
        lose_score = "0:3" if leg1["code"] in ("H", "D") else "4:0"
        self.s.fetch_recent_results_map.return_value = {
            9001: {"sectionsNo999": lose_score, "sectionsNo1": "0:1", "goalLine": str(leg1["goal_line"])}
        }
        settle_res = self.c.post("/api/tickets/settle", json={}).json
        self.assertEqual(settle_res["settled"], 1)
        tk = self.c.get("/api/tickets").json["tickets"][0]
        self.assertEqual(tk["status"], "LOST")
        self.assertEqual(tk["profit"], -4.0)

        # Delete endpoint removes ticket cleanly
        self.assertEqual(self.c.delete(f"/api/tickets/{tid}").status_code, 200)
        self.assertEqual(self.c.get("/api/tickets").json["summary"]["total_count"], 0)


if __name__ == "__main__":
    unittest.main()
