"""Pre-match observation journal. Never stage a missed historical prediction."""
import os,sqlite3,json,time,threading,re,hashlib
from contextlib import closing
from datetime import datetime,timedelta
from collections import defaultdict
from urllib.parse import urlsplit
from pathlib import Path
from .sporttery_client import BASE_URL,SportteryClient
from . import fusion, history_db as hdb, enrichment, external_intel
from research.collect import ROOT,RAW,STUDY,read,TZ,now
from research.protocol import KEYS,baseline,clean,stamp
from .personal import require
VERSION='v5.0.0'
DB=Path(os.environ.get('SQ_DATA_DIR') or (ROOT/'data'))/'observations.sqlite3'
LOCK=threading.RLock()
CALENDAR=BASE_URL+'/getMatchCalculatorV1.qry'
TYPES=['伤停','阵容','赛程','教练','管理层','球队状态','球迷抗议','停赛']
KINDS=['事实','专业观点','球迷观点','传闻']
def connect():
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB,timeout=10)
    db.executescript('''
    CREATE TABLE IF NOT EXISTS feeds(id INTEGER PRIMARY KEY,at TEXT,body TEXT);
    CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY,mid INTEGER,body TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS forecasts(id INTEGER PRIMARY KEY,mid INTEGER,slot TEXT,at TEXT,body TEXT,hash TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS reviews(fid INTEGER PRIMARY KEY,at TEXT,body TEXT);
    CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY,at TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY,at TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS tags(id INTEGER PRIMARY KEY,mid INTEGER,at TEXT,category TEXT,url TEXT);
    ''')
    return db

def note(mid,data):
    t=now()
    required={'url','kind','type','published','origin','claim','stance','summary','grade'}
    require(set(data)==required and all(isinstance(v,str) and 0<len(v)<=300 for v in data.values()),'证据字段不全')
    u=urlsplit(data['url'])
    require(u.scheme=='https' and u.hostname and not u.username and not u.query and not u.fragment,'请填公开 HTTPS 原文链接，去掉跟踪参数')
    require(data['kind'] in KINDS and data['type'] in TYPES and data['grade'] in ('A','B','C') and data['stance'] in ['确认','否认','待核实'],'分类无效')
    pub=datetime.fromisoformat(data['published'])
    require(pub.tzinfo and pub<=datetime.fromisoformat(t),'发布时间应带时区且不晚于现在')
    e=dict(data,observed=t)
    with closing(connect()) as db,db:
        db.execute('insert or ignore into evidence(mid,body) values(?,?)',(mid,json.dumps(e,ensure_ascii=False,sort_keys=True)))
    return e

def injuries(client,mid):
    # This endpoint supplies no first-publication time. Never feed it into a model.
    with closing(connect()) as db,db:
        last=db.execute("select at,reason from checks where reason=? order by id desc limit 1",("injury:"+str(mid),)).fetchone()
        if last and (datetime.now(TZ)-datetime.fromisoformat(last[0])).total_seconds()<300:
            return '近五分钟已核对过，稍后再试'
        url=BASE_URL+'/getInjurySuspensionV1.qry?sportteryMatchId='+str(mid)
        r=client.session.get(url,timeout=(3,6))
        r.raise_for_status()
        raw=r.json()
        require(raw.get('success'),'伤停资料暂不可用')
        count=0
        for side in ('home','away'):
            group=raw['value'].get(side) or {}
            for player in group.get('injuriesAndSuspensionsList') or []:
                t='停赛' if player.get('suspensionFlag')==1 else '伤停' if player.get('injuryFlag')==1 else ''
                if not t:continue
                claim=str(group.get('teamShortName',''))+' '+str(player['personName'])+' '+t
                item=dict(kind='事实',origin='中国竞彩网',type=t,claim=claim,grade='A',url=url,published='',observed=now(),
                          summary=claim+'，首次发布时间未知，不计入预测。',stance='确认')
                db.execute('insert or ignore into evidence(mid,body) values(?,?)',(mid,json.dumps(item,ensure_ascii=False)))
                count+=1
        db.execute('insert into checks(at,reason) values(?,?)',(now(),'injury:'+str(mid)))
        return f'名单返回 {count} 条，空名单不代表无人缺席'

