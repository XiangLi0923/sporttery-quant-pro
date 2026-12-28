"""Read-only weekend reconciliation for 2026-12-27. Print only derived results.

Requires the original local forecasts, 11:30 slip, and Sporttery/ESPN captures
in data/sunday-20261227. No network, live app, private ledger or refitting.
"""
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
from math import log, prod, sqrt
from pathlib import Path
from statistics import mean
import sqlite3
from tempfile import TemporaryDirectory

from backend.enrichment import build_fundamentals_view
from backend.fusion import enrich_match_with_fusion
from backend.trap_radar import radar
from research.form_evidence import legacy_feature
from research.market_consistency import group_mass, reconcile
from research.night_review import ROOT, POOLS, combo, confirmed, grade, load_lock, summary
from research.protocol import baseline
from backend.backtester import resolve_winning_codes

DATA = ROOT / 'data'
CAPTURE = DATA / 'sunday-20261227'
STUDY = ROOT / 'study-20261225'
# Match index in the sealed Sunday list -> ESPN event, home and away club IDs.
EVENTS = [('401892115', '11143', '22344'), ('401892114', '5321', '5325'),
          ('401878736', '388', '363'), ('401885351', '12215', '21610'),
          ('401879195', '360', '393'), ('401878735', '384', '359')]
CODES = 'HDA'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, digest=None):
    raw = path.read_bytes()
    if digest:
        # The weekend reference was sealed with CRLF. Shadow records use LF.
        check(sha256(raw).hexdigest() == digest or
              sha256(raw.replace(b'\r\n', b'\n')).hexdigest() == digest, f'指纹不符 {path.name}')
    return json.loads(raw)


def espn_result(event, ids, kickoff):
    game = event['header']['competitions'][0]
    check(str(game['id']) == ids[0] and game['status']['type']['completed']
          and datetime.fromisoformat(game['date']) == datetime.fromisoformat(kickoff), '比赛场次或时间不符')
    teams = {c['homeAway']: c for c in game['competitors']}
    goals = [0, 0]
    half = [0, 0]
    check([teams[k]['team']['id'] for k in ('home', 'away')] == list(ids[1:]), '主客身份不符')
    plays = event['keyEvents']
    check(any(p['type']['text'] == 'Halftime' for p in plays), '无半场记录')
    for p in plays:
        if not p.get('scoringPlay'):
            continue
        period = p['period']['number']
        check(period in (1, 2) and not p.get('shootout'), '非常规时间进球')
        # ESPN attributes own goals to the benefiting team in this feed.
        i = ids[1:].index(p['team']['id'])
        goals[i] += 1
        half[i] += int(period == 1)
    check(goals == [int(teams[k]['score']) for k in ('home', 'away')], '进球事件与终场不符')
    return dict(ft=':'.join(map(str, goals)), ht=':'.join(map(str, half)))


def forecast(db, item):
    at, raw, digest = db.execute('SELECT at, body, hash FROM forecasts WHERE id=? AND mid=?',
                                 (item['fid'], item['id'])).fetchone()
    check(sha256(raw.encode()).hexdigest() == digest == item.get('sha256', digest), '预测指纹不符')
    doc = json.loads(raw)
    q = doc['question']
    check(q['actual'] is None and q['match']['matchId'] == item['id']
          and q['match']['matchNumStr'] == item['num'] and q['scheduled'] == item['ko']
          and q['detail_at'] <= q['cutoff'] <= at < item['ko']
          and at == item.get('recorded', item.get('at', at)), '预测身份或时间不符')
    return doc


