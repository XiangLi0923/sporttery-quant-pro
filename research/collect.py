"""Private source archive. Run from project root with python -B -m research.collect."""
import json, sqlite3, time, re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from backend.sporttery_client import SportteryClient, BASE_URL

TZ=timezone(timedelta(hours=8))
ROOT=Path(__file__).resolve().parents[1]
STUDY=ROOT/'study-20261225'
RAW=STUDY/'raw'
START=date(2026,10,25)
END=date(2026,12,24)

def now():
    return datetime.now(TZ).isoformat(timespec='seconds')

def read(p):
    return json.loads(p.read_text('utf8'))

def save(p,obj):
    with p.open('x',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,sort_keys=True)

def sale(r):
    day=date.fromisoformat(r['matchDate'])
    w=int(str(r['matchNum'])[0])
    assert 1<=w<=7
    return day-timedelta(days=(day.isoweekday()-w)%7)

def audience(rows):
    return sorted([r for r in rows if START<=sale(r)<=END and sale(r).isoweekday()>=4],
                  key=lambda r:(sale(r),r['matchNum'],r['matchId']))

def acquire():
    c=SportteryClient()
    def get(name,api,params):
        path=RAW/(name+'.json')
        if path.exists():return read(path)['value']
        time.sleep(0.85)
        resp=c.session.get(BASE_URL+'/'+api+'.qry',params=params,timeout=(5,16))
        resp.raise_for_status()
        obj=resp.json()
        if not obj.get('success'):raise RuntimeError('接口拒绝或无效，停止')
        save(path,dict(url=resp.url,captured=now(),value=obj['value']))
        return obj['value']
    get('calendar','getMatchCalculatorV1',dict(poolCode='had,hhad,crs,ttg,hafu',channel='c'))
    rows={}
    day=START
    while day<=END+timedelta(days=1):
        last=min(day+timedelta(days=13),END+timedelta(days=1))
        n=1
        batch=[]
        while True:
            v=get(f'results-{day}-{n}','getUniformMatchResultV1',dict(matchBeginDate=str(day),matchEndDate=str(last),leagueId='',pageSize=100,pageNo=n,isFix=0,matchPage=1,pcOrWap=1))
            batch.extend(v['matchResult'])
            if n>=int(v['pages']):break
            n+=1
        assert len(batch)==int(v['total'])
        for row in batch:
            assert row['matchId'] not in rows
            rows[row['matchId']]=row
        day=last+timedelta(days=1)
    cohort=audience(rows.values())
    print('all/selected',len(rows),len(cohort),flush=True)
    with sqlite3.connect('file:match-replay/data/jingzu.db?mode=ro',uri=True) as db:
        for i,r in enumerate(cohort):
            mid=r['matchId']
            path=RAW/f'{mid}.json'
            if path.exists():continue
            hit=db.execute('select payload, updated_at from api_cache where cache_key=?',(f'fixed_bonus_{mid}',)).fetchone()
            if hit and json.loads(hit[0]).get('oddsHistory'):
                save(path,dict(url=BASE_URL+f'/getFixedBonusV1.qry?clientCode=3001&matchId={mid}',cache='match-replay/data/jingzu.db',captured=hit[1]+'+08:00',value=json.loads(hit[0])))
            else:
                get(str(mid),'getFixedBonusV1',dict(clientCode=3001,matchId=mid))
            if i%25==0:print('progress',i+1,flush=True)
if __name__=='__main__':acquire()
