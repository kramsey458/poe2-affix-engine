"""Reverse a flask, charm or basic jewel into the crafting sequences that can rebuild it.

Read only. Standard library only. No network, no game action, no upload of item text.

    derive(c, text) -> None                      the text is not a flask, charm or jewel
                    -> {summary, warnings, routes}
    route = {title, start, steps, materials, result, risk, grade, links}

What a result may claim
    * A line is "read" only when it is one whole row of the pinned class table: same wording,
      value inside the row's range, modifier level at or below the item level, a pool that
      the line's source tag allows, one row per family and no more lines per side than the
      rarity holds.
    * A route lists every action, the hit each action needs and what to do when it misses.
      Its text never states a rate. A number of lines or branches is a count, never odds.
    * derive(..., with_odds=True) adds route['ledger'] (utility_odds): bounds from the pinned
      ordinary pool where a step's needed set is fixed, and [0, 1] for every other step.
    * A result is complete only when every explicit line is read and every step has rule
      text. Anything else says "Partial" in the summary, the title, the result and the grade.

Where the rule text comes from
    pinned    league_materials in the snapshot (Transmutation, Augmentation, Regal Orb).
    PoE2DB    wording read on CHECKED for patch PATCH, quoted in RULES. It is not part of
              the pinned snapshot, so every route that needs it is graded as projected or held.
    pool row  the class table itself: liquid emotion lines, corruption implicits.
Capacity is not rule text anywhere in the snapshot. Magic 1 prefix + 1 suffix and rare jewel
2 + 2 follow the pinned Path of Building item class and affix_fit.capacity. Both are flagged.
"""
from collections import Counter
from itertools import combinations_with_replacement
import json
import re
import sqlite3

from affix_fit import parse_effect, parse_line
from item_reader import BANNERS, BREAKS, FLAGS, HEADER, equipment_slot, source_flags

PATCH = '1.0.0b'
CHECKED = '14 December 2026'
DB = 'https://poe2db.tw/us/'
SIDE = {'P': 'prefix', 'S': 'suffix'}
KIND = {'Flask': 'flask', 'Charm': 'charm', 'Jewel': 'jewel'}
LIMIT = 'MaxPrefixMaxSuffix'   # family of the "+1 Prefix/Suffix Modifier allowed" lines
FLOORS = (('Greater', 44), ('Perfect', 70))
QUALITY_CAP = 20
# Secondary hypothesis only, no weight or outcome frequency imported.
CORRUPTION_GUIDE='https://mobalytics.gg/poe-2/guides/vaal-corrupting'

# PoE2DB wording, read on CHECKED. Text only. Nothing here is a rate.
RULES = {
    'Exalted Orb': 'Augments a Rare item with a new random modifier',
    'Vaal Orb': 'Modifies an item unpredictably and Corrupts it. Corrupted items cannot be modified again',
    'Liquid emotion': 'Removes a random modifer and Augments a Rare Basic Jewel with a new guaranteed Crafted modifier',
    'Crafted Modifiers': 'An item can only have one Crafted Modifier',
    'Preserved Cranium': 'Desecrates a Rare Jewel',
    'Desecrated Modifiers': ('Desecrating an item adds an Unrevealed Desecrated modifier. If modifiers are full then a '
                             'random modifier is also removed. These modifiers can be revealed at the Well of Souls. '
                             'Items with Desecrated Modifiers cannot be Desecrated again'),
    'Fracturing Orb': ('Fracture a random modifier on a rare item with at least 4 Fracturable modifiers, locking it '
                       'in place. Cannot be used on Fractured items'),
    'Fractured Modifiers': 'It cannot be removed or altered. Desecrated Modifiers cannot be Fractured',
    'Minimum Modifier Level': ('Added random Modifiers are at least this level or higher, except if a specific '
                               'Modifier type would be excluded entirely from being able to roll'),
    "Glassblower's Bauble": 'Improves the quality of a flask',
}
GRADES = ('Stop', 'Research candidate', 'Projected path', 'Held · unpinned rule text',
          'Experiment · irreversible', 'Partial · not a recipe')
STANDING = ('Research model. No rate, chance or expected cost is stated. Counts of lines and branches are counts only. '
            'Materials cover a path with no miss.',
            'The history of the pasted item is unknown. It may have been found exactly as it is.')


def url(name):
    return DB + name.replace(' ', '_')


def _plural(n, word):
    return f'{n} {word}' + ('' if n == 1 else 'es' if word.endswith('x') else 's')


# ---------------------------------------------------------------- reading the text

def _base(c, name, rarity):
    low = ' '.join(name.split()).casefold()
    rows = [dict(r) for r in c.execute('SELECT base_id,name,category,subtype,requirements,implicit,tags,source '
                                       'FROM base_records') if not r['base_id'].endswith('Base')]
    if rarity == 'magic':
        found = [r for r in rows if f" {' '.join(r['name'].casefold().split())} " in f' {low} ']   # whole words only
        longest = max((len(r['name']) for r in found), default=0)
        found = [r for r in found if len(r['name']) == longest]
    else:
        if low.startswith('superior '):
            low = low[9:]
        found = [r for r in rows if r['name'].casefold() == low]
    # "Sapphire Ring" and "Ruby Charm" must win over "Sapphire" and "Ruby": the longest name decides.
    if len(found) != 1 or found[0]['category'] not in KIND:
        return None
    return found[0]


