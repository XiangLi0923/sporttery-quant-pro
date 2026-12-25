"""Replay only the two open partitions. Separate calls from the grading step."""
import json
from collections import defaultdict, Counter
from math import sqrt
from .collect import read, STUDY
from backend.decision import choose, result, VERSION


def interval(k,n):
    if not n:
        return None
    z=1.96
    p=k/n
    c=p+z*z/(2*n)
    d=z*sqrt((p*(1-p)+z*z/(4*n))/n)
    return [round((c+sign*d)/(1+z*z/n),4) for sign in (-1,1)]


def prepare(split):
    assert split in ('dev','valid')
    groups=defaultdict(list)
    for r in read(STUDY/f'{split}.locked.json')['predictions']:
        if r['slot']=='11':
            groups[r['sale']].append(r)
    return {day:choose(rows) for day,rows in sorted(groups.items())}


def grade(split,days):
    assert split in ('dev','valid')
    scores=read(STUDY/f'{split}.score.json')['scores']['11']
    outcomes={r['id']:result(r['ft']) for r in scores['audit']}
    stats=dict(days=len(days),completed=scores['completed'],inputs=scores['predicted'],
               skipped=Counter(x['reason'] for d in days.values() for x in d['skipped']))
    for mode in ('main','shadow','market'):
        a=b=n=unknown=same=0
        for d in days.values():
            call=d['calls'][mode]
            if not call:
                continue
            market=d['calls']['market']
            if call[0] not in outcomes or market[0] not in outcomes:
                unknown+=1
                continue
            n+=1
            same+=call==market
            a+=outcomes[call[0]]==call[1]
            b+=outcomes[market[0]]==market[1]
        stats[mode]=dict(hits=a,market=b,same=same,n=n,pending=unknown,interval=interval(a,n))
    return stats


if __name__=='__main__':
    predictions={s:prepare(s) for s in ('dev','valid')}
    with (STUDY/'daily-v1-calls.json').open('x',encoding='utf8') as f:
        json.dump(predictions,f,ensure_ascii=False,allow_nan=False)
    stats={s:grade(s,d) for s,d in predictions.items()}
    print(stats)
    with (STUDY/'daily-v1-eval.json').open('x',encoding='utf8') as f:
        json.dump(dict(version=VERSION,**stats),f,ensure_ascii=False)

