"""Reverse workflow: from a finished rare bow or quiver back to a start and the clicks that rebuild it.

derive(c, item) takes c = starts.connect() and item = item_reader.inspect(c, text). It reads the one
{crafted} Essence line and the ordinary lines, proposes precursor items, replays the essence step
on each with order_search.py and keeps only the orders the engine completes on a single forced
branch. Held research: no odds, no in-game proof, nothing here is a released recipe.

Returns {'routes': [{'start', 'steps', 'result', 'risk', 'materials'}], 'warnings': [...]}.
Empty routes always come with a reason in warnings.
"""
from contextlib import closing
from itertools import combinations
from pathlib import Path

import order_search as osr

SIDE = {'prefix': 'P', 'suffix': 'S', 'P': 'P', 'S': 'S'}
WORD = {'P': 'prefix', 'S': 'suffix'}
# Lines most builds on these classes throw away. Only used to name an example disposable line.
JUNK = ('LifeGainedFromEnemyDeath', 'ManaGainedFromEnemyDeath', 'LightRadiusAndAccuracy', 'IncreasedAccuracy',
        'ReducedLocalAttributeRequirements', 'StunThreshold', 'ThornsDamage')
MAX_READINGS = 3
_SNAPSHOTS = {}


def _snapshot(c):
    path = next((r[2] for r in c.execute('PRAGMA database_list') if r[1] == 'main' and r[2]), None)
    key = str(Path(path).resolve()) if path else None
    if key not in _SNAPSHOTS:
        _SNAPSHOTS[key] = osr.Snapshot.load(key)
    return _SNAPSHOTS[key]


def _clean(effect):
    return ' '.join(str(effect).replace('—', '-').replace('–', '-').split())


def _describe(snap, slot, family, level):
    t = [x for x in snap.tiers if x.slot == slot and x.family == family and x.level == level]
    if len(t) != 1:
        return f'{family} (modifier level {level})'
    return f'"{t[0].name}" {_clean(t[0].effect)} ({WORD[t[0].side]}, modifier level {level})'


def _mod_text(snap, slot, mod):
    if mod.crafted:
        return f'{_clean(mod.effect)} ({WORD[mod.side]}, crafted by {mod.material}, modifier level {mod.levels[0]})'
    return _describe(snap, slot, mod.family, mod.levels[0])


def _readings(item):
    """Distinct structural readings: (material row, ordinary lines). Order kept."""
    seen, out = set(), []
    for e in item['structure']['explanations']:
        if len(e['special']) != 1:
            continue
        s = e['special'][0]
        ordinary = tuple(sorted((SIDE[m['side']], m['family'], m['mod_level']) for m in e['ordinary']))
        sig = (s['pool'], s['name'], s['side'], s['family'], s['level'], ordinary)
        if sig not in seen:
            seen.add(sig)
            out.append((s, ordinary))
    return out


def _failure(replay):
    for cls in replay['leaf_classes']:
        if cls['reason']:
            return f"{cls['reason']['kind']} ({cls['reason']['rule']}): {cls['reason']['detail']}"
    if replay['unsupported_steps']:
        return ('no tooltip or register row covers this exact material, omen and class (evidence grade '
                + ', '.join(sorted(set(replay['unsupported_steps'].values()))) + ')')
    return f"engine status {replay['status']}"


def _leftover_text(snap, slot, leftover, when):
    if not leftover:
        return 'Every pasted explicit line is accounted for.'
    return (f'Not reproduced by this route ({len(leftover)} line(s), {when}): '
            + '; '.join(_describe(snap, slot, f, lv) for _, f, lv in leftover)
            + '. This engine has no action for adding ordinary lines to a rare, so how they arrived is open.')


def _final(snap, slot, state):
    return '; '.join(_mod_text(snap, slot, m) for m in state.mods)


def _roll_note(special, text):
    return (f'{special["name"]} fixes the tier ({_clean(special["effect"])}, modifier level {special["level"]}). '
            f'Your line reads "{text}". The roll inside that range is random, so expect the same tier, '
            'not the same numbers.')


