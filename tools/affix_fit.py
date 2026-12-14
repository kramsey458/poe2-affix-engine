"""Offline reverse reasoning: explain displayed explicit lines as ordinary affixes.

Read only. Standard library only. No network. Research aid, not a recipe.

API
    fit(conn, slot, ilvl, lines, *, node_budget=200000, max_explanations=200, line_groups=None)
        conn   sqlite3 connection to ice-shot.sqlite (only SELECTs on game_data)
        slot   plural slot name as stored in game_data.slot, e.g. 'Bows'
        ilvl   the actual item level (int 1..100). Not the "Requires Level"
               number and not a modifier level.
        lines  every explicit English stat line of the item, as displayed, with
               rolled numbers. Implicit, rune, socket, enchant, quality and
               corruption lines must be left out by the caller.
        line_groups  optional, one hashable per line. Lines with the same wording
               and value are interchangeable only inside one group (for example
               tagged and untagged copies of a line stay distinct).
    Returns a JSON-serializable dict with exactly three keys:
        status        'matched' | 'impossible' | 'no_match' | 'unsupported'
                      | 'truncated' | 'invalid_input'
        explanations  list of decompositions (see _explain)
        warnings      list of strings

Model (ordinary pool only, game_data.pool = 'normal')
    * A modifier can be on the item only if its modifier level <= item level.
    * At most one modifier per family (the game_data.family column).
    * Prefix and suffix capacity per slot (see capacity()).
    * Every stat of a chosen modifier must be one of the given lines, and every
      given line must be fully explained. A displayed number is the sum of the
      contributing modifiers' rolls; each stat rolls independently in its range.
    * Lines with the same wording are kept as separate lines (as advanced item
      text shows them). They are never merged or dropped.

'impossible' is returned only for slots in COVERED_SLOTS and only after a
complete search in which every line is a whole ordinary stat line of the slot
(a full ordinary effect, or one whole stat of a multi-stat ordinary effect).
Fragments, other slots' wordings and special-pool wordings are 'unsupported'. Elsewhere the same outcome is 'no_match'. Essence, desecrated, bloodmark,
corruption, rune and other special pools are never used to explain a line.
"""
import re
import sys
import json
import sqlite3
import argparse
from decimal import Decimal
from pathlib import Path

COVERED_SLOTS = frozenset({'Bows', 'Quivers'})  # rows cross-checked in `compared`
JEWEL_SLOTS = frozenset({'Ruby', 'Emerald', 'Sapphire', 'Diamond'})
ONE_PER_SIDE_SLOTS = frozenset({'Life_Flasks', 'Mana_Flasks', 'Charms'})
SIDE_NAMES = {'P': 'prefix', 'S': 'suffix'}
STATUSES = ('matched', 'impossible', 'no_match', 'unsupported', 'truncated', 'invalid_input')

NUM = r'[0-9]+(?:\.[0-9]+)?'
_effect_token = re.compile(r'\((-?' + NUM + r')\s*[–—-]\s*(-?' + NUM + r')\)|(' + NUM + r')')
_line_number = re.compile(NUM)
_line_range = re.compile(r'\(\s*-?' + NUM + r'\s*[–—−-]\s*-?' + NUM + r'\s*\)')
_source_tag = re.compile(
    r'\(\s*(implicit|rune|enchant|enchanted|crafted|fractured|desecrated|corrupted|'
    r'augmented|scourge|mutated|unrevealed)\s*\)\s*$', re.I)


def capacity(slot):
    """(prefix limit, suffix limit, verified). Bows and quivers follow the
    project's checked three-per-side rare rule. Other limits are assumptions."""
    if slot in JEWEL_SLOTS:
        return 2, 2, False
    if slot in ONE_PER_SIDE_SLOTS:
        return 1, 1, False
    return 3, 3, slot in COVERED_SLOTS


def _norm(text):
    return ' '.join(text.replace('−', '-').lower().split())


