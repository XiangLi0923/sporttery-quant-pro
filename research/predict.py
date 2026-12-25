"""Single-purpose offline worker. Only question set and prior allowed as input data."""
import hashlib, sys, os, types, importlib.util, json
from collections import Counter, defaultdict
from pathlib import Path
from .collect import ROOT, STUDY, save, read, now
from .protocol import VERSION, baseline, grid_probs, INFO

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def isolate(question):
    allowed={question.resolve(),(STUDY/'prior.json').resolve()}
    def guard(event,args):
        if event in ('socket.connect','subprocess.Popen','os.system'):raise PermissionError('离线运行')
        if event!='open' or isinstance(args[0],int):return
        p=Path(os.fsdecode(args[0])).resolve()
        if p in allowed:return
        if p.is_relative_to(ROOT) and not p.is_relative_to(ROOT/'.research-env'):
            if p.suffix=='.py' and p.parent in (ROOT/'research',ROOT/'backend'):return
            if p.parent==STUDY and p.name in {question.name.replace('questions',k) for k in ('locked','manifest')} and args[2]&os.O_EXCL:return
            raise PermissionError('拒绝读取非题目文件')
    sys.addaudithook(guard)
    try:read(STUDY/'test.answers.json')
    except PermissionError:return
    raise RuntimeError('隔离失效')

def load_class():
    # Load the published wheel's model only, avoiding unrelated optional scrapers and plotting modules.
    from importlib.metadata import version
    if version('penaltyblog')!='1.14.0':raise RuntimeError('基准版本变化')
    path=Path(importlib.util.find_spec('penaltyblog').origin).parent
    for name,dir_ in [('penaltyblog',path),('penaltyblog.models',path/'models')]:
        package=types.ModuleType(name)
        package.__path__=[str(dir_)]
        sys.modules[name]=package
    from penaltyblog.models.poisson import PoissonGoalsModel
    return PoissonGoalsModel

def fit(cls):
    train=defaultdict(list)
    for day,l,h,a,i,j in read(STUDY/'prior.json'):
        assert day<'2026-10-22'
        train[l].append((i,j,h,a))
    models={}
    for l,rows in train.items():
        if len(rows)<30:continue
        counts=Counter(t for row in rows for t in row[2:])
        model=cls(*map(list,zip(*rows)))
        try:model.fit()
        except ValueError:continue
        models[l]=(model,counts)
    return models

def predict(q,models):
    r=q['match']
    assert set(r)==set(INFO) and not q['evidence'] and q['version']==VERSION
    out={k:q[k] for k in ('slot','sale','scheduled','cutoff','reason','age_min','issues')}
    out.update(id=r['matchId'],league=r['leagueNameAbbr'],models={},intel='无同期赛前证据，弃权',pb='缺合格截点',line=None)
    if q['reason']:return out
    m,dist=baseline(q)
    if m['pools']['HHAD']:out['line']=m['goal_line']
    out['models']=dist
    out['pb']='同联赛训练不足30场或拟合失败'
    if r['leagueId'] in models:
        model,counts=models[r['leagueId']]
        h,a=str(r['homeTeamId']),str(r['awayTeamId'])
        if min(counts[h],counts[a])>=3:
            out['models']['penaltyblog']=grid_probs(model.predict(h,a).grid,out['line'])
            out['pb']=''
        else:out['pb']='任一球队先验不足3场'
    return out

if __name__=='__main__':
    split=sys.argv[1]
    assert split in ('dev','valid','test')
    path=STUDY/f'{split}.questions.json'
    target=STUDY/f'{split}.locked.json'
    if target.exists():raise SystemExit('禁止重算已封存预测')
    cls=load_class()
    isolate(path)
    models=fit(cls)
    rows=[predict(q,models) for q in read(path)]
    data=dict(version=VERSION,time=now(),split=split,inputs={p.name:digest(p) for p in [path,STUDY/'prior.json',ROOT/'backend/quant_engine.py',ROOT/'backend/backtester.py',ROOT/'research/protocol.py',Path(__file__),ROOT/'research/score.py']},predictions=rows)
    blob=json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True).encode()
    with target.open('xb') as f:f.write(blob)
    save(STUDY/f'{split}.manifest.json',dict(sha256=hashlib.sha256(blob).hexdigest(),locked=now(),rows=len(rows)))
    print(split,len(rows),len(models),Counter(r['pb'] for r in rows))
