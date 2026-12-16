"""Click by click guide on top of `craft_policy`: what to do next, and what to do after a miss.

This module turns a request into a solved policy, and a policy into plain facts for the
interface. It adds no game claims. Every sentence it returns is computed from the solved
model, the published currency text in data/currency.json, or the request itself.
"""
from collections import Counter, OrderedDict, defaultdict
from threading import Lock
import math
import re

import craft_policy as cp
import whole_item
from mdp_planner import _load_weighted_pool

# How dear a click feels to the player. These are preferences. They are not prices.
STEPS = [('plentiful', 'Plentiful', .2), ('common', 'Common', 1.), ('uncommon', 'Uncommon', 4.),
         ('scarce', 'Scarce', 15.), ('precious', 'Precious', 60.)]
VALUE = {key: value for key, _, value in STEPS}
CODE = {'missing': cp.ABSENT, 'have': cp.HELD, 'low': cp.LOW, 'crafted': cp.CRAFTED, 'locked': cp.FRACTURED}
WORD = {cp.ABSENT: 'missing', cp.HELD: 'have', cp.LOW: 'low', cp.CRAFTED: 'crafted', cp.FRACTURED: 'locked',
        cp.SEALED: 'locked'}
GRADES = ('', 'Greater ', 'Perfect ')
SIDES = cp.SIDES
MAX_SOLVED = 12
ENDGAME = 80              # Area level of a tier 16 map. Assumed for items of level 65 and up, where every listed currency drops.
REPLAYS, REPLAY_CLICKS = (40, 400), 240000      # Fewest and most replays, and the clicks to aim for in one request.
REPLAY_LIMIT = 25000      # Mean clicks per craft above which a replay would take minutes.
_solved, _lock = OrderedDict(), Lock()


def default_step(name, drop_level):
    """Starting scarcity: the grade of the orb and the listed drop level, nothing else."""
    if name == cp.BASE:
        return 'common'
    if name.startswith('Omen'):
        return 'uncommon' if drop_level <= 1 else 'scarce' if drop_level < 80 else 'precious'
    if 'Essence' in name or 'Alloy' in name:
        return {'Lesser': 'common', 'Essence': 'uncommon', 'Greater': 'scarce'}.get(name.split()[0], 'precious')
    if name == cp.FRACTURE:
        return 'scarce'
    if name == cp.ANNUL:
        return 'uncommon'
    grade = 2 if name.startswith('Perfect') else 1 if name.startswith('Greater') else 0
    opener = 'Transmutation' in name or 'Augmentation' in name
    return STEPS[grade + (0 if opener else 1)][0]


def short(effect):
    """Stat text with its numbers replaced, so one label covers every tier that counts."""
    number = r'[+-]?\(?[+-]?\d[\d.]*(?:\s*[—–-]\s*[+-]?\d[\d.]*)?\)?'
    text = re.sub(number, lambda m: ('+' if m.group().startswith('+') else '') + '#', effect)
    return re.sub(r'#(?: to #)+', '#', text)


def essences(c, slot, ilvl, goals):
    """Every essence whose guaranteed line equals an ordinary tier that meets a target.

    The text has to match the ordinary tier exactly. Sharing a family is not enough."""
    out = []
    rows = c.execute("""SELECT name,family,side,effect,level,pool,count(*) OVER (PARTITION BY name) AS n
        FROM (SELECT DISTINCT name,family,side,effect,level,pool FROM game_data
              WHERE slot=? AND pool IN ('essence','perfect_essence') AND name NOT LIKE '%Infinite%')""", (slot['slot'],))
    for r in rows:
        goal = goals.get(r['family'])
        if r['n'] != 1 or not goal or goal['side'] != r['side'] or r['level'] > ilvl:
            continue
        tiers = next(f['tiers'] for f in slot['families'] if f['family'] == r['family'])
        match = next((t for t in tiers if goal['level'] <= t['level'] <= ilvl
                      and t['effect'].casefold() == r['effect'].casefold()), None)
        if match:
            out.append((r['name'], r['family'], match['level'], r['pool'] == 'essence', r['level']))
    return sorted(out, key=lambda e: (e[1], e[2], e[0]))


