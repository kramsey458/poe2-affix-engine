"""Backward planning for a single reforge of replaceable slots on a spare rare."""
from base_pools import excludes
from floor_audit import mark_class

LIMIT_SOURCE = 'https://exilewise.com/poe2/reforging'
BENCH_SOURCE = 'https://poe2db.tw/us/Forgemarks'


def batch(c, data, targets):
    """All selected tiers must be in the actual ordinary pool.

    Select one grade per side so a swap of the two replacements on that side
    cannot change its minimum. Avoid relying on below-floor family exceptions.
    """
    kind = mark_class(data['slot'])
    level = data['level']
    if not kind or not targets:
        return
    available = [(name, floor, url) for name, classes, floor, url in c.execute(
        "select name,classes,modifier_floor,source from league_materials where operation='replace'")
        if kind in classes.split() and (floor is not None or level <= 64)]
    blocked = excludes(data['base_id'])
    plans = []
    for side in 'PS':
        wanted = [m for m in targets if m['side'] == side]
        if not wanted:
            continue
        for m in wanted:
            if (m['pool'] != 'normal' or m['level'] > level or
                    (side, m['family'], m['level'], m['name']) in blocked):
                return
        floor_limit = min(m['level'] for m in wanted)
        grades = [x for x in available if (x[1] or 0) <= floor_limit]
        if not grades:
            return
        name, floor, link = max(grades, key=lambda x: x[1] or 0)
        plans.append(dict(name=name, side=side, count=len(wanted), floor=floor, link=link,
                          targets=wanted, alternatives=[x[0] for x in grades if x[0] != name]))
    return plans


def compatible_filler(c, data, mods, side):
    """A legal example of a disposable family, never a required tier."""
    blocked = {f for m in mods for f in m['family'].split('/')}
    excluded = excludes(data['base_id'])
    for family, level, name, effect in c.execute(
        """select family,level,name,effect from game_data
           where slot=? and pool='normal' and side=? and level<=? and effect!=''
           order by level,name""", (data['slot'], side, data['level'])):
        if not blocked.intersection(family.split('/')) and (side,family,level,name) not in excluded:
            yield family, name, effect
            blocked.update(family.split('/'))


def equivalent(c, data, mods):
    """Keep every selected tier. Let an ordinary affix supply the same stat without its source tag."""
    if data['rarity'] != 'rare' or data['flags'] or not data['complete']:
        return
    from source_plan import route
    replacements = []
    targets = []
    for m in mods:
        if m['tags'] in (['fractured'], ['desecrated']) and m['pool'] == 'normal' and m['level'] <= data['level']:
            replacements.append(m['tags'][0] + ' ' + m['name'])
            targets.append(dict(m, tags=[]))
        else:
            targets.append(m)
    if not replacements:
        return
    result = route(c, data, targets)
    if result['gaps']:
        return
    label = 'Match the stats without the original tags'
    note = ('Use ordinary rolls for ' +
            ', '.join(replacements) + '. Ordinary rolls lose any fracture protection. Exact values may differ.')
    result.update(title=label, substitution=note, equivalent=True, risk=note+' '+result['risk'])
    return result
