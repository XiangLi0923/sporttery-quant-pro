"""Offline only. Match the probability of equivalent outcomes across +/-1 markets."""
import math
from research.reverse_seven import snapshot


def group_mass(row):
    # -1: HAD draw or away = HHAD away. +1: HAD home or draw = HHAD home.
    if row['line'] not in (-1,1):
        raise ValueError('requires a one-goal handicap')
    i = 0 if row['line']==-1 else 2
    return sum(v for k,v in enumerate(row['HAD']['p']) if k!=i), row['HHAD']['p'][2-i]


def reconcile(row):
    a,b = group_mass(row)
    if not (0<a<1 and 0<b<1):
        raise ValueError('invalid mass')
    target = (a+b)/2
    i = 0 if row['line']==-1 else 2

    def split(ps,index,mass):
        rest = sum(v for k,v in enumerate(ps) if k!=index)
        if rest<=0:
            raise ValueError('zero remainder')
        return [mass if k==index else v*(1-mass)/rest for k,v in enumerate(ps)]

    return dict(row, HAD=dict(row['HAD'],p=split(row['HAD']['p'],i,1-target)),
                HHAD=dict(row['HHAD'],p=split(row['HHAD']['p'],2-i,target)))


def score(games):
    # Assesses the candidate; never used to select its parameters.
    result = {}
    gaps = [abs(a-b) for a,b in map(group_mass,games)]
    result['gap_max'] = max(gaps)
    result['gap_mean'] = sum(gaps)/len(gaps)
    for pool in ('HAD','HHAD'):
        brier = loss = hits = 0
        for g in games:
            y = g[pool]['win']
            p = g[pool]['p']
            p = [v/sum(p) for v in p]
            hits += int(p.index(max(p))==y)
            brier += sum((v-int(k==y))**2 for k,v in enumerate(p))
            loss -= math.log(p[y])
        result[pool] = dict(hits=hits,brier=brier/len(games),logloss=loss/len(games))
    return result


def check():
    result = {}
    for feed, first in [(128,365),(157,547)]:
        at,games = snapshot(feed,first)
        result[at] = dict(raw=score(games), coherent=score(list(map(reconcile,games))))
    return result


if __name__=='__main__':
    print(check())
