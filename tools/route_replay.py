"""Structured replay of a whole_item.complete() plan. Held research output.

explain() rebuilds a complete() plan click by click from the base, the goals and the item
state. Every statement comes from slot counts and families. It never reads the prose complete()
writes, never assigns odds and never promotes a route. Call it at the entry of complete() with
the same arguments minus stock. When it cannot stand behind a replay that matches complete(),
it returns status 'unsupported' and says why.

Result   {'status', 'steps', 'limits'}, safe for json.dumps
status   stop          nothing to spend
         determinate   every click adds a known line. Side, family and tier fixed, roll free
         projection    at least one random addition. The steps follow the no-miss branch
         unsupported   no replay. limits gives the reason
step     action, before, after, requires, on_hit, on_miss, control   text
         materials   {name: count} spent by this click
         evidence    reference URLs for this click
limits   list of text

control ends with the standing of the click's evidence:
  'Evidence: held.'      the local snapshot pins text or a class pool row for the action.
                         Still under review (review.md)
  'Evidence: unpinned.'  no snapshot text and no replay rule. A slot deduction plus a reference page
"""
from collections import Counter
from functools import lru_cache
from itertools import permutations
from typing import NamedTuple
import json
import re

from starts import ROOT, snapshot

SIDE = {'P': 'prefix', 'S': 'suffix'}
OTHER = {'P': 'S', 'S': 'P'}
CAP = 3  # explicit lines per side on a rare with ordinary limits
OMEN = {'P': 'Omen of Sinistral Exaltation', 'S': 'Omen of Dextral Exaltation'}
DB = 'https://poe2db.tw/us/'
STATUSES = ('stop', 'determinate', 'projection', 'unsupported')
KEYS = ('action', 'before', 'after', 'requires', 'on_hit', 'on_miss', 'control', 'materials', 'evidence')
RANDOM = ('Orb of Augmentation', 'Regal Orb', 'Exalted Orb')  # each use adds one line the player does not choose
HELD, UNPINNED, NONE = 'Evidence: held.', 'Evidence: unpinned.', 'Evidence: none needed.'


def url(name):
    return DB + name.replace(' ', '_')


def _count(n, word):
    return f"{n} {word}" + ('' if n == 1 else 'es' if word.endswith('x') else 's')


def _cap(text):
    return text[:1].upper() + text[1:]


def _low(text):
    return text[:1].lower() + text[1:]


@lru_cache(maxsize=1)
def _pinned():
    """What the local patch snapshot pins: tooltip text by material, and the crafted precaution."""
    snap = snapshot()
    rules = json.loads((ROOT / 'data/rules.json').read_text(encoding='utf-8-sig'))
    crafted = next(r for r in rules if r['id'] == 'crafted')
    return dict(patch=snap['patch'], checked=str(snap['checked'])[:10],
                text={x['name']: x['description'] for x in snap['items'] if x.get('description')},
                crafted=[u for u in crafted['sources'] if u.startswith(DB)][:1])


class Spot(NamedTuple):
    """One position on the no-miss branch: lines on each side and targets still missing on each side."""
    P: int
    S: int
    nP: int
    nS: int

    def count(self, s):
        return self.P if s == 'P' else self.S

    def need(self, s):
        return self.nP if s == 'P' else self.nS

    def open(self, s):
        return CAP - self.count(s)

    def fits(self, s):
        """Whether every missing target keeps a slot after one unwanted line lands on side s."""
        return self.open(s) - 1 >= self.need(s)

    def add(self, s, hit):
        d = self._asdict()
        d[s] += 1
        d['n' + s] -= int(hit)
        return Spot(**d)

    @property
    def occ(self):
        return f'{self.P}P / {self.S}S'

    @property
    def missing(self):
        return self.nP + self.nS


class Click(NamedTuple):
    kind: str       # augment, essence, regal, exalt
    mode: str       # forced, tight, adaptive, directed
    side: str = ''  # the side the click fixes, when it fixes one
    omen: str = ''


def _augment_side(goals, missing, p, rarity, essence):
    if rarity == 'magic' and sum(p.values()) == 1:
        open_side = 'S' if p['P'] == 1 else 'P'
        if any(goals[k]['side'] == open_side and (not essence or k != essence['family']) for k in missing):
            return open_side
    return None


