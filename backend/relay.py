"""Private one-way research cache. No settings, personal data, evidence or ledger are serialized."""
import base64
from contextlib import closing
from datetime import datetime
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import time
import zlib

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from . import observatory as obs, history_db as hist, enrichment, external_intel
from research.collect import ROOT, TZ, now
from research.protocol import KEYS

KEY = ROOT / 'data' / 'relay.key'
DEST = 'https://sporttery-quant-pro.onrender.com/api/research-sync'
VERIFY = 'SQ_RELAY_VERIFY'
LIVE_TTL = 900
TTL = 64800
INTERVAL = 240
LOG = logging.getLogger('research-sync')
STATE = {}
COLUMNS = ('match_id match_date sale_date match_num league_id league_name home_team_id home_team '
           'away_team_id away_team had_h had_d had_a mkt_h mkt_d mkt_a goal_line single '
           'ft_home ft_away outcome total_goals captured_at ht_home ht_away').split()
FIELDS = ('matchId matchDate matchTime matchNumStr businessDate matchStatus leagueId leagueAbbName '
          'homeTeamId awayTeamId homeTeamAbbName awayTeamAbbName').split()
POOL = 'poolCode poolStatus bettingSingle bettingAllup poolCloseDate poolCloseTime'.split()


def receiver():
    return os.environ.get('RENDER')=='true' and bool(os.environ.get(VERIFY))


def sender():
    return not os.environ.get('RENDER') and KEY.is_file() and os.getenv('SQ_SYNC','1')=='1'


def pair():
    """Local enrollment only. Return the verification key, never private bytes."""
    if not KEY.exists():
        KEY.parent.mkdir(parents=True,exist_ok=True)
        private=Ed25519PrivateKey.generate()
        with KEY.open('xb') as f:
            f.write(private.private_bytes_raw())
        KEY.chmod(0o600)
    private=Ed25519PrivateKey.from_private_bytes(KEY.read_bytes())
    return base64.b64encode(private.public_key().public_bytes_raw()).decode('ascii')


def fields(item,keys):
    return {k:item[k] for k in keys if k in item and type(item[k]) in (int,float,str,bool)}


def calendar(value):
    matches=[]
    seen=set()
    for m in obs.listed(value):
        x=fields(m,FIELDS)
        if set(x)!=set(FIELDS) or type(x['matchId']) is not int or x['matchId'] in seen:
            raise ValueError('赛程不完整或重复')
        seen.add(x['matchId'])
        obs.kickoff(x)
        x['poolList']=[fields(p,POOL) for p in m['poolList'] if p.get('poolCode','').lower() in KEYS]
        for pool,labels in KEYS.items():
            if m.get(pool):
                x[pool]=fields(m[pool],labels+['goalLine','updateDate','updateTime'])
        matches.append(x)
    if len(matches)>500:
        raise ValueError('场次数量异常')
    return dict(matchInfoList=[dict(subMatchList=matches)],
                lastUpdateTime=str(value.get('lastUpdateTime') or '')[:40])


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()


