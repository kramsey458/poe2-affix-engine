"""Audit the pinned bow and quiver rows of data/bases.json against PoE2DB.

Reads   data/bases.json (never written).
Fetches public pages only: the PoE2DB Bows and Quivers class pages, one PoE2DB
        page per base name, and the RePoE PoE2 base export as a second reading
        of the game files. Pages are cached outside the project.
Writes  data/base-audit.csv, one row per metadata id.

Run from the project root:  python tools/audit_bases.py [--cache DIR] [--offline]
"""
import argparse, csv, hashlib, html, json, re, sys, tempfile, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

SITE = 'https://poe2db.tw/us/'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
CLASSES = {'Bow': 'Bows', 'Quiver': 'Quivers'}
REPOE = 'https://repoe-fork.github.io/poe2/'


def get(page, cache, offline, site=SITE):
    """Return (text, sha256, fetched_utc) of one public page, from cache when present."""
    f = cache / (urllib.parse.quote(page or 'index', safe='') + ('.html' if site == SITE else '.repoe'))
    if not f.exists():
        if offline:
            raise SystemExit('not cached: ' + page)
        req = urllib.request.Request(site + urllib.parse.quote(page), headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            f.write_bytes(r.read())
        time.sleep(1.5)
    raw = f.read_bytes()
    stamp = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return raw.decode('utf8'), hashlib.sha256(raw).hexdigest(), stamp


def text(x):
    x = re.sub(r'<[^>]+>', '', x)
    return re.sub(r'\s+', ' ', html.unescape(x)).replace('—', '-').strip()


def num(x):
    return float(x) if x is not None else None


def parse_popup(block):
    """Read the displayed item card: damage lines, crit, speed, requirements, implicits."""
    out = dict(damage={}, crit=None, aps=None, req={}, implicits=[], hidden={}, hidden_other=[])
    for p in re.findall(r'<div class="property">(.*?)</div>', block, re.S):
        p = text(p)
        m = re.match(r'(\w+) Damage: (\d+)-(\d+)$', p)
        if m:
            out['damage'][m[1]] = (float(m[2]), float(m[3]))
        m = re.match(r'Critical Hit Chance: ([\d.]+)%$', p)
        if m:
            out['crit'] = float(m[1])
        m = re.match(r'Attacks per Second: ([\d.]+)$', p)
        if m:
            out['aps'] = float(m[1])
    m = re.search(r'<div class="requirements">(.*?)</div>', block, re.S)
    if m:
        r = text(m[1])
        lv = re.search(r'Level (\d+)', r)
        if lv:
            out['req']['level'] = float(lv[1])
        for n, a in re.findall(r'(\d+) (Str|Dex|Int)', r):
            out['req'][a.lower()] = float(n)
    for i in re.findall(r'<div class="implicitMod">(.*?)</div>', block, re.S):
        for line in re.split(r'<br ?/?>', i):
            line = text(line)
            # PoE2DB prints hidden base implicits as raw stat names. They are part of the base damage.
            m = re.match(r'local weapon implicit hidden added (minimum|maximum) (\w+) damage \[(\d+)\]$', line)
            if m:
                out['hidden'][(m[2].capitalize(), m[1])] = float(m[3])
            elif line.startswith('local weapon implicit hidden'):
                out['hidden_other'].append(line)
            elif line:
                out['implicits'].append(line)
    for kind in sorted(set(k for k, _ in out['hidden'])):
        out['damage'][kind] = (out['hidden'].get((kind, 'minimum')), out['hidden'].get((kind, 'maximum')))
    return out


def parse_item_page(t):
    """Return one record per metadata id shown on a base page."""
    recs = []
    marks = [m.start() for m in re.finditer(r'<div class="name">DropLevel', t)]
    starts = [m.start() for m in re.finditer(r'<div class="newItemPopup NormalPopup', t)]
    prev = 0
    for k, d in enumerate(marks):
        end = marks[k + 1] if k + 1 < len(marks) else len(t)
        meta = t[d:end]
        cards = dict((text(a), text(b)) for a, b in re.findall(
            r'<div class="name">(.*?)</div>\s*<div class="value">(.*?)</div>', meta, re.S))
        mid = cards.get('Type', '')
        if not mid.startswith('Metadata/'):
            continue
        head = [s for s in starts if prev <= s < d]
        if not head:
            raise ValueError('no item card before ' + mid)
        block = t[head[0]:d]
        # The item card ends at its image. Recipe lists that follow repeat other variants.
        cut = block.find('<div class="itemboximage">')
        first = block if cut < 0 else block[:cut]
        rec = parse_popup(first)
        nm = re.search(r'<span class="lc">(.*?)</span>', block, re.S)
        rec.update(name=text(nm[1]) if nm else None, base_id=mid, drop_level=cards.get('DropLevel'),
                   basetype=cards.get('BaseType'), tags=cards.get('Tags', ''), flags=cards.get('Flags', ''),
                   rarities=cards.get('Mods.enable_rarity', ''),
                   recipes=sorted(set(text(x) for x in re.findall(r'(Runeforging:.*?)</div>', block, re.S))))
        # The implicit's own mod level can raise the requirement shown on a real item.
        lv = re.search(r'Req\. level\s*(\d+)\s*\(Effective: (\d+)\)', text(meta))
        rec['implicit_mod_level'], rec['implicit_effective_level'] = (lv[1], lv[2]) if lv else ('', '')
        recs.append(rec)
        prev = d
    return recs


def list_links(t, cls):
    """Names and hrefs in the 'Item' list of a class page, plus unique name -> base name."""
    a = t.find('id="%sItem"' % cls)
    b = t.find('class="tab-pane', a + 60)  # the pane's own class attribute follows its id
    part = t[a:b]
    items = []
    for href, name in re.findall(r'<a class="whiteitem[^"]*"[^>]*href="([^"]+)">([^<]+)</a>', part):
        items.append((html.unescape(name), href))
    uniques = defaultdict(list)
    for u, base in re.findall(r'<span class="uniqueName">(.*?)</span>\s*<span class="uniqueTypeLine">(.*?)</span>', t):
        if text(u) not in uniques[text(base)]:
            uniques[text(base)].append(text(u))
    return items, uniques


def norm_implicit(s):
    if not s:
        return []
    return [re.sub(r'\s+', ' ', x).strip().lower() for x in s.replace('\\n', '\n').split('\n')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=str(Path(tempfile.gettempdir()) / 'base-audit-cache'))
    ap.add_argument('--offline', action='store_true')
    a = ap.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)

    pin = json.loads(Path('data/bases.json').read_text(encoding='utf8'))
    pins = {r['base_id']: r for r in pin['rows'] if r['category'] in CLASSES}
    pin_names = Counter((r['category'], r['name']) for r in pins.values())

    db, listed, uniques, page_uniques = {}, set(), {}, defaultdict(list)
    for cat, cls in CLASSES.items():
        t, sha, stamp = get(cls, cache, a.offline)
        items, uq = list_links(t, cls)
        uniques[cat] = uq
        names = {n: h for n, h in items}
        listed |= {(cat, n) for n in names}
        for r in pins.values():
            if r['category'] == cat:
                names.setdefault(r['name'], r['name'].replace(' ', '_'))
        for name, href in sorted(names.items()):
            try:
                pt, psha, pstamp = get(href, cache, a.offline)
            except Exception as e:
                print('FETCH FAILED', name, e, file=sys.stderr)
                continue
            recs = [x for x in parse_item_page(pt) if ('/Quivers/' in x['base_id']) == (cat == 'Quiver')]
            # A base page also lists the uniques made on it. The class page list is shorter.
            for u, line in re.findall(r'<span class="uniqueName">(.*?)</span>\s*<span class="uniqueTypeLine">(.*?)</span>', pt):
                u, line = text(u), text(line)
                label = u if line == name else '%s (type line says %s)' % (u, line)
                if label not in page_uniques[(cat, name)]:
                    page_uniques[(cat, name)].append(label)
            for rec in recs:
                rec.update(category=cat, page=SITE + href, page_sha256=psha, fetched=pstamp, in_class_list=(cat, rec['name']) in listed)
                db[rec['base_id']] = rec
    db_names = Counter((r['category'], r['name']) for r in db.values())

    idx, _, _ = get('', cache, a.offline, REPOE)
    rp_version = (re.search(r'RePoE - PoE2 version ([\w.]+)', idx) or [None, 'unknown'])[1]
    rt, rp_sha, rp_stamp = get('base_items.min.json', cache, a.offline, REPOE)
    repoe = {k: v for k, v in json.loads(rt).items() if v.get('item_class') in CLASSES}

    fields = ['category', 'base_id', 'name', 'status', 'name_safe', 'ids_sharing_name', 'verdict', 'differences',
              'pin_req_level', 'db_req_level', 'db_drop_level', 'repoe_drop_level', 'db_implicit_mod_level', 'db_implicit_effective_level', 'derived_item_req_level', 'pin_level_error',
              'pin_req_str', 'db_req_str', 'pin_req_dex', 'db_req_dex', 'pin_req_int', 'db_req_int',
              'pin_phys', 'db_phys', 'pin_other_damage', 'db_other_damage', 'pin_crit', 'db_crit', 'pin_aps', 'db_aps', 'repoe_attack_time_ms', 'aps_from_ms',
              'pin_implicit', 'db_implicit', 'pin_tags_only', 'db_tags_only', 'db_in_class_list', 'pin_hidden',
              'uniques_on_base', 'runeforging_recipes', 'db_flags', 'db_page', 'db_page_sha256', 'db_fetched_utc', 'repoe_release_state', 'repoe_implicit_ids', 'repoe_version', 'repoe_sha256', 'repoe_fetched_utc', 'pin_source']
    rows = []
    def order(b):
        lv = repoe[b]['drop_level'] if b in repoe else int(db[b]['drop_level']) if b in db else pins[b]['requirements'].get('level', 0)
        return ('Quiver' in b, lv, b)
    for bid in sorted(set(pins) | set(db) | set(repoe), key=order):
        p, d, r = pins.get(bid), db.get(bid), repoe.get(bid)
        cat = (p or d or {}).get('category') or r['item_class']
        name = (p or d or r)['name']
        diffs = []
        row = dict(category=cat, base_id=bid, name=name)
        if p:
            w = p['weapon']
            row.update(pin_req_level=p['requirements'].get('level', ''), pin_req_str=p['requirements'].get('str', ''),
                       pin_req_dex=p['requirements'].get('dex', ''), pin_req_int=p['requirements'].get('int', ''),
                       pin_phys='%g-%g' % (w['PhysicalMin'], w['PhysicalMax']) if 'PhysicalMin' in w else '',
                       pin_other_damage='; '.join('%s %g-%g' % (k[:-3], w[k], w[k[:-3] + 'Max']) for k in sorted(w) if k.endswith('Min') and k != 'PhysicalMin'),
                       pin_crit=w.get('CritChanceBase', ''), pin_aps=w.get('AttackRateBase', ''),
                       pin_implicit=(p['implicit'] or '').replace('\\n', ' / '), pin_hidden='hidden' in p['tags'], pin_source=p['source'])
        if d:
            dm = d['damage']
            row.update(db_req_level=d['req'].get('level', ''), db_drop_level=d['drop_level'], db_req_str=d['req'].get('str', ''),
                       db_req_dex=d['req'].get('dex', ''), db_req_int=d['req'].get('int', ''),
                       db_phys='%g-%g' % dm['Physical'] if 'Physical' in dm else '',
                       db_other_damage='; '.join('%s %g-%g' % ((k,) + dm[k]) for k in sorted(dm) if k != 'Physical'),
                       db_crit=d['crit'] if d['crit'] is not None else '', db_aps=d['aps'] if d['aps'] is not None else '',
                       db_implicit=' / '.join(d['implicits']), db_in_class_list=d['in_class_list'], db_flags=d['flags'],
                       db_page=d['page'], db_page_sha256=d['page_sha256'], db_fetched_utc=d['fetched'],
                       runeforging_recipes=' | '.join(d['recipes']))
            row.update(db_implicit_mod_level=d['implicit_mod_level'], db_implicit_effective_level=d['implicit_effective_level'])
            # Derived, not observed: a real item shows the higher of the base level and the implicit's effective level.
            item_req = max(int(d['req'].get('level', 1)), int(d['implicit_effective_level'] or 0))
            row['derived_item_req_level'] = item_req
            if p:
                row['pin_level_error'] = int(p['requirements'].get('level', 1)) - item_req
            if d['hidden_other']:
                row['db_implicit'] = ' / '.join(d['implicits'] + ['[hidden] ' + x for x in d['hidden_other']])
        if r:
            pr = r.get('properties') or {}
            ms = pr.get('attack_time')
            row.update(repoe_drop_level=r['drop_level'], repoe_release_state=r.get('release_state', ''),
                       repoe_implicit_ids=' '.join(r.get('implicits', [])), repoe_attack_time_ms=ms or '',
                       aps_from_ms=round(1000 / ms, 4) if ms else '', repoe_version=rp_version, repoe_sha256=rp_sha, repoe_fetched_utc=rp_stamp)
            if d:
                rq = r.get('requirements') or {}
                checks = [('drop_level', str(r['drop_level']), d['drop_level'])]
                if rq:
                    checks += [('req_level', rq['level'], int(d['req'].get('level', 1))), ('req_dex', rq['dexterity'], int(d['req'].get('dex', 0))),
                               ('req_str', rq['strength'], int(d['req'].get('str', 0))), ('req_int', rq['intelligence'], int(d['req'].get('int', 0)))]
                if pr:
                    kind = 'Chaos' if any('hidden % base damage is chaos' in x for x in d['hidden_other']) else 'Physical'
                    checks += [('damage', (float(pr['physical_damage_min']), float(pr['physical_damage_max'])), d['damage'].get(kind)),
                               ('crit', pr['critical_strike_chance'] / 100, d['crit']), ('aps', round(1000 / ms, 2), d['aps'])]
                checks += [('name', r['name'], d['name'])]
                for label, x, y in checks:
                    if x != y:
                        diffs.append('SOURCES DISAGREE %s repoe=%s db=%s' % (label, x, y))
        if p and d:
            def cmp(label, x, y):
                if x != y:
                    diffs.append('%s pin=%s db=%s' % (label, x, y))
            if p['name'] != d['name']:
                diffs.append('name pin=%s db=%s' % (p['name'], d['name']))
            for k in ('level', 'str', 'dex', 'int'):
                cmp('req_' + k, p['requirements'].get(k), d['req'].get(k))
            w = p['weapon']
            pdmg = {k[:-3]: (w[k], w[k[:-3] + 'Max']) for k in w if k.endswith('Min')}
            for k in sorted(set(pdmg) | set(d['damage'])):
                cmp(k.lower() + '_damage', pdmg.get(k), d['damage'].get(k))
            cmp('crit', w.get('CritChanceBase'), d['crit'])
            cmp('aps', w.get('AttackRateBase'), d['aps'])
            pi, di = norm_implicit(p['implicit']), [x.lower() for x in d['implicits']]
            if pi != di:
                diffs.append('implicit pin=%s db=%s' % (pi, di))
            pt = set(p['tags']) - {'hidden'}
            dt = set(x.strip() for x in d['tags'].split(',') if x.strip())
            row['pin_tags_only'] = ' '.join(sorted(pt - dt))
            row['db_tags_only'] = ' '.join(sorted(dt - pt))
            if (pt - dt) - {'default'} or dt - pt:
                diffs.append('tags')
        status = []
        if 'runeforged' in ((d or {}).get('tags', '') + ' '.join((p or {}).get('tags', []))):
            status.append('runeforged')
        if p and 'hidden' in p['tags']:
            status.append('hidden_in_pin')
        if d and not d['in_class_list']:
            status.append('not_in_db_class_list')
        us = page_uniques[(cat, name)] + [u for u in uniques[cat].get(name, []) if u not in page_uniques[(cat, name)]]
        row['uniques_on_base'] = '; '.join(us)
        n_ids = max(pin_names[(cat, name)], db_names[(cat, name)])
        row['ids_sharing_name'] = n_ids
        row['name_safe'] = n_ids == 1
        row['status'] = ' '.join(status) or 'ordinary'
        row['verdict'] = 'pin_only' if not (d or r) else 'not_in_pin' if not p else 'differs' if diffs else 'match'
        row['differences'] = '; '.join(diffs)
        rows.append(row)

    with open('data/base-audit.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)
    print(len(rows), 'rows', dict(Counter((r['category'], r['verdict']) for r in rows)))
    print('class lists', dict(Counter(c for c, _ in listed)))
    for r in rows:
        if r['verdict'] != 'match' or not r['name_safe']:
            print(r['verdict'], r['name'], r['base_id'].rsplit('/', 1)[1], r['differences'])


if __name__ == '__main__':
    main()
