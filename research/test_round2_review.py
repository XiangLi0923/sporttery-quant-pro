import json
import unittest
from unittest.mock import patch

import numpy as np

from research import round2_review as model
from research import round2_shadow as shadow


class RoundTwoTest(unittest.TestCase):
    def test_time_window(self):
        def game(day, goals, league=7):
            return (day,day,1,2,0,goals,0,league)
        # For a sale on Jan 2, Jan 1 is excluded. 2025 had 365 days.
        valid = game('2025-01-01',2)
        rows = [game('2024-12-31',8), valid, game('2026-01-01',7),
                game('2026-01-02',5), game('2026-01-03',6)]
        np.testing.assert_allclose(model.LeagueHistory(rows).rates(7,'2026-01-02'),[2,0])

    def test_unknown_league_and_small_sample(self):
        rows = [('','2025-02-01',0,0,0,1,1,3),('','2025-05-01',0,0,1,4,0,5)]
        table = model.LeagueHistory(rows)
        np.testing.assert_allclose(table.rates(4,'2026-01-02'), [3,.5])
        np.testing.assert_allclose(table.rates(3,'2026-01-02'), [152/51,26/51])
        np.testing.assert_allclose(table.rates(3,'2024-01-02'), [2.6,.25])

    @patch.object(model.old,'features',return_value=None)
    def test_unseen_team(self, mocked):
        self.assertIsNone(model.inputs(model.LeagueHistory([]),1,2,5,'2026-01-02'))

    def test_fit_intercept(self):
        x = np.ones((6,1))
        for y,binary in [(np.array([0,1,0,1,0,0]),True),(np.arange(6),False)]:
            fit = model.fit(x,y,binary)
            np.testing.assert_allclose(model.mean(x,fit,binary),y.mean(),atol=1e-6)

    def test_draw_calibration_keeps_side_ratio(self):
        q = model.combine(np.array([[.5,.25,.25]]),np.array([.4]))
        np.testing.assert_allclose(q,[[.4,.4,.2]])
        self.assertAlmostEqual(q.sum(),1.)

    def test_abstain(self):
        p = np.array([[.55,.4,.05],[.55,.41,.04],[.54,.23,.23]])
        keep = model.accepted(p)
        self.assertEqual(keep.tolist(),[True,False,False])
        z = model.selective(p,np.array([0,1,0]),keep)
        self.assertEqual(z['kept']['hits'],1)
        self.assertEqual(z['skipped']['n'],2)
        self.assertEqual(z['skipped']['hits'],1)
        empty = model.selective(p,np.array([0,1,0]),np.zeros(3,dtype=bool))
        self.assertIsNone(empty['kept']['accuracy'])

    def test_paired_result_consistency(self):
        r = json.loads(shadow.RUN.read_bytes())
        prior = json.loads((model.ROOT/'reports/round1-strength-20261227.json').read_bytes())
        for year,fold in r['folds'].items():
            self.assertLess(fold['last_train'],model.old.safe_before(fold['first_sale']))
            self.assertEqual(fold['compare']['base'],prior['folds'][year]['candidate'])
        self.assertEqual(r['overall']['compare']['base'],prior['overall']['candidate'])

    def test_sealed_sunday(self):
        current = json.loads(shadow.TARGET.read_bytes())
        prior = json.loads(shadow.PRIOR.read_bytes())
        self.assertEqual(current['original_sha256'],shadow.digest(shadow.PRIOR.read_bytes()))
        self.assertEqual(current['replay_sha256'],shadow.digest(shadow.RUN.read_bytes()))
        self.assertEqual(len(current['matches']),6)
        for earlier,later in zip(prior['matches'],current['matches']):
            self.assertLess(current['created'],later['ko'])
            self.assertEqual(earlier['fid'],later['fid'])
            np.testing.assert_allclose(earlier['calibrated'],later['first'])
            self.assertAlmostEqual(sum(later['draw_trial']),1.)
            self.assertGreater(later['goals_trial'],0)
            self.assertLessEqual(later['low_trial'],1)