def number(payload, key, default, low, high):
    value = payload.get(key, default)
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{key} must be a number from {low} to {high}.')
    return value


def toolbox(payload, ilvl, found):
    """Every currency the guide may spend, with its scarcity and the reason it is on or off."""
    options = payload.get('toolbox') or {}
    if not isinstance(options, dict) or set(options) - {'area', 'on', 'off', 'scarcity'}:
        raise ValueError('Unexpected toolbox fields.')
    area = number(options, 'area', ENDGAME if ilvl >= 65 else ilvl, 1, 100)
    chosen = {}
    for key in ('on', 'off'):
        names = options.get(key) or []
        if not isinstance(names, list) or len(names) > 80 or any(not isinstance(n, str) for n in names):
            raise ValueError('List currency names.')
        chosen.update({n: key for n in names})
    scarcity = options.get('scarcity') or {}
    if not isinstance(scarcity, dict) or len(scarcity) > 80:
        raise ValueError('Scarcity must map currency names to values.')
    rows = [dict(name=cp.BASE, floor=None, drop_level=None, text='A normal copy of this base at this item level.', url=None)]
    rows += [dict(r) for r in cp.currency().values()]
    rows += [dict(name=name, floor=None, drop_level=None, url=whole_item.url(name), family=family,
                  text=f'Guaranteed line, equal to the ordinary level {level} tier.'
                  + ('' if opens else ' Removes a random modifier from a rare item first.'))
             for name, family, level, opens, _ in found]
    known = {r['name'] for r in rows}
    unknown = (set(chosen) | set(scarcity)) - known
    # Essence rows depend on the targets, so a remembered setting for another item is not an error.
    if any('Essence' not in n and 'Alloy' not in n for n in unknown):
        raise ValueError('Unknown currency: ' + sorted(unknown)[0][:60])
    for r in rows:
        name, drop = r['name'], r['drop_level']
        why = None
        if r['floor'] and r['floor'] > ilvl:
            why = f"Cannot be used below item level {r['floor']}."
        elif drop and drop > area and chosen.get(name) != 'on':
            why = f'Listed from area level {drop}.'
        elif chosen.get(name) == 'off' and name != cp.BASE:
            why = 'Turned off by you.'
        step = default_step(name, drop or 1)
        value = scarcity.get(name, VALUE[step])
        if type(value) not in (int, float) or not .01 <= value <= 10000:
            raise ValueError('Scarcity must be from 0.01 to 10,000.')
        r.update(on=why is None, why=why, scarcity=float(value), default=VALUE[step],
                 blocked=bool(r['floor'] and r['floor'] > ilvl))
    # Planning for Whittling means reading the level of every unwanted modifier that rolls. Next to the
    # Erasure Omens it saves a few percent, so it waits for an explicit yes. Without them it saves far more.
    by = {r['name']: r for r in rows}
    if by[cp.WHITTLE]['on'] and chosen.get(cp.WHITTLE) != 'on' and any(by[n]['on'] for n in cp.OMEN['Erasure'].values()):
        by[cp.WHITTLE].update(on=False, why='Off while the Erasure Omens are on. It adds little next to them, and you '
                                            'would have to check the level of every unwanted modifier.')
    return area, rows


