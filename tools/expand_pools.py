"""Build the modifier tables and base map for item classes that data/mods.csv does not cover.

Reads   data/mods.csv, data/patch-index.json, data/equipment-bases.json (never written).
Fetches public pages only: the GGG patch-notes feed (the gate), the PoE2DB modifier index and
        one PoE2DB page per class, and three RePoE PoE2 exports. Pages are cached outside the project.
Writes  data/expanded-mods.csv   same columns as data/mods.csv, new slots only
        data/expanded-pools.json patch, gate, sources, slots, pool variants, unsupported classes, bases
        ExpandedPools.md         the coverage report, generated from the same run

The gate: nothing is written unless the newest post of the live patch-notes feed is the newest post
pinned in data/patch-index.json, with the same text hash, and its title names the patch below.

Run from the project root:  python tools/expand_pools.py [--cache DIR] [--offline]
Check the written files:    python tools/expand_pools.py --check
"""
import argparse, csv, hashlib, html, io, json, re, sys, tempfile, time, urllib.error, urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PATCH = '1.0.0b'
SITE = 'https://poe2db.tw/us/'
REPOE = 'https://repoe-fork.github.io/poe2/'
FEED = 'https://pathofexile2.com/internal-api/community/posts?limit=20&offset=0&sort=new&tags%5B%5D=patch-notes'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
HEADER = ['class', 'pool', 'side', 'group', 'level', 'db_raw_field_not_odds', 'name', 'effect', 'tags', 'source']
NOT_POOLS = ('ids', 'baseitem', 'config', 'gen', 'opt')
CONTROL = 'Bows'

# (PoE2DB class page = slot, RePoE item_class, kind). The listed order is the ingest priority.
CLASS_PAGES = [
    ('Wands', 'Wand', 'weapon'), ('Staves', 'Staff', 'weapon'), ('Crossbows', 'Crossbow', 'weapon'),
    ('Sceptres', 'Sceptre', 'weapon'), ('Foci', 'Focus', 'focus'), ('Talismans', 'Talisman', 'weapon'),
    ('Spears', 'Spear', 'weapon'), ('Quarterstaves', 'Warstaff', 'weapon'),
    ('One_Hand_Maces', 'One Hand Mace', 'weapon'), ('Two_Hand_Maces', 'Two Hand Mace', 'weapon'),
    ('One_Hand_Swords', 'One Hand Sword', 'weapon'), ('Two_Hand_Swords', 'Two Hand Sword', 'weapon'),
    ('One_Hand_Axes', 'One Hand Axe', 'weapon'), ('Two_Hand_Axes', 'Two Hand Axe', 'weapon'),
    ('Claws', 'Claw', 'weapon'), ('Daggers', 'Dagger', 'weapon'), ('Flails', 'Flail', 'weapon'),
    ('Traps', 'TrapTool', 'weapon'),
    ('Tower_Shields', 'TowerShield', 'shield'), ('Targes', 'Targe', 'shield'),
    ('Bucklers', 'Buckler', 'shield'), ('Crest_Shields', 'CrestShield', 'shield'),
]
# Armour slots come from data/equipment-bases.json, which already audits every armour base.
ARMOUR_PAGES = [(stem + '_' + attr, cls) for stem, cls, attrs in (
    ('Body_Armours', 'Body Armour', ('str', 'str_dex', 'str_int', 'str_dex_int')),
    ('Helmets', 'Helmet', ('str', 'str_dex', 'str_int')),
    ('Gloves', 'Gloves', ('str', 'str_dex', 'str_int')),
    ('Boots', 'Boots', ('str', 'str_dex', 'str_int'))) for attr in attrs]
# Pages that name one base. PoE2DB prints the metadata id of that base on the page.
SINGLE_PAGES = [(p, 'Jewel', 'jewel') for p in ('Time-Lost_Ruby', 'Time-Lost_Emerald', 'Time-Lost_Sapphire', 'Time-Lost_Diamond')] + \
    [(p + '_Relic', 'Relic', 'relic') for p in ('Urn', 'Amphora', 'Vase', 'Seal', 'Coffer', 'Tapestry', 'Incense')] + \
    [(p + '_Tablet', 'TowerAugmentation', 'tablet') for p in ('Breach', 'Expedition', 'Delirium', 'Ritual', 'Irradiated', 'Overseer', 'Abyss', 'Temple')]
# Pages that name no base. A base is mapped only when its exported pool equals the page table.
POOL_PAGES = [('Waystones_low_tier', 'Map', 'waystone'), ('Waystones_mid_tier', 'Map', 'waystone'),
              ('Waystones_top_tier', 'Map', 'waystone'), ('Inscribed_Ultimatum', 'UltimatumKey', 'ultimatum')]
# Slots that data/equipment-bases.json names but PoE2DB has no page for. Fetched once to record the answer.
PROBE_PAGES = ['Gloves_str_dex_int', 'Boots_str_dex_int', 'Helmets_str_dex_int']
EQUIPMENT = ('weapon', 'focus', 'shield', 'armour', 'jewel')

# Core id series per RePoE item_class. Anything outside is not called ordinary.
STEM = {'Wand': 'FourWand', 'Staff': 'FourStaff', 'Crossbow': 'FourCrossbow', 'Sceptre': 'FourSceptre', 'Focus': 'FourFocus',
        'Talisman': 'Talisman', 'Spear': 'FourSpear', 'Warstaff': 'FourQuarterstaff', 'One Hand Mace': 'FourOneHandMace',
        'Two Hand Mace': 'FourTwoHandMace', 'One Hand Sword': 'FourOneHandSword', 'Two Hand Sword': 'FourTwoHandSword',
        'One Hand Axe': 'FourOneHandAxe', 'Two Hand Axe': 'FourTwoHandAxe', 'Claw': 'FourClaw', 'Dagger': 'FourDagger',
        'Flail': 'FourFlail', 'TrapTool': 'FourTrap', 'TowerShield': 'FourShieldStr', 'Targe': 'FourShieldStrDex',
        'Buckler': 'FourShieldDex', 'CrestShield': 'FourShieldStrInt'}
CORE = {k: v + r'\d+[a-d]?(Cruel|Endgame)?' for k, v in STEM.items()}
CORE.update({'Jewel': r'Jewel(Radius)?(Str|Dex|Int|Diamond)', 'Relic': r'SanctumRelic\dx\d', 'TowerAugmentation': r'[A-Za-z]+Augment',
             'Map': r'MapKeyTier\d+', 'UltimatumKey': r'\w+'})
