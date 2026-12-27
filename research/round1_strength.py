"""Research-only recalibration of the score-based C arm. Never loads production weights."""
from datetime import date, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
from contextlib import closing
import numpy as np

from backend import history_db as history

STOP = '2026-10-21'
YEARS = (2024, 2025, 2026)
KEYS = 'HDA'


def safe_before(sale):
    # Even matches starting late on the preceding date may not have finished yet.
    return (date.fromisoformat(sale) - timedelta(days=1)).isoformat()


def features(home, away, sale):
    strength = history.causal_strength_prediction(home, away, safe_before(sale))
    if not strength['available']:
        return None
    p = np.array([strength['probs'][c] for c in KEYS])
    p /= p.sum()
    x = [1., np.log(p[0]/p[1]), np.log(p[2]/p[1]), strength['elo_diff']/400.,
         np.log(strength['lam_h'] + strength['lam_a'])]
    return p, np.asarray(x)


def predict(x, weights):
    scores = x @ weights
    scores = np.column_stack((scores[:, 0], np.zeros(len(x)), scores[:, 1]))
    scaled = np.exp(scores - scores.max(axis=1, keepdims=True))
    return scaled / scaled.sum(axis=1, keepdims=True)


def train(x, y):
    # Class D anchors the two logits. L2 penalty is fixed before the replay.
    w = np.zeros((x.shape[1], 2))
    eye = np.eye(w.size)
    truth = np.eye(3)[y][:, [0, 2]]
    for _ in range(40):
        p = predict(x, w)[:, [0, 2]]
        g = x.T @ (p - truth) + w
        if np.max(np.abs(g)) < 1e-7:
            return w
        h = np.block([[x.T @ (x * (p[:, i] * ((i == j) - p[:, j]))[:, None])
                       for j in range(2)] for i in range(2)])
        w -= np.linalg.solve(h + eye, g.T.ravel()).reshape(2, -1).T
    raise ArithmeticError('calibration did not converge')


def scores(p, y):
    return np.column_stack(((p.argmax(axis=1)==y).astype(float),
                            ((p-np.eye(3)[y])**2).sum(axis=1),
                            -np.log(np.maximum(p[np.arange(len(y)), y], 1e-15))))


def compare(p, q, y, sales):
    a, b = scores(p,y), scores(q,y)
    def stats(v, prob):
        return dict(hits=int(v[:,0].sum()), accuracy=float(v[:,0].mean()),
                    brier=float(v[:,1].mean()), logloss=float(v[:,2].mean()),
                    p_draw=float(prob[:,1].mean()), draw_picks=int((prob.argmax(1)==1).sum()))
    result = dict(n=len(y), base=stats(a,p), candidate=stats(b,q), draws=int((y==1).sum()),
                  changed=int((p.argmax(1)!=q.argmax(1)).sum()),
                  gained=int(((b[:,0]-a[:,0])>0).sum()), lost=int(((b[:,0]-a[:,0])<0).sum()))
    # Paired day-block bootstrap, including all games on a sampled sale date.
    days, ids = np.unique(sales, return_inverse=True)
    totals = np.zeros((len(days),4))
    np.add.at(totals,ids,np.column_stack((b-a,np.ones(len(y)))))
    rng = np.random.default_rng(20261227)
    trials = np.vstack([totals[rng.integers(len(days),size=(100,len(days)))].sum(axis=1)
                        for _ in range(50)])
    interval = np.quantile(trials[:,:3]/trials[:,3,None],[.025,.975],axis=0)
    result['delta95'] = dict(zip(('accuracy','brier','logloss'),interval.T.tolist()))
    return result


def masks(sales, dates, year):
    start = f'{year}-01-01'
    return (dates < safe_before(start)), ((sales >= start) & (sales < f'{year+1}-01-01'))


def replay():
    with closing(sqlite3.connect(history.HISTORY_DB.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows = db.execute("""SELECT sale_date,match_date,home_team_id,away_team_id,match_id,
                            ft_home,ft_away FROM matches_5y
                            WHERE outcome IS NOT NULL AND match_date < ?
                            ORDER BY sale_date,match_id""",(STOP,)).fetchall()
    entries = []
    for sale,day,home,away,mid,h,a in rows:
        if sale>day:
            raise ValueError('sale after kickoff')
        pair = features(home,away,sale)
        if pair is not None:
            entries.append((sale,day,mid,*pair,0 if h>a else 1 if h==a else 2))
    sales, dates, mids, p, x, y = map(np.asarray,zip(*entries))
    result = dict(stop_exclusive=STOP, rows=len(rows), insufficient=len(rows)-len(entries),
                  input_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(), folds={})
    q = np.full_like(p,np.nan)
    for year in YEARS:
        fit,test = masks(sales,dates,year)
        if not fit.any() or not test.any() or max(dates[fit])>=safe_before(min(sales[test])):
            raise ValueError('invalid split')
        w = train(x[fit],y[fit])
        q[test] = predict(x[test], w)
        result['folds'][str(year)] = dict(train=int(fit.sum()),last_train=max(dates[fit]),
              first_sale=min(sales[test]),last_sale=max(sales[test]),weights=w.tolist(),
              **compare(p[test],q[test],y[test],sales[test]))
    keep = sales >= '2024-01-01'
    if not np.isfinite(q[keep]).all() or len(np.unique(mids))!=len(mids):
        raise ValueError('incomplete predictions or duplicate matches')
    result['overall'] = compare(p[keep],q[keep],y[keep],sales[keep])
    result['forecast_weights'] = train(x,y).tolist()
    return result


def shadow(match, weights):
    """A and C stay intact. The veto never reverses a direction or selects a replacement."""
    top = min(match['analysis']['pools']['HAD'], key=lambda o:(-o['model_prob'],o['code']))
    risk = (match.get('trap') or {}).get('level')
    missing = not match.get('review') or not match.get('fusion')
    if min(o['odds'] for o in match['analysis']['pools']['HAD']) <= 1.68 and risk is None:
        missing = True
    pair = features(match['home_team_id'],match['away_team_id'],match['business_date'])
    return dict(main=top['code'], risk=risk, keep=None if missing else risk!='HIGH',
                strength=pair[0].tolist() if pair else None,
                calibrated=predict(pair[1][None,:], np.asarray(weights))[0].tolist() if pair else None)


if __name__=='__main__':
    print(json.dumps(replay(), ensure_ascii=False, indent=2,allow_nan=False))