def parse_effect(effect):
    """Catalogue text -> (template, [(lo, hi), ...]). Ranges and plain numbers become '#'."""
    ranges = []

    def take(m):
        a, b, n = m.groups()
        lo, hi = Decimal(a or n), Decimal(b or n)
        if lo < 0 and hi <= 0:
            # A wholly negative range is displayed as "-N": keep the sign in the wording.
            ranges.append((min(-lo, -hi), max(-lo, -hi)))
            return '-#'
        ranges.append((min(lo, hi), max(lo, hi)))
        return '#'
    return _norm(_effect_token.sub(take, effect)), ranges


def parse_line(line):
    """Displayed item line -> (template, [value, ...])."""
    values = []

    def take(m):
        values.append(Decimal(m.group(0)))
        return '#'
    return _norm(_line_number.sub(take, line)), values


def _num(d):
    return int(d) if d == d.to_integral_value() else float(d)


def _segment(words, ranges, line_words, used=()):
    """All ways to split an effect template into whole given lines.
    Yields tuples of (line index, ranges for that line)."""
    if not words:
        if not ranges:
            yield ()
        return
    for i, lw in enumerate(line_words):
        if i in used or words[:len(lw)] != lw:
            continue
        k = sum(w.count('#') for w in lw)
        if k > len(ranges):
            continue
        for rest in _segment(words[len(lw):], ranges[k:], line_words, used + (i,)):
            yield ((i, tuple(ranges[:k])),) + rest


def _splits(words, universe, memo):
    """Can this word sequence be cut into whole known effect wordings?"""
    if not words:
        return True
    if words not in memo:
        memo[words] = False  # guards recursion; set True below when a cut works
        memo[words] = any(words[:n] in universe and _splits(words[n:], universe, memo)
                          for n in range(len(words), 0, -1))
    return memo[words]


_stat_start = re.compile(r'[+-]?#')


def _stat_lines(conn, rows):
    """Wordings a displayed line may have in this slot: a full ordinary effect, or
    one whole stat of a multi-stat ordinary effect. The catalogue does not mark
    where one stat ends, so a cut counts only if every piece of the effect is
    itself the full wording of some catalogued effect, or if one of two pieces is
    and both pieces start with a rolled number. A fragment such as
    "to accuracy rating" or another pool's shorter wording never qualifies."""
    full = {tuple(r['template'].split(' ')) for r in rows}
    universe = set(full)
    for (effect,) in conn.execute("SELECT DISTINCT effect FROM game_data WHERE effect IS NOT NULL"):
        universe.add(tuple(parse_effect(effect)[0].split(' ')))
    universe.discard(('',))
    allowed, memo = set(full), {}
    for words in full:
        for i in range(len(words)):
            for j in range(i + 1, len(words) + 1):
                piece = words[i:j]
                if piece in universe and piece not in allowed and _splits(words[:i], universe, memo) \
                        and _splits(words[j:], universe, memo):
                    allowed.add(piece)
        for i in range(1, len(words)):
            left, right = words[:i], words[i:]
            if (left in universe or right in universe) and _stat_start.match(left[0]) \
                    and _stat_start.match(right[0]):
                allowed.update((left, right))
    return {' '.join(w) for w in allowed}


def _load(conn, slot):
    """Ordinary rows of a slot. Identical records are collapsed with a count."""
    rows, index = [], {}
    for side, family, level, name, effect, source in conn.execute(
            "SELECT side,family,level,name,effect,source FROM game_data "
            "WHERE slot=? AND pool='normal' ORDER BY family,level,name,effect", (slot,)):
        key = (side, family, level, name, effect)
        if key in index:
            rows[index[key]]['records'] += 1
            continue
        template, ranges = parse_effect(effect or '')
        index[key] = len(rows)
        rows.append(dict(side=side, family=family, level=level, name=name, effect=effect,
                         source=source, template=template, ranges=ranges, records=1))
    return rows


