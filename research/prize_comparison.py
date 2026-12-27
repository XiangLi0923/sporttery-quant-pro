"""Offline comparison: each set of seven fixtures gets one hypothetical slip per method."""
from itertools import combinations, permutations
import numpy as np

from research.reverse_seven import CUTS, payout


def index_groups(games):
    line = np.array([m['line'] for m in games])
    sets = np.array(list(combinations(range(len(games)),7)))
    signs = (line[sets]==1)
    for n in range(1,7):
        keep = signs.sum(1)==n
        if not keep.any():
            continue
        subset, positive = sets[keep],signs[keep]
        ordered = subset[np.arange(len(subset))[:,None],positive.argsort(axis=1,kind='stable')]
        place = [(i,j,h,a,*sorted(set(range(7))-{i,j,h,a}))
                 for i in range(7-n) for j in range(7-n,7)
                 for h,a in permutations(sorted(set(range(7))-{i,j}),2)]
        for pos in range(0,len(ordered),256):
            yield ordered[pos:pos+256,np.array(place)]


def choose(games, ids):
    # No actual results in this step. Singles are -1 A, +1 A, H, A. Doubles all DA.
    p,odds = [np.array([[m[k][field] for m in games] for k in ('HAD','HHAD')])
              for field in ('p','odds')]
    fixed = (np.array([1,1,0,0]), ids[:,:,:4], np.array([2,2,0,2]))
    prob = p[fixed].prod(2)
    unit = 200*odds[fixed].prod(2)
    totals = np.zeros((len(CUTS)+1,*ids.shape[:2]))
    for bits in range(8):
        cols = (0, ids[:,:,4:], 1+((bits>>np.arange(3))&1))
        q = prob*p[cols].prod(2)
        r = 2*np.floor(unit*odds[cols].prod(2)+.5+1e-8)
        totals[0] += q
        for j,c in enumerate(CUTS,1):
            totals[j] += q*(r>=round(100*c))
    # Round before tie breaking to ignore numerical noise.
    return totals.round(13).argmax(2), totals.max(2)


def comparison(games):
    summary = {str(c):dict(groups=0,available=0,won=0,met=0,expected=0.,gross=0.) for c in (0,*CUTS)}
    for ids in index_groups(games):
        indices, best = choose(games,ids)
        for k,(cut,report) in enumerate(zip((0,*CUTS),summary.values())):
            report['groups'] += len(ids)
            report['expected'] += float(best[k].sum())
            for row in ids[np.arange(len(ids)),indices[k]][best[k]>0]:
                report['available'] += 1
                legs = [games[i]['HHAD' if t<2 else 'HAD'] for t,i in enumerate(row)]
                actual = [m['win'] for m in legs]
                if actual[:4]==[2,2,0,2] and 0 not in actual[4:]:
                    amount = payout([m['odds'][m['win']] for m in legs])
                    report['won'] += 1
                    report['met'] += int(amount>=cut)
                    report['gross'] += amount
    for report in summary.values():
        report['gross'] = round(report['gross'],2)
        report['net_rate'] = report['gross']/(32*report['available'])-1 if report['available'] else None
    return summary
