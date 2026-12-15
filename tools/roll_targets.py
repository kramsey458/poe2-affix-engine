"""Minimum rolls for ordinary tier goals. Class independent. Read only. Standard library only.

A planner goal means "this family at the selected tier or a higher one". A roll minimum
narrows it to "... and every rolled number at or above roll_min". This module answers
three questions from catalogue ranges alone. It assigns no chance to any roll.

    controls(tier, family=None)             which numbers of a tier can carry a minimum
    classify(tiers, level, ilvl, roll_min)  which allowed tiers always clear it, can miss it or never clear it
    evaluate(c, payload)                    whether a pasted item meets it: met, missed, unknown or open

Supported effects
    * one positive whole-number stat, for example "(170—179)% increased Physical Damage"
    * flat damage "Adds (a—b) to (c—d) ..." whose low end can never exceed its high end
Hybrid tiers, decimal ranges, fixed values and negative stats get no control. Neither does a
whole-number tier in a family whose other tiers of the same wording roll decimals.

Proof rules of evaluate
    met      every reading of the pasted text has the family at the selected tier or higher,
             and even the lowest roll consistent with the displayed numbers clears the minimum
    missed   every reading has the family below the selected tier or below the minimum. The
             family is occupied, so another addition cannot replace it
    open     no reading has the family. The roll is still to come
    unknown  anything else: readings disagree, the minimum falls inside the span left by a
             merged total, a crafted number may hold a second modifier, or the item cannot be read
"""
import json
import re
from collections import Counter

from affix_fit import COVERED_SLOTS, _segment, capacity, fit, parse_effect, parse_line

STATUSES = ('met', 'missed', 'unknown', 'open')
RELATIONS = ('always', 'overlap', 'never', 'different')
NUM = r'[0-9]+(?:\.[0-9]+)?'
# The same number tokens affix_fit.parse_effect cuts, kept with their positions for labels.
TOKEN = re.compile(r'\((-?' + NUM + r')\s*[–—-]\s*(-?' + NUM + r')\)|(' + NUM + r')')
FLAT = re.compile(r'(?:adds )?# to # (?:[a-z]+ )*damage(?: to attacks)?')
ENDS = ('low end', 'high end')
# Catalyst quality scales the displayed numbers of matching modifiers. PoB fields and the tooltip line.
SCALED = re.compile(r'(?im)^\s*(?:catalyst(?:quality)?\s*:|quality\s*\([^)\n]*\)\s*:)')
CRAFTED = ('essence', 'perfect_essence')
ADVANCED = ("Check the modifier names and each modifier's own value in the advanced item description. "
            'Nothing is proven until then.')
BLOCKED = ('The family is occupied below your minimum. Another addition cannot replace or reroll it. '
           'Keep the partial item or restart on a spare.')
SCOPE = ('Roll checks compare catalogue ranges with the displayed whole numbers. '
         'No chance is assigned to any roll.')


def _n(d):
    return int(d) if d == int(d) else float(d)


def _span(lo, hi):
    return str(_n(lo)) if lo == hi else f'{_n(lo)} to {_n(hi)}'


def _names(names):
    names = sorted(set(names))
    return ', '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')


def _spec(effect):
    """The rolled whole numbers of one supported effect, or None."""
    if not isinstance(effect, str) or not effect.strip() or len(effect) > 300:
        return None
    template, ranges = parse_effect(effect)
    tokens = [m.span() for m in TOKEN.finditer(effect)]
    if not ranges or len(tokens) != len(ranges) or '-#' in template:
        return None
    if any(lo < 1 or lo != lo.to_integral_value() or hi != hi.to_integral_value() for lo, hi in ranges):
        return None
    # Two numbers count only as the two ends of one flat damage stat. Low never above high.
    flat = len(ranges) == 2 and FLAT.fullmatch(template) and ranges[0][1] <= ranges[1][0]
    if len(ranges) != 1 and not flat:
        return None
    ranges = [(int(lo), int(hi)) for lo, hi in ranges]
    rolled = [k for k, (lo, hi) in enumerate(ranges) if lo < hi]
    if not rolled:
        return None
    return dict(effect=effect, template=template, ranges=ranges, rolled=rolled, tokens=tokens)