def _orders(p, sides):
    """Every distinct side order for directed additions, with the omen each addition would need."""
    out = []
    for order in sorted(set(permutations(sides))):
        counts, ops = dict(p), []
        for s in order:
            ops.append((s, OMEN[s] if counts[OTHER[s]] < CAP else ''))
            counts[s] += 1
        out.append(ops)
    return out


def _clicks(goals, missing, p, rarity, essence, augment_side=None):
    """The decisions complete() takes, as data. Returns the clicks and the side orders compared."""
    p, need, clicks, orders = dict(p), list(missing), [], []
    if augment_side is None:
        augment_side = _augment_side(goals, need, p, rarity, essence)
    if augment_side:
        clicks.append(Click('augment', 'forced', augment_side))
        p[augment_side] += 1
    if essence:
        clicks.append(Click('essence', 'forced', essence['side']))
        p[essence['side']] += 1
        need.remove(essence['family'])
    sides_list = [goals[k]['side'] for k in need]
    if augment_side:
        sides_list.remove(augment_side)
    sides = tuple(sides_list)
    regal = rarity == 'magic' and not essence and bool(sides)
    tight = bool(sides) and all(p[s] + sides.count(s) == CAP for s in SIDE)
    if regal:
        clicks.append(Click('regal', 'tight' if tight else 'adaptive'))
    if tight:
        clicks += [Click('exalt', 'tight')] * (len(sides) - int(regal))
    elif regal:
        clicks += [Click('exalt', 'adaptive')] * (len(sides) - 1)
    elif sides:
        orders = _orders(p, sides)
        clicks += [Click('exalt', 'directed', s, omen)
                   for s, omen in min(orders, key=lambda ops: sum(bool(o) for _, o in ops))]
    return clicks, orders


def _unsupported(*why):
    return dict(status='unsupported', steps=[],
                limits=list(why) + ['No replay is shown for this route. Read the route text and review.md instead.'])


def _blockers(base, level, goals, held, used, rarity, essence, acquired):
    """States complete() would misread and states plan() never sends it. Any one withholds the replay."""
    if rarity not in ('magic', 'rare'):
        return ['Only magic and rare items are modelled.']
    if type(level) is not int or not goals:
        return ['An actual item level and at least one target are needed.']
    if set(used) - set(SIDE):
        return ['Only prefix and suffix slots are modelled.']
    p = {s: used.get(s, 0) for s in SIDE}
    cap = 1 if rarity == 'magic' else CAP
    if any(type(n) is not int or not 0 <= n <= cap for n in p.values()):
        return [f"A {rarity} item holds at most {cap} of each side. The slot counts given do not fit."]
    if len(held) != sum(p.values()) or any(sum(k in held and g['side'] == s for k, g in goals.items()) > p[s] for s in SIDE):
        return ['The lines held and the occupied slots disagree. Read the item again before planning.']
    why = []
    if not acquired and rarity != 'magic':
        why.append('A start that is not owned yet is modelled as a magic item only.')
    if not base.get('verified') or re.search(r'Modifiers? allowed', base.get('implicit') or '', re.I):
        why.append('This base has an unconfirmed ordinary drop gate or nonstandard affix limits. '
                   'The three-per-side model does not apply.')
    if base.get('drop') and base['drop'] > level:
        why.append(f"Ordinary {base['name']} starts at item level {base['drop']}. Item level {level} is below it.")
    for k, g in goals.items():
        if k in held and held[k] < g['level']:
            why.append(f"{k} is already present below the minimum. An addition cannot overwrite it, "
                       'and complete() would count it as done.')
    missing = [k for k in goals if k not in held]
    for k in missing:
        if goals[k]['level'] > level:
            why.append(f"{goals[k]['name']} needs ordinary item level {goals[k]['level']} or above. Item level is {level}.")
    for s, label in SIDE.items():
        n = sum(goals[k]['side'] == s for k in missing)
        if p[s] + n > CAP:
            why.append(f"Need {n} more {label} slots with only {CAP - p[s]} open.")
    if essence:
        if rarity != 'magic':
            why.append('An Essence step needs a magic item. This item is rare.')
        elif essence['family'] not in missing:
            why.append('The Essence line is not a missing target, so complete() returns no route.')
        elif essence['side'] != goals[essence['family']]['side']:
            why.append('The Essence line and the target sit on different sides.')
        elif essence['level'] > level:
            why.append(f"{essence['name']} lists its line at level {essence['level']}. Item level is {level}. "
                       'Whether the listed level gates the currency is unproven.')
    return why


