"""Read one pasted finished item into editable Design goals. Read only. No route and no odds.

derive(c, text) takes c = starts.connect() and the pasted item text and returns

    {'options': [{'label', 'slot', 'base', 'ilvl',
                  'goals': [{'family', 'level', 'optional': False}], 'notes': [str]}],
     'warnings': [str]}

Every option is one complete reading of the explicit lines as ordinary tiers of the item's
class, in the shape of a catalogue preset: whole_item.choices accepts it as it stands, and
the player may then change the base, the item level or any goal. There is one option per
distinct set of (family, tier), and per base when several bases share the pasted name and
the text fits more than one. Its label names the tiers, and then the base, that tell the
options apart.

Nothing is dropped without a word. Either every explicit line is a goal in every option, or
no option is returned and warnings say which line or check stopped the import. Lines that
are not affixes (implicit, rune) are named in warnings.

Fail closed. No option is returned for a special item state, an unverified line boundary or
base, a source tag other than one crafted Essence line whose effect is identical to an
ordinary tier, a search that stopped early, or an item reader warning this module does not
settle. With options, warnings carry limits the player must know. Without options, they
carry the reason.

A goal means "this tier or better" on a new craft. It says nothing about how the pasted
item was made, how often a tier rolls or whether a route to it exists.
"""
import json
import re
from collections import Counter

import whole_item
from affix_fit import capacity, fit
from item_reader import base_boundary, inspect
from starts import ROOT

MIN_PLAN_GOALS = 1
MAX_LINES = 12       # reconstruct.py holds longer items.
MAX_READINGS = 32    # The ceiling of the reader's structural list and of whole_item.read_start.
ESSENCE_POOLS = ('essence', 'perfect_essence')
SIDE_WORD = {'P': 'prefix', 'S': 'suffix'}
ENGINE_CLASSES = ('Bows', 'Quivers')   # reconstruct.py gives these a structural reading of their own.

# Item reader warnings. A warning that starts with none of these blocks the import.
SETTLED = (
    'Base is special or unaudited.',                    # _base: audited ordinary base, implicit lines compared
    'At least one literal tier is above item level.',   # a complete ordinary fit at the item level
    'Some lines have no single-record literal match.',  # the same fit explains merged and hybrid lines
    'Crafted modifier present.',                        # _crafted: one crafted line with an identical ordinary tier
)
PASSED = ('Built in the Path of Building item crafter.',)
# Warnings of a matched ordinary fit. Any other wording blocks the import.
FIT_SETTLED = re.compile(r'Ordinary pool only\.|Line \d+ ".*" also literally matches a special-source record')
FIT_PASSED = re.compile(r'Capacity of \d+ prefixes and \d+ suffixes for |.* is outside declared coverage |'
                        r'Lines [\d, ]+ share the same wording\.')
FIT_HELD = {
    'truncated': 'the search for tier combinations stopped early, so the list of readings is incomplete.',
    'impossible': 'the untagged lines cannot all be ordinary modifiers of this class at this item level.',
    'no_match': 'no combination of ordinary modifiers explains every untagged line at this item level.',
    'unsupported': 'at least one line has no ordinary wording for this class.',
    'invalid_input': 'a line is not written the way the item shows it.',
}
PASTE_HELP = ('Paste the whole item in English: the header with Rarity and the base name, Item Level and every '
              'modifier line. Use the full Ctrl+C text with its separator lines and (implicit) tags, or Path of '
              'Building text with its Implicits count.')
BY_HAND = ('The Item reader shows which tiers each line fits. Set the goals by hand in Design goals if you still '
           'want this target.')


def _held(*reasons):
    return dict(options=[], warnings=list(dict.fromkeys(r for r in reasons if r)))


def _plural(n, word):
    return f'{n} {word}' + ('' if n == 1 else 'es' if word.endswith('x') else 's')


def _same(a, b):
    return ' '.join(a.casefold().split()) == ' '.join(b.casefold().split())


def _unsettled(item):
    return [w for w in item['warnings'] if not w.startswith(SETTLED + PASSED)]


def _classes(cat):
    return 'Supported classes: ' + ', '.join(s['slot'].replace('_', ' ') for s in cat['slots']) + '.'


def _fit_reasons(warnings):
    """Reasons of a failed fit. A special-source note stays only for a line the ordinary pool cannot word."""
    unworded = {m[1] for w in warnings if (m := re.match(r'Line (\d+) ".*" has no wording match', w))}
    kept = []
    for w in warnings:
        note = re.match(r'Line (\d+) ".*" also literally matches a special-source record', w)
        if not w.startswith('Ordinary pool only.') and (not note or note[1] in unworded):
            kept.append(w)
    return kept