def _build(rows, parsed, ilvl):
    """Group usable rows into families of options. ilvl None ignores levels."""
    line_words = [tuple(t.split(' ')) for t, _ in parsed]
    families = {}
    for r in rows:
        if r['side'] not in SIDE_NAMES or not isinstance(r['level'], int):
            continue
        if ilvl is not None and r['level'] > ilvl:
            continue
        for assignment in _segment(tuple(r['template'].split(' ')), tuple(r['ranges']), line_words):
            if any(len(rg) != len(parsed[i][1]) for i, rg in assignment):
                continue
            families.setdefault(r['family'], []).append((r, assignment))
    return sorted(families.items())


def _search(families, parsed, limits, node_budget, max_results, key=None):
    """Depth-first exact search. Returns (solutions, truncated).
    A solution is a tuple of (row, assignment). With key, solutions that share
    a key count once, so interchangeable copies do not use up max_results."""
    n = len(parsed)
    values = [v for _, v in parsed]
    zero = [[Decimal(0)] * len(v) for v in values]
    # reach[i][line][k]: most that families i.. can still add; can[i][line]: any of them touch it
    reach = [None] * (len(families) + 1)
    can = [None] * (len(families) + 1)
    reach[-1], can[-1] = [list(z) for z in zero], [False] * n
    for i in range(len(families) - 1, -1, -1):
        best, touch = [list(z) for z in zero], [False] * n
        for _, assignment in families[i][1]:
            for li, rg in assignment:
                touch[li] = True
                for k, (_, hi) in enumerate(rg):
                    best[li][k] = max(best[li][k], hi)
        reach[i] = [[a + b for a, b in zip(reach[i + 1][li], best[li])] for li in range(n)]
        can[i] = [can[i + 1][li] or touch[li] for li in range(n)]

    lo = [list(z) for z in zero]
    hi = [list(z) for z in zero]
    count = [0] * n
    whole = [[True] * len(v) for v in values]  # every contributing bound is an integer
    state = dict(nodes=0, truncated=False)
    chosen, solutions, keys = [], [], set()

    def feasible(i):
        for li in range(n):
            if not count[li] and not can[i][li]:
                return False
            for k, v in enumerate(values[li]):
                if lo[li][k] > v or hi[li][k] + reach[i][li][k] < v:
                    return False
        return True

    def complete():
        for li in range(n):
            if not count[li]:
                return False
            for k, v in enumerate(values[li]):
                if not lo[li][k] <= v <= hi[li][k]:
                    return False
                if whole[li][k] and v != v.to_integral_value():
                    return False
        return True

    def visit(i, used):
        if state['truncated']:
            return
        state['nodes'] += 1
        if state['nodes'] > node_budget:
            state['truncated'] = True
            return
        if not feasible(i):
            return
        if i == len(families):
            if complete():
                if key is not None:
                    k = key(tuple(chosen))
                    if k in keys:
                        return
                if len(solutions) >= max_results:
                    state['truncated'] = True
                    return
                if key is not None:
                    keys.add(k)
                solutions.append(tuple(chosen))
            return
        visit(i + 1, used)
        for row, assignment in families[i][1]:
            side = row['side']
            if limits is not None and used[side] >= limits[side]:
                continue
            saved = []
            for li, rg in assignment:
                saved.append((li, list(whole[li])))
                count[li] += 1
                for k, (a, b) in enumerate(rg):
                    lo[li][k] += a
                    hi[li][k] += b
                    if a != a.to_integral_value() or b != b.to_integral_value():
                        whole[li][k] = False
            chosen.append((row, assignment))
            visit(i + 1, dict(used, **{side: used[side] + 1}))
            chosen.pop()
            for (li, rg), (_, old) in zip(assignment, saved):
                count[li] -= 1
                whole[li] = old
                for k, (a, b) in enumerate(rg):
                    lo[li][k] -= a
                    hi[li][k] -= b
            if state['truncated']:
                return

    visit(0, {'P': 0, 'S': 0})
    return solutions, state['truncated']


