"""Capture the pre-1.0 base and modifier tables from the pinned Path of Building PoE2 data export.

Run by hand, after tools/build.py, only when a pin below changes:

    python tools/legacy_snapshot.py            # writes data/legacy-pools.json
    python tools/legacy_snapshot.py --check    # prints the control comparison, writes nothing

tools/build.py never calls this file and never uses the network: it reads data/legacy-pools.json.

Why. Patch 1.0.0 changed base implicits, renamed bases, retired modifier groups and re-rolled tier
values. An item made before 1.0 (an older league on poe.ninja, or Standard) still shows its old
lines. The 1.0.0b tables cannot read such an item, so the reader needs the last pre-1.0 tables.

How the tables are derived. Path of Building ships the game export as Lua: bases with their tags,
and modifiers with ordered spawn-weight tags. A modifier can roll on a base when the first of its
weight tags that the base carries has a weight above zero. The control: the same derivation on the
pinned 1.0 export must reproduce the ordinary rows already in data/mods.csv and
data/expanded-mods.csv. --check prints that comparison per slot.

Nothing here is a drop weight. Path of Building writes weights as 0 or 1.
"""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
import urllib.request
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
sys.path.insert(0, str(ROOT / 'tools'))
REPO = 'https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2'
RAW = 'https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/'
# The last release before the 1.0 data, and the 1.0 release that data/base-audit.csv already pins.
LEGACY = dict(tag='v0.23.1', commit='7d6f530cbdab20389ff8bc6ba97a37ac27f74e41', date='2026-07-28', game='0.5')
CURRENT = dict(tag='v0.26.0', commit='3d6df1a6600976d50131baa5698e606f31e51db5', date='2026-12-14', game='1.0.0b')
BASE_FILES = ('amulet axe belt body boots bow claw crossbow dagger flail focus gloves helmet mace quiver ring '
              'sceptre shield spear staff sword talisman traptool wand').split()
MOD_FILES = ('ModItem.lua', 'ModItemExclusive.lua', 'ModVeiled.lua', 'ModCorrupted.lua', 'ModRunes.lua', 'Essence.lua')
STR = r'"((?:[^"\\]|\\.)*)"'

# Path of Building item type and subtype -> the slot name of game_data.
DEFENCE = {'Armour': 'str', 'Evasion': 'dex', 'Energy Shield': 'int', 'Armour/Evasion': 'str_dex',
           'Armour/Energy Shield': 'str_int', 'Evasion/Energy Shield': 'dex_int',
           'Armour/Evasion/Energy Shield': 'str_dex_int'}
ARMOUR = {'Body Armour': 'Body_Armours', 'Helmet': 'Helmets', 'Gloves': 'Gloves', 'Boots': 'Boots'}
SHIELD = {'Armour': 'Tower_Shields', 'Armour/Energy Shield': 'Crest_Shields', 'Armour/Evasion': 'Targes',
          'Evasion': 'Bucklers'}
PLAIN = {'Amulet': 'Amulets', 'Ring': 'Rings', 'Belt': 'Belts', 'Bow': 'Bows', 'Quiver': 'Quivers',
         'Claw': 'Claws', 'Crossbow': 'Crossbows', 'Dagger': 'Daggers', 'Flail': 'Flails', 'Focus': 'Foci',
         'One Hand Axe': 'One_Hand_Axes', 'One Hand Mace': 'One_Hand_Maces', 'One Hand Sword': 'One_Hand_Swords',
         'Two Hand Axe': 'Two_Hand_Axes', 'Two Hand Mace': 'Two_Hand_Maces', 'Two Hand Sword': 'Two_Hand_Swords',
         'Sceptre': 'Sceptres', 'Spear': 'Spears', 'Talisman': 'Talismans', 'Trap': 'Traps', 'TrapTool': 'Traps',
         'Wand': 'Wands'}
MARTIAL = ('Bows Crossbows Quarterstaves Spears Flails Daggers Claws Talismans Traps One_Hand_Axes One_Hand_Maces '
           'One_Hand_Swords Two_Hand_Axes Two_Hand_Maces Two_Hand_Swords').split()
SHIELDS = ['Tower_Shields', 'Crest_Shields', 'Targes']


def armour_slots(stem):
    return [stem + '_' + d for d in DEFENCE.values()]


