"""Attach the current shortlist and retain the first online batch for each sales day."""
import json
from collections import defaultdict
from contextlib import closing
from datetime import datetime,timedelta
from functools import lru_cache
from . import observatory as obs, fusion, history_db as hdb
from .decision import choose, result, VERSION
from research.collect import TZ, STUDY, read


@lru_cache(maxsize=1)
def reference():
    try:
        return read(STUDY/'decision-prior-v1.json')['pairs']
    except (OSError,KeyError,ValueError):
        return {}


def live_row(m,league,now,available):
    review=m['review']
    ko=datetime.fromisoformat(review['scheduled'])
    latest=datetime.fromisoformat(review['latest'])
    status=m['pool_flags']['HAD']['status']
    block=''
    if not available:
        block='离线或采集已过期'
    elif ko<=now or status!='Selling':
        block='已开赛或停售'
    elif latest>now:
        block='更新时间异常'
    elif latest+timedelta(hours=24)<=now:
        block='赔率超过 24 小时未更新'
    key=f"{league}/{m['home_team_id']}/{m['away_team_id']}"
    p=dict(review['probabilities'])
    check=reference().get(key)
    if check and ko.date().isoformat()>'2026-10-21':
        p['penaltyblog']={'HAD':check}
    return dict(id=m['match_id'],models={k:{'HAD':v.get('HAD')} for k,v in p.items()},
                age_min=round((now-latest).total_seconds()/60,1),block=block,
                conflict=bool(review.get('conflicts')),scheduled=review['scheduled'],
                latest=review['latest'],odds={o['code']:o['odds'] for o in m['analysis']['pools']['HAD']})


def tally(db):
    exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_first'").fetchone()
    records=[(day,json.loads(body)) for day,body in db.execute(
        'SELECT day,body FROM daily_first WHERE version=? ORDER BY day DESC',(VERSION,))] if exists else []
    outcomes=defaultdict(set)
    for mid,raw in db.execute('SELECT DISTINCT f.mid,r.body FROM reviews r JOIN forecasts f ON f.id=r.fid'):
        try:
            outcomes[mid].add(result(json.loads(raw)['ft']))
        except (ValueError,KeyError,TypeError,AttributeError):
            continue
    totals=dict(days=len(records))
    for mode in ('main','shadow'):
        stats=dict(made=0,n=0,hits=0,market=0,same=0)
        for day,doc in records:
            call,base=doc['calls'][mode],doc['calls']['market']
            if not call:
                continue
            stats['made']+=1
            if not base or any(len(outcomes[x[0]])!=1 for x in (call,base)):
                continue
            stats['n']+=1
            stats['same']+=int(call==base)
            stats['hits']+=int(call[1] in outcomes[call[0]])
            stats['market']+=int(base[1] in outcomes[base[0]])
        totals[mode]=stats
    return totals


def attach(data,now=None):
    now=now or datetime.now(TZ)
    meta=data['meta']
    stamp=meta['last_update_time']
    at=datetime.fromisoformat(stamp) if stamp else now
    synced=meta['status'] in ('本机同步','云端快照')
    fresh=bool(stamp) and meta['status'] in ('在线','缓存','本机同步','云端快照') and 0<=(now-at).total_seconds()<=(meta['ttl'] if synced else 90)
    if synced and not meta.get('archive_5y',{}).get('available'):
        fresh=False
        meta['reason']=meta.get('reason') or '历史库未就绪，暂不判断'
    groups=defaultdict(list)
    by_day={}
    with obs.LOCK,closing(obs.connect()) as db,db:
        db.execute('''CREATE TABLE IF NOT EXISTS daily_first(
            version TEXT, day TEXT, at TEXT, body TEXT, PRIMARY KEY(version,day))''')
        feed=db.execute('SELECT body FROM feeds WHERE at=? ORDER BY id DESC LIMIT 1',(stamp,)).fetchone()
        leagues={r.get('matchId'):r.get('leagueId') for r in obs.listed(json.loads(feed[0]))} if feed else {}
        for m in data['matches']:
            groups[m['business_date']].append(live_row(m,leagues.get(m['match_id']),now,fresh))
        for day,rows in groups.items():
            d=choose(rows)
            if fresh and any(not r['block'] for r in rows):
                names={str(m['match_id']):[m['match_num'],m['home_team'],m['away_team']]
                       for m in data['matches'] if m['business_date']==day}
                record=dict(calls=d['calls'],rows=rows,names=names,source_time=stamp,
                            engine=meta['version'],config=data['config'],problems=meta.get('problems',[]))
                db.execute('INSERT OR IGNORE INTO daily_first VALUES(?,?,?,?)',
                           (VERSION,day,now.isoformat(timespec='seconds'),json.dumps(record,ensure_ascii=False,allow_nan=False)))
            first=db.execute('SELECT at,body FROM daily_first WHERE version=? AND day=?',(VERSION,day)).fetchone()
            if first:
                original=json.loads(first[1])
                call=original['calls']['main']
                d['first']=dict(at=first[0],changed=call!=d['calls']['main'],call=call,
                                name=original['names'][str(call[0])] if call else [])
            if d['pick']:
                selected=next(r for r in rows if r['id']==d['pick']['id'])
                expires=min(at+timedelta(seconds=meta.get('ttl',600)),datetime.fromisoformat(selected['scheduled']),
                            datetime.fromisoformat(selected['latest'])+timedelta(hours=24))
                d['expires']=expires.isoformat()
            by_day[day]=d
        totals=tally(db)
    try:
        evaluation=read(STUDY/'daily-v1-eval.json')
    except (OSError,ValueError):
        evaluation=None
    fusion_spec=fusion.load_learned_spec() if fusion.WEIGHTS_FILE.exists() else None
    data['decision']=dict(version=VERSION,days=by_day,stats=totals,evaluation=evaluation,
                          fusion_spec=fusion_spec,archive_5y=hdb.get_archive_summary())
    return data