def replay(q, history, legacy=False):
    # Use the same formulas and the archived configuration for both evaluations.
    source = dict(q, feature=legacy_feature(q['feature'])) if legacy else q
    m, dist = baseline(source, q['config'])
    m['review'] = dict(probabilities=dist)
    m['fundamentals'] = build_fundamentals_view(m, q)
    m['fundamentals']['injuries'] = q['injury_impact']
    if legacy:
        # The old display used overall performance for the venue check.
        records = m['fundamentals']['records']
        records['venue10'] = records['last10']
    for flag in q['pool_status']:
        if flag['poolCode'] in m['pool_flags']:
            m['pool_flags'][flag['poolCode']]['single'] = (
                flag.get('bettingSingle') == 1 and flag.get('poolStatus') == 'Selling')
    enrich_match_with_fusion(m, q['match']['leagueId'], q['cutoff'][:10], q['config'], db_path=history)
    check(m['fusion']['before_date'] <= q['sale'] and all(
        s['date'] < m['fusion']['before_date'] for s in m['fusion']['same_odds_detail']['samples']),
        '同赔时间越界')
    m['trap'] = radar(m)
    return m


def by_code(doc):
    return {(k, p['code']): p['model_prob'] for k, opts in doc['analysis']['pools'].items()
            for p in opts}


def compare(doc, history):
    old = replay(doc['question'], history, True)
    check(len(by_code(doc)) == 54 and by_code(old) == by_code(doc)
          and json.loads(json.dumps(old['fusion'])) == doc['fusion'], '无法还原原始预测')
    new = replay(doc['question'], history)
    check(old['fusion']['weights_effective'] == new['fusion']['weights_effective']
          and old['fusion']['hhad_weights'] == new['fusion']['hhad_weights'], '权重发生变化')
    return old, new


def score(ps, ys):
    check(len(ps) == len(ys) and len(ps) > 0, '空组或错位')
    p = [[v/sum(row) for v in row] for row in ps]
    return dict(n=len(p), hit=sum(r.index(max(r)) == y for r, y in zip(p, ys)),
                brier=round(mean(sum((v - int(i == y))**2 for i, v in enumerate(r))
                                 for r, y in zip(p, ys)), 6),
                logloss=round(-mean(log(r[y]) for r, y in zip(p, ys)), 6),
                draw_brier=round(mean((r[1] - int(y == 1))**2 for r, y in zip(p, ys)), 6))


def experiments(first, second, facts):
    actual = [facts[x['id']][0] for x in first]
    y = [0 if h > a else 2 if a > h else 1 for h, a in actual]
    goals = [h+a for h, a in actual]
    out = {}
    for key in ('original', 'market', 'strength', 'calibrated', 'draw_trial'):
        rows = second if key == 'draw_trial' else first
        p = [[x[key][k] for k in CODES] if isinstance(x[key], dict) else x[key] for x in rows]
        out[key] = score(p, y)
        if key == 'strength':
            continue
        field = {'calibrated': 'first_keep', 'draw_trial': 'trial_keep'}.get(key, 'live_keep')
        for keep in (True, False):
            idx = [i for i, x in enumerate(second) if x[field] == keep]
            out[key]['kept' if keep else 'skipped'] = dict(
                games=[first[i]['num'] for i in idx], hits=sum(p[i].index(max(p[i])) == y[i] for i in idx))
    for kind in ('base', 'trial'):
        out[kind] = dict(
            rmse=round(sqrt(mean((r['goals_'+kind] - t)**2 for r, t in zip(second, goals))), 6),
            low_brier=round(mean((r['low_'+kind] - int(t <= 1))**2 for r, t in zip(second, goals)), 6))
    return out