def _from_magic(snap, item, special, ordinary, crafted_text, routes, warnings):
    """Guaranteed essence on a magic item: the start is one or two of the ordinary lines."""
    slot, base, ilvl, mat = item['slot'], item['base']['name'], item['ilvl'], special['name']
    target = osr.Target(special['family'], special['level'], mat)
    eng = osr.OrderSearch(snap, [target])
    starts = [(x,) for x in ordinary] + [p for p in combinations(ordinary, 2) if p[0][0] != p[1][0]]
    starts.sort(key=lambda s: (-len(s), s))
    failed = {}
    for keep in starts:
        try:
            start = osr.magic_start(snap, base, ilvl, [(f, lv) for _, f, lv in keep])
        except ValueError as e:
            failed[str(e)] = failed.get(str(e), 0) + 1
            continue
        rep = eng.replay(start, [osr.essence(mat)])
        if rep['status'] != 'DETERMINATE_COMPLETE':
            why = _failure(rep)
            failed[why] = failed.get(why, 0) + 1
            continue
        end = osr.apply(snap, start, osr.essence(mat)).outcomes[0].state
        leftover = [x for x in ordinary if x not in keep]
        lines = ' and '.join(_describe(snap, slot, f, lv) for _, f, lv in keep)
        free = [WORD[s] for s in 'PS' if not start.count(s)]
        steps = [f'Find or roll a magic {base} at item level {ilvl} that shows exactly: {lines}. '
                 'A higher or lower roll inside the same tier is the functional alternative. A different tier is not.']
        if free:
            steps.append(f'Do not use an Orb of Augmentation first. The {free[0]} is open and a random '
                         f'{free[0]} could take a family you want later'
                         + (f', including {special["family"]} itself, which would block the essence.' if special['side'] == SIDE[free[0]] else '.'))
        steps += [f'Use 1 {mat} on the magic {base}. It becomes rare and gains the guaranteed crafted line '
                  f'{_clean(special["effect"])} ({WORD[special["side"]]}).',
                  _roll_note(special, crafted_text),
                  'Stop and read the item. It now carries a crafted line, so this engine plans no second guaranteed '
                  'essence line on it.']
        routes.append({
            'start': f'Magic {base}, item level {ilvl}, with {lines}',
            'steps': steps,
            'result': (f'Rare {base}, item level {ilvl}: {_final(snap, slot, end)}. '
                       f'Rebuilds {len(keep) + 1} of {len(ordinary) + 1} pasted explicit lines. '
                       + _leftover_text(snap, slot, leftover, 'added after the essence')),
            'risk': ('Engine replay: one forced outcome, no random branch in the essence click (order_search '
                     f'status {rep["status"]}, held rules, patch {snap.patch}). Open: finding the magic start is '
                     'not modelled, the essence roll inside its range is random, and nothing here was tested in game.'
                     + (' The remaining pasted lines need random additions outside this model.' if leftover else '')),
            'materials': dict(rep['materials_if_all_steps_used'])})
    for why, n in failed.items():
        warnings.append(f'{n} magic start(s) for {mat} dropped: {why}')


def _disposable(snap, slot, ilvl, side, taken):
    by = {}
    for t in snap.pool(slot, side, ilvl):
        if not set(osr._fams(t.family)) & taken:
            by.setdefault(t.family, []).append(t.level)
    if not by:
        return None
    family = next((f for f in JUNK if f in by), sorted(by)[0])
    return family, min(by[family])