def _fill(spec, parts):
    """The effect wording with each number replaced by the given text."""
    out, last = [], 0
    for (a, b), part in zip(spec['tokens'], parts):
        out += [spec['effect'][last:a], str(part)]
        last = b
    return ''.join(out) + spec['effect'][last:]


def _label(spec, k):
    return _fill(spec, ['#' if j == k else str(lo) if lo == hi else '…'
                        for j, (lo, hi) in enumerate(spec['ranges'])])


def _decimal_family(spec, tiers):
    """True when another tier of the same wording rolls decimals. The stat is then not a
    whole-number stat, whatever this one tier's text shows, and a displayed value may be rounded."""
    for t in tiers or ():
        template, ranges = parse_effect(t.get('effect') or '') if isinstance(t, dict) else ('', [])
        if template == spec['template'] and any(x != x.to_integral_value() for pair in ranges for x in pair):
            return True
    return False


def controls(tier, family=None):
    """Numbers of one tier {name, level, effect} that can carry a minimum, as [{label, min, max}].

    One entry per rolled number, in the order the effect shows them. roll_min uses the same
    order. An unsupported effect gives an empty list. Pass the family's tier list as well to
    leave out a tier whose siblings roll decimals. classify() and evaluate() refuse such a tier.
    """
    spec = _spec(tier.get('effect')) if isinstance(tier, dict) else None
    if not spec or _decimal_family(spec, family):
        return []
    return [dict(label=_label(spec, k), min=spec['ranges'][k][0], max=spec['ranges'][k][1])
            for k in spec['rolled']]


def _thresholds(spec, roll_min):
    """{number position: minimum}. One whole number per control, inside the selected tier."""
    listed = ', '.join(_span(*spec['ranges'][k]) for k in spec['rolled'])
    if (not isinstance(roll_min, list) or len(roll_min) != len(spec['rolled'])
            or any(type(x) is not int for x in roll_min)):
        raise ValueError(f"Give one whole minimum per rolled number of {spec['effect']}: {listed}.")
    need = dict(zip(spec['rolled'], roll_min))
    if any(not spec['ranges'][k][0] <= r <= spec['ranges'][k][1] for k, r in need.items()):
        raise ValueError(f"A minimum roll must lie inside the selected tier {spec['effect']}: {listed}.")
    return need


def _requirement(spec, need):
    return _fill(spec, [need.get(k, lo) for k, (lo, _) in enumerate(spec['ranges'])])


