"""Best next click from any item state, including after a miss.

The add-only planners in this repository stop at the first unwanted line. This module
solves the whole loop instead: open a base, add, remove, replace, protect, or start over.
It is a stochastic shortest path problem. Each state is an item, each action is one click,
and the objective is the smallest expected spend until every target is on the item.

Compact state. Every target is absent, present, present but too low, crafted or fractured.
Other lines are counted per side. When Omen of Whittling is in play the count is split at
the lowest target level, because only lines below it are certain to be picked first.
Which unrelated family occupies a slot is averaged, not tracked. `simulate` replays the
chosen policy on individual families, so the size of that shortcut can be measured.

Spend is a weighted sum. The weights are the player's own scarcity preference, never a
market price. Reports always carry the separate count of each currency.
Odds come from the snapshot's pool weights. They are not verified server rates.
"""
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from itertools import accumulate, product
from operator import itemgetter, mul, sub
from pathlib import Path
import json
import math
import random

ROOT = Path(__file__).resolve().parents[1]
SIDES = 'PS'
LABEL = {'P': 'prefix', 'S': 'suffix'}
ABSENT, HELD, LOW, CRAFTED, FRACTURED, SEALED = range(6)   # SEALED is crafted and fractured.
HITS = (HELD, CRAFTED, FRACTURED, SEALED)
DONE, DEAD = -1, -2
RESTART = ('restart',)
BASE = 'Fresh base'
EXALT = {0: 'Exalted Orb', 35: 'Greater Exalted Orb', 50: 'Perfect Exalted Orb'}
CHAOS = {0: 'Chaos Orb', 35: 'Greater Chaos Orb', 50: 'Perfect Chaos Orb'}
REGAL = {0: 'Regal Orb', 35: 'Greater Regal Orb', 50: 'Perfect Regal Orb'}
TRANSMUTE = {0: 'Orb of Transmutation', 44: 'Greater Orb of Transmutation', 70: 'Perfect Orb of Transmutation'}
AUGMENT = {0: 'Orb of Augmentation', 44: 'Greater Orb of Augmentation', 70: 'Perfect Orb of Augmentation'}
ANNUL, FRACTURE, WHITTLE = 'Orb of Annulment', 'Fracturing Orb', 'Omen of Whittling'
OMEN = {kind: {'P': f'Omen of Sinistral {kind}', 'S': f'Omen of Dextral {kind}'}
        for kind in ('Exaltation', 'Coronation', 'Annulment', 'Erasure', 'Crystallisation')}
LADDERS = (EXALT, CHAOS, REGAL, TRANSMUTE, AUGMENT)
FLOOR = {name: floor for ladder in LADDERS for floor, name in ladder.items()}
dot = getattr(math, 'sumprod', None) or (lambda a, b: sum(map(mul, a, b)))      # Python 3.12 has it built in.
REACH = 2e6          # See OutOfReach.
BUDGET = 3000        # Item states to aim for. Fewer unwanted lines are planned for when a target needs more.


@lru_cache(None)
def currency():
    """Published wording, minimum modifier level and listed drop level, keyed by name."""
    data = json.loads((ROOT / 'data' / 'currency.json').read_text('utf8'))
    if data['patch'] != '1.0.0b':
        raise ValueError('Currency text belongs to another patch.')
    return {r['name']: r for r in data['items']}