def _variant(base):
    """What tells bases with one name apart, as the planner shows it."""
    stats = ' · '.join(f'{v} {k.replace("_", " ")}' for k, v in base['defences'].items() if v)
    detail = stats or base['implicit'] or base['id'].split('/')[-1]
    return f'{detail}, drop level {base["drop"]}' if base['drop'] else detail


def _base(cat, item):
    """(slot record, base record, reason). The base must be one the planner accepts as it stands."""
    name = item['base']['name']
    slot = next((s for s in cat['slots'] if s['slot'] == item['slot']), None)
    if slot is None:
        return None, None, (f'Not imported: the planner has no Design goals for {item["slot"].replace("_", " ")}. '
                            + _classes(cat))
    base = next((b for b in slot['bases'] if b['id'] == item['base']['base_id']), None)
    if base is None or not base['verified'] or re.search(r'Modifiers? allowed', base['implicit'], re.I):
        return slot, base, (f'Not imported: {name} is not an audited ordinary base with ordinary affix limits. Its '
                            'implicit lines are unverified, so the line where the explicit modifiers begin cannot '
                            'be trusted.')
    if base['drop'] and item['ilvl'] < base['drop']:
        return slot, base, (f'Not imported: ordinary {name} starts at item level {base["drop"]} and the pasted item '
                            f'says {item["ilvl"]}. Check the item level and where the item came from.')
    return slot, base, ''


def _implicits_match(item):
    """The reader compares implicit lines only for bases with an audit row in the database.
    Other classes use the equipment audit, the same check as whole_item.read_start."""
    if item['base']['status'] == 'ordinary':
        return True
    audit = json.loads((ROOT / 'data/equipment-bases.json').read_text(encoding='utf-8-sig'))
    row = next((r for r in audit['rows'] if r['base_id'] == item['base']['base_id']), None)
    return bool(row) and base_boundary(dict(status=row['status'], db_implicit=' / '.join(row['implicit_text'])),
                                       item['rows'])


def _tagged(row):
    quoted = f'"{row["text"]}"'
    if row['tags'] == ['fractured']:
        return (f'Not imported: {quoted} is fractured. The planner designs unfractured items, and this import '
                'does not assume which pool a fractured line came from.')
    if row['tags'] == ['desecrated']:
        return (f'Not imported: {quoted} is a desecrated line. It comes from a special pool, and Design goals '
                'select ordinary tiers only.')
    return (f'Not imported: {quoted} carries the source tags {", ".join(row["tags"])}. Only untagged lines and '
            'one crafted Essence line are read.')


def _crafted(slot, row, order):
    """Goals for one crafted line: an ordinary tier whose effect text is identical to the Essence
    record. Every Essence record the line can be must have one, or the line is not a goal."""
    quoted = f'"{row["text"]}"'
    found = {(m['family'], m['level'], m['side'], m['name'], m['effect'])
             for m in row['matches'] if m['pool'] in ESSENCE_POOLS and m['side'] in SIDE_WORD and m['family']}
    if not found:
        return [], [f'Not imported: the crafted line {quoted} matches no Essence record for '
                    f'{slot["slot"].replace("_", " ")}. Its source is unknown.', BY_HAND]
    families = {f['family']: f for f in slot['families']}
    goals, missing = {}, []
    for family, level, side, name, effect in sorted(found):
        f = families.get(family)
        tier = next((t for t in f['tiers'] if _same(t['effect'], effect)), None) if f and f['side'] == side else None
        if tier is None:
            missing.append(f'Not imported: the crafted line {quoted} reads as {name} ({effect}). No ordinary '
                           f'{slot["slot"].replace("_", " ")} tier has that exact effect, so it cannot become a '
                           'Design goal.' + (f' {family} has ordinary tiers with other effects. Choose one by hand '
                                             'only if a substitute is acceptable.' if f else ''))
            continue
        goal = goals.setdefault((family, tier['level']), dict(
            family=family, level=tier['level'], side=side, name=tier['name'] or family, effect=tier['effect'],
            order=order, covers=[(row['text'], '')], essence=[], essence_level=level))
        goal['essence'].append(name)
        goal['essence_level'] = min(goal['essence_level'], level)
    if missing:
        return [], missing + [BY_HAND]
    return list(goals.values()), []


def _share(contribution):
    return ' and '.join(str(lo) if lo == hi else f'{lo} to {hi}' for lo, hi in contribution['possible_roll'])