def classify(tiers, level, ilvl, roll_min):
    """Compare every tier at or above the selected one with a roll minimum.

    tiers     one family's ordinary tiers, [{level, name, effect}]
    level     modifier level of the selected tier, the lowest acceptable one
    ilvl      actual item level. A tier above it cannot roll on this item
    roll_min  one whole number per controls() entry of the selected tier

    Returns a JSON-ready dict.
        requirement  the exact roll requirement in the effect's own wording
        needs        [{label, min}] per control
        kind         'whole_tier'   every tier that can roll here always clears the minimum
                     'exact_roll'   at least one of them can land below it, so read the numbers
                     'unavailable'  no tier at or above the selected one can roll at this item level
        tiers        one row per tier at or above the selected one, lowest first:
                     level, name, effect, available, relation and clears
            relation 'always'     its worst roll clears the minimum
                     'overlap'    it can land on either side
                     'never'      its best roll is below the minimum
                     'different'  another wording. The minimum cannot be compared
            clears   per control, the [low, high] span of this tier that clears. None if it cannot

    A higher tier is checked against its own range. It is never assumed to clear.
    """
    if type(level) is not int or type(ilvl) is not int or not 1 <= ilvl <= 100:
        raise ValueError('Use whole numbers for the tier level and the item level.')
    ordered = sorted((t for t in tiers if isinstance(t, dict) and type(t.get('level')) is int),
                     key=lambda t: t['level'])
    if sum(t['level'] == level for t in ordered) != 1:
        raise ValueError('Select one listed tier of this family.')
    chosen = next(t for t in ordered if t['level'] == level)
    spec = _spec(chosen.get('effect'))
    if not spec or _decimal_family(spec, ordered):
        raise ValueError(f"{chosen.get('name') or 'This tier'} has no whole-number roll to set a minimum on. "
                         'Remove its minimum roll.')
    need = _thresholds(spec, roll_min)
    rows = []
    for t in ordered:
        if t['level'] < level:
            continue
        template, ranges = parse_effect(t.get('effect') or '')
        relation, clears = 'different', None
        if template == spec['template'] and len(ranges) == len(spec['ranges']):
            if all(ranges[k][0] >= r for k, r in need.items()):
                relation = 'always'
            elif any(ranges[k][1] < r for k, r in need.items()):
                relation = 'never'
            else:
                relation = 'overlap'
            if relation != 'never':
                clears = [[_n(max(ranges[k][0], r)), _n(ranges[k][1])] for k, r in need.items()]
        rows.append(dict(level=t['level'], name=t.get('name') or '', effect=t.get('effect') or '',
                         available=t['level'] <= ilvl, relation=relation, clears=clears))
    usable = [r for r in rows if r['available']]
    kind = 'exact_roll'
    if not usable:
        kind = 'unavailable'
    elif all(r['relation'] == 'always' for r in usable):
        kind = 'whole_tier'
    return dict(requirement=_requirement(spec, need), kind=kind,
                needs=[dict(label=_label(spec, k), min=r) for k, r in need.items()], tiers=rows)


def _clear_text(spec, need, row):
    parts = []
    for (k, r), (lo, hi) in zip(need.items(), row['clears']):
        span = f'only {lo}' if lo == hi else f'{lo} to {hi}'
        parts.append(f'{ENDS[k]} {span}' if len(spec['ranges']) == 2 else span)
    return ' and '.join(parts)


def _miss_text(spec, need):
    if len(spec['ranges']) == 1:
        return f'Anything below {need[spec["rolled"][0]]} misses'
    return 'A ' + ' or a '.join(f'{ENDS[k]} below {r}' for k, r in need.items()) + ' misses'


def _outlook(goal, ilvl):
    """What a future hit has to show. One sentence per tier that can still roll."""
    spec, need, result = goal['spec'], goal['need'], goal['outlook']
    both = ' on both numbers' if len(need) == 2 else ''
    out = [f'Needs "{result["requirement"]}" or higher{both}.']
    rows = [r for r in result['tiers'] if r['available']]
    if not rows:
        return out[0] + (f" {goal['tier']['name']} needs item level {goal['tier']['level']}. Nothing at or "
                         f'above it can roll at item level {ilvl}.')
    if result['kind'] == 'whole_tier':
        names = ' and '.join(r['name'] for r in rows)
        out.append(f'Every roll of {names} clears it. The tier choice alone enforces this minimum.')
    else:
        sure = [r for r in rows if r['relation'] == 'always']
        for r in rows:
            head = f"{r['name']} ({r['effect']}, level {r['level']})"
            if r['relation'] == 'always':
                if len(sure) < 3:
                    out.append(f'{head} always clears it.')
            elif r['relation'] == 'overlap':
                out.append(f'{head} can miss it. It clears with {_clear_text(spec, need, r)}.')
            elif r['relation'] == 'never':
                out.append(f'{head} never clears it, although it is a higher tier.')
            else:
                out.append(f'{head} has a different effect. This minimum cannot be met by it.')
        if len(sure) > 2:
            out.append('These tiers always clear it: ' + ', '.join(r['name'] for r in sure) + '.')
        out.append(f'{_miss_text(spec, need)}. A miss still occupies the family, so another addition cannot replace it.')
    later = [r for r in result['tiers'] if not r['available']]
    word = dict(always='would always clear it', overlap='could still miss it',
                never='would never clear it', different='has a different effect')
    for relation in RELATIONS:
        names = [f"{r['name']} (level {r['level']})" for r in later if r['relation'] == relation]
        if names:
            out.append(f'Above item level {ilvl}, {" and ".join(names)} {word[relation]}.')
    return ' '.join(out)