SPECIAL_ID = r'Unique|Demigod|Wreath|Ascendancy|Verisium|Lake|Delirium|Breach|Gamble'
SPECIAL_TAGS = ('runeforged', 'demigods', 'not_for_sale')


class Fetch:
    def __init__(self, cache, offline):
        self.cache, self.offline, self.last = cache, offline, 0.0

    def get(self, url, name, live=False, missing_ok=False):
        """Return (bytes or None, sha256, fetched_utc). live=True always refetches unless offline."""
        f = self.cache / name
        gone = self.cache / (name + '.404')
        if missing_ok and gone.exists() and not live:
            return None, None, stamp(gone)
        if not f.exists() or (live and not self.offline):
            if self.offline:
                raise SystemExit('not cached: ' + name)
            wait = 1.5 - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            for attempt in (1, 2, 3):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=90) as r:
                        body = r.read()
                    break
                except urllib.error.HTTPError as e:
                    self.last = time.time()
                    if missing_ok and e.code == 404:
                        gone.write_text('404', encoding='utf8')
                        return None, None, stamp(gone)
                    raise SystemExit('%s: HTTP %s' % (url, e.code))
                except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                    if attempt == 3:
                        raise SystemExit('%s: %s' % (url, e))
                    time.sleep(5 * attempt)
            f.write_bytes(body)   # written only after a complete read, so the cache never holds half a page
            self.last = time.time()
        raw = f.read_bytes()
        return raw, hashlib.sha256(raw).hexdigest(), stamp(f)


def stamp(f):
    return datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def clean(s):
    """Same cleaning as tools/pools.py, so rows line up with data/mods.csv."""
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', '', str(s).replace('<br>', ' '))).split())


def text(x):
    """Same cleaning as tools/equipment_bases.py, used for base names, requirements and implicits."""
    x = re.sub(r'<br ?/?>', ' ', x)
    x = re.sub(r'<[^>]+>', '', x)
    x = html.unescape(x).replace('—', '-').replace('–', '-').replace('�', '-')
    return re.sub(r'\s+', ' ', x).strip()


def export_text(t, dash='—'):
    """RePoE stat text in PoE2DB wording: [Key|Shown] -> Shown, ranges with the same dash."""
    t = re.sub(r'\[[^\]|]*\|([^\]]*)\]', r'\1', t)
    t = re.sub(r'\[([^\]]*)\]', r'\1', t)
    t = re.sub(r'(?<=\d)-(?=\d)', dash, t)
    # The export writes "reduced" ranges high to low. PoE2DB prints every range low to high.
    t = re.sub(r'\((\d+(?:\.\d+)?)%s(\d+(?:\.\d+)?)\)' % dash,
               lambda m: m[0] if float(m[1]) <= float(m[2]) else '(%s%s%s)' % (m[2], dash, m[1]), t)
    return ' '.join(t.split())


def flatten(d):
    """Same text flattening as tools/check_patch.py, so hashes compare with data/patch-index.json."""
    return d.get('text', '') + ''.join(flatten(x) for x in d.get('content', [])) + ('\n' if d.get('type') in ['paragraph', 'heading'] else '')


def patch_gate(net):
    raw, sha, when = net.get(FEED, 'patch_feed.json', live=True)
    posts = json.loads(raw)['data']
    pin = json.loads(Path('data/patch-index.json').read_text(encoding='utf8'))['posts']
    pinned = {p['id']: p for p in pin}
    newest = posts[0]
    newest_sha = hashlib.sha256(flatten(newest['content']).encode()).hexdigest()
    unknown = [dict(id=p['id'], title=p['title']) for p in posts if p['id'] not in pinned]
    reasons = []
    if newest['id'] != pin[0]['id']:
        reasons.append('newest live post %s "%s" is not the newest pinned post %s' % (newest['id'], newest['title'], pin[0]['id']))
    if unknown:
        reasons.append('live posts missing from data/patch-index.json: %s' % unknown)
    if PATCH not in newest['title']:
        reasons.append('newest live post title does not name %s' % PATCH)
    if newest['id'] in pinned and pinned[newest['id']]['sha256'] != newest_sha:
        reasons.append('text of post %s changed since it was pinned' % newest['id'])
    return dict(feed=FEED, checked_utc=when, live=not net.offline, posts_in_feed=len(posts), newest_id=newest['id'],
                newest_title=newest['title'], newest_published=newest.get('createTime'), newest_text_sha256=newest_sha,
                pinned_newest_id=pin[0]['id'], text_matches_pin=pinned.get(newest['id'], {}).get('sha256') == newest_sha,
                passed=not reasons, reasons=reasons)


def modsview(page):
    if 'new ModsView(' not in page:
        return None
    return json.JSONDecoder().raw_decode(page.split('new ModsView(')[1])[0]


def table_rows(slot, url, d):
    """Rows exactly as tools/pools.py writes them, and the row count per pool."""
    rows, counts = [], {}
    for k, pool in d.items():
        if not pool or k in NOT_POOLS:
            continue
        counts[k] = len(pool)
        for m in pool:
            side = {'1': 'P', '2': 'S'}.get(str(m.get('ModGenerationTypeID')), 'other')
            rows.append([slot, k, side, '/'.join(m.get('ModFamilyList', [])), m.get('Level', ''), m.get('DropChance', ''),
                         clean(m.get('Name', '')), clean(m.get('str', m.get('Code', ''))), ' '.join(m.get('fossil_no', [])),
                         url + '#ModifiersCalc'])
    return rows, counts


def row_key(r):
    return (r[2], r[3], int(r[4]), r[6])


def parse_list(page, pane):
    """The item list of a PoE2DB class page, in page order: name, level requirement, implicits."""
    a = page.find('id="%s"' % pane)
    if a < 0:
        return None
    b = page.find('class="tab-pane', a + 60)
    out = []
    for col in page[a:b if b > 0 else len(page)].split('<div class="col">')[1:]:
        nm = re.search(r'href="([^"]+)">([^<]+)</a>', col)
        rec = dict(name=html.unescape(nm[2]), level=None)
        m = re.search(r'<div class="requirements">(.*?)</div>', col, re.S)
        if m:
            lv = re.search(r'Level (\d+)', text(m[1]))
            if lv:
                rec['level'] = int(lv[1])
        rec['implicits'] = [text(i) for i in re.findall(r'<div class="implicitMod">(.*?)</div>', col, re.S) if text(i)]
        out.append(rec)
    return out


