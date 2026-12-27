import unittest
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
