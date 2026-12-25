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


def build_weekend_combos(matches,now):
    """Build transparent 2x1 simulation reference portfolios with explicit hit/miss risk & EV."""
    eligible=[]
    for m in matches:
        r=m.get('review') or {}
        ko=datetime.fromisoformat(r['scheduled'])
        latest=datetime.fromisoformat(r['latest'])
        if ko<=now or latest+timedelta(hours=72)<=now or r.get('conflicts'):
            continue
        eligible.append(m)
    if len(eligible)<2:
        return []

    def _cand(m,mode):
        opts=[]
        for pool in ('HAD','HHAD'):
            pf=(m.get('pool_flags') or {}).get(pool) or {}
            if pf.get('status')!='Selling' or not pf.get('all_up'):
                continue
            for o in (m.get('analysis',{}).get('pools',{}).get(pool) or []):
                if o.get('odds',0)>1.01 and 0<o.get('model_prob',0)<1:
                    opts.append(o)
        if not opts:
            return None
        if mode=='anchor':
            had_opts=[o for o in opts if o['pool']=='HAD']
            pool_src=had_opts if had_opts and max(x['model_prob'] for x in had_opts)>=0.53 else opts
            return max(pool_src,key=lambda x:(x['model_prob'],x['ev']))
        if mode=='balanced':
            valid=[o for o in opts if o['model_prob']>=0.48] or opts
            return max(valid,key=lambda x:(0.62*x['model_prob']+0.38*(1.0+x['ev'])))
        if mode=='upside':
            hi=[o for o in opts if o['odds']>=1.90 and o['model_prob']>=0.30]
            return max(hi,key=lambda x:(x['ev'],x['model_prob'])) if hi else None
        return None

    def _pack(key,tag,title,subtitle,pair):
        (m1,o1),(m2,o2)=pair
        comb_odds=round(float(o1['odds'])*float(o2['odds']),2)
        hit_p=round(float(o1['model_prob'])*float(o2['model_prob']),4)
        miss_p=round(max(0.0,1.0-hit_p),4)
        ev=round(hit_p*comb_odds-1.0,4)
        return dict(
            key=key,tag=tag,title=title,subtitle=subtitle,
            pass_types=['2x1'],
            combined_odds=comb_odds,
            return_2yuan=round(2.0*comb_odds,2),
            hit_prob=hit_p,
            miss_prob=miss_p,
            expected_ev=ev,
            risk_warning=('存在 '+f'{miss_p*100:.1f}%'+' 未全中风险；受双场叠加抽水影响理论EV为负，绝非稳赚，仅供模拟对照'
                          if ev<0 else
                          '存在 '+f'{miss_p*100:.1f}%'+' 未全中风险；足球临场波动大，绝非必中，仅供模拟对照'),
            legs=[o1,o2],
            leg_summaries=[
                dict(match_id=m['match_id'],match_num=m['match_num'],league=m['league'],
                     business_date=m['business_date'],kickoff=f"{m['match_date'][5:]} {m['match_time'][:5]}",
                     home_team=m['home_team'],away_team=m['away_team'],
                     home_rank=m.get('home_rank'),away_rank=m.get('away_rank'),
                     pool=o['pool'],label=o['label'],odds=o['odds'],
                     prob=round(float(o['model_prob']),4),ev=round(float(o['ev']),4))
                for m,o in pair
            ],
        )

    combos=[]
    used_signatures=set()

    # 1. Highest joint hit-probability 2x1 across active board
    anchors=[(m,_cand(m,'anchor')) for m in eligible]
    anchors=[(m,o) for m,o in anchors if o]
    anchors.sort(key=lambda x:(x[1]['model_prob'],x[1]['ev']),reverse=True)
    if len(anchors)>=2:
        pair1=anchors[:2]
        sig1=tuple(sorted((m['match_id'],o['pool'],o['code']) for m,o in pair1))
        used_signatures.add(sig1)
        combos.append(_pack('anchor_2x1','稳健双核','高胜率强胆 2串1','跨场最高融合命中率锚点组合',pair1))

    # 2. First active sales-day efficiency 2x1 (same-day quick resolution)
    first_day=min(m['business_date'] for m in eligible)
    day_cands=[(m,_cand(m,'balanced')) for m in eligible if m['business_date']==first_day]
    day_cands=[(m,o) for m,o in day_cands if o]
    day_cands.sort(key=lambda x:(0.62*x[1]['model_prob']+0.38*(1.0+x[1]['ev'])),reverse=True)
    for i in range(len(day_cands)):
        for j in range(i+1,len(day_cands)):
            cand_pair=[day_cands[i],day_cands[j]]
            sig=tuple(sorted((m['match_id'],o['pool'],o['code']) for m,o in cand_pair))
            if sig not in used_signatures:
                used_signatures.add(sig)
                combos.append(_pack('sameday_2x1',f'{first_day[5:]} 当日','当日精选效率 2串1','兼顾首日完赛、胜率与赔率折损',cand_pair))
                break
        if len(combos)>=2 or any(c['key']=='sameday_2x1' for c in combos):
            break

    # 3. Lowest vigorish-loss / higher-payout 2x1 (odds >= 1.90 legs)
    ups=[(m,_cand(m,'upside')) for m in eligible]
    ups=[(m,o) for m,o in ups if o]
    ups.sort(key=lambda x:(x[1]['ev'],x[1]['model_prob']),reverse=True)
    for i in range(len(ups)):
        for j in range(i+1,len(ups)):
            cand_pair=[ups[i],ups[j]]
            sig=tuple(sorted((m['match_id'],o['pool'],o['code']) for m,o in cand_pair))
            if sig not in used_signatures:
                used_signatures.add(sig)
                combos.append(_pack('value_2x1','高赔博弈','低抽水让球博弈 2串1','全盘赔率折损最小的中高赔模拟单',cand_pair))
                break
        if any(c['key']=='value_2x1' for c in combos):
            break

    return combos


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
    weekend_combos=build_weekend_combos(data['matches'],now) if (fresh and not meta.get('reason')) else []
    data['decision']=dict(version=VERSION,days=by_day,stats=totals,evaluation=evaluation,
                          fusion_spec=fusion_spec,archive_5y=hdb.get_archive_summary(),
                          weekend_combos=weekend_combos)
    return data