class Side:
    """One half of the item. Transitions never look at the other half."""

    def __init__(self, side, goals, rows, floors, split, craftable, fracture, rule, limit=3):
        self.side = side
        self.goals = goals                       # [(family, minimum level)]
        need = dict(goals)
        self.low_soft = []
        choices = []
        for family, level in goals:
            lows = [r[2] for r in rows if r[1] == family and r[2] < level]
            self.low_soft.append(bool(lows) and max(lows) < split)
            codes = [ABSENT, HELD] + ([LOW] if lows else [])
            if family in craftable:
                codes.append(CRAFTED)
            if fracture:
                codes += [FRACTURED] + ([SEALED] if family in craftable else [])
            choices.append(codes)
        self.states, self.index = [], {}
        for codes in product(*choices):
            taken = sum(c != ABSENT for c in codes)
            if taken > limit or sum(c in (CRAFTED, SEALED) for c in codes) > 1 or sum(c in (FRACTURED, SEALED) for c in codes) > 1:
                continue
            for soft in range(limit - taken + 1 if split else 1):
                for hard in range(limit - taken - soft + 1):
                    self.index[codes, soft, hard] = len(self.states)
                    self.states.append((codes, soft, hard))
        self.used = [sum(c != ABSENT for c in codes) + soft + hard for codes, soft, hard in self.states]
        self.bad = [codes.count(LOW) + soft + hard for codes, soft, hard in self.states]
        self.done = [all(c in HITS for c in codes) for codes, _, _ in self.states]
        self.missing = [sum(c not in HITS for c in codes) for codes, _, _ in self.states]
        self.crafted = [sum(c in (CRAFTED, SEALED) for c in codes) for codes, _, _ in self.states]
        self.locked = [sum(c in (FRACTURED, SEALED) for c in codes) for codes, _, _ in self.states]
        self._remove()
        self.add = {floor: self._add(rows, floor, split, need, rule, limit) for floor in floors}

    def swap(self, state, i, code):
        codes, soft, hard = self.states[state]
        return self.index.get((codes[:i] + (code,) + codes[i + 1:], soft, hard))

    def _remove(self):
        """(lines, next state, label) for every removable line. Fractured lines stay."""
        self.remove, self.whittle = [], []
        for n, (codes, soft, hard) in enumerate(self.states):
            out, low = [], []
            for i, code in enumerate(codes):
                if code in (HELD, LOW, CRAFTED):
                    row = (1, self.swap(n, i, ABSENT), ('lost' if code != LOW else 'cleared', i))
                    out.append(row)
                    if code == LOW and self.low_soft[i]:
                        low.append(row)
            if soft:
                row = (soft, self.index[codes, soft - 1, hard], ('junk', 'soft'))
                out.append(row)
                low.append(row)
            if hard:
                out.append((hard, self.index[codes, soft, hard - 1], ('junk', 'hard')))
            self.remove.append(out)
            self.whittle.append(low)

    def _add(self, rows, floor, split, need, rule, limit):
        """Outcomes of one random addition on this side for every side state."""
        eligible = at_floor(rows, floor, rule)
        hit, low = defaultdict(float), defaultdict(float)
        now = defaultdict(lambda: [0., 0.])      # Unrelated family -> weight below / at or above the split.
        for _, family, level, _, _, weight, _ in eligible:
            if family in need:
                (hit if level >= need[family] else low)[family] += weight
            else:
                now[family][level >= split] += weight
        plain = defaultdict(lambda: [0., 0.])
        for _, family, level, _, _, weight, _ in rows:
            if family not in need:
                plain[family][level >= split] += weight
        # Mean weight an occupied unrelated slot takes out of this pool.
        blocked = []
        for kind in (0, 1):
            total = sum(w[kind] for w in plain.values())
            blocked.append([sum(plain[f][kind] / total * now[f][k] for f in plain) if total else 0. for k in (0, 1)])
        junk = [sum(w[k] for w in now.values()) for k in (0, 1)]
        table = []
        for n, (codes, soft, hard) in enumerate(self.states):
            if self.used[n] >= limit:
                table.append((0., ()))
                continue
            out = []
            for i, (family, _) in enumerate(self.goals):
                if codes[i] != ABSENT:
                    continue
                if hit[family]:
                    out.append((hit[family], self.swap(n, i, HELD), ('hit', i)))
                if low[family]:
                    out.append((low[family], self.swap(n, i, LOW), ('low', i)))
            for kind, name, after in ((0, 'soft', (codes, soft + 1, hard)), (1, 'hard', (codes, soft, hard + 1))):
                weight = junk[kind] - soft * blocked[0][kind] - hard * blocked[1][kind]
                if weight > 1e-9 and after in self.index:
                    out.append((weight, self.index[after], ('miss', name)))
            table.append((sum(w for w, _, _ in out), tuple(out)))
        return table


def at_floor(rows, floor, rule):
    """Minimum modifier level. A family wholly below the floor is kept, see Minimum_Modifier_Level.
    Which of its tiers stay eligible is not stated: 'highest' keeps one, 'all' keeps every tier."""
    top = defaultdict(int)
    for r in rows:
        top[r[1]] = max(top[r[1]], r[2])
    return [r for r in rows if r[2] >= floor or (top[r[1]] < floor and (rule == 'all' or r[2] == top[r[1]]))]


