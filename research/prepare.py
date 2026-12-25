from .collect import *
from .fixtures import locate
from .protocol import INFO, clean, stamp, VERSION

def prepare(r):
    day=sale(r)
    mid=r['matchId']
    ko,url,check=locate(r)
    p=RAW/f'{mid}.json'
    archive=read(p) if p.exists() else {}
    h=archive.get('value',{}).get('oddsHistory') or {}
    if h and any(str(h.get(k))!=str(r[k]) for k in ['matchId','homeTeamId','awayTeamId']):h={}
    q=dict(match={k:r[k] for k in INFO},sale=str(day),tz='Asia/Shanghai',scheduled=ko.isoformat() if ko else None,
           actual=None,source=archive.get('url'),retrieved=archive.get('captured'),schedule_source=url,
           version=VERSION,sale_status='历史开售、临停及封盘时刻未知',evidence=[])
    items=[]
    for slot,cut in [('11',datetime.combine(day,datetime.min.time(),TZ)+timedelta(hours=11)),('T60',ko-timedelta(hours=1) if ko else None)]:
        why=''
        if not cut:why='缺开赛时分'
        elif ko and cut>=ko:why='已到排定开球时间'
        elif not ko and str(cut.date())>=r['matchDate']:why='同日开球时分未知'
        elif not h:why='缺历史赔率或编号不符'
        hist,issues=clean(h,cut) if not why else ({},[])
        if not why and not hist['hadList']:why='截点无完整胜平负'
        age=round((cut-stamp(hist['hadList'][-1])).total_seconds()/60,1) if not why else None
        items.append(dict(q,slot=slot,cutoff=cut.isoformat() if cut else None,history=hist,reason=why,issues=issues,age_min=age))
    completed=r['matchResultStatus']=='2' and bool(re.fullmatch(r'\d+:\d+',str(r['sectionsNo999'])))
    ans=dict(id=mid,ft=r['sectionsNo999'],ht=r['sectionsNo1'],completed=completed,status=r['poolStatus'],check=check)
    return items,ans

if __name__=='__main__':
    rows=audience([x for p in RAW.glob('results-*') for x in read(p)['value']['matchResult']])
    assert len(rows)==len({r['matchId'] for r in rows})==520
    for name,lo,hi in [('dev','2026-10-25','2026-11-22'),('valid','2026-11-23','2026-12-06'),('test','2026-12-07','2026-12-24')]:
        qs=[];answers=[]
        for r in rows:
            if lo<=str(sale(r))<=hi:
                pair,ans=prepare(r)
                qs.extend(pair)
                answers.append(ans)
        print(name,len(answers),sum(not q['reason'] for q in qs))
        save(STUDY/f'{name}.questions.json',qs)
        save(STUDY/f'{name}.answers.json',answers)