# Essence.lua item class -> slots.
ESSENCE_CLASS = {'One Hand Sword': ['One_Hand_Swords'], 'One Hand Axe': ['One_Hand_Axes'], 'One Hand Mace': ['One_Hand_Maces'],
                 'Two Hand Sword': ['Two_Hand_Swords'], 'Two Hand Axe': ['Two_Hand_Axes'], 'Two Hand Mace': ['Two_Hand_Maces'],
                 'Spear': ['Spears'], 'Dagger': ['Daggers'], 'Bow': ['Bows'], 'Flail': ['Flails'], 'Claw': ['Claws'],
                 'Warstaff': ['Quarterstaves'], 'Crossbow': ['Crossbows'], 'Talisman': ['Talismans'],
                 'Amulet': ['Amulets'], 'Ring': ['Rings'], 'Belt': ['Belts'], 'Wand': ['Wands'], 'Staff': ['Staves'],
                 'Sceptre': ['Sceptres'], 'Quiver': ['Quivers'], 'Focus': ['Foci'], 'Buckler': ['Bucklers'],
                 'Shield': SHIELDS, 'TowerShield': ['Tower_Shields'], 'Targe': ['Targes'], 'CrestShield': ['Crest_Shields'],
                 'TrapTool': ['Traps'], **{k: armour_slots(v) for k, v in ARMOUR.items()}}
# ModRunes.lua category -> slots. Checked against the socketable rows of the 1.0 tables by --check.
RUNE_CLASS = {'weapon': MARTIAL, 'martial weapon wand or staff': MARTIAL + ['Wands', 'Staves'],
              'caster': ['Wands', 'Staves'], 'wand': ['Wands'], 'staff': ['Staves'], 'sceptre': ['Sceptres'],
              'armour': [s for stem in ARMOUR.values() for s in armour_slots(stem)] + SHIELDS + ['Bucklers', 'Foci'],
              'helmet': armour_slots('Helmets'), 'body armour': armour_slots('Body_Armours'),
              'gloves': armour_slots('Gloves'), 'boots': armour_slots('Boots'), 'shield': SHIELDS,
              'tower shield': ['Tower_Shields'], 'crest shield': ['Crest_Shields'], 'targe': ['Targes'],
              'buckler': ['Bucklers'], 'focus': ['Foci'], 'bow': ['Bows'], 'crossbow': ['Crossbows'],
              'spear': ['Spears'], 'talisman': ['Talismans'], 'quarterstaff': ['Quarterstaves'],
              'one hand mace': ['One_Hand_Maces'], 'two hand mace': ['Two_Hand_Maces'], 'dagger': ['Daggers'],
              'one hand sword': ['One_Hand_Swords'], 'two hand sword': ['Two_Hand_Swords'],
              'sword': ['One_Hand_Swords', 'Two_Hand_Swords'], 'trap': ['Traps']}


def unquote(s):
    return s.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')


def fetch(pin, path, cache):
    """One pinned file as text. The commit hash fixes the content, so a cached copy never goes stale."""
    local = cache / pin['commit'][:12] / path.replace('/', '_')
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(RAW + pin['commit'] + '/' + path, headers={'User-Agent': 'snapshot-builder'})
        with urllib.request.urlopen(request, timeout=120) as reply:
            local.write_bytes(reply.read())
    raw = local.read_bytes()
    return raw.decode('utf-8'), hashlib.sha256(raw).hexdigest()


def parse_mods(text):
    """["Id"] = { type = "Suffix", affix = "x", "stat", ..., level = n, group = "g", weightKey = {..}, weightVal = {..} }"""
    out = {}
    for line in text.splitlines():
        m = re.match(r'\s*\["([^"]+)"\] = \{ (.*)\},?\s*$', line)
        if not m:
            continue
        key, body = m.groups()
        kind = re.search(r'\btype = "([^"]*)"', body)
        affix = re.search(r'\baffix = ' + STR, body)
        head = re.sub(r'\b(type|affix) = ' + STR + ',?', '', body.split('statOrder')[0])
        level = re.search(r'\blevel = (\d+)', body)
        group = re.search(r'\bgroup = "([^"]*)"', body)
        keys = re.search(r'weightKey = \{([^}]*)\}', body)
        values = re.search(r'weightVal = \{([^}]*)\}', body)
        tags = re.search(r'modTags = \{([^}]*)\}', body)
        out[key] = dict(id=key, type=kind[1] if kind else None, name=unquote(affix[1]) if affix else '',
                        stats=[unquote(x) for x in re.findall(STR, head)], level=int(level[1]) if level else 1,
                        group=group[1] if group else '', keys=re.findall(r'"([^"]*)"', keys[1]) if keys else [],
                        weights=[int(x) for x in re.findall(r'-?\d+', values[1])] if values else [],
                        tags=re.findall(r'"([^"]*)"', tags[1]) if tags else [])
    return out