def read(c, text):
    """Item record for a flask, charm or jewel. None for anything else, so the caller can go on."""
    if not isinstance(text, str) or not text.strip() or len(text) > 24000 or BREAKS.search(text):
        return None
    lines = [s.strip() for s in re.split(r'\r\n|\n|\r', text.lstrip('﻿')) if s.strip()]
    rarity = [s.split(':', 1)[1].strip().lower() for s in lines if s.lower().startswith('rarity:')]
    if len(rarity) != 1 or rarity[0] not in ('normal', 'magic', 'rare', 'unique'):
        return None
    sep = lambda s: bool(re.fullmatch('-{4,}', s))
    mark = lambda s: s.lower() in FLAGS or s.lower() in BANNERS
    levels = [i for i, s in enumerate(lines) if s.lower().startswith('item level:')]
    first = next(i for i, s in enumerate(lines) if s.lower().startswith('rarity:'))
    names = []
    for s in lines[first + 1:]:   # the name lines follow the rarity line and end at the first field or separator
        if sep(s) or HEADER.match(s):
            break
        if not mark(s):
            names.append(s)
    if not names or len(names) > 2:
        return None
    base = _base(c, names[-1], rarity[0])
    if base is None:
        return None
    item = dict(base=base, kind=KIND[base['category']], slot=equipment_slot(base), rarity=rarity[0], name=names[0],
                ilvl=None, quality=None, flags=set(), implicit=[], explicit=[], warnings=[], problem=None)
    q = re.search(r'(?im)^quality:\s*\+?(\d{1,3})', text)
    if q:
        item['quality'] = int(q[1])
    for s in lines:
        if s.lower() in FLAGS:
            item['flags'].add(s.lower())
        elif BANNERS.get(s.lower()):
            item['flags'].add(BANNERS[s.lower()])
    value = lines[levels[0]].split(':', 1)[1].strip() if len(levels) == 1 else ''
    if not re.fullmatch('[1-9][0-9]?|100', value):
        item['problem'] = 'The text needs one Item Level line with a whole number from 1 to 100. Tiers cannot be read without it.'
        return item
    item['ilvl'] = int(value)
    declared = [i for i, s in enumerate(lines) if s.lower().startswith('implicits:')]
    native = (base['implicit'] or '').casefold()

    def row(original):
        line, tags = source_flags(original)
        return dict(text=line, tags=[t for t in tags if t != 'implicit'], implicit='implicit' in tags)

    if len(declared) == 1 and declared[0] > levels[0] and re.fullmatch(r'\d', lines[declared[0]].split(':', 1)[1].strip()):
        left = int(lines[declared[0]].split(':', 1)[1])
        for s in lines[declared[0] + 1:]:
            if sep(s) or mark(s):
                continue
            if HEADER.match(s):
                item['warnings'].append('A header field after the modifier lines was not read: ' + s)
                continue
            r = row(s)
            if not r['text']:
                item['problem'] = 'A source tag stands alone on a line. Paste the item again as plain text.'
                return item
            item['implicit' if left or r['implicit'] else 'explicit'].append(r)
            left -= bool(left)
        if left:
            item['problem'] = 'Fewer implicit lines than the Implicits count declares.'
        return item
    # Game tooltip: blocks between separators. Implicit block, then one explicit block, then help text.
    blocks, cur = [], []
    for s in lines[levels[0] + 1:]:
        if sep(s):
            blocks.append(cur)
            cur = []
        elif HEADER.match(s):
            item['warnings'].append('A header field after the item level was not read: ' + s)
        else:
            cur.append(s)
    blocks.append(cur)
    taken, ignored = False, 0
    for block in blocks:
        rows = [row(s) for s in block if not mark(s)]
        if not rows:
            continue
        if all(r['implicit'] or 'enchant' in r['tags'] or r['text'].casefold() == native for r in rows):
            item['implicit'].extend(rows)
        elif not taken and rarity[0] != 'normal':
            taken = True
            item['explicit'].extend(rows)
        else:
            ignored += len(rows)
    if ignored:
        item['warnings'].append(f'{_plural(ignored, "line")} after the modifier block read as tooltip text, not as modifiers.')
    if not declared:
        item['warnings'].append('No Implicits count. Implicit lines were taken from their tags and from the base record.')
    return item


# ---------------------------------------------------------------- matching lines to pool rows

def _table(c, slot):
    rows = []
    for r in c.execute('SELECT DISTINCT pool,side,family,level,name,effect,source FROM game_data '
                       "WHERE slot=? AND effect!='' ORDER BY pool,side,family,level,name", (slot,)):
        # The mana-flask page includes life-only minion rolls. Export
        # spawn tags and both calculator pools exclude that family.
        if slot=='Mana_Flasks' and r['family']=='FlaskHealsOthers':continue
        words, ranges = parse_effect(r['effect'])
        rows.append(dict(r, words=tuple(words.split()), ranges=ranges))
    return rows


def _cover(words, ranges, lines, used=()):
    """Every way to cut one catalogue effect into whole displayed lines."""
    if not words:
        if not ranges:
            yield ()
        return
    for i, (lw, values) in enumerate(lines):
        if i in used or words[:len(lw)] != lw or len(values) > len(ranges):
            continue
        for rest in _cover(words[len(lw):], ranges[len(values):], lines, used + (i,)):
            yield ((i, ranges[:len(values)]),) + rest


def _source(tags, pool):
    """Which origin a tagged line may have in each pool. None: this pool cannot explain the line."""
    tags = set(tags)
    if not tags:
        return 'ordinary' if pool == 'normal' else None
    if tags == {'fractured'}:
        return 'fractured' if pool == 'normal' else None
    if 'crafted' in tags and tags <= {'crafted', 'fractured'}:
        return 'liquid' if pool == 'liquid' else None
    if tags == {'desecrated'}:
        return {'desecrated': 'desecrated', 'normal': 'desecrated'}.get(pool)
    return None


def _limits(item, mods):
    cap = Counter(P=1, S=1) if item['rarity'] == 'magic' else Counter(P=2, S=2)
    for m in mods:
        if m['row']['family'] == LIMIT:
            cap['P' if 'prefix' in m['row']['effect'].lower() else 'S'] += 1
    return cap


def _judge(item, mods):
    """'' when legal, else the first rule this set of rows breaks."""
    parts = [t for m in mods for t in set((m['row']['family'] or '').split('/'))
             if not (m['source'] == 'desecrated' and m['row']['pool'] == 'desecrated')]
    if len(set(parts)) != len(parts):
        return 'family'
    if sum(m['source'] == 'liquid' for m in mods) > 1:
        return 'crafted'
    used, cap = Counter(m['row']['side'] for m in mods), _limits(item, mods)
    return 'capacity' if any(used[s] > cap[s] for s in SIDE) else ''


