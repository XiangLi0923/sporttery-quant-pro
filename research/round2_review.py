"""Offline paired experiment. No live probabilities or settings are changed."""
from bisect import bisect_left
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import json
import sqlite3

import numpy as np

from research import round1_strength as old

ROOT = Path(__file__).resolve().parents[1]


def rows_before(end):
    uri = old.history.HISTORY_DB.resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return db.execute("""SELECT sale_date,match_date,home_team_id,away_team_id,
                             match_id,ft_home,ft_away,league_id FROM matches_5y
                             WHERE outcome IS NOT NULL AND match_date < ?
                             ORDER BY sale_date,match_id""", (end,)).fetchall()


class LeagueHistory:
    """Only completed games in [cutoff - 365 days, cutoff) enter the rates."""
    def __init__(self, rows):
        data = defaultdict(list)
        for _, day, _, _, _, h, a, league in rows:
            data[None].append((day,h+a,h==a))
            if league:
                data[league].append((day,h+a,h==a))
        self.series = {}
        for league, games in data.items():
            games.sort()
            days = [g[0] for g in games]
            sums = np.cumsum([[0,0]] + [[g,d] for _,g,d in games],axis=0)
            self.series[league] = days,sums

    def rates(self, league, sale):
        end = old.safe_before(sale)
        start = (date.fromisoformat(end)-timedelta(days=365)).isoformat()

        def totals(key):
            days, sums = self.series.get(key, ([],np.zeros((1,2))))
            i,j = bisect_left(days,start),bisect_left(days,end)
            return j-i,sums[j]-sums[i]

        n, sums = totals(None)
        prior = sums/n if n else np.array([2.6,.25])
        if not league:
            return prior
        n, sums = totals(league)
        return (sums + 50*prior)/(n+50)


def inputs(table, home, away, league, sale):
    pair = old.features(home,away,sale)
    if pair is None:
        return None
    p, x = pair
    goals, draws = table.rates(league,sale)
    # Features shared by the goal and draw models. No realised score or fitted
    # same-season outcome enters either design vector.
    design = np.array([1.,x[4],np.log(max(.1,goals)),abs(x[3]),abs(x[1]-x[2]),draws])
    return p,x,design


def mean(x, w, binary):
    z = np.clip(x@w,-25.,25.)
    return 1/(1+np.exp(-z)) if binary else np.exp(z)


def fit(x,y,binary):
    """Penalized logistic (draw) or Poisson (total goals), intercept unpenalized."""
    w = np.zeros(x.shape[1])
    ridge = np.eye(len(w))
    ridge[0,0] = 0
    for _ in range(50):
        m = mean(x,w,binary)
        grad = x.T@(m-y) + ridge@w
        if np.max(abs(grad))<1e-6:
            return w
        scale = m*(1-m) if binary else m
        w -= np.linalg.solve(x.T@(x*scale[:,None])+ridge,grad)
    raise ArithmeticError('regression failed to converge')


def combine(first, draw):
    sides = first[:,[0,2]]
    sides = sides / sides.sum(axis=1,keepdims=True) * (1-draw[:,None])
    return np.column_stack([sides[:,0],draw,sides[:,1]])


def accepted(p):
    top = np.sort(p,axis=1)
    return (top[:,-1]>=.55) & (top[:,-1]-top[:,-2]>=.15-1e-9)


def selective(p, y, keep):
    hit = p.argmax(axis=1)==y
    def tally(mask):
        n = int(mask.sum())
        return dict(n=n,hits=int(hit[mask].sum()),accuracy=float(hit[mask].mean()) if n else None)
    return dict(kept=tally(keep),skipped=tally(~keep),coverage=float(keep.mean()))


def metrics(p, y, goals, lam):
    draw = p[:,1]
    marked = draw>=.30
    low = np.exp(-lam)*(1+lam)
    return dict(draw_bs=float(((draw-(y==1))**2).mean()),
                alerted=int(marked.sum()), correct_alerts=int((marked & (y==1)).sum()),
                expected_goals=float(lam.mean()), observed_goals=float(goals.mean()),
                goal_rmse=float(np.sqrt(((goals-lam)**2).mean())),
                goal_mae=float(np.abs(goals-lam).mean()),
                low_bs=float(((low-(goals<=1))**2).mean()),
                low_probability=float(low.mean()),low_observed=float((goals<=1).mean()),
                selection=selective(p,y,accepted(p)))


def differences(first, second, y, goals, lam, revised, sales):
    # Resample whole sales dates with replacement, pairing every forecast.
    def losses(p, rate):
        return np.column_stack(((p[:,1]-(y==1))**2,(rate-goals)**2,
                 (np.exp(-rate)*(1+rate)-(goals<=1))**2))
    delta = losses(second,revised)-losses(first,lam)
    days, ids = np.unique(sales,return_inverse=True)
    totals = np.zeros((len(days),4))
    np.add.at(totals,ids,np.column_stack((delta,np.ones(len(y)))))
    rng = np.random.default_rng(20261227)
    b = np.vstack([totals[rng.integers(len(days),size=(100,len(days)))].sum(axis=1)
                   for _ in range(50)])
    ci = np.quantile(b[:,:3]/b[:,3,None],[.025,.975],axis=0).T
    return dict(zip(('draw_bs','goal_mse','low_bs'),ci.tolist()))


def replay():
    rows = rows_before(old.STOP)
    table = LeagueHistory(rows)
    entries = []
    for sale,day,h,a,mid,gh,ga,league in rows:
        if sale>day:
            raise ValueError('bad sale date')
        parts = inputs(table,h,a,league,sale)
        if parts is not None:
            entries.append((sale,day,mid,*parts,0 if gh>ga else 1 if gh==ga else 2,gh+ga))
    sales,dates,mids,original,x,z,y,g = map(np.asarray,zip(*entries))
    if len(np.unique(mids))!=len(mids):
        raise ValueError('duplicate fixture')
    first, second = np.full_like(original,np.nan),np.full_like(original,np.nan)
    lam = np.exp(x[:,4])
    new = np.full(len(y),np.nan)
    result = dict(rows=len(rows),excluded=len(rows)-len(y),folds={})

    def report(test):
        a,b,t,d,f,u = first[test],second[test],y[test],g[test],lam[test],new[test]
        if not np.isfinite(b).all() or not np.allclose(b.sum(axis=1),1):
            raise ValueError('invalid forecasts')
        return dict(compare=old.compare(a,b,t,sales[test]),first=metrics(a,t,d,f),
                    second=metrics(b,t,d,u),original=metrics(original[test],t,d,f),
                    baseline_on_kept=selective(a,t,accepted(b)),
                    delta95=differences(a,b,t,d,f,u,sales[test]))

    for year in old.YEARS:
        train,test = old.masks(sales,dates,year)
        if max(dates[train])>=old.safe_before(min(sales[test])):
            raise ValueError('date leakage')
        first[test] = old.predict(x[test],old.train(x[train],y[train]))
        draw_w = fit(z[train],(y[train]==1).astype(float),True)
        goal_w = fit(z[train],g[train],False)
        second[test] = combine(first[test],mean(z[test],draw_w,True))
        new[test] = mean(z[test],goal_w,False)
        result['folds'][str(year)] = dict(last_train=max(dates[train]),first_sale=min(sales[test]),
              n_train=int(train.sum()),**report(test))
    result['overall'] = report(sales>='2024-01-01')
    result['weights'] = dict(first=old.train(x,y).tolist(),
        goals=fit(z,g,False).tolist(),draw=fit(z,(y==1).astype(float),True).tolist())
    return result


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2,allow_nan=False))
