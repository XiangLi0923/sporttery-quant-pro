"""Offline pre-match diagnostics. Keep form, venue and direct meetings separate."""
from datetime import datetime
from statistics import mean


def profile(games, before, league=None, home=None, limit=10):
    """All goals, shots and margin from the selected team's perspective."""
    cutoff = datetime.fromisoformat(before)
    history = sorted((g for g in games if g['complete']
                      and datetime.fromisoformat(g['at']) < cutoff
                      and (league is None or g['league']==league)
                      and (home is None or g['home']==home)), key=lambda g:datetime.fromisoformat(g['at']))
    if len({g['id'] for g in history})!=len(history):
        raise ValueError('duplicate match')
    selected = history[-limit:]
    if not selected:
        return None
    gf = [g['gf'] for g in selected]
    ga = [g['ga'] for g in selected]
    margins = [a-b for a,b in zip(gf,ga)]
    result = dict(n=len(gf), wins=sum(d>0 for d in margins), draws=margins.count(0),
                  losses=sum(d<0 for d in margins), gf=sum(gf), ga=sum(ga),
                  win2=sum(d>=2 for d in margins), loss2=sum(d<=-2 for d in margins),
                  peak_share=max(gf)/sum(gf) if sum(gf) else None,
                  other_mean=(sum(gf)-max(gf))/(len(gf)-1) if len(gf)>1 else None,
                  mean_goals=mean(gf))
    for field in ('shots','on_target','against','against_on_target','scored_penalties'):
        result[field] = sum(g[field] for g in selected) if all(g.get(field) is not None for g in selected) else None
    return result


def player_line(summary, team_id, player_id):
    # Substitution text can also name the player in a teammate's row.
    rows = [p for r in summary['rosters'] if r['team']['id']==team_id
            for p in r['roster'] if p['athlete']['id']==player_id]
    if len(rows)!=1:
        raise ValueError('player unconfirmed')
    p = rows[0]
    if not (p['starter'] or p['subbedIn']):
        raise ValueError('did not play')
    data = {s['name']:int(s['value']) for s in p['stats']}
    return [int(p['starter']),data['totalShots'],data['shotsOnTarget'],data['totalGoals'],data['goalAssists']]


def performance(summary, team_id):
    teams = summary['boxscore']['teams']
    stats = {t['team']['id']:{item['name']:int(item['displayValue']) for item in t['statistics']
                              if item['name'] in ('totalShots','shotsOnTarget')} for t in teams}
    if len(stats)!=2 or team_id not in stats:
        raise ValueError('team mismatch')
    own = stats.pop(team_id)
    rival = next(iter(stats.values()))
    # The box score penaltyKickGoals can be zero despite two documented penalties.
    goals = [e for e in summary.get('keyEvents',[]) if e['type']['text']=='Penalty - Scored']
    count = None
    if summary.get('keyEvents') and all(e.get('team',{}).get('id') for e in goals):
        count = sum(e['team']['id']==team_id for e in goals)
    return dict(shots=own['totalShots'],on_target=own['shotsOnTarget'],
                against=rival['totalShots'],against_on_target=rival['shotsOnTarget'],
                scored_penalties=count)


def legacy_feature(ft):
    """Reproduce the pre-fix input order with the corrected reader, for audits only."""
    return dict(ft, eachHomeAway=ft.get('last'), eachSameHomeAway=ft.get('eachHomeAway'),
                last=ft.get('sameHomeAway'), sameHomeAway=ft.get('eachSameHomeAway'))


def compare_inputs(feature):
    """Return (pre-fix, corrected) without modifying the archived input."""
    from backend.quant_engine import _extract_fundamental_signals
    old = dict(feature, feature=legacy_feature(feature.get('feature') or {}))
    return _extract_fundamental_signals(old), _extract_fundamental_signals(feature)