class Model:
    """Every click available for one target, one pool and one set of assumptions."""

    def __init__(self, rows, goals, ilvl, weights, essences=(), allowed=None, side_model='pool', rule='highest',
                 max_bad=None, least_bad=2):
        # goals: {family: (side, minimum level)}. essences: [(name, family, level, opens_rare)].
        self.rows, self.goals, self.ilvl, self.weights = rows, goals, ilvl, weights
        self.side_model, self.rule = side_model, rule
        self.allowed = set(weights) if allowed is None else set(allowed)
        ok = self.allowed.__contains__
        usable = lambda ladder: [f for f, name in sorted(ladder.items()) if ok(name) and f <= ilvl]
        self.grades = {id(ladder): usable(ladder) for ladder in LADDERS}
        self.essences = [e for e in essences if ok(e[0])]
        self.split = 0
        if ok(WHITTLE) and self.grades[id(CHAOS)]:
            self.split = min(level for _, level in goals.values())
        floors = sorted({0, *(f for v in self.grades.values() for f in v)})
        # An opening essence needs a magic item, which never carries a crafted line. The crafted slot
        # therefore only matters when an essence can also be used on a rare item.
        self.tracks_crafted = any(not e[3] for e in self.essences)
        craftable = {e[1] for e in self.essences} if self.tracks_crafted else set()
        self.side = {s: Side(s, [(f, l) for f, (t, l) in goals.items() if t == s], [r for r in rows if r[0] == s],
                             floors, self.split, craftable, ok(FRACTURE), rule) for s in SIDES}
        p, s = self.side['P'], self.side['S']
        self.np, self.ns = len(p.states), len(s.states)
        self.size = self.np * self.ns
        # One magic copy of each state with at most one line per side, then the normal base.
        self.magic = {}
        for a, b in product(range(self.np), range(self.ns)):
            if p.used[a] <= 1 and s.used[b] <= 1 and not (p.crafted[a] or s.crafted[b] or p.locked[a] or s.locked[b]):
                self.magic[a * self.ns + b] = self.size + len(self.magic)
        self.rare_of = {m: r for r, m in self.magic.items()}
        self.normal = self.size + len(self.magic)
        self.total = self.normal + 1
        ends = [d and e for d in p.done for e in s.done]
        self.max_bad = max_bad if max_bad is not None else self._room(ends, least_bad)
        max_bad = self.max_bad
        self._done = ends + [ends[r] for r in self.magic] + [False]
        self._valid = [x + y <= 1 and u + v <= 1 and i + j <= max_bad for x, u, i in zip(p.crafted, p.locked, p.bad)
                       for y, v, j in zip(s.crafted, s.locked, s.bad)]
        self._added = {}
        self.live = [n for n in range(self.size) if self._valid[n] and not ends[n]]
        self.live.sort(key=lambda n: (p.missing[n // self.ns] + s.missing[n % self.ns], p.bad[n // self.ns] + s.bad[n % self.ns]))
        self._edges = {}

    def _room(self, ends, least):
        """Most unwanted lines an item may carry before it counts as abandoned. Six means no limit."""
        p, s = self.side['P'], self.side['S']
        count = [0] * 7
        for a, b in product(range(self.np), range(self.ns)):
            if (p.crafted[a] + s.crafted[b] <= 1 and p.locked[a] + s.locked[b] <= 1 and not ends[a * self.ns + b]):
                count[p.bad[a] + s.bad[b]] += 1
        return max([least] + [k for k, total in enumerate(accumulate(count)) if total <= BUDGET])

    def valid(self, n):
        return self._valid[n]

    def finished(self, n):
        return self._done[n]

    def price(self, materials):
        return sum(self.weights[m] for m in materials)

    def settle(self, n, magic=False):
        """Finished, beyond repair, or the state itself."""
        if self._done[n]:
            return DONE
        if not self._valid[n]:
            return DEAD
        return self.magic[n] if magic else n

    def _sides(self, a, b, floor, only, limit):
        """Chance that a random addition lands on each side."""
        open_ = [s for s in SIDES if only in (None, s) and (self.side[s].used[a if s == 'P' else b] < limit)]
        weight = {s: self.side[s].add[floor][a if s == 'P' else b][0] for s in open_}
        weight = {s: w for s, w in weight.items() if w > 0}
        if self.side_model == 'even':
            return {s: 1 / len(weight) for s in weight}
        total = sum(weight.values())
        return {s: w / total for s, w in weight.items()}

    def added(self, n, floor, only=None, limit=3, magic=False):
        """[(chance, next, label)] for one random addition."""
        key = n, floor, only, limit, magic
        if key in self._added:
            return self._added[key]
        a, b = divmod(n, self.ns)
        out = self._added[key] = []
        for s, share in self._sides(a, b, floor, only, limit).items():
            total, rows = self.side[s].add[floor][a if s == 'P' else b]
            for weight, after, (kind, what) in rows:
                m = after * self.ns + b if s == 'P' else a * self.ns + after
                out.append((share * weight / total, self.settle(m, magic), (kind, s, what)))
        return out

    def removed(self, n, only=None, whittle=False):
        """[(chance, raw next, label)] for one removal. Every eligible line is equally likely."""
        a, b = divmod(n, self.ns)
        out = []
        for s in SIDES:
            if only not in (None, s):
                continue
            side = self.side[s]
            for count, after, (kind, what) in (side.whittle if whittle else side.remove)[a if s == 'P' else b]:
                out.append((count, after * self.ns + b if s == 'P' else a * self.ns + after, (kind, s, what)))
        total = sum(c for c, _, _ in out)
        return [(c / total, m, label) for c, m, label in out]

    def actions(self, n):
        """Legal clicks. A redundant Omen is never offered."""
        if n == self.normal:
            return [('transmute', f) for f in self.grades[id(TRANSMUTE)]]
        magic = n in self.rare_of
        r = self.rare_of.get(n, n)
        a, b = divmod(r, self.ns)
        p, s = self.side['P'], self.side['S']
        out = []
        ok = self.allowed.__contains__
        if magic:
            if p.used[a] + s.used[b] < 2:
                out += [('augment', f) for f in self.grades[id(AUGMENT)]]
            out += [('regal', f, o) for f in self.grades[id(REGAL)]
                    for o in (None, 'P', 'S') if o is None or ok(OMEN['Coronation'][o])]
            out += [('essence', e) for e in self.essences if e[3] and self._fits(r, e)]
            return out
        free = [x for x, n_ in (('P', p.used[a]), ('S', s.used[b])) if n_ < 3]
        loose = [x for x in SIDES if self.side[x].remove[a if x == 'P' else b]]
        if free:
            out += [('exalt', f, o) for f in self.grades[id(EXALT)]
                    for o in [None] + (free if len(free) == 2 else []) if o is None or ok(OMEN['Exaltation'][o])]
        if not loose:
            return out
        aim = lambda kind: [None] + [x for x in loose if len(loose) == 2 and ok(OMEN[kind][x])]
        if ok(ANNUL):
            out += [('annul', o) for o in aim('Annulment')]
        out += [('chaos', f, o) for f in self.grades[id(CHAOS)] for o in aim('Erasure')]
        if self.split and (p.whittle[a] or s.whittle[b]):
            out += [('chaos', f, 'W') for f in self.grades[id(CHAOS)]]
        for e in self.essences:
            if not e[3] and not p.crafted[a] and not s.crafted[b]:
                out += [('swap', e, o) for o in aim('Crystallisation')
                        if all(self._fits(m, e) for _, m, _ in self.removed(r, o))]
        if ok(FRACTURE) and p.used[a] + s.used[b] >= 4 and not p.locked[a] + s.locked[b]:
            out.append(('fracture',))
        return out

    def _fits(self, n, essence):
        """A guaranteed line needs its family absent, a free slot and an unused crafted slot."""
        a, b = divmod(n, self.ns)
        s = self.goals[essence[1]][0]
        side, state = self.side[s], a if s == 'P' else b
        i = [f for f, _ in side.goals].index(essence[1])
        return (side.states[state][0][i] == ABSENT and side.used[state] < 3
                and not self.side['P'].crafted[a] and not self.side['S'].crafted[b])

    def materials(self, action):
        kind = action[0]
        if kind == 'transmute':
            return [TRANSMUTE[action[1]]]
        if kind == 'augment':
            return [AUGMENT[action[1]]]
        if kind == 'restart':
            return [BASE]
        if kind == 'fracture':
            return [FRACTURE]
        if kind == 'essence':
            return [action[1][0]]
        ladder, omen, name = {'regal': (REGAL, 'Coronation', None), 'exalt': (EXALT, 'Exaltation', None),
                              'chaos': (CHAOS, 'Erasure', None), 'annul': (None, 'Annulment', ANNUL),
                              'swap': (None, 'Crystallisation', None)}[kind]
        aim = action[-1]
        name = name or (action[1][0] if kind == 'swap' else ladder[action[1]])
        return ([WHITTLE] if aim == 'W' else [OMEN[omen][aim]] if aim else []) + [name]

    def craft(self, n, essence):
        a, b = divmod(n, self.ns)
        s = self.goals[essence[1]][0]
        side = self.side[s]
        i = [f for f, _ in side.goals].index(essence[1])
        m = side.swap(a if s == 'P' else b, i, CRAFTED if self.tracks_crafted else HELD)
        return (m * self.ns + b if s == 'P' else a * self.ns + m), ('crafted', s, i)

    def outcomes(self, n, action):
        """[(chance, next, labels)]. Labels keep the removed line apart from the added one."""
        kind = action[0]
        r = self.rare_of.get(n, n)
        if kind == 'restart':
            return [(1., self.normal, ())]
        if kind == 'transmute':
            empty = self.side['P'].index[self._blank('P')] * self.ns + self.side['S'].index[self._blank('S')]
            return [(p, m, (x,)) for p, m, x in self.added(empty, action[1], limit=1, magic=True)]
        if kind == 'augment':
            return [(p, m, (x,)) for p, m, x in self.added(r, action[1], limit=1, magic=True)]
        if kind in ('regal', 'exalt'):
            return [(p, m, (x,)) for p, m, x in self.added(r, action[1], action[2])]
        if kind == 'essence':
            m, label = self.craft(r, action[1])
            return [(1., self.settle(m), (label,))]
        if kind == 'annul':
            return [(p, self.settle(m), (x,)) for p, m, x in self.removed(r, action[1])]
        if kind == 'swap':
            out = []
            for p, m, x in self.removed(r, action[2]):
                after, label = self.craft(m, action[1])
                out.append((p, self.settle(after), (x, label)))
            return out
        if kind == 'fracture':
            return self._fractured(r)
        whittle = action[2] == 'W'
        return [(p * q, m, (x, y)) for p, mid, x in self.removed(r, None if whittle else action[2], whittle)
                for q, m, y in self.added(mid, action[1])]

    def code(self, tag):
        """Compact code for a target line the player sees as plain, crafted, fractured or both."""
        if not self.tracks_crafted:
            tag = {'crafted': '', 'sealed': 'fractured'}.get(tag, tag)
        return {'': HELD, 'crafted': CRAFTED, 'fractured': FRACTURED, 'sealed': SEALED}[tag]

    def _blank(self, side):
        return (ABSENT,) * len(self.side[side].goals), 0, 0

    def _fractured(self, r):
        a, b = divmod(r, self.ns)
        total = self.side['P'].used[a] + self.side['S'].used[b]
        out, bad = [], 0
        for s, state in (('P', a), ('S', b)):
            side = self.side[s]
            codes, soft, hard = side.states[state]
            bad += soft + hard + codes.count(LOW)
            for i, code in enumerate(codes):
                if code in (HELD, CRAFTED):
                    m = side.swap(state, i, FRACTURED if code == HELD else SEALED)
                    out.append((1 / total, self.settle(m * self.ns + b if s == 'P' else a * self.ns + m), (('locked', s, i),)))
        if bad:      # A locked unwanted line can never leave. Treated as a lost base.
            out.append((bad / total, DEAD, (('jammed', None, None),)))
        return out

    def edges(self, n, action):
        """(cost, finish chance, [(chance, next)], clicks) with returns to the same state divided out."""
        key = n, action
        if key in self._edges:
            return self._edges[key]
        flow = defaultdict(float)
        for p, m, _ in self.outcomes(n, action):
            flow[m] += p
        done = flow.pop(DONE, 0.)
        stay = flow.pop(n, 0.)
        flow.pop(DEAD, None)
        if stay >= 1 - 1e-12:
            return None
        scale = 1 / (1 - stay)
        out = (self.price(self.materials(action)) * scale, done * scale,
               [(p * scale, m) for m, p in flow.items()], scale)
        self._edges[key] = out
        return out


class OutOfReach(ValueError):
    """No plan finishes for less than `REACH` uses of the cheapest repair currency, or `REACH` bases without one.

    Beyond that point the best plans are loops of millions of clicks. Nobody will play them, and
    their cost is the difference of two nearly equal numbers, so no figure is offered."""


def converge(plan, x, tolerance, small, limit=6000, depth=16):
    """Solve x[n] = constant + dot(weights, pick(x)) in place, never below zero. Returns passes used.

    Gauss-Seidel passes with reduced-rank extrapolation. Repair loops make plain passes crawl:
    an item can bounce between the same few states thousands of times before it leaves them.
    A jump that does not bring the next pass closer is taken back. The first time that happens the
    solve starts over from zero: two worthless states that still credit each other with an old value
    lose it by a sliver per pass, while from zero they never gain it.
    Changes are judged relative to each value, or to `small` where the value is below it."""
    keys = [row[0] for row in plan]
    trail, jumped, last, cold = [], None, float('inf'), False
    for turn in range(1, limit + 1):
        worst = 0.
        for n, constant, weights, pick in plan:
            new = constant + dot(weights, pick(x))
            if new < 0:
                new = 0.
            change = abs(new - x[n]) / (new if new > small else small)
            if change > worst:
                worst = change
            x[n] = new
        if worst < tolerance:
            return turn
        if jumped:
            if worst > last:
                for n, value in zip(keys, jumped):
                    x[n] = value if cold else 0.
                depth = min(40, depth + 8) if cold else depth
                cold, jumped, trail, last = True, None, [], float('inf')
                continue
            jumped, trail = None, []
        last = worst
        trail.append([x[n] for n in keys])
        if len(trail) > depth:
            best = _extrapolate(trail, small)
            if best:
                jumped = trail[-1]
                for n, value in zip(keys, best):
                    x[n] = value if value > 0 else 0.
            else:
                trail = []
    return limit


def packed(flow, blank):
    """Weights and a fast reader for their states. Padded, because itemgetter returns no tuple for one key."""
    flow = list(flow) + [(0., blank)] * (2 - len(flow))
    return tuple(w for w, _ in flow), itemgetter(*(k for _, k in flow))


def _extrapolate(trail, small):
    """Reduced-rank extrapolation: the blend of recent iterates whose next step would be smallest.

    Solved by orthogonalisation, not normal equations. Near-endless loops differ from a true
    dead end in the seventh digit, and squaring the system would throw that digit away."""
    scale = [1 / v if v > small else 1 / small for v in trail[-1]]
    steps = [list(map(sub, q, p)) for p, q in zip(trail, trail[1:])]
    rest = list(map(mul, steps[0], scale))
    start = dot(rest, rest)
    if not start:
        return None
    basis, upper, along = [], [], []
    for p, q in zip(steps, steps[1:]):
        v = [(b - a) * w for a, b, w in zip(p, q, scale)]
        size = dot(v, v)
        column = []
        for _ in range(2):                           # The second sweep removes what rounding left behind.
            for i, u in enumerate(basis):
                h = dot(u, v)
                v = [x - h * y for x, y in zip(v, u)]
                if len(column) <= i:
                    column.append(h)
                else:
                    column[i] += h
        norm = dot(v, v)
        if not norm or norm < 1e-22 * size:
            break
        norm = math.sqrt(norm)
        u = [x / norm for x in v]
        h = -dot(u, rest)
        rest = [x + h * y for x, y in zip(rest, u)]
        basis.append(u)
        upper.append(column + [norm])
        along.append(h)
    if not basis:
        return None
    share = [0.] * len(basis)
    for i in reversed(range(len(basis))):
        share[i] = (along[i] - sum(upper[j][i] * share[j] for j in range(i + 1, len(basis)))) / upper[i][i]
    out = trail[0]
    for f, step in zip(share, steps):
        out = [x + f * d for x, d in zip(out, step)]
    return out


class Policy:
    """Smallest expected weighted spend per finished item, and the click that achieves it.

    Solved in gains, not costs. The gain of a state is what holding it saves over starting
    again, so a worthless item is exactly zero and a finish is worth one full restart. With
    finish chances near one in a hundred thousand the difference between two large costs
    would lose every useful digit."""

    def __init__(self, model, tolerance=1e-4):
        self.model = model
        self.base = model.weights[BASE]
        self.gain, self.chance, self.spend = ([0.] * (model.total + 1) for _ in range(3))     # One spare zero pads short flows.
        self.choice = [RESTART] * model.total
        self.sweeps = self.passes = 0
        self._flows = {}
        self._prepare()
        self._solve(tolerance)
        self.fresh = self.walk(model.normal)

    def _prepare(self):
        """Split the states into blocks that can be solved one after another.

        A fracture cannot be undone, so items with a given locked line never leave their block
        except to finish or to be abandoned. Within a block a replacement is a removal, then an
        addition, and the addition is shared by every Chaos grade and Omen that can reach it."""
        m = self.model
        blank = m.total
        ladder = sorted({*m.grades[id(EXALT)], *m.grades[id(CHAOS)]})
        p, s = m.side['P'], m.side['S']
        live = set(m.live)
        groups = defaultdict(list)
        for n in m.live:
            a, b = divmod(n, m.ns)
            locked = [(x, i) for x, side, state in (('P', p, a), ('S', s, b))
                      for i, code in enumerate(side.states[state][0]) if code in (FRACTURED, SEALED)]
            groups[tuple(locked)].append(n)
        self.blocks, lands = [], {}
        for locked in sorted(groups, key=lambda k: -len(k)):
            mixes = {floor: [] for floor in ladder}
            steps = []
            for n in groups[locked]:
                a, b = divmod(n, m.ns)
                for floor in ladder:
                    wp, outp = p.add[floor][a]
                    ws, outs = s.add[floor][b]
                    keep = lambda k: k in live or m.finished(k) and m.valid(k)
                    left = [(w / wp, k) for w, x, _ in outp for k in (x * m.ns + b,) if keep(k)]
                    right = [(w / ws, k) for w, x, _ in outs for k in (a * m.ns + x,) if keep(k)]
                    share = (wp / (wp + ws) if m.side_model == 'pool' else .5) if wp and ws else 1. if wp else 0.
                    mixes[floor].append((n, share, *packed(left, blank), *packed(right, blank)))
                fast, slow = [], []
                for action in m.actions(n):
                    cost = m.price(m.materials(action))
                    if action[0] == 'exalt':
                        fast.append((cost, action, None, None, 0.))
                    elif action[0] == 'chaos':
                        whittle = action[2] == 'W'
                        parts = [(q, mid) for q, mid, _ in m.removed(n, None if whittle else action[2], whittle)]
                        stay = 0.
                        for q, mid in parts:
                            key = mid, action[1]
                            if key not in lands:
                                lands[key] = to = defaultdict(float)
                                for share, k, _ in m.added(*key):
                                    to[k] += share
                            stay += q * lands[key].get(n, 0.)
                        if stay < 1 - 1e-12:         # Otherwise this click can never change the item.
                            fast.append((cost, action, *packed(parts, blank), stay))
                    else:
                        slow.append((action, *self._flow(n, action)))
                steps.append((n, fast, slow))
            self.blocks.append((mixes, steps))
        openings = [n for n in sorted(m.rare_of) if not m.finished(n)] + [m.normal]
        self.blocks.append(({}, [(n, (), [(x, *self._flow(n, x)) for x in m.actions(n)]) for n in openings]))

    def _solve(self, tolerance):
        """Newton steps on the price of starting again, `again`.

        For fixed clicks the gain of any state is chance * again - spend: its chance to finish on
        this item, and what the clicks until then cost. Neither depends on `again`, so one pair of
        linear solves prices those clicks at every restart price. The best achievable gain of a
        fresh item is convex in that price, which makes the steps monotone after the first."""
        m = self.model
        self.finished = [n for n in range(m.size) if m.finished(n)] + [n for n in m.rare_of if m.finished(n)]
        for n in self.finished:
            self.chance[n] = 1.
        self.again = 64. * (self.base + min(m.weights[x] for x in m.allowed))
        loops = [m.weights[x] for x in m.allowed if x in CHAOS.values() or x == ANNUL]
        ceiling = REACH * min(loops, default=self.base)
        while True:                                  # Cheap bracket: too low a price makes every item worthless.
            self._settle(.01)
            if self.gain[m.normal] > 0:
                break
            if self.again >= ceiling:
                raise OutOfReach('No plan finishes this item within a sensible number of clicks.')
            self.again = min(3 * self.again, ceiling)
        rough, close = .01, False
        for _ in range(60):
            if self.chance[m.normal] <= 0:           # Rounding closed every road. Raise the price and look again.
                self.again *= 1.5
                self._settle(rough)
                continue
            step = (self.gain[m.normal] - self.base) / self.chance[m.normal]
            self.again -= step
            if abs(step) < .05 * self.again:
                rough = tolerance
            moved = self._settle(rough)
            small = rough == tolerance and abs(step) <= tolerance * self.again
            if small and (close or not moved):       # Clicks that still swap here are equally good.
                break
            close = small

    def _settle(self, tolerance):
        """Best clicks for the current restart price. Returns how many sweeps changed a click.

        Each block starts from the exact worth of its old clicks, so gains only rise and a rough
        evaluation is enough while clicks still change. The final clicks are evaluated exactly."""
        for n in self.finished:
            self.gain[n] = self.again
        turns, stale = 0, False
        for block in self.blocks:
            if stale:                                # An earlier block changed, and this one leads into it.
                self._evaluate(block, tolerance)
            stale = self._price(block) or stale
            for _ in range(200):
                moved = self._improve(block, tolerance)
                if not moved:
                    break
                turns += 1
                stale = True
                for _ in range(60):
                    self._climb(block, 8)
                    if not self._improve(block, tolerance):
                        break
                self._evaluate(block, tolerance)
                self._price(block)
        return turns

    def _improve(self, block, tolerance):
        """Pick the best click everywhere. A change must gain more than rounding noise to count."""
        m, gain, again, choice = self.model, self.gain, self.again, self.choice
        mixes, steps = block
        mixed, sided = {}, {}
        for floor, rows in mixes.items():
            mix, left_, right_ = [0.] * (m.total + 1), {}, {}
            for n, share, wl, left, wr, right in rows:
                x = dot(wl, left(gain))
                y = dot(wr, right(gain))
                left_[n], right_[n] = x, y
                mix[n] = share * x + (1 - share) * y
            mixed[floor], sided[floor] = mix, (left_, right_)
        moved = 0
        for n, fast, slow in steps:
            old = gain[n]
            best, pick = (0., RESTART) if n != m.normal else (-again, choice[n])
            for cost, action, weights, parts, stay in fast:
                if parts is None:
                    _, floor, omen = action
                    q = (mixed[floor][n] if omen is None else sided[floor][omen == 'S'][n]) - cost
                else:
                    q = dot(weights, parts(mixed[action[1]])) - cost
                    if stay:
                        q = (q - stay * old) / (1 - stay)
                if q > best:
                    best, pick = q, action
            for action, cost, finish, weights, parts in slow:
                q = finish * again + dot(weights, parts(gain)) - cost
                if q > best:
                    best, pick = q, action
            if pick != choice[n] and best > old + tolerance / 10 * min(best, again - best + 1e-9):
                choice[n] = pick
                moved += 1
                gain[n] = best
        self.sweeps += 1
        return moved

    def _flow(self, n, action):
        key = n, action
        row = self._flows.get(key)
        if not row:
            cost, finish, flow, _ = self.model.edges(n, action)
            row = self._flows[key] = (cost, finish, *packed(flow, self.model.total))
        return row

    def _climb(self, block, passes):
        """A few cheap passes over the gains of the current clicks."""
        gain, again, choice = self.gain, self.again, self.choice
        plan = []
        for n, _, _ in block[1]:
            if choice[n] is not RESTART:
                cost, finish, weights, pick = self._flow(n, choice[n])
                plan.append((n, finish * again - cost, weights, pick))
        self.passes += converge(plan, gain, 1e-3, self.base / 100, passes)

    def _evaluate(self, block, tolerance):
        """Chance to finish and spend until then, for the current clicks."""
        # A fresh item is worth one base, next to finishes worth `again`. Resolve that difference.
        exact = min(tolerance / 100, self.base / self.again / 100)
        chances, spends = [], []
        for n, _, _ in block[1]:
            if self.choice[n] is RESTART:
                self.chance[n] = self.spend[n] = 0.
            else:
                cost, finish, weights, pick = self._flow(n, self.choice[n])
                chances.append((n, finish, weights, pick))
                spends.append((n, cost, weights, pick))
        self.passes += converge(chances, self.chance, exact, self.base / self.again / 100)
        self.passes += converge(spends, self.spend, exact, self.base / 100)

    def _price(self, block):
        """Gains at the current restart price. Items that are no longer worth their clicks are put
        down, which changes what leads to them, so it repeats until none is left."""
        gain, again, choice = self.gain, self.again, self.choice
        changed = False
        while True:
            drop = 0
            for n, _, _ in block[1]:
                gain[n] = self.chance[n] * again - self.spend[n]
                if gain[n] <= 0 and choice[n] is not RESTART and n != self.model.normal:
                    choice[n] = RESTART
                    drop += 1
            if not drop:
                return changed
            changed = True
            self._evaluate(block, 1e-4)

    def cost(self, n):
        """Expected weighted spend from here to a finished item, replacements included."""
        return self.again - self.gain[n]

    def walk(self, start):
        """Expected uses of every click on one item, from `start` to a finish or a restart."""
        m = self.model
        if m.finished(start):
            return dict(finish=1., uses={}, visits={})
        nexts = {n: m.edges(n, action)[2] for n, action in enumerate(self.choice) if action is not RESTART}
        seen, queue = {start}, [start]
        for n in queue:
            for _, k in nexts.get(n, ()):
                if k not in seen:
                    seen.add(k)
                    queue.append(k)
        # Inflow equations: every visit count is the sum of what feeds it.
        feeds = defaultdict(list)
        active = [n for n in queue if n in nexts]
        for n in active:
            for w, k in nexts[n]:
                feeds[k].append((w, n))
        visits = [0.] * (m.total + 1)
        converge([(n, float(n == start), *packed(feeds[n], m.total)) for n in active], visits, 1e-7,
               self.base / self.again / 100)
        uses, finish = defaultdict(float), 0.
        for n in active:
            _, done, _, scale = m.edges(n, self.choice[n])
            uses[self.choice[n]] += visits[n] * scale
            finish += visits[n] * done
        return dict(finish=min(1., finish), uses=dict(uses), visits={n: visits[n] for n in active})

    def bill(self, start=None):
        """Mean count of every material until finished, with replacement bases where needed."""
        m = self.model
        start = m.normal if start is None else start
        first = self.fresh if start == m.normal else self.walk(start)
        total = defaultdict(float)

        def charge(walked, times):
            for action, n in walked['uses'].items():
                for material in m.materials(action):
                    total[material] += n * times
        charge(first, 1)
        lost = max(0., 1 - first['finish'])
        repeats = 0.
        if lost > 1e-9:
            repeats = lost / self.fresh['finish']
            charge(self.fresh, repeats)
        bases = repeats + (start == m.normal)
        if bases:
            total[BASE] += bases
        clicks = sum(n for name, n in total.items() if name != BASE and not name.startswith('Omen'))
        return dict(materials=dict(total), clicks=clicks, bases=bases, finish=first['finish'],
                    weighted=sum(n * m.weights[name] for name, n in total.items()))

    def options(self, n):
        """Every legal click ranked by expected spend if you play on optimally afterwards."""
        m = self.model
        out = []
        for action in m.actions(n):
            e = m.edges(n, action)
            if e:
                gain = e[1] * self.again + sum(w * self.gain[k] for w, k in e[2]) - e[0]
                out.append((self.again - gain, action))
        if n != m.normal:
            out.append((self.again, RESTART))
        return sorted(out, key=lambda x: x[0])


def replay(policy, seed, start_lines=None, stock=None, max_clicks=5000000):
    """Craft one item click by click on individual families. Returns (finished, spend, clicks).

    This is the check on the compact model. Nothing here is averaged: each unrelated family
    blocks its own weight, and Omen of Whittling compares real modifier levels."""
    m = policy.model
    rng = random.Random(seed)
    pools = _draw_pools(m)
    goals = m.goals
    spend = defaultdict(int)
    stock = dict(stock) if stock is not None else None
    lines, rarity = ([list(x) for x in start_lines[1]], start_lines[0]) if start_lines else ([], 'normal')
    clicks = 0

    def afford(names):
        if stock is None:
            return True
        need = defaultdict(int)
        for name in names:
            need[name] += 1
        if any(stock.get(k, 0) < v for k, v in need.items()):
            return False
        for k, v in need.items():
            stock[k] -= v
        return True

    def draw(floor, only, cap):
        used = {s: sum(x[0] == s for x in lines) for s in SIDES}
        free = [s for s in SIDES if used[s] < cap and only in (None, s)]
        taken = {x[1] for x in lines}
        live = {s: pools[floor][s][2] - sum(pools[floor][s][3].get(f, 0) for f in taken) for s in free}
        free = [s for s in free if live[s] > 0]
        if len(free) == 2 and m.side_model == 'pool':
            side = 'P' if rng.random() * (live['P'] + live['S']) < live['P'] else 'S'
        else:
            side = rng.choice(free)
        rows, edges, total, _ = pools[floor][side]
        while True:
            row = rows[bisect_right(edges, rng.random() * total)]
            if row[1] not in taken:
                lines.append([side, row[1], row[2], ''])
                return

    def drop(only, whittle=False):
        loose = [x for x in lines if x[3] not in ('fractured', 'sealed') and only in (None, x[0])]
        if whittle:
            least = min(x[2] for x in loose)
            loose = [x for x in loose if x[2] == least]
        lines.remove(rng.choice(loose))

    def state():
        if rarity == 'normal':
            return m.normal
        parts = []
        for s in SIDES:
            side = m.side[s]
            codes = [ABSENT] * len(side.goals)
            soft = hard = 0
            for _, family, level, tag in (x for x in lines if x[0] == s):
                if family in goals:
                    i = [f for f, _ in side.goals].index(family)
                    codes[i] = (LOW if level < goals[family][1] else
                                m.code(tag))
                elif m.split and level < m.split:
                    soft += 1
                else:
                    hard += 1
            parts.append(side.index.get((tuple(codes), soft, hard)))
        if None in parts:
            return DEAD
        n = parts[0] * m.ns + parts[1]
        return m.settle(n, rarity == 'magic')

    while clicks < max_clicks:
        n = state()
        if n == DONE:
            return True, dict(spend), clicks
        action = RESTART if n == DEAD else policy.choice[n]
        if any(x[3] in ('fractured', 'sealed') and (x[1] not in goals or x[2] < goals[x[1]][1]) for x in lines):
            action = RESTART
        names = m.materials(action)
        if n == m.normal and rarity == 'normal' and start_lines is None and clicks == 0:
            names = [BASE] + names
        if not afford(names):
            return False, dict(spend), clicks
        for name in names:
            spend[name] += 1
        kind = action[0]
        clicks += kind != 'restart'
        if kind == 'restart':
            lines, rarity = [], 'normal'
        elif kind == 'transmute':
            rarity = 'magic'
            draw(action[1], None, 1)
        elif kind == 'augment':
            draw(action[1], None, 1)
        elif kind in ('regal', 'exalt'):
            rarity = 'rare'
            draw(action[1], action[2], 3)
        elif kind == 'annul':
            drop(action[1])
        elif kind == 'chaos':
            drop(None if action[2] == 'W' else action[2], action[2] == 'W')
            draw(action[1], None, 3)
        elif kind in ('essence', 'swap'):
            if kind == 'swap':
                drop(action[2])
            rarity = 'rare'
            lines.append([goals[action[1][1]][0], action[1][1], action[1][2], 'crafted'])
        elif kind == 'fracture':
            line = rng.choice(lines)
            line[3] = 'sealed' if line[3] == 'crafted' else 'fractured'
    return False, dict(spend), clicks


def _draw_pools(m):
    if not hasattr(m, '_pools'):
        m._pools = {}
        for floor in m.side['P'].add:
            m._pools[floor] = {}
            for s in SIDES:
                rows = at_floor([r for r in m.rows if r[0] == s], floor, m.rule)
                by = defaultdict(float)
                for r in rows:
                    by[r[1]] += r[5]
                edges = list(accumulate(r[5] for r in rows))
                m._pools[floor][s] = rows, edges, edges[-1] if edges else 0, dict(by)
    return m._pools


def simulate(policy, n=300, seed=1, start_lines=None, stock=None):
    """Seeded replays. Reports raw counts so the precision stays visible.

    `n` is fixed beforehand. Stopping once some click total is reached would favour long crafts."""
    runs = [replay(policy, seed * 100003 + i, start_lines, stock)[:2] for i in range(n)]
    total = len(runs)
    weights = policy.model.weights
    cost = sorted(sum(weights[k] * v for k, v in spend.items()) for _, spend in runs)
    mean = sum(cost) / total
    spread = (sum((x - mean) ** 2 for x in cost) / max(1, total - 1)) ** .5
    at = lambda q, xs: xs[min(total - 1, int(q * total))]
    names = sorted({k for _, spend in runs for k in spend})
    materials = {}
    for k in names:
        xs = sorted(spend.get(k, 0) for _, spend in runs)
        materials[k] = dict(mean=sum(xs) / total, p50=at(.5, xs), p90=at(.9, xs))
    return dict(runs=total, finished=sum(done for done, _ in runs), mean=mean, error=1.96 * spread / total ** .5,
                p50=at(.5, cost), p90=at(.9, cost), materials=materials, seed=seed)