def dump(doc):
    """JSON with one record per line for the long arrays, so the file stays small and diffs stay readable."""
    one = lambda v: json.dumps(v, ensure_ascii=False, separators=(',', ':'))
    out = ['{']
    keys = list(doc)
    for n, k in enumerate(keys):
        v, end = doc[k], '' if n == len(keys) - 1 else ','
        if isinstance(v, list) and v and isinstance(v[0], (dict, str)):
            out.append(' %s: [' % json.dumps(k))
            out += ['  %s%s' % (one(x), '' if i == len(v) - 1 else ',') for i, x in enumerate(v)]
            out.append(' ]' + end)
        elif isinstance(v, dict) and v and all(isinstance(x, dict) for x in v.values()):
            out.append(' %s: {' % json.dumps(k))
            items = list(v.items())
            out += ['  %s: %s%s' % (json.dumps(a, ensure_ascii=False), one(b), '' if i == len(items) - 1 else ',') for i, (a, b) in enumerate(items)]
            out.append(' }' + end)
        else:
            out.append(' %s: %s%s' % (json.dumps(k), one(v), end))
    out.append('}')
    return '\n'.join(out) + '\n'


def check():
    """Offline checks on the written files. Run after a build: python tools/expand_pools.py --check"""
    doc = json.loads(Path('data/expanded-pools.json').read_text(encoding='utf8'))
    with open('data/expanded-mods.csv', encoding='utf8', newline='') as f:
        rows = list(csv.reader(f))
    with open('data/mods.csv', encoding='utf-8-sig', newline='') as f:
        old = {r[0] for r in list(csv.reader(f))[1:]}
    assert rows[0] == HEADER and all(len(r) == len(HEADER) for r in rows)
    rows = rows[1:]
    slots = {s['slot']: s for s in doc['slots']}
    assert doc['patch'] == PATCH and doc['patch_gate']['passed'] and doc['control']['identical'] and not doc['problems']
    assert {r[0] for r in rows} == set(slots) and not (set(slots) & old)
    normal = {}
    for r in rows:
        assert r[1] and r[2] in ('P', 'S', 'other') and r[9].startswith((SITE, REPOE)), r
        if r[1] == 'normal':
            assert r[2] in ('P', 'S') and int(r[4]) >= 1 and r[6], r
            normal.setdefault(r[0], set()).add(row_key(r))
        if r[9].startswith(REPOE):
            assert r[1] == 'normal' and r[5] == '' and r[9].split('#')[1], r
    for name, s in slots.items():
        got = Counter(r[1] for r in rows if r[0] == name and r[9].startswith(SITE))
        assert got == Counter(s['counts']) and s['normal_rows']['poe2db'] == got['normal'], name
        assert s['normal_rows']['export_only'] == sum(1 for r in rows if r[0] == name and r[9].startswith(REPOE)), name
        assert len(normal[name]) == s['normal_rows']['poe2db'] + s['normal_rows']['export_only'], name
    ids = [b['base_id'] for b in doc['bases']]
    assert len(set(ids)) == len(ids)
    for b in doc['bases']:
        assert b['slot'] in slots and b['status'] in ('ordinary', 'special', 'unverified'), b
        assert isinstance(b['drop_level'], int) and b['drop_level'] >= 1 and isinstance(b['implicit_text'], list), b
        assert (b['status'] == 'ordinary') != bool(b.get('status_reasons')), b
        if 'variant' in b:
            assert doc['pool_variants'][b['variant']]['slot'] == b['slot'], b
    for name, v in doc['pool_variants'].items():
        assert v['excluded'] and all(tuple(k) in normal[v['slot']] for k in v['excluded']), name
        assert v['bases'] == sum(1 for b in doc['bases'] if b.get('variant') == name) and v['excluded_rows'] == len(v['excluded']), name
    t = doc['totals']
    assert t['rows'] == len(rows) and t['bases'] == len(ids) and t['slots'] == len(slots)
    by = {b['base_id'].rsplit('/', 1)[1]: b for b in doc['bases']}
    assert by['FourWand3']['slot'] == 'Wands' and by['FourWand3']['status'] == 'ordinary' and 'variant' not in by['FourWand3']
    assert by['FourWand1']['variant'].startswith('Wands#') and by['FourBodyStr5']['slot'] == 'Body_Armours_str'
    assert by['FourShieldStr1']['slot'] == 'Tower_Shields' and by['JewelRadiusStr']['slot'] == 'Time-Lost_Ruby'
    print('ok', len(slots), 'slots', len(rows), 'rows', len(ids), 'bases', len(doc['pool_variants']), 'variants')