def assess(items,cut):
    seen=set();accepted=[];claims=defaultdict(set);origins=defaultdict(set)
    for item in reversed(items):
        e=item.copy()
        seen_at=datetime.fromisoformat(e['observed'])
        if seen_at>cut:continue
        pub=datetime.fromisoformat(e['published']) if e['published'] else None
        if pub and pub>cut:continue
        key=(e['claim'].strip().casefold(),e['origin'].strip().casefold(),e['stance'])
        if key in seen:continue
        seen.add(key)
        e['usable']=bool(pub and cut-pub<=timedelta(hours=72) and e['kind']=='事实' and e['grade'] in ('A','B') and e['stance']!='待核实')
        if e['usable']:
            claims[key[0]].add(e['stance']);origins[key[0]].add(key[1])
        accepted.append(e)
    conflicts=[k for k,s in claims.items() if len(s)>1]
    confirmed=[k for k,s in origins.items() if len(s)>1 and k not in conflicts]
    reason='证据冲突' if conflicts else '缺两条独立且及时的事实来源' if not confirmed else '事实已交叉核对，概率影响未验证'
    return dict(evidence=accepted,conflicts=conflicts,confirmed=confirmed,verdict='不作判断 · '+reason)

def failure(exc):
    code=getattr(getattr(exc,'response',None),'status_code',None)
    return type(exc).__name__+(' HTTP '+str(code) if isinstance(code,int) else '')


def fetch(db,client,force):
    from . import relay
    last=db.execute('select at,body from feeds order by id desc limit 1').fetchone()
    if relay.receiver():
        if last:
            age=(datetime.now(TZ)-datetime.fromisoformat(last[0])).total_seconds()
            state='本机同步' if 0<=age<=relay.LIVE_TTL else ('云端快照' if 0<=age<=relay.TTL else '离线')
            return last[0],json.loads(last[1]),state
        return now(),{'matchInfoList':[],'lastUpdateTime':'','missing':True},'离线'
    if last and not force and 0<=(datetime.now(TZ)-datetime.fromisoformat(last[0])).total_seconds()<90:
        return last[0],json.loads(last[1]),'缓存'
    try:
        r=client.session.get(CALENDAR,params={'poolCode':'had,hhad,crs,ttg,hafu','channel':'c'},timeout=(3,6))
        r.raise_for_status()
        doc=r.json()
        if not doc.get('success') or not isinstance(doc['value'].get('matchInfoList'),list):raise ValueError()
        v=doc['value'];t=now()
        db.execute('insert into feeds(at,body) values(?,?)',(t,json.dumps(v,ensure_ascii=False)))
        return t,v,'在线'
    except Exception as exc:
        db.execute('insert into errors(at,reason) values(?,?)',(now(),failure(exc)))
        import logging
        logging.getLogger('calendar').warning('schedule unavailable %s',failure(exc))
        if last:return last[0],json.loads(last[1]),'离线'
        if (RAW/'calendar.json').exists():
            v=read(RAW/'calendar.json')
            return v['captured'],v['value'],'离线'
        return now(),{'matchInfoList':[],'lastUpdateTime':'','missing':True},'离线'

def listed(v):
    return [r for g in v['matchInfoList'] for r in g['subMatchList']]

def kickoff(r):
    return datetime.fromisoformat(r['matchDate']+'T'+r['matchTime']).replace(tzinfo=TZ)

def deadlines(r):
    return {'11':datetime.fromisoformat(r['businessDate']+'T11:00:00').replace(tzinfo=TZ),'T60':kickoff(r)-timedelta(hours=1)}