def _ordinary(explanation, order):
    merged = {x['line_index']: x['merged'] for x in explanation['lines']}
    return [dict(family=m['family'], level=m['mod_level'], side=m['side'][0].upper(),
                 name=m['name'] or m['family'], effect=m['effect'], essence=[],
                 order=min(order[x['line_index']] for x in m['contributions']),
                 covers=[(x['line'], _share(x) if merged[x['line_index']] else '') for x in m['contributions']])
            for m in explanation['mods']]


def _key(reading):
    return tuple(sorted((g['family'], g['level']) for g in reading))


def _reader_agrees(item, readings):
    """Bows and quivers: hold unless the reader's own structural list is complete and the same."""
    structure = item.get('structure') or {}
    if structure.get('status') != 'candidate':
        return [w for w in structure.get('warnings', []) if not w.startswith('Only structural hypotheses.')] \
            or ['The item reader holds the structure of this item.']
    theirs = {(frozenset((m['family'], m['mod_level']) for m in e['ordinary']),
               frozenset(m['family'] for m in e['special'])) for e in structure['explanations']}
    mine = {(frozenset((g['family'], g['level']) for g in r if not g['essence']),
             frozenset(g['family'] for g in r if g['essence'])) for r in readings}
    return [] if theirs == mine else ['This import and the item reader combine the lines differently.']


def _labels(readings):
    if len(readings) == 1:
        return [' + '.join(g['name'] for g in readings[0])]
    tier = lambda g: f'{g["name"]} · {g["effect"]}'
    shared = set.intersection(*(set(_key(r)) for r in readings))
    labels = []
    for r in readings:
        own = [tier(g) for g in r if (g['family'], g['level']) not in shared]
        labels.append(' + '.join(own) if own else 'No other modifier: ' + ' + '.join(g['name'] for g in r))
    if len(set(labels)) < len(labels):
        labels = [' + '.join(f'{tier(g)} [{g["family"]}, level {g["level"]}]' for g in r) for r in readings]
    return labels


def _notes(reading, ilvl):
    notes = []
    for g in reading:
        tier = whole_item.desc(g)
        if g['essence']:
            notes.append(f'{tier} stands in for the crafted line "{g["covers"][0][0]}". '
                         f'{" and ".join(g["essence"])} has the same effect text as this ordinary tier in the local '
                         'snapshot. How the line was made is not part of the goal.')
            if g['level'] > ilvl:
                notes.append(f'{g["name"]} is an ordinary tier from item level {g["level"]} and the pasted item is '
                             f'level {ilvl}. Raise the item level of the new base or choose a lower tier.')
            elif g['essence_level'] > ilvl:
                notes.append(f'The Essence record for this line is modifier level {g["essence_level"]} and the '
                             f'pasted item is level {ilvl}. Check the item level of the paste.')
            continue
        parts = [f'part of "{line}" ({share} of it)' if share else f'"{line}"' for line, share in g['covers']]
        notes.append(f'{tier} covers ' + ' and '.join(parts) + '.')
    sides = Counter(g['side'] for g in reading)
    notes.append(f'This reading uses {_plural(sides["P"], "prefix")} and {_plural(sides["S"], "suffix")}. As '
                 f'ordinary rolls these tiers need item level {max(g["level"] for g in reading)} or above.')
    if len(reading) < MIN_PLAN_GOALS:
        notes.append(f'The planner shows a plan from {MIN_PLAN_GOALS} modifiers up and this reading has '
                     f'{len(reading)}. Add at least {MIN_PLAN_GOALS - len(reading)} more in Design goals before '
                     'you plan.')
    return notes