class Request:
    """A checked request: the target, the pool and every choice that changes the answer."""

    def __init__(self, c, payload):
        self.base, self.ilvl, self.slot, everything = whole_item.choices(c, payload)
        if self.base['drop'] and self.base['drop'] > self.ilvl:
            raise ValueError(f"Ordinary {self.base['name']} starts at item level {self.base['drop']}. Change the base or level.")
        if not self.base['verified'] or re.search(r'Modifiers? allowed', self.base['implicit'], re.I):
            raise ValueError('This base has an unconfirmed drop level or unusual affix limits. Choose an audited base.')
        self.optional = {k: g for k, g in everything.items() if g['optional']}
        self.goals = OrderedDict((k, g) for k, g in everything.items() if not g['optional'])
        if not self.goals:
            raise ValueError('Mark at least one target as required.')
        for side in SIDES:
            if sum(g['side'] == side for g in self.goals.values()) > 3:
                raise ValueError(f'An item holds three {cp.LABEL[side]}es. Remove a target.')
        self.rows, self.beta, self.unresolved = _load_weighted_pool(c, self.slot['slot'], self.base['id'], self.ilvl)
        for family, g in self.goals.items():
            if g['level'] > self.ilvl:
                raise ValueError(f"{g['name']} needs item level {g['level']}. This base is item level {self.ilvl}.")
            if not any(r[1] == family and r[2] >= g['level'] for r in self.rows):
                raise ValueError(f"The snapshot has no usable weight for {g['name']} on this class, so the guide cannot price it. "
                                 'Use a fixed route instead.')
        assume = payload.get('assume') or {}
        if not isinstance(assume, dict) or set(assume) - {'sides', 'floor'}:
            raise ValueError('Unexpected assumption fields.')
        self.side_model = assume.get('sides', 'pool')
        self.rule = assume.get('floor', 'highest')
        if self.side_model not in ('pool', 'even') or self.rule not in ('highest', 'all'):
            raise ValueError('Unknown assumption.')
        self.found = essences(c, self.slot, self.ilvl, self.goals)
        self.area, self.tools = toolbox(payload, self.ilvl, self.found)
        self.allowed = {r['name'] for r in self.tools if r['on']}
        self.least_bad = 2

    def key(self):
        weights = tuple(sorted((r['name'], r['scarcity']) for r in self.tools if r['on']))
        goals = tuple((k, g['level']) for k, g in self.goals.items())
        return self.slot['slot'], self.base['id'], self.ilvl, goals, weights, self.side_model, self.rule, self.least_bad

    def solve(self):
        """Solved policies are kept, so moving between item states costs nothing."""
        key = self.key()
        with _lock:
            if key in _solved:
                _solved.move_to_end(key)
                return _solved[key]
            goals = {k: (g['side'], g['level']) for k, g in self.goals.items()}
            weights = {r['name']: r['scarcity'] for r in self.tools}
            model = cp.Model(self.rows, goals, self.ilvl, weights, [e[:4] for e in self.found], self.allowed,
                             self.side_model, self.rule, least_bad=self.least_bad)
            policy = cp.Policy(model)
            _solved[key] = policy
            size = model.total
            while len(_solved) > MAX_SOLVED or (len(_solved) > 1 and sum(p.model.total for p in _solved.values()) > 60000 + size):
                _solved.popitem(last=False)
            return policy


# ----- item states -----

def blank_item(request):
    return dict(rarity='normal', targets={k: 'missing' for k in request.goals}, other={s: [0, 0] for s in SIDES})


def check_item(request, item):
    if not isinstance(item, dict) or set(item) - {'rarity', 'targets', 'other'}:
        raise ValueError('Unexpected item fields.')
    if item.get('rarity') not in ('normal', 'magic', 'rare'):
        raise ValueError('An item is normal, magic or rare.')
    targets, other = item.get('targets') or {}, item.get('other') or {}
    if (not isinstance(targets, dict) or set(targets) - set(request.goals)
            or any(v not in CODE for v in targets.values())):
        raise ValueError('Each target is missing, have, low, crafted or locked.')
    if not isinstance(other, dict) or set(other) - set(SIDES):
        raise ValueError('Count other lines per side.')
    out = blank_item(request)
    out['rarity'] = item['rarity']
    out['targets'].update(targets)
    for side, counts in other.items():
        if (not isinstance(counts, list) or len(counts) != 2
                or any(type(n) is not int or not 0 <= n <= 3 for n in counts)):
            raise ValueError('Other lines are two whole numbers per side: below and above the Whittling line.')
        out['other'][side] = counts
    cap = 1 if out['rarity'] == 'magic' else 3
    for side in SIDES:
        used = sum(out['targets'][k] != 'missing' for k, g in request.goals.items() if g['side'] == side) + sum(out['other'][side])
        if out['rarity'] == 'normal' and used:
            raise ValueError('A normal item has no modifiers. Choose magic or rare.')
        if used > cap:
            raise ValueError(f"A {out['rarity']} item holds at most {cap} {cp.LABEL[side]}{'es' if cap > 1 else ''}.")
    values = list(out['targets'].values())
    if values.count('crafted') > 1 or values.count('locked') > 1:
        raise ValueError('An item has at most one crafted and one fractured modifier here.')
    return out


