import unittest
from unittest.mock import patch
import numpy as np
from research import round1_strength as rnd


class RoundOneTests(unittest.TestCase):
    def test_time_barrier(self):
        self.assertEqual(rnd.safe_before('2026-01-01'), '2025-12-31')
        days = np.array(['2025-12-30','2025-12-31','2026-01-01','2027-01-01'])
        train, test = rnd.masks(days,days,2026)
        self.assertEqual(train.tolist(), [True,False,False,False])
        self.assertEqual(test.tolist(), [False,False,True,False])

    def test_future_label_not_used(self):
        days = np.array(['2024-01-01']*6+['2025-01-02']*3)
        fit, test = rnd.masks(days,days,2025)
        x = np.column_stack((np.ones(9),np.arange(9)))
        y = np.arange(9)%3
        before = rnd.predict(x[test],rnd.train(x[fit],y[fit]))
        y[test] = 1
        after = rnd.predict(x[test],rnd.train(x[fit],y[fit]))
        np.testing.assert_allclose(before,after)
        np.testing.assert_allclose(before.sum(axis=1),1.)
        self.assertTrue(np.all(before>0))

    def test_class_order(self):
        p = rnd.predict(np.eye(3),np.array([[1,0],[-1,-1],[0,1]]))
        self.assertEqual(p.argmax(axis=1).tolist(),[0,1,2])

    @patch.object(rnd.history,'causal_strength_prediction',return_value={'available':False})
    def test_no_history(self,mock):
        self.assertIsNone(rnd.features(1,2,'2026-01-02'))
        mock.assert_called_once_with(1,2,'2026-01-01')

    @patch.object(rnd,'features',return_value=None)
    def test_veto_does_not_flip_direction(self,mock):
        m = dict(home_team_id=5,away_team_id=6,business_date='2026-12-27',
                 review={'valid':True},fusion={'valid':True},trap={'level':'HIGH'},
                 analysis={'pools':{'HAD':[dict(code=c,model_prob=p,odds=o)
                     for c,p,o in zip('HDA',[.2,.2,.6],[4.,4.,1.5])]}})
        out = rnd.shadow(m,[])
        self.assertFalse(out['keep'])
        self.assertEqual(out['main'],'A')
        self.assertIsNone(out['calibrated'])
        m.pop('trap')
        self.assertIsNone(rnd.shadow(m,[])['keep'])
        m['trap'] = {'level':'MEDIUM'}
        self.assertTrue(rnd.shadow(m,[])['keep'])