def main():
    if '--check' in sys.argv:
        return check()
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=str(Path(tempfile.gettempdir()) / 'expand-pools-cache'))
    ap.add_argument('--offline', action='store_true', help='reuse cached pages; the gate is then not a live check')
    ap.add_argument('--show-text', action='store_true', help='print rows where export text and PoE2DB text differ')
    a = ap.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    net = Fetch(cache, a.offline)

    gate = patch_gate(net)
    if not gate['passed']:
        print('PATCH GATE FAILED. Nothing written.')
        for r in gate['reasons']:
            print(' -', r)
        sys.exit(3)
    print('patch gate passed: newest post %s "%s"' % (gate['newest_id'], gate['newest_title']))

    with open('data/mods.csv', encoding='utf-8-sig', newline='') as f:
        old_rows = list(csv.reader(f))[1:]
    existing = sorted({r[0] for r in old_rows})
    eq_bytes = Path('data/equipment-bases.json').read_bytes()
    eq_doc = json.loads(eq_bytes)
    sources = [dict(id='patch-feed', role='gate: newest patch-notes post', url=FEED, sha256=None, fetched_utc=gate['checked_utc'])]

    # --- game export -------------------------------------------------------
    idx, _, _ = net.get(REPOE, 'repoe_index.html')
    version = (re.search(r'RePoE - PoE2 version ([\w.]+)', idx.decode('utf8')) or [None, 'unknown'])[1]
    export = {}
    for name, role in (('base_items', 'metadata id, item class, drop_level, release_state, tags, level requirement, implicit ids'),
                       ('mods', 'modifier name, group, level, text and tags'),
                       ('mods_by_base', 'which modifiers each base can roll, by tag group')):
        raw, sha, when = net.get(REPOE + name + '.min.json', name + '.min.json')
        export[name] = json.loads(raw)
        sources.append(dict(id='repoe:' + name, role=role, url=REPOE + name + '.min.json', version=version, sha256=sha, fetched_utc=when))
    bases, mods = export['base_items'], export['mods']
    side_of = {'prefix': 'P', 'suffix': 'S'}
    pool_of, group_of = {}, {}   # base id -> {row key: mod id}, base id -> (export class, tag group)
    collisions = set()
    for cls_key, groups in export['mods_by_base'].items():
        for tags, g in groups.items():
            pool = {}
            for gen, side in side_of.items():
                for fam in g['mods'].get(gen, {}).values():
                    for mid, lv in fam.items():
                        # PoE2DB prints the modifier id where the game gives a modifier no name.
                        k = (side, '/'.join(mods[mid]['groups']), lv, mods[mid]['name'] or mid)
                        if pool.get(k, mid) != mid:
                            collisions.add((cls_key,) + k)
                        pool[k] = mid
            for b in g['bases']:
                pool_of[b], group_of[b] = pool, (cls_key, tags)

    # Desecrated modifiers have their own domain in the export. First matching tag decides, as for every modifier.
    desecrated = [((side_of[m['generation_type']], '/'.join(m['groups']), m['required_level']), m)
                  for m in mods.values() if m['domain'] == 'desecrated' and m['generation_type'] in side_of]

    def rolls(m, tags):
        for w in m['spawn_weights']:
            if w['tag'] in tags:
                return w['weight'] > 0
        return False

    # --- PoE2DB modifier index and the control table ------------------------
    raw, sha, when = net.get(SITE + 'Modifiers', 'Modifiers.html')
    sources.append(dict(id='poe2db:Modifiers', role='index of class pages with a modifier table', url=SITE + 'Modifiers', sha256=sha, fetched_utc=when))
    index_pages = list(dict.fromkeys(re.findall(r'href="(?:/us/)?([^"/#]+)#ModifiersCalc"', raw.decode('utf8'))))
    index_pages += [p for p in dict.fromkeys(re.findall(r'href="/us/(Waystones_\w+_tier)"', raw.decode('utf8'))) if p not in index_pages]

    raw, sha, when = net.get(SITE + CONTROL, CONTROL + '.html')
    now, _ = table_rows(CONTROL, SITE + CONTROL, modsview(raw.decode('utf8')))
    then = [r for r in old_rows if r[0] == CONTROL]
    control = dict(slot=CONTROL, url=SITE + CONTROL, sha256=sha, fetched_utc=when, rows_in_mods_csv=len(then), rows_now=len(now),
                   identical=[[str(x) for x in r] for r in now] == then,
                   meaning='the parser here reproduces the data/mods.csv rows of this slot from the live page, field for field')
    if not control['identical']:
        print('CONTROL FAILED: %s differs from data/mods.csv (%d rows then, %d now). Nothing written.' % (CONTROL, len(then), len(now)))
        sys.exit(4)

    # --- plan: which bases belong to which page ------------------------------
    by_class = {}
    for bid, r in bases.items():
        by_class.setdefault(r.get('item_class'), []).append(bid)
    plan = [(p, c, k, None) for p, c, k in CLASS_PAGES]
    armour_rows = {}
    for r in eq_doc['rows']:
        armour_rows.setdefault(r['slot'], []).append(r)
    plan += [(p, c, 'armour', None) for p, c in ARMOUR_PAGES] + [(p, c, k, None) for p, c, k in SINGLE_PAGES + POOL_PAGES]
    todo = [p for p in plan if p[0] not in existing]
    skipped = [p[0] for p in plan if p[0] in existing]

    # Pages that name no base: a base is mapped only to a page whose table equals its exported pool.
    # The nearest table and its distance are kept for the report when no table is equal.
    closest, distance, nearest = {}, {}, {}
    tables = {}
    for slot, cls, kind in POOL_PAGES:
        raw, _, _ = net.get(SITE + slot, slot + '.html')
        d = modsview(raw.decode('utf8')) or {}
        tables[slot] = (cls, {row_key(r) for r in table_rows(slot, SITE + slot, d)[0] if r[1] == 'normal'})
    kind_of = {c: k for _, c, k in POOL_PAGES}
    for cls in kind_of:
        for b in by_class.get(cls, []):
            if b not in pool_of:
                continue
            ranked = sorted((len(keys ^ set(pool_of[b])), slot) for slot, (c, keys) in tables.items() if c == cls)
            if ranked and ranked[0][0] == 0:
                closest[b] = ranked[0][1]
            elif ranked:
                nearest.setdefault(kind_of[cls], []).append((bases[b]['name'], ranked[0][1], ranked[0][0]))

    out_rows, slots, base_out, variants, problems = [], [], [], {}, []
    variant_ids = {}
    text_check, text_samples = Counter(), []
    claimed = set()   # bases given a slot here

    for slot, cls, kind, _ in todo:
        url = SITE + slot
        raw, sha, when = net.get(url, slot + '.html')
        page = raw.decode('utf8')
        d = modsview(page)
        if not d or not d.get('normal'):
            problems.append('%s: no modifier table on the page; slot not ingested' % slot)
            continue
        rows, counts = table_rows(slot, url, d)
        normal = [r for r in rows if r[1] == 'normal']
        db_keys = Counter(row_key(r) for r in normal)
        if max(db_keys.values()) > 1:
            problems.append('%s: %d ordinary rows share side, group, level and name with another row' % (slot, sum(v - 1 for v in db_keys.values())))
        info = d.get('baseitem') if isinstance(d.get('baseitem'), dict) else {}

        # Candidate bases of this page: [base id, PoE2DB list entry or None, carried status record or None]
        cand, listing, aligned = [], None, None
        if kind == 'armour':
            cand = [(r['base_id'], None, r) for r in armour_rows.get(slot, [])]
        elif (slot, cls, kind) in SINGLE_PAGES:
            bid = info.get('ItemType')
            if bid in bases and bases[bid]['name'] == info.get('Code'):
                cand = [(bid, None, None)]
            else:
                problems.append('%s: page names base %r, not found under that name in the export' % (slot, bid))
        elif (slot, cls, kind) in POOL_PAGES:
            cand = [(b, None, None) for b in by_class.get(cls, []) if closest.get(b) == slot]
        else:
            ids = by_class.get(cls, [])
            listing = parse_list(page, slot.replace('_', '') + 'Item')
            if listing is None:
                problems.append('%s: PoE2DB layout changed, no item list pane' % slot)
                listing = []
            # PoE2DB lists a class in game-file order, the order of the export. Walk both in step; export bases
            # the list leaves out are skipped. The walk counts only when it uses up the whole list.
            walk, n = {}, 0
            for bid in ids:
                if n < len(listing) and listing[n]['name'] == bases[bid]['name']:
                    walk[bid], n = listing[n], n + 1
            if n == len(listing):
                aligned = 'in order, all %d export bases listed' % len(ids) if len(walk) == len(ids) else \
                    'in order, %d of %d export bases listed' % (len(walk), len(ids))
            else:
                aligned = 'by unique name only'
                problems.append('%s: PoE2DB list (%d) does not line up with the export (%d); matched by unique name only' % (slot, len(listing), len(ids)))
                by_name, names = {}, Counter(bases[k]['name'] for k in ids)
                for e in listing:
                    by_name.setdefault(e['name'], []).append(e)
                walk = {k: by_name[bases[k]['name']][0] for k in ids if len(by_name.get(bases[k]['name'], [])) == 1 and names[bases[k]['name']] == 1}
            cand = [(bid, walk.get(bid) or False, None) for bid in ids]

        # Rows the export gives a base of this page that the PoE2DB table lacks.
        union = {}
        for bid, _, _ in cand:
            union.update(pool_of.get(bid, {}))
        extra = [k for k in union if k not in db_keys]
        extra_rows = [[slot, 'normal', k[0], k[1], k[2], '', k[3], export_text(mods[union[k]].get('text') or ''),
                       ' '.join(mods[union[k]]['implicit_tags']), REPOE + 'mods.min.json#' + union[k]] for k in extra]
        for r in normal:   # how well export text converts to PoE2DB wording, on rows both sources have
            mid = union.get(row_key(r))
            if mid:
                text_check['compared'] += 1
                same = export_text(mods[mid].get('text') or '') == r[7]
                text_check['effect_equal'] += same
                if not same and len(text_samples) < 400:
                    text_samples.append((slot, mid, r[7], export_text(mods[mid].get('text') or '')))
                text_check['tags_equal'] += ' '.join(mods[mid]['implicit_tags']) == r[8]
        slot_keys = set(db_keys) | set(extra)
        out_rows += rows + extra_rows

        tally, narrowed, unchecked, status_of = Counter(), 0, 0, {}
        for bid, entry, carried in cand:
            r = bases[bid]
            short = bid.rsplit('/', 1)[1]
            tags = r.get('tags', [])
            level = (r.get('requirements') or {}).get('level')
            special, doubt = [], []
            if carried:
                status, reasons = carried['status'], list(carried['status_reasons'])
                implicit, level = carried['implicit_text'] or [], carried['req'].get('level', level)
            else:
                if r.get('release_state') != 'released':
                    special.append('release_state ' + str(r.get('release_state')))
                special += ['tag ' + t for t in SPECIAL_TAGS if t in tags]
                m = re.search(SPECIAL_ID, short) if listing is not None else None
                if m:
                    special.append('id names ' + m[0])
                if not re.fullmatch(CORE[cls], short):
                    doubt.append('id outside the core series')
                if '[DNT]' in r['name'] or 'UNUSED' in r['name']:
                    doubt.append('name carries a do-not-translate marker: unfinished in the game files')
                if r.get('domain') not in ('item', 'misc', 'sanctum_relic', 'tablet', 'area', 'ultimatum_key'):
                    doubt.append('domain %s in the export; its pool is not confirmed' % r.get('domain'))
                if listing is not None:
                    if not entry:
                        doubt.append('not matched on the PoE2DB class list')
                    elif level is None and entry['level']:
                        level = entry['level']
                        doubt.append('no requirement block in the export; level is the PoE2DB value')
                    elif ((entry['level'] or 1) > 1 or (level or 1) > 1) and entry['level'] != level:
                        doubt.append('level requirement export=%s db=%s' % (level, entry['level']))
                    implicit = entry['implicits'] if entry else []
                else:   # no item list on these pages: implicit text is the export text of the implicit ids
                    implicit = [export_text(mods[i]['text'], '-') for i in r.get('implicits', []) if mods.get(i, {}).get('text')]
                status, reasons = None, None
            if any(re.search(r'Can roll .*Modifiers', i) for i in implicit):
                doubt.append('implicit changes which modifiers the base rolls; the slot table is not its whole pool')
            # The pool check applies to every base, carried or not.
            if bid not in pool_of:
                unchecked += 1
                doubt.append('no modifier pool for this base in the export; slot table not checked')
                variant = None
            else:
                missing = sorted(slot_keys - set(pool_of[bid]))
                if not pool_of[bid]:
                    doubt.append('the export gives this base no ordinary modifiers')
                variant = None
                if missing:
                    narrowed += 1
                    sig = (slot, tuple(missing))
                    if sig not in variant_ids:
                        variant_ids[sig] = '%s#%d' % (slot, 1 + sum(1 for s in variant_ids if s[0] == slot))
                        variants[variant_ids[sig]] = dict(slot=slot, excluded_rows=len(missing), example_tags=group_of[bid][1], bases=0,
                                                         excluded=[list(k) for k in missing])
                    variant = variant_ids[sig]
                    variants[variant]['bases'] += 1
            if status is None:
                status, reasons = ('special', special + doubt) if special else ('unverified', doubt) if doubt else ('ordinary', [])
            elif doubt:   # carried from data/equipment-bases.json: a failed check here is added to it
                status, reasons = 'unverified' if status == 'ordinary' else status, reasons + [x for x in doubt if x not in reasons]
            status_of[bid] = status
            rec = dict(base_id=bid, name=r['name'], slot=slot, drop_level=r['drop_level'], level=level, implicit_text=implicit, status=status)
            if reasons:
                rec['status_reasons'] = reasons
            if variant:
                rec['variant'] = variant
            base_out.append(rec)
            claimed.add(bid)
            tally[status] += 1

        des_check = None
        if kind in EQUIPMENT and 'desecrated' in counts and cand:
            db_des = Counter((r[2], r[3], int(r[4])) for r in rows if r[1] == 'desecrated')
            # Compared against the ordinary bases of the slot, or against every base where none is ordinary.
            ref = [bid for bid, _, _ in cand if status_of[bid] == 'ordinary'] or [bid for bid, _, _ in cand]
            per_tags = {}
            for bid in ref:
                t = frozenset(bases[bid].get('tags', []))
                if t not in per_tags:
                    per_tags[t] = Counter(k for k, m in desecrated if rolls(m, t))
            all_des = Counter()
            for c in per_tags.values():
                all_des |= c
            des_check = dict(poe2db=sum(db_des.values()), export=sum(all_des.values()), bases_compared=len(ref),
                             poe2db_only=[list(k) for k in sorted((db_des - all_des).elements())],
                             export_only=[list(k) for k in sorted((all_des - db_des).elements())],
                             bases_rolling_fewer=sum(1 for bid in ref if per_tags[frozenset(bases[bid].get('tags', []))] != all_des))
        # How many bases roll exactly the PoE2DB table, and which PoE2DB rows no ordinary base rolls.
        checked = [bid for bid, _, _ in cand if bid in pool_of]
        equal = sum(1 for bid in checked if set(pool_of[bid]) == set(db_keys))
        ref = [bid for bid in checked if status_of[bid] == 'ordinary'] or checked
        ref_union = set().union(*(pool_of[bid] for bid in ref)) if ref else set()
        db_only = sum(1 for k in db_keys if k not in ref_union) if ref else None
        verdict = 'no base mapped to this table' if not cand else 'no base has a pool in the export' if not checked else \
            'every base rolls exactly the PoE2DB table' if equal == len(cand) else \
            '%d of %d bases roll exactly the PoE2DB table' % (equal, len(cand))
        slots.append(dict(slot=slot, kind=kind, equipment=kind in EQUIPMENT, item_class=cls, url=url, sha256=sha, fetched_utc=when,
                          counts=counts, normal_rows=dict(poe2db=len(normal), export_only=len(extra)),
                          export_only_groups=sorted({k[1] for k in extra}), poe2db_rows_no_ordinary_base_rolls=db_only,
                          bases_rolling_exactly_the_poe2db_table=equal, check=verdict, desecrated_check=des_check,
                          bases=dict(tally), bases_with_variant=narrowed, list_match=aligned))
        print('%-26s %-9s rows %4d (+%d export)  bases %s  %s' % (slot, kind, len(rows), len(extra), dict(tally), verdict), flush=True)

    # --- what is still not covered ------------------------------------------
    unsupported = []
    for p in PROBE_PAGES:
        raw, _, when = net.get(SITE + p, p + '.html', missing_ok=True)
        rows_ = armour_rows.get(p, [])
        if raw is None or not modsview(raw.decode('utf8')):
            unsupported.append(dict(what=p, bases=len(rows_), reason='PoE2DB has no modifier table at %s (%s, checked %s)' % (
                SITE + p, 'HTTP 404' if raw is None else 'page without table', when), examples=[r['name'] for r in rows_][:4]))
        else:
            problems.append('%s: PoE2DB now has this page; add it to ARMOUR_PAGES' % p)
    none_slot = armour_rows.get(None, [])
    if none_slot:
        unsupported.append(dict(what='armour with no attribute tag', bases=len(none_slot), reason='no slot can be named from the tags',
                                examples=[r['name'] for r in none_slot][:4]))
    for kind, rows_ in sorted(nearest.items()):
        unsupported.append(dict(what='%s bases to a slot' % kind, bases=len(rows_), examples=[r[0] for r in rows_][:4],
                                reason='the PoE2DB tables of this class are ingested, but none equals the exported pool of these bases '
                                       '(nearest tables differ by %d to %d rows), so no base is mapped to them' % (
                                           min(r[2] for r in rows_), max(r[2] for r in rows_))))
        claimed.update(b for c, k in kind_of.items() if k == kind for b in by_class.get(c, []))
    done = set(existing) | {s['slot'] for s in slots}
    for p in index_pages:
        if p not in done:
            unsupported.append(dict(what=p, bases=None, reason='listed on the PoE2DB modifier index, not ingested here', examples=[]))
    # Classes whose bases roll prefixes or suffixes in the export and are in neither file.
    old_class = {'Bows', 'Quivers', 'Rings', 'Amulets', 'Belts', 'Life Flasks', 'Mana Flasks', 'Charms'}
    old_bases = {r['base_id'] for r in eq_doc['rows'] if r['slot_has_mods']} | {
        b for b, r in bases.items() if r['item_class'] == 'Jewel' and re.fullmatch(r'Jewel(Str|Dex|Int|Diamond)', b.rsplit('/', 1)[1])}
    left = {}
    named = {r['base_id'] for rows_ in armour_rows.values() for r in rows_}
    for b, pool in pool_of.items():
        cls_key = group_of[b][0]
        if pool and b not in claimed and b not in old_bases and b not in named and cls_key not in old_class and b in bases:
            left.setdefault((cls_key, bases[b]['item_class'], bases[b]['domain']), []).append(bases[b]['name'])
    for (cls_key, item_class, domain), names in sorted(left.items()):
        unsupported.append(dict(what='%s (export class %s, domain %s)' % (cls_key or 'unnamed', item_class, domain), bases=len(names),
                                reason='in the game export with prefixes or suffixes; no table on the PoE2DB modifier index; '
                                       'not checked whether it can be found in %s' % PATCH,
                                examples=sorted(set(names))[:4]))

    # --- write ----------------------------------------------------------------
    used = {group_of[b][0] for b in claimed if b in group_of}
    collisions = sorted(c for c in collisions if c[0] in used)
    if collisions:
        problems.append('%d export modifiers share side, group, level and name within one class: %s' % (len(collisions), collisions[:3]))
    assert not ({r[0] for r in out_rows} & set(existing)), 'a slot of data/mods.csv was ingested again'
    assert len({b['base_id'] for b in base_out}) == len(base_out), 'a base was given two slots'
    buf = io.StringIO(newline='')
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(HEADER)
    w.writerows(out_rows)
    Path('data/expanded-mods.csv').write_bytes(buf.getvalue().encode('utf8'))

    sources += [dict(id='local:mods.csv', role='existing slots, never ingested again; control comparison', path='data/mods.csv',
                     sha256=hashlib.sha256(Path('data/mods.csv').read_bytes()).hexdigest()),
                dict(id='local:equipment-bases.json', role='armour base audit: status, level requirement and implicit text are carried over',
                     path='data/equipment-bases.json', sha256=hashlib.sha256(eq_bytes).hexdigest()),
                dict(id='local:patch-index.json', role='pinned patch posts for the gate', path='data/patch-index.json',
                     sha256=hashlib.sha256(Path('data/patch-index.json').read_bytes()).hexdigest())]
    n_export = sum(s['normal_rows']['export_only'] for s in slots)
    doc = dict(
        patch=PATCH,
        built_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        patch_gate=gate,
        export_version=version,
        sources=sources,
        notes=[
            'data/expanded-mods.csv has the columns of data/mods.csv. A slot is one PoE2DB class page. No slot of data/mods.csv is repeated.',
            'Rows whose source is a poe2db.tw link are the PoE2DB table as printed, every pool the page has. db_raw_field_not_odds is the PoE2DB DropChance field, not odds.',
            'Rows whose source is a repoe-fork link are ordinary modifiers that the game export gives a base of the slot and the PoE2DB table lacks. '
            'They are in pool normal with an empty db_raw_field_not_odds. Their effect text is the export text put in PoE2DB wording.',
            'A base rolls the normal rows of its slot minus the rows listed under its variant in pool_variants. A base without a variant rolls every normal row. '
            'excluded entries are [side, group, level, name]. Only the normal pool is checked base by base; the other pools are the class table as PoE2DB prints it.',
            'desecrated_check compares the desecrated table of an equipment slot with the desecrated modifiers the export lets its ordinary bases roll, on side, group and level. '
            'Rows are never added or removed on that account.',
            'drop_level is the DropLevel of the game export. level is the base level requirement. Neither is an item level.',
            'status ordinary: released, id in the core series of its class, no runeforged, demigods or not_for_sale tag, matched on the PoE2DB class list with the same level requirement, '
            'and a modifier pool in the export. It does not prove where or how often the base drops. special: positive evidence of another origin. unverified: a check for ordinary failed. '
            'Armour statuses are carried over from data/equipment-bases.json.',
            'implicit_text is the PoE2DB class list text. For jewels, relics, tablets, waystones and the Inscribed Ultimatum, which have no list, it is the export text of the implicit ids.',
            'equipment is false for relics, tablets, waystones and the Inscribed Ultimatum. Their rarity and affix limits are not checked here.',
            'RePoE export version %s is the game-file version read for patch %s.' % (version, PATCH),
        ],
        control=control,
        export_text_check=dict(text_check, meaning='ordinary rows found in both sources: how often the converted export text and tags equal the PoE2DB row'),
        totals=dict(slots=len(slots), slots_by_kind=dict(Counter(s['kind'] for s in slots)),
                    rows=len(out_rows), rows_poe2db=len(out_rows) - n_export, rows_export_only=n_export,
                    bases=len(base_out), bases_by_status=dict(Counter(b['status'] for b in base_out)),
                    bases_with_variant=sum(1 for b in base_out if 'variant' in b), pool_variants=len(variants),
                    slots_already_in_mods_csv=skipped),
        problems=problems,
        slots=slots,
        pool_variants=variants,
        unsupported=unsupported,
        bases=base_out)
    Path('data/expanded-pools.json').write_bytes(dump(doc).encode('utf8'))
    Path('ExpandedPools.md').write_bytes(report(doc).encode('utf8'))
    print('%d slots, %d rows (%d export only), %d bases %s, %d variants, %d unsupported, %d problems' % (
        len(slots), len(out_rows), n_export, len(base_out), doc['totals']['bases_by_status'], len(variants), len(unsupported), len(problems)))
    for p in problems:
        print('PROBLEM', p)
    if '--show-text' in sys.argv:
        for x in text_samples:
            print(x)


