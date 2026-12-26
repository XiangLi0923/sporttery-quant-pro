"""Official, pre-cutoff snapshots only. Never infer availability from a result."""
import math


def _summary(players, standing):
    merged = {}
    for player in players:
        name = str(player.get("name") or "").strip()
        no = str(player.get("no", "")).strip()
        if not name:
            continue
        item = merged.setdefault((name.casefold(), no), dict(player, name=name, no=no))
        for field in ("apps", "starts"):
            item[field] = max(0, int(item.get(field) or 0), int(player.get(field) or 0))
        kinds = item.get("kind", "") + player.get("kind", "")
        item["kind"] = "+".join(k for k in ("伤停", "停赛") if k in kinds)
        item["pos"] = item.get("pos") or player.get("pos") or ""

    played = max(6, int((standing or {}).get("played") or 0),
                 max((p["apps"] for p in merged.values()), default=0))
    groups = dict(core=[], rotation=[], ghost=[])
    loss = 0.
    for p in merged.values():
        starts, apps = p["starts"], p["apps"]
        rate = min(1., starts / played)
        group = ("ghost" if starts == 0 and apps <= 2 else
                 "core" if rate >= .5 or starts >= 8 else "rotation")
        gk = rate >= .5 and ("门" in p["pos"] or "GK" in p["pos"].upper())
        position = 1.40 if gk else 1.15 if any(t in p["pos"] for t in ("前锋", "中场")) else 1.08
        usage = rate + .25 * min(1., max(0, apps - starts) / played)
        weight = 0. if group == "ghost" else usage * position * (1.08 if "停赛" in p["kind"] else 1.)
        p.update(start_rate=rate, key_gk=gk, weight=weight, tier=group)
        groups[group].append(p)
        loss += weight
    return list(merged.values()), dict(**groups, team_played=played, impact_score=loss,
        ghost_count=len(groups["ghost"]), key_gk_out=any(p["key_gk"] for p in groups["core"]))


def injury_impact(detail=None, tables=None):
    roster = (detail or {}).get("injuries") or {}
    result = {"available": all(isinstance(roster.get(s), list) for s in ("home", "away"))
              and roster.get("available", True) and bool(roster.get("home") or roster.get("away"))}
    raw = unique = ghosts = 0
    titles = []
    for side, label in (("home", "主队"), ("away", "客队")):
        players = roster.get(side) or []
        items, group = _summary(players, (tables or {}).get(side))
        result[side], result[side + "_summary"] = items, group
        raw += len(players)
        unique += len(items)
        ghosts += group["ghost_count"]
        if items:
            team = items[0].get("team") or label
            titles.append(f"{team}核心{len(group['core'])}人，剔除{group['ghost_count']}人")
    delta = result["away_summary"]["impact_score"] - result["home_summary"]["impact_score"]
    return dict(**result, total=unique, total_raw=raw, total_effective=unique-ghosts,
                duplicate_filtered=raw-unique, ghost_filtered=ghosts,
                net_home_advantage=max(-4., min(4., delta)) if result["available"] else 0.,
                headline=" · ".join(titles) if result["available"] else "缺完整伤停快照，未调整")


def adjustments(impact, weight=1.):
    if not impact.get("available") or not weight:
        return 0., 0.
    w = min(1., max(0., float(weight)))
    delta = impact["net_home_advantage"]

    def change(sign, opponent):
        factor = math.exp(sign * .014 * delta)
        if impact[opponent + "_summary"]["key_gk_out"]:
            factor *= 1.025
        return w * (max(.93, min(1.07, factor)) - 1.)
    return change(1, "away"), change(-1, "home")
