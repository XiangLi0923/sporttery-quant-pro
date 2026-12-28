"""Independent cases for finality, team order, goal accounting and filtering."""
import unittest

from research.sunday_review import espn_result, experiments, score, sunday_result


class SundayChecks(unittest.TestCase):
    def setUp(self):
        self.ids = ('9', '15', '26')
        self.ko = '2026-12-28T03:00:00+08:00'
        self.game = dict(id='9', date='2026-12-27T19:00Z', status=dict(type=dict(completed=True)),
                         competitors=[dict(homeAway='away', team=dict(id='26'), score='1'),
                                      dict(homeAway='home', team=dict(id='15'), score='1')])
        self.plays = [
            dict(type=dict(text='Own Goal'), scoringPlay=True, period=dict(number=1),
                 team=dict(id='26'), participants=[dict(team=dict(id='15'))]),
            dict(type=dict(text='Halftime')),
            dict(type=dict(text='Goal'), scoringPlay=True, period=dict(number=2), team=dict(id='15'))]
        self.data = dict(header=dict(competitions=[self.game]), keyEvents=self.plays)

    def test_own_goal_and_overnight_kickoff(self):
        self.assertEqual(espn_result(self.data, self.ids, self.ko), dict(ht='0:1', ft='1:1'))

    def test_bad_identity_or_incomplete_event(self):
        for ids in [('9', '26', '15'), ('8', '15', '26')]:
            with self.assertRaises(ValueError):
                espn_result(self.data, ids, self.ko)
        self.game['status']['type']['completed'] = False
        with self.assertRaises(ValueError):
            espn_result(self.data, self.ids, self.ko)

    def test_missing_half_and_goal_discrepancy(self):
        for missing in (0, 1, 2):
            partial = dict(self.data, keyEvents=[p for i, p in enumerate(self.plays) if i != missing])
            with self.assertRaises(ValueError):
                espn_result(partial, self.ids, self.ko)

    def test_teams_checked_before_scoring(self):
        match = dict(homeTeamId=1, awayTeamId=2, matchDate='2026-12-28')
        with self.assertRaises(ValueError):
            sunday_result({}, dict(question=dict(match=match)), dict(match, homeTeamId=3), self.ids)

    def test_same_games_and_skipped_results(self):
        p = [.4, .35, .25]
        live = dict(zip('HDA', p))
        first = [dict(id=i, num=str(i), original=live, market=live, strength=p, calibrated=p)
                 for i in range(2)]
        second = [dict(draw_trial=p, first_keep=i == 1, trial_keep=False, live_keep=i == 0,
                       goals_trial=1., goals_base=1., low_trial=.5, low_base=.5) for i in range(2)]
        results = experiments(first, second, {0: ((1, 0), None), 1: ((0, 1), None)})
        self.assertEqual(results['original']['kept']['hits'], 1)
        self.assertEqual(results['calibrated']['kept']['hits'], 0)
        self.assertEqual(results['draw_trial']['kept']['games'], [])
        self.assertEqual(results['draw_trial']['skipped']['hits'], 1)
        self.assertEqual(results['trial']['rmse'], 0.)
        self.assertEqual(results['trial']['low_brier'], .25)

    def test_multiclass_error_and_rounding(self):
        self.assertEqual(score([[2., 1., 1.]], [0])['brier'], .375)
        with self.assertRaises(ValueError):
            score([[.5, .2, .3]], [])