def bad_lines(item):
    return sum(map(sum, item['other'].values())) + list(item['targets'].values()).count('low')


def to_state(model, item):
    """Compact state of an item. Raises when the model has no such state."""
    if item['rarity'] == 'normal':
        return model.normal
    parts = []
    for s in SIDES:
        side = model.side[s]
        codes = tuple(model.code('crafted') if item['targets'][f] == 'crafted' else CODE[item['targets'][f]]
                      for f, _ in side.goals)
        below, above = item['other'][s]
        counts = (below, above) if model.split else (0, below + above)
        state = side.index.get((codes, *counts))
        if state is None:
            raise ValueError('The guide has no plan for this item with the chosen currency. '
                             'A fractured target needs the Fracturing Orb switched on, and a low target must have lower tiers.')
        parts.append(state)
    n = parts[0] * model.ns + parts[1]
    if item['rarity'] == 'magic':
        if n not in model.magic:
            raise ValueError('A magic item holds at most one prefix and one suffix, with no crafted or fractured line.')
        return model.magic[n]
    if not model.valid(n):
        raise ValueError('This item has more unwanted lines than the guide plans for.')
    return n


def from_state(model, n):
    if n == model.normal:
        return dict(rarity='normal', targets={f: 'missing' for f in model.goals}, other={s: [0, 0] for s in SIDES})
    rare = model.rare_of.get(n, n)
    targets, other = {}, {}
    for s, state in zip(SIDES, divmod(rare, model.ns)):
        codes, soft, hard = model.side[s].states[state]
        targets.update({f: WORD[c] for (f, _), c in zip(model.side[s].goals, codes)})
        other[s] = [soft, hard]
    return dict(rarity='magic' if n in model.rare_of else 'rare', targets={f: targets[f] for f in model.goals}, other=other)


def read_item(c, request, text, reading=None):
    """A pasted item as a guide state, or the choices that have to be confirmed first."""
    actual = []
    goals = {k: dict(g) for k, g in request.goals.items()}
    found = whole_item.read_start(c, text, request.base, request.ilvl, request.slot, goals, reading, actual)
    if isinstance(found[0], dict):
        return None, found[0]
    (rarity, held, used), _ = found
    tags = defaultdict(set)
    row_tags = whole_item.inspect(c, whole_item.clipboard_text(text), request.base['id'])['rows']
    for row in row_tags:
        for tag in {'crafted', 'fractured'} & set(row['tags']):
            families = {m['family'] for m in row['matches']} & set(held)
            if tag == 'fractured' and len(families) != 1:
                raise ValueError('Could not tell which modifier is fractured. Enter the item by hand.')
            for family in families if len(families) == 1 else ():
                tags[family].add(tag)
    for family, marks in tags.items():
        if 'fractured' in marks and (family not in goals or held[family] < goals[family]['level']):
            raise ValueError('Your fractured modifier is not one of the targets, so it can never leave the item. '
                             'Add it as a target at its current tier, then read the item again.')
    side_of = {f['family']: f['side'] for f in request.slot['families']}
    targets, below = {}, Counter()
    split = min(g['level'] for g in goals.values())
    for family, level in held.items():
        if family in goals:
            marks = tags[family]
            targets[family] = ('locked' if 'fractured' in marks else 'low' if level < goals[family]['level']
                               else 'crafted' if 'crafted' in marks else 'have')
        elif 0 <= level < split:
            below[side_of.get(family)] += 1
    other = {}
    for side in SIDES:          # Count slots, not families: one line can carry two, and some are outside the catalogue.
        rest = used[side] - sum(goals[f]['side'] == side for f in targets)
        other[side] = [min(below[side], rest), max(0, rest - below[side])]
    return check_item(request, dict(rarity=rarity, targets=targets, other=other)), None


