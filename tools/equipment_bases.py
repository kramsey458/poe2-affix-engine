"""Build data/equipment-bases.json: a base map for rings, amulets, belts and armour.

Reads   data/bases.json and data/mods.csv (never written).
Fetches public pages only: the RePoE PoE2 base export (one file plus its index)
        and seven PoE2DB class pages. No per-base requests. Pages are cached
        outside the project.
Writes  data/equipment-bases.json, one row per metadata id.

Bows and quivers are not touched here; data/base-audit.csv covers them.
drop_level comes from the game export. It is never derived from a level requirement.

Run from the project root:  python tools/equipment_bases.py [--cache DIR] [--offline]
"""
import argparse, csv, hashlib, html, json, re, tempfile, time, urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PATCH = '1.0.0b'
SITE = 'https://poe2db.tw/us/'
REPOE = 'https://repoe-fork.github.io/poe2/'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
# RePoE item_class -> (PoE2DB class page, id of its item list pane, game_data slot stem)
CLASSES = {
    'Ring': ('Rings', 'RingsItem', 'Rings'),
    'Amulet': ('Amulets', 'AmuletsItem', 'Amulets'),
    'Belt': ('Belts', 'BeltsItem', 'Belts'),
    'Body Armour': ('Body_Armours', 'BodyArmoursItem', 'Body_Armours'),
    'Helmet': ('Helmets', 'HelmetsItem', 'Helmets'),
    'Gloves': ('Gloves', 'GlovesItem', 'Gloves'),
    'Boots': ('Boots', 'BootsItem', 'Boots'),
}
JEWELLERY = ('Ring', 'Amulet', 'Belt')
ATTR_TAGS = ['str_dex_int', 'str_dex', 'str_int', 'dex_int', 'str', 'dex', 'int']
# Core id series. Anything outside these is not called ordinary.
CORE = {
    'Ring': r'FourRing\d+[a-c]?', 'Amulet': r'FourAmulet\d+', 'Belt': r'FourBelt\d+',
    'Body Armour': r'FourBody(Str|Dex|Int|StrDex|StrInt|DexInt)\d+[a-c]?(Cruel|Endgame)?',
    'Helmet': r'FourHelmet(Str|Dex|Int|StrDex|StrInt|DexInt)\d+[a-c]?(Cruel|Endgame)?',
    'Gloves': r'FourGloves(Str|Dex|Int|StrDex|StrInt|DexInt)\d+[a-c]?(Cruel|Endgame)?',
    'Boots': r'FourBoots(Str|Dex|Int|StrDex|StrInt|DexInt)\d+[a-c]?(Cruel|Endgame)?',
}
# Id words that name a non-ordinary origin.
SPECIAL_ID = r'Unique|Demigod|Wreath|Ascendancy|Verisium|Lake|Delirium|Breach'
DB_PROPS = {'Armour': 'armour', 'Evasion Rating': 'evasion', 'Energy Shield': 'energy_shield', 'Runic Ward': 'ward'}
PIN_PROPS = {'Armour': 'armour', 'Evasion': 'evasion', 'EnergyShield': 'energy_shield', 'Ward': 'ward'}


def get(url, name, cache, offline):
    """Return (bytes, sha256, fetched_utc) of one public file, from cache when present."""
    f = cache / name
    if not f.exists():
        if offline:
            raise SystemExit('not cached: ' + name)
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            f.write_bytes(r.read())
        time.sleep(2)
    raw = f.read_bytes()
    stamp = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return raw, hashlib.sha256(raw).hexdigest(), stamp


def text(x):
    x = re.sub(r'<br ?/?>', ' ', x)
    x = re.sub(r'<[^>]+>', '', x)
    x = html.unescape(x).replace('—', '-').replace('–', '-').replace('�', '-')
    return re.sub(r'\s+', ' ', x).strip()


def parse_list(page, pane):
    """The item list of a PoE2DB class page, in page order: name, defences, requirements, implicits."""
    a = page.find('id="%s"' % pane)
    if a < 0:
        raise SystemExit('PoE2DB layout changed: no pane ' + pane)
    b = page.find('class="tab-pane', a + 60)
    out = []
    for col in page[a:b if b > 0 else len(page)].split('<div class="col">')[1:]:
        nm = re.search(r'href="([^"]+)">([^<]+)</a>', col)
        rec = dict(name=html.unescape(nm[2]), href=nm[1], defences={}, req={}, implicits=[], other=[])
        for p in re.findall(r'<div class="property">(.*?)</div>', col, re.S):
            m = re.match(r'(.+?): (\d+)$', text(p))
            if m and m[1] in DB_PROPS:
                rec['defences'][DB_PROPS[m[1]]] = int(m[2])
            else:
                rec['other'].append(text(p))
        m = re.search(r'<div class="requirements">(.*?)</div>', col, re.S)
        if m:
            r = text(m[1])
            lv = re.search(r'Level (\d+)', r)
            if lv:
                rec['req']['level'] = int(lv[1])
            for n, k in re.findall(r'(\d+) (Str|Dex|Int)', r):
                rec['req'][k.lower()] = int(n)
        rec['implicits'] = [text(i) for i in re.findall(r'<div class="implicitMod">(.*?)</div>', col, re.S) if text(i)]
        out.append(rec)
    return out