def parse_bases(text, source):
    out = []
    for m in re.finditer(r'itemBases\["([^"]+)"\] = \{\n(.*?)\n\}\n', text, re.S):
        key, body = m.groups()
        field = lambda name: re.search(r'^\t' + name + ' = ' + STR, body, re.M)
        table = lambda name: re.search(r'^\t' + name + r' = \{([^}]*)\}', body, re.M)
        tags, weapon, armour, req = table('tags'), table('weapon'), table('armour'), table('req')
        numbers = lambda t: {k: float(v) for k, v in re.findall(r'(\w+) = ([\d.]+)', t[1])} if t else {}
        implicit = field('implicit')
        out.append(dict(key=key, file=source, name=unquote(field('name')[1]) if field('name') else key,
                        type=field('type')[1] if field('type') else None,
                        subtype=field('subType')[1] if field('subType') else None,
                        hidden=bool(re.search(r'^\thidden = true', body, re.M)),
                        tags=re.findall(r'(\w+) = true', tags[1]) if tags else [],
                        implicit=unquote(implicit[1]).split('\n') if implicit else [],
                        weapon=numbers(weapon), armour=numbers(armour), req=numbers(req)))
    return out


def parse_essences(text):
    out = []
    for line in text.splitlines():
        m = re.match(r'\s*\["[^"]+"\] = \{ name = ' + STR + r', type = "[^"]*", tierLevel = \d+, mods = \{(.*?)\}, \},?\s*$', line)
        if m:
            out.append((unquote(m[1]), dict(re.findall(r'\["([^"]+)"\] = "([^"]+)"', m[2]))))
    return out


def parse_runes(text):
    """{rune: {category: (lines, bonded lines)}}. A wrapped stat is one effect over several lines."""
    out = {}
    for rune in re.finditer(r'^\t\["([^"]+)"\] = \{\n(.*?)^\t\},\n', text, re.S | re.M):
        entry = out.setdefault(unquote(rune[1]), {})
        for part in re.finditer(r'^\t\t\["([^"]+)"\] = \{\n(.*?)^\t\t\},\n', rune[2], re.S | re.M):
            body = part[2]
            bonded = re.search(r'bonded = \{\n(.*?)\n\t+\},', body, re.S)
            main = body[:bonded.start()] + body[bonded.end():] if bonded else body
            lines = lambda chunk: [unquote(x) for x in re.findall(r'^\s*' + STR + r',\s*$', chunk, re.M)]
            entry[part[1]] = (lines(main), lines(bonded[1] + '\n') if bonded else [])
    return out


def base_slot(base):
    kind, sub = base['type'], base['subtype']
    if kind in ARMOUR:
        return ARMOUR[kind] + '_' + DEFENCE[sub] if sub in DEFENCE else None
    if kind == 'Shield':
        return SHIELD.get(sub)
    if kind == 'Staff':
        return 'Quarterstaves' if sub == 'Warstaff' else 'Staves'
    return PLAIN.get(kind)


def rolls(mod, tags):
    for key, weight in zip(mod['keys'], mod['weights']):
        if key == 'default' or key in tags:
            return weight > 0
    return False


@lru_cache(None)
def shape(effect):
    """A wording with its numbers taken out, and the numbers. PoE2DB and the export differ in dashes only."""
    from affix_fit import parse_effect
    template, ranges = parse_effect(effect)
    return template, tuple((str(a), str(b)) for a, b in ranges)


def text_of(mod):
    return ' '.join(mod['stats'])