def _import(c, cat, item):
    name, ilvl = item['base']['name'], item['ilvl']
    if item['rarity'] == 'unique':
        return _held('Not imported: a unique item does not roll from the ordinary affix tables, so its lines are '
                     'not Design goals.')
    if item['rarity'] == 'normal':
        return _held('Not imported: a normal item has no explicit modifiers to turn into goals.')
    if item['flags']:
        return _held(f'Not imported: the item is {", ".join(item["flags"])}. The item reader makes no '
                     'ordinary-affix assumption for an item in a special state.', BY_HAND)
    slot, base, reason = _base(cat, item)
    if reason:
        return _held(reason)
    if not item['explicit_boundary']:
        return _held('Not imported: the line where the explicit modifiers begin is not verified, so an implicit, '
                     'rune or enchant line could be read as an affix.', *_unsettled(item), PASTE_HELP)
    if not _implicits_match(item):
        return _held(f'Not imported: the implicit lines do not match {name}. Check the Implicits count and the '
                     'original item.')

    explicit = [r for r in item['rows'] if r['kind'] != 'separate']
    natural = [(i, r) for i, r in enumerate(explicit) if not r['tags']]
    crafted = [(i, r) for i, r in enumerate(explicit) if r['tags'] == ['crafted']]
    other = [r for r in explicit if r['tags'] and r['tags'] != ['crafted']]
    if not explicit:
        return _held('Not imported: no explicit modifier line was found below the item level.', PASTE_HELP)
    if other:
        return _held(*[_tagged(r) for r in other], BY_HAND)
    if len(crafted) > 1:
        return _held('Not imported: more than one crafted line. Only one crafted Essence line next to ordinary '
                     'lines is read.', BY_HAND)
    if crafted and item['rarity'] != 'rare':
        return _held('Not imported: a crafted line on a magic item is outside the tested model. Only a rare item '
                     'with one crafted Essence line next to ordinary lines is read.')
    if not natural:
        return _held('Not imported: the only explicit line is crafted. The import needs at least one untagged '
                     'ordinary line beside it.')
    if len(natural) > MAX_LINES:
        return _held(f'Not imported: {len(natural)} untagged lines are more than the tested limit of {MAX_LINES}.')
    special = [None]
    if crafted:
        special, reasons = _crafted(slot, crafted[0][1], crafted[0][0])
        if reasons:
            return _held(*reasons)

    result = fit(c, item['slot'], ilvl, [r['text'] for _, r in natural], max_explanations=200)
    if result['status'] != 'matched':
        return _held('Not imported: ' + FIT_HELD.get(result['status'], 'the ordinary lines could not be read.'),
                     *_fit_reasons(result['warnings']))
    unknown = [w for w in result['warnings'] if not (FIT_SETTLED.match(w) or FIT_PASSED.match(w))]
    if unknown:
        return _held('Not imported: the tier search raised a point this import cannot settle.', *unknown)

    rare = dict(zip('PS', capacity(item['slot'])))
    limit = rare if item['rarity'] == 'rare' else {'P': 1, 'S': 1}
    order = [i for i, _ in natural]
    readings, seen = [], set()
    for explanation in result['explanations']:
        for extra in special:
            reading = _ordinary(explanation, order) + ([extra] if extra else [])
            sides = Counter(g['side'] for g in reading)
            if len({g['family'] for g in reading}) != len(reading) or any(sides[s] > limit[s] for s in limit):
                continue
            if _key(reading) not in seen:
                seen.add(_key(reading))
                readings.append(sorted(reading, key=lambda g: g['order']))
    if not readings:
        return _held(f'Not imported: no reading fits a {item["rarity"]} item. Every way to explain the lines '
                     f'repeats a family or needs more than {_plural(limit["P"], "prefix")} or '
                     f'{_plural(limit["S"], "suffix")}.', BY_HAND)
    if item['slot'] in ENGINE_CLASSES:
        differs = _reader_agrees(item, readings)
        if differs:
            return _held('Not imported: the item reader holds this item or reads its structure differently.',
                         *differs)
    if len(readings) > MAX_READINGS:
        return _held(f'Not imported: the numbers fit {len(readings)} tier combinations. That is too many to pick '
                     'from by name.', BY_HAND)
    leftover = _unsettled(item)
    if leftover:
        return _held('Not imported: the item reader raised a point this import cannot settle.', *leftover)

    families = {f['family']: f for f in slot['families']}
    usable, unlisted = [], []
    for reading in readings:
        gone = [g for g in reading if g['family'] not in families or families[g['family']]['side'] != g['side']
                or all(t['level'] != g['level'] for t in families[g['family']]['tiers'])]
        payload = dict(slot=slot['slot'], base=base['id'], ilvl=ilvl,
                       goals=[dict(family=g['family'], level=g['level'], optional=False) for g in reading])
        why = ''
        if not gone:
            try:
                whole_item.choices(c, payload)
            except ValueError as err:
                why = str(err)
        if gone:
            unlisted.append(f'Design goals do not offer {", ".join(whole_item.desc(g) for g in gone)} for '
                            f'{slot["slot"].replace("_", " ")}')
        elif why:
            unlisted.append('The planner refused the goals: ' + why.rstrip('.'))
        else:
            usable.append((reading, payload))
    if not usable:
        return _held('Not imported: no reading can be entered as Design goals in full.',
                     *[w + '.' for w in dict.fromkeys(unlisted)], BY_HAND)

    warnings = []
    if len(usable) > 1:
        warnings.append(f'The numbers fit {len(usable)} tier combinations. Pick the one whose modifier names match '
                        'the advanced item description. If you cannot check the names, stop here: another pick '
                        'aims the craft at other tiers.')
    warnings.extend(f'One more reading is not offered: {w}. If your item shows that name, stop here.'
                    for w in dict.fromkeys(unlisted))
    implicit = [f'"{r["text"]}"' for r in item['rows'] if r['kind'] == 'separate' and 'rune' not in r['tags']]
    runes = [f'"{r["text"]}"' for r in item['rows'] if r['kind'] == 'separate' and 'rune' in r['tags']]
    if implicit:
        warnings.append(f'Not a goal: {", ".join(implicit)} is implicit to {name}. Another base brings its own '
                        'implicit lines.')
    if runes:
        warnings.append(f'Not a goal: {", ".join(runes)} comes from a socketed rune, not from an affix.')
    warnings.append(f'Base and item level {ilvl} are those of the pasted item. Change them in Design goals to plan '
                    'the same modifiers on another base.')
    warnings.append(f'A goal means that tier or better. Untagged lines are read as ordinary modifiers of the '
                    f'local {item["patch"]} snapshot. Nothing here shows how the pasted item was made, and no roll '
                    'or route is promised.')
    warnings.extend(w for w in item['warnings'] if w.startswith(PASSED))
    warnings.extend(w for w in result['warnings'] if FIT_PASSED.match(w))
    labels = _labels([reading for reading, _ in usable])
    return dict(options=[dict(label=label, **payload, notes=_notes(reading, ilvl))
                         for label, (reading, payload) in zip(labels, usable)],
                warnings=list(dict.fromkeys(warnings)))


