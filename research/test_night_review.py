"""Offline checks for the 26 December audit. Fixtures below are synthetic."""
import unittest

from research.night_review import load_lock, confirmed, evaluate, combo, performance


class NightReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock = load_lock()
        cls.games = cls.lock['matches']

    def test_source_gate(self):
        x = self.games[1]
        row = dict(matchId=x['id'], matchNumStr=x['num'], matchResultStatus='2',
                   goalLine='-1', sectionsNo999='2:0', sectionsNo1='1:0',poolStatus='Payout')
        other = dict(ft='2:0',ht='1:0')
        self.assertEqual(confirmed(x,row,other),((2,0),(1,0)))
        self.assertEqual(confirmed(x,row,dict(other,ht='0:0')),((2,0),None))
        self.assertIsNone(confirmed(x,row,dict(other,ft='2:1')))
        for field,value in [('poolStatus','Refund'),('matchResultStatus','1'),('goalLine','+1'),
                            ('matchId',-1),('matchNumStr','wrong')]:
            self.assertIsNone(confirmed(x,{**row,field:value},other))

    def test_scope_and_no_double_count(self):
        result = evaluate(self.lock,{x['id']:((0,0),None) for x in self.games})
        self.assertEqual(len(result['history']),477)
        self.assertEqual(len(result['early']),7)
        self.assertEqual(len(result['combos']),8)
        self.assertEqual(result['prospective']['HAFU']['n'],0)
        self.assertEqual(result['prospective']['HAD']['n'],13)
        self.assertEqual(result['old']['HAD']['n'],4)
        self.assertEqual(result['groups']['B']['model']['settled'],4)
        self.assertEqual(result['groups']['C']['model']['hits'],0)
        self.assertTrue(result['weekend']['周六016'])
        self.assertIsNone(result['weekend']['周日006'])
        self.assertFalse(result['daily']['first_main'])

    def test_pending_and_cover(self):
        c = self.lock['combos'][-1]
        ids = [l['match_id'] for l in c['legs']]
        scores = {mid:((1,0),None) for mid in ids[:2]}
        self.assertEqual(combo(c,scores)['straight'],'待定')
        scores[ids[-1]] = ((0,1),None)
        self.assertEqual(combo(c,scores)['straight'],'未中')
        self.assertEqual(combo(c,scores)['3x4'].count('命中'),1)

    def test_drawdown_same_kickoff(self):
        games = self.games[4:6]
        facts = {games[0]['id']:((0,1),None), games[1]['id']:((1,0),None)}
        self.assertEqual(performance(games,facts,'A')['drawdown'],0)
        self.assertEqual(performance(games,{},'C')['settled'],0)
        self.assertIsNone(performance(games,{},'C')['net'])
