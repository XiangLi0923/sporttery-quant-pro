from datetime import datetime, timedelta
import math, re
from .collect import TZ, now
from backend.sporttery_client import ALL_CRS_KEYS, TTG_KEYS, HAFU_KEYS
from backend.backtester import _reconstruct_historical_match
from backend.quant_engine import QuantEngine, build_dc_score_matrix, power_devig, CRS_SCORE_MAP

VERSION='sq-research-1.0'
KEYS={'had':['h','d','a'],'hhad':['h','d','a'],'ttg':[k for k,_ in TTG_KEYS],
      'crs':[k for k,_ in ALL_CRS_KEYS],'hafu':[k for k,_ in HAFU_KEYS]}
INFO='matchNumStr matchId homeTeam awayTeam leagueNameAbbr homeTeamId awayTeamId matchDate leagueId'.split()

def stamp(x):
    return datetime.strptime(x['updateDate']+' '+x['updateTime'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)

def clean(history,cut):
    if not cut.tzinfo:raise ValueError('缺少时区')
    keep,issues={},[]
    for pool,keys in KEYS.items():
        events={}
        for item in history.get(pool+'List',[]):
            try:t=stamp(item)
            except (ValueError,TypeError,KeyError):
                issues.append(pool+'无效时间')
                continue
            if t>cut:continue
            x={k:str(item.get(k,'')) for k in [*keys,'goalLine','updateDate','updateTime']}
            if pool=='crs':
                for s in 'hda':
                    if not x['s-1s'+s]:x['s-1s'+s]=str(item.get('s1s'+s,''))
            if t in events and events[t]!=x:events[t]=None
            else:events[t]=x
        out=[]
        for t,x in sorted(events.items()):
            try:
                good=x and all(1<float(x[k])<1e6 for k in keys) and (pool!='hhad' or re.fullmatch(r'[+-]?\d+',x['goalLine']))
            except ValueError:good=False
            if not good:
                issues.append(pool+'冲突、缺项或非整数让球')
                out=[]
            else:out.append(x)
        keep[pool+'List']=out
    return keep,issues

def normalize(seq):
    a=list(map(float,seq))
    if not a or not all(math.isfinite(v) and v>=0 for v in a) or not sum(a)>0:raise ValueError('概率无效')
    return [v/sum(a) for v in a]

def net(i,j):
    return min(6,max(0,i-j+3))

def grid_probs(grid,line=None):
    a={'HAD':[0.]*3,'TTG':[0.]*8,'NET':[0.]*7}
    if line is not None:a['HHAD']=[0.]*3
    for i,row in enumerate(grid):
        for j,p in enumerate(row):
            a['HAD'][0 if i>j else 1 if i==j else 2]+=p
            a['NET'][net(i,j)]+=p
            a['TTG'][min(7,i+j)]+=p
            if line is not None:a['HHAD'][0 if i+line>j else 1 if i+line==j else 2]+=p
    return {k:normalize(v) for k,v in a.items()}

def market_net(pool):
    # Explicit approximation, the two unspecified winning tails have unknown margins.
    a=[0.]*7
    for k,p in pool.items():
        idx=net(*CRS_SCORE_MAP[k]) if k in CRS_SCORE_MAP else {'s-1sh':6,'s-1sd':3,'s-1sa':0}[k]
        a[idx]+=p
    return normalize(a)

def baseline(q,config=None):
    hist=q['history']
    clean_hist,_=clean(hist,datetime.fromisoformat(q['cutoff']))
    if clean_hist!=hist:raise ValueError('题目含越界或未知字段')
    m=_reconstruct_historical_match(q['match'],{'oddsHistory':hist},q.get('feature') or {},q.get('tables') or {})
    if m is None or not (m['pools']['HAD'] or m['pools']['HHAD']):return None,{}
    m.update(business_date=q['sale'],match_time=(q.get('scheduled') or '')[11:19])
    for flag in m['pool_flags'].values():flag.update(single=False,all_up=False,status='Unknown')
    cfg={**(config or {}),'kelly_fraction':0,'max_single_stake_pct':0,'bankroll':0}
    result=QuantEngine(cfg).analyze_match(m)
    a=result['analysis']
    for options in a['pools'].values():
        for x in options:
            x.pop('kelly_stake',None)
            x.pop('kelly_pct',None)
    a.pop('primary_pick',None)
    a.pop('best_value_pick',None)
    market,original={},{}
    for pool in ('HAD','TTG','HHAD','CRS'):
        options=a['pools'][pool]
        if not options:continue
        keys=KEYS[pool.lower()] if pool in ('TTG','CRS') else ['H','D','A']
        raw={o['code']:o['odds'] for o in options}
        p=power_devig(raw)[0]
        if pool=='CRS':
            market['NET']=market_net(p)
            continue
        market[pool]=normalize(p[k] for k in keys)
        by_code={o['code']:o['model_prob'] for o in options}
        original[pool]=normalize(by_code[k] for k in keys)
    dc_grid=grid_probs(build_dc_score_matrix(a['lambda_home'],a['lambda_away'],cfg.get('dc_rho',-.08)),m.get('goal_line'))
    original['NET']=dc_grid['NET']
    if 'HAD' not in original:
        original['HAD_IMPLIED']=dc_grid['HAD']
    return result,{'market':market,'original':original}
