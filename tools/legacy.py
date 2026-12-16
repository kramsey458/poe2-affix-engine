"""Pre-1.0 tables for reading an item that was made before patch 1.0.0. Read only at runtime.

data/legacy-pools.json is the pinned snapshot (tools/legacy_snapshot.py writes it). build.py calls
rebuild() to fill the table legacy_data, which has the columns of game_data.

The item reader switches tables inside `with use():`. Odds, weights and every 1.0.0b plan stay on
game_data: the old tables explain an old item, they never plan a new craft.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / 'data' / 'legacy-pools.json'
COLUMNS = 'slot,pool,side,family,level INTEGER,db_raw_untrusted,name,effect,tags,source'
POOLS = ('normal', 'desecrated', 'corrupted', 'essence', 'perfect_essence')
_ERA = ContextVar('affix_era', default=None)
_RANGE = re.compile(r'\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)')


@lru_cache(None)
def load():
    return json.loads(FILE.read_text(encoding='utf-8'))


def active():
    return _ERA.get() is not None


def table():
    """The affix table of the era that is being read. Never built from input."""
    return 'legacy_data' if active() else 'game_data'


@contextmanager
def use():
    token = _ERA.set('pre-1.0')
    try:
        yield
    finally:
        _ERA.reset(token)


def available(c):
    return FILE.is_file() and bool(c.execute(
        "select 1 from sqlite_master where type='table' and name='legacy_data'").fetchone())


def era():
    d = load()
    return dict(id=d['era'], label=d['label'], league=d['league'], game_version=d['game_version'],
                current_patch=d['current_patch'])


def _text(effect):
    """The snapshot writes (1-2). The 1.0.0b tables write the range with a long dash."""
    return _RANGE.sub(lambda m: f'({m[1]}\u2014{m[2]})', effect)


def rows():
    """Every row of legacy_data, in a fixed order."""
    d = load()
    source = d['source']['repository'] + '/tree/' + d['source']['legacy']['commit']
    out = []
    for slot in sorted(d['slots']):
        for pool in POOLS:
            for entry in d['slots'][slot].get(pool, ()):
                side, level, name, text, tags = d['mods'][entry[0]]
                if pool in ('essence', 'perfect_essence'):
                    name = entry[2]
                elif pool == 'corrupted':
                    name = entry[0]
                out.append((slot, pool, side, entry[1], level, '', name, _text(text), tags, source))
    for rune, item_class, lines, bonded in d['sockets']:
        plain, linked = [], list(bonded)
        for line in lines:
            if not line.startswith('Bonded: '):
                plain.append(line)
            elif linked and not re.match(r'[+\d(A-Z]', line[8:]):
                linked[-1] += ' ' + line[8:]  # the export wraps one long line
            else:
                linked.append(line[8:])
        family = re.sub(r'[^A-Za-z]', '', rune)
        for slot in d['socket_classes'][item_class]:
            for pool, texts in (('socketable', plain), ('bonded', linked)):
                for text in texts:
                    out.append((slot, pool, 'other', family, 1, '', rune, _text(text), '', source))
    return sorted(set(out))


def rebuild(c):
    c.execute('DROP TABLE IF EXISTS legacy_data')
    c.execute(f'CREATE TABLE legacy_data ({COLUMNS})')
    c.executemany('INSERT INTO legacy_data VALUES (?,?,?,?,?,?,?,?,?,?)', rows())
    c.execute('CREATE INDEX legacy_lookup ON legacy_data(slot,pool,side,level)')


@lru_cache(None)
def bases():
    """{casefolded name: [base, ...]} of the pre-1.0 bases."""
    out = {}
    for b in load()['bases']:
        out.setdefault(b['name'].casefold(), []).append(b)
    return out


def base_records(name):
    """Pre-1.0 bases whose name is inside this header name, as item reader records."""
    found = []
    for key, group in bases().items():
        if key in name and re.search(r'(?<!\w)' + re.escape(key) + r'(?!\w)', name):
            for b in group:
                found.append(dict(
                    base_id=b['now_ids'][0] if len(b['now_ids']) == 1 else 'legacy:' + b['name'],
                    name=b['name'], category=b['item_class'], subtype='', status='ordinary',
                    db_drop_level=None, db_aps=None, db_crit=None, db_phys=None,
                    # The 1.0.0b records name a granted skill without its level.
                    db_implicit=' / '.join(re.sub(r'^Grants Skill: Level \([0-9-]+\) ', 'Grants Skill: ', t)
                                           for t in b['implicit']), db_page=load()['source']['repository'],
                    legacy=dict(slot=b['slot'], now=b['now'], implicit=b['implicit'],
                                now_implicit=b['now_implicit'], level=b['level'], weapon=b.get('weapon'))))
    return found


def _ordinary(c, slot, m):
    return [r[0] for r in c.execute(
        'select distinct effect from game_data where slot=? and pool=? and side=? and family=? and name=? and level=?',
        (slot, m['pool'], m['side'], m['family'], m['name'], m['level']))]


def compare(c, slot, m):
    """What 1.0.0b records for a modifier that was read from the pre-1.0 tables, or None if it is the same.

    Essences are compared by Essence name, every other modifier by pool, side, family, affix name and level."""
    if m['pool'] in ('essence', 'perfect_essence'):
        now = [r[0] for r in c.execute(
            "select distinct effect from game_data where slot=? and pool in ('essence','perfect_essence') and name=?",
            (slot, m['name']))]
        if m['effect'] in now:
            return None
        return dict(kind='changed' if now else 'retired', now=now,
                    text=(f"{m['name']} gave {m['effect']} on this class before 1.0. " +
                          (f"In 1.0.0b it gives {' or '.join(now)}." if now else
                           'The 1.0.0b tables record no outcome for it on this class.')))
    now = _ordinary(c, slot, m)
    if m['effect'] in now:
        return None
    return dict(kind='changed' if now else 'retired', now=now,
                text=(f"{m['name']} was {m['effect']} before 1.0. " +
                      (f"In 1.0.0b it is {' or '.join(now)}." if now else
                       'The 1.0.0b tables do not list this modifier for this class.')))


def base_changes(c, base):
    """Plain sentences on how 1.0.0b changed the base of a pre-1.0 item."""
    info, out = base.get('legacy'), []
    if not info:
        return out
    if info['now'] is None:
        out.append(f"{base['name']} has no base of that name in the 1.0.0b tables.")
        return out
    if info['now'] != base['name']:
        out.append(f"{base['name']} is named {info['now']} in 1.0.0b.")
    if info['now_implicit'] is not None and info['implicit'] != info['now_implicit']:
        was = ' / '.join(info['implicit']) or 'no implicit'
        now = ' / '.join(info['now_implicit']) or 'no implicit'
        out.append(f"The base implicit was {was}. In 1.0.0b it is {now}.")
    if info.get('weapon') and None not in info['weapon'] and base['base_id'].startswith('Metadata/'):
        row = c.execute('select db_phys,db_aps from base_audit where base_id=?', (base['base_id'],)).fetchone()
        lo, hi, _, aps = info['weapon']
        old = f'{lo:g}–{hi:g} physical damage at {aps:.2f} attacks per second'
        if row and row[0] and row[1]:
            new = f"{str(row[0]).replace('-', '–')} physical damage at {float(row[1]):.2f} attacks per second"
            if new != old:
                out.append(f'The base rolled {old}. In 1.0.0b it rolls {new}.')
    return out