def match(c, item):
    """All legal readings of the explicit lines, plus why the others fail."""
    rows = _table(c, item['slot'])
    lines = [(tuple(t.split()), v) for t, v in (parse_line(r['text']) for r in item['explicit'])]
    options, seen = [], {i: set() for i in range(len(lines))}
    for r in rows:
        if r['side'] not in SIDE:
            continue
        for seg in _cover(r['words'], r['ranges'], lines):
            idx = tuple(sorted(i for i, _ in seg))
            tags = {tuple(item['explicit'][i]['tags']) for i in idx}
            source = _source(next(iter(tags)), r['pool']) if len(tags) == 1 else None
            fits = all(lo <= v <= hi for i, rg in seg for v, (lo, hi) in zip(lines[i][1], rg))
            gate = r['pool'] != 'normal' or r['level'] <= item['ilvl']
            for i in idx:
                seen[i].add('ok' if source and fits and gate else 'tag' if fits and gate else 'level' if fits else 'range')
            if source and fits and gate:
                options.append(dict(row=r, lines=idx, source=source))
    found = []

    def solve(i, chosen, covered):
        if len(found) >= 96:
            return
        if i == len(lines):
            found.append(chosen)
        elif i in covered:
            solve(i + 1, chosen, covered)
        else:
            for o in options:
                if o['lines'][0] == i and not covered & set(o['lines']):
                    solve(i + 1, chosen + [o], covered | set(o['lines']))
    solve(0, [], set())
    legal = [m for m in found if not _judge(item, m)]
    if item['rarity'] == 'magic' and len(legal) > 1:
        # A magic name spells out its prefix and suffix. Use it only to choose between complete readings.
        low = ' '.join(item['name'].casefold().split())
        named = [m for m in legal if all(' '.join(x['row']['name'].casefold().split()) in low for x in m)]
        legal = named or legal
    why = {i: ('no row of this class has this wording' if not s else
               'the value is outside every listed range' if s == {'range'} else
               'every matching tier needs a higher item level' if s <= {'range', 'level'} else
               'the source tag does not fit a pool that lists this wording')
           for i, s in seen.items() if 'ok' not in s}
    return dict(readings=legal, illegal=[(m, _judge(item, m)) for m in found if _judge(item, m)],
                unread=why, rows=rows, truncated=len(found) >= 96)


def _tiers(rows, row):
    """Rows that are tiers of the same line: same pool, side, family and wording. Highest level first."""
    group = [r for r in rows if (r['pool'], r['side'], r['family'], r['words']) ==
             (row['pool'], row['side'], row['family'], row['words'])]
    return sorted(group, key=lambda r: -r['level'])


# ---------------------------------------------------------------- routes

class Plan:
    """One route under construction. Grade only ever moves toward the more cautious end."""

    def __init__(self, title, start):
        self.title, self.start = title, start
        self.steps, self.cost, self.links, self.risk, self.grade = [], Counter(), [], [], 0
        self.marks = []   # (step index, material, count, what the step needs) for utility_odds.ledger

    def step(self, text, material=None, count=1, grade=0, link=None, odds=None):
        self.steps.append(text)
        if material and count:
            self.cost[material] += count
            self.marks.append((len(self.steps) - 1, material, count, odds))
        if material or link:
            self.links.append(link or url(material))
        self.grade = max(self.grade, grade, 1 if material else 0)

    def done(self, result):
        return dict(title=self.title, start=self.start, steps=self.steps, materials=dict(self.cost), result=result,
                    risk=' '.join(dict.fromkeys(self.risk)) or 'No spend.', grade=GRADES[self.grade],
                    links=list(dict.fromkeys(self.links)), _marks=self.marks)


def _pinned(c, name):
    try:
        r = c.execute('SELECT description,hint FROM league_materials WHERE name=?', (name,)).fetchone()
    except sqlite3.Error:
        r = None
    return r['description'] if r else None