class _Replay:
    def __init__(self, base, level, goals, held, p, rarity, essence, acquired, pin, augment_side=None):
        self.base, self.level, self.goals, self.held = base, level, goals, held
        self.rarity, self.essence, self.acquired, self.pin = rarity, essence, acquired, pin
        self.N = len(goals)
        self.missing = [k for k in goals if k not in held]
        self.first = Spot(p['P'], p['S'], *(sum(goals[k]['side'] == s for k in self.missing) for s in SIDE))
        self.augment_side = augment_side if augment_side is not None else _augment_side(goals, self.missing, p, rarity, essence)
        self.clicks, self.orders = _clicks(goals, self.missing, p, rarity, essence, self.augment_side)
        rest = [k for k in self.missing if not essence or k != essence['family']]
        self.by_side = {s: [k for k in rest if goals[k]['side'] == s] for s in SIDE}  # after any forced line
        self.trace = []  # (click, positions before it on the no-miss branch), filled by build()

    # ------------------------------------------------------------ names
    def short(self, k):
        """The tier name as a handle for the target. Step 1 spells out its effect, side and level."""
        g = self.goals[k]
        name = g.get('name')
        if not name or sum(x.get('name') == name for x in self.goals.values()) > 1:
            return g.get('effect') or k
        return name

    def full(self, k):
        g = self.goals[k]
        return f"{g['name']} · {g['effect']} ({SIDE[g['side']]}, level {g['level']}+)"

    def want(self, sp, s):
        """The lines that count as a hit on side s at this spot."""
        keys, n = self.by_side[s], sp.need(s)
        names = ' or '.join(self.short(k) for k in keys)
        return names if n == len(keys) else names + (', whichever is still missing' if n == 1 else ', any still missing')

    def left(self, sp, before_essence=False):
        """Targets still missing at this spot, with the room left on their side."""
        parts = []
        for s in SIDE:
            keys, n = self.by_side[s], sp.need(s)
            has_ess = before_essence and self.essence and self.essence['side'] == s
            if has_ess:
                n = max(0, n - 1)
            side_parts = []
            if has_ess:
                side_parts.append(self.short(self.essence['family']))
            if n:
                names = [self.short(k) for k in keys]
                side_parts.append(' + '.join(names) if n == len(keys) else
                                  f"either {names[0]} or {names[1]}" if len(keys) == 2 else
                                  f"{n} more from: " + ' / '.join(names))
            if side_parts:
                parts.append(' + '.join(side_parts) + f" ({SIDE[s]}, {sp.open(s)} open)")
        return ' and '.join(parts) or 'nothing'

    def done(self, sp):
        return self.N - sp.missing

    def then(self, sp, before_essence=False):
        return f"all {self.N} targets present" if not sp.missing else 'still missing ' + self.left(sp, before_essence=before_essence)

    def start(self):
        b = f"{self.base['name']} · item level {self.level} · {self.first.occ}"
        have = [k for k in self.goals if k in self.held]
        if self.acquired:
            text = f"Your {self.rarity} {b}. Holds {len(have)} of {self.N} targets"
            text += (': ' + ' + '.join(f"{self.short(k)} ({SIDE[self.goals[k]['side']]}, held at level {self.held[k]}, "
                                       f"needs {self.goals[k]['level']}+)" for k in have) if have else '') + '.'
            other = [k for k in self.held if k not in self.goals]
            if other:
                text += (f" {_count(len(other), 'other line')} kept as found: "
                         + ', '.join(k + (f' (level {self.held[k]})' if self.held[k] >= 0 else ' (special source)')
                                     for k in other) + '.')
        elif len(have) == 1:
            text = f"Magic {b}. Found with {self.full(have[0])}. No other explicit lines."
        elif have:
            text = (f"Magic {b}. Found together at these tiers or higher: "
                    + ' + '.join(self.full(k) for k in have) + '. No other explicit lines.')
        else:
            text = f"Magic {b}. No target line is required on it."
        if self.missing:
            text += ' Missing: ' + ' + '.join(self.full(k) for k in self.missing) + '.'
        return text

    def level_note(self):
        top = max(g['level'] for g in self.goals.values())
        drop = self.base.get('drop')
        return (f"Item level {self.level} covers every target tier (highest modifier level {top}"
                + (f", base drops from item level {drop}" if drop else '') + ').')

    # ------------------------------------------------------------ evidence
    def standing(self, click, materials):
        pin, quoted = self.pin, [m for m in materials if m in self.pin['text']]
        if click.kind == 'essence' or len(quoted) == len(materials):
            text = HELD + ''.join(f" {m} text pinned in the {pin['patch']} snapshot: “{pin['text'][m]}”." for m in quoted)
            if click.kind == 'essence':
                text += (' The line itself is the pinned class essence pool row.' if quoted else
                         f" No tooltip text is pinned for {materials[0]}. The pinned class essence pool row "
                         'is the only support for this line.')
            return text + ' Under review, not a released rule.'
        return (f"{UNPINNED} The {pin['patch']} snapshot pins no text and no replay rule for " + ' or '.join(materials)
                + ('. That the omen fixes the side is an assumption of the route with no pinned text behind it. '
                   'The linked pages are references only.' if click.omen else
                   '. What this step says about sides is a slot-count deduction. The linked page is a reference only.'))

    def evidence(self, click, materials):
        links = [url(m) for m in materials]
        return links + [u for u in (self.pin['crafted'] if click.kind == 'essence' else []) if u not in links]

    # ------------------------------------------------------------ branches
    def miss(self, sp, lands):
        """What an unwanted line does at one spot, from slot counts alone: (target still fits, target lost)."""
        alive, fatal = [], []
        for s in lands:
            to = sp.add(s, False)
            room = ((_count(to.open(s), 'open ' + SIDE[s] + ' slot') if to.open(s) else f"no open {SIDE[s]} slot")
                    + f" for {_count(sp.need(s), 'missing ' + SIDE[s] + ' target')}")
            if not sp.need(s):
                alive.append(f"a {SIDE[s]} ({to.occ}) lands on a side that needs nothing")
            elif sp.fits(s):
                alive.append(f"an unwanted {SIDE[s]} ({to.occ}) still leaves {room}")
            else:
                fatal.append(f"an unwanted {SIDE[s]} ({to.occ}) leaves {room}")
        return alive, fatal

    def on_miss(self, spots, lands_at, spent, tight=False):
        """Every miss class of one click, grouped by what it does to the full target."""
        alive, fatal = [], []
        for sp in spots:
            a, f = self.miss(sp, lands_at(sp))
            tag = f"at {sp.occ} " if len(spots) > 1 else ''
            alive += [tag + x for x in a]
            fatal += [tag + x for x in f]
        if tight:  # open slots equal missing targets on both sides at every spot, so each clause says the same
            fatal = ['any unwanted line takes a slot that a missing target needs, because open slots equal missing '
                     'targets on each side']
        out = []
        if alive:
            out.append(_cap('; '.join(alive)) + f". Then the full target still fits, but {spent} spent and the listed "
                       'materials no longer cover the path. Paste the result to replan.')
        if fatal:
            got = self.done(spots[0])
            rest = ('no missing target can still be added' if got == self.N - 1 else
                    f"at most {self.N - 1} can still fit")
            out.append(_cap('; '.join(fatal)) + '. Then the full target no longer fits by additions. Stop: keep the '
                       f"partial ({got} of {self.N} targets, {rest}) or restart on a spare.")
        out.append('A lower tier of a missing family takes that family’s only line and an addition cannot overwrite it. '
                   'Stop and paste the result to check for a recovery.')
        return ' '.join(out)

    def side_note(self, sp, lands, click):
        """Which side the next line can take at one spot, and whether that needs control."""
        needed = [s for s in SIDE if sp.need(s)]
        if len(lands) == 1:
            s = lands[0]
            return f"{_cap(SIDE[OTHER[s]])}es are full, so the line must be a {SIDE[s]}. No omen is needed."
        if len(needed) == 2:
            return ('Either side can take the line and both still need one.' if click.mode == 'tight'
                    else 'Either side can take the line and both still need a target. A plain orb is the listed click.')
        s = needed[0]
        return (f"Only a {SIDE[s]} is needed but a {SIDE[OTHER[s]]} slot is open, so a plain orb can land on either side. "
                f"Optional {OMEN[s]} forces a {SIDE[s]}. It is outside the listed materials.")

    # ------------------------------------------------------------ steps
    HIT = 'A hit means that family at the named tier or a higher one.'

    def go(self, i):
        last = i == len(self.clicks) - 1
        return ('Stop there. Any further addition is outside this objective and can only add an unneeded line.' if last
                else f"Continue with step {i + 2}.")

    def before(self, i, spots):
        if i == 0:
            return self.start()
        still_magic = self.clicks[i - 1].kind == 'augment'
        rarity = 'Magic' if still_magic else 'Rare'
        before_ess = still_magic and self.clicks[i].kind == 'essence'
        if len(spots) == 1:
            sp = spots[0]
            return f"{rarity} · {sp.occ}. {self.done(sp)} of {self.N} targets present. Still missing: {self.left(sp, before_essence=before_ess)}."
        return (f"{rarity} with {self.done(spots[0])} of {self.N} targets present, at one of: "
                + '; '.join(f"{sp.occ}, still missing {self.left(sp, before_essence=before_ess)}" for sp in spots) + '.')

    def augment_step(self, i, sp, click):
        """Orb of Augmentation on a 1-modifier magic item: magic capacity forces the open side."""
        s, o = click.side, OTHER[click.side]
        to = sp.add(s, True)
        mats = ['Orb of Augmentation']
        owner = 'Your 1-modifier magic item exactly as read above.' if self.acquired else 'The 1-modifier magic start above.'
        want = ' or '.join(self.short(k) for k in self.by_side[s])
        return dict(
            action='Orb of Augmentation', before=self.before(i, [sp]),
            after=f"Magic · {to.occ}. Added {SIDE[s]} from the ordinary pool. Existing line kept.",
            requires=f"{owner} Still magic at {sp.occ} with an open {SIDE[s]} slot. {self.level_note()}",
            on_hit=f"A {SIDE[s]} hit ({want}) gives {to.occ}, {self.then(to, before_essence=bool(self.essence))}. "
                   f"{self.HIT} {self.go(i)}",
            on_miss=self.on_miss([sp], lambda _: [s], 'the Orb of Augmentation is'),
            control=f"Controls the side by magic capacity with no omen: the {SIDE[o]} slot is occupied and a magic item "
                    f"holds at most 1 prefix and 1 suffix, so the added line must be a {SIDE[s]}. "
                    'Family, tier and roll are random. '
                    + ('Order: Augment while still magic before upgrading to rare, so misses stop without spending the '
                       'upgrade currency. ' if len(self.clicks) > 1 else '')
                    + self.standing(click, mats),
            materials={'Orb of Augmentation': 1}, evidence=self.evidence(click, mats)), [to]

    def stop_step(self):
        if self.acquired:
            return dict(action='Stop', before=self.start(), after='Unchanged.', requires='Nothing to spend.',
                        on_hit=f"The item already holds all {self.N} targets at their minimum tier or better. Keep it.",
                        on_miss='No miss branch. Nothing is rolled.',
                        control=f"No click, so no line is at risk. Any addition is outside this objective and can only "
                                f"add an unneeded line. {NONE}",
                        materials={}, evidence=[])
        return dict(action='Find the magic base', before='Nothing owned yet.', after=self.start(),
                    requires=f"A magic {self.base['name']} that already carries every line above on one item. " + self.level_note(),
                    on_hit=f"All {self.N} targets are present as found. Stop. No currency is needed.",
                    on_miss='A magic item with only part of the lines is a different start. Paste it under Continue a craft '
                            'instead of adding to it on this route.',
                    control=f"Nothing is controlled. How often this start appears and what it costs to find are unknown. {NONE}",
                    materials={}, evidence=[])

    def essence_step(self, i, sp):
        e, s = self.essence, self.essence['side']
        to = sp.add(s, True)
        mats = [e['name']]
        owner = ('The augmented magic item from step 1.' if i else
                 'Your magic item exactly as read above.' if self.acquired else
                 'The 1-modifier magic start above.' if len(self.held) == 1 else
                 'The magic start above, found with its lines together.')
        order_text = ('Order: apply after Orb of Augmentation hits while the item is still magic, so misses stop without '
                      'spending the Essence.' if i else
                      'Order: this is the first click because the essence needs a magic item, and any '
                      'other addition here would make the item rare first.')
        return dict(
            action=e['name'], before=self.before(i, [sp]),
            after=f"Rare · {to.occ}. New crafted {SIDE[s]}: {e['effect']}. Existing lines kept. "
                  f"{self.done(to)} of {self.N} targets present.",
            requires=f"{owner} Still magic: no Regal Orb or other addition first. No line of the {e['family']} family on it. "
                     f"No crafted line on it. {self.level_note()} The essence line is listed at level {e['level']}.",
            on_hit=f"The line is always added: {to.occ}, {self.then(to)}. {self.go(i)}",
            on_miss='No miss branch for the line. Side, family and tier are fixed. A low roll inside the tier still meets '
                    'the tier target. A minimum roll you set yourself is not checked here. If the item is not as required '
                    '(already rare, the family present, a crafted line present), do not apply it.',
            control=f"Controls rarity, side, family and tier: the item becomes rare with this exact {SIDE[s]}. Only the "
                    f"numeric roll varies. {order_text} The line counts as crafted, so no second "
                    f"guaranteed line is planned on this item. {self.standing(self.clicks[i], mats)}",
            materials={e['name']: 1}, evidence=self.evidence(self.clicks[i], mats)), [to]

    def random_step(self, i, spots, click):
        """A Regal Orb or a plain Exalted Orb: the side is not chosen, so each spot branches by side."""
        regal = click.kind == 'regal'
        material = 'Regal Orb' if regal else 'Exalted Orb'
        nxt, hits, notes = set(), [], []

        def lands_at(sp):  # no omen and no chosen side: any side with an open slot can take the line
            return [s for s in SIDE if sp.open(s) > 0]
        for sp in spots:
            lands = lands_at(sp)
            tag = f"At {sp.occ}: " if len(spots) > 1 else ''
            branch = []
            for s in lands:
                if sp.need(s):
                    to = sp.add(s, True)
                    nxt.add(to)
                    branch.append(f"a {SIDE[s]} hit ({self.want(sp, s)}) gives {to.occ}, {self.then(to)}")
            hits.append((tag + '; '.join(branch) if tag else _cap('; '.join(branch))) + '.')
            notes.append(tag + _low(self.side_note(sp, lands, click)) if tag else self.side_note(sp, lands, click))
        nxt = sorted(nxt, reverse=True)  # most prefixes first, the order the branches are named in
        got = self.done(spots[0]) + 1
        if regal:
            sp = spots[0]
            after = (f"Rare with one added random line: {sp.add('P', False).occ} if it is a prefix, "
                     f"{sp.add('S', False).occ} if it is a suffix. Existing lines kept. On a hit, {got} of {self.N} targets present.")
            requires = (('The augmented magic item from step 1. ' if i else
                         'Your magic item exactly as read above. ' if self.acquired else
                         'The 1-modifier magic start above. ' if len(self.held) == 1 else
                         'The magic start above, found with its lines together. ')
                        + f"Room for every missing target once rare: prefixes {sp.P} of {CAP} used with {sp.nP} missing, "
                          f"suffixes {sp.S} of {CAP} used with {sp.nS} missing. " + self.level_note())
            control = ('Controls rarity only: the magic item becomes rare with exactly one added line. Side, family, tier '
                       'and roll are random, and this plan uses no omen on it. ')
            idle = [s for s in SIDE if not sp.need(s)]
            control += ('Every open slot is needed once rare, so neither side is a wasted side. ' if click.mode == 'tight'
                        else f"No {SIDE[idle[0]]} target is missing, so only a {SIDE[OTHER[idle[0]]]} can be a hit. " if idle
                        else 'Both sides have a missing target and at least one side has spare room. ')
            if len(self.clicks) > i + 1:
                control += ('Order: Regal after Orb of Augmentation hits, because the later additions in this plan assume a rare item. '
                            if i else 'Order: Regal first, because the later additions in this plan assume a rare item. ')
        else:
            after = (f"Rare with one more random line. On a hit: {' or '.join(sp.occ for sp in nxt)}, "
                     f"{got} of {self.N} targets present.")
            requires = ('A rare item in a state listed under before: every earlier step was a hit. '
                        if i else 'Your rare item exactly as read above, with no line added since. ' + self.level_note() + ' ')
            if click.mode == 'tight':
                requires += 'Open slots equal missing targets on both sides. After any miss, stop and replan instead.'
                control = ('No directional omen: every open slot is needed by a missing target, so a plain orb cannot land '
                           'on an unneeded side. Each hit uses one slot and one target on the same side, so this holds '
                           'until the first miss. No side order to plan. ')
            else:
                requires += 'An open slot on the side of each missing target. After a miss, replan instead.'
                control = ('The side order cannot be fixed in advance: the earlier random results decide which side is '
                           'needed now. ')
            control += ' '.join(notes) + ' Family, tier and roll are random. '
        return dict(
            action=material, before=self.before(i, spots), after=after, requires=requires,
            on_hit=' '.join(hits) + ' ' + self.HIT + ' ' + self.go(i),
            on_miss=self.on_miss(spots, lands_at, f"the {material} is", click.mode == 'tight'),
            control=control + self.standing(click, [material]),
            materials={material: 1}, evidence=self.evidence(click, [material])), nxt

    def order_note(self, ops):
        sides = [s for s, _ in ops]
        spent = [sum(bool(o) for _, o in x) for x in self.orders]
        best, worst = min(spent), max(spent)
        if len(set(sides)) == 1:
            s = sides[0]
            return (f"No side order to choose: only {SIDE[s]}es are missing"
                    + (f" and {SIDE[OTHER[s]]}es are already full." if not best else
                       f". The {SIDE[OTHER[s]]} side stays open, so every orb needs its omen."))
        if best == worst:
            return (f"Side order is free here: every order spends {_count(best, 'directional omen')}, because neither side "
                    'fills before the last orb. Prefixes first is only the listed convention.')
        s = sides[0]
        return (f"Order matters: {SIDE[s]}es first. Once they are {CAP} of {CAP}, each later {SIDE[OTHER[s]]} is forced by "
                f"capacity with no omen. This order spends {_count(best, 'directional omen')}. "
                f"{_cap(SIDE[OTHER[s]])}es first would spend {worst}.")

    def directed_step(self, i, sp, click, first):
        """An Exalted Orb whose side is fixed, by an omen or by a full opposite side."""
        s, o = click.side, OTHER[click.side]
        to = sp.add(s, True)
        mats = ([click.omen] if click.omen else []) + ['Exalted Orb']
        ops = [(c.side, c.omen) for c in self.clicks if c.mode == 'directed']
        if click.omen:
            requires = (f"A rare item at {sp.occ} with {_count(sp.open(s), 'open ' + SIDE[s] + ' slot')}. "
                        f"Activate {click.omen} before the orb. The route counts one omen per orb.")
            control = f"Controls the side only: {click.omen} makes the added line a {SIDE[s]}. "
        else:
            requires = (f"A rare item at {sp.occ}: {SIDE[o]}es full ({CAP} of {CAP}) and "
                        f"{_count(sp.open(s), 'open ' + SIDE[s] + ' slot')}. No omen.")
            control = (f"Side fixed by capacity, not by an omen: {SIDE[o]}es are full, so the added line must be a {SIDE[s]}. ")
        requires += (' Every earlier step was a hit.' if i else ' ' + self.level_note()) + ' After a miss, replan instead.'
        control += 'Family, tier and roll are random. ' + (self.order_note(ops) + ' ' if first else '')
        return dict(
            action=' + '.join(mats), before=self.before(i, [sp]),
            after=f"Rare · {to.occ} with one new random {SIDE[s]}. On a hit, {self.done(to)} of {self.N} targets present.",
            requires=requires,
            on_hit=f"A {SIDE[s]} hit ({self.want(sp, s)}) gives {to.occ}, {self.then(to)}. "
                   f"{self.HIT} {self.go(i)}",
            on_miss=self.on_miss([sp], lambda _: [s], 'the ' + ' and the '.join(mats) + (' are' if click.omen else ' is')),
            control=control + self.standing(click, mats),
            materials={m: 1 for m in mats}, evidence=self.evidence(click, mats)), [to]

    # ------------------------------------------------------------ result
    def limits(self, steps):
        pin = self.pin
        out = [f"PoE2 {pin['patch']} snapshot, checked {pin['checked']}. Every rule used here is held for review "
               '(review.md). This replays a research route. It is not a released recipe.',
               'No odds. Hit and miss classes follow from slot counts and one line per family. Nothing here says how '
               'often a hit lands.' + (' Materials cover the no-miss branch only.' if self.clicks else '')]
        if self.clicks:
            held = [str(n) for n, s in enumerate(steps, 1) if HELD in s['control']]
            loose = [str(n) for n, s in enumerate(steps, 1) if UNPINNED in s['control']]
            out.append('Held evidence (pinned in the snapshot, under review): '
                       + ('step ' + ', '.join(held) if held else 'no step') + '. Unpinned (outside the pinned replay rules): '
                       + ('step ' + ', '.join(loose) if loose else 'no step') + '.')
        out.append('Ordinary limits assumed: a rare holds three prefixes and three suffixes. Fractured, desecrated, '
                   'corrupted and marked lines, sockets and exclusions between different families are not modelled. '
                   'No step removes or rerolls a line. Numeric rolls and minimum-roll thresholds are not checked.')
        if not self.acquired:
            out.append('The start is a requirement, not a finding. How often it appears and what it costs are unknown.')
        if any(c.kind == 'exalt' and c.mode == 'adaptive' for c in self.clicks):
            out.append('Optional Exaltation omens named under control are outside the listed materials, as in the route.')
        if self.acquired and any(k not in self.goals for k in self.held):
            out.append('Lines that are not targets are kept. Their value is not judged and no step removes one.')
        return out

    def build(self):
        if not self.clicks:
            steps = [self.stop_step()]
            return dict(status='stop', steps=steps, limits=self.limits(steps))
        steps, spots, first = [], [self.first], True
        for i, click in enumerate(self.clicks):
            self.trace.append((click, tuple(spots)))
            if click.kind == 'augment':
                step, spots = self.augment_step(i, spots[0], click)
            elif click.kind == 'essence':
                step, spots = self.essence_step(i, spots[0])
            elif click.mode == 'directed':
                step, spots = self.directed_step(i, spots[0], click, first)
                first = False
            else:
                step, spots = self.random_step(i, spots, click)
            steps.append(step)
        status = 'projection' if any(c.kind != 'essence' for c in self.clicks) else 'determinate'
        return dict(status=status, steps=steps, limits=self.limits(steps))