def _crafted(c, slot, row):
    """The one crafted line the planner accepts: its family, its numbers and the ordinary tier it equals."""
    matches = [m for m in row['matches'] if m['pool'] in CRAFTED]
    keys = {(m['family'], m['level'], m['side']) for m in matches}
    if len(keys) != 1:
        raise ValueError('The crafted source is ambiguous. Inspect the affix before spending.')
    family, _, side = keys.pop()
    effects = sorted({m['effect'].lower() for m in matches})
    levels = [r[0] for r in c.execute(
        "SELECT level FROM game_data WHERE slot=? AND pool='normal' AND family=? AND side=? AND lower(effect) IN ("
        + ','.join('?' * len(effects)) + ')', [slot, family, side] + effects)]
    template, values = parse_line(row['text'])
    # Level -1: no identical ordinary tier. The planner then counts the family as occupied only.
    return dict(text=row['text'], family=family, side=side, parts=set(family.split('/')),
                level=min(levels, default=-1), template=template, values=values)


def _hidden(c, slot, ilvl, special, natural):
    """Ordinary modifiers that could sit unseen inside the crafted line's number.

    The reader explains untagged lines only. A modifier with one stat merged into the crafted
    line would therefore be missing from every reading. A candidate is another family's tier,
    at or below item level, whose every stat is a line of the item, one of them the crafted line,
    and whose lowest roll fits under each displayed number.
    """
    parsed = [parse_line(x) for x in [special['text']] + natural]
    words = [tuple(t.split(' ')) for t, _ in parsed]
    out = []
    for family, name, effect in c.execute(
            "SELECT DISTINCT family,name,effect FROM game_data WHERE slot=? AND pool='normal' AND level<=? "
            "AND effect IS NOT NULL AND effect!=''", (slot, ilvl)):
        if family in special['parts']:
            continue
        template, ranges = parse_effect(effect)
        for cut in _segment(tuple(template.split(' ')), tuple(ranges), words):
            held = dict(cut)
            if 0 not in held or any(len(rg) != len(parsed[i][1]) or any(lo > v for (lo, _), v in zip(rg, parsed[i][1]))
                                    for i, rg in cut):
                continue
            out.append(dict(family=family, name=name, lines={i - 1 for i in held if i},
                            top=[hi for _, hi in held[0]]))
    return out