# ----- what the interface shows -----

class View:
    def __init__(self, request, policy):
        self.request, self.policy, self.model = request, policy, policy.model
        self.label = {f: short(g['effect']) for f, g in request.goals.items()}
        self.drop = {r['name']: r for r in request.tools}

    def family(self, side, i):
        return self.model.side[side].goals[i][0]

    def words(self, label):
        """(event, text) for one removed or added line."""
        kind, side, what = label
        place = cp.LABEL.get(side, '')
        if kind in ('hit', 'crafted', 'low', 'lost', 'cleared', 'locked'):
            name = self.label[self.family(side, what)]
            return {'hit': ('hit', name), 'crafted': ('hit', name), 'low': ('low', name + ', tier too low'),
                    'lost': ('lost', name), 'cleared': ('cleared', name + ', tier too low'), 'locked': ('locked', name)}[kind]
        if kind == 'jammed':
            return 'jammed', 'An unwanted modifier'
        detail = ''
        if self.model.split:
            detail = f", below level {self.model.split}" if what == 'soft' else f", level {self.model.split} or above"
        return ('cleared' if kind == 'junk' else 'miss'), f'Unwanted {place}{detail}'

    def click(self, n, action):
        """Names and the instruction for one action."""
        names = self.model.materials(action)
        kind = action[0]
        if kind == 'restart':
            return dict(kind=kind, names=[cp.BASE], title='Start on a fresh base', how='Set this item aside and start on another base.')
        omen = names[0] if len(names) > 1 else None
        orb = names[-1]
        how = f'Use {orb} on the item.'
        if omen:
            how = f'Activate {omen} in your inventory, then use {orb}.'
        return dict(kind=kind, names=names, title=orb, omen=omen, how=how)

    def outcomes(self, n, action):
        """Each distinct result with the state it leads to."""
        m, p = self.model, self.policy
        here = p.cost(n)
        merged = OrderedDict()
        for chance, after, labels in m.outcomes(n, action):
            events = tuple(self.words(x) for x in labels)
            key = events, after
            merged[key] = merged.get(key, 0.) + chance
        out = []
        for (events, after), chance in merged.items():
            gone = [t for e, t in events if e in ('lost', 'cleared')]
            came = [t for e, t in events if e not in ('lost', 'cleared')]
            kinds = [e for e, _ in events]
            if after == cp.DONE:
                verdict, cost, item = 'done', 0., None
            elif after == cp.DEAD or p.choice[after] is cp.RESTART:
                verdict, cost, item = 'over', p.again, from_state(m, after) if after >= 0 else None
            else:
                cost, item = p.cost(after), from_state(m, after)
                gap = (cost - here) / p.again
                # A first modifier is never a setback: either it beats a fresh base from here or it is put down.
                verdict = 'keep' if n == m.normal else 'up' if gap < -1e-6 else 'down' if gap > 1e-6 else 'same'
            out.append(dict(chance=chance, events=kinds, removed=gone[0] if gone else None,
                            added=came[0] if came else None, verdict=verdict, cost=cost, item=item))
        return sorted(out, key=lambda o: -o['chance'])

    def facts(self, n, action, ranked):
        """Why this click. Only statements that can be read off the solved model."""
        m, p = self.model, self.policy
        kind = action[0]
        out = []
        if kind == 'restart':
            if n != m.normal:
                out.append('Repairing this item would cost more than a fresh start.')
            return out
        results = m.outcomes(n, action)
        share = lambda *kinds: sum(c for c, _, labels in results if any(x[0] in kinds for x in labels))
        targets = [x for x in from_state(m, n)['targets'].values() if x in ('have', 'crafted')]
        if kind in ('chaos', 'annul', 'swap') and targets:
            risk = share('lost')
            out.append('Cannot remove a target modifier.' if risk < 1e-12 else f'{percent(risk)} chance to remove a target modifier.')
        if kind in ('transmute', 'augment', 'regal', 'exalt', 'chaos'):
            hit = share('hit')
            out.append(f'{percent(hit)} chance to add a missing target.')
        if kind == 'transmute':
            for side, rest in zip(SIDES, reversed(SIDES)):
                if any(x[0][:2] == ('miss', side) and after >= 0 and p.choice[after] is not cp.RESTART for _, after, x in results):
                    out.append(f'An unwanted {cp.LABEL[side]} is still useful. A magic item holds one of each, '
                               f'so the next Orb of Augmentation can only add a {cp.LABEL[rest]}.')
        if kind == 'fracture':
            out.append(f"{percent(share('locked'))} chance to lock a target. If an unwanted modifier locks, the item is finished with.")
        if any(x[0][0] == 'hit' and after >= 0 and p.choice[after] is cp.RESTART for _, after, x in results if len(x) == 1):
            out.append('A target marked Start over is not a mistake. Finishing that item would cost more than opening a new base.')
        floor = cp.FLOOR.get(m.materials(action)[-1])
        if floor:
            out.append(f'Adds modifiers of level {floor} or higher. Families with no tier that high can still appear.')
        cost = {a: c for c, a in ranked}
        if cost.get(action) is not None:
            if action[-1] in ('P', 'S', 'W') and kind in ('chaos', 'annul', 'exalt', 'regal', 'swap'):
                plain = action[:-1] + (None,)
                if plain in cost and cost[plain] > cost[action] * 1.0005:
                    out.append(f'Without the Omen the expected spend is {percent(cost[plain] / cost[action] - 1)} higher.')
            grade = m.materials(action)[-1]
            if kind in ('exalt', 'chaos', 'regal', 'augment', 'transmute'):
                better = [a for a in cost if a[0] == kind and a[2:] == action[2:] and a[1] > action[1]]
                if better:
                    best = min(better, key=cost.get)
                    if cost[best] > cost[action] * 1.01:
                        name = m.materials(best)[-1]
                        out.append(f'{grade} is enough here. {name} would raise the expected spend by {percent(cost[best] / cost[action] - 1)}.')
        return out

    def route(self, n, limit=14):
        """The plan when things go well: at each state the best click, and the result that contributes
        most (its chance times the spend it saves)."""
        p, m = self.policy, self.model
        steps, seen = [], set()
        while len(steps) < limit and n not in seen:
            seen.add(n)
            action = p.choice[n]
            if action is cp.RESTART:
                break
            results = self.outcomes(n, action)
            good = [o for o in results if o['verdict'] in ('done', 'up', 'keep')]
            if not good:
                break
            pick = max(good, key=lambda o: o['chance'] * (p.cost(n) - o['cost']))
            spread = Counter()
            for o in results:
                spread[o['verdict']] += o['chance']
            then = Counter()
            for o in results:
                if o['verdict'] in ('down', 'same'):
                    then[self.click(0, p.choice[to_state(m, o['item'])])['title']] += o['chance']
            steps.append(dict(self.click(n, action), gain=pick['added'] if 'hit' in pick['events'] else pick['removed'] or pick['added'],
                              gained='hit' in pick['events'] or 'locked' in pick['events'], event=pick['events'][-1],
                              chance=pick['chance'], useful=sum(o['chance'] for o in good), over=spread['over'],
                              repair=[dict(title=t, chance=c) for t, c in then.most_common(2)],
                              item=from_state(m, n)))
            if pick['verdict'] == 'done':
                return steps, True
            n = to_state(m, pick['item'])
        return steps, False

    def node(self, n):
        p, m = self.policy, self.model
        item = from_state(m, n)
        done = m.finished(n)
        out = dict(item=item, finished=done, split=m.split)
        if done:
            return out
        ranked = p.options(n)
        action = p.choice[n]
        here = p.again if action is cp.RESTART else p.cost(n)
        bill = p.bill(n)
        out.update(
            best=dict(self.click(n, action), facts=self.facts(n, action, ranked),
                      outcomes=[] if action is cp.RESTART else self.outcomes(n, action)),
            others=[dict(self.click(n, a), extra=c / here - 1) for c, a in ranked if a != action][:6],
            cost=dict(here=here, fresh=p.again), finish=0. if action is cp.RESTART else p.chance[n],
            bill=dict(clicks=bill['clicks'], bases=bill['bases'],
                      materials=[dict(name=k, mean=v, spend=v * m.weights[k])
                                 for k, v in sorted(bill['materials'].items(), key=lambda x: -x[1] * m.weights[x[0]]) if v >= .005]),
        )
        out['route'], out['complete'] = self.route(m.normal if action is cp.RESTART else n)
        return out