def explain(base, level, goals, held, used, rarity, essence, acquired, augment_side=None):
    """Click-by-click replay for the plan complete() builds from the same arguments. Mutates nothing."""
    try:
        pin = _pinned()
    except (ValueError, OSError, KeyError, IndexError, TypeError, StopIteration):
        return _unsupported('Local patch data could not be verified. Rebuild the snapshot before reading a replay.')
    try:
        why = _blockers(base, level, goals, held, used, rarity, essence, acquired)
        if why:
            return _unsupported(*why)
        return _Replay(base, level, goals, held, {s: used.get(s, 0) for s in SIDE}, rarity, essence, acquired, pin, augment_side=augment_side).build()
    except (KeyError, TypeError, AttributeError, ValueError):
        return _unsupported('The arguments do not have the shapes complete() uses.')


def mismatches(replay, route):
    """Differences between a replay and the finished route it should describe. Empty means they agree."""
    if replay.get('status') == 'unsupported':
        return []
    if not route:
        return ['complete() returned no route for these arguments.']
    spent = Counter()
    for step in replay['steps']:
        spent.update(step['materials'])
    out = []
    listed = route.get('materials') or {}
    differ = sorted(k for k in set(spent) | set(listed) if spent.get(k, 0) != listed.get(k, 0))
    if differ:
        out.append('The route and the replay disagree on materials: ' + ', '.join(differ) + '.')
    rolls = sum(any(m in step['materials'] for m in RANDOM) for step in replay['steps'])
    if 'randoms' in route and rolls != route['randoms']:
        out.append(f"The route counts {route['randoms']} random additions. The replay has {rolls}.")
    cited = {u for step in replay['steps'] for u in step['evidence']}
    if not set(route.get('links') or []) <= cited:
        out.append('The route cites sources the replay does not.')
    return out


def reconcile(replay, route):
    """The replay when it agrees with the finished route, otherwise an explicit unsupported result.

    plan() edits some routes after complete() returns, for example the recovery candidate that adds
    an annulment first. Call this on the final route so such a replay is withheld, not shown stale."""
    why = mismatches(replay, route)
    return _unsupported(*why) if why else replay