def report(doc):
    t, g, c = doc['totals'], doc['patch_gate'], doc['control']
    slots = doc['slots']
    kinds = [('weapon', 'Weapons'), ('focus', 'Foci'), ('shield', 'Shields'), ('armour', 'Strength and hybrid armour'), ('jewel', 'Time-Lost jewels'),
             ('relic', 'Relics'), ('tablet', 'Tablets'), ('waystone', 'Waystones'), ('ultimatum', 'Inscribed Ultimatum')]
    special = lambda s: sum(v for k, v in s['counts'].items() if k != 'normal')
    eq = sum(v for k, v in t['slots_by_kind'].items() if k in EQUIPMENT)
    tc = doc['export_text_check']
    L = ['# Expanded modifier pools', '',
         '**Patch %s · built %s · generated by [tools/expand_pools.py](tools/expand_pools.py). Do not edit by hand.**' % (doc['patch'], doc['built_utc']), '',
         'This adds the item classes that [data/mods.csv](data/mods.csv) does not have. [data/expanded-mods.csv](data/expanded-mods.csv) has the same columns. '
         '[data/expanded-pools.json](data/expanded-pools.json) maps each base id to its slot and records every check. '
         'It is reference data. It contains no recipe and no odds, and nothing was tested in the game.', '',
         '## Result', '',
         '- %d new slots: %d equipment slots (%s) and %d other item types (%s).' % (
             t['slots'], eq, ', '.join('%d %s' % (v, k) for k, v in t['slots_by_kind'].items() if k in EQUIPMENT),
             t['slots'] - eq, ', '.join('%d %s' % (v, k) for k, v in t['slots_by_kind'].items() if k not in EQUIPMENT)),
         '- %d rows. %d are PoE2DB tables as printed. %d come from the game export, where a PoE2DB table is not the pool of the real bases (see Findings).' % (
             t['rows'], t['rows_poe2db'], t['rows_export_only']),
         '- %d bases mapped to a slot: %s.' % (t['bases'], ', '.join('%d %s' % (v, k) for k, v in sorted(t['bases_by_status'].items()))),
         '- %d bases roll fewer ordinary modifiers than their slot table. Each points to one of %d exclusion lists in `pool_variants`.' % (t['bases_with_variant'], t['pool_variants']),
         '- Slots already in data/mods.csv and skipped: %s.' % (', '.join(t['slots_already_in_mods_csv']) or 'none'),
         '- Problems recorded by the run: %s.' % ('; '.join(doc['problems']) or 'none'), '',
         '## Gate and checks', '',
         '- Patch gate %s. At %s the newest post of the live patch-notes feed was [%d, “%s”](https://pathofexile2.com/community/post/%d). '
         'It is the newest post pinned in data/patch-index.json and its text hash is the same.' % (
             'passed' if g['passed'] else 'FAILED', g['checked_utc'], g['newest_id'], g['newest_title'], g['newest_id']),
         '- Control. The live [%s](%s) page parsed with this tool gives %d rows, %s the %d rows of data/mods.csv, field for field.' % (
             c['slot'], c['url'], c['rows_now'], 'identical to' if c['identical'] else 'DIFFERENT from', c['rows_in_mods_csv']),
         '- Cross-check. Each ordinary table is compared with the [RePoE](%s) game export %s, base by base, on side, group, level and name. '
         'The desecrated table of each equipment slot is compared the same way on side, group and level.' % (REPOE, doc['export_version']),
         '- Text. Where both sources have an ordinary row, the tags agree in %d of %d rows and the export text put in PoE2DB wording equals the PoE2DB text in %d. '
         'The rest differ in line order inside two-line rows, in singular and plural, and in the "Passive Skills in Radius also grant" wrapper of Time-Lost jewels.' % (
             tc.get('tags_equal', 0), tc.get('compared', 0), tc.get('effect_equal', 0)), '',
         '## Coverage', '',
         'Ordinary rows are the PoE2DB `normal` table. Export-only rows are added to pool `normal` with a RePoE source link. '
         'Other pools are the special pools of the page (essence, desecrated, corrupted, socketable and so on).', '']
    for kind, title in kinds:
        part = [s for s in slots if s['kind'] == kind]
        if not part:
            continue
        L += ['### ' + title, '', '| Slot | Ordinary rows | Export-only rows | Other pools | Bases ordinary / special / unverified | Bases with a variant | PoE2DB ordinary table against the export |',
              '| --- | ---: | ---: | --- | --- | ---: | --- |']
        for s in part:
            b = s['bases']
            L.append('| [%s](%s#ModifiersCalc) | %d | %d | %d rows in %d | %d / %d / %d | %d | %s |' % (
                s['slot'], s['url'], s['normal_rows']['poe2db'], s['normal_rows']['export_only'], special(s), len(s['counts']) - 1,
                b.get('ordinary', 0), b.get('special', 0), b.get('unverified', 0), s['bases_with_variant'], s['check']))
        L.append('')
    pools = Counter()
    for s in slots:
        for k, v in s['counts'].items():
            pools[k] += v
    L += ['PoE2DB rows by pool across the new slots: %s.' % ', '.join('%s %d' % kv for kv in pools.most_common()), '',
          '## Findings', '',
          'PoE2DB builds a class table from the tags of the class. A base can carry more tags than its class, and the first matching tag decides '
          'whether a modifier can roll. So a class table can be wrong for a base in both directions. The game export has the tags of every base.', '']
    inc = [s for s in slots if s['normal_rows']['export_only']]
    for s in inc:
        L.append('- **%s.** %s. %d ordinary rows of the export are missing from the PoE2DB table (groups %s) and are added. '
                 '%d PoE2DB rows are rolled by no ordinary base.' % (
                     s['slot'], s['check'][0].upper() + s['check'][1:], s['normal_rows']['export_only'], ', '.join(s['export_only_groups']),
                     s['poe2db_rows_no_ordinary_base_rolls'] or 0))
    for s in slots:
        if s['bases_with_variant'] and not s['normal_rows']['export_only']:
            L.append('- **%s.** %s. The table has no missing row. Bases that roll fewer rows than it: %d.' % (
                s['slot'], s['check'][0].upper() + s['check'][1:], s['bases_with_variant']))
    for s in slots:
        d = s.get('desecrated_check')
        if d and (d['poe2db_only'] or d['export_only'] or d['bases_rolling_fewer']):
            L.append('- **%s, desecrated.** PoE2DB prints %d rows. The %d ordinary bases roll %d in the export. PoE2DB only: %s. Export only: %s. Rows kept as printed.' % (
                s['slot'], d['poe2db'], d['bases_compared'], d['export'],
                ', '.join('%s %s %s' % tuple(k) for k in d['poe2db_only']) or 'none', ', '.join('%s %s %s' % tuple(k) for k in d['export_only']) or 'none'))
    ok = sum(1 for s in slots if s.get('desecrated_check') and not (s['desecrated_check']['poe2db_only'] or s['desecrated_check']['export_only']))
    n_des = sum(1 for s in slots if s.get('desecrated_check'))
    L += ['- The desecrated table equals the export in %d of %d equipment slots.' % (ok, n_des), '',
          '## How to use the files', '',
          '- A slot is one PoE2DB class page. `bases[].slot` names the slot of a base id. The ordinary pool of a base is every `normal` row of its slot, '
          'minus the rows in `pool_variants[bases[].variant].excluded` when the base has a variant. Entries are `[side, group, level, name]`.',
          '- Without the variants a slot table is a union. It then offers rows that some bases cannot roll.',
          '- Rows with a `repoe-fork.github.io` source have an empty `db_raw_field_not_odds`. No weight is known for them.',
          '- `slots[].equipment` is false for relics, tablets, waystones and the Inscribed Ultimatum. Their rarity and affix limits are not checked here.',
          '- `status` is about the base, as in data/equipment-bases.json. Only `ordinary` bases passed every check.', '',
          '## Not covered', '', '| What | Bases | Why |', '| --- | ---: | --- |']
    for u in doc['unsupported']:
        ex = ' Examples: %s.' % ', '.join(u['examples']) if u['examples'] else ''
        why = u['reason'].rstrip('.')
        L.append('| %s | %s | %s.%s |' % (u['what'], '' if u['bases'] is None else u['bases'], why[0].upper() + why[1:], ex))
    L += ['', '## Limits', ''] + ['- ' + n for n in doc['notes'][3:9]] + [
        '- The export says which modifiers a base can roll. It gives no weights. No row here is a probability.',
        '- An implicit can change the pool of a base, for example "Can roll Ring Modifiers". Such bases are marked unverified; their slot table is not their whole pool.',
        '- Nothing was tested in the game.', '',
        '## Run again', '', '```sh', 'python tools/expand_pools.py', 'python tools/expand_pools.py --check', '```', '',
        'The first command stops before writing when the newest patch-notes post is not the pinned one, or when the control slot no longer matches data/mods.csv. '
        'Refresh data/patch-index.json and data/mods.csv first, then run it again. The second command checks the written files without the network.', '']
    return '\n'.join(L)


if __name__ == '__main__':
    main()