def slot_of(cls, tags):
    stem = CLASSES[cls][2]
    if cls in JEWELLERY:
        return stem
    for a in ATTR_TAGS:
        if a + '_armour' in tags:
            return stem + '_' + a
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=str(Path(tempfile.gettempdir()) / 'equipment-bases-cache'))
    ap.add_argument('--offline', action='store_true')
    a = ap.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)

    idx, _, _ = get(REPOE, 'repoe_index.html', cache, a.offline)
    version = (re.search(r'RePoE - PoE2 version ([\w.]+)', idx.decode('utf8')) or [None, 'unknown'])[1]
    raw, rsha, rstamp = get(REPOE + 'base_items.min.json', 'base_items.min.json', cache, a.offline)
    repoe = json.loads(raw)
    sources = [dict(id='repoe', role='metadata id, drop_level, release_state, tags, requirements, defences, implicit ids',
                    url=REPOE + 'base_items.min.json', version=version, sha256=rsha, fetched_utc=rstamp)]

    pin_doc = json.loads(Path('data/bases.json').read_text(encoding='utf8'))
    pins = {r['base_id']: r for r in pin_doc['rows']}
    with open('data/mods.csv', encoding='utf-8-sig', newline='') as f:
        mod_slots = {r['class'] for r in csv.DictReader(f) if r['pool'] == 'normal'}

    rows, problems = [], []
    for cls, (page, pane, _) in CLASSES.items():
        raw, sha, stamp = get(SITE + page, page + '.html', cache, a.offline)
        listing = parse_list(raw.decode('utf8', 'replace'), pane)
        url = SITE + page
        sources.append(dict(id='poe2db:' + page, role='class item list: name, requirements, defences, implicit text',
                            url=url, sha256=sha, fetched_utc=stamp, listed=len(listing)))
        ids = [k for k, v in repoe.items() if v.get('item_class') == cls]
        # PoE2DB lists a class in game-file order, the same order as the export. Names are checked row by row.
        aligned = len(ids) == len(listing) and all(repoe[k]['name'] == d['name'] for k, d in zip(ids, listing))
        if not aligned:
            problems.append('%s: PoE2DB list (%d) does not line up with RePoE (%d); matched by unique name only' % (cls, len(listing), len(ids)))
        by_name = {}
        for d in listing:
            by_name.setdefault(d['name'], []).append(d)
        names = Counter(repoe[k]['name'] for k in ids)

        for n, bid in enumerate(ids):
            r = repoe[bid]
            short = bid.rsplit('/', 1)[1]
            tags = r.get('tags', [])
            rq = r.get('requirements') or {}
            req = {k: rq[j] for k, j in (('level', 'level'), ('str', 'strength'), ('dex', 'dexterity'), ('int', 'intelligence')) if rq.get(j)}
            dfn = {k: v['min'] for k, v in (r.get('properties') or {}).items() if k in DB_PROPS.values() and v.get('min')}
            if aligned:
                d = listing[n]
            else:
                d = by_name[r['name']][0] if len(by_name.get(r['name'], [])) == 1 and names[r['name']] == 1 else None
            p = pins.get(bid)
            # The export carries no requirement block for jewellery. PoE2DB's printed requirement is used there.
            req_source = 'repoe'
            if cls in JEWELLERY:
                req, req_source = (dict(d['req']), 'poe2db') if d else ({}, None)

            diffs = []
            if d:
                if cls not in JEWELLERY and {k: v for k, v in d['req'].items() if v > 1 or k != 'level'} != {k: v for k, v in req.items() if v > 1 or k != 'level'}:
                    diffs.append('requirements repoe=%s db=%s' % (req, d['req']))
                if d['defences'] != dfn:
                    diffs.append('defences repoe=%s db=%s' % (dfn, d['defences']))
                if bool(d['implicits']) != bool(r.get('implicits')) and cls in JEWELLERY:
                    diffs.append('implicit presence repoe=%s db=%s' % (r.get('implicits'), d['implicits']))
            pin_diffs = []
            if p:
                if p['name'] != r['name']:
                    pin_diffs.append('name pin=%s' % p['name'])
                preq = {k: int(v) for k, v in p['requirements'].items() if v}
                if {k: v for k, v in preq.items() if v > 1 or k != 'level'} != {k: v for k, v in req.items() if v > 1 or k != 'level'}:
                    pin_diffs.append('requirements pin=%s %s=%s' % (preq, req_source, req))
                pdef = {PIN_PROPS[k]: int(v) for k, v in p['defences'].items() if k in PIN_PROPS and v}
                if pdef != dfn:
                    pin_diffs.append('defences pin=%s repoe=%s' % (pdef, dfn))
                # PoB adds tags of its own, so only tags the pin lacks count as a difference.
                if set(tags) - set(p['tags']):
                    pin_diffs.append('tags missing in pin=%s' % sorted(set(tags) - set(p['tags'])))

            # Status. 'special' needs positive evidence of a non-ordinary origin, 'ordinary' needs every check to pass.
            special, doubt = [], []
            if r.get('release_state') != 'released':
                special.append('release_state ' + str(r.get('release_state')))
            for t in ('runeforged', 'demigods', 'not_for_sale'):
                if t in tags:
                    special.append('tag ' + t)
            if p and 'hidden' in p['tags']:
                special.append('hidden in PoB pin')
            m = re.search(SPECIAL_ID, short)
            if m:
                special.append('id names ' + m[0])
            if not re.fullmatch(CORE[cls], short):
                doubt.append('id outside the core series')
            if cls in JEWELLERY and not all(i.startswith(cls + 'Implicit') for i in r.get('implicits', [])):
                doubt.append('implicit id outside the %sImplicit series' % cls)
            if cls in JEWELLERY and not r.get('implicits'):
                doubt.append('no implicit')
            if r.get('domain') != 'item':
                doubt.append('domain ' + str(r.get('domain')))
            if not d:
                doubt.append('not matched on the PoE2DB class list')
            if diffs:
                doubt.append('sources disagree')
            if not p:
                doubt.append('not in data/bases.json')
            slot = slot_of(cls, tags)
            if slot is None:
                doubt.append('no attribute tag, slot unknown')
            status = 'special' if special else 'unverified' if doubt else 'ordinary'

            notes = []
            if names[r['name']] > 1:
                notes.append('%d ids share this name; the name alone does not identify the base' % names[r['name']])
            if special and status == 'special' and all(s.startswith('id names') for s in special):
                notes.append('special by id wording only; how it is obtained is not verified')
            if slot and slot not in mod_slots:
                notes.append('no ordinary modifier table ingested for slot ' + slot)

            rows.append(dict(
                base_id=bid, name=r['name'], item_class=cls, slot=slot, slot_has_mods=bool(slot and slot in mod_slots),
                drop_level=r['drop_level'], status=status, status_reasons=special or doubt,
                req=req, req_source=req_source, defences=dfn, implicit_ids=r.get('implicits', []), implicit_text=d['implicits'] if d else None,
                tags=tags, release_state=r.get('release_state'), ids_sharing_name=names[r['name']],
                db_listed=bool(d), db_match_by='list position and name' if d and aligned else 'unique name' if d else None,
                db_differences=diffs, in_bases_json=bool(p), pin_hidden=bool(p and 'hidden' in p['tags']), pin_differences=pin_diffs,
                uncertainty=notes, source=[REPOE + 'base_items.min.json', url]))

    out = dict(
        patch=PATCH,
        built_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        sources=sources + [dict(id='pin', role='comparison only', path='data/bases.json',
                                sha256=hashlib.sha256(Path('data/bases.json').read_bytes()).hexdigest())],
        notes=[
            'drop_level is the DropLevel field of the game export as read by RePoE. It is one source for these classes: '
            'the PoE2DB class lists print the level requirement, not DropLevel. It is not an item level and is not derived from req.level.',
            'req.level is the base level requirement. Do not use it as an item level. For rings, amulets and belts the export has no '
            'requirement block, so req is the one printed by PoE2DB (req_source).',
            'status ordinary: released, domain item, id in the core series, no runeforged/demigods/not_for_sale tag, not hidden in the PoB pin, '
            'matched row by row on the PoE2DB class list with the same requirements and defences, jewellery implicit in the class series. '
            'It does not prove where or how often the base drops.',
            'status special: positive evidence of a non-ordinary origin (see status_reasons). status unverified: no such evidence, but a check for ordinary failed.',
            'slot uses the game_data.slot names. Armour slots come from the attribute tag. slot_has_mods is false where no ordinary modifier table is ingested.',
            'RePoE export version %s is the game-file version read for patch %s.' % (version, PATCH),
        ],
        problems=problems,
        counts={'%s|%s' % k: v for k, v in sorted(Counter((r['slot'] or r['item_class'] + ' (no slot)', r['status']) for r in rows).items())},
        rows=rows)
    Path('data/equipment-bases.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf8')
    print(len(rows), 'rows', dict(Counter(r['status'] for r in rows)))
    for p in problems:
        print('PROBLEM', p)
    for r in rows:
        if r['db_differences'] or r['pin_differences']:
            print(r['status'], r['name'], r['base_id'].rsplit('/', 1)[1], r['db_differences'], r['pin_differences'])


if __name__ == '__main__':
    main()
