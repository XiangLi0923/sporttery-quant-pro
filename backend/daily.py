"""Attach the current shortlist and retain the first online batch for each sales day."""
import json
from collections import defaultdict
from contextlib import closing
from datetime import datetime,timedelta
from functools import lru_cache
from . import observatory as obs, fusion, history_db as hdb
from .trap_radar import radar
from .verdict import judge_match
from .optimizer import evaluate_ticket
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
    hhad_only=bool(review.get('hhad_only') or m['pool_flags']['HAD']['status']!='Selling')
    primary_pool='HHAD' if hhad_only else 'HAD'
    status=m['pool_flags'][primary_pool]['status']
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
    if check and ko.date().isoformat()>'2026-10-21' and not hhad_only:
        p['penaltyblog']={'HAD':check}
    trap=m.get('trap') or {}
    return dict(id=m['match_id'],models={k:{'HAD':v.get('HAD')} for k,v in p.items() if isinstance(v,dict) and v.get('HAD')},
                age_min=round((now-latest).total_seconds()/60,1),block=block,
                hhad_only=hhad_only,trap_level=trap.get('level'),trap_score=trap.get('trap_score'),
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
    """Coherent, stance-aligned, cross-combo de-duplicated combinations. Never force bad picks."""
    eligible = []
    for m in matches:
        r = m["review"]
        latest = datetime.fromisoformat(r["latest"])
        if (latest <= now < min(datetime.fromisoformat(r["scheduled"]), latest+timedelta(hours=24))
                and not r.get("conflicts") and m.get("fusion")):
            eligible.append(m)

    def pool_ready(m, pool):
        flags = m["pool_flags"].get(pool) or {}
        if flags.get("status") != "Selling" or not flags.get("all_up"):
            return False
        if pool == "HHAD":
            if not m["fusion"].get("hhad_weights"):
                return False
            ticks = (m.get("odds_history") or {}).get("hhadList") or []
            if ticks and not timedelta(0) <= now - obs.stamp(ticks[-1]) < timedelta(hours=24):
                return False
        return True

    def candidates(m, mode):
        verdict = m.get("verdict") or judge_match(m, True)
        stance = verdict.get("stance")
        trap = m.get("trap") or {}
        inj = (m.get("fundamentals") or {}).get("injuries") or {}
        gline = int(m.get("goal_line") or 0)

        # Mode 1: Anchor straight parlay -> strictly LEAN_STRAIGHT matches, aligned with favored winner!
        if mode == "anchor":
            if stance != "LEAN_STRAIGHT" or any((inj.get(s+"_summary") or {}).get("key_gk_out") for s in ("home", "away")):
                return
            rec = verdict.get("recommended")
            if rec and pool_ready(m, rec["pool"]) and 0 < rec["model_prob"] < 1 and rec["odds"] > 1:
                yield rec
            return

        # Mode 2: Counter-trap / Handicap value -> strictly HHAD pool, NEVER bet against our own LEAN_STRAIGHT pick!
        if mode == "value":
            if not pool_ready(m, "HHAD"):
                return
            if stance == "FADE_UPSET":
                anti = verdict.get("counter")
                if anti and anti.get("pool") == "HHAD" and 0 < anti["model_prob"] < 1 and anti["odds"] > 1:
                    yield anti
                return
            rec_code = (verdict.get("recommended") or {}).get("code") if stance == "LEAN_STRAIGHT" else None
            for o in m["analysis"]["pools"].get("HHAD") or []:
                if not 0 < o["model_prob"] < 1 or o["odds"] <= 1.35:
                    continue
                # Never pick (-1)让负 on a match we endorse for Home Win, nor (+1)让胜 on Away Win
                if rec_code == "H" and gline < 0 and o["code"] == "A":
                    continue
                if rec_code == "A" and gline > 0 and o["code"] == "H":
                    continue
                if o["model_prob"] >= 0.36 and (o.get("edge", 0.0) >= -0.005 or stance == "HHAD_ONLY"):
                    yield o
            return

        # Mode 3: High-odds upset / narrow-margin -> non-straight matches with concrete upset/margin signal
        if mode == "upside":
            if stance == "LEAN_STRAIGHT":
                return
            for pool in ("HAD", "HHAD"):
                if not pool_ready(m, pool):
                    continue
                for o in m["analysis"]["pools"].get(pool) or []:
                    if not 0 < o["model_prob"] < 1 or o["odds"] < 1.90:
                        continue
                    cold = (stance == "FADE_UPSET" and (
                        (pool == "HAD" and o["code"] == "D") or
                        (pool == "HHAD" and verdict.get("counter") and o["code"] == verdict["counter"]["code"])
                    ))
                    narrow = (pool == "HHAD" and o["code"] == "D" and abs(gline) >= 1
                              and (m["fusion"].get("btts_index", 0) > .50 or o.get("edge", 0) >= 0.005))
                    edge_val = inj.get("net_home_advantage", 0)
                    advantage = abs(edge_val) >= 1 and o["code"] == ("H" if edge_val > 0 else "A")
                    pos_edge = o.get("edge", 0.0) >= 0.015 and o["model_prob"] >= 0.24
                    if cold or narrow or advantage or pos_edge:
                        yield o

    def _pack(key,tag,title,subtitle,pair):
        legs = [o for _, o in pair]
        passes = [f"{len(legs)}x1"]
        ticket = evaluate_ticket(legs, passes)
        cover = evaluate_ticket(legs, ["3x4"]) if len(legs) == 3 else None
        return dict(
            key=key,tag=tag,title=title,subtitle=subtitle,pass_types=passes,
            combined_odds=ticket["effective_odds"],return_2yuan=ticket["max_return"],
            hit_prob=ticket["expected_prob"],miss_prob=round(1-ticket["expected_prob"],4),
            expected_ev=ticket["expected_ev"],cover=cover,
            risk_warning="按比赛独立估算，含赔率折损。命中不代表盈利，仅供模拟。",
            legs=legs,
            leg_summaries=[
                dict(match_id=m['match_id'],match_num=m['match_num'],league=m['league'],
                     business_date=m['business_date'],kickoff=f"{m['match_date'][5:]} {m['match_time'][:5]}",
                     home_team=m['home_team'],away_team=m['away_team'],
                     home_rank=m.get('home_rank'),away_rank=m.get('away_rank'),
                     n_eff=(m['fusion']['same_odds_detail'].get('hhad_same_line',{})
                            if o['pool']=='HHAD' else m['fusion']['same_odds_detail']).get('n_eff',0),
                     trap=(m.get("trap") or {}).get("level"),
                     stance=(m.get("verdict") or {}).get("badge"),
                     pool=o['pool'],label=o['label'],odds=o['odds'],
                     prob=round(float(o['model_prob']),4),ev=round(float(o['ev']),4))
                for m,o in pair
            ],
        )

    combos = []
    used_counts = defaultdict(int)
    for mode, size, tag, title, subtitle in (
        ("anchor", 2, "正路稳胆", "正路精选 · 2串1", "仅限无暗雷正路场次，宁缺毋滥"),
        ("value", 2, "受让与让球价值", "反搏受让 / 让球价值 · 2串1", "同场不与正路互搏，优先未重复场次"),
        ("upside", 3, "冷门与卡盘博弈", "3串1 与 3串4 对照", "防冷受让、卡盘让平或正边际高赔"),
    ):
        def opt_rank(o):
            return (o.get("edge", 0.0) * 1.5 + o["model_prob"], o["ev"]) if mode == "anchor" else (o["ev"], o["model_prob"])
        raw_pairs = [(m, max(candidates(m, mode), key=opt_rank, default=None)) for m in eligible]
        # Cross-combo de-duplication: strongly prefer matches not yet used in earlier combos, and cap <= 2 uses
        valid_pairs = [p for p in raw_pairs if p[1] and used_counts[p[0]["match_id"]] < 2]
        valid_pairs.sort(key=lambda p: (-used_counts[p[0]["match_id"]], *opt_rank(p[1])), reverse=True)
        if len(valid_pairs) >= size:
            chosen = valid_pairs[:size]
            for m_chosen, _ in chosen:
                used_counts[m_chosen["match_id"]] += 1
            combos.append(_pack(f"{mode}_{size}x1",tag,title,subtitle,chosen))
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
            active_sell = (m['pool_flags']['HAD']['status']=='Selling' or m['pool_flags']['HHAD']['status']=='Selling')
            if fresh and active_sell and now < datetime.fromisoformat(m['review']['scheduled']):
                m['trap']=radar(m)
            m['verdict']=judge_match(m, fresh and active_sell and now < datetime.fromisoformat(m['review']['scheduled']))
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