def _read(c, planner, text, picked, base, ilvl, slot, targets):
    """Every reading the planner itself accepts: (list of modifier lists, crafted line, hidden candidates).

    Raises ValueError with the reason when the item cannot be read safely. Nothing is proven then.
    """
    from item_reader import inspect
    if SCALED.search(text):
        raise ValueError('Catalyst quality scales the displayed numbers, so the rolls themselves cannot be read.')
    # The planner's own gate: base, item level, rarity, state flags, line boundary and source tags.
    planner.read_start(c, text, base, ilvl, slot, targets, picked)
    item = inspect(c, planner.clipboard_text(text), base['id'])
    natural, tagged = [], []
    for row in item['rows']:
        if row['kind'] == 'separate':
            continue
        if not row['tags']:
            natural.append(row['text'])
        elif row['tags'] == ['crafted']:
            tagged.append(row)
        else:
            raise ValueError(f"The line \"{row['text']}\" is tagged {' and '.join(row['tags'])}. The roll check "
                             'reads untagged lines and one crafted line only.')
    if len(tagged) > 1:
        raise ValueError('Only a single tagged Essence line is supported alongside ordinary affixes.')
    special = _crafted(c, slot['slot'], tagged[0]) if tagged else None
    found = fit(c, slot['slot'], ilvl, natural, max_explanations=32)
    if found['status'] != 'matched':
        raise ValueError('The ordinary lines have no complete reading. Check the complete item text.')
    limit = 1 if item['rarity'] == 'magic' else 3
    readings = []
    for ex in found['explanations']:
        lines = [(m['family'], m['mod_level'], m['side'][0].upper()) for m in ex['mods']]
        if special:
            lines.append((special['family'], special['level'], special['side']))
        if len({k for k, _, _ in lines}) != len(lines) or max(Counter(s for _, _, s in lines).values()) > limit:
            continue
        if picked is not None and json.dumps(tuple(sorted(lines))) != picked:
            continue
        # A compound crafted family occupies each family it names.
        if special and special['parts'] & {m['family'] for m in ex['mods']}:
            continue
        readings.append(ex['mods'])
    if not readings:
        raise ValueError('No valid combination of sources and slots. Inspect the item before spending.')
    return readings, special, _hidden(c, slot['slot'], ilvl, special, natural) if special else []


def _crafted_finding(goal, special, lurking):
    spec, need, tier = goal['spec'], goal['need'], goal['tier']
    shown = f'The crafted line shows "{special["text"]}"'
    if special['template'] != spec['template'] or len(special['values']) != len(spec['ranges']):
        return 'unknown', (f'A crafted line "{special["text"]}" holds this family with a different effect, '
                           'so its numbers cannot be compared with this tier'), False
    value = special['values']
    if any(value[k] < r for k, r in need.items()):
        return 'missed', shown + ', below the minimum'
    hide = {}
    for h in lurking:
        best = hide.setdefault(h['family'], [0] * len(value))
        hide[h['family']] = [max(a, b) for a, b in zip(best, h['top'])]
    if any(value[k] - sum(top[k] for top in hide.values()) < r for k, r in need.items()):
        return 'unknown', (f'{shown}, which clears the minimum only if that number is this modifier alone. '
                           f"The text cannot rule out a merged total with {_names(h['name'] for h in lurking)}")
    if special['level'] == -1:
        return 'unknown', (f'{shown} and its numbers clear the minimum, but this crafted effect has no identical '
                           f"ordinary tier, so the planner does not count it as {tier['name']} or higher"), False
    if special['level'] < tier['level']:
        return 'missed', (f'{shown}. Its numbers clear the minimum, but it equals an ordinary tier of level '
                          f"{special['level']}, below the selected {tier['name']} (level {tier['level']})")
    return 'met', shown + ', at or above the minimum'