def percent(x):
    x *= 100
    return f'{x:.0f}%' if x >= 10 else f'{float(f"{x:.2g}"):g}%' if x >= .01 else '<0.01%'


def summary(policy):
    """One finished item under an alternative plan, its first base included. Counts stay separate from the total."""
    bill = policy.bill()
    return dict(cost=policy.again, clicks=bill['clicks'], bases=bill['bases'], finish=bill['finish'])


def start_lines(request, model, item, seed=1):
    """Plausible individual lines for a compact item, so replays can start from it."""
    import random
    rng = random.Random(seed)
    if item['rarity'] == 'normal':
        return None
    lines = []
    for family, word in item['targets'].items():
        goal = request.goals[family]
        if word == 'missing':
            continue
        level = goal['level'] if word != 'low' else max(r[2] for r in request.rows if r[1] == family and r[2] < goal['level'])
        lines.append([goal['side'], family, level, {'crafted': 'crafted', 'locked': 'fractured'}.get(word, '')])
    for side in SIDES:
        for kind, count in enumerate(item['other'][side]):
            for _ in range(count):
                taken = {x[1] for x in lines} | set(request.goals)
                pool = [r for r in request.rows if r[0] == side and r[1] not in taken
                        and (not model.split or (r[2] >= model.split) == bool(kind))]
                if not pool:
                    raise ValueError('No ordinary modifier fits that description.')
                row = rng.choices(pool, [r[5] for r in pool])[0]
                lines.append([side, row[1], row[2], ''])
    return item['rarity'], lines