class Context:
    def __init__(self, c, item, found, mods):
        self.c, self.item, self.rows, self.mods = c, item, found['rows'], mods
        self.base, self.kind, self.ilvl = item['base'], item['kind'], item['ilvl']
        self.natural = [m for m in mods if m['source'] in ('ordinary', 'fractured')]
        self.liquid = next((m for m in mods if m['source'] == 'liquid'), None)
        self.desecrated = [m for m in mods if m['source'] == 'desecrated']
        self.fractured = [m for m in mods if 'fractured' in {t for i in m['lines'] for t in item['explicit'][i]['tags']}]
        self.final_cap = _limits(item, mods)
        self.corrupted = 'corrupted' in item['flags']
        self.table = next((r['source'] for r in self.rows), url(item['slot']))
        self.grade = 0
        self.unpinned = []

    def text(self, m):
        return ' / '.join(self.item['explicit'][i]['text'] for i in m['lines'])

    def tier(self, m):
        group = _tiers(self.rows, m['row'])
        if len(group) == 1:
            return f"modifier level {m['row']['level']}, the only tier"
        return f"modifier level {m['row']['level']}, tier {group.index(m['row']) + 1} of {len(group)} counted from the top"

    def label(self, m):
        tag = {'ordinary': '', 'fractured': ', fractured', 'liquid': ', crafted',
               'desecrated': ', desecrated'}[m['source']]
        return f"{m['row']['name']} · {self.text(m)} ({SIDE[m['row']['side']]}{tag}, {self.tier(m)})"

    def accept(self, m):
        """Tiers that rebuild this line or better on an item of this level."""
        return [r for r in _tiers(self.rows, m['row']) if m['row']['level'] <= r['level'] <= self.ilvl]

    def want(self, m):
        ok = self.accept(m)
        names = ' or '.join(dict.fromkeys(r['name'] for r in reversed(ok)))
        more = f" or a higher tier up to modifier level {ok[0]['level']}" if len(ok) > 1 else ''
        return f"{names} ({SIDE[m['row']['side']]}: {m['row']['effect']}{more})"

    def odds(self, kind, mods):
        """What a random addition needs, for the ledger. 'any': one of mods, on either side. 'missing': the one of
        mods not yet on the item, on the empty side."""
        from utility_odds import target
        return dict(kind=kind, mods=[target(m['row'], self.accept(m)) for m in mods])

    def rule(self, name):
        """Pinned tooltip text when the snapshot has it. Otherwise say that it is missing."""
        text = _pinned(self.c, name)
        if text:
            return f'"{text}" (pinned text)'
        self.unpinned.append(name)
        return 'no pinned text in this snapshot'

    def floor_note(self, orb, wanted):
        notes = []
        for grade, floor in FLOORS:
            if self.ilvl >= floor and all(any(r['level'] >= floor for r in self.accept(m)) for m in wanted):
                notes.append(f'{grade} {orb} (Minimum Modifier Level {floor})')
        if not notes:
            return ''
        return (' Option, not in the materials: ' + ' or '.join(notes) + f'. PoE2DB: "{RULES["Minimum Modifier Level"]}". '
                'Each wanted line keeps at least one accepted tier at or above that floor. The currency needs an item level '
                'at or above its floor, which this item level meets. Held rule "floor".')

    def other_bases(self):
        if self.kind == 'charm':
            return ' Other charms share this modifier table but trigger on a different event, so only this base rebuilds the item.'
        names = []
        if self.kind == 'flask':
            for r in self.c.execute("SELECT name,category,subtype,tags,base_id FROM base_records WHERE category='Flask'"):
                if equipment_slot(r) == self.item['slot'] and r['name'] != self.base['name'] and 'hidden' not in json.loads(r['tags'] or '[]'):
                    names.append(r['name'])
            if names:
                return (' The same modifier table is used by ' + ', '.join(sorted(names)) + '. On those bases the same two '
                        'lines can roll, but the flask recovers a different amount.')
        if self.kind == 'jewel':
            need = {(m['row']['pool'], m['row']['side'], m['row']['family'], m['row']['effect']) for m in self.mods}
            for (slot,) in self.c.execute("SELECT DISTINCT slot FROM game_data WHERE slot IN ('Ruby','Emerald','Sapphire','Diamond') AND slot!=?",
                                          (self.item['slot'],)):
                have = {tuple(r) for r in self.c.execute('SELECT pool,side,family,effect FROM game_data WHERE slot=?', (slot,))}
                if need <= have:
                    names.append(slot)
            if names:
                return ' Every line read here is also listed for ' + ' and '.join(sorted(names)) + ', so that base is a second candidate start.'
        return ''

    def level_gate(self, mods):
        low = max((m['row']['level'] for m in mods), default=1)
        req = json.loads(self.base['requirements'] or '{}').get('level')
        gate = (f'item level {low} or above (the highest wanted modifier level)' if low > 1 else
                'any item level (every wanted line is modifier level 1)')
        return gate + (f', character level {int(req)} to use the base (Path of Building data)' if req else '')

    def slack(self):
        """Open slots per side on the finished item."""
        return {s: self.final_cap[s] - sum(m['row']['side'] == s for m in self.mods) for s in SIDE}


def _magic_routes(x):
    """Flask, charm or magic jewel: at most one prefix and one suffix from the ordinary pool."""
    wanted, base = x.natural, x.base['name']
    gate = x.level_gate(wanted)
    routes = []
    listing = ' + '.join(x.label(m) for m in wanted)

    def finish(p, hits, origin):
        ok = _end_state(x, p)
        p.risk.append(f'{_plural(hits, "random addition")} must land a needed line{origin}. How often that happens is unknown.')
        p.risk.append('Line and tier are random on every step. The value inside a tier is random too and is not controlled here.')
        if not ok:
            p.grade = 5
            p.title = 'Partial · ' + p.title
        routes.append(p.done(('Every pasted explicit line accounted for: ' if ok else
                              'Partial. Lines accounted for, end state not reproduced: ') + listing + '.'))

    either = ' or '.join(x.want(m) for m in wanted)
    p = Plan('From a normal base', f'Normal {base}, {gate}.' + x.other_bases())
    p.step(f"Use an Orb of Transmutation: {x.rule('Orb of Transmutation')}. Needed: {either}. Stop on anything else: the "
           'item is now magic and cannot take another Transmutation. Take a new normal base.' +
           x.floor_note('Orb of Transmutation', wanted), 'Orb of Transmutation', odds=x.odds('any', wanted))
    if len(wanted) == 2:
        p.step(f"Use an Orb of Augmentation: {x.rule('Orb of Augmentation')}. The new line lands on the empty side. Needed: "
               'whichever of the two lines is still missing. Stop on anything else: both sides are full and no step here '
               'removes one chosen line. Keep the item as it is or start again.' + x.floor_note('Orb of Augmentation', wanted),
               'Orb of Augmentation', odds=x.odds('missing', wanted))
    finish(p, len(wanted), ', one after the other' if len(wanted) == 2 else '')
    if len(wanted) == 2:
        p = Plan('From a magic item with one of the two lines',
                 f'Magic {base} with exactly one line and the other side empty: {either}. It needs {gate}.')
        p.step(f"Use an Orb of Augmentation: {x.rule('Orb of Augmentation')}. The new line lands on the empty side. Needed: "
               'the missing line of the pair. Stop on anything else: both sides are full.' +
               x.floor_note('Orb of Augmentation', wanted), 'Orb of Augmentation', odds=x.odds('missing', wanted))
        finish(p, 1, '')
    return routes


