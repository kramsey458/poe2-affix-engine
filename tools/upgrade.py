"""Offline bow upgrade comparison for Ice Shot research. Research candidate, not a recipe.

Compares a current and a candidate bow on weapon-level numbers only:
displayed physical DPS, displayed cold and elemental DPS, and (with an explicit
scenario) Ice Shot physical and cold input per attack. None of these is character DPS.

Every number is an exact Fraction interval. Width comes from two places only:
tooltip rounding of displayed values and roll ranges the caller leaves open.
No weights, no roll distributions, no probabilities.

    python tools/upgrade.py --examples          # print example requests
    python tools/upgrade.py --run display       # run one example
    python tools/upgrade.py request.json        # run a request file ("-" for stdin)

Python standard library only. Reads data/bases.json and data/bow-quiver-audit.csv.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCH = '1.0.0b'
ELEMENTS = ('cold', 'fire', 'lightning')
TYPES = ('physical',) + ELEMENTS + ('chaos',)

# Half-width of the true value around a displayed value: (damage, attacks per second).
# "any" holds for every rounding rule to an integer and to two decimals.
# "nearest" is consistent with the local samples but the rule itself is not verified.
ROUNDING = {
    'any': (F(1), F(1, 100)),
    'nearest': (F(1, 2), F(1, 200)),
    'exact': (F(0), F(0)),
}

RULES = {
    'R1-local-physical': {
        'rule': 'displayed physical = (base + local flat physical) x (1 + sum of local increased physical / 100) x (1 + quality / 100)',
        'grade': 'observed-consistent',
        'evidence': 'data/gear.json Agony Breeze, Vortex Bane, Empyrean Thirst; evidence.md 05:12 (335-490); fable-candidate.md; fable-review.md',
    },
    'R2-local-elemental': {
        'rule': 'local flat elemental and base chaos are not scaled by quality or local increased physical',
        'grade': 'observed-consistent',
        'evidence': 'data/gear.json Empyrean Thirst (54-90 from 45-75 at 20% quality, elemental lines unscaled); fable-candidate.md',
    },
    'R3-local-speed': {
        'rule': 'displayed attacks per second = base attacks per second x (1 + sum of local increased attack speed / 100)',
        'grade': 'observed-consistent',
        'evidence': 'data/gear.json Vortex Bane (1.15 x 1.07 = 1.23); evidence.md 01:22 (1.20 x 1.19 = 1.43)',
    },
    'R4-ice-shot-conversion': {
        'rule': 'Ice Shot arrow converts 80% of physical to cold, shards convert 100%; seven shards, never multiplied here',
        'grade': 'verified-text',
        'evidence': 'mechanics.md (PoE2DB Ice Shot, 1.0 changes); data/pob-check.json (PoB 0.26.0 IceShotPlayer)',
    },
    'R5-attack-flat': {
        'rule': 'flat damage "to Attacks" from a quiver adds to the hit after the bow\'s local scaling; bow local increases do not multiply it',
        'grade': 'derived',
        'evidence': 'mechanics.md derived note on P and C',
    },
    'R6-ice-shot-speed': {
        'rule': 'Ice Shot attacks at 90% of base speed; scenario rate = weapon aps x 0.9 x (1 + supplied total increased attack speed / 100)',
        'grade': 'derived',
        'evidence': 'mechanics.md; data/pob-check.json (attackSpeedMultiplier = -10). Other speed multipliers are not modelled',
    },
    'R7-display-rounding': {
        'rule': 'a displayed integer range or two-decimal aps hides the true value inside the chosen rounding half-width',
        'grade': 'assumption-bounded',
        'evidence': 'fable-bases.md (870 ms shown as 1.15); the game\'s internal arithmetic is not established',
    },
}

EXCLUDED = [
    'attack coefficient and gem level', 'global increased and more damage', 'supports',
    'critical hits', 'accuracy and hit chance', 'enemy resistance and armour',
    'freeze buildup and chill magnitude', 'mana cost and sustain', 'implicits and suffixes',
    'sockets and runes not already inside the displayed or built numbers',
    'number of projectiles and shards that hit', 'repeat chance', 'passive tree and ascendancy',
]

STOPPING_CRITERIA = [
    'Request patch differs from the pinned patch: stop, re-pin, rerun.',
    'A base name matches more than one pinned base: stop, give base_id.',
    'A combined "Elemental Damage" line has no per-type assignment: cold metrics are withheld.',
    'A verdict is UNRESOLVED: the difference is inside tooltip rounding or an open roll range. Do not break the tie with midpoints.',
    'summary.unmodeled_present is true: the verdict covers the reported metrics only, never the items.',
    'summary.verdict is TRADEOFF: no ranking exists without the character. Stop or supply an explicit scenario.',
    'Any extra conversion, damage gained as extra, or speed multiplier applies: the scenario formulas no longer hold.',
    'A threshold needs a roll outside the supplied range: the tier cannot reach it.',
    'A result is never grounds to spend currency. All crafting candidates stay on hold in review.md.',
]

FAMILIES = {
    ('Bows', 'increased_physical_pct'): ('LocalPhysicalDamagePercent', 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating'),
    ('Bows', 'increased_attack_speed_pct'): ('IncreasedAttackSpeed',),
    ('Bows', 'physical'): ('PhysicalDamage',),
    ('Bows', 'cold'): ('ColdDamage',),
    ('Bows', 'fire'): ('FireDamage',),
    ('Bows', 'lightning'): ('LightningDamage',),
    ('Quivers', 'physical'): ('PhysicalDamage',),
    ('Quivers', 'cold'): ('ColdDamage',),
    ('Quivers', 'fire'): ('FireDamage',),
    ('Quivers', 'lightning'): ('LightningDamage',),
}

SOLVABLE = {
    'increased_physical_pct': 'percentage points of local increased physical damage',
    'increased_attack_speed_pct': 'percentage points of local increased attack speed',
    'quality_pct': 'percentage points of quality',
    'flat_physical_sum': 'minimum plus maximum of one local "Adds X to Y Physical Damage" line',
    'flat_cold_sum': 'minimum plus maximum of one local "Adds X to Y Cold Damage" line',
}


class Stop(ValueError):
    """A stopping criterion. The request gets no numbers."""

    def __init__(self, code, detail):
        super().__init__(f'{code}: {detail}')
        self.code, self.detail = code, detail


# ---------- numbers and intervals ----------

def frac(x, what):
    if isinstance(x, bool) or x is None:
        raise Stop('bad-number', f'{what}: {x!r}')
    try:
        if isinstance(x, float):
            if not math.isfinite(x):
                raise ValueError
            v = F(repr(x))
        elif isinstance(x, (int, str, F)):
            v = F(x)
        else:
            raise ValueError
    except (ValueError, ZeroDivisionError):
        raise Stop('bad-number', f'{what}: {x!r}') from None
    if v < 0:
        raise Stop('negative-number', f'{what}: {x!r}. Reductions are not modelled')
    return v


def interval(x, what):
    """A number, or [low, high] for an open roll."""
    if isinstance(x, (list, tuple)):
        if len(x) != 2:
            raise Stop('bad-range', f'{what}: {x!r}')
        lo, hi = frac(x[0], what), frac(x[1], what)
        if lo > hi:
            raise Stop('bad-range', f'{what}: low above high in {x!r}')
        return lo, hi
    v = frac(x, what)
    return v, v


def add(a, b):
    return a[0] + b[0], a[1] + b[1]


def mul(a, b):
    return a[0] * b[0], a[1] * b[1]  # all quantities are non-negative


def scale(a, k):
    return a[0] * k, a[1] * k


ZERO = (F(0), F(0))
ZERO_PAIR = (ZERO, ZERO)


def show(a):
    return {'lo': float(a[0]), 'hi': float(a[1]), 'exact': [str(a[0]), str(a[1])]}


def show_num(v):
    return {'value': float(v), 'exact': str(v)}


# ---------- local pin ----------

@lru_cache(None)
def pin_tiers():
    out = {}
    with open(ROOT / 'data' / 'bow-quiver-audit.csv', encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            key = r['slot'], r['family'], int(r['level'])
            if key in out:
                raise Stop('pin-duplicate', f'{key} appears twice in bow-quiver-audit.csv')
            out[key] = r
    return out


@lru_cache(None)
def pin_bows():
    rows = json.loads((ROOT / 'data' / 'bases.json').read_text(encoding='utf-8'))['rows']
    return tuple(r for r in rows if r.get('category') == 'Bow')


def tier(slot, kind, entry, what):
    """Roll ranges of one pinned tier. kind is a stat or a damage type."""
    family, level = entry.get('family'), entry.get('level')
    if family not in FAMILIES.get((slot, kind), ()):
        raise Stop('family-not-allowed', f'{what}: {family!r} is not a pinned {slot} family for {kind}')
    if type(level) is not int:
        raise Stop('bad-level', f'{what}: modifier level must be an integer, got {level!r}')
    row = pin_tiers().get((slot, family, level))
    if row is None:
        have = sorted(k[2] for k in pin_tiers() if k[:2] == (slot, family))
        raise Stop('tier-not-pinned', f'{what}: {slot} {family} has no tier at modifier level {level}. Pinned: {have}')
    rolls = json.loads(row['rolls'])
    if not isinstance(rolls, list) or not rolls:
        raise Stop('pin-shape', f'{what}: unexpected rolls {row["rolls"]}')
    note = {'what': what, 'from': 'pin', 'slot': slot, 'family': family, 'level': level,
            'effect': row['effect'], 'source': row['source']}
    return [interval(r, what) for r in rolls], note


def scalar_entries(spec, slot, stat, what, notes):
    """Sum of one-number lines: numbers, [low, high] ranges or pinned tiers."""
    if spec is None:
        return ZERO
    total = ZERO
    for i, e in enumerate(spec if isinstance(spec, list) else [spec]):  # a bare list is a list of lines
        w = f'{what}[{i}]'
        if isinstance(e, dict) and 'family' in e:
            rolls, note = tier(slot, stat, e, w)
            notes.append(note)
            total = add(total, rolls[0])
        elif isinstance(e, dict) and ('value' in e or 'range' in e):
            total = add(total, interval(e.get('value', e.get('range')), w))
        else:
            total = add(total, interval(e, w))
    return total


def flat_entries(spec, slot, what, notes, fixed_type=None):
    """Sum of "Adds X to Y" lines per damage type. Returns {type: (min interval, max interval)}."""
    out = {t: ZERO_PAIR for t in TYPES}
    if spec is None:
        return out
    if not isinstance(spec, list):
        raise Stop('bad-flat', f'{what}: expected a list of lines')
    for i, e in enumerate(spec):
        w = f'{what}[{i}]'
        if not isinstance(e, dict):
            raise Stop('bad-flat', f'{w}: expected an object')
        t = e.get('type', fixed_type)
        if t not in TYPES:
            raise Stop('bad-type', f'{w}: type {t!r} is not one of {TYPES}')
        if 'family' in e:
            rolls, note = tier(e.get('slot', slot), t, e, w)
            if len(rolls) != 2:
                raise Stop('pin-shape', f'{w}: expected two rolls')
            notes.append(note)
            lo, hi = rolls
        else:
            lo, hi = interval(e.get('min'), w + '.min'), interval(e.get('max'), w + '.max')
        if lo[0] > hi[0] or lo[1] > hi[1]:
            raise Stop('bad-range', f'{w}: minimum above maximum')
        out[t] = add(out[t][0], lo), add(out[t][1], hi)
    return out


def resolve_base(spec, tol_aps, attack_time_ms, notes):
    if isinstance(spec, str):
        spec = {'name': spec}
    if not isinstance(spec, dict):
        raise Stop('bad-base', f'{spec!r}')
    chaos = ZERO_PAIR
    implicit = None
    if 'physical' in spec:  # caller-supplied base
        phys = _pair(spec['physical'], 'base.physical')
        if 'chaos' in spec:
            chaos = _pair(spec['chaos'], 'base.chaos')
        aps = frac(spec.get('aps'), 'base.aps')
        rounded = spec.get('aps_is_rounded', True)
        notes.append({'what': 'base', 'from': 'request'})
    else:
        rows = [r for r in pin_bows() if ('base_id' in spec and r['base_id'] == spec['base_id'])
                or ('base_id' not in spec and r['name'] == spec.get('name'))]
        if not rows:
            raise Stop('base-not-pinned', f'{spec!r}')
        if len(rows) > 1:
            raise Stop('base-ambiguous', f'{spec.get("name")!r} matches {[r["base_id"] for r in rows]}. Give base_id')
        r, w = rows[0], rows[0]['weapon']
        phys = (frac(w['PhysicalMin'], 'pin'), frac(w['PhysicalMax'], 'pin'))
        if 'ChaosMin' in w:
            chaos = ((frac(w['ChaosMin'], 'pin'),) * 2, (frac(w['ChaosMax'], 'pin'),) * 2)
        aps, rounded, implicit = frac(w['AttackRateBase'], 'pin'), True, r.get('implicit')
        notes.append({'what': 'base', 'from': 'pin', 'base_id': r['base_id'], 'name': r['name'],
                      'implicit': implicit, 'source': r['source']})
    if attack_time_ms is not None:
        ms = frac(attack_time_ms, 'attack_time_ms')
        if ms == 0:
            raise Stop('bad-number', 'attack_time_ms is zero')
        exact = 1000 / ms
        if abs(exact - aps) > F(1, 200):
            raise Stop('aps-mismatch', f'{attack_time_ms} ms is {float(exact):.4f} aps, base shows {float(aps)}')
        aps_iv = (exact, exact)
    elif rounded:
        aps_iv = (max(aps - tol_aps, F(0)), aps + tol_aps)
    else:
        aps_iv = (aps, aps)
    if aps_iv[0] <= 0:
        raise Stop('bad-number', 'attacks per second must be positive')
    return phys, chaos, aps_iv, implicit


def _pair(x, what):
    if not isinstance(x, (list, tuple)) or len(x) != 2:
        raise Stop('bad-range', f'{what}: expected [min, max], got {x!r}')
    lo, hi = frac(x[0], what), frac(x[1], what)
    if lo > hi:
        raise Stop('bad-range', f'{what}: minimum above maximum')
    return lo, hi


# ---------- a bow, from its tooltip or from its parts ----------

def resolve_bow(side, rounding, what, extra=None):
    """Return true-value intervals for one bow. extra adds an amount of one solvable stat."""
    if not isinstance(side, dict) or ('display' in side) == ('build' in side):
        raise Stop('bad-bow', f'{what}: give exactly one of "display" or "build"')
    tol_dmg, tol_aps = ROUNDING[rounding]
    notes, unmodeled = [], list(side.get('unmodeled', []))
    if not all(isinstance(u, str) and u.strip() for u in unmodeled):
        raise Stop('bad-unmodeled', f'{what}: unmodeled lines must be text')
    dmg, unassigned = {t: ZERO_PAIR for t in TYPES}, []

    if 'display' in side:
        if extra:
            raise Stop('threshold-needs-build', f'{what}: a threshold needs a "build" candidate')
        d = side['display']
        if not isinstance(d, dict) or 'aps' not in d:
            raise Stop('bad-display', f'{what}: display needs "aps"')
        unknown = set(d) - set(TYPES) - {'aps', 'elemental_unassigned'}
        if unknown:
            raise Stop('bad-display', f'{what}: unknown keys {sorted(unknown)}')

        def wide(pair):
            return ((max(pair[0] - tol_dmg, F(0)), pair[0] + tol_dmg),
                    (max(pair[1] - tol_dmg, F(0)), pair[1] + tol_dmg))
        for t in TYPES:
            if t in d:
                dmg[t] = wide(_pair(d[t], f'{what}.display.{t}'))
        for i, p in enumerate(d.get('elemental_unassigned', [])):
            unassigned.append(wide(_pair(p, f'{what}.display.elemental_unassigned[{i}]')))
        a = frac(d['aps'], f'{what}.display.aps')
        aps = (max(a - tol_aps, F(0)), a + tol_aps)
        if aps[0] <= 0:
            raise Stop('bad-number', f'{what}: attacks per second must be positive')
        mode = 'display'
    else:
        b = side['build']
        known = {'base', 'attack_time_ms', 'quality_pct', 'increased_physical_pct', 'flat', 'increased_attack_speed_pct'}
        if not isinstance(b, dict) or 'base' not in b or set(b) - known:
            raise Stop('bad-build', f'{what}: build needs "base" and only {sorted(known)}')
        extra = extra or {}
        base_phys, chaos, base_aps, implicit = resolve_base(b['base'], tol_aps, b.get('attack_time_ms'), notes)
        if implicit and implicit not in unmodeled:
            unmodeled.append(implicit)
        q = add(interval(b.get('quality_pct', 0), f'{what}.quality_pct'), (extra.get('quality_pct', F(0)),) * 2)
        inc = scalar_entries(b.get('increased_physical_pct'), 'Bows', 'increased_physical_pct', f'{what}.increased_physical_pct', notes)
        inc = add(inc, (extra.get('increased_physical_pct', F(0)),) * 2)
        ias = scalar_entries(b.get('increased_attack_speed_pct'), 'Bows', 'increased_attack_speed_pct', f'{what}.increased_attack_speed_pct', notes)
        ias = add(ias, (extra.get('increased_attack_speed_pct', F(0)),) * 2)
        flat = flat_entries(b.get('flat'), 'Bows', f'{what}.flat', notes)
        for t, key in (('physical', 'flat_physical_sum'), ('cold', 'flat_cold_sum')):
            half = (extra.get(key, F(0)) / 2,) * 2  # every metric uses (min + max) / 2 only
            flat[t] = add(flat[t][0], half), add(flat[t][1], half)
        m = mul((1 + inc[0] / 100, 1 + inc[1] / 100), (1 + q[0] / 100, 1 + q[1] / 100))  # R1
        dmg['physical'] = (mul(add((base_phys[0],) * 2, flat['physical'][0]), m),
                           mul(add((base_phys[1],) * 2, flat['physical'][1]), m))
        for t in ELEMENTS:
            dmg[t] = flat[t]  # R2
        dmg['chaos'] = add(chaos[0], flat['chaos'][0]), add(chaos[1], flat['chaos'][1])
        aps = mul(base_aps, (1 + ias[0] / 100, 1 + ias[1] / 100))  # R3
        mode = 'build'
    return {'label': side.get('label', what), 'mode': mode, 'damage': dmg, 'aps': aps,
            'unassigned': unassigned, 'unmodeled': unmodeled, 'notes': notes}


def avg(pair):
    return (pair[0][0] + pair[1][0]) / 2, (pair[0][1] + pair[1][1]) / 2


# ---------- scenario ----------

def resolve_scenario(s, what):
    if s is None:
        return None
    known = {'name', 'skill', 'conversion', 'added_to_attacks', 'attack_speed', 'type_multipliers'}
    if not isinstance(s, dict) or set(s) - known:
        raise Stop('bad-scenario', f'{what}: allowed keys {sorted(known)}')
    if s.get('skill') != 'Ice Shot':
        raise Stop('skill-not-supported', f'{what}: only "Ice Shot" has pinned rules, got {s.get("skill")!r}')
    notes, limits = [], []
    conv = {'arrow': F(4, 5), 'shard': F(1)}  # R4
    if 'conversion' in s:
        c = s['conversion']
        if not isinstance(c, dict) or set(c) != {'arrow', 'shard'}:
            raise Stop('bad-scenario', f'{what}: conversion needs "arrow" and "shard"')
        given = {k: frac(v, f'{what}.conversion.{k}') for k, v in c.items()}
        if any(v > 1 for v in given.values()):
            raise Stop('bad-scenario', f'{what}: conversion above 1')
        if given != conv:
            limits.append(f'{what}: conversion {c} overrides the pinned 0.8 arrow / 1.0 shard. Caller hypothesis.')
        conv = given
    added = flat_entries(s.get('added_to_attacks'), 'Quivers', f'{what}.added_to_attacks', notes)
    rate = None
    if 'attack_speed' in s:
        a = s['attack_speed']
        if not isinstance(a, dict) or set(a) != {'increased_pct_total'}:
            raise Stop('bad-scenario', f'{what}: attack_speed needs only "increased_pct_total"')
        inc = interval(a['increased_pct_total'], f'{what}.attack_speed.increased_pct_total')
        rate = scale((1 + inc[0] / 100, 1 + inc[1] / 100), F(9, 10))  # R6
    mult = None
    if 'type_multipliers' in s:
        tm = s['type_multipliers']
        if not isinstance(tm, dict) or set(tm) - set(TYPES) or not {'physical', 'cold'} <= set(tm):
            raise Stop('bad-scenario', f'{what}: type_multipliers needs physical and cold, optional {TYPES[2:]}')
        mult = {t: interval(tm[t], f'{what}.type_multipliers.{t}') if t in tm else None for t in TYPES}
        limits.append(f'{what}: type_multipliers are caller-supplied. The weighted metrics are only as good as those numbers.')
    return {'name': s.get('name', what), 'conv': conv, 'added': added, 'rate': rate, 'mult': mult,
            'notes': notes, 'limits': limits}


# ---------- metrics ----------

METRICS = {
    'weapon_pdps': 'displayed physical average x displayed aps',
    'weapon_cold_dps': 'weapon cold line average x aps',
    'weapon_elemental_dps': 'weapon fire + cold + lightning averages x aps',
    'weapon_chaos_dps': 'weapon chaos average x aps',
    'weapon_total_dps': 'all weapon damage averages x aps (the tooltip DPS)',
    'weapon_physical_per_hit': 'displayed physical average',
    'weapon_cold_per_hit': 'weapon cold line average',
    'ice_shot_arrow_cold_input_per_attack': 'conversion_arrow x P + C',
    'ice_shot_arrow_residual_physical_per_attack': '(1 - conversion_arrow) x P',
    'ice_shot_shard_cold_input_per_attack': 'conversion_shard x P + C, one shard',
    'ice_shot_total_input_per_attack': 'P + C + other types, same for the arrow and one shard',
    'ice_shot_arrow_cold_input_per_second_at_weapon_aps': 'arrow cold input x weapon aps',
    'ice_shot_shard_cold_input_per_second_at_weapon_aps': 'one shard cold input x weapon aps',
    'ice_shot_total_input_per_second_at_weapon_aps': 'total input x weapon aps',
    'scenario_attacks_per_second': 'weapon aps x 0.9 x (1 + supplied increased attack speed)',
    'scenario_arrow_cold_input_per_second': 'arrow cold input x scenario attacks per second',
    'scenario_shard_cold_input_per_second': 'one shard cold input x scenario attacks per second',
    'scenario_weighted_arrow_hit_per_attack': 'supplied multipliers applied per type after conversion, arrow',
    'scenario_weighted_shard_hit_per_attack': 'supplied multipliers applied per type after conversion, one shard',
}


def metrics(bow, sc):
    d, aps = bow['damage'], bow['aps']
    a = {t: avg(d[t]) for t in TYPES}
    loose = ZERO
    for p in bow['unassigned']:
        loose = add(loose, avg(p))
    ele = add(add(add(a['cold'], a['fire']), a['lightning']), loose)
    out = {
        'weapon_pdps': mul(a['physical'], aps),
        'weapon_elemental_dps': mul(ele, aps),
        'weapon_chaos_dps': mul(a['chaos'], aps),
        'weapon_total_dps': mul(add(add(a['physical'], ele), a['chaos']), aps),
        'weapon_physical_per_hit': a['physical'],
    }
    if bow['unassigned']:
        return out  # cold cannot be separated: withhold every cold metric
    out['weapon_cold_dps'] = mul(a['cold'], aps)
    out['weapon_cold_per_hit'] = a['cold']
    if sc is None:
        return out
    add_avg = {t: avg(sc['added'][t]) for t in TYPES}
    P = add(a['physical'], add_avg['physical'])  # R5
    C = add(a['cold'], add_avg['cold'])
    other = {t: add(a[t], add_avg[t]) for t in ('fire', 'lightning', 'chaos')}
    other_sum = add(add(other['fire'], other['lightning']), other['chaos'])
    ca, cs = sc['conv']['arrow'], sc['conv']['shard']
    arrow_cold, shard_cold = add(scale(P, ca), C), add(scale(P, cs), C)
    total = add(add(P, C), other_sum)
    out.update({
        'ice_shot_arrow_cold_input_per_attack': arrow_cold,
        'ice_shot_arrow_residual_physical_per_attack': scale(P, 1 - ca),
        'ice_shot_shard_cold_input_per_attack': shard_cold,
        'ice_shot_total_input_per_attack': total,
        'ice_shot_arrow_cold_input_per_second_at_weapon_aps': mul(arrow_cold, aps),
        'ice_shot_shard_cold_input_per_second_at_weapon_aps': mul(shard_cold, aps),
        'ice_shot_total_input_per_second_at_weapon_aps': mul(total, aps),
    })
    if sc['rate']:
        r = mul(aps, sc['rate'])
        out['scenario_attacks_per_second'] = r
        out['scenario_arrow_cold_input_per_second'] = mul(arrow_cold, r)
        out['scenario_shard_cold_input_per_second'] = mul(shard_cold, r)
    if sc['mult']:
        m = sc['mult']
        missing = [t for t in ('fire', 'lightning', 'chaos') if m[t] is None and other[t][1] > 0]
        if missing:
            raise Stop('multiplier-missing', f'{sc["name"]}: non-zero {missing} damage needs a multiplier')
        rest = ZERO
        for t in ('fire', 'lightning', 'chaos'):
            if m[t] is not None:
                rest = add(rest, mul(other[t], m[t]))
        for part, c, cold in (('arrow', ca, arrow_cold), ('shard', cs, shard_cold)):
            out[f'scenario_weighted_{part}_hit_per_attack'] = add(add(mul(scale(P, 1 - c), m['physical']), mul(cold, m['cold'])), rest)
    return out


# Reported and compared, but kept out of the summary: a rate, not a damage quantity.
AUXILIARY = ('scenario_attacks_per_second',)


def judge(cur, cand):
    """Candidate against current for one metric. Strict: touching intervals are unresolved."""
    if cur == cand and cur[0] == cur[1]:
        verdict = 'EQUAL'
    elif cand[0] > cur[1]:
        verdict = 'HIGHER'
    elif cand[1] < cur[0]:
        verdict = 'LOWER'
    else:
        verdict = 'UNRESOLVED'
    out = {'verdict': verdict, 'delta': show((cand[0] - cur[1], cand[1] - cur[0])), 'ratio': None}
    if cur[0] > 0:
        out['ratio'] = show((cand[0] / cur[1], cand[1] / cur[0]))
    return out


def summarize(comparison):
    groups = {v: sorted(k for k, c in comparison.items() if c['verdict'] == v and k not in AUXILIARY)
              for v in ('HIGHER', 'LOWER', 'UNRESOLVED', 'EQUAL')}
    if groups['HIGHER'] and groups['LOWER']:
        verdict = 'TRADEOFF'
    elif groups['UNRESOLVED']:
        verdict = 'UNRESOLVED'
    elif groups['HIGHER']:
        verdict = 'CANDIDATE_HIGHER_ON_EVERY_REPORTED_METRIC'
    elif groups['LOWER']:
        verdict = 'CANDIDATE_LOWER_ON_EVERY_REPORTED_METRIC'
    else:
        verdict = 'EQUAL_ON_EVERY_REPORTED_METRIC'
    return {'verdict': verdict, 'higher': groups['HIGHER'], 'lower': groups['LOWER'],
            'unresolved': groups['UNRESOLVED'], 'equal': groups['EQUAL']}


# ---------- API ----------

def _setup(req):
    if not isinstance(req, dict):
        raise Stop('bad-request', 'request must be an object')
    if req.get('patch') != PATCH:
        raise Stop('patch-mismatch', f'request patch {req.get("patch")!r}, pinned data is {PATCH}. Check the active patch and re-pin first')
    rounding = req.get('rounding', 'any')
    if rounding not in ROUNDING:
        raise Stop('bad-rounding', f'{rounding!r} is not one of {sorted(ROUNDING)}')
    sc_cur = resolve_scenario(req.get('scenario'), 'scenario')
    sc_cand = resolve_scenario(req['candidate_scenario'], 'candidate_scenario') if 'candidate_scenario' in req else sc_cur
    if sc_cand is not None and sc_cur is None:
        raise Stop('bad-scenario', 'candidate_scenario needs scenario')
    return rounding, sc_cur, sc_cand


def _side(bow, m):
    d = bow['damage']
    return {'label': bow['label'], 'mode': bow['mode'],
            'true_value_bounds': {
                'aps': show(bow['aps']),
                **{t: {'min': show(d[t][0]), 'max': show(d[t][1])} for t in TYPES if d[t] != ZERO_PAIR},
                'elemental_unassigned': [{'min': show(p[0]), 'max': show(p[1])} for p in bow['unassigned']]},
            'metrics': {k: show(v) for k, v in m.items()},
            'unmodeled': bow['unmodeled'], 'inputs': bow['notes']}


def _envelope(rounding, sc_cur, sc_cand, bows):
    limits = []
    for sc in {id(s): s for s in (sc_cur, sc_cand) if s}.values():
        limits += sc['limits']
    for b in bows:
        if b['unassigned']:
            limits.append(f'{b["label"]}: combined elemental line is not assigned to types. Cold metrics withheld.')
        if b['unmodeled']:
            limits.append(f'{b["label"]}: {len(b["unmodeled"])} line(s) outside the model.')
    if rounding == 'nearest':
        limits.append('rounding "nearest" assumes round-half rules that are consistent with samples but not verified.')
    if rounding == 'exact':
        limits.append('rounding "exact" treats displayed values as true values. Use for arithmetic checks only.')
    return {'kind': 'research_candidate', 'patch': PATCH, 'rounding': rounding, 'not_character_dps': True,
            'limits': limits, 'excluded': EXCLUDED, 'rules': sorted(RULES),
            'scenario_inputs': [n for s in {id(s): s for s in (sc_cur, sc_cand) if s}.values() for n in s['notes']]}


def compare(req):
    """Compare request['candidate'] against request['current']. Returns a JSON-serializable dict."""
    rounding, sc_cur, sc_cand = _setup(req)
    cur = resolve_bow(req.get('current'), rounding, 'current')
    cand = resolve_bow(req.get('candidate'), rounding, 'candidate')
    m_cur, m_cand = metrics(cur, sc_cur), metrics(cand, sc_cand)
    shared = [k for k in METRICS if k in m_cur and k in m_cand]
    comparison = {k: judge(m_cur[k], m_cand[k]) for k in shared}
    summary = summarize(comparison)
    summary['unmodeled_present'] = bool(cur['unmodeled'] or cand['unmodeled'])
    summary['scope'] = 'reported weapon and input metrics only'
    summary['auxiliary_not_counted'] = [k for k in AUXILIARY if k in comparison]
    return {'status': 'OK', 'op': 'compare', **_envelope(rounding, sc_cur, sc_cand, (cur, cand)),
            'current': _side(cur, m_cur), 'candidate': _side(cand, m_cand),
            'comparison': comparison, 'summary': summary}


def threshold(req):
    """Bounds on one open stat of a built candidate, per metric. No odds."""
    rounding, sc_cur, sc_cand = _setup(req)
    solve = req.get('solve')
    if not isinstance(solve, dict) or solve.get('stat') not in SOLVABLE:
        raise Stop('bad-solve', f'solve.stat must be one of {sorted(SOLVABLE)}')
    stat = solve['stat']
    cur = resolve_bow(req.get('current'), rounding, 'current')
    m_cur = metrics(cur, sc_cur)
    points = []
    for x in (F(0), F(1), F(2)):
        cand = resolve_bow(req.get('candidate'), rounding, 'candidate', extra={stat: x})
        points.append(metrics(cand, sc_cand))
    roll, notes = None, []
    if 'roll' in solve:
        r = solve['roll']
        if isinstance(r, dict):
            kind = {'flat_physical_sum': 'physical', 'flat_cold_sum': 'cold'}.get(stat, stat)
            if stat == 'quality_pct':
                raise Stop('bad-solve', 'quality has no pinned tier')
            rolls, note = tier('Bows', kind, r, 'solve.roll')
            notes.append(note)
            roll = add(rolls[0], rolls[1]) if stat.endswith('_sum') else rolls[0]
        else:
            roll = interval(r, 'solve.roll')
        if any(v.denominator != 1 for v in roll):
            raise Stop('bad-solve', 'roll bounds must be integers')
    wanted = solve.get('metrics') or [k for k in METRICS if k in m_cur and k in points[0]]
    out = {}
    for k in wanted:
        if k not in m_cur or k not in points[0]:
            raise Stop('metric-unavailable', f'{k!r} is not available for this request')
        (lo0, hi0), (lo1, hi1), (lo2, hi2) = points[0][k], points[1][k], points[2][k]
        s_lo, s_hi = lo1 - lo0, hi1 - hi0
        if lo2 - lo1 != s_lo or hi2 - hi1 != s_hi:
            raise Stop('not-linear', f'{k} is not linear in {stat}')
        c_lo, c_hi = m_cur[k]
        if s_lo == 0 and s_hi == 0:
            out[k] = {'affected': False, 'verdict_at_any_roll': judge(m_cur[k], points[0][k])['verdict']}
            continue
        if s_lo <= 0 or s_hi <= 0:
            raise Stop('not-monotone', f'{k} does not rise with {stat}')
        g = (c_hi - lo0) / s_lo  # candidate is certainly higher exactly when x > g
        p = (c_lo - hi0) / s_hi  # candidate is certainly lower exactly when x < p
        row = {'affected': True,
               'certainly_higher_above': show_num(g), 'certainly_lower_below': show_num(p),
               'unresolved_band': show((max(p, F(0)), max(g, F(0))))}
        if roll:
            a, b = roll
            first_win, last_loss = max(math.floor(g) + 1, a), min(math.ceil(p) - 1, b)
            if a > g:
                cls = 'EVERY_ROLL_CERTAINLY_HIGHER'
            elif b < p:
                cls = 'EVERY_ROLL_CERTAINLY_LOWER'
            elif first_win > b and last_loss < a:
                cls = 'UNRESOLVED_AT_EVERY_ROLL'
            else:
                cls = 'DEPENDS_ON_ROLL'
            row.update(classification=cls,
                       min_integer_roll_certainly_higher=int(first_win) if first_win <= b else None,
                       max_integer_roll_certainly_lower=int(last_loss) if last_loss >= a else None)
        out[k] = row
    base = resolve_bow(req.get('candidate'), rounding, 'candidate', extra={stat: F(0)})
    env = _envelope(rounding, sc_cur, sc_cand, (cur, base))
    env['limits'].append('Thresholds bound one stat with every other open input at its worst and best case. They say nothing about how likely a roll is.')
    return {'status': 'OK', 'op': 'threshold', **env,
            'stat': stat, 'unit': SOLVABLE[stat],
            'roll_range': [int(v) for v in roll] if roll else None, 'roll_inputs': notes,
            'current': _side(cur, m_cur), 'candidate_without_stat': _side(base, points[0]),
            'thresholds': out}


def describe():
    return {'patch': PATCH, 'ops': ['compare', 'threshold', 'describe'], 'rounding_modes': sorted(ROUNDING),
            'metrics': METRICS, 'solvable_stats': SOLVABLE, 'rules': RULES, 'excluded': EXCLUDED,
            'stopping_criteria': STOPPING_CRITERIA, 'not_character_dps': True}


def run(req):
    """Single entry point. Never raises on bad input: returns status STOP with reasons."""
    try:
        op = req.get('op', 'compare') if isinstance(req, dict) else None
        if op == 'describe':
            return {'status': 'OK', 'op': 'describe', **describe()}
        if op not in ('compare', 'threshold'):
            raise Stop('bad-op', f'{op!r}')
        return compare(req) if op == 'compare' else threshold(req)
    except Stop as e:
        return {'status': 'STOP', 'kind': 'research_candidate', 'patch': PATCH, 'not_character_dps': True,
                'stops': [{'code': e.code, 'detail': e.detail}]}


# ---------- examples (inputs come from data/gear.json, evidence.md and the pinned tiers) ----------

QUIVER_COLD = {'type': 'cold', 'family': 'ColdDamage', 'level': 65}
EXAMPLES = {
    # Two tooltips from the SSF 70-79 sample. Higher tooltip DPS, lower cold input.
    'display': {
        'op': 'compare', 'patch': PATCH, 'rounding': 'any',
        'current': {'label': 'Beast Rain (Heavy Bow)', 'display': {'physical': [159, 272], 'aps': '1.15'}},
        'candidate': {'label': 'Empyrean Thirst (Heavy Bow)',
                      'display': {'physical': [54, 90], 'fire': [29, 50], 'cold': [33, 54], 'lightning': [10, 198], 'aps': '1.15'}},
        'scenario': {'name': 'no quiver flat', 'skill': 'Ice Shot'},
    },
    # A tooltip against a built bow with open rolls, plus one open quiver cold line.
    'scenario': {
        'op': 'compare', 'patch': PATCH,
        'current': {'label': 'Agony Breeze (Heavy Bow)', 'display': {'physical': [134, 214], 'aps': '1.15'}},
        'candidate': {'label': 'Heavy Bow, level 60 physical tier, Greater Abrasion',
                      'build': {'base': 'Heavy Bow', 'quality_pct': 20,
                                'increased_physical_pct': [{'family': 'LocalPhysicalDamagePercent', 'level': 60}],
                                'flat': [{'type': 'physical', 'min': [16, 24], 'max': [28, 42]}]}},
        'scenario': {'name': 'Polar quiver line, roll open', 'skill': 'Ice Shot', 'added_to_attacks': [QUIVER_COLD],
                     'attack_speed': {'increased_pct_total': 8}},
    },
    # Which local physical roll beats the current bow?
    'threshold': {
        'op': 'threshold', 'patch': PATCH,
        'current': {'label': 'Beast Rain (Heavy Bow)', 'display': {'physical': [159, 272], 'aps': '1.15'}},
        'candidate': {'label': 'Heavy Bow, flat 21-33, one physical prefix open',
                      'build': {'base': 'Heavy Bow', 'quality_pct': 20,
                                'flat': [{'type': 'physical', 'min': 21, 'max': 33}]}},
        'solve': {'stat': 'increased_physical_pct', 'roll': {'family': 'LocalPhysicalDamagePercent', 'level': 46},
                  'metrics': ['weapon_pdps']},
    },
}


def main(argv):
    if len(argv) == 2 and argv[0] == '--run' and argv[1] in EXAMPLES:
        req = EXAMPLES[argv[1]]
    elif argv == ['--examples']:
        print(json.dumps(EXAMPLES, indent=2))
        return 0
    elif argv == ['--describe']:
        req = {'op': 'describe'}
    elif len(argv) == 1 and not argv[0].startswith('--'):
        text = sys.stdin.read() if argv[0] == '-' else Path(argv[0]).read_text(encoding='utf-8-sig')
        try:
            req = json.loads(text)
        except json.JSONDecodeError as e:
            print(json.dumps({'status': 'STOP', 'stops': [{'code': 'bad-json', 'detail': str(e)}]}, indent=2))
            return 2
    else:
        print(__doc__)
        return 2
    out = run(req)
    print(json.dumps(out, indent=2))
    return 0 if out['status'] == 'OK' else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
