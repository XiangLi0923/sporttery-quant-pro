from copy import deepcopy
from itertools import product, combinations
from math import prod
import unittest
import numpy as np

from research.reverse_seven import snapshot, price, payout, strict, broad, CUTS
from research.prize_comparison import index_groups, choose
from research.market_consistency import group_mass, reconcile
from research.ticket_history import plans


class SevenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = snapshot(157,547)[1]
        cls.small = [cls.games[i-1] for i in [11,13,15,5,7,9,16]]

    def test_screenshot(self):
        self.assertEqual(payout([1.65,3.9,1.47,1.63,4.1,1.9,4.05]),1945.84)
        legs = [[(.5501,1.65)],[(.2247,3.9),(.2801,3.28)],[(.618,1.47)],[(.5532,1.63)],
                [(.2101,4.1),(.6083,1.47)],[(.4685,1.90)],[(.2763,3.15),(.2051,4.05)]]
        r = price(legs)
        self.assertAlmostEqual(r['hit'],prod(sum(p for p,_ in s) for s in legs))
        self.assertAlmostEqual(r['targets'][1],.0008531328638394177)
        self.assertEqual(r['targets'][2],0)

    def test_strict(self):
        total,rows = strict(self.games)
        self.assertEqual((total,len(rows)),(4204200,7056))
        self.assertEqual({r['ids'][1] for r in rows},{12})
        self.assertEqual(len(set(tuple(r['ids']) for r in rows)),len(rows))
        self.assertTrue(all(0<=r['targets'][2]<=r['targets'][1]<=r['targets'][0]<=r['hit'] for r in rows))
        self.assertEqual(sum(r['paid']>=10000 for r in rows),2382)

    def test_blind(self):
        ids = next(index_groups(self.small))
        copy = deepcopy(self.small)
        for m in copy:
            for key in ['HAD','HHAD']:
                del m[key]['win']
            del m['ft']
        idx,scores = choose(copy,ids)
        truth = []
        for order in ids[0]:
            legs = []
            for j,i in enumerate(order):
                m = copy[i]['HHAD' if j<2 else 'HAD']
                legs.append([(m['p'][t],m['odds'][t]) for t in [[2],[2],[0],[2],[1,2],[1,2],[1,2]][j]])
            r = price(legs)
            truth.append([r['hit'],*r['targets']])
        np.testing.assert_allclose(scores[:,0], np.max(truth,axis=0))
        np.testing.assert_array_equal(idx[:,0], np.argmax(np.round(truth,13),axis=0))

    def test_broad_independent(self):
        # Enumerate every actual-winner-containing double for one seven-game set.
        count = [0]*4
        top = [0]*4
        for hh in combinations(range(7),2):
            pools = [m['HHAD' if i in hh else 'HAD'] for i,m in enumerate(self.small)]
            paid = payout([m['odds'][m['win']] for m in pools])
            for ds in combinations([i for i in range(7) if i not in hh],3):
                for bits in product([0,1],repeat=3):
                    best = True
                    for i,m in enumerate(pools):
                        included = {m['win']}
                        if i in ds:
                            included.add(sorted({0,1,2}-included)[bits[ds.index(i)]])
                        best &= included==set(sorted(range(3),key=lambda j:-m['p'][j])[:len(included)])
                    for j,c in enumerate((0,*CUTS)):
                        if paid>=c:
                            count[j]+=1
                            top[j]+=int(best)
        row = broad(self.small)['amounts']
        self.assertEqual(count,[a['slips'] for a in row.values()])
        self.assertEqual(top,[a['top'] for a in row.values()])

    def test_consistency(self):
        for m in self.games:
            q = reconcile(m)
            a,b = group_mass(q)
            self.assertAlmostEqual(a,b)
            for key in ['HAD','HHAD']:
                self.assertAlmostEqual(sum(q[key]['p']),1)
                self.assertTrue(min(q[key]['p'])>=0)
                self.assertEqual(q[key]['odds'],m[key]['odds'])
        with self.assertRaises(ValueError):
            reconcile(dict(self.small[0],line=2))

    def test_allocation(self):
        p = np.array([m['HAD']['p'] for m in self.small])
        for name, selections in plans(p).items():
            self.assertEqual(prod(selections.sum(1)),1 if name=='single' else 8)
