"""Create a separate Sunday study, using the exact six pre-existing forecast IDs."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import numpy as np
from research.round2_review import (
    ROOT, LeagueHistory, accepted, combine, inputs, mean, old, rows_before,
)

PRIOR = ROOT/'study-20261225/round1-shadow-20261227.locked.json'
RUN = ROOT/'reports/round2-replay-20261227.json'
TARGET = ROOT/'study-20261225/round2-shadow-20261227.locked.json'
TZ = timezone(timedelta(hours=8))


def digest(raw):
    return sha256(raw.replace(b'\r\n', b'\n')).hexdigest()


def calculate(parts, weights, prior):
    raw, x, z = parts
    first = old.predict(x[None,:],np.array(weights['first']))
    np.testing.assert_allclose(raw,prior['strength'],atol=1e-10,rtol=0)
    np.testing.assert_allclose(first[0],prior['calibrated'],atol=1e-10,rtol=0)
    draw = mean(z[None,:],np.array(weights['draw']),True)
    revised = combine(first,draw)
    lam = float(mean(z[None,:],np.array(weights['goals']),False)[0])
    return dict(first=first[0].tolist(),draw_trial=revised[0].tolist(),
                goals_base=float(np.exp(x[4])),goals_trial=lam,
                low_base=float(np.exp(-np.exp(x[4]))*(1+np.exp(x[4]))),
                low_trial=float(np.exp(-lam)*(1+lam)),
                first_keep=bool(accepted(first)[0]),trial_keep=bool(accepted(revised)[0]))


def prepare():
    prior = json.loads(PRIOR.read_bytes())
    weights = json.loads(RUN.read_bytes())['weights']
    table = LeagueHistory(rows_before('2026-12-26'))
    result = []
    uri = (ROOT/'data/observations.sqlite3').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        for item in prior['matches']:
            row = db.execute('select at,body from forecasts where id=? and mid=?',
                             (item['fid'],item['id'])).fetchone()
            if not row or row[0]!=item['at'] or sha256(row[1].encode()).hexdigest()!=item['sha256']:
                raise ValueError('original forecast mismatch')
            q = json.loads(row[1])['question']
            m = q['match']
            if (q['actual'] is not None or q['sale']!='2026-12-27' or
                    q['scheduled']!=item['ko'] or not q['cutoff']<=row[0]<item['ko']):
                raise ValueError('invalid forecast time')
            parts = inputs(table,m['homeTeamId'],m['awayTeamId'],m['leagueId'],q['sale'])
            result.append(dict(id=item['id'],num=item['num'],fid=item['fid'],ko=item['ko'],
                          high=item['risk']=='HIGH',live_keep=item['keep'],low_price=item['low_price'],
                          **calculate(parts,weights,item)))
    now = datetime.now(TZ).isoformat(timespec='seconds')
    if len(set(x['id'] for x in result))!=6 or any(x['ko']<=now for x in result):
        raise ValueError('incomplete or late lock')
    return dict(created=now,original_time=prior['at'],original_sha256=digest(PRIOR.read_bytes()),
                replay_sha256=digest(RUN.read_bytes()),matches=result,
                rules=['只计体彩和独立赛报一致的正式结果。每场计一次，胜平负按主胜、平、客胜排列。',
                       '平局候选只作检验，不替换首轮。比较平局概率平方误差和首选。总进球比较均方根误差与0至1球概率平方误差。',
                       '首轮及平局试验版各按最高概率至少55%且领先次位至少15个百分点记录保留与跳过，不补位。',
                       '线上原档的高风险跳过与独立战力筛选分开计分。低赔率组没有未报警场次时不归因。'])


if __name__=='__main__':
    doc = prepare()
    with TARGET.open('x',encoding='utf8',newline='\n') as f:
        json.dump(doc,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
    print(doc['created'], len(doc['matches']), digest(TARGET.read_bytes()))