def _from_rare(snap, item, special, ordinary, crafted_text, routes, warnings):
    """Guaranteed line on a rare: an omen removes one line of a side, the essence line takes a slot."""
    slot, base, ilvl, mat = item['slot'], item['base']['name'], item['ilvl'], special['name']
    target = osr.target_from_material(snap, slot, mat)
    eng = osr.OrderSearch(snap, [target])
    taken = {f for _, fam, _ in ordinary for f in osr._fams(fam)} | set(osr._fams(special['family']))
    for omen, (side, omen_name) in osr.OMENS.items():
        keep = [x for x in ordinary if x[0] != side]
        leftover = [x for x in ordinary if x[0] == side]
        junk = _disposable(snap, slot, ilvl, side, taken)
        if not junk:
            warnings.append(f'{omen_name}: no free ordinary {WORD[side]} family at item level {ilvl} to use as the disposable line.')
            continue
        act = [osr.rare_essence(mat, omen)]

        def rare(lines):
            return osr.observed_rare(snap, base, ilvl, [(f, lv, 'keep') for _, f, lv in lines] + [(*junk, 'disposable')],
                                     evidence='hypothetical precursor inferred from pasted item text, not an observation')
        try:
            start = rare(keep)
        except ValueError as e:
            warnings.append(f'{omen_name} + {mat}: no valid precursor ({e})')
            continue
        rep = eng.replay(start, act)
        if rep['status'] != 'DETERMINATE_COMPLETE':
            warnings.append(f'{omen_name} + {mat} dropped: {_failure(rep)}')
            continue
        end = osr.apply(snap, start, act[0]).outcomes[0].state
        junk_text = _describe(snap, slot, *junk)
        kept_text = '; '.join(_describe(snap, slot, f, lv) for _, f, lv in keep) or 'no other line'
        risk = (f'Engine replay: the disposable line is the only {WORD[side]}, so the removal has one modelled '
                f'outcome (order_search status {rep["status"]}, held rules, patch {snap.patch}). Open: how the '
                'precursor rare is obtained is not modelled, the crafted roll inside its range is random, and '
                'nothing here was tested in game.')
        if leftover and len(leftover) < 3:
            # Same click on the item with every pasted line present: count the branches that eat a keeper.
            try:
                full = eng.replay(rare(list(ordinary)), act)
                lost = sum(c['count'] for c in full['leaf_classes'] if c['result'] == 'FORBIDDEN_LOSS')
                total = sum(c['count'] for c in full['leaf_classes'])
                if lost:
                    risk += (f' If the {len(leftover)} other pasted {WORD[side]} line(s) are already on the item when '
                             f'you click, {lost} of {total} modelled removal branches destroy a line you keep. '
                             'Branch counts are not odds.')
                else:
                    risk += f' With the other pasted {WORD[side]} lines present the engine answers: {_failure(full)}'
            except ValueError:
                pass
        steps = [f'Hold a rare {base} at item level {ilvl} whose only {WORD[side]} is the disposable one. Example '
                 f'disposable line: {junk_text}. Any single unwanted {WORD[side]} of a family not otherwise on the item '
                 'behaves the same in this model.',
                 f'Check before clicking: exactly one {WORD[side]} on the item, no crafted line, not corrupted, '
                 f'and a free {WORD[special["side"]]} slot once the disposable line is gone.',
                 f'Activate 1 {omen_name}. It limits the removal to {WORD[side]} lines.',
                 f'Use 1 {mat}. It removes the disposable {WORD[side]} and adds the guaranteed crafted line '
                 f'{_clean(special["effect"])} ({WORD[special["side"]]}).',
                 _roll_note(special, crafted_text)]
        if leftover:
            steps.append(f'The {len(leftover)} pasted {WORD[side]} line(s) must come after this click, when the '
                         f'{WORD[side]} side no longer needs to be sacrificed.')
        routes.append({
            'start': (f'Rare {base}, item level {ilvl}, with kept lines: {kept_text}; and one disposable {WORD[side]}: {junk_text}'),
            'steps': steps,
            'result': (f'Rare {base}, item level {ilvl}: {_final(snap, slot, end)}. '
                       f'Rebuilds {len(keep) + 1} of {len(ordinary) + 1} pasted explicit lines. '
                       + _leftover_text(snap, slot, leftover, 'added after the removal')),
            'risk': risk,
            'materials': dict(rep['materials_if_all_steps_used'])})


