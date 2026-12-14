"""Typed item-state and action-order search for bow and quiver starts. Held research only.

Reads the local snapshot read-only. Never executes an action, never assigns odds and never
releases a recipe. A positive status means: every modelled branch passes under the listed
rules and evidence grades. All of those rules are held in review.md.

Vocabulary
  DETERMINATE_COMPLETE   one forced chain, every line of the final item identified, targets met
  COMPLETE_ALL_BRANCHES  random steps exist, every enumerated branch still meets the targets
  PROJECTION             some enumerated branches meet the targets, others stop short. No odds
  ILLEGAL                a snapshot rule conflict (rarity, side capacity, family, class pool)
  CONSERVATIVE_BLOCK     blocked by a planning rule whose enforcement is unobserved (crafted cap)
  MISSING_EVIDENCE       behaviour unknown. Unknown is never reported as impossible
  FORBIDDEN_LOSS         at least one modelled branch removes a protected line
  UNSUPPORTED            the interaction has no evidence record. Kept as a lead, never positive
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from pathlib import Path
import argparse, json, re, sqlite3, sys

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'order_search/1'
RELEASE = 'held'
SLOTS = ('Bows', 'Quivers')
CAPACITY = {'normal': (0, 0), 'magic': (1, 1), 'rare': (3, 3)}
OMENS = {'dextral': ('S', 'Omen of Dextral Crystallisation'),
         'sinistral': ('P', 'Omen of Sinistral Crystallisation')}
POSITIVE = ('DETERMINATE_COMPLETE', 'COMPLETE_ALL_BRANCHES', 'PROJECTION')
ACCEPT = ('snapshot_text', 'register', 'caller_supplied')
DISCLAIMER = ('Held research output for PoE2 1.0.0b. Not a recipe, not a recommendation and not a '
              'probability. Branch counts are counts of modelled outcome classes, never odds. '
              'Consult review.md before any use.')
# Structural rules that the rule register does not hold under an ID of its own.
BUILTIN_RULES = {
    'rarity': 'Each action names the rarity it accepts. Snapshot tooltips and recipe rows.',
    'capacity': 'Magic holds one prefix and one suffix. Rare holds three of each. routes.md, Conquerors.md.',
    'family': 'One explicit line per modifier family. A guaranteed line needs its family free.',
    'class-pool': 'A material applies to a class only when the class pool lists a line for it.',
    'ilvl': 'A listed modifier level above the item level. Whether that gates the currency is unproven. mechanics.md.',
    'scope': 'Corrupted, fractured, desecrated and marked items are outside this model.',
    'ambiguous-line': 'The material lists several candidate lines for the class. Selection is unobserved.',
    'evidence': 'No snapshot text and no register row covers this exact material, omen and class.',
    'protect': 'A protected line is a start line marked keep or any line that meets a target.',
}


# ---------------------------------------------------------------- snapshot
@dataclass(frozen=True)
class Tier:
    slot: str
    side: str
    family: str
    level: int
    name: str = ''
    effect: str = ''


@dataclass(frozen=True)
class Line:
    """The guaranteed line a material adds on one class."""
    slot: str
    material: str
    side: str
    family: str
    level: int
    effect: str = ''
    pool: str = 'essence'  # essence = magic to rare. perfect_essence = rare, removes then adds


@dataclass(frozen=True)
class Base:
    base_id: str
    name: str
    slot: str
    status: str
    drop_level: int
    implicit: str = ''
    source: str = ''


@dataclass(frozen=True)
class Evidence:
    grade: str  # snapshot_text, register, caller_supplied, pool_row, none
    refs: tuple = ()

    def json(self):
        return {'grade': self.grade, 'refs': list(self.refs), 'release': RELEASE}


def _fams(family):
    return tuple(sorted(f for f in str(family).split('/') if f))


def material_kind(name, pool):
    if pool == 'essence':
        return 'essence'
    if name.startswith('Perfect Essence'):
        return 'perfect_essence'
    return 'alloy' if 'Alloy' in name else 'corrupted_essence'


class Snapshot:
    """Immutable game-data view. Build one by hand for synthetic tests or load() the SQLite file."""

    def __init__(self, patch, checked, tiers, lines, bases, rules=None, evidence=None):
        if not isinstance(patch, str) or not patch.strip():
            raise ValueError('patch required')
        self.patch, self.checked = patch, checked
        self.tiers = tuple(dict.fromkeys(tiers))
        self.lines = tuple(dict.fromkeys(lines))
        self.bases = tuple(bases)
        self.rules = dict(rules or {})
        self.evidence = dict(evidence or {})
        for t in self.tiers + self.lines:
            if t.slot not in SLOTS or t.side not in ('P', 'S') or type(t.level) is not int or not _fams(t.family):
                raise ValueError(f'bad pool row {t}')

    @classmethod
    def load(cls, path=None):
        path = Path(path or ROOT / 'ice-shot.sqlite').resolve()
        c = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        c.row_factory = sqlite3.Row
        try:
            gate = c.execute('SELECT scope FROM review_gate').fetchall()
            mats = c.execute('SELECT DISTINCT patch,checked FROM league_materials').fetchall()
            if len(gate) != 1 or len(mats) != 1 or gate[0]['scope'] != mats[0]['patch']:
                raise ValueError('Patch mismatch between review gate and material snapshot. Recheck before use.')
            q = ','.join('?' * len(SLOTS))
            tiers = [Tier(r['slot'], r['side'], r['family'], r['level'], r['name'] or '', r['effect'] or '')
                     for r in c.execute(f"SELECT DISTINCT slot,side,family,level,name,effect FROM game_data "
                                        f"WHERE pool='normal' AND slot IN ({q}) AND side IN ('P','S')", SLOTS)]
            lines = [Line(r['slot'], r['name'], r['side'], r['family'], r['level'], r['effect'] or '', r['pool'])
                     for r in c.execute(f"SELECT DISTINCT slot,name,side,family,level,effect,pool FROM game_data "
                                        f"WHERE pool IN ('essence','perfect_essence') AND slot IN ({q}) "
                                        f"AND side IN ('P','S') AND name!=''", SLOTS)]
            bases = [Base(r['base_id'], r['name'], r['category'] + 's', r['status'], int(float(r['db_drop_level'])),
                          r['db_implicit'] or '', r['db_page'] or '')
                     for r in c.execute("SELECT * FROM base_audit JOIN base_records USING(base_id) "
                                        "WHERE category IN ('Bow','Quiver')")]
            rules = {r['id']: {'release': r['release'], 'evidence': r['evidence'], 'claim': r['claim'],
                               'sources': json.loads(r['sources'])} for r in c.execute('SELECT * FROM rules')}
            if not {'crafted', 'remove-side'} <= rules.keys():
                raise ValueError('Rule register lacks crafted or remove-side. The removal model has no basis.')
            snap = cls(mats[0]['patch'], mats[0]['checked'], tiers, lines, bases, rules)
            snap.evidence = snap._register_evidence(
                c.execute('SELECT name,description,source FROM league_materials').fetchall(),
                c.execute('SELECT id,slot,rarity,materials,evidence FROM recipes').fetchall())
            return snap
        finally:
            c.close()

    def _register_evidence(self, texts, recipes):
        """Only exact records count. A tooltip covers its own action. A recipe row covers its own
        material, omen and class. Nothing transfers to a sibling tier or to another class."""
        ev = {}

        def add(key, grade, ref):
            old = ev.get(key)
            best = grade if not old or grade == 'snapshot_text' else old.grade
            ev[key] = Evidence(best, (old.refs if old else ()) + (ref,))
        for r in texts:
            d = r['description'] or ''
            if r['name'] == 'Orb of Augmentation' and d.startswith('Augments a Magic item'):
                add(('augment',), 'snapshot_text', r['source'])
            elif r['name'] == 'Regal Orb' and d.startswith('Upgrades a Magic item to a Rare item'):
                add(('regal',), 'snapshot_text', r['source'])
            elif d == 'Upgrades a Magic item to a Rare item, adding a guaranteed modifier':
                for slot in SLOTS:
                    if self.material(slot, r['name'], 'essence'):
                        add(('essence', slot, r['name']), 'snapshot_text', r['source'])
        slots = {'Bow': ('Bows',), 'Quiver': ('Quivers',), 'Bow or Quiver': SLOTS}
        for r in recipes:
            ref = f"recipe {r['id']} ({r['evidence']}, {RELEASE})"
            for slot in slots.get(r['slot'], ()):
                m = re.fullmatch(r'1 (Dextral|Sinistral) Crystallisation \+ 1 (.+)', r['materials'] or '')
                if r['rarity'] == 'rare' and m and self.material(slot, m[2], 'perfect_essence'):
                    add(('rare_essence', slot, m[2], m[1].lower()), 'register', ref)
                m = re.fullmatch(r'1 (.+)', r['materials'] or '')
                if r['rarity'] == 'magic' and m:
                    if m[1] == 'Regal Orb':
                        add(('regal',), 'register', ref)
                    elif self.material(slot, m[1], 'essence'):
                        add(('essence', slot, m[1]), 'register', ref)
        return ev

    def pool(self, slot, side, ilvl):
        return [t for t in self.tiers if t.slot == slot and t.side == side and t.level <= ilvl]

    def material(self, slot, name, pool):
        return [x for x in self.lines if x.slot == slot and x.material == name and x.pool == pool]

    def materials(self, slot, pool):
        return sorted({x.material for x in self.lines if x.slot == slot and x.pool == pool})

    def base(self, ref):
        rows = [b for b in self.bases if ref in (b.base_id, b.name) or str(ref).lower() == b.name.lower()]
        if len(rows) != 1 or rows[0].status != 'ordinary':
            raise ValueError('Unknown, ambiguous or special base. Check the exact metadata ID and availability.')
        return rows[0]

    def rule(self, rule_id):
        if rule_id in self.rules:
            return dict(self.rules[rule_id], id=rule_id)
        return {'id': rule_id, 'release': RELEASE, 'evidence': 'structural', 'claim': BUILTIN_RULES.get(rule_id, 'Not in this snapshot register.'), 'sources': []}


# ---------------------------------------------------------------- state
@dataclass(frozen=True)
class Mod:
    side: str
    families: tuple
    levels: tuple  # possible modifier levels. One entry when the tier is known
    source: str  # natural, observed, random, essence, perfect_essence, corrupted_essence, alloy
    crafted: bool = False
    keep: bool = False
    effect: str = ''
    material: str = ''  # the currency that crafted this line, when one did

    @property
    def family(self):
        return '/'.join(self.families)

    @property
    def label(self):
        flags = ''.join(f' {f}' for f, on in (('crafted', self.crafted), ('keep', self.keep)) if on)
        return f"{self.side} {self.family}[{','.join(map(str, self.levels))}] {self.source}{flags}"

    def json(self):
        d = {'side': self.side, 'family': self.family, 'levels': list(self.levels), 'source': self.source,
             'crafted': self.crafted, 'keep': self.keep}
        for k in ('effect', 'material'):
            if getattr(self, k):
                d[k] = getattr(self, k)
        return d


@dataclass(frozen=True)
class ItemState:
    patch: str
    slot: str
    base_id: str
    base_name: str
    ilvl: int
    rarity: str
    mods: tuple
    corrupted: bool = False
    origin: str = 'natural_magic'
    evidence: str = ''

    def __post_init__(self):
        object.__setattr__(self, 'mods', tuple(sorted(self.mods, key=lambda m: (m.side, m.families, m.levels, m.source, m.crafted, m.keep))))
        cap = CAPACITY[self.rarity]
        if self.count('P') > cap[0] or self.count('S') > cap[1]:
            raise ValueError(f'{self.rarity} capacity exceeded')
        seen = [f for m in self.mods for f in m.families]
        if len(seen) != len(set(seen)):
            raise ValueError('duplicate modifier family')

    def count(self, side):
        return sum(m.side == side for m in self.mods)

    def free(self, side):
        return CAPACITY[self.rarity]['PS'.index(side)] - self.count(side)

    def families(self):
        return {f for m in self.mods for f in m.families}

    def crafted(self):
        return [m for m in self.mods if m.crafted]

    def json(self):
        cap = CAPACITY[self.rarity]
        return {'base': self.base_name, 'base_id': self.base_id, 'slot': self.slot, 'ilvl': self.ilvl,
                'rarity': self.rarity, 'corrupted': self.corrupted, 'origin': self.origin,
                'occupancy': {'P': [self.count('P'), cap[0]], 'S': [self.count('S'), cap[1]]},
                'crafted_lines': len(self.crafted()), 'mods': [m.json() for m in self.mods]}


@dataclass(frozen=True)
class Target:
    """A named additional modifier: a family, optionally at or above a modifier level.

    A family can hold different lines. Four Perfect Essences share MartialWeaponGainedDamage. Set
    via to the material when only that exact guaranteed line counts. Without via any line of the
    family at or above min_level counts, natural or crafted."""
    family: str
    min_level: int = 0
    via: str = ''

    def met_by(self, mod):
        return self.family in mod.families and min(mod.levels) >= self.min_level and self.via in ('', mod.material)

    def json(self):
        return {'family': self.family, 'min_level': self.min_level, 'via': self.via}


def target_from_material(snap, slot, name):
    rows = [x for x in snap.lines if x.slot == slot and x.material == name]
    if len({(x.side, x.family) for x in rows}) != 1:
        raise ValueError('Material has no single line on this class')
    return Target(rows[0].family, rows[0].level, name)


def _lines(snap, slot, ilvl, lines, cap, need_role):
    if type(ilvl) is not int or not 1 <= ilvl <= 100:
        raise ValueError('Need the actual integer item level')
    mods = []
    for row in lines:
        row = tuple(row)
        if len(row) == 2 and not need_role:
            row += ('keep',)
        if len(row) != 3 or row[2] not in ('keep', 'disposable'):
            raise ValueError('Each line needs family, modifier level and keep or disposable')
        family, level, role = row
        tiers = [t for t in snap.tiers if t.slot == slot and t.family == family and t.level == level]
        if type(level) is not int or level > ilvl or len(tiers) != 1:
            raise ValueError(f'{family} {level}: not one ordinary tier at or below the item level')
        mods.append(Mod(tiers[0].side, _fams(family), (level,), 'natural', keep=role == 'keep', effect=tiers[0].effect))
    if not 1 <= len(mods) <= sum(cap) or any(sum(m.side == s for m in mods) > c for s, c in zip('PS', cap)):
        raise ValueError('Line count outside capacity for this rarity')
    return tuple(mods)


def magic_start(snap, base, ilvl, lines):
    """Natural magic start. lines: (family, modifier level[, 'keep'|'disposable']). Keep is the default."""
    b = snap.base(base)
    if type(ilvl) is int and ilvl < b.drop_level:
        raise ValueError('Below ordinary drop level. Special origin needs manual review.')
    return ItemState(snap.patch, b.slot, b.base_id, b.name, ilvl, 'magic',
                     _lines(snap, b.slot, ilvl, lines, CAPACITY['magic'], False), origin='natural_magic')


def observed_rare(snap, base, ilvl, lines, *, evidence, corrupted=False):
    """Alternative start: a rare the player already holds, exactly as inspected.

    Constraints. Every line must be an ordinary uncrafted tier at or below the item level and needs
    an explicit keep or disposable role. A reference to the observation is required. Fractured,
    desecrated, marked or crafted lines are outside this constructor. The engine does not model how
    the rare was obtained, what it cost or how often such a state appears.
    """
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError('Reference the observation: advanced item text, screenshot or trial row')
    b = snap.base(base)
    if type(ilvl) is int and ilvl < b.drop_level:
        raise ValueError('Below ordinary drop level. Special origin needs manual review.')
    mods = tuple(replace(m, source='observed') for m in _lines(snap, b.slot, ilvl, lines, CAPACITY['rare'], True))
    return ItemState(snap.patch, b.slot, b.base_id, b.name, ilvl, 'rare', mods, corrupted, 'observed_rare', evidence.strip())


# ---------------------------------------------------------------- actions
@dataclass(frozen=True)
class Action:
    kind: str  # augment, regal, essence, rare_essence
    material: str = ''
    omen: str = ''

    @property
    def name(self):
        if self.kind == 'augment':
            return 'Orb of Augmentation'
        if self.kind == 'regal':
            return 'Regal Orb'
        return self.material if not self.omen else f'{OMENS[self.omen][1]} + {self.material}'

    def materials(self):
        if self.kind in ('augment', 'regal'):
            return {self.name: 1}
        return {self.material: 1} | ({OMENS[self.omen][1]: 1} if self.omen else {})

    def key(self, slot):
        if self.kind in ('augment', 'regal'):
            return (self.kind,)
        return (self.kind, slot, self.material) + ((self.omen,) if self.kind == 'rare_essence' else ())


AUGMENT, REGAL = Action('augment'), Action('regal')


def essence(material):
    return Action('essence', material)


def rare_essence(material, omen=''):
    if omen not in ('', *OMENS):
        raise ValueError('omen is dextral, sinistral or empty')
    return Action('rare_essence', material, omen)


@dataclass(frozen=True)
class Refusal:
    kind: str
    rule: str
    detail: str

    def json(self):
        return {'kind': self.kind, 'rule': self.rule, 'detail': self.detail}


@dataclass(frozen=True)
class Outcome:
    state: ItemState
    label: str
    added: object = None
    removed: object = None


@dataclass(frozen=True)
class Applied:
    action: Action
    evidence: Evidence
    kind: str = ''  # forced, random_addition, random_removal
    outcomes: tuple = ()
    refusal: object = None


def evidence_for(snap, state, action, extra=None):
    if extra and action.name in extra:
        return Evidence('caller_supplied', (str(extra[action.name]),))
    found = snap.evidence.get(action.key(state.slot))
    if found:
        return found
    pool = {'essence': 'essence', 'rare_essence': 'perfect_essence'}.get(action.kind)
    if pool and snap.material(state.slot, action.material, pool):
        return Evidence('pool_row', ('class pool row only. No tooltip or register row for this exact interaction',))
    return Evidence('none')


def _random_adds(snap, state, sides, split):
    """One outcome class per eligible family, split again at each target threshold."""
    held, out = state.families(), []
    for side in sides:
        by = {}
        for t in snap.pool(state.slot, side, state.ilvl):
            if not held & set(_fams(t.family)):
                by.setdefault(t.family, []).append(t.level)
        for family, levels in sorted(by.items()):
            cuts = [c for c in split.get(family, ())]
            bands = {}
            for lv in sorted(levels):
                bands.setdefault(sum(lv >= c for c in cuts), []).append(lv)
            out += [Mod(side, _fams(family), tuple(b), 'random') for b in bands.values()]
    return out


def apply(snap, state, action, *, split=None, extra=None):
    """All modelled outcomes of one action on one exact state, or the reason there are none.

    Nothing is sampled. A removal lists one outcome per eligible line. An ordinary random
    addition lists one outcome class per eligible family and tier band."""
    ev = evidence_for(snap, state, action, extra)

    def no(kind, rule, detail):
        return Applied(action, ev, refusal=Refusal(kind, rule, detail))

    def grow(mods, rarity=None):
        return replace(state, mods=tuple(mods), rarity=rarity or state.rarity)
    if state.corrupted:
        return no('OUT_OF_SCOPE', 'scope', 'Corrupted item. No modification is modelled.')
    if action.kind in ('augment', 'regal'):
        if state.rarity != 'magic':
            return no('ILLEGAL', 'rarity', f'{action.name} needs a magic item. This item is {state.rarity}.')
        sides = [s for s in 'PS' if not state.count(s)] if action.kind == 'augment' else ['P', 'S']
        if not sides:
            return no('ILLEGAL', 'capacity', 'Magic item already holds one prefix and one suffix.')
        adds = _random_adds(snap, state, sides, split or {})
        if not adds:
            return no('ILLEGAL', 'class-pool', 'No eligible ordinary tier at this item level.')
        rarity = 'rare' if action.kind == 'regal' else 'magic'
        return Applied(action, ev, 'random_addition',
                       tuple(Outcome(grow(state.mods + (m,), rarity), f'adds {m.label}', added=m) for m in adds))
    pool = 'essence' if action.kind == 'essence' else 'perfect_essence'
    rows = snap.material(state.slot, action.material, pool)
    if not rows:
        return no('ILLEGAL', 'class-pool', f'{action.material} lists no line for {state.slot} in the {pool} pool.')
    if len({(r.side, r.family) for r in rows}) != 1:
        return no('MISSING_EVIDENCE', 'ambiguous-line', f'{action.material} lists {len(rows)} candidate lines here.')
    row = rows[0]
    need = 'magic' if action.kind == 'essence' else 'rare'
    if state.rarity != need:
        return no('ILLEGAL', 'rarity', f'{action.material} needs a {need} item. This item is {state.rarity}.')
    if state.crafted():
        return no('CONSERVATIVE_BLOCK', 'crafted',
                  f'Item already holds a crafted line ({state.crafted()[0].label}). A second guaranteed line is '
                  'not planned. Refusal or replacement by the client is unobserved in 1.0.')
    if row.level > state.ilvl:
        return no('MISSING_EVIDENCE', 'ilvl', f'{action.material} line is listed at level {row.level}. Item level is '
                  f'{state.ilvl}. Whether the listed level gates this currency is unproven.')
    fams = set(_fams(row.family))
    new = Mod(row.side, _fams(row.family), (row.level,), material_kind(action.material, pool), crafted=True, effect=row.effect,
              material=action.material)
    clash = [m for m in state.mods if fams & set(m.families)]
    if action.kind == 'essence':
        if clash:
            return no('ILLEGAL', 'family', f'{row.family} is already present as {clash[0].label}.')
        return Applied(action, ev, 'forced', (Outcome(grow(state.mods + (new,), 'rare'), f'adds {new.label}', added=new),))
    side = OMENS[action.omen][0] if action.omen else None
    candidates = [m for m in state.mods if side in (None, m.side)]
    if not candidates:
        return no('MISSING_EVIDENCE', 'remove-side', f'No {side} line to remove. Behaviour with an empty removal side is unobserved.')
    if clash and all(c in candidates for c in clash):
        if len(candidates) == 1:
            return no('MISSING_EVIDENCE', 'family', f'The only removable line {clash[0].label} holds the incoming family. '
                      'Whether the family check runs before or after removal is unknown.')
        return no('MISSING_EVIDENCE', 'family', f'{clash[0].label} holds the incoming family and is only one of '
                  f'{len(candidates)} removable lines. Check order and branch behaviour are unknown.')
    if clash:
        return no('ILLEGAL', 'family', f'{row.family} stays on the item as {clash[0].label} after any modelled removal.')
    room = [state.count(row.side) - (c.side == row.side) < CAPACITY['rare']['PS'.index(row.side)] for c in candidates]
    if not any(room):
        return no('ILLEGAL', 'capacity', f'{row.side} side stays full after removal ({state.count("P")}P{state.count("S")}S). '
                  'The guaranteed line has no slot. Client refusal is unobserved.')
    if not all(room):
        return no('MISSING_EVIDENCE', 'capacity', 'Some removal branches leave no slot for the guaranteed line. '
                  'Behaviour is unobserved.')
    outs = tuple(Outcome(grow([m for m in state.mods if m is not c] + [new]), f'removes {c.label}, adds {new.label}',
                         added=new, removed=c) for c in candidates)
    return Applied(action, ev, 'forced' if len(outs) == 1 else 'random_removal', outs)


# ---------------------------------------------------------------- search
@dataclass
class Option:
    action: Action
    applied: Applied
    children: tuple
    status: str
    steps: int
    materials: dict
    shortfall: object


@dataclass
class Node:
    state: ItemState
    status: str  # a POSITIVE status, ALREADY_MET or INCOMPLETE
    missing: tuple
    best: object = None
    options: tuple = ()
    rejected: tuple = ()
    leads: tuple = ()


def _combine(statuses):
    done = [s in ('ALREADY_MET', 'DETERMINATE_COMPLETE', 'COMPLETE_ALL_BRANCHES') for s in statuses]
    if all(done):
        return 'DETERMINATE_COMPLETE' if len(statuses) == 1 and statuses[0] != 'COMPLETE_ALL_BRANCHES' else 'COMPLETE_ALL_BRANCHES'
    return 'PROJECTION' if any(done) or 'PROJECTION' in statuses else None


class OrderSearch:
    """Bounded forward search. Each state keeps exact side occupancy, families, sources and roles.

    targets        named additional modifiers that must all be present at the end
    max_steps      depth bound. A negative result holds inside this bound only
    stock          optional material counts. Shortfall orders plans. It never changes legality
    accept         evidence grades allowed to support a positive conclusion
    extra_evidence {action name: reference} supplied by the caller for an otherwise unsupported action
    relevant_only  consider only materials whose guaranteed line is a target family
    """

    def __init__(self, snap, targets, *, max_steps=4, stock=None, accept=ACCEPT, extra_evidence=None, relevant_only=True):
        targets = tuple(Target(t) if isinstance(t, str) else t for t in targets)
        if not targets or len({t.family for t in targets}) != len(targets):
            raise ValueError('Name at least one target family, each once')
        if type(max_steps) is not int or not 0 <= max_steps <= 8:
            raise ValueError('max_steps must be 0..8')
        if stock is not None and any(type(n) is not int or n < 0 for n in stock.values()):
            raise ValueError('stock counts must be nonnegative integers')
        for t in targets:
            if not any(t.family in _fams(x.family) and t.via in ('', getattr(x, 'material', '')) for x in snap.tiers + snap.lines):
                raise ValueError(f'Unknown target {t.family} {t.via}'.strip())
        self.snap, self.targets, self.max_steps, self.stock = snap, targets, max_steps, stock
        self.accept, self.extra, self.relevant_only = tuple(accept), dict(extra_evidence or {}), relevant_only
        self.split = {t.family: (t.min_level,) for t in targets if t.min_level}
        self.memo, self.blockers = {}, {}

    def missing(self, state):
        return tuple(t for t in self.targets if not any(t.met_by(m) for m in state.mods))

    def protected(self, mod):
        return mod.keep or any(t.met_by(mod) for t in self.targets)

    def catalog(self, state):
        def wanted(name, pool):
            return not self.relevant_only or any(t.family in _fams(x.family) and t.via in ('', name)
                                                 for x in self.snap.material(state.slot, name, pool) for t in self.targets)
        acts = []
        if state.rarity == 'magic':
            acts += [AUGMENT, REGAL] + [essence(n) for n in self.snap.materials(state.slot, 'essence') if wanted(n, 'essence')]
        if state.rarity == 'rare':
            acts += [rare_essence(n, o) for n in self.snap.materials(state.slot, 'perfect_essence')
                     if wanted(n, 'perfect_essence') for o in ('dextral', 'sinistral', '')]
        return acts

    def check(self, state, action):
        """apply() plus the two search-level exclusions: forbidden loss and unsupported evidence."""
        ap = apply(self.snap, state, action, split=self.split, extra=self.extra)
        if ap.refusal:
            return ap, ap.refusal
        lost = [o for o in ap.outcomes if o.removed is not None and self.protected(o.removed)]
        if lost:
            names = sorted({o.removed.label for o in lost})
            every = 'every' if len(lost) == len(ap.outcomes) else f'{len(lost)} of {len(ap.outcomes)}'
            return ap, Refusal('FORBIDDEN_LOSS', 'remove-side', f'{every} modelled removal branch(es) destroy a protected line: ' + '; '.join(names))
        if ap.evidence.grade not in self.accept:
            return ap, Refusal('UNSUPPORTED', 'evidence', f'Evidence grade {ap.evidence.grade} for {action.name} on {state.slot}. Excluded from positive conclusions.')
        return ap, None

    def _cost(self, action, children):
        mats = dict(action.materials())
        for k in {k for c in children for k in (c.best.materials if c.best else {})}:
            mats[k] = mats.get(k, 0) + max((c.best.materials.get(k, 0) if c.best else 0) for c in children)
        steps = 1 + max((c.best.steps if c.best else 0) for c in children)
        short = None if self.stock is None else {k: v - self.stock.get(k, 0) for k, v in sorted(mats.items()) if v > self.stock.get(k, 0)}
        return steps, mats, short

    def solve(self, state, left=None):
        left = self.max_steps if left is None else left
        if (state, left) in self.memo:
            return self.memo[state, left]
        missing = self.missing(state)
        node = Node(state, 'INCOMPLETE' if missing else 'ALREADY_MET', missing)
        self.memo[state, left] = node
        if not missing:
            return node
        options, rejected, leads = [], [], []
        for action in self.catalog(state) if left else ():
            ap, why = self.check(state, action)
            if why and why.kind != 'UNSUPPORTED':
                rejected.append((action, why, ap.evidence))
                self._note(action, why)
                continue
            children = tuple(self.solve(o.state, left - 1) for o in ap.outcomes)
            status = _combine([c.status for c in children])
            if status == 'DETERMINATE_COMPLETE' and ap.kind != 'forced':
                status = 'COMPLETE_ALL_BRANCHES'
            opt = Option(action, ap, children, status or 'NO_PROGRESS', *self._cost(action, children))
            if why:
                leads.append(opt)
                self._note(action, why)
            elif status:
                options.append(opt)
            else:
                rejected.append((action, Refusal('NO_PROGRESS', 'protect', 'Legal, but no modelled branch reaches the targets inside the step bound.'), ap.evidence))
        options.sort(key=lambda o: (POSITIVE.index(o.status), sum((o.shortfall or {}).values()), o.steps, sum(o.materials.values()), o.action.name))
        node.options, node.rejected, node.leads = tuple(options), tuple(rejected), tuple(leads)
        if options:
            node.best, node.status = options[0], options[0].status
        return node

    def _note(self, action, why):
        key = (why.kind, why.rule, action.name)
        n, detail = self.blockers.get(key, (0, why.detail))
        self.blockers[key] = (n + 1, detail)

    # ------------------------------------------------------------ output
    def _option_json(self, o, depth):
        groups = {}
        for out, child in zip(o.applied.outcomes, o.children):
            sig = (child.status, child.best.action.name if child.best else None, tuple(t.family for t in child.missing))
            groups.setdefault(sig, []).append((out, child))
        classes = [{'count': len(g), 'members': [out.label for out, _ in g], 'status': sig[0],
                    'next': self._node_json(g[0][1], depth + 1)} for sig, g in groups.items()]
        return {'action': o.action.name, 'kind': o.applied.kind, 'status': o.status, 'evidence': o.applied.evidence.json(),
                'steps_worst_branch': o.steps, 'materials_worst_branch': o.materials, 'shortfall': o.shortfall,
                'outcome_classes': classes, 'counts_are_not_odds': True}

    def _node_json(self, node, depth=0):
        d = {'state': node.state.json(), 'status': node.status, 'missing_targets': [t.json() for t in node.missing]}
        if node.best:
            d['decision'] = 'apply'
            d['plan'] = self._option_json(node.best, depth)
            d['other_options'] = [{'action': o.action.name, 'status': o.status} for o in node.options[1:]]
        else:
            d['decision'] = 'stop'
        if node.rejected:
            d['rejected'] = [{'action': a.name, **w.json()} for a, w, _ in node.rejected]
        if node.leads:
            d['leads'] = [{'action': o.action.name, 'would_be': o.status, 'evidence': o.applied.evidence.grade} for o in node.leads]
        return d

    def result(self, start):
        """Machine-readable answer for one start. Safe to pass straight to json.dumps."""
        if start.patch != self.snap.patch:
            raise ValueError('State and snapshot patch differ')
        root = self.solve(start)
        routes = [dict(self._option_json(o, 0), positive=True) for o in root.options]
        routes += [{'action': a.name, 'status': w.kind, 'positive': False, 'reason': w.json(), 'evidence': ev.json()}
                   for a, w, ev in root.rejected]
        routes += [dict(self._option_json(o, 0), status='UNSUPPORTED', would_be=o.status, positive=False) for o in root.leads]
        for i, r in enumerate(routes, 1):
            r['rank'] = i
        open_kinds = ('MISSING_EVIDENCE', 'CONSERVATIVE_BLOCK', 'UNSUPPORTED', 'OUT_OF_SCOPE')
        blockers = [{'kind': k, 'rule': r, 'action': a, 'states': n, 'example': d} for (k, r, a), (n, d) in sorted(self.blockers.items())]
        status = root.status
        if status == 'INCOMPLETE':
            status = 'UNRESOLVED' if any(b['kind'] in open_kinds for b in blockers) else 'NO_ROUTE_IN_SCOPE'
        caveats = [DISCLAIMER, f'Negative results hold only for {self.max_steps} steps, the listed actions and this snapshot.',
                   'A random line added on the way is unprotected unless it meets a target.']
        if start.origin == 'observed_rare':
            caveats.append('Supplied observed rare. How it was obtained, its cost and its frequency are not modelled. '
                           'Hidden properties are as declared, not verified.')
        used = sorted({b['rule'] for b in blockers} | {r['reason']['rule'] for r in routes if 'reason' in r})
        return {'schema': SCHEMA, 'patch': self.snap.patch, 'snapshot_checked': self.snap.checked, 'release': RELEASE,
                'status': status, 'positive': status in POSITIVE, 'start': dict(start.json(), evidence=start.evidence),
                'objective': {'targets': [t.json() for t in self.targets],
                              'protected': [m.json() for m in start.mods if self.protected(m)]},
                'bounds': {'max_steps': self.max_steps, 'accept_grades': list(self.accept), 'relevant_only': self.relevant_only,
                           'stock': self.stock, 'actions': ['Orb of Augmentation', 'Regal Orb', 'class essence pool',
                                                            'class perfect_essence pool with Dextral, Sinistral or no omen']},
                'routes': routes, 'stop': self._node_json(root) if not root.best else None,
                'open_questions': [b for b in blockers if b['kind'] in open_kinds],
                'blockers': blockers, 'rules': [self.snap.rule(r) for r in used], 'caveats': caveats}

    # ------------------------------------------------------------ fixed order
    def replay(self, start, actions):
        """Apply a fixed action order on every branch. Stops a branch when the targets are met,
        when a step is refused or when a protected line is lost. Used to compare orders."""
        leaves, unsupported, random_steps = [], {}, set()

        def walk(state, i, path):
            missing = self.missing(state)
            if not missing:
                return leaves.append({'result': 'COMPLETE', 'step': i, 'path': path, 'state': state})
            if i == len(actions):
                return leaves.append({'result': 'INCOMPLETE', 'step': i, 'path': path, 'state': state, 'missing': missing})
            ap = apply(self.snap, state, actions[i], split=self.split, extra=self.extra)
            if ap.refusal:
                return leaves.append({'result': 'REFUSED', 'step': i + 1, 'path': path, 'state': state,
                                      'action': actions[i].name, 'reason': ap.refusal, 'missing': missing})
            if ap.evidence.grade not in self.accept:
                unsupported[actions[i].name] = ap.evidence.grade
            if ap.kind != 'forced':
                random_steps.add(actions[i].name)
            for o in ap.outcomes:
                if o.removed is not None and self.protected(o.removed):
                    leaves.append({'result': 'FORBIDDEN_LOSS', 'step': i + 1, 'path': path + (o.label,), 'state': o.state,
                                   'action': actions[i].name, 'reason': Refusal('FORBIDDEN_LOSS', 'remove-side', f'destroys {o.removed.label}')})
                else:
                    walk(o.state, i + 1, path + (o.label,))
        walk(start, 0, ())
        kinds = {x['reason'].kind for x in leaves if 'reason' in x}
        done = [x['result'] == 'COMPLETE' for x in leaves]
        if 'FORBIDDEN_LOSS' in kinds:
            structural = 'FORBIDDEN_LOSS'
        elif all(done):
            structural = 'DETERMINATE_COMPLETE' if len(leaves) == 1 and not random_steps else 'COMPLETE_ALL_BRANCHES'
        elif any(done):
            structural = 'PROJECTION'
        elif kinds & {'MISSING_EVIDENCE', 'OUT_OF_SCOPE'}:
            structural = 'UNKNOWN'
        else:
            structural = 'HELD_BLOCKED' if 'CONSERVATIVE_BLOCK' in kinds else 'FAILS'
        status = 'UNSUPPORTED' if unsupported and structural in POSITIVE else structural
        groups = {}
        for x in leaves:
            why = x.get('reason')
            sig = (x['result'], x['step'], x.get('action'), why.kind if why else None, why.rule if why else None,
                   tuple(t.family for t in x.get('missing', ())))
            groups.setdefault(sig, []).append(x)
        classes = [{'result': s[0], 'at_step': s[1], 'action': s[2], 'count': len(g),
                    'reason': g[0]['reason'].json() if 'reason' in g[0] else None, 'missing_targets': list(s[5]),
                    'examples': [' -> '.join(x['path']) or 'start' for x in g[:8]], 'example_state': g[0]['state'].json()}
                   for s, g in groups.items()]
        return {'schema': SCHEMA, 'patch': self.snap.patch, 'release': RELEASE, 'order': [a.name for a in actions],
                'status': status, 'structural_status': structural, 'positive': status in POSITIVE,
                'unsupported_steps': unsupported, 'random_steps': sorted(random_steps), 'materials_if_all_steps_used': _sum(a.materials() for a in actions),
                'leaf_classes': classes, 'counts_are_not_odds': True, 'start': start.json(),
                'targets': [t.json() for t in self.targets]}

    def compare(self, a, b, *, label_a='A', label_b='B'):
        """Pair two (start, actions) cases. Returns both replays and the leaf classes that differ."""
        ra, rb = self.replay(*a), self.replay(*b)

        def misses(r):
            return [{'result': c['result'], 'at_step': c['at_step'], 'action': c['action'], 'count': c['count'], 'reason': c['reason'],
                     'missing_targets': c['missing_targets'], 'example': c['examples'][0]} for c in r['leaf_classes'] if c['result'] != 'COMPLETE']
        return {'schema': SCHEMA, 'release': RELEASE, 'differs': ra['status'] != rb['status'],
                label_a: {'status': ra['status'], 'order': ra['order'], 'why_not_complete': misses(ra), 'replay': ra},
                label_b: {'status': rb['status'], 'order': rb['order'], 'why_not_complete': misses(rb), 'replay': rb}}


def _sum(dicts):
    out = {}
    for d in dicts:
        for k, v in d.items():
            out[k] = out.get(k, 0) + v
    return out


def search(snap, start, targets, **options):
    """One call for app integration: search(snapshot, state, targets) -> JSON-ready dict."""
    return OrderSearch(snap, targets, **options).result(start)


def logic_moves(snap, start, actions, targets):
    """Field-compatible dicts for logic.Move along one fixed order, with the resource order for
    logic.Model. Grades stay with the caller: nothing here is 'verified' and every move is marked
    non-exhaustive, so logic.Model returns UNKNOWN until an external trust map says otherwise."""
    eng, out, seen = OrderSearch(snap, targets), [], set()
    resources = sorted(_sum(a.materials() for a in actions))

    def name(s):
        return json.dumps(s.json(), sort_keys=True, ensure_ascii=False)

    def walk(state, i):
        if i == len(actions) or not eng.missing(state) or (state, i) in seen:
            return
        seen.add((state, i))
        ap = apply(snap, state, actions[i], split=eng.split)
        if ap.refusal:
            return
        out.append({'before': name(state), 'action': actions[i].name, 'after': tuple(name(o.state) for o in ap.outcomes),
                    'cost': tuple(actions[i].materials().get(r, 0) for r in resources), 'exhaustive': False,
                    'evidence': f'{ap.evidence.grade}: ' + '; '.join(ap.evidence.refs), 'patch': snap.patch})
        for o in ap.outcomes:
            walk(o.state, i + 1)
    walk(start, 0)
    return {'resources': resources, 'moves': out}


# ---------------------------------------------------------------- demonstrations
def demo(snap=None):
    """Paired counterexamples on the 1.0.0b snapshot. Each pair changes one thing."""
    snap = snap or Snapshot.load()
    GA, GH, PI, HY = 'Greater Essence of Abrasion', 'Greater Essence of Haste', 'Perfect Essence of Ice', 'Essence of Hysteria'
    pairs = []

    def pair(title, change, targets, a, b, la, lb):
        pairs.append({'title': title, 'one_change': change, **OrderSearch(snap, targets).compare(a, b, label_a=la, label_b=lb)})
    flat = magic_start(snap, 'Ironwood Shortbow', 70, [('PhysicalDamage', 60)])
    pct = magic_start(snap, 'Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60)])
    pair('An extra Augmentation can occupy the essence family', 'Augment before the essence',
         [Target('IncreasedAttackSpeed', 30)], (flat, [essence(GH)]), (flat, [AUGMENT, essence(GH)]), 'essence_first', 'augment_first')
    pair('The same extra click is harmless when it cannot share the side', 'Augment before the essence',
         [Target('PhysicalDamage', 60)], (pct, [essence(GA)]), (pct, [AUGMENT, essence(GA)]), 'essence_first', 'augment_first')
    magic = magic_start(snap, 'Warmonger Bow', 77, [('LocalPhysicalDamagePercent', 75), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
    both = [Target('PhysicalDamage', 60), target_from_material(snap, 'Bows', PI)]
    rare = lambda lines: observed_rare(snap, 'Warmonger Bow', 77, lines, evidence='demonstration state, not an observation')
    clean = rare([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
    dex = [rare_essence(PI, 'dextral')]
    pair('A crafted essence line closes the later guaranteed line', 'Flat physical is crafted instead of natural',
         both, (clean, dex), (magic, [essence(GA)] + dex), 'natural_rare', 'essence_then_perfect')
    two = rare([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'),
                ('LifeGainedFromEnemyDeath', 77, 'disposable'), ('IncreasedAttackSpeed', 37, 'keep')])
    gain = [target_from_material(snap, 'Bows', PI)]
    pair('A second suffix breaks the isolation of the disposable one', 'One more suffix, a keeper', gain, (clean, dex), (two, dex), 'lone_suffix', 'two_suffixes')
    full = rare([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('ColdDamage', 75, 'keep'),
                 ('LifeGainedFromEnemyDeath', 77, 'disposable')])
    pair('A full prefix side leaves no slot after a suffix removal', 'Third prefix already present', gain, (clean, dex), (full, dex), 'open_prefix', 'full_prefixes')
    low = observed_rare(snap, 'Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60, 'keep'), ('PhysicalDamage', 60, 'keep'),
                        ('LifeGainedFromEnemyDeath', 66, 'disposable')], evidence='demonstration state, not an observation')
    pair('Item level below the listed line level is unknown, not illegal', 'Item level 70 instead of 77', gain, (clean, dex), (low, dex), 'ilvl_77', 'ilvl_70')
    quiver = observed_rare(snap, 'Primed Quiver', 65, [('IncreasedAccuracy', 58, 'disposable'), ('IncreaseSocketedGemLevel', 5, 'keep'),
                           ('IncreasedAttackSpeed', 60, 'keep')], evidence='demonstration state, not an observation')
    bowdmg = [Target('DamageWithWeaponTypeSkill', 60)]
    pair('The omen direction decides which side is at risk', 'Dextral instead of Sinistral', bowdmg,
         (quiver, [rare_essence(HY, 'sinistral')]), (quiver, [rare_essence(HY, 'dextral')]), 'sinistral', 'dextral')
    pair('Without an omen every line is a removal candidate', 'No omen', bowdmg,
         (quiver, [rare_essence(HY, 'sinistral')]), (quiver, [rare_essence(HY)]), 'sinistral', 'no_omen')
    return {'schema': SCHEMA, 'patch': snap.patch, 'release': RELEASE, 'disclaimer': DISCLAIMER, 'pairs': pairs,
            'search_example': search(snap, magic, both, stock={'Regal Orb': 1})}


def _cli(argv=None):
    p = argparse.ArgumentParser(description='Held research. Enumerates modelled action orders. No odds, no recipes.')
    p.add_argument('--demo', action='store_true', help='print the paired counterexamples as JSON')
    p.add_argument('--base')
    p.add_argument('--ilvl', type=int)
    p.add_argument('--line', nargs='+', action='append', metavar='FAMILY LEVEL [keep|disposable]', default=[])
    p.add_argument('--rare', metavar='EVIDENCE', help='treat the lines as an observed rare and cite the observation')
    p.add_argument('--target', action='append', metavar='FAMILY[:MIN_LEVEL]', default=[])
    p.add_argument('--via', action='append', metavar='MATERIAL', default=[], help='target the exact guaranteed line of a material')
    p.add_argument('--stock', action='append', metavar='NAME=COUNT', default=[])
    p.add_argument('--steps', type=int, default=4)
    p.add_argument('--all-materials', action='store_true')
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf8')
    snap = Snapshot.load()
    try:
        if a.demo:
            out = demo(snap)
        else:
            if not (a.base and a.ilvl and a.line and (a.target or a.via)):
                p.error('Provide --demo, or --base, --ilvl, --line and --target')
            lines = [(x[0], int(x[1]), *x[2:]) for x in a.line]
            start = observed_rare(snap, a.base, a.ilvl, lines, evidence=a.rare) if a.rare else magic_start(snap, a.base, a.ilvl, lines)
            targets = [Target(f, int(lv or 0)) for f, _, lv in (t.partition(':') for t in a.target)]
            targets += [target_from_material(snap, start.slot, m) for m in a.via]
            stock = {k: int(v) for k, _, v in (s.partition('=') for s in a.stock)} if a.stock else None
            out = search(snap, start, targets, max_steps=a.steps, stock=stock, relevant_only=not a.all_materials)
    except ValueError as e:
        p.error(str(e))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    _cli()
