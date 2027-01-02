"""Attach the current shortlist and retain the first online batch for each sales day."""
import json
from collections import defaultdict
from contextlib import closing
from datetime import datetime,timedelta
from functools import lru_cache
from . import observatory as obs, fusion, history_db as hdb
from .trap_radar import radar
from .verdict import judge_match, _side_advantages
from .optimizer import evaluate_ticket
from .parlay_builder import build_smart_parlays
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
    had_opts=sorted(m['analysis']['pools'].get('HAD') or [],key=lambda x:-float(x.get('model_prob') or 0))
    top_code=had_opts[0]['code'] if had_opts else ''
    fav_inj_adv,rival_core,own_gk_out,elo_fav_diff=_side_advantages(m,top_code)
    return dict(id=m['match_id'],models={k:{'HAD':v.get('HAD')} for k,v in p.items() if isinstance(v,dict) and v.get('HAD')},
                age_min=round((now-latest).total_seconds()/60,1),block=block,
                hhad_only=hhad_only,trap_level=trap.get('level'),trap_score=trap.get('trap_score'),
                fav_inj_adv=fav_inj_adv,rival_core=rival_core,own_gk_out=own_gk_out,elo_fav_diff=elo_fav_diff,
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


def build_daily_ttg_picks(matches, now):
    """Select top 1-2 highest-concentration fresh TTG double-picks per sales day (376-match verified core)."""
    by_day = defaultdict(list)
    for m in matches:
        r = m.get("review") or {}
        if not r.get("latest") or not r.get("scheduled") or r.get("conflicts"):
            continue
        latest = datetime.fromisoformat(r["latest"])
        if not (latest <= now < min(datetime.fromisoformat(r["scheduled"]), latest + timedelta(hours=24))):
            continue
        flags = (m.get("pool_flags") or {}).get("TTG") or {}
        if flags.get("status") != "Selling":
            continue
        ttg = sorted(
            (o for o in ((m.get("analysis") or {}).get("pools", {}).get("TTG") or [])
             if isinstance(o.get("model_prob"), (int, float)) and float(o.get("odds") or 0) > 1.0),
            key=lambda x: (-float(x["model_prob"]), -float(x.get("ev") or -1.0)),
        )
        if len(ttg) < 2:
            continue
        top2 = ttg[:2]
        top2_prob = round(float(top2[0]["model_prob"]) + float(top2[1]["model_prob"]), 4)
        if top2_prob < 0.44:
            continue
        exp_g = float((m.get("analysis") or {}).get("expected_total_goals") or 2.70)
        rhythm = "偏小防守局" if exp_g <= 2.48 else ("对攻大球局" if exp_g >= 3.20 else "标准 2~3 球集中局")
        avg_ev = round((float(top2[0]["model_prob"]) * float(top2[0]["odds"]) + float(top2[1]["model_prob"]) * float(top2[1]["odds"])) / 2.0 - 1.0, 4)
        nums = sorted(int(o["code"][1:]) for o in top2)
        pair_label = f"{nums[0]}~{nums[1]}{'+' if nums[1] == 7 else ''}球" if nums[1] == nums[0] + 1 else " / ".join(o["label"] for o in top2)
        ext = m.get("external") or {}
        eo = ext.get("ext_odds") or {}
        wx = ext.get("weather") or {}
        lu = ext.get("lineup") or {}
        xg = ext.get("xg_proxy") or {}
        intel_tags = []
        if eo.get("over_under") is not None and eo.get("ext_mu_total") is not None:
            intel_tags.append(f"外盘大小球 {eo['over_under']:g}（均值{eo['ext_mu_total']:.2f}）")
        if xg.get("available") and xg.get("mu_xg") is not None:
            intel_tags.append(f"近3场火力均值 {xg['mu_xg']:.2f}球")
        if wx.get("available") and wx.get("severity") in ("MODERATE", "SEVERE"):
            intel_tags.append(wx.get("label") or "雨风降球")
        if lu.get("confirmed"):
            intel_tags.append("临场首发已确认")
        by_day[m["business_date"]].append(dict(
            match_id=m["match_id"], match_num=m["match_num"], league=m["league"],
            business_date=m["business_date"], kickoff=f"{m['match_date'][5:]} {m['match_time'][:5]}",
            home_team=m["home_team"], away_team=m["away_team"],
            exp_goals=round(exp_g, 2), rhythm=rhythm, pair_label=pair_label,
            single_allowed=bool(flags.get("single")), all_up=bool(flags.get("all_up")),
            top2_prob=top2_prob, miss_prob=round(1.0 - top2_prob, 4), avg_ev=avg_ev,
            intel_tags=intel_tags,
            legs=top2,
        ))
    out = {}
    for day, items in by_day.items():
        items.sort(key=lambda x: (-x["top2_prob"], -x["avg_ev"], x["match_id"]))
        out[day] = items[:2]
    return out


def build_weekend_combos(matches, now):
    """v4.3 focused homepage combos: only zero-overlap Anchor Straight 2x1 and TTG Double-Pick 2x1."""
    eligible = []
    for m in matches:
        r = m["review"]
        latest = datetime.fromisoformat(r["latest"])
        if (latest <= now < min(datetime.fromisoformat(r["scheduled"]), latest + timedelta(hours=24))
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

    combos = []
    used_mids = set()

    # 1. Anchor Straight 2x1 (strictly LEAN_STRAIGHT, no GK out)
    anchor_pairs = []
    for m in eligible:
        verdict = m.get("verdict") or judge_match(m, True)
        inj = (m.get("fundamentals") or {}).get("injuries") or {}
        if verdict.get("stance") != "LEAN_STRAIGHT":
            continue
        if any((inj.get(s + "_summary") or {}).get("key_gk_out") for s in ("home", "away")):
            continue
        rec = verdict.get("recommended")
        if rec and pool_ready(m, rec["pool"]) and 0 < rec["model_prob"] < 1 and rec["odds"] > 1:
            anchor_pairs.append((m, rec))
    anchor_pairs.sort(key=lambda p: (p[1].get("edge", 0.0) * 1.5 + p[1]["model_prob"], p[1]["ev"]), reverse=True)
    if len(anchor_pairs) >= 2:
        chosen = anchor_pairs[:2]
        legs = [o for _, o in chosen]
        ticket = evaluate_ticket(legs, ["2x1"])
        for m_c, _ in chosen:
            used_mids.add(m_c["match_id"])
        combos.append(dict(
            key="anchor_2x1", tag="明朗胜负", title="明朗胜负 · 2串1",
            subtitle="仅限无暗雷或伤停/战力碾压正路，宁缺毋滥",
            pass_types=["2x1"], combined_odds=ticket["effective_odds"],
            return_2yuan=ticket["max_return"], min_return=ticket["min_return"],
            max_return=ticket["max_return"], stake=ticket["stake"], bet_count=ticket["bet_count"],
            hit_prob=ticket["expected_prob"], miss_prob=round(1.0 - ticket["expected_prob"], 4),
            expected_ev=ticket["expected_ev"], cover=None,
            risk_warning="按比赛独立估算，含赔率折损。命中不代表盈利，仅供模拟。",
            legs=legs,
            leg_summaries=[
                dict(match_id=m["match_id"], match_num=m["match_num"], league=m["league"],
                     business_date=m["business_date"], kickoff=f"{m['match_date'][5:]} {m['match_time'][:5]}",
                     home_team=m["home_team"], away_team=m["away_team"],
                     home_rank=m.get("home_rank"), away_rank=m.get("away_rank"),
                     trap=(m.get("trap") or {}).get("level"),
                     stance=(m.get("verdict") or {}).get("badge"),
                     pool=o["pool"], label=o["label"], odds=o["odds"],
                     prob=round(float(o["model_prob"]), 4), ev=round(float(o["ev"]), 4))
                for m, o in chosen
            ],
        ))

    # 2. Core Ace: High-Concentration TTG Double-Pick 2x1 (8 yuan / 4 bets, zero overlap with anchor!)
    ttg_cands = []
    for m in eligible:
        if not pool_ready(m, "TTG"):
            continue
        ttg = sorted(
            (o for o in (m["analysis"]["pools"].get("TTG") or [])
             if isinstance(o.get("model_prob"), (int, float)) and float(o.get("odds") or 0) > 1.0),
            key=lambda x: (-float(x["model_prob"]), -float(x.get("ev") or -1.0)),
        )
        if len(ttg) < 2:
            continue
        top2 = ttg[:2]
        top2_p = float(top2[0]["model_prob"]) + float(top2[1]["model_prob"])
        if top2_p < 0.46:
            continue
        avg_ev = (float(top2[0]["model_prob"]) * float(top2[0]["odds"]) + float(top2[1]["model_prob"]) * float(top2[1]["odds"])) / 2.0 - 1.0
        ttg_cands.append((m, top2, top2_p, avg_ev))
    # Strongly prioritize matches not already used in anchor_2x1
    ttg_cands.sort(key=lambda x: (x[0]["match_id"] not in used_mids, x[2], x[3]), reverse=True)
    if len(ttg_cands) >= 2:
        chosen_ttg = ttg_cands[:2]
        legs_ttg = [o for _, top2, _, _ in chosen_ttg for o in top2]
        ticket = evaluate_ticket(legs_ttg, ["2x1"])
        combos.append(dict(
            key="ttg_2x1", tag="总进球双选", title="王牌总进球双选 · 2串1",
            subtitle="376场实测最耐抽水赛道 · 4注8元复式，与胜负单零重叠",
            pass_types=["2x1"], combined_odds=ticket["effective_odds"],
            return_2yuan=ticket["max_return"], min_return=ticket["min_return"],
            max_return=ticket["max_return"], stake=ticket["stake"], bet_count=ticket["bet_count"],
            hit_prob=ticket["expected_prob"], miss_prob=round(1.0 - ticket["expected_prob"], 4),
            expected_ev=ticket["expected_ev"], cover=None,
            risk_warning="总进球双选 2串1 为 4注8元复式，命中区间见下方，仅供模拟。",
            legs=legs_ttg,
            leg_summaries=[
                dict(match_id=m["match_id"], match_num=m["match_num"], league=m["league"],
                     business_date=m["business_date"], kickoff=f"{m['match_date'][5:]} {m['match_time'][:5]}",
                     home_team=m["home_team"], away_team=m["away_team"],
                     home_rank=m.get("home_rank"), away_rank=m.get("away_rank"),
                     trap=(m.get("trap") or {}).get("level"),
                     stance="总进球集中",
                     pool="TTG",
                     label=" + ".join(f"{o['label']}@{o['odds']:.2f}" for o in top2),
                     odds=round(sum(o["odds"] for o in top2) / 2.0, 2),
                     prob=round(top2_p, 4), ev=round(avg_ev, 4))
                for m, top2, top2_p, avg_ev in chosen_ttg
            ],
        ))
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
    ttg_picks=build_daily_ttg_picks(data['matches'],now) if (fresh and not meta.get('reason')) else {}
    smart_parlays=build_smart_parlays(data['matches'],now) if (fresh and not meta.get('reason')) else []
    data['decision']=dict(version=VERSION,days=by_day,stats=totals,evaluation=evaluation,
                          fusion_spec=fusion_spec,archive_5y=hdb.get_archive_summary(),
                          weekend_combos=weekend_combos,ttg_picks=ttg_picks,smart_parlays=smart_parlays)
    return data