def audit_record(item, doc, history, facts):
    old, new = compare(doc, history)
    mid = item['id']
    a, b = by_code(old), by_code(new)
    line = old['goal_line']
    actual = resolve_winning_codes(*facts[mid], line)
    before = grade(old['analysis']['pools'], actual)
    after = grade(new['analysis']['pools'], actual)
    check(len(before) == len(after) == 5, '玩法不全')
    out = dict(num=item['num'], id=mid, fid=item['fid'], line=line,
               old_form=old['analysis']['formula_breakdown']['fundamentals']['form_index'],
               fixed_form=new['analysis']['formula_breakdown']['fundamentals']['form_index'],
               old_risk=(old['trap'] or {}).get('trap_score'),
               fixed_risk=(new['trap'] or {}).get('trap_score'),
               max_change=round(max(abs(a[k]-b[k]) for k in a), 6),
               changes={k: after[k]['pick'] for k in POOLS if before[k]['pick'] != after[k]['pick']})
    for pool in ('HAD', 'HHAD'):
        out[pool] = dict(actual=actual[pool], old=[a[pool, c] for c in CODES],
                         fixed=[b[pool, c] for c in CODES],
                         market_top=min(old['analysis']['pools'][pool], key=lambda x: x['odds'])['code'])
    row = dict(line=line, HAD=dict(p=out['HAD']['old']), HHAD=dict(p=out['HHAD']['old']))
    left, right = group_mass(row)
    out['equivalent_gap'] = round(abs(left - right), 6)
    coherent = reconcile(row)
    for k in ('HAD', 'HHAD'):
        out[k]['reconciled'] = coherent[k]['p']
    out['hh_market_weight'] = round(old['fusion']['hhad_weights']['market'], 6)
    return out, before


def sunday_result(item, doc, row, ids):
    match = doc['question']['match']
    check(all(row[key] == match[key] for key in ('homeTeamId', 'awayTeamId', 'matchDate')),
          '体彩球队或比赛日期不符')
    event = read(CAPTURE / (ids[0] + '.json'))
    other = espn_result(event['value'], ids, item['ko'])
    line = doc['analysis']['pools']['HHAD'][0]['goal_line']
    result = confirmed(dict(item, line=line), row, other)
    check(row['poolStatus'] == 'Payout' and result and result[1] is not None, '半全场或让球待核实')
    check(resolve_winning_codes(*result, line)['HAD'] == row['winFlag'], '胜平负与体彩不符')
    return result, dict(teams=match['homeTeam']+' vs '+match['awayTeam'], espn=event['url'],
                        checked_at=event['at'], **other)


def settle_sunday(slip, facts):
    options = {(m['match_id'], k, x['code']): x for m in slip['matches']
               for k, opts in m['analysis']['pools'].items() for x in opts}
    automatic = slip['combos']
    # The extra 3x1 is from the 11:30 written record, separate from automatic combinations.
    extra = dict(key='manual_3x1', cover=None, legs=[options[k] for k in (
        (2043698, 'HHAD', 'A'), (2043699, 'HAD', 'H'), (2043701, 'HAD', 'H'))])
    out = []
    for c in [*automatic, extra]:
        for leg in c['legs']:
            check(leg == options[leg['match_id'], leg['pool'], leg['code']], '组合选项变动')
        p = prod(x['model_prob'] for x in c['legs'])
        odds = prod(x['odds'] for x in c['legs'])
        out.append(dict(**combo(dict(c, at=slip['at']), facts), hit_percent=round(100*p, 2),
                        miss_percent=round(100*(1-p), 2), net_percent=round(100*(p*odds-1), 2)))
    return out


