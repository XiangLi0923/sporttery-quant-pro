"""Open answers only after the manifest exists. Append results once."""
import math, sys, hashlib
from collections import Counter,defaultdict
from statistics import mean,median
import numpy as np
from .collect import read,save,STUDY,now
from .protocol import net

def metrics(samples):
    days=defaultdict(list)
    bins=defaultdict(list)
    for day,p,y in samples:
        assert abs(sum(p)-1)<1e-7 and min(p)>=0 and 0<=y<len(p)
        k=p.index(max(p))
        days[day].append([sum((v-int(j==y))**2 for j,v in enumerate(p)),-math.log(max(1e-12,p[y])),int(k==y)])
        bins[min(9,int(max(p)*10))].append((p[k],int(k==y)))
    if not samples:return dict(n=0)
    a=np.array([[len(v),*np.sum(v,axis=0)] for v in days.values()])
    means=a.sum(0)[1:]/len(samples)
    ci=None
    if len(a)>1:
        g=np.random.default_rng(20261225)
        sums=a[g.integers(len(a),size=(1000,len(a)))].sum(1)
        ci=np.quantile(sums[:,1:]/sums[:,0,None],[.025,.975],axis=0).T.tolist()
    cal={k:[len(v),*np.mean(v,0).tolist()] for k,v in bins.items()}
    return dict(n=len(samples),days=len(a),brier=means[0],logloss=means[1],accuracy=means[2],ci95=ci,
                calibration=cal,ece=sum(n*abs(p-h) for n,p,h in cal.values())/len(samples))

def results(rows,answers):
    groups=defaultdict(list)
    audit=[];missing=Counter();pb=Counter();ages=[];checks=Counter()
    n=cross=0
    assert len(rows)==len(answers)==len({r['id'] for r in rows})
    for r in rows:
        ans=answers[r['id']]
        if not ans['completed']:
            missing['未确认完赛']+=1
            continue
        n+=1
        i,j=map(int,ans['ft'].split(':'))
        if ans['check'] is not None:checks['一致' if ans['check']==[i,j] else '冲突']+=1
        if r['reason']:missing[r['reason']]+=1
        pb[r['pb'] or '有效']+=1
        if not r['models']:continue
        ages.append(r['age_min'])
        y={'HAD':0 if i>j else 1 if i==j else 2,'NET':net(i,j),'TTG':min(i+j,7)}
        if r['line'] is not None:
            diff=i-j+r['line']
            y['HHAD']=0 if diff>0 else 1 if diff==0 else 2
        log=dict(id=r['id'],ft=ans['ft'],status=ans['status'],hit={},error_type='无可核实赛后事件，未归因')
        for name,dist in r['models'].items():
            log['hit'][name]={}
            for pool,p in dist.items():
                log['hit'][name][pool]=p.index(max(p))==y[pool]
                for group in ['ALL',r['league']]+(['COMMON'] if 'penaltyblog' in r['models'] and pool in r['models']['market'] else []):
                    groups[group,name,pool].append((r['sale'],p,y[pool]))
        audit.append(log)
    report={}
    for (group,name,pool),values in groups.items():
        report.setdefault(group,{}).setdefault(name,{})[pool]=metrics(values)
    report.setdefault('ALL',{})['intel']={'HAD':{'n':0,'reason':'无历史赛前证据'}}
    return dict(completed=n,predicted=len(ages),coverage=len(ages)/n if n else None,missing=dict(missing),pb=dict(pb),
                age_median_min=median(ages) if ages else None,age_over_24h=sum(a>1440 for a in ages),
                check=dict(checks),metrics=report,audit=audit)

def score(split):
    assert split in ('dev','valid','test')
    target=STUDY/f'{split}.score.json'
    if target.exists():raise SystemExit('已完成评分，读取已有报告即可')
    p=STUDY/f'{split}.locked.json'
    seal=read(STUDY/f'{split}.manifest.json')
    assert hashlib.sha256(p.read_bytes()).hexdigest()==seal['sha256']
    lock=read(p)
    assert lock['inputs']['score.py']==hashlib.sha256(__import__('pathlib').Path(__file__).read_bytes()).hexdigest()
    answers={a['id']:a for a in read(STUDY/f'{split}.answers.json')}
    scores={slot:results([r for r in lock['predictions'] if r['slot']==slot],answers) for slot in ('11','T60')}
    save(target,dict(opened=now(),seal=seal,scores=scores))
    for k,s in scores.items():print(split,k,s['completed'],s['predicted'],s['missing'],s['check'])
if __name__=='__main__':score(sys.argv[1])