def derive(c, text):
    if not isinstance(text, str) or not text.strip():
        return _held('Not imported: there is no item text. Paste one finished item.')
    prepared = whole_item.clipboard_text(text)
    cat = whole_item.catalogue(c)
    try:
        return _import(c, cat, inspect(c, prepared))
    except (ValueError, StopIteration) as err:
        reason = str(err) or 'The item text could not be read.'
    ids = re.findall(r'Metadata/[A-Za-z0-9_/]+', reason) if reason.startswith('Ambiguous base.') else []
    if reason.startswith('No audited table mapping'):
        return _held('Not imported: the engine has no affix table for this base type. ' + _classes(cat))
    if reason == 'Patch mismatch':
        return _held('Not imported: the local patch data could not be verified. Rebuild the snapshot first.')
    if not ids:
        return _held('Not imported: ' + reason, PASTE_HELP)
    # Several bases share the pasted name. Keep each one the text itself verifies.
    results = []
    for base_id in ids:
        try:
            results.append(_import(c, cat, inspect(c, prepared, base_id)))
        except (ValueError, StopIteration) as err:
            results.append(_held('Not imported: ' + (str(err) or 'The item text could not be read.')))
    row = c.execute('SELECT name FROM base_records WHERE base_id=?', (ids[0],)).fetchone()
    name = row[0] if row else 'this name'
    good = [r for r in results if r['options']]
    if not good:
        if all(r['warnings'] == results[0]['warnings'] for r in results):
            return results[0]   # The same stop on every base. The shared name is not the reason.
        return _held(f'Not imported: {len(ids)} bases are called {name} and none of them could be imported.',
                     *[w for r in results for w in r['warnings'][:1]])
    bases = {b['id']: b for s in cat['slots'] for b in s['bases']}
    if len(good) == 1:
        note = (f'{len(ids)} bases are called {name}. The pasted text fits one: '
                f'{_variant(bases[good[0]["options"][0]["base"]])}.')
    else:
        note = (f'{len(ids)} bases are called {name} and the pasted text fits {len(good)} of them. The modifiers '
                'read the same on each. Pick the base you mean.')
        for r in good:
            for option in r['options']:
                option['label'] += f' · {name} ({_variant(bases[option["base"]])})'
    return dict(options=[o for r in good for o in r['options']],
                warnings=list(dict.fromkeys([note] + [w for r in good for w in r['warnings']])))


if __name__ == '__main__':
    import argparse
    import sys
    from contextlib import closing
    from pathlib import Path
    from starts import connect
    sys.stdout.reconfigure(encoding='utf8')
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('file', nargs='?', type=Path, help='Item text file. Standard input when left out.')
    args = p.parse_args()
    raw = args.file.read_text(encoding='utf-8-sig') if args.file else sys.stdin.read()
    with closing(connect()) as db:
        print(json.dumps(derive(db, raw), indent=2, ensure_ascii=False))
