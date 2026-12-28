import unittest
from copy import deepcopy

from backend.enrichment import build_fundamentals_view
from backend.quant_engine import _extract_fundamental_signals
from backend.trap_radar import radar
from research.form_evidence import compare_inputs, performance, player_line, profile


class FormTests(unittest.TestCase):
    def test_competitions_and_future(self):
        events = [dict(at=f'2026-12-{i:02}T01:00:00+00:00', id=i, complete=i!=4,
                       league='cup' if i==2 else 'league', gf=x, ga=1, home=i==3)
                  for i,x in enumerate([0,7,1,4,8],1)]
        when = '2026-12-05T09:00:00+08:00'
        total = profile(events,when)
        self.assertEqual((total['n'],total['gf'],total['other_mean']), (3,8,.5))
        self.assertEqual(profile(events,when,'league')['gf'],1)
        self.assertEqual(profile(events,when,'league',True)['draws'],1)
        self.assertIsNone(total['shots'])
        with self.assertRaises(ValueError):
            profile(events+events,when)

    def test_player_identity(self):
        stats = [dict(name=k,value=i) for i,k in enumerate(('totalGoals','goalAssists','shotsOnTarget','totalShots'))]
        roster = [dict(athlete=dict(id='2'),text='replaced by 1'),
                  dict(athlete=dict(id='1'),starter=False,subbedIn=True,stats=stats)]
        v = dict(rosters=[dict(team=dict(id='A'),roster=roster)])
        self.assertEqual(player_line(v,'A','1'),[0,3,2,0,1])
        with self.assertRaises(ValueError):
            player_line(v,'B','1')

    def test_penalty_event(self):
        teams = [dict(team=dict(id=t),statistics=[dict(name=k,displayValue='0' if k=='penaltyKickGoals' else '4')
                 for k in ['totalShots','shotsOnTarget','penaltyKickGoals']]) for t in 'AB']
        data = dict(boxscore=dict(teams=teams))
        self.assertIsNone(performance(data,'A')['scored_penalties'])
        data['keyEvents'] = [dict(type=dict(text='Penalty - Scored'),team=dict(id=t)) for t in 'ABA']
        self.assertEqual(performance(data,'A')['scored_penalties'],2)

    def test_field_separation(self):
        a,b=compare_inputs(dict(feature=dict(last={}, sameHomeAway={},
                  eachHomeAway=dict(homeScoreRatio='33',awayScoreRatio='37'),
                  eachSameHomeAway=dict(homeScoreRatio='50',awayScoreRatio='30'))))
        self.assertIsNone(a['diff_last'])
        self.assertEqual((b['diff_last'],b['diff_ha'],b['diff_h2h']),(-.04,.2,None))


def block(w, d, l, home, away):
    return dict(totalLegCnt=w+d+l, homeWinGoalMatchCnt=w, homeDrawMatchCnt=d,
                homeLossGoalMatchCnt=l, awayWinGoalMatchCnt=l, awayDrawMatchCnt=d,
                awayLossGoalMatchCnt=w, homeScoreRatio=home, awayScoreRatio=away)


class RecordMappingTests(unittest.TestCase):
    def setUp(self):
        self.detail = dict(feature=dict(
            eachHomeAway=block(8, 1, 1, '83', '13'),
            eachSameHomeAway=block(2, 2, 6, '27', '67'),
            last=block(6, 1, 3, '63', '33'),
            sameHomeAway=block(1, 0, 3, '25', '75')))

    def test_all_four_slots_keep_weights_and_source(self):
        raw = deepcopy(self.detail)
        old, fixed = compare_inputs(self.detail)
        self.assertEqual(fixed, _extract_fundamental_signals(self.detail))
        self.assertEqual(fixed['form_index'], round((.34*-.4+.26*.7+.12*.3-.08*.5)/.8, 4))
        self.assertEqual(old['form_index'], round((.34*.7+.26*.3-.12*.5-.08*.4)/.8, 4))
        records = build_fundamentals_view({}, self.detail)['records']
        self.assertEqual(records['last10']['home_wdl'], '8胜1平1负')
        self.assertEqual(records['venue10']['home_wdl'], '2胜2平6负')
        self.assertEqual(records['h2h']['home_wdl'], '1胜0平3负')
        self.assertEqual(self.detail, raw)

    def test_no_meetings_does_not_hide_team_form(self):
        self.detail['feature'].update(last=block(0, 0, 0, '0', '0'), sameHomeAway=None)
        records = build_fundamentals_view({}, self.detail)['records']
        self.assertEqual(records['last10']['n'], 10)
        self.assertIsNone(records['h2h'])
        self.assertIsNone(_extract_fundamental_signals(self.detail)['diff_h2h'])

    def test_meetings_do_not_fill_missing_recent_form(self):
        self.detail['feature'].update(eachHomeAway=None, eachSameHomeAway={})
        signals = _extract_fundamental_signals(self.detail)
        records = build_fundamentals_view({}, self.detail)['records']
        self.assertIsNone(signals['diff_last'])
        self.assertIsNone(signals['diff_ha'])
        self.assertIsNone(records['last10'])
        self.assertIsNone(records['venue10'])
        self.assertEqual(records['h2h']['n'], 4)

    def test_home_warning_uses_home_games_not_all_games(self):
        def points():
            had = [dict(code=c, odds=o) for c, o in zip('HDA', [5., 4., 1.5])]
            return radar(dict(analysis=dict(pools=dict(HAD=had)), away_team='客队',
                              fundamentals=build_fundamentals_view({}, self.detail)))['trap_score']
        self.assertEqual(points(), 0)
        self.detail['feature']['eachSameHomeAway'] = block(5, 2, 3, '57', '37')
        self.assertEqual(points(), 22)
        self.detail['feature']['eachSameHomeAway']['homeLossGoalMatchCnt'] = None
        self.assertEqual(points(), 0)

    def test_invalid_or_zero_windows_cannot_add_weight(self):
        for value in ('0', '未知', -1):
            self.detail['feature']['eachHomeAway']['totalLegCnt'] = value
            self.assertIsNone(build_fundamentals_view({}, self.detail)['records']['last10'])
            self.assertIsNone(_extract_fundamental_signals(self.detail)['diff_last'])
        self.detail['feature']['eachSameHomeAway']['homeScoreRatio'] = 'nan'
        self.assertIsNone(_extract_fundamental_signals(self.detail)['diff_ha'])
