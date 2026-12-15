"""Conditional ledger for a flask, charm or jewel route. Read only, standard library only.

    ledger(c, item, route, marks) -> {steps, finish, costs, notes}
    step = {step, materials, basis, chance:{lo,hi}, given_side:null|{lo,hi}, cumulative:{lo,hi}}

Every bound comes from the pinned ordinary pool at the pasted item level (craft_loop.load_pool).
A row with no usable weight may weigh anything, so it widens the bound instead of being guessed.
Which side a random addition picks is not pinned: an addition that may land on either side is
bounded by the envelope of the two side pools, and one that needs a single side has lower bound 0.
Everything else (which line a removal, a fracture, a reveal or a corruption takes; any addition
whose needed set depends on earlier results) stays [0, 1]. Values inside a tier are not priced.
"""
from base_pools import excludes
from craft_loop import ONE, UNKNOWN, ZERO, bounds, combine, envelope, estimate, load_pool, scale
from source_odds import accepts

SIDE = {'P': 'prefix', 'S': 'suffix'}
NOTES = ('Bounds use the pinned ordinary pool at the pasted item level. A lower item level changes the pool.',
         'A tier counts as a hit when it is the pasted tier or a higher tier of the same line. The value inside a tier is not priced.',
         'Costs are per finished item on a repeated path: each material is weighted by how often its step is reached. '
         'The bases used up by missed attempts are not counted as a material.')


def target(row, accepted):
    """Mark payload for one wanted line: side, family and the tier identities that count as a hit."""
    return dict(side=row['side'], family=row['family'],
                accepted=[dict(level=r['level'], name=r['name'], effect=r['effect']) for r in accepted])


def _side(rows, mods, side, held=()):
    """Bound on hitting one of mods, given the addition lands on this side. None: no pinned row is a hit."""
    locked = {f for m in held for f in (m['family'] or '').split('/')}
    want = [m for m in mods if m['side'] == side]
    pool = [(any(accepts(m, r[:5]) for m in want), r[5]) for r in rows
            if r[0] == side and not locked.intersection(r[1].split('/'))]
    if want and not any(hit for hit, _ in pool):
        return None
    return combine(pool, {True: ONE}) if want and pool else ZERO


def _chance(rows, spec):
    """(chance, given_side, basis, exact pair product or None)."""
    if not spec:
        return UNKNOWN, None, 'No pinned rate for this step.', None
    mods = spec['mods']
    if spec['kind'] == 'any':
        parts = {s: _side(rows, mods, s) for s in SIDE}
        if any(v is None for v in parts.values()):
            return UNKNOWN, None, 'No exact ordinary tier weight for a needed line.', None
        sides = sorted({m['side'] for m in mods})
        if len(sides) == 2:
            return (envelope(parts.values()), None, 'Accepted tiers of any needed line. The side of the addition is not '
                    'pinned, so the bound spans the prefix pool and the suffix pool.', None)
        return ((ZERO[0], parts[sides[0]][1]), parts[sides[0]], f'Accepted tiers in the {SIDE[sides[0]]} pool. The chance '
                'of selecting that side is unknown.', None)
    # 'missing': the addition lands on the one empty side. Which line is missing is the first hit's result.
    cases, pair = [], []
    for m in mods:
        others = [o for o in mods if o is not m]
        here, first = _side(rows, [m], m['side'], others), [_side(rows, [o], o['side']) for o in others]
        if here is None or any(v is None for v in first):
            return UNKNOWN, None, 'No exact ordinary tier weight for a needed line.', None
        cases.append(here)
        if len(first) == 1:
            pair.append(scale(first[0], here))
    return (envelope(cases), None, 'Accepted tiers of the missing line in the remaining pool of the empty side. Which line '
            'is missing depends on the earlier hit, so the bound spans both cases.', envelope(pair) if len(pair) == 2 else None)


def ledger(c, item, route, marks):
    """marks: [(zero-based step index, material, count, spec or None)] for every step that spends a material."""
    blocked = excludes(item['base']['base_id'])
    rows = [r for r in load_pool(c, item['slot'], item['ilvl']) if r[:4] not in blocked]
    if item['slot']=='Mana_Flasks':rows=[row for row in rows if row[1]!='FlaskHealsOthers']
    rates, lines, notes = [], [], list(NOTES)
    blind = not any(r[5] for r in rows)
    if blind:
        notes.insert(0, f"The pinned snapshot holds no usable ordinary weight for {item['slot'].replace('_', ' ')}. Every "
                        'pool bound is therefore [0, 1]. The ledger keeps the step structure and tightens once weights are pinned.')
    for idx, material, count, spec in marks:
        p, side, why, pair = _chance(rows, spec)
        if blind and spec:
            why = 'No pinned ordinary weight for this class, so the bound is [0, 1]. ' + why
        rates.append((p, pair))
        lines.append(dict(step=idx, materials={material: count}, basis=why, chance=bounds(p),
                          given_side=bounds(side) if side else None))
    # A pair of opposite sides: side selection cancels. P(prefix first)·a·b' + P(suffix first)·b·a' lies between the two products.
    exact = (len(rates) > 1 and marks[0][3] and marks[0][3]['kind'] == 'any'
             and len(marks[0][3]['mods']) == 2 and rates[1][1]) or None
    prob, tails = ONE, []
    for i, (p, _) in enumerate(rates):
        prob = exact if exact and i == 1 else scale(prob, p)
        lines[i]['cumulative'] = bounds(prob)
    if exact and exact != UNKNOWN:
        notes.append('The first two steps accept either order. The side of the first addition cancels out of their joint '
                     'chance, so the cumulative bound after the second step is tighter than the product of the two step bounds.')
    tail = ONE
    for i in range(len(rates) - 1, -1, -1):   # step i is paid 1 / P(i..end) times per finished item
        tail = scale(rates[i][0], tail)
        tails.append(tail)
    tails.reverse()
    if exact:
        tails[0] = scale(exact, tails[2] if len(rates) > 2 else ONE)
    partial = not route['result'].startswith(('Every pasted explicit line', 'No explicit line'))
    finish = None if partial or not rates else bounds(prob)
    costs = None
    if finish and prob[0]:
        costs = estimate(prob, {})
        costs['expected'] = {}
        for (idx, material, count, _), t in zip(marks, tails):
            old = costs['expected'].get(material, dict(lo=0.0, hi=0.0))
            costs['expected'][material] = dict(lo=old['lo'] + float(count / t[1]), hi=old['hi'] + float(count / t[0]))
    elif finish:
        notes.append('No cost: the lower bound of the finish chance is 0, so the spend per finished item has no upper bound.')
    if partial:
        notes.append('No finish chance: the route does not reproduce the pasted item.')
    return dict(steps=lines, finish=finish, costs=costs, notes=notes)