def _finding(goal, mods, special, hidden):
    """(verdict, clause) for one reading of the item. A third value False marks an unknown
    that reading the modifier's own value would not settle."""
    spec, need, tier = goal['spec'], goal['need'], goal['tier']
    families = {m['family'] for m in mods}
    lurking = [h for h in hidden if h['family'] not in families]
    if special and goal['family'] in special['parts']:
        return _crafted_finding(goal, special, lurking)
    mod = next((m for m in mods if m['family'] == goal['family']), None)
    if mod is None:
        if any(h['family'] == goal['family'] for h in lurking):
            return 'unknown', (f'No untagged line shows it, but the crafted line "{special["text"]}" could hold it '
                               'in a merged total')
        return 'open', 'Not on the item'
    own = {x['line_index'] for x in mod['contributions']}
    shared = [h['name'] for h in lurking if h['lines'] & own]
    if shared:
        return 'unknown', (f"{mod['name']} fits the untagged text, but its line could also belong to "
                           f"{_names(shared)} merged into the crafted line \"{special['text']}\"")
    lower = mod['mod_level'] < tier['level']
    below_tier = f"{mod['name']} (level {mod['mod_level']}) is below the selected {tier['name']} (level {tier['level']})"
    spans = [iv for x in mod['contributions'] for iv in x['possible_roll']]
    if parse_effect(mod['effect'])[0] != spec['template'] or len(spans) != len(spec['ranges']):
        if lower:
            return 'missed', below_tier
        return 'unknown', (f"{mod['name']} ({mod['effect']}) is a tier with a different effect, "
                           'so this minimum cannot be compared with it'), False
    rolled = _fill(spec, [_span(lo, hi) if len(spans) == 1 or lo == hi else f'({_span(lo, hi)})' for lo, hi in spans])
    partners = [m['name'] for m in mods if m is not mod and own & {x['line_index'] for x in m['contributions']}]
    if partners:
        total = ' and '.join(f'"{x["line"]}"' for x in mod['contributions'])
        where = f"{mod['name']} holds {rolled} of the total {total}, shared with {_names(partners)}"
    else:
        where = f"{mod['name']} shows {rolled}"
    clear = all(spans[k][0] >= r for k, r in need.items())
    short = any(spans[k][1] < r for k, r in need.items())
    if lower:
        note = ('. Its numbers clear the roll minimum. If the numbers are what matter, select '
                f"{mod['name']} as the minimum tier and keep the roll minimum") if clear else ''
        return 'missed', below_tier + note
    if clear:
        return 'met', where + (', and even its lowest possible roll clears the minimum' if partners
                               else ', at or above the minimum')
    if short:
        return 'missed', where + (', and even its highest possible roll is below the minimum' if partners
                                  else ', below the minimum')
    return 'unknown', where + '. The minimum falls inside that span'


def _verdict(goal, readings, special, hidden, ilvl, picked):
    found = list(dict.fromkeys(_finding(goal, mods, special, hidden) for mods in readings))
    verdicts = {f[0] for f in found}
    status = found[0][0] if len(verdicts) == 1 else 'unknown'
    if status == 'open':
        return status, 'Not on the item, so the roll is still to come. ' + _outlook(goal, ilvl)
    lead = f'Minimum "{goal["outlook"]["requirement"]}". '
    if picked is not None:
        lead += 'Using the reading you selected. '
    if len(found) == 1:
        body = found[0][1] + '.'
    else:
        agree = 'that agree' if len(verdicts) == 1 else 'that disagree'
        listed = '; '.join(f'({i}) {f[1]} [{f[0]}]' for i, f in enumerate(found[:4], 1))
        more = f'; and {len(found) - 4} more' if len(found) > 4 else ''
        body = f'The text fits {len(found)} readings {agree}: {listed}{more}.'
    if status == 'missed':
        return status, lead + body + ' ' + BLOCKED
    if status == 'unknown':
        settles = len(verdicts) > 1 or any(len(f) == 2 for f in found)
        body += ' ' + (ADVANCED if settles else 'This check cannot settle it from the text.')
    return status, lead + body