def _end_state(x, p):
    """Append quality and corruption. False when the pasted end state is not reproduced."""
    item, ok = x.item, True
    q = item['quality'] or 0
    if q and x.kind in ('flask', 'charm'):
        if x.corrupted and QUALITY_CAP < q <= 23:
            p.step(f'On a spare, first reach {QUALITY_CAP}% quality. Only the final corruption could explain the extra '
                   f'{q-QUALITY_CAP} points in this scenario. Bauble count is unknown.',grade=4,link=CORRUPTION_GUIDE)
            p.risk.append('The extra quality outcome comes from a community guide and is unverified for this patch.')
        elif q > QUALITY_CAP:
            ok = False
            p.steps.append(f'Quality {q}% is above the default maximum of {QUALITY_CAP}% (PoE2DB). No step here produces it. '
                           'Treat it as part of the unknown corruption outcome or of the drop.')
        else:
            where = '' if x.kind == 'flask' else ' The text names flasks only. Check that it accepts a charm before relying on it.'
            bauble = "Glassblower's Bauble"      # Python 3.11 allows no backslash inside an f-string field.
            p.step(f'Quality {q}%: "{RULES[bauble]}" ({bauble}, PoE2DB text).{where} '
                   'The amount per use is not pinned, so no count is listed. Do this before any corruption.',
                   link=url("Glassblower's Bauble"), grade=2)
    if not x.corrupted:
        return ok
    kept = 'both lines' if len(x.mods) == 2 else 'every line'
    known, extra = [], []
    for r in item['implicit']:
        if x.kind != 'jewel':
            continue
        words, values = parse_line(r['text'])
        rows = [t for t in x.rows if t['pool'] in ('corrupted', 'corruption_upgrade') and ' '.join(t['words']) == words
                and len(values) == len(t['ranges']) and all(lo <= v <= hi for v, (lo, hi) in zip(values, t['ranges']))]
        if any(t['pool'] == 'corrupted' for t in rows):
            known.append(f"{r['text']} (pinned corruption pool row {next(t['name'] for t in rows if t['pool'] == 'corrupted')})")
        else:
            extra.append(r['text'] + (' (listed only as an upgraded corruption modifier: the step that upgrades it is not modelled)'
                                     if rows else ' (not in the pinned corruption pool of this class)'))
    need = f'the item is corrupted and {kept} unchanged' + (', and it gains the implicit ' + ' and '.join(known) if known else '')
    if x.kind in ('flask','charm') and q:
        need+=f' with final quality {q}%'
    pool = ('' if x.kind == 'jewel' else f" The snapshot lists no corruption pool for {x.item['slot'].replace('_', ' ')}, so "
            'the other outcomes are not documented.')
    p.step(f'Last, use a Vaal Orb: "{RULES["Vaal Orb"]}" (PoE2DB text). Needed outcome: {need}.{pool} '
           'There is no recovery: stop whatever happens. A changed item is finished as it is.', 'Vaal Orb', grade=4)
    p.risk.append('The Vaal Orb is irreversible and its outcome list is not pinned. Never use it on an item you need.')
    if extra:
        ok = False
        p.steps.append('Not reproduced: implicit ' + ' and '.join(extra) + '.')
    return ok


def _clean(x, extras, ops):
    """Does the no-miss branch respect capacity at every step? extras: sides of the disposable lines."""
    used = Counter(m['row']['side'] for m in x.natural) + Counter(extras)
    if any(used[s] > 2 for s in SIDE):
        return False

    def walk(i, used, spare, cap):
        if i == len(ops):
            return not spare
        op = ops[i]
        if op == 'fracture':
            return sum(used.values()) >= 4 and walk(i + 1, used, spare, cap)
        side = (x.liquid if op == 'liquid' else x.desecrated[0])['row']['side']
        after = x.final_cap if op == 'liquid' else cap
        if op == 'desecrate' and sum(used.values()) < sum(cap.values()):
            return used[side] < cap[side] and walk(i + 1, used + Counter(side), spare, cap)
        # A replacing step: one disposable line has to go and leave room on the side of the new line.
        for gone in set(spare):
            now = used - Counter(gone)
            rest = list(spare)
            rest.remove(gone)
            if now[side] < after[side] and walk(i + 1, now + Counter(side), tuple(rest), after):
                return True
        return False
    return walk(0, used, tuple(extras), Counter(P=2, S=2))


def _sides(options):
    def one(e):
        return ' and '.join(f"{'one' if n == 1 else 'two'} {SIDE[s]}{'' if n == 1 else 'es'}" for s, n in sorted(Counter(e).items()))
    return ' or '.join(dict.fromkeys(one(e) for e in options))


def _build(x, p, options=((),), target=None):
    """Random additions up to a rare jewel holding the ordinary lines plus the disposable ones."""
    wanted, extras = x.natural, options[0]
    adds = target or len(wanted) + len(extras)
    sides = {m['row']['side'] for m in wanted} | set(extras)
    use_aug = len(sides) == 2 and adds >= 3
    exalts = adds - 2 - use_aug
    names = ' / '.join(x.want(m) for m in wanted)
    spare = ''
    if extras:
        spare = (f' {"One disposable line also counts" if len(extras) == 1 else "Two disposable lines also count"}: '
                 f'{_sides(options)}, sharing no modifier family with a line of the finished jewel.')
    pick = f' Any {adds} of them that fit two prefixes and two suffixes.' if target else ''
    p.step(f"Use an Orb of Transmutation: {x.rule('Orb of Transmutation')}. Needed, here and on every addition below: "
           f'{names}.{pick}{spare} Stop on anything else and take a new normal base.', 'Orb of Transmutation',
           odds=None if extras or not wanted else x.odds('any', wanted))
    if use_aug:
        p.step(f"Use an Orb of Augmentation: {x.rule('Orb of Augmentation')}. The new line lands on the empty side. Skip this "
               'step only if every line still needed is on the occupied side.', 'Orb of Augmentation')
    p.step(f"Use a Regal Orb: {x.rule('Regal Orb')}. The jewel is rare from here, with room for two prefixes and two "
           'suffixes.', 'Regal Orb')
    if exalts > 0:
        p.step(f'Use up to {_plural(exalts, "Exalted Orb")}, one at a time: "{RULES["Exalted Orb"]}" (PoE2DB text). Check the '
               'new line after each. When every line still needed is on one side and the other side has room, an Omen of '
               'Sinistral Exaltation (prefix) or Dextral Exaltation (suffix) limits the addition to that side. The omens are '
               'optional and outside the materials.', 'Exalted Orb', exalts, grade=2)
        p.links += [url('Omen of Sinistral Exaltation'), url('Omen of Dextral Exaltation')]
    slack = x.slack()
    p.steps.append('Miss rule for every addition: ' + (
        'a line outside this list ends this route. Stop.' if target else
        'a line that is neither wanted nor a planned disposable line ends this route. Stop.' if extras else
        'a stray line on a side with no spare slot ends the route. Stop: no step here removes one chosen line. Spare slots '
        f"on the finished jewel: {slack['P']} prefix, {slack['S']} suffix. A stray line in a spare slot stays on the result."))
    return adds