def load(pin, cache):
    """The parsed export of one pin and the sha256 of every file read."""
    files, bases = {}, []
    for stem in BASE_FILES:
        path = 'src/Data/Bases/' + stem + '.lua'
        text, files[path] = fetch(pin, path, cache)
        bases.extend(parse_bases(text, stem))
    parsed = {}
    for name in MOD_FILES:
        path = 'src/Data/' + name
        parsed[name], files[path] = fetch(pin, path, cache)
    item = parse_mods(parsed['ModItem.lua'])
    every = dict(parse_mods(parsed['ModItemExclusive.lua']))
    every.update(item)
    return dict(pin=pin, files=files, bases=bases, item=item, every=every,
                veiled=parse_mods(parsed['ModVeiled.lua']), corrupted=parse_mods(parsed['ModCorrupted.lua']),
                runes=parse_runes(parsed['ModRunes.lua']), essences=parse_essences(parsed['Essence.lua']))


def current_rows():
    """The 1.0.0b snapshot rows by slot and pool."""
    out = defaultdict(list)
    for name in ('mods.csv', 'expanded-mods.csv'):
        with (DATA / name).open(encoding='utf-8-sig', newline='') as f:
            for row in list(csv.reader(f))[1:]:
                slot, pool, side, family, level, _, name_, effect, tags, _ = row
                out[slot, pool].append(dict(side=side, family=family, level=int(level or 0), name=name_, effect=effect, tags=tags))
    return out


def current_bases():
    """{name: [(base_id, slot, status)]} of the 1.0.0b base snapshot."""
    import base_pools
    from item_reader import equipment_slot
    out = defaultdict(list)
    seen = set()
    with sqlite3.connect((ROOT / 'ice-shot.sqlite').as_uri() + '?mode=ro', uri=True) as c:
        c.row_factory = sqlite3.Row
        for row in c.execute('select b.*,a.status from base_records b left join base_audit a using(base_id)'):
            if row['base_id'].endswith('Base'):
                continue
            extra = base_pools.equipment().get(row['base_id'], {})
            out[row['name']].append((row['base_id'], equipment_slot(dict(row)), row['status'] or extra.get('status')))
            seen.add(row['base_id'])
    for key, extra in base_pools.equipment().items():
        if key not in seen and extra['slot'] in base_pools.slots():
            out[extra['name']].append((key, extra['slot'], extra['status']))
    return out


def renames(pin, cache):
    text, digest = fetch(pin, 'src/Data/RenamedBases_1_0.lua', cache)
    return dict(re.findall(r'^\s*\["([^"]+)"\] = "([^"]+)",', text, re.M)), digest


def pools_of(export, special_bases=()):
    """{slot: {pool: {mod id}}} for the ordinary, desecrated and corrupted tables of one export."""
    out = defaultdict(lambda: defaultdict(set))
    for base in export['bases']:
        slot = base_slot(base)
        if not slot or base['hidden'] or base['name'] in special_bases:
            continue
        tags = set(base['tags'])
        for pool, mods, kinds in (('normal', export['item'], ('Prefix', 'Suffix')),
                                  ('desecrated', export['veiled'], ('Prefix', 'Suffix')),
                                  ('corrupted', export['corrupted'], ('Corrupted', 'SpecialCorrupted'))):
            for mod in mods.values():
                if mod['type'] in kinds and mod['stats'] and rolls(mod, tags):
                    out[slot][pool].add(mod['id'])
    return out


def family_map(export, tables, rows):
    """Path of Building group -> the coarser family of game_data, learnt from rows both sources share."""
    seen = defaultdict(Counter)
    for slot, pools in tables.items():
        for pool, source in (('normal', export['item']), ('desecrated', export['veiled']), ('corrupted', export['corrupted'])):
            index = defaultdict(set)
            for row in rows.get((slot, pool), ()):
                index[row['side'] if pool != 'corrupted' else 'other', row['level'], shape(row['effect'])].add(row['family'])
            for key in pools.get(pool, ()):
                mod = source[key]
                side = mod['type'][0] if pool != 'corrupted' else 'other'
                for family in index.get((side, mod['level'], shape(text_of(mod))), ()):
                    seen[mod['group']][family] += 1
    return {group: counts.most_common(1)[0][0] for group, counts in seen.items() if len(counts) == 1}