def derive(c, item):
    """Routes back from one inspected item. Never raises for an unsupported item: it explains."""
    routes, warnings = [], []

    def out(reason=None):
        if reason:
            warnings.insert(0, reason)
        if not routes and not reason:
            warnings.insert(0, 'No route: every inferred precursor was refused by the action engine. Reasons follow.')
        return {'routes': routes, 'warnings': list(dict.fromkeys(warnings))}
    try:
        slot, rarity, rows, structure = item['slot'], item['rarity'], item['rows'], item['structure']
    except (KeyError, TypeError):
        return out('Out of scope: pass the dict returned by item_reader.inspect(c, text).')
    if slot not in osr.SLOTS or rarity != 'rare':
        return out(f'Out of scope: needs a finished rare bow or quiver. This is a {rarity} item in {slot}.')
    if item.get('flags'):
        return out('Out of scope: special item state (' + ', '.join(item['flags']) + ').')
    tagged = [r for r in rows if r['kind'] != 'separate' and r['tags']]
    crafted = [r for r in tagged if r['tags'] == ['crafted']]
    if len(tagged) != len(crafted):
        return out('Out of scope: fractured, desecrated or mixed-source lines are outside the action engine.')
    if not crafted:
        return out('Out of scope: no {crafted} line. Paste PoB item text that tags the Essence line with {crafted}. '
                   'Without the tag an essence line cannot be told from an ordinary roll.')
    if len(crafted) > 1:
        return out('Out of scope: more than one {crafted} line. The engine plans one guaranteed line per item.')
    if structure.get('status') != 'candidate':
        return out('Out of scope: the lines do not resolve to one structural reading ('
                   + ' '.join(structure.get('warnings', [])[:2]) + ')')
    readings = _readings(item)
    if not readings:
        return out('Out of scope: the {crafted} line matches no single Essence line for this class.')
    materials = sorted({s['name'] for s, _ in readings})
    if len(materials) > 1:
        return out('Out of scope: the {crafted} line fits several materials (' + ', '.join(materials)
                   + '). Identify the essence used before asking for a route.')
    if not any(o for _, o in readings):
        return out('Out of scope: no identifiable ordinary line to start from.')
    if len(readings) > 1:
        warnings.append(f'{len(readings)} tier readings fit the ordinary lines. Routes for '
                        f'{min(len(readings), MAX_READINGS)} reading(s) are listed. Check the tiers on the item.')
    snap = _snapshot(c)
    if snap.patch != item.get('patch'):
        return out(f'Out of scope: item was read on patch {item.get("patch")}, the action snapshot is {snap.patch}.')
    seen = set()
    for special, ordinary in readings[:MAX_READINGS]:
        if not ordinary:
            continue
        found = []
        (_from_magic if special['pool'] == 'essence' else _from_rare)(
            snap, item, special, ordinary, crafted[0]['text'], found, warnings)
        found.sort(key=lambda r: 'Every pasted explicit line is accounted for' not in r['result'])
        for r in found:
            if r['start'] not in seen:
                seen.add(r['start'])
                routes.append(r)
    if routes:
        warnings.append('Held research output. Not a released recipe, no odds and no in-game proof. '
                        'A matching history is one that fits the rules, not the history of your item.')
        warnings += [w for w in item.get('warnings', []) if not w.startswith('Crafted modifier present')]
    return out()


EXAMPLE_BOW = """Rarity: Rare
Gale Song
Warmonger Bow
Item Level: 77
Implicits: 0
162% increased Physical Damage
{crafted}Adds 20 to 35 Physical Damage
18% increased Attack Speed"""

if __name__ == '__main__':
    import argparse, json, sys
    from item_reader import inspect
    from starts import connect
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('file', nargs='?', type=Path, help='PoB item text. Reads stdin when omitted, --example for a built-in bow')
    p.add_argument('--example', action='store_true')
    p.add_argument('--base-id')
    a = p.parse_args()
    sys.stdout.reconfigure(encoding='utf8')
    raw = EXAMPLE_BOW if a.example else a.file.read_text(encoding='utf-8-sig') if a.file else sys.stdin.read()
    with closing(connect()) as db:
        try:
            print(json.dumps(derive(db, inspect(db, raw, a.base_id)), ensure_ascii=False, indent=2))
        except ValueError as err:
            print(json.dumps({'routes': [], 'warnings': [f'Could not read the item: {err}']}, indent=2))