def _jewel_routes(x):
    """Rare jewel. Returns (routes, reasons that no complete route exists)."""
    reasons = []
    n, c, z, f = len(x.natural), x.liquid, x.desecrated, x.fractured
    if len(z) > 1:
        reasons.append('Two desecrated lines. "Items with Desecrated Modifiers cannot be Desecrated again" (PoE2DB), so one '
                       'craft cannot add both. PoE2DB lists an atlas passive that lets found jewels carry an additional one.')
    if len(f) > 1 or any(m['source'] != 'fractured' for m in f):
        reasons.append('The fracture is not on a single ordinary line. A crafted fractured line comes from the liquid emotion '
                       'that grants it, and that is not modelled as a fracture.')
    spare = (4 - n) if f else int(bool(c))
    if f and not reasons and spare != bool(c) + bool(z):
        reasons.append(f'The Fracturing Orb needs four fracturable lines at once. This jewel shows {_plural(n, "ordinary line")}, '
                       f'and the modelled steps after the fracture replace {int(bool(c)) + int(bool(z))}. The counts do not meet. '
                       'A fracture can also come from the Reforging Bench (rule "mark", held).')
    if n + bool(c) < 2 and not reasons:
        reasons.append('A Regal Orb leaves at least two lines on a rare. This jewel has fewer ordinary and crafted lines than '
                       'that, so a removal happened that no modelled step explains.')
    if reasons:
        return [], reasons
    listing = ' + '.join(x.label(m) for m in x.mods)
    start = (f"Normal {x.base['name']}, {x.level_gate(x.natural)}." + x.other_bases() +
             ' A magic or rare one that shows only lines from this list can join at the matching step.')
    radius = (' The text names Basic Jewels. The pinned table still lists this line for this class: check that the currency '
              'accepts the jewel.' if x.base['subtype'] else '')
    routes = []

    def cranium(p, full, good=0, removable=0):
        m = z[0]
        omen = 'Omen of Sinistral Necromancy' if m['row']['side'] == 'P' else 'Omen of Dextral Necromancy'
        native = ('' if m['row']['pool'] == 'desecrated' else ' This wording is an ordinary row of the class table, not a row of '
                  'its desecrated pool. PoE2DB notes that a reveal may include base modifiers.')
        state = (f'The jewel is full, so one random line that is not fractured is removed first: {removable} can go and {good} '
                 f'{"is" if good == 1 else "are"} disposable (a count of lines, not a rate). Needed: a disposable line goes.'
                 if full else f'Use it while a {SIDE[m["row"]["side"]]} slot is open. The jewel is not full, so nothing is removed.')
        p.step(f'Use a Preserved Cranium: "{RULES["Preserved Cranium"]}". "{RULES["Desecrated Modifiers"]}" (PoE2DB text). '
               f'{state} {omen} limits the hidden line to a {SIDE[m["row"]["side"]]} (optional, outside the materials). Reveal it '
               f'at the Well of Souls. Needed: {m["row"]["name"]} · {x.text(m)} among the offered choices.{native} If it is not '
               'offered, take the best choice and stop: the jewel cannot be desecrated again.', 'Preserved Cranium', grade=3)
        p.links += [url('Desecrated Modifiers'), url(omen)]
        p.risk.append('The choices at the Well of Souls are random and their number is not pinned.')

    def liquid(p, when, detail):
        p.step(f'Use {c["row"]["name"]}{when}: "{RULES["Liquid emotion"]}" (PoE2DB text).{radius} The pinned '
               f'{x.item["slot"].replace("_", " ")} table lists its line as {SIDE[c["row"]["side"]]} · {c["row"]["effect"]}. {detail}',
               c['row']['name'], grade=3)
        p.links.append(url('Crafted Modifiers'))

    def close(p, lead):
        ok = _end_state(x, p)
        p.risk.insert(0, lead + ' How often that happens is unknown.')
        if not ok:
            p.grade = 5
            p.title = 'Partial · ' + p.title
        routes.append(p.done(('Every pasted explicit line accounted for: ' if ok else
                              'Partial. Lines accounted for, end state not reproduced: ') + listing + '.'))

    ops = ['fracture'] * bool(f) + ['liquid'] * bool(c) + ['desecrate'] * bool(z)
    options = [e for e in combinations_with_replacement('PS', spare) if _clean(x, e, ops)]
    if options:
        p = Plan('Ordinary lines first' + (', liquid emotion last' if c else ''), start)
        hits = _build(x, p, options)
        left, removals = spare, 0
        if f:
            p.step(f'Use a Fracturing Orb on the four-line jewel: "{RULES["Fracturing Orb"]}" (PoE2DB text). It locks one of the '
                   f'four lines (a count of lines, not a rate). Needed: {x.label(f[0])}. If another line is locked, stop: '
                   f'"{RULES["Fractured Modifiers"]}" (PoE2DB).', 'Fracturing Orb', grade=3)
            p.links.append(url('Fractured Modifiers'))
            p.risk.append('A fracture can also come from the Reforging Bench (rule "mark", held). That origin is not modelled.')
        if c:
            removable = n + spare - bool(f)
            liquid(p, '', f'{removable} lines can be removed and {left} of them {"is" if left == 1 else "are"} disposable. That is a '
                   'count of lines, not a rate. Needed: a disposable line goes. If a kept line goes, stop: '
                   f'"{RULES["Crafted Modifiers"]}" (PoE2DB), so a second liquid emotion is not assumed.')
            left -= 1
            removals += 1
        if z:
            cranium(p, bool(f), left, n + spare - bool(f))
            removals += bool(f)
        close(p, f'{_plural(hits, "random addition")} must each land a needed line' +
              (', the Fracturing Orb must lock the right line' if f else '') +
              (f' and {_plural(removals, "random removal")} must take a disposable line' if removals else '') + '.')
    if c and not f and (n >= 2 or not options):
        # The liquid emotion on a two-line rare. The random removal can never reach a finished set of lines.
        p = Plan('Liquid emotion first, ordinary lines after', start)
        names = ' / '.join(x.want(m) for m in x.natural)
        p.step(f"Use an Orb of Transmutation: {x.rule('Orb of Transmutation')}. Needed: {names}. Stop on anything "
               'else and take a new normal base.', 'Orb of Transmutation', odds=x.odds('any', x.natural) if x.natural else None)
        p.step(f"Use a Regal Orb at one line: {x.rule('Regal Orb')}. Any second line will do, except one in the modifier "
               f'family of the crafted line ({c["row"]["family"]}): stop on that.', 'Regal Orb')
        liquid(p, ' now', 'One of the two lines is removed. If both were wanted, either branch keeps the route alive. If the '
               'second line was a stray, it must go. If a stray remains, stop and reassess. Recovery from that miss needs '
               'an extra roll and is outside this budget.')
        if n > 1:
            for i in range(1,n):
                p.step(f'Use an Exalted Orb ({i} of {n-1}). Hit one remaining line from {names}. '
                       'Stop on any other result. This path requires the liquid emotion to have kept a wanted line.',
                       'Exalted Orb', grade=2)
        if z:
            cranium(p, False)
        if options:
            p.risk.append(f'Compared with the liquid emotion last: the removal happens while the jewel holds two lines instead '
                          f'of {n + 1}, so it can never take a line of a finished set. Both orders need {_plural(n, "wanted addition")}.')
        close(p, f'{_plural(n, "random addition")} must each land a wanted line, and the liquid emotion must not leave a stray '
              'line that blocks a slot.')
    if not routes:
        reasons.append('No order of the modelled steps keeps the jewel within two prefixes and two suffixes.')
    return routes, reasons