def guide(c, payload):
    """One entry point. `view` is node, variant or stash."""
    allowed = {'slot', 'base', 'ilvl', 'goals', 'toolbox', 'assume', 'item', 'text', 'reading', 'view', 'variant', 'stash'}
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise ValueError('Unexpected request fields.')
    view = payload.get('view', 'node')
    if view == 'variant':
        return variant(c, payload)
    request = Request(c, payload)
    text = payload.get('text')
    if text:
        if not isinstance(text, str) or len(text) > 24000:
            raise ValueError('Paste one item as text.')
        item, ask = read_item(c, request, text, payload.get('reading'))
        if ask:
            return dict(ask=dict(title=ask['summary'], warnings=ask['warnings'], readings=ask['readings']))
    else:
        item = check_item(request, payload['item']) if payload.get('item') else blank_item(request)
    request.least_bad = max(2, bad_lines(item))
    if 'locked' in item['targets'].values() and cp.FRACTURE not in request.allowed:
        raise ValueError('Switch the Fracturing Orb on to plan around a fractured modifier.')
    common = dict(
        target=[dict(family=k, side=g['side'], label=short(g['effect']), effect=g['effect'], level=g['level'], name=g['name'])
                for k, g in request.goals.items()],
        optional=[short(g['effect']) for g in request.optional.values()],
        base=dict(name=request.base['name'], ilvl=request.ilvl), area=request.area, tools=request.tools,
        steps=[dict(key=k, label=label, value=v) for k, label, v in STEPS],
        assume=dict(sides=request.side_model, floor=request.rule),
        evidence=dict(beta=request.beta, unresolved=request.unresolved, pool=len(request.rows)))
    try:
        policy = request.solve()
    except cp.OutOfReach:
        return dict(common, unreachable=True, item=item)
    n = to_state(policy.model, item)
    if view == 'stash':
        return stash(request, policy, item, payload)
    if view != 'node':
        raise ValueError('Unknown view.')
    model = policy.model
    out = View(request, policy).node(n)
    return dict(common, **out, limits=dict(states=len(model.live), unwanted=model.max_bad if model.max_bad < 6 else None))