def review():
    night = load_lock()
    saturday = read(ROOT/'reports/saturday-20261226-final.json',
                    'ddcd326ec953a6210f76d691b9c682a4c6912bb2330dfbaac5483cdcbcb4f3ed')
    second = read(STUDY/'round2-shadow-20261227.locked.json',
                  '9e65844c154c3fc9be4e4181868ae2788f67cfc3bf0ecb0ebf9de1f0c6528e0d')
    first = read(STUDY/'round1-shadow-20261227.locked.json', second['original_sha256'])
    ref = night['weekend_ref']
    weekend = read(STUDY/ref['path'], ref['sha256'])
    slip = read(DATA/'sunday-slip-20261227T113057.json',
                '4e85fcf8af30a95cb29c36a2f0b74595528341bdddded87653a9e47fe353a319')
    official = read(CAPTURE/'official-20261228.json')
    rows = {r['matchId']: r for r in official['rows'] if r['matchNumStr'].startswith('周日')}
    check(len(rows) == len(first['matches']) == len(second['matches']) == len(slip['matches']) == 6
          and set(rows) == {r['id'] for r in first['matches']}, '周日比赛覆盖不全')
    facts = {r['id']: tuple(tuple(map(int, r[k].split(':'))) for k in ('ft', 'ht'))
             for r in saturday['games']}
    audit, sunday, slip_grades = [], [], []
    with TemporaryDirectory(dir=DATA) as tmp, closing(sqlite3.connect(
            (DATA/'observations.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
        # Only Saturday 001 was in the Sunday morning corpus. Later imports
        # backfilled the rest. Require all archived probabilities to agree.
        history = Path(tmp) / 'snapshot.sqlite3'
        with closing(sqlite3.connect(history, uri=True)) as copy, copy:
            copy.execute('ATTACH DATABASE ? AS src', ((DATA/'history_5y.sqlite3').as_uri()+'?mode=ro',))
            copy.execute("""CREATE TABLE matches_5y AS SELECT * FROM src.matches_5y
                            WHERE match_date < '2026-12-26' OR match_id=2043681""")
        for item, truth in zip(night['matches'], saturday['games'], strict=True):
            record, g = audit_record(item, forecast(db, item), history, facts)
            check(g == truth['pools'] and truth['id'] == item['id'], '周六终检不一致')
            audit.append(record)
        for i, (x, y, ids) in enumerate(zip(first['matches'], second['matches'], EVENTS, strict=True)):
            mid = x['id']
            check(all(x[k] == y[k] for k in ('id', 'fid', 'num', 'ko', 'low_price'))
                  and x['calibrated'] == y['first'] and x['keep'] == y['live_keep']
                  and (x['risk'] == 'HIGH') == y['high']
                  and x['at'] <= second['created'] < x['ko'], '两轮对照未对齐')
            doc = forecast(db, x)
            facts[mid], result = sunday_result(x, doc, rows[mid], ids)
            record, g = audit_record(x, doc, history, facts)
            check(x['original'] == dict(zip(CODES, record['HAD']['old'])), '胜平负记录不一致')
            audit.append(record)
            sunday.append(dict(**result, id=mid, num=x['num'], fid=x['fid'], pools=g,
                               age_min=doc['review']['age'], goals=doc['analysis']['expected_total_goals']))
            alt = dict(id=mid, num=x['num'], ko=x['ko'], fid=816+i)
            saved = forecast(db, alt)
            check(slip['matches'][i]['match_id'] == mid and saved['analysis'] == slip['matches'][i]['analysis']
                  and saved['question']['cutoff'] == slip['feed'] and slip['at'] < x['ko'], '模拟单原档不符')
            slip_record, slip_grade = audit_record(alt, saved, history, facts)
            check(slip_record['line'] == record['line'], '两档让球变化')
            slip_grades.append(slip_grade)

    by_num = {x['num']: x['id'] for x in audit}
    ticket = {}
    for leg in weekend['user_ticket']['legs']:
        num = leg['match_num']
        code = resolve_winning_codes(*facts[by_num[num]], int(leg['goal_line']))[leg['pool']]
        ticket[num] = leg['pick'][-1] == '胜平负'[CODES.index(code)]
    metrics = {}
    for name, group in [('saturday', audit[:17]), ('sunday', audit[17:]), ('weekend', audit)]:
        metrics[name] = {}
        for pool in ('HAD', 'HHAD'):
            outcomes = [CODES.index(m[pool]['actual']) for m in group]
            metrics[name][pool] = {kind: score([m[pool][kind] for m in group], outcomes)
                                   for kind in ('old', 'fixed', 'reconciled')}
    return dict(official=official['url'], at=official['at'], games=sunday,
                main=summary([g['pools'] for g in sunday]), slip_time=summary(slip_grades),
                sunday_combos=settle_sunday(slip, facts), ticket=ticket,
                previous_combos=[combo(c, facts) for c in night['combos']],
                trials=experiments(first['matches'], second['matches'], facts),
                comparison=metrics, replay=audit)


if __name__ == '__main__':
    print(json.dumps(review(), ensure_ascii=False, allow_nan=False, indent=2))