# ---------------------------------------------------------------- the answer

def _partial(item, reason, extra=()):
    what = f"{item['rarity'].title()} {item['base']['name']}"
    level = f" · item level {item['ilvl']}" if item['ilvl'] else ''
    return dict(summary=f'{what}{level} · Partial result, no recipe. {reason}', warnings=list(extra), routes=[])


def _describe(x, found):
    notes = []
    for m in x.mods:
        notes.append('Read: ' + x.label(m) + '.')
    return notes


def _derive(c, item, with_odds=False):
    base, kind = item['base'], item['kind']
    if item['problem']:
        return _partial(item, item['problem'])
    if 'unidentified' in item['flags']:
        return _partial(item, 'The item is unidentified, so its lines are not known.')
    if item['slot'] is None:
        return _partial(item, 'The snapshot has no modifier table for this base, so no line can be checked against a pool. '
                              'Time-Lost and other special jewels roll from their own tables.')
    notes = []
    if kind == 'charm':
        got = [r['text'].casefold() for r in item['implicit']]
        if got != [(base['implicit'] or '').casefold()]:
            notes.append(f"The implicit lines do not equal the base record ({base['implicit']}). Check the Implicits count.")
    elif kind == 'flask' and item['implicit']:
        notes.append('A flask base has no implicit line in the base record, yet the text declares one.')
    elif kind == 'jewel' and item['implicit'] and 'corrupted' not in item['flags']:
        notes.append('The jewel has an implicit line but is not marked Corrupted. Its source is not modelled.')
    if item['rarity'] == 'unique':
        return _partial(item, 'A unique item does not roll from the class modifier table. No crafting sequence rebuilds it.', notes)
    if item['rarity'] == 'normal':
        if item['explicit']:
            return _partial(item, 'A normal item cannot carry explicit lines. Check the rarity line.', notes)
        x = Context(c, item, dict(rows=_table(c, item['slot'])), [])
        p = Plan('Find the base', f"Normal {base['name']}. Nothing to craft: it has no modifiers.")
        p.steps.append('Stop. Find the normal base as a drop or at a vendor. Any item level works for the base itself.')
        ok = _end_state(x, p)
        route = p.done('No explicit line to account for.' if ok else 'Partial. End state not reproduced.')
        return dict(summary=f"Normal {base['name']} · item level {item['ilvl']} · no modifiers to rebuild.", warnings=notes,
                    routes=[route])
    if not item['explicit']:
        return _partial(item, 'No explicit line was found in the text.', notes)
    if kind != 'jewel' and item['rarity'] == 'rare':
        return _partial(item, f'No rare {kind} is modelled: nothing in the snapshot says a Regal Orb accepts this class, and the '
                              'private SSF sample holds none.', notes)
    found = match(c, item)
    if found['unread'] or not found['readings']:
        for i, why in found['unread'].items():
            notes.append(f"Not read: \"{item['explicit'][i]['text']}\" · {why}.")
        for mods, why in found['illegal'][:3]:
            used = Counter(m['row']['side'] for m in mods)
            notes.append({'capacity': f"A reading exists only beyond capacity: {used['P']} prefixes and {used['S']} suffixes "
                                      f"against {_limits(item, mods)['P']} and {_limits(item, mods)['S']}.",
                          'family': 'A reading exists only with two lines of one modifier family, which cannot share an item.',
                          'crafted': 'A reading exists only with two crafted lines. PoE2DB: "' + RULES['Crafted Modifiers'] + '".'}[why])
        if found['unread']:
            notes.append('A line can fail to read when the tooltip merges two modifiers into one number, when a corruption '
                         'changed its value, or when its source is outside this snapshot.')
        routes = []
        over = [m for m, why in found['illegal'] if why == 'capacity']
        sides = Counter(m['row']['side'] for m in over[0]) if over else Counter()
        keep = min(sides['P'], 2) + min(sides['S'], 2)
        if (not found['unread'] and keep >= 2 and kind == 'jewel' and item['rarity'] == 'rare'
                and all(m['source'] == 'ordinary' for m in over[0])):
            x = Context(c, item, found, over[0])
            notes.extend(_describe(x, found))
            if (item['flags']=={'corrupted'} and keep==4 and len(x.mods)==5 and not item['implicit']
                    and all(m['row']['level']<=item['ilvl'] for m in x.mods)
                    and len({m['row']['family'] for m in x.mods})==5):
                # Enumerate which of the three same-side lines could be last.
                for last in x.mods:
                    if sides[last['row']['side']]!=3:continue
                    prior=Context(c,item,found,[m for m in x.mods if m is not last])
                    p=Plan('Corruption experiment · add '+last['row']['name'],f"Normal {base['name']}, item level {item['ilvl']}.")
                    _build(prior,p)
                    p.step('Last, use a Vaal Orb only on a spare with these four affixes. It would have to retain all four and add '
                           +x.label(last)+'. Stop after this one irreversible attempt.','Vaal Orb',grade=4)
                    p.links.append(CORRUPTION_GUIDE)
                    p.risk.append('A fifth explicit modifier is a reported corruption outcome. This exact result is unverified. A miss requires another jewel.')
                    routes.append(p.done('Every pasted explicit line accounted for only if the fifth modifier is added by corruption.'))
                if routes:
                    return dict(summary=f"Rare {base['name']} · five explicit modifiers · possible corruption orders",
                                routes=routes,warnings=notes)
            p = Plan('Partial precursor only', f"Normal {base['name']}, {x.level_gate(x.natural)}.")
            _build(x, p, target=keep)
            p.steps.append(f'Stop there. The pasted jewel shows {len(over[0])} lines. No pinned rule or pool row adds a line beyond '
                           'two prefixes and two suffixes. If a corruption outcome did it, that outcome is not documented here.')
            p.grade = 5
            p.risk.append(f'This rebuilds {keep} of the {len(over[0])} lines at most, never the pasted item.')
            routes.append(p.done(f'Partial. {keep} of {len(over[0])} lines at most. The source of the extra line is unknown.'))
        out = _partial(item, 'Not every explicit line fits the pinned tables and capacity.', notes)
        out['routes'] = routes
        return out
    routes, reasons = [], []
    readings = found['readings'][:3]
    if len(found['readings']) > 1:
        notes.append(f"{len(found['readings'])} readings fit the displayed values" +
                     (', the first three are shown' if len(found['readings']) > 3 else '') +
                     '. Check the modifier names in the advanced item description before spending.')
    for k, mods in enumerate(readings, 1):
        x = Context(c, item, found, mods)
        notes.extend(_describe(x, found))
        tagged = [m for m in mods if m['source'] != 'ordinary']
        if item['rarity'] == 'magic' and tagged:
            reasons.append('A crafted, desecrated or fractured line on a magic item. The rule text for those steps asks for a '
                           'rare item, so no sequence is offered.')
            continue
        got, why = (_magic_routes(x), []) if item['rarity'] == 'magic' else _jewel_routes(x)
        if with_odds and item['rarity']=='magic' and len(x.natural)==2 and got:
            from source_odds import magic_pair
            if not x.corrupted:got[0]['magic_pair']=magic_pair(c,item['slot'],x.ilvl,x.base['base_id'],[m['row'] for m in x.natural])
        for r in got:
            if len(readings) > 1:
                r['title'] = f'Reading {k} · ' + r['title']
            routes.append(r)
        reasons.extend(why)
        if x.unpinned:
            notes.append('No pinned tooltip text in this snapshot for: ' + ', '.join(dict.fromkeys(x.unpinned)) + '.')
            for r in got:
                r['grade'] = GRADES[max(GRADES.index(r['grade']), 3)]
    notes.extend(dict.fromkeys(reasons))
    if kind == 'jewel':
        notes.append('Capacity of two prefixes and two suffixes on a rare basic jewel, and one of each on a magic item, comes '
                     'from the pinned Path of Building item class. It is not pinned rule text.')
    else:
        notes.append('One prefix and one suffix on a magic item follows the pinned Augmentation hint ("up to two random '
                     'modifiers") and the Path of Building item class.')
    what = f"{item['rarity'].title()} {base['name']} · item level {item['ilvl']}"
    whole = [r for r in routes if r['result'].startswith('Every pasted explicit line')]
    if whole:
        state = (f'{_plural(len(item["explicit"]), "explicit line")} read. {_plural(len(whole), "sequence")} rebuild{"s" if len(whole) == 1 else ""} every line' +
                 (' and the corrupted state' if 'corrupted' in item['flags'] else '') + '. Compare starts, hits and stop rules.')
    else:
        state = 'Partial result, no recipe. The lines are read, but no modelled sequence reproduces the whole item.'
    return dict(summary=f'{what} · {state}', warnings=notes, routes=routes)