def build(cache):
    old, new = load(LEGACY, cache), load(CURRENT, cache)
    renamed, rename_sha = renames(CURRENT, cache)
    rows, now_bases = current_rows(), current_bases()
    special = {name for name, hits in now_bases.items() if hits and all(status == 'special' for _, _, status in hits)}
    new_tables = pools_of(new, special)
    families = family_map(new, new_tables, rows)

    # Control: the derivation on the 1.0 export against the rows the repository already holds.
    control = {}
    for slot in sorted(new_tables):
        ours = {(new['item'][k]['type'][0], new['item'][k]['level'], shape(text_of(new['item'][k]))) for k in new_tables[slot]['normal']}
        theirs = {(r['side'], r['level'], shape(r['effect'])) for r in rows.get((slot, 'normal'), ())}
        if theirs:
            control[slot] = dict(snapshot=len(theirs), derived=len(ours), shared=len(ours & theirs))

    # Bases. A 1.0 base with the same name, or the name it was renamed to, is the same base today.
    bases = []
    legacy_special = set()
    for base in old['bases']:
        slot = base_slot(base)
        if not slot or base['hidden'] or any(line.startswith('{variant') for line in base['implicit']):
            continue
        name = base['name']
        today = name if name in now_bases else renamed.get(name)
        hits = [h for h in now_bases.get(today, ()) if h[1] == slot] if today else []
        if hits and all(status == 'special' for _, _, status in hits):
            legacy_special.add(name)
        twin = next((b for b in new['bases'] if b['name'] == today and base_slot(b) == slot), None)
        entry = dict(name=name, slot=slot, item_class=base['type'], implicit=base['implicit'],
                     level=int(base['req'].get('level', 0)), now=today if hits else None,
                     now_ids=sorted(h[0] for h in hits),
                     now_implicit=twin['implicit'] if twin else None)
        if base['weapon']:
            entry['weapon'] = [base['weapon'].get(k) for k in ('PhysicalMin', 'PhysicalMax', 'CritChanceBase', 'AttackRateBase')]
        bases.append(entry)
    names = Counter((b['name'], b['slot']) for b in bases)
    bases = [b for b in bases if names[b['name'], b['slot']] == 1]   # same-name twins of one slot stay unread
    bases.sort(key=lambda b: (b['slot'], b['name']))

    old_tables = pools_of(old, legacy_special)
    mods, slots = {}, {}

    def family_of(mod, slot, pool, side):
        if mod['group'] in families:
            return families[mod['group']]
        # A retired group. Its 1.0 replacement usually kept the affix name, side and level.
        same = {r['family'] for r in rows.get((slot, pool), ()) if r['side'] == side and r['level'] == mod['level']
                and r['name'] == mod['name'] and mod['name']}
        return same.pop() if len(same) == 1 else mod['group']

    def keep(mod, side):
        mods[mod['id']] = [side, mod['level'], mod['name'], text_of(mod), ' '.join(mod['tags'])]

    for slot in sorted(old_tables):
        if (slot, 'normal') not in rows:
            continue
        entry = slots[slot] = {}
        for pool, source in (('normal', old['item']), ('desecrated', old['veiled']), ('corrupted', old['corrupted'])):
            listed = []
            for key in sorted(old_tables[slot][pool]):
                mod = source[key]
                side = mod['type'][0] if pool != 'corrupted' else 'other'
                keep(mod, side)
                listed.append([key, family_of(mod, slot, pool, side)])
            entry[pool] = listed
    for name, classes in old['essences']:
        pool = 'perfect_essence' if name.startswith('Perfect ') else 'essence'
        for item_class, key in sorted(classes.items()):
            mod = old['every'].get(key)
            for slot in ESSENCE_CLASS.get(item_class, ()):
                if slot not in slots or not mod or not mod['stats']:
                    continue
                # A display-only Essence record has no side. The 1.0 row of the same Essence gives it.
                twin = [r for r in rows.get((slot, pool), ()) if r['name'] == name]
                side = mod['type'][0] if mod['type'] in ('Prefix', 'Suffix') else None
                if side is None:
                    sides = {r['side'] for r in twin}
                    if len(sides) != 1:
                        continue
                    side = sides.pop()
                level = mod['level'] if mod['type'] in ('Prefix', 'Suffix') else min((r['level'] for r in twin), default=1)
                key = key + '@' + name if mod['type'] not in ('Prefix', 'Suffix') else key
                mods[key] = [side, level, mod['name'], text_of(mod), ' '.join(mod['tags'])]
                family = family_of(mod, slot, 'normal', side)
                if family == mod['group'] and twin and len({r['family'] for r in twin}) == 1:
                    family = twin[0]['family']
                slots[slot].setdefault(pool, []).append([key, family, name])
    for slot in slots:
        for pool in ('essence', 'perfect_essence'):
            slots[slot][pool] = sorted(slots[slot].get(pool, []))
    # Socketables stay by rune class. RUNE_CLASS turns a class into slots.
    sockets = [[rune, item_class, lines, bonded] for rune, classes in sorted(old['runes'].items())
               for item_class, (lines, bonded) in sorted(classes.items()) if item_class in RUNE_CLASS and lines]

    # Control for the rune classes: every 1.0 rune line derived this way must be a 1.0 socketable row.
    rune_control = Counter()
    for rune, classes in new['runes'].items():
        for item_class, (lines, bonded) in classes.items():
            for slot in RUNE_CLASS.get(item_class, ()):
                have = {(r['name'], shape(r['effect'])) for r in rows.get((slot, 'socketable'), ())}
                if not have:
                    continue
                rune_control['derived'] += 1
                rune_control['shared'] += (rune, shape(' '.join(lines))) in have or (rune, shape(''.join(lines))) in have

    changed = sum(1 for b in bases if b['now'] and b['now_implicit'] is not None and b['implicit'] != b['now_implicit'])
    return dict(
        era='pre-1.0', label='before patch 1.0.0', league='Runes of Aldur', game_version=LEGACY['game'],
        current_patch=CURRENT['game'],
        source=dict(repository=REPO, legacy=dict(LEGACY, files=old['files']),
                    current=dict(CURRENT, files=dict(new['files'], **{'src/Data/RenamedBases_1_0.lua': rename_sha}))),
        notes=[
            'The last Path of Building PoE2 data export before patch 1.0.0. It reads items made before 1.0. It is never used to plan a 1.0.0b craft.',
            'slots[slot][pool] lists [modifier id, family] and, for Essences, the Essence name. mods[id] is [side, modifier level, affix name, text, tags].',
            'A modifier is in a slot when it can roll on at least one ordinary pre-1.0 base of the slot. The same derivation on the 1.0 export is compared with data/mods.csv and data/expanded-mods.csv under control.',
            'family is the family of the 1.0.0b tables where both exports share the group. A retired group takes the family of the 1.0.0b row with the same affix name, side and level, else it keeps the group name of the export.',
            'sockets lists [socketable, rune class, lines, bonded lines]. socket_classes gives the slots of a rune class. The classes are a slight superset of the 1.0.0b class tables (see control.runes).',
            'bases[].now is the 1.0.0b name of the same base. A base renamed in 1.0 follows RenamedBases_1_0.lua. now is null when 1.0.0b has no base of that name in the slot.',
            'Weights of the export are 0 or 1. Nothing here is a drop chance.'],
        control=dict(ordinary=control, runes=dict(rune_control)),
        counts=dict(bases=len(bases), bases_with_another_implicit=changed, bases_renamed=sum(1 for b in bases if b['now'] and b['now'] != b['name']),
                    bases_gone=sum(1 for b in bases if not b['now']), modifiers=len(mods),
                    socketables=len(sockets),
                    rows={pool: sum(len(s.get(pool, ())) for s in slots.values())
                          for pool in ('normal', 'desecrated', 'corrupted', 'essence', 'perfect_essence')}),
        renamed={k: renamed[k] for k in sorted(renamed)},
        bases=bases, mods={k: mods[k] for k in sorted(mods)}, slots=slots,
        socket_classes={k: RUNE_CLASS[k] for k in sorted(RUNE_CLASS)}, sockets=sockets)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='print the control comparison and write nothing')
    parser.add_argument('--cache', type=Path, default=ROOT / 'research' / 'pob-cache',
                        help='where the pinned files are kept between runs (git-ignored)')
    args = parser.parse_args()
    data = build(args.cache)
    weak = {slot: v for slot, v in data['control']['ordinary'].items() if v['shared'] < v['snapshot'] or v['derived'] > v['shared']}
    print(json.dumps(dict(counts=data['counts'], control_slots=len(data['control']['ordinary']),
                          slots_not_fully_reproduced=weak, runes=data['control']['runes']), indent=1))
    if not args.check:
        (DATA / 'legacy-pools.json').write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=False) + '\n',
                                                encoding='utf-8', newline='\n')
        print('Wrote data/legacy-pools.json')


if __name__ == '__main__':
    main()