def observe(r,cut,past,items,config,offline,detail=None):
    ko=kickoff(r)
    require(r.get('matchStatus')=='Selling' and ko>cut,'已开赛、停售、延期或状态未知')
    flags={p['poolCode']:p for p in r['poolList'] if p.get('poolStatus')=='Selling'}
    if detail and detail.get("observed_at"):
        observed = datetime.fromisoformat(detail["observed_at"])
        if not observed.tzinfo or observed > cut or cut-observed > timedelta(seconds=enrichment.DETAIL_TTL_SEC):
            detail = None
    det_oh=(detail or {}).get('odds_history') or {}
    hist={}
    for pool in KEYS:
        if pool.upper() not in flags or not r.get(pool):continue
        latest=r[pool]
        if stamp(latest)>cut:continue
        bonus_ticks=[x for x in (det_oh.get(pool+'List') or []) if isinstance(x,dict)]
        feed_ticks=[s[pool] for s in past if s.get(pool) and stamp(s[pool])<stamp(latest)]
        hist[pool+'List']=bonus_ticks+feed_ticks+[latest]
    h,issues=clean(hist,cut)
    require(h['hadList'] or h['hhadList'],'缺可用胜平负或已停售')
    m={k:r[k] for k in ['matchId','matchNumStr','matchDate','homeTeamId','awayTeamId','leagueId']}
    m.update(homeTeam=r['homeTeamAbbName'],awayTeam=r['awayTeamAbbName'],leagueNameAbbr=r['leagueAbbName'])
    q=dict(match=m,history=h,issues=issues,sale=r['businessDate'],scheduled=ko.isoformat(),actual=None,source=CALENDAR,tz='Asia/Shanghai',
           version=VERSION,cutoff=cut.isoformat(),sale_status=r['matchStatus'],pool_status=r['poolList'],config=config,
           feature=(detail or {}).get('feature') or {},tables=(detail or {}).get('tables') or {})
    result,dist=baseline(q,config)
    result['fundamentals']=enrichment.build_fundamentals_view(result,detail)
    q['injury_impact']=result['fundamentals']['injuries']
    q['detail_at']=(detail or {}).get('observed_at')
    for pool,options in result['analysis']['pools'].items():
        f=flags.get(pool,{})
        single=f.get('bettingSingle')==1
        result['pool_flags'][pool].update(single=single,all_up=f.get('bettingAllup')==1,status=f.get('poolStatus','Unknown'))
        for opt in options:opt['single_allowed']=single
    primary_ticks=h['hadList'] or h['hhadList']
    primary_pool='HAD' if h['hadList'] else 'HHAD'
    age=round((cut-stamp(primary_ticks[-1])).total_seconds()/60)
    review=assess(items,cut)
    if offline or age>1440:review['verdict']='不作判断 · 离线或胜平负已超过 24 小时未更新'
    review.update(age=age,scheduled=ko.isoformat(),probabilities=dist,latest=stamp(primary_ticks[-1]).isoformat(),
                  uncertainty=1-max(dist['original'][primary_pool]),source=CALENDAR,hhad_only=(primary_pool=='HHAD'))
    result['review']=review
    return result,dict(question=q,review=review,analysis=result['analysis'])

def dashboard(client,config,force=False,timer=False):
    with LOCK,closing(connect()) as db,db:
        at,v,status=fetch(db,client,force)
        cut=datetime.fromisoformat(at)
        past=defaultdict(list)
        for (doc,) in db.execute('select body from feeds where at<? and at>=?',(at,(cut-timedelta(days=4)).isoformat())):
            for r in listed(json.loads(doc)):past[r['matchId']].append(r)
        rows=listed(v);matches=[];problems=[];seen=set()
        from . import relay
        active_mids=[r.get('matchId') for r in rows if isinstance(r.get('matchId'),int)]
        details_map=enrichment.load_or_fetch_details(db,client,active_mids,allow_network=(status!='离线' and not relay.receiver()))
        if status in ('在线', '缓存'):
            # A live forecast can only be stamped after the last detail was received.
            received = [datetime.fromisoformat(d["observed_at"]) for d in details_map.values()
                        if d.get("observed_at")]
            cut = max([cut] + [t for t in received if t.tzinfo and t <= datetime.now(TZ)])
        staged=[]
        for r in rows:
            mid=r.get('matchId')
            try:
                require(isinstance(mid,int) and mid not in seen,'编号缺失或重复')
                seen.add(mid)
                items=[json.loads(x[0]) for x in db.execute('select body from evidence where mid=? order by id',(mid,))]
                m,doc=observe(r,cut,past[mid],items,config,status=='离线',detail=details_map.get(mid))
                require(kickoff(r)>datetime.now(TZ),'缓存比赛已开赛')
                staged.append((r,m,doc))
            except (KeyError,ValueError,TypeError,IndexError) as e:
                problems.append([mid,str(e) if isinstance(e,ValueError) else '赛程字段异常'])
        ext_map=external_intel.load_or_fetch_external_intel(
            db,client,[m for _,m,_ in staged],allow_network=(status!='离线' and not relay.receiver())
        )
        for r,m,doc in staged:
            mid=r.get('matchId')
            try:
                m['external']=ext_map.get(mid)
                doc['external']=m['external']
                if hdb.HISTORY_DB.exists():
                    fusion.enrich_match_with_fusion(m,r.get('leagueId') or 0,cut.date().isoformat(),config,reconcile_hhad=True)
                    doc['fusion']=m.get('fusion')
                    doc['review']=m['review']
                    doc['analysis']=m['analysis']
                slots=[k for k,t in deadlines(r).items() if 0<=(t-cut).total_seconds()<=60 and datetime.now(TZ)<=t]
                slot=slots[0] if slots else 'manual'
                if status!='离线' and (not timer or slots):
                    raw=json.dumps(dict(doc,slot=slot),sort_keys=True,ensure_ascii=False)
                    if not slots or not db.execute('select 1 from forecasts where mid=? and slot=?',(mid,slot)).fetchone():
                        db.execute('insert or ignore into forecasts(mid,slot,at,body,hash) values(?,?,?,?,?)',(mid,slot,now(),raw,hashlib.sha256(raw.encode()).hexdigest()))
                matches.append(m)
            except (KeyError,ValueError,TypeError,IndexError) as e:
                problems.append([mid,str(e) if isinstance(e,ValueError) else '赛程字段异常'])
        from . import relay
        waiting=relay.receiver() and v.get('missing',False)
        issue=db.execute('select reason from errors order by id desc limit 1').fetchone() if status=='离线' else None
        reason=('等待本机首次同步' if waiting else '本机快照已过期' if relay.receiver() and status=='离线'
                else ('官方赛程读取失败 · '+(issue[0] if issue else '原因待核实')) if status=='离线'
                else '所有场次暂不可用，请查看排除原因' if not matches and problems
                else '数据源当前没有发布场次' if not matches else '')
        count=db.execute('select count(*) from forecasts').fetchone()[0]
        return dict(ok=True,matches=matches,config=config,daily={'plans':[]},meta=dict(total_count=len(matches),problems=problems,
            status=status,version=VERSION,last_update_time=None if v.get('missing') else at,
            checked_at=now(),reason=reason,relay=relay.receiver(),sync=relay.STATE if relay.sender() else None,
            ttl=relay.TTL if relay.receiver() else 600,source_time=v.get('lastUpdateTime'),archived=count,
            archive_5y=hdb.get_archive_summary(),
            dates=sorted({m['business_date'] for m in matches}),leagues=sorted({m['league'] for m in matches})))