def _ranks(rows):
    """(family, template) -> distinct modifier levels, highest first."""
    out = {}
    for r in rows:
        out.setdefault((r['family'], r['template']), set()).add(r['level'])
    return {k: sorted(v, reverse=True) for k, v in out.items()}


def _explain(solution, lines, parsed, slot, ilvl, limits, ranks):
    """One decomposition as plain data."""
    lo = [[Decimal(0)] * len(v) for _, v in parsed]
    hi = [[Decimal(0)] * len(v) for _, v in parsed]
    for _, assignment in solution:
        for li, rg in assignment:
            for k, (a, b) in enumerate(rg):
                lo[li][k] += a
                hi[li][k] += b
    mods, per_line, used = [], [[] for _ in lines], {'P': 0, 'S': 0}
    for row, assignment in sorted(solution, key=lambda x: (x[0]['side'], x[0]['family'])):
        used[row['side']] += 1
        levels = ranks[(row['family'], row['template'])]
        contributions = []
        for li, rg in assignment:
            value = parsed[li][1]
            possible = [[_num(max(a, value[k] - (hi[li][k] - b))), _num(min(b, value[k] - (lo[li][k] - a)))]
                        for k, (a, b) in enumerate(rg)]
            contributions.append(dict(
                line_index=li, line=lines[li],
                tier_range=[[_num(a), _num(b)] for a, b in rg],
                possible_roll=possible))
            per_line[li].append(row['family'])
        mods.append(dict(
            family=row['family'], side=SIDE_NAMES[row['side']], name=row['name'],
            mod_level=row['level'], effect=row['effect'], source=row['source'],
            tier=dict(rank_from_top=levels.index(row['level']) + 1,
                      rank_from_bottom=len(levels) - levels.index(row['level']),
                      tiers_in_family=len(levels),
                      tiers_at_item_level=sum(1 for x in levels if x <= ilvl)),
            catalogue_records=row['records'],
            contributions=contributions))
    return dict(
        slot=slot, item_level=ilvl,
        highest_mod_level=max(m['mod_level'] for m in mods),
        pool='normal',
        mods=mods,
        lines=[dict(line_index=i, line=lines[i], values=[_num(v) for v in parsed[i][1]],
                    families=per_line[i], merged=len(per_line[i]) > 1) for i in range(len(lines))],
        capacity=dict(prefixes_used=used['P'], prefix_limit=limits['P'], prefixes_open=limits['P'] - used['P'],
                      suffixes_used=used['S'], suffix_limit=limits['S'], suffixes_open=limits['S'] - used['S']),
        family_exclusivity=dict(
            rule='one modifier per family',
            occupied=[m['family'] for m in mods]))


def _key(solution, parsed, groups=None):
    """Identity of a decomposition. Lines with the same wording and value (and the
    same caller group) are interchangeable."""
    def ident(li):
        return (parsed[li][0], tuple(parsed[li][1]), repr(groups[li]) if groups else '')
    return tuple(sorted(
        (row['side'], row['family'], row['level'], row['name'], row['effect'],
         tuple(sorted(ident(li) for li, _ in assignment)))
        for row, assignment in solution))


def _special_notes(conn, slot, parsed, lines):
    """Warnings about special pools. They are reported, never used."""
    pools = [p for (p,) in conn.execute(
        "SELECT DISTINCT pool FROM game_data WHERE slot=? AND pool<>'normal' ORDER BY pool", (slot,))]
    notes = []
    if pools:
        notes.append('Ordinary pool only. Excluded special sources for %s: %s. Essence results can use '
                     'an ordinary family and are then indistinguishable from an ordinary roll.'
                     % (slot, ', '.join(pools)))
    hits = {}
    for pool, effect in conn.execute(
            "SELECT pool,effect FROM game_data WHERE slot=? AND pool<>'normal'", (slot,)):
        template, ranges = parse_effect(effect or '')
        for i, (t, values) in enumerate(parsed):
            if t == template and len(values) == len(ranges) and all(
                    a <= v <= b for v, (a, b) in zip(values, ranges)):
                hits.setdefault(i, set()).add(pool)
    for i in sorted(hits):
        notes.append('Line %d "%s" also literally matches a special-source record (%s). Not used here. '
                     'Check the source manually.' % (i, lines[i], ', '.join(sorted(hits[i]))))
    return notes