def export_history(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows=db.execute('SELECT '+','.join(COLUMNS)+' FROM matches_5y ORDER BY match_id').fetchall()
    if len(rows)<5000:
        raise ValueError('历史库尚未就绪')
    blob=gzip.compress(encode(rows),compresslevel=7,mtime=0)
    return hashlib.sha256(blob).hexdigest(),blob


def signed(key,kind,blob):
    stamp=str(time.time_ns())
    sig=key.sign(b'sq-v1/'+kind.encode()+b'/'+stamp.encode()+b'/'+blob)
    return {'X-SQ-Time':stamp,'X-SQ-Proof':base64.b64encode(sig).decode(),
            'Content-Type':'application/octet-stream'}


def verify(kind,headers,blob):
    if kind not in ('history','calendar','check') or not receiver() or not os.getenv('APP_PASSWORD','').strip():
        raise PermissionError
    try:
        stamp=headers['X-SQ-Time']
        if not stamp.isdecimal() or len(stamp)!=19 or abs(time.time_ns()-int(stamp))>120_000_000_000:
            raise PermissionError
        key=Ed25519PublicKey.from_public_bytes(base64.b64decode(os.environ[VERIFY],validate=True))
        key.verify(base64.b64decode(headers['X-SQ-Proof'],validate=True),
                   b'sq-v1/'+kind.encode()+b'/'+stamp.encode()+b'/'+blob)
        return int(stamp)
    except (ValueError,InvalidSignature,KeyError,TypeError) as exc:
        raise PermissionError from exc


def install_history(blob):
    unpack=zlib.decompressobj(31)
    raw=unpack.decompress(blob,24*1024*1024)
    if not unpack.eof or unpack.unused_data:
        raise ValueError('压缩包无效')
    rows=json.loads(raw)
    # Accept v3 senders without discarding known half-time scores.
    legacy = isinstance(rows, list) and all(isinstance(r,list) and len(r)==len(COLUMNS)-2 for r in rows)
    if legacy:
        rows = [r+[None,None] for r in rows]
    if not isinstance(rows,list) or not 5000<=len(rows)<=85000 or any(len(r)!=len(COLUMNS) or type(r[0])!=int for r in rows):
        raise ValueError('历史行无效')
    if len({r[0] for r in rows})!=len(rows) or sum(r[20] in (0,1,2) and r[13] is not None for r in rows)<4000:
        raise ValueError('历史样本不足或重复')
    with hist.DB_LOCK, closing(hist.connect_history()) as db,db:
        existing={r[0]:tuple(r) for r in db.execute('SELECT '+','.join(COLUMNS)+' FROM matches_5y')}
        if len(existing)>len(rows):
            raise ValueError('拒绝回退历史库')
        if legacy:
            for r in rows:
                if r[0] in existing:
                    r[-2:] = existing[r[0]][-2:]
        delta=[r for r in rows if existing.get(r[0])!=tuple(r)]
        if delta:
            cols=','.join(COLUMNS)
            update=','.join(k+'=excluded.'+k for k in COLUMNS[1:])
            db.executemany('INSERT INTO matches_5y ('+cols+') VALUES ('+','.join('?'*len(COLUMNS))+
                           ') ON CONFLICT(match_id) DO UPDATE SET '+update, delta)
        if db.execute('select count(*) from matches_5y').fetchone()[0]!=len(rows):
            raise ValueError('历史编号不一致')
    hist.invalidate_memory_cache()


def accept(kind,headers,blob):
    seq=verify(kind,headers,blob)
    with obs.LOCK,closing(obs.connect()) as db:
        db.execute('CREATE TABLE IF NOT EXISTS sync_watermark(kind TEXT PRIMARY KEY,seq INTEGER,at TEXT,digest TEXT)')
        old=db.execute('select seq from sync_watermark where kind=?',(kind,)).fetchone()
        if old and seq<=old[0]:
            raise PermissionError
    if kind=='history':
        install_history(blob)
    with obs.LOCK,closing(obs.connect()) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS sync_watermark(kind TEXT PRIMARY KEY,seq INTEGER,at TEXT,digest TEXT)')
        old=db.execute('select seq from sync_watermark where kind=?',(kind,)).fetchone()
        if old and seq<=old[0]:
            raise PermissionError
        digest=hashlib.sha256(blob).hexdigest()
        if kind=='calendar':
            item=json.loads(blob)
            at=item['at']
            dt=datetime.fromisoformat(at)
            if dt.tzinfo!=TZ or not 0<=(datetime.now(TZ)-dt).total_seconds()<=TTL:
                raise ValueError('快照已过时')
            value=calendar(item['value'])
            previous=db.execute('select at,body from feeds order by id desc limit 1').fetchone()
            if previous and previous[0]>at:
                raise ValueError('禁止回退赛程')
            body=encode(value).decode()
            if previous and previous[0]==at and previous[1]!=body:
                raise ValueError('同一时刻内容冲突')
            if not previous or previous[0]!=at:
                db.execute('insert into feeds(at,body) values(?,?)',(at,body))
            if isinstance(item.get('details'),dict):
                enrichment.store_relayed_details(db,item['details'],at)
            if isinstance(item.get('external'),dict):
                external_intel.store_relayed_external(db,item['external'],at)
        db.execute('INSERT OR REPLACE INTO sync_watermark VALUES(?,?,?,?)',(kind,seq,now(),digest))
        history=db.execute("select digest from sync_watermark where kind='history'").fetchone()
        last=db.execute('select at from feeds order by id desc limit 1').fetchone()
        return dict(ok=True,digest=history[0] if history and hist.HISTORY_DB.exists() else None,
                    captured=last[0] if last else None,archive=hist.get_archive_summary())


def post(key,kind,blob):
    response=requests.post(DEST+'/'+kind,data=blob,headers=signed(key,kind,blob),
                           timeout=(8,75),allow_redirects=False)
    response.raise_for_status()
    if response.status_code!=200 or response.json().get('ok') is not True:
        raise ValueError('云端未确认')
    return response.json()


def publish():
    if not sender():
        raise ValueError('未启用本机同步')
    private=Ed25519PrivateKey.from_private_bytes(KEY.read_bytes())
    remote=post(private,'check',b'')
    if hist.HISTORY_DB.exists() and hist.get_archive_summary()['completed_with_had']>=5000:
        digest,blob=export_history(hist.HISTORY_DB)
        if remote.get('digest')!=digest:
            remote=post(private,'history',blob)
            if remote.get('digest')!=digest:
                raise ValueError('历史库未确认')
    with obs.LOCK,closing(obs.connect()) as db,db:
        c_live=obs.SportteryClient()
        at,value,status=obs.fetch(db,c_live,False)
        cal_clean=calendar(value)
        mids=[int(m['matchId']) for m in obs.listed(cal_clean)]
        details=enrichment.load_or_fetch_details(db,c_live,mids,allow_network=(status!='离线')) if status!='离线' else {}
        ext_snap=external_intel.export_external_for_relay(db,mids)
    if status=='离线':
        raise ValueError('官方赛程暂不可用')
    at=max([at]+[d.get('observed_at',at) for d in details.values()])
    ack=post(private,'calendar',encode(dict(at=at,value=cal_clean,details={str(k):v for k,v in details.items()},external=ext_snap)))
    if ack.get('captured')!=at:
        raise ValueError('赛程未确认')
    return dict(ok=True,at=at,count=len(obs.listed(value)),history=ack['archive']['completed_with_had'],
                usable=ack['usable'],fused=ack['fused'],excluded=ack['excluded'])


def run():
    global STATE
    while sender():
        try:
            STATE=publish()
            LOG.info('sync confirmed %s', STATE['count'])
        except Exception as exc:
            reason=obs.failure(exc)
            STATE=dict(ok=False,at=now(),reason=reason)
            LOG.warning('sync unavailable %s',reason)
        time.sleep(INTERVAL if STATE['ok'] else 90)