def review_pending(client):
    with closing(connect()) as db,db:
        rows=db.execute('select id,mid,body from forecasts where id not in (select fid from reviews)').fetchall()
        pending=[]
        for i,mid,raw in rows:
            d=json.loads(raw)
            if d['question']['scheduled']<now():pending.append((i,mid,d))
        if not pending:return 0
        dates={d['question']['scheduled'][:10] for _,_,d in pending}
        results={r['matchId']:r for day in sorted(dates) for r in client.fetch_match_results(day,day,page_size=100,max_pages=10)}
        count=0
        for fid,mid,d in pending:
            r=results.get(mid,{})
            if r.get('matchResultStatus')!='2' or not re.fullmatch(r'\d+:\d+',r.get('sectionsNo999') or ''):continue
            i,j=map(int,r['sectionsNo999'].split(':'))
            outcome=0 if i>j else 1 if i==j else 2
            detail={k:dict(hit=p['HAD'].index(max(p['HAD']))==outcome,brier=sum((x-int(y==outcome))**2 for y,x in enumerate(p['HAD']))) for k,p in d['review']['probabilities'].items() if isinstance(p,dict) and 'HAD' in p}
            count+=db.execute('insert or ignore into reviews values(?,?,?)',(fid,now(),json.dumps(dict(ft=r['sectionsNo999'],scores=detail)))).rowcount
        return count

def scheduler(config):
    client=SportteryClient();next_poll=0
    while True:
        try:
            with closing(connect()) as db:
                row=db.execute('select body from feeds order by id desc limit 1').fetchone()
                due=any(10<(t-datetime.now(TZ)).total_seconds()<=58 for m in listed(json.loads(row[0])) for t in deadlines(m).values()) if row else False
            if due or time.monotonic()>=next_poll:
                dashboard(client,config(),True,True)
                next_poll=time.monotonic()+1800
                from . import relay
                if not due and not relay.receiver():
                    review_pending(client)
                    if hdb.HISTORY_DB.exists():
                        try:hdb.sync_recent_history(client,days=10)
                        except Exception:pass
        except Exception as exc:
            with closing(connect()) as db,db:db.execute('insert into errors(at,reason) values(?,?)',(now(),failure(exc)))
            next_poll=time.monotonic()+600
        time.sleep(20)
