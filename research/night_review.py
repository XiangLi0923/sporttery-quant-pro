"""One-night audit. Read only the frozen calls and official results, never refit."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
import sqlite3

import requests
from bs4 import BeautifulSoup

from backend.backtester import resolve_winning_codes
from backend.sporttery_client import BASE_URL, SportteryClient

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'study-20261225/night-20261226.locked.json'
DIGEST = '77f90f9a1b2c7ae3764e50b08c8901de5d61e3c04a95785dff73caacbc286ec3'
TZ = timezone(timedelta(hours=8))
URL = (BASE_URL + '/getUniformMatchResultV1.qry?matchBeginDate=2026-12-26&'
       'matchEndDate=2026-12-27&leagueId=&pageSize=100&pageNo=1&isFix=0&matchPage=1&pcOrWap=1')
BBC = 'https://www.bbc.com/sport/football/live/'
PAGES = """crn44y95ykket cwkggn2xvxzxt cwy7786zdg32t cmlyyz8lrn1jt cr5yy3dex763t
cm3vvkx4l22xt c62kkdjw0232t cmqjjrlk0e9vt cmlyy6w4v5gxt cmgeeyd4jnpjt
cmrrr5l497v4t cj3vvkx4l5r7t cw1ll456gpvzt cw2443pj5nrvt c60qqzexdw0jt
cmqjjrlk0p87t cm200679g4e5t""".split()
POOLS = ('HAD','HHAD','TTG','CRS','HAFU')


def load_lock():
    raw = LOCK.read_bytes().replace(b'\r\n', b'\n')
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError('封存文件指纹不符')
    return json.loads(raw)


def bbc(mid):
    url = BBC + PAGES[mid-2043681]
    try:
        response = requests.get(url, timeout=12)
        response.raise_for_status()
        text = BeautifulSoup(response.content, 'html.parser').get_text(' ', strip=True)
        ft = re.search(r'(\d+) , [^,]{1,70}? (\d+) at Full time', text)
        ht = re.search(r'Half Time .{1,120}? HT (\d+)-(\d+)', text)
        return dict(url=url, ft=':'.join(ft.groups()) if ft else None,
                    ht=':'.join(ht.groups()) if ht else None)
    except requests.RequestException as exc:
        return dict(url=url, error=type(exc).__name__)


def confirmed(match, row, other):
    if (str(row.get('matchResultStatus')) != '2' or row.get('poolStatus') in ('Refund','Cancel')
            or row.get('matchNumStr') != match['num'] or row.get('matchId') != match['id']
            or str(row.get('goalLine')).lstrip('+') != str(match['line'])):
        return None
    ft, ht = row.get('sectionsNo999'), row.get('sectionsNo1')
    if not re.fullmatch(r'\d+:\d+', ft or '') or ft != other.get('ft'):
        return None
    if not re.fullmatch(r'\d+:\d+', ht or '') or ht != other.get('ht'):
        ht = None
    score = tuple(map(int, ft.split(':')))
    half = tuple(map(int, ht.split(':'))) if ht else None
    if half and any(a > b for a,b in zip(half,score)):
        half = None
    return score, half


def gather(matches, now):
    try:
        response = SportteryClient().session.get(URL, timeout=15)
        response.raise_for_status()
        rows = {int(r['matchId']):r for r in response.json()['value']['matchResult']}
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        rows = {}
        print('体彩数据待核实', type(exc).__name__)
    due = [x for x in matches if datetime.fromisoformat(x['ko']) + timedelta(minutes=90) <= now]
    facts, audit = {}, {}
    with ThreadPoolExecutor(3) as pool:
        for x,other in zip(due,pool.map(bbc,[m['id'] for m in due])):
            mid = x['id']
            row = rows.get(mid,{})
            result = confirmed(x,row,other)
            if result:
                facts[mid] = result
            audit[mid] = dict(bbc=other, sporttery={k:row.get(k) for k in
                ('matchNumStr','sectionsNo1','sectionsNo999','matchResultStatus','goalLine','poolStatus')},
                status='待核实' if not result else '缺半场' if result[1] is None else '一致')
    return facts, audit


def codes(facts, mid, line):
    return resolve_winning_codes(*facts[mid],line) if mid in facts else {}


def grade(pools, actual):
    result = {}
    for k in POOLS:
        options = pools.get(k)
        if not options or k not in actual:
            continue
        ordered = sorted(options,key=lambda v:(-v['model_prob'],v['code']))
        market = min(options,key=lambda v:(v['odds'],v['code']))
        if actual[k] not in {o['code'] for o in options}:
            continue
        rank = next(i for i,v in enumerate(ordered,1) if v['code']==actual[k])
        result[k] = dict(pick=ordered[0]['label'], actual=ordered[rank-1]['label'],
                         rank=rank, hit=rank==1, market_hit=market['code']==actual[k])
    return result


def summary(grades):
    counts = {}
    for k in POOLS:
        rows = [g[k] for g in grades if k in g]
        counts[k] = dict(n=len(rows),hit=sum(r['hit'] for r in rows),
                         market_hit=sum(r['market_hit'] for r in rows))
    return counts


def performance(matches, facts, group):
    """Fixed unit stakes. All games with identical kickoff form one bankroll step."""
    pnl = defaultdict(float)
    hits = n = 0
    error = 0.
    for x in matches:
        if x['id'] not in facts:
            continue
        had = x['pools']['HAD']
        actual = codes(facts,x['id'],x['line'])['HAD']
        if group=='market':
            probs = {v['code']:v['market_prob'] for v in had}
            pick = min(had,key=lambda v:(v['odds'],v['code']))['code']
        elif group=='C':
            probs = x['test']['strength']
            pick = x['test']['C']
        else:
            probs = {v['code']:v['model_prob'] for v in had}
            pick = had[0]['code']
        n += 1
        hits += int(actual==pick)
        error += sum((p-int(code==actual))**2 for code,p in probs.items())
        odds = next(o['odds'] for o in had if o['code']==pick)
        pnl[x['ko']] += (odds if actual==pick else 0)-1
    peak = value = drawdown = 0.
    for ko in sorted(pnl):
        value += pnl[ko]
        peak = max(peak,value)
        drawdown = max(drawdown,peak-value)
    return dict(coverage=len(matches), settled=n, hits=hits,
                brier=round(error/n,5) if n else None,
                net=round(value,3) if n else None, drawdown=round(drawdown,3) if n else None)


def combo(c,facts):
    legs = c['legs']
    checks = []
    for leg in legs:
        outcome = codes(facts,leg['match_id'],int(leg['goal_line'] or 0)).get(leg['pool'])
        checks.append(None if outcome is None else outcome==leg['code'])
    def status(indices):
        results = [checks[i] for i in indices]
        return '未中' if False in results else '待定' if None in results else '命中'
    result = dict(at=c['at'],key=c['key'],legs=checks,straight=status(range(len(legs))))
    if c['cover'] and len(legs)==3:
        result['3x4'] = [status(pair) for pair in combinations(range(3),2)]+[result['straight']]
    return result


def archive(locked, facts):
    checks = []
    uri = (ROOT/'data/observations.sqlite3').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        for fid,mid,at,slot,digest in locked['archive']:
            row = db.execute('select body from forecasts where id=? and mid=? and at=? and slot=?',
                             (fid,mid,at,slot)).fetchone()
            if not row or sha256(row[0].encode()).hexdigest()!=digest:
                raise ValueError(f'历史档 {fid} 原件缺失或校验失败')
            b = json.loads(row[0])
            q = b['question']
            if not q['cutoff']<=at<q['scheduled'] or q.get('actual') is not None:
                raise ValueError(f'历史档 {fid} 时间异常')
            pools = b['analysis']['pools']
            line = int((pools.get('HHAD') or [{}])[0].get('goal_line') or 0)
            grade_row = grade(pools,codes(facts,mid,line))
            checks.append(dict(fid=fid,mid=mid,slot=slot,
                ranks={k:v['rank'] for k,v in grade_row.items()}))
    return checks


def other_calls(locked, facts):
    ref = locked['weekend_ref']
    raw = (LOCK.parent/ref['path']).read_bytes()
    if sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('周末基准文件指纹不符')
    by_num = {x['num']:x['id'] for x in locked['matches']}
    weekend = {}
    for leg in json.loads(raw)['user_ticket']['legs']:
        num = leg['match_num']
        result = codes(facts, by_num.get(num), int(leg['goal_line'])).get(leg['pool'])
        weekend[num] = None if result is None else '胜平负'['HDA'.index(result)] == leg['pick'][-1]
    calls = locked['calls']
    daily = {}
    for phase in ('midday','current','first'):
        items = calls[phase] if phase!='first' else {'main':calls[phase]['call']}
        for name, call in items.items():
            result = codes(facts,call[0],0).get('HAD') if call else None
            daily[phase+'_'+name] = None if not result else result=='HDA'[call[1]]
    return dict(weekend=weekend,daily=daily)


def evaluate(locked,facts):
    matches = locked['matches']
    grades = {x['id']:grade(x['pools'],codes(facts,x['id'],x['line'])) for x in matches}
    future = [x for x in matches if 'test' in x]
    groups = {}
    for key in 'ABC':
        cohort = [x for x in future if key!='B' or not x['test']['block']]
        groups[key] = dict(model=performance(cohort,facts,key),market=performance(cohort,facts,'market'))
    early = {x['id']:grade(x['pools'],codes(facts,x['id'],x['line'])) for x in locked['early']['matches']}
    return dict(matches=grades,old=summary([grades[x['id']] for x in matches if 'test' not in x]),
                prospective=summary([grades[x['id']] for x in future]),groups=groups,early=early,
                combos=[combo(c,facts) for c in locked['combos']],history=archive(locked,facts),
                **other_calls(locked,facts))


def main():
    locked = load_lock()
    now = datetime.now(TZ)
    facts,audit = gather(locked['matches'],now)
    result = evaluate(locked,facts)
    dest = ROOT/'data/night-20261226'/now.strftime('review-%Y%m%dT%H%M%S.json')
    dest.parent.mkdir(exist_ok=True)
    with dest.open('x',encoding='utf8') as f:
        json.dump(dict(at=now.isoformat(),url=URL,checks=audit,**result),f,ensure_ascii=False,indent=2)
    print(dest, 'confirmed',len(facts),'due',len(audit),'archive',len(result['history']))
    print('pending', [mid for mid,a in audit.items() if a['status']!='一致'])
    for k in ('old','prospective','groups'):
        print(k,result[k])


if __name__=='__main__':
    main()