def derive(c, text, *, with_odds=False):
    """Routes for one flask, charm or basic jewel. None when the text is some other item."""
    item = read(c, text)
    if item is None:
        return None
    out = _derive(c, item, with_odds)
    for r in out['routes']:
        marks = r.pop('_marks')
        if with_odds and item['slot'] and item['ilvl']:
            from utility_odds import ledger
            r['ledger'] = ledger(c, item, r, marks)
    notes = item['warnings'] + out['warnings']
    try:
        from starts import snapshot
        patch = snapshot()['patch']
    except (OSError, ValueError, KeyError):
        patch = None
    if patch != PATCH:
        notes.append(f'The quoted rule text was read for patch {PATCH}. The snapshot now reports {patch or "no readable patch"}. '
                     'Hold every route until the text is read again.')
        for r in out['routes']:
            r['grade'] = GRADES[max(GRADES.index(r['grade']), 3)]
    if 'corrupted' in item['flags']:
        notes.append('Corrupted. The item cannot be modified again, so every route here is for a new base.')
    for flag in sorted(item['flags'] - {'corrupted'}):
        notes.append(f'Special state "{flag}" is not modelled.')
    if any(r['grade'] in GRADES[2:5] for r in out['routes']):
        notes.append(f'Text marked PoE2DB was read on {CHECKED} for patch {PATCH}. It is not in the pinned snapshot, so those '
                     'routes are projections, not released recipes.')
    notes.append("The base's ordinary drop level is not audited in this snapshot. Level requirements come from Path of "
                 'Building base data.')
    out['warnings'] = list(dict.fromkeys(notes + list(STANDING[1:] if with_odds else STANDING)))
    return out


if __name__ == '__main__':
    import argparse
    import sys
    from contextlib import closing
    from pathlib import Path
    from starts import connect
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('file', nargs='?', type=Path, help='item text, default standard input')
    args = parser.parse_args()
    raw = args.file.read_text(encoding='utf-8-sig') if args.file else sys.stdin.read()
    with closing(connect()) as db:
        print(json.dumps(derive(db, raw), ensure_ascii=False, indent=2))