def evaluate(c, payload):
    """Check every goal that carries roll_min. Input is the whole_item.plan payload.

    payload  {slot, base, ilvl, goals, current, stock, reading}. goals[].roll_min is an optional
             list of whole numbers, one per controls() entry of the selected tier.
    Returns  {checks: [{family, status, message}], warnings: [str]}. One check per goal with a
             roll_min, in goal order. status is one of STATUSES.

    Without a pasted item every check is 'open' and the message lists which tiers always clear
    the minimum and which can miss it. A malformed target raises ValueError, like the planner.
    An item that cannot be read safely raises nothing: every check is 'unknown' with the reason.
    """
    import whole_item as planner   # Deferred. The planner may import this module for controls().
    base, ilvl, slot, targets = planner.choices(c, payload)
    goals = []
    for g in payload['goals']:
        if g.get('roll_min') is None:
            continue
        tier = targets[g['family']]
        family = next(f for f in slot['families'] if f['family'] == g['family'])
        outlook = classify(family['tiers'], tier['level'], ilvl, g['roll_min'])
        spec = _spec(tier['effect'])
        goals.append(dict(family=g['family'], tier=tier, spec=spec,
                          need=_thresholds(spec, g['roll_min']), outlook=outlook))
    text = payload.get('current', '')
    if not isinstance(text, str):
        raise ValueError('Paste one item as text.')
    if not goals:
        return dict(checks=[], warnings=[])
    warnings = [SCOPE]
    for g in goals:
        risky = [r['name'] for r in g['outlook']['tiers']
                 if r['available'] and r['level'] > g['tier']['level'] and r['relation'] != 'always']
        if risky:
            warnings.append(f"A higher tier does not guarantee \"{g['outlook']['requirement']}\": "
                            f"{', '.join(risky)} can roll below it. Read the numbers after every hit.")
        if g['outlook']['kind'] == 'unavailable':
            warnings.append(f"{g['tier']['name']} needs item level {g['tier']['level']}. Its roll minimum cannot "
                            f'be met at item level {ilvl}.')
    if not text.strip():
        return dict(checks=[dict(family=g['family'], status='open',
                                 message='Not rolled yet. ' + _outlook(g, ilvl)) for g in goals],
                    warnings=warnings)
    picked = payload.get('reading')
    try:
        readings, special, hidden = _read(c, planner, text, picked, base, ilvl, slot, targets)
    except (ValueError, StopIteration) as err:
        reason = str(err) or 'The item text could not be read.'
        warnings.append('Roll checks held. ' + reason)
        return dict(checks=[dict(family=g['family'], status='unknown',
                                 message='Nothing is proven from the pasted item. ' + reason) for g in goals],
                    warnings=warnings)
    if slot['slot'] not in COVERED_SLOTS:
        p, s, _ = capacity(slot['slot'])
        warnings.append(f"The {slot['slot'].replace('_', ' ')} table is outside the cross-checked bow and quiver "
                        f'tables. Verdicts follow the local catalogue and an assumed limit of {p} prefixes '
                        f'and {s} suffixes.')
    if special:
        warnings.append('A crafted line is on the item. Its number counts as one modifier only where no '
                        'ordinary modifier could be merged into the same line.')
    checks = []
    for g in goals:
        status, message = _verdict(g, readings, special, hidden, ilvl, picked)
        checks.append(dict(family=g['family'], status=status, message=message))
    return dict(checks=checks, warnings=warnings)


if __name__ == '__main__':
    import argparse
    import sys
    from contextlib import closing
    from starts import connect
    sys.stdout.reconfigure(encoding='utf8')
    p = argparse.ArgumentParser(description='Compare the tiers of one family with a roll minimum. Read only.')
    p.add_argument('slot')
    p.add_argument('family')
    p.add_argument('level', type=int, help='modifier level of the lowest acceptable tier')
    p.add_argument('ilvl', type=int, help='actual item level')
    p.add_argument('roll_min', type=int, nargs='*', help='one whole number per rolled number')
    a = p.parse_args()
    with closing(connect()) as db:
        rows = [dict(r) for r in db.execute(
            "SELECT DISTINCT level,name,effect FROM game_data WHERE slot=? AND pool='normal' AND family=? "
            'ORDER BY level', (a.slot, a.family))]
    try:
        if not a.roll_min:
            print(json.dumps([dict(t, controls=controls(t, rows)) for t in rows], indent=1, ensure_ascii=False))
        else:
            print(json.dumps(classify(rows, a.level, a.ilvl, a.roll_min), indent=1, ensure_ascii=False))
    except ValueError as err:
        p.error(str(err))
