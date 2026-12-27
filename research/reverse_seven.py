"""Reconstruct only the sealed 2026-12-26 fixtures, without changing the live engine."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from math import comb, prod
from pathlib import Path
import sqlite3

import numpy as np

from research.ticket_history import replay

CUTS = (1000, 1945.84, 10000)
ROOT = Path(__file__).resolve().parents[1]
CODES = 'HDA'


def read(path):
    return json.loads((ROOT / path).read_bytes())


def snapshot(feed_id, first):
    truth = read('reports/saturday-20261226-final.json')['games']
    archive = {r[0]:r for r in read('study-20261225/night-20261226.locked.json')['archive']}
    with closing(sqlite3.connect((ROOT/'data/observations.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
        at, raw = db.execute('SELECT at,body FROM feeds WHERE id=?', (feed_id,)).fetchone()
        rows = db.execute('SELECT id,mid,at,slot,hash,body FROM forecasts WHERE id BETWEEN ? AND ? ORDER BY id',
                          (first, first+16)).fetchall()
    feed = json.loads(raw)
    markets = {m['matchId']:m for d in feed['matchInfoList'] if d['businessDate']=='2026-12-26'
               for m in d['subMatchList']}
    for key in ('HAD','HHAD'):
        assert any(o['formula']=='7x1' for o in feed['allUpList'][key])
    assert len(truth)==len(markets)==len(rows)==17
    result = []
    for (fid, mid, stamp, slot, digest, body), actual in zip(rows,truth):
        assert archive[fid]==[fid,mid,stamp,slot,digest] and sha256(body.encode()).hexdigest()==digest
        f, m = json.loads(body), markets[mid]
        assert mid==actual['id'] and actual['num']==m['matchNumStr']
        assert at <= stamp < f['review']['scheduled'] and at[:16]==stamp[:16]
        line = int(m['hhad']['goalLine'])
        h,a = map(int,actual['ft'].split(':'))
        rec = dict(num=actual['num'][-3:], teams=m['homeTeamAbbName']+' / '+m['awayTeamAbbName'],
                   line=line, ft=actual['ft'], fid=fid, version=f['fusion']['version'])
        s = f['fusion']['same_odds_detail']
        for k, pool in enumerate(('HAD','HHAD')):
            flag = next(t for t in m['poolList'] if t['poolCode']==pool)
            assert flag['allUp']==1 and flag['poolStatus']=='Selling'
            src = m[pool.lower()]
            assert src['updateDate']+'T'+src['updateTime'] <= at[:19]
            opts = sorted(f['analysis']['pools'][pool], key=lambda o:CODES.index(o['code']))
            assert ''.join(o['code'] for o in opts)==CODES
            for o in opts:
                assert o['match_id']==mid and o['goal_line']==k*line
                assert o['odds']==float(src[o['code'].lower()])
            diff = h-a+k*line
            win = 0 if diff>0 else 1 if diff==0 else 2
            assert opts[win]['label']==actual['pools'][pool]['actual']
            p = [o['model_prob'] for o in opts]
            assert abs(sum(p)-1)<.0002
            ne = (s.get('hhad_same_line',{}) if k else s).get('n_eff')
            rec[pool] = dict(win=win, p=p, odds=[o['odds'] for o in opts], n=ne)
        result.append(rec)
    return at, result


def payout(odds):
    # Round a two-yuan unit to cents, then apply x2. Only seven selections here.
    cents = [round(x*100) for x in odds]
    scaled = 200*prod(cents)
    base = 100**len(cents)
    return 2*((scaled+base//2)//base)/100


def price(legs):
    """Joint probability of any payout, and of meeting each gross payout threshold."""
    paths = [(prod(p for p,o in t), payout([o for p,o in t])) for t in product(*legs)]
    return dict(hit=sum(p for p,r in paths), ev=sum(p*r for p,r in paths)/(4*len(paths))-1,
                targets=[sum(p for p,r in paths if r>=c) for c in CUTS])


def strict(games):
    # Exactly two handicap losses (-1 and +1), HAD home, away, and 3x draw/away.
    neg = [i for i,m in enumerate(games) if m['line']==-1]
    pos = [i for i,m in enumerate(games) if m['line']==1]
    total = len(neg)*len(pos)*comb(len(games)-2,3)*perm2(len(games)-5)
    wins = []
    for i,j in product(neg,pos):
        if any(games[t]['HHAD']['win']!=2 for t in (i,j)):
            continue
        pool = [t for t in range(len(games)) if t not in (i,j)]
        for h,a in permutations(pool,2):
            if games[h]['HAD']['win']!=0 or games[a]['HAD']['win']!=2:
                continue
            for ds in combinations([t for t in pool if t not in (h,a) and games[t]['HAD']['win']!=0],3):
                ids = [i,j,h,a,*ds]
                ms = [games[t]['HHAD' if k<2 else 'HAD'] for k,t in enumerate(ids)]
                legs = [[(m['p'][u],m['odds'][u]) for u in ([1,2] if k>=4 else [m['win']])]
                        for k,m in enumerate(ms)]
                wins.append(dict(ids=ids,paid=payout([m['odds'][m['win']] for m in ms]),**price(legs)))
    return total,wins


def perm2(n):
    return n*(n-1)


def rates(values):
    return [float(v) for v in np.quantile(values,[0,.5,1])] if len(values) else []


def broad(games):
    # Fix 2 handicap matches then 5 plain matches. 10 ways to assign the doubles,
    # each with 2^3 ways to include the actual result. Only one of 8 lines can pay.
    n = len(games)
    structures = comb(n,7)*comb(7,2)*comb(5,3)
    summary = dict(structures=structures,all_slips=structures*3**7,winners=structures*8)
    ids = np.array([(*hh,*rest) for hh in combinations(range(n),2)
                    for rest in combinations([x for x in range(n) if x not in hh],5)],dtype=np.int16)
    assert len(ids)*10==structures
    paid = np.ones(len(ids))
    pwin = np.ones(len(ids))
    favored = np.ones(len(ids),dtype=bool)
    doubles = []
    for k in range(7):
        choices = [m['HHAD' if k<2 else 'HAD'] for m in games]
        ps = np.array([m['p'] for m in choices])
        rank = (-ps).argsort(axis=1,kind='stable')
        win = np.array([m['win'] for m in choices])
        idx = ids[:,k]
        w = ps[np.arange(n),win]
        pwin *= w[idx]
        paid *= np.array([m['odds'][m['win']] for m in choices])[idx]
        top = (rank[:,0]==win)[idx]
        if k<2:
            favored &= top
        else:
            ratio = np.array([[1+q/w[i] for t,q in enumerate(ps[i]) if t!=win[i]] for i in range(n)])
            doubles.append((top,(rank[:,-1]!=win)[idx],ratio[idx]))
    paid = 2*np.floor(paid*200+.5+1e-8)/100
    baseline = np.zeros(len(ids),dtype=np.uint8)
    lo,hi = np.full(len(ids),np.inf),np.zeros(len(ids))
    for ds in combinations(range(5),3):
        ok = favored.copy()
        low, high = pwin.copy(),pwin.copy()
        for k,(top,two,ratio) in enumerate(doubles):
            ok &= two if k in ds else top
            if k in ds:
                low *= np.minimum(ratio[:,0],ratio[:,1])
                high *= np.maximum(ratio[:,0],ratio[:,1])
        baseline += ok
        lo,hi = np.minimum(lo,low),np.maximum(hi,high)
    summary['amounts'] = {}
    for c in (0,*CUTS):
        mask = paid>=c
        if np.any(mask):
            summary['amounts'][str(c)] = dict(slips=int(mask.sum())*80, top=int(baseline[mask].sum()),
                line_p=rates(pwin[mask]), ticket_p=[float(lo[mask].min()),float(hi[mask].max())])
        else:
            summary['amounts'][str(c)] = dict(slips=0,top=0,line_p=[],ticket_p=[])
    summary['max_paid'] = float(paid.max())
    summary['top_net_ratio'] = float(paid@baseline/(32*structures)-1)
    return summary


def summary(games):
    total, rows = strict(games)
    results = {}
    for idx,c in enumerate((0,*CUTS)):
        subset = [r for r in rows if r['paid']>=c]
        results[str(c)] = dict(count=len(subset),any_p=rates([r['hit'] for r in subset]),
                              goal_p=rates([r['hit'] if not idx else r['targets'][idx-1] for r in subset]))
    return dict(broad=broad(games), exact_total=total, exact=results,
                max_paid=max(r['paid'] for r in rows), exact_net_ratio=sum(r['paid'] for r in rows)/(32*total)-1,
                ranks={k:dict(Counter(sorted(range(3),key=lambda i:-m[k]['p'][i]).index(m[k]['win'])+1
                       for m in games)) for k in ['HAD','HHAD']})


def run():
    result = {}
    for feed,first in [(128,365),(157,547)]:
        at,games = snapshot(feed,first)
        result[at] = dict(version=games[0]['version'], **summary(games))
    result['prior'] = replay()
    return result


if __name__=='__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
