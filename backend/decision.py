"""One daily direction. Hard-vetoes trap matches so recommendation and radar never collide."""
from collections import Counter
from math import isfinite

VERSION = 'daily-4.3.0'
LABELS = ['主胜','平局','客胜']


def distribution(p):
    return (isinstance(p,(tuple,list)) and len(p)==3
            and all(isinstance(x,(float,int)) and isfinite(x) and 0<=x<=1 for x in p)
            and abs(sum(p)-1)<=0.00021)


def assess(r):
    item = dict(id=r['id'], reason=r.get('block',''))
    if item['reason']:
        return item
    if r.get('hhad_only'):
        item['reason'] = '官方未开单胜平负（仅开让球盘）'
        return item
    def probs(name):
        return r['models'].get(name,{}).get('HAD')
    has_fusion = distribution(probs('fusion'))
    p = probs('fusion') if has_fusion else probs('original')
    market,check = probs('market'), probs('penaltyblog')
    age = r.get('age_min')
    if not distribution(p) or not distribution(market):
        item['reason']='缺有效胜平负概率'
    elif not isinstance(age,(int,float)) or not isfinite(age) or age<0:
        item['reason']='更新时间异常'
    elif age>1440:
        item['reason']='赔率超过 24 小时未更新'
    elif r.get('conflict'):
        item['reason']='赛前证据有冲突'
    else:
        order = sorted(range(3),key=p.__getitem__,reverse=True)
        i,j = order[:2]
        k = market.index(max(market))
        edge = p[i] - market[i]
        item.update(index=i, alt=j, p=p[i], runner=p[j], base=market[k], bi=k,
                    corroborated=False, check=None)
        if distribution(check):
            t = check.index(max(check))
            item.update(check=t,corroborated=(t==i and check.count(check[t])==1))
        if has_fusion:
            so_p, st_p = probs('same_odds'), probs('strength_5y')
            same_dir = so_p.index(max(so_p)) if distribution(so_p) and so_p.count(max(so_p))==1 else None
            str_dir = st_p.index(max(st_p)) if distribution(st_p) and st_p.count(max(st_p))==1 else None
            item.update(source='fusion', same_dir=same_dir, strength_dir=str_dir, edge=round(edge, 6))
            if str_dir is not None:
                item.update(check=str_dir, check_source='strength_5y', corroborated=(str_dir==i))
            elif item['check'] is not None:
                item.update(check_source='penaltyblog')
        price = None
        if r.get('odds'):
            cand_price = r['odds'].get('HDA'[i])
            if isinstance(cand_price,(float,int)) and isfinite(cand_price) and cand_price>1:
                price = cand_price
                item.update(odds=price,need=1/price)
        trap_level = r.get('trap_level')
        trap_score = int(r.get('trap_score') or 0)
        fav_inj_adv = float(r.get('fav_inj_adv') or 0.0)
        rival_core = int(r.get('rival_core') or 0)
        own_gk_out = bool(r.get('own_gk_out'))
        elo_fav_diff = float(r.get('elo_fav_diff') or 0.0)
        ev_top = (p[i] * price - 1.0) if price is not None else -1.0
        inj_exempt = (
            has_fusion and not own_gk_out and fav_inj_adv >= 2.0 and rival_core >= 3
            and p[i] >= 0.58 and ev_top >= -0.08
        )
        if trap_level == 'HIGH':
            item['reason'] = '触发高危暗雷，一票否决正路（已转入避雷反搏）'
        elif trap_level == 'MEDIUM' and not (trap_score <= 25 and inj_exempt):
            item['reason'] = '热门赔率偏热无优势，观望不买正路'
        elif has_fusion and price is not None and price < 1.50 and edge <= -0.015 and not inj_exempt:
            item['reason'] = '低赔蚊子肉抽水重且模型看衰，放弃不买'
        elif inj_exempt and trap_level == 'MEDIUM':
            item['mode'] = 'injury_dominance'
        elif (has_fusion and price is not None and 1.50 <= price <= 1.95
              and i == k and market.count(market[k]) == 1
              and p[i] >= .51 and p[i] - p[j] >= .14 - 1e-9
              and elo_fav_diff >= 150.0 and item.get('check_source') == 'strength_5y' and item.get('corroborated')):
            item['mode'] = 'strong_fundamental'
        elif (has_fusion and price is not None and 1.58 <= price <= 2.45
              and p[i] >= .45 and p[i] - p[j] >= .10 - 1e-9 and edge >= .018
              and (item.get('corroborated') or item.get('same_dir') == i)):
            item['mode'] = 'value_edge'
        elif i!=k or market.count(market[k])!=1:
            item['reason']='模型与市场没有唯一共同方向'
        elif p[i]<.55:
            item['reason']='最高概率未到 55%'
        elif p[i]-p[j]<.15-1e-9:
            item['reason']='前两项相差不足 15 个百分点'
        if has_fusion:
            item['conviction'] = round(p[i] + 1.5 * max(0.0, edge) + (0.04 if inj_exempt else 0.0), 6)
    return item


def choose(rows):
    counts=Counter(r['id'] for r in rows)
    items=[assess(r if counts[r['id']]==1 else dict(r,block='重复编号')) for r in rows]
    eligible=sorted((x for x in items if not x['reason']),key=lambda x:(-x.get('conviction', x['p']),-x['p'],x['id']))
    market=max((x for x in items if 'base' in x),key=lambda x:(x['base'],-x['id']),default=None)
    pick=eligible[0] if eligible else None
    shadow=next((x for x in eligible if x['corroborated']),None)
    def ref(x,index='index'):
        return [x['id'],x[index]] if x else None
    return dict(pick=pick, total=len(rows), qualified=len(eligible),
                calls=dict(main=ref(pick),market=ref(market,'bi'),shadow=ref(shadow)),
                skipped=[dict(id=x['id'],reason=x['reason'] or '达标，顺位排后')
                         if x.get('mode') == 'value_edge' else
                         dict(id=x['id'],reason=x['reason'] or '达标，首位概率较低或同分排后')
                         for x in items if x is not pick])


def result(ft):
    h,a=map(int,ft.split(':'))
    if min(h,a)<0:
        raise ValueError('无效比分')
    return 0 if h>a else 1 if h==a else 2