def fit(conn, slot, ilvl, lines, *, node_budget=200000, max_explanations=200, line_groups=None):
    def out(status, explanations=(), warnings=()):
        return dict(status=status, explanations=list(explanations), warnings=list(warnings))

    if isinstance(ilvl, bool) or not isinstance(ilvl, int) or not 1 <= ilvl <= 100:
        return out('invalid_input', warnings=['ilvl must be the actual item level, an integer from 1 to 100.'])
    if not isinstance(slot, str):
        return out('invalid_input', warnings=['slot must be a string such as "Bows".'])
    if isinstance(lines, (str, bytes)) or not isinstance(lines, (list, tuple)) \
            or not all(isinstance(x, str) for x in lines):
        return out('invalid_input', warnings=['lines must be a list of strings.'])
    for label, n in (('node_budget', node_budget), ('max_explanations', max_explanations)):
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            return out('invalid_input', warnings=['%s must be a positive integer.' % label])
    if line_groups is not None:
        if not isinstance(line_groups, (list, tuple)) or len(line_groups) != len(lines):
            return out('invalid_input', warnings=['line_groups must give one value per line.'])
        line_groups = [g for g, x in zip(line_groups, lines) if x.strip()]
    lines = [' '.join(x.split()) for x in lines if x.strip()]
    if not lines:
        return out('invalid_input', warnings=['No explicit line was given.'])
    if any(_line_range.search(x) for x in lines):
        return out('invalid_input', warnings=[
            'A line contains a range such as (10-20). Give the rolled values shown on the item.'])
    if any('#' in x for x in lines):
        return out('invalid_input', warnings=[
            'A line contains the placeholder "#". Give the rolled values shown on the item.'])
    if any(c.isdigit() and not c.isascii() for x in lines for c in x):
        return out('invalid_input', warnings=['A line contains digits that are not plain 0-9.'])

    slots = [s for (s,) in conn.execute("SELECT DISTINCT slot FROM game_data WHERE pool='normal' ORDER BY slot")]
    if slot not in slots:
        return out('unsupported', warnings=[
            'Slot "%s" has no ordinary rows. Known slots: %s.' % (slot, ', '.join(slots))])

    warnings = []
    tagged = [x for x in lines if _source_tag.search(x)]
    if tagged:
        return out('unsupported', warnings=[
            'Line marked as a special source, outside ordinary inference: "%s". Remove implicit, rune, '
            'enchant, crafted, fractured, desecrated and corrupted lines or handle them separately.' % x
            for x in tagged])

    parsed = [parse_line(x) for x in lines]
    rows = _load(conn, slot)
    special = _special_notes(conn, slot, parsed, lines)

    known = {r['template'] for r in rows}
    unknown = [i for i, (t, _) in enumerate(parsed) if t not in known]
    if unknown:
        known = _stat_lines(conn, rows)
        unknown = [i for i in unknown if parsed[i][0] not in known]
    if unknown:
        for i in unknown:
            warnings.append('Line %d "%s" has no wording match in the ordinary %s pool. It may be an implicit, '
                            'a special source, a different wording, a cut-off or wrapped line, or outside '
                            'this catalogue. Nothing is inferred about the item.' % (i, lines[i], slot))
        return out('unsupported', warnings=warnings + special)

    p_limit, s_limit, verified = capacity(slot)
    limits = {'P': p_limit, 'S': s_limit}
    covered = slot in COVERED_SLOTS
    if not verified:
        warnings.append('Capacity of %d prefixes and %d suffixes for %s is an assumption, not a checked rule.'
                        % (p_limit, s_limit, slot))
    if not covered:
        warnings.append('%s is outside declared coverage (%s). Generic matching only. A missing match does '
                        'not prove impossibility.' % (slot, ', '.join(sorted(COVERED_SLOTS))))
    seen = {}
    for i, (t, _) in enumerate(parsed):
        seen.setdefault(t, []).append(i)
    for t, idx in seen.items():
        if len(idx) > 1:
            warnings.append('Lines %s share the same wording. They are kept as separate displayed lines, each '
                            'explained on its own. Give one summed line if the item shows one.'
                            % ', '.join(map(str, idx)))

    ranks = _ranks(rows)
    key = lambda s: _key(s, parsed, line_groups)
    unique, truncated = _search(_build(rows, parsed, ilvl), parsed, limits, node_budget, max_explanations, key)
    explanations = [_explain(s, lines, parsed, slot, ilvl, limits, ranks) for s in unique]
    explanations.sort(key=lambda e: (len(e['mods']), [(m['side'], m['family'], -m['mod_level'], m['name'])
                                                     for m in e['mods']]))

    if truncated:
        warnings.append('Search stopped early (node budget %d, explanation cap %d). The %d listed '
                        'decompositions are valid but the list is incomplete. No impossibility follows.'
                        % (node_budget, max_explanations, len(explanations)))
        return out('truncated', explanations, warnings + special)
    if explanations:
        return out('matched', explanations, warnings + special)

    # No ordinary decomposition. Say which constraint blocks it, where that is decidable.
    relaxed_level, cut1 = _search(_build(rows, parsed, None), parsed, limits, node_budget, max_explanations)
    relaxed_cap, cut2 = _search(_build(rows, parsed, ilvl), parsed, None, node_budget, max_explanations)
    if relaxed_level and not cut1:
        need = min(max(r['level'] for r, _ in s) for s in relaxed_level)
        warnings.append('Within the capacity limits, the lines fit ordinary modifiers only at item level %d or '
                        'higher. Item level, modifier level and the "Requires Level" number are three different '
                        'values. Check that %d is the actual item level.' % (need, ilvl))
    elif relaxed_level:
        warnings.append('The lines can fit at a higher item level. The lowest such level was not determined '
                        '(search stopped early).')
    elif cut1:
        warnings.append('Whether a higher item level would fit was not determined (search stopped early).')
    if relaxed_cap:
        need = min((sum(r['side'] == 'P' for r, _ in s), sum(r['side'] == 'S' for r, _ in s)) for s in relaxed_cap)
        warnings.append('At item level %d, the lines fit only beyond capacity, e.g. %d prefixes and %d suffixes '
                        'against limits of %d and %d.%s' % (ilvl, need[0], need[1], p_limit, s_limit,
                        ' The search stopped early, so a smaller count may exist.' if cut2 else ''))
    elif cut2:
        warnings.append('Whether the lines fit beyond capacity was not determined (search stopped early).')
    if covered:
        warnings.append('Impossible only under these conditions: all explicit lines given and no others, '
                        'ordinary pool only, catalogue snapshot as stored, item level %d. A special source, '
                        'a missing line or a wrong item level can change the answer.' % ilvl)
        return out('impossible', warnings=warnings + special)
    return out('no_match', warnings=warnings + special)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    db = Path(__file__).resolve().parent.parent / 'ice-shot.sqlite'
    p = argparse.ArgumentParser(description='Explain explicit lines as ordinary affixes. Read only.')
    p.add_argument('slot')
    p.add_argument('ilvl', type=int, help='actual item level')
    p.add_argument('lines', nargs='+')
    a = p.parse_args()
    c = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)
    print(json.dumps(fit(c, a.slot, a.ilvl, a.lines), indent=1, ensure_ascii=False))
    c.close()