def variant(c, payload):
    """The same question with one thing changed. The interface asks for one at a time."""
    change = payload.get('variant')
    if not isinstance(change, dict) or len(change) != 1:
        raise ValueError('Change one thing at a time.')
    (kind, value), = change.items()
    body = {k: v for k, v in payload.items() if k not in ('variant', 'view')}
    request = Request(c, body)
    before = request.allowed
    if kind == 'method':
        # Compare ways of working with the same scarcity settings.
        repair = lambda n: n.startswith(('Chaos', 'Greater Chaos', 'Perfect Chaos')) or n in (cp.ANNUL, cp.FRACTURE)
        keep = {'add': lambda n: not repair(n) and not re.search('Erasure|Annulment|Whittling|Crystallisation', n),
                'plain': lambda n: not n.startswith('Omen') and n != cp.FRACTURE, 'full': lambda n: True}.get(value)
        if not keep:
            raise ValueError('Unknown method.')
        request.allowed = {n for n in before if keep(n)}
        if value == 'add':
            request.found = [e for e in request.found if e[3]]
    elif kind in ('drop', 'relax'):
        goals = [dict(g) for g in payload['goals']]
        goal = next((g for g in goals if g['family'] == value), None)
        if goal is None or value not in request.goals:
            raise ValueError('Choose one of the required targets.')
        if kind == 'drop':
            if len(request.goals) == 1:
                raise ValueError('The only target cannot be dropped.')
            goals.remove(goal)
        else:
            tiers = [t['level'] for f in request.slot['families'] if f['family'] == value for t in f['tiers'] if t['level'] < goal['level']]
            if not tiers:
                return dict(unavailable='This is already the lowest tier.')
            goal['level'] = max(tiers)
        body['goals'] = goals
        body.pop('item', None)
        request = Request(c, body)
    elif kind == 'assume':
        if value not in ('even', 'all'):
            raise ValueError('Unknown assumption.')
        body['assume'] = dict(payload.get('assume') or {}, **({'sides': 'even'} if value == 'even' else {'floor': 'all'}))
        request = Request(c, body)
    else:
        raise ValueError('Unknown variant.')
    if kind == 'method':
        for r in request.tools:
            r['on'] = r['name'] in request.allowed
    item = check_item(request, body['item']) if body.get('item') else blank_item(request)
    request.least_bad = max(2, bad_lines(item))
    try:
        policy = request.solve()
    except cp.OutOfReach:
        return dict(unreachable=True)
    out = summary(policy)
    if kind == 'relax':
        out['tier'] = request.goals[value]['effect']
    if kind == 'assume':
        n = to_state(policy.model, item)
        out['next'] = View(request, policy).click(n, policy.choice[n])
        out['here'] = policy.again if policy.choice[n] is cp.RESTART else policy.cost(n)
    return out


def stash(request, policy, item, payload):
    """Replay the guide against a limited stash. A blank count means no limit."""
    stock = payload.get('stash') or {}
    if not isinstance(stock, dict) or len(stock) > 60 or any(
            not isinstance(k, str) or type(v) is not int or not 0 <= v <= 10 ** 6 for k, v in stock.items()):
        raise ValueError('Use whole, non-negative counts.')
    start = start_lines(request, policy.model, item)
    clicks = policy.bill(to_state(policy.model, item))['clicks']
    if clicks > REPLAY_LIMIT:
        raise ValueError(f'This craft averages {clicks:,.0f} clicks, too many to replay here. Compromise on a target first.')
    runs = min(REPLAYS[1], max(REPLAYS[0], int(REPLAY_CLICKS / max(clicks, 1))))
    limits = {r['name']: stock.get(r['name'], math.inf) for r in request.tools}
    out = cp.simulate(policy, runs, 1, start, limits if stock else None)
    low, high = wilson(out['finished'], out['runs'])
    out.update(low=low, high=high, limited=sorted(stock))
    return out


def wilson(k, n):
    """95% interval for the replayed share. It covers replay noise only, not the model."""
    z = 1.96
    p = k / n
    mid, half = p + z * z / 2 / n, z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n)
    return max(0., (mid - half) / (1 + z * z / n)), min(1., (mid + half) / (1 + z * z / n))
