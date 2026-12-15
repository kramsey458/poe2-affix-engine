import json
import sqlite3
import unittest
from itertools import combinations, product
from pathlib import Path

import affix_fit
from affix_fit import fit, parse_effect, parse_line, capacity

DB = Path(__file__).resolve().parent.parent / 'ice-shot.sqlite'
KEY = ['168% increased Physical Damage', 'Adds 8 to 15 Physical Damage', '+104 to Accuracy Rating']
PHYS = 'LocalPhysicalDamagePercent'
HYBRID = 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating'
FLAT = 'PhysicalDamage'
ACC = 'IncreasedAccuracy'
LIGHT = 'LightRadiusAndAccuracy'


def shape(result):
    """Each explanation as a sorted tuple of (family, mod level)."""
    return sorted(tuple(sorted((m['family'], m['mod_level']) for m in e['mods'])) for e in result['explanations'])


def brute(conn, slot, ilvl, lines, limits=(3, 3)):
    """Independent check for single-number-per-word bow lines. Splits each
    catalogue effect on the known line wordings, then tries every family subset."""
    want = {}
    for line in lines:
        t, v = parse_line(line)
        want[t] = v
    fams = {}
    for side, family, level, effect in conn.execute(
            "select side,family,level,effect from game_data where slot=? and pool='normal' and level<=?",
            (slot, ilvl)):
        t, ranges = parse_effect(effect)
        parts, rest, ok = {}, t, True
        while rest:
            for w in sorted(want, key=len, reverse=True):
                if rest == w or rest.startswith(w + ' '):
                    k = w.count('#')
                    parts[w], ranges, rest = ranges[:k], ranges[k:], rest[len(w):].strip()
                    break
            else:
                ok = False
                break
        if ok:
            fams.setdefault(family, []).append((side, level, parts))
    names, out = sorted(fams), []
    for n in range(1, len(names) + 1):
        for subset in combinations(names, n):
            for pick in product(*(fams[f] for f in subset)):
                if sum(p[0] == 'P' for p in pick) > limits[0] or sum(p[0] == 'S' for p in pick) > limits[1]:
                    continue
                good = True
                for w, values in want.items():
                    got = [p[2][w] for p in pick if w in p[2]]
                    if not got:
                        good = False
                        break
                    for k, v in enumerate(values):
                        if not sum(g[k][0] for g in got) <= v <= sum(g[k][1] for g in got):
                            good = False
                if good:
                    out.append(tuple(sorted((f, p[1]) for f, p in zip(subset, pick))))
    return sorted(out)


class TestAffixFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def bow(self, ilvl, lines, **kw):
        r = fit(self.c, 'Bows', ilvl, lines, **kw)
        self.assertEqual(set(r), {'status', 'explanations', 'warnings'})
        self.assertIn(r['status'], affix_fit.STATUSES)
        self.assertTrue(all(isinstance(w, str) for w in r['warnings']))
        self.assertEqual(json.loads(json.dumps(r)), r)
        return r

    # --- key case -----------------------------------------------------------
    def test_key_case_is_derived(self):
        r = self.bow(58, KEY)
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(shape(r), brute(self.c, 'Bows', 58, KEY))
        self.assertEqual(shape(r), [((HYBRID, 54), (PHYS, 46), (FLAT, 16)), ((HYBRID, 54), (PHYS, 46), (FLAT, 33))])
        for e in r['explanations']:
            mods = {m['family']: m for m in e['mods']}
            self.assertEqual({m['side'] for m in e['mods']}, {'prefix'})
            self.assertEqual(e['capacity']['prefixes_used'], 3)
            self.assertEqual(e['capacity']['prefixes_open'], 0)
            self.assertEqual(e['capacity']['suffixes_open'], 3)
            self.assertEqual(sorted(e['family_exclusivity']['occupied']), sorted(mods))
            self.assertEqual((e['item_level'], e['highest_mod_level']), (58, 54))
            pure = mods[PHYS]['contributions'][0]
            self.assertEqual((pure['tier_range'], pure['possible_roll']), ([[110, 134]], [[114, 123]]))
            hyb = {c['line_index']: c for c in mods[HYBRID]['contributions']}
            self.assertEqual(hyb[0]['possible_roll'], [[45, 54]])
            self.assertEqual(hyb[2]['possible_roll'], [[104, 104]])
            self.assertEqual(mods[FLAT]['contributions'][0]['possible_roll'], [[8, 8], [15, 15]])
            merged = {x['line_index']: x for x in e['lines']}
            self.assertTrue(merged[0]['merged'])
            self.assertEqual(sorted(merged[0]['families']), sorted([PHYS, HYBRID]))
            self.assertFalse(merged[2]['merged'])
            self.assertEqual(mods[PHYS]['tier']['rank_from_top'], 4)
            self.assertEqual(mods[PHYS]['tier']['tiers_at_item_level'], 5)

    def test_key_case_rolls_stay_inside_tiers_and_sum(self):
        for e in self.bow(58, KEY)['explanations']:
            lo, hi = {}, {}
            for m in e['mods']:
                for c in m['contributions']:
                    for k, ((a, b), (x, y)) in enumerate(zip(c['tier_range'], c['possible_roll'])):
                        self.assertTrue(a <= x <= y <= b)
                        lo[c['line_index'], k] = lo.get((c['line_index'], k), 0) + x
                        hi[c['line_index'], k] = hi.get((c['line_index'], k), 0) + y
            for line in e['lines']:
                for k, v in enumerate(line['values']):
                    self.assertTrue(lo[line['line_index'], k] <= v <= hi[line['line_index'], k])

    def test_line_order_does_not_matter(self):
        self.assertEqual(shape(self.bow(58, KEY)), shape(self.bow(58, KEY[::-1])))

    def test_item_level_is_not_requirement_or_mod_level(self):
        # 54 is the highest modifier level needed. Any item level from 54 works, 53 does not.
        self.assertEqual(self.bow(54, KEY)['status'], 'matched')
        r = self.bow(53, KEY)
        self.assertEqual((r['status'], r['explanations']), ('impossible', []))
        self.assertTrue(any('item level 54 or higher' in w and 'Requires Level' in w for w in r['warnings']))
        self.assertTrue(any('4 prefixes' in w for w in r['warnings']))
        # Tribal Bow requires level 50. Using that number as the item level must not match.
        self.assertEqual(self.bow(50, KEY)['status'], 'impossible')
        # More choices open at a higher item level, none uses a level above it.
        r = self.bow(82, KEY)
        self.assertEqual(shape(r), brute(self.c, 'Bows', 82, KEY))
        self.assertGreater(len(r['explanations']), 2)
        self.assertTrue(all(m['mod_level'] <= 82 for e in r['explanations'] for m in e['mods']))

    # --- single families ----------------------------------------------------
    def test_pure_accuracy(self):
        r = self.bow(58, ['+104 to Accuracy Rating'])
        self.assertEqual(shape(r), [((ACC, 26),)])
        e = r['explanations'][0]
        self.assertEqual(e['capacity']['prefixes_open'], 2)
        self.assertEqual(e['mods'][0]['contributions'][0]['possible_roll'], [[104, 104]])
        # Hybrid and light radius accuracy need their partner line, so they are not offered.
        self.assertNotIn(HYBRID, json.dumps(r['explanations']))
        self.assertNotIn(LIGHT, json.dumps(r['explanations']))

    def test_pure_physical_needs_item_level(self):
        self.assertEqual(self.bow(58, ['168% increased Physical Damage'])['status'], 'impossible')
        self.assertEqual(shape(self.bow(75, ['168% increased Physical Damage'])), [((PHYS, 75),)])
        self.assertEqual(self.bow(74, ['168% increased Physical Damage'])['status'], 'impossible')

    def test_flat_physical_overlap(self):
        self.assertEqual(shape(self.bow(58, ['Adds 8 to 15 Physical Damage'])), [((FLAT, 16),), ((FLAT, 33),)])
        self.assertEqual(shape(self.bow(20, ['Adds 8 to 15 Physical Damage'])), [((FLAT, 16),)])
        self.assertEqual(shape(self.bow(58, ['Adds 6 to 11 Physical Damage'])), [((FLAT, 8),), ((FLAT, 16),)])
        # 8 fits Honed but 10 is below its maximum-damage range, and 5 fits no tier with 16.
        self.assertEqual(shape(self.bow(58, ['Adds 8 to 22 Physical Damage'])), [])
        self.assertEqual(self.bow(58, ['Adds 5 to 16 Physical Damage'])['status'], 'impossible')

    def test_merged_accuracy_with_light_radius_suffix(self):
        lines = ['+115 to Accuracy Rating', '15% increased Light Radius']
        r = self.bow(58, lines)
        self.assertEqual(shape(r), brute(self.c, 'Bows', 58, lines))
        self.assertEqual(shape(r), [((ACC, 13), (LIGHT, 30)), ((ACC, 18), (LIGHT, 30))])
        want = {13: ([[55, 60]], [[55, 60]]), 18: ([[61, 74]], [[41, 54]])}
        for e in r['explanations']:
            self.assertEqual((e['capacity']['prefixes_used'], e['capacity']['suffixes_used']), (1, 1))
            mods = {m['family']: m for m in e['mods']}
            light = {c['line_index']: c['possible_roll'] for c in mods[LIGHT]['contributions']}
            self.assertEqual((mods[ACC]['contributions'][0]['possible_roll'], light[0]), want[mods[ACC]['mod_level']])
            self.assertEqual(light[1], [[15, 15]])
        # The light radius value pins the suffix tier.
        self.assertEqual(self.bow(58, ['+115 to Accuracy Rating', '10% increased Light Radius'])['status'], 'matched')
        self.assertEqual(self.bow(58, ['15% increased Light Radius'])['status'], 'impossible')

    def test_three_way_accuracy_merge(self):
        lines = ['60% increased Physical Damage', '+250 to Accuracy Rating', '15% increased Light Radius']
        r = self.bow(60, lines)
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(shape(r), brute(self.c, 'Bows', 60, lines))
        self.assertTrue(any({ACC, HYBRID, LIGHT} <= set(e['family_exclusivity']['occupied'])
                            for e in r['explanations']))

    def test_family_exclusivity(self):
        # 300% would need two pure physical tiers. One per family forbids it.
        r = self.bow(100, ['300% increased Physical Damage'])
        self.assertEqual(r['status'], 'impossible')
        for e in self.bow(100, KEY)['explanations']:
            fams = [m['family'] for m in e['mods']]
            self.assertEqual(len(fams), len(set(fams)))

    # --- suffix counts ------------------------------------------------------
    def test_three_suffixes(self):
        lines = ['+20 to Dexterity', '12% increased Attack Speed', '+2 to Level of all Projectile Skills']
        r = self.bow(58, lines)
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(len(r['explanations']), 1)
        cap = r['explanations'][0]['capacity']
        self.assertEqual((cap['suffixes_used'], cap['suffixes_open'], cap['prefixes_open']), (3, 0, 3))
        self.assertEqual({m['side'] for m in r['explanations'][0]['mods']}, {'suffix'})

    def test_four_suffixes_exceed_bow_capacity(self):
        lines = ['+20 to Dexterity', '12% increased Attack Speed', '+2 to Level of all Projectile Skills',
                 '30% increased Critical Hit Chance']
        r = self.bow(58, lines)
        self.assertEqual(r['status'], 'impossible')
        self.assertTrue(any('0 prefixes and 4 suffixes' in w for w in r['warnings']))

    def test_full_item_from_recorded_sample(self):
        # Lines of an ilvl 71 Heavy Bow in the gear table, with its two rune lines left out.
        lines = ['83% increased Physical Damage', '+53 to Accuracy Rating', 'Adds 15 to 21 Physical Damage',
                 '15% reduced Attribute Requirements', '+8 to Dexterity', 'Gain 48 Life per enemy killed']
        r = self.bow(71, lines)
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(shape(r), brute(self.c, 'Bows', 71, lines))
        ranks = [{m['family']: m['tier']['rank_from_top'] for m in e['mods']} for e in r['explanations']]
        self.assertTrue(any(x[PHYS] == 7 and x[HYBRID] == 6 for x in ranks))  # shown as T7 and T6 in the sample
        for e in r['explanations']:
            self.assertEqual((e['capacity']['prefixes_used'], e['capacity']['suffixes_used']), (3, 3))

    # --- special sources and unsupported input -------------------------------
    def test_special_sources_are_not_used(self):
        # +150 is a rune or soul core value. The ordinary pool at item level 20 cannot give it.
        r = self.bow(20, ['+150 to Accuracy Rating'])
        self.assertEqual((r['status'], r['explanations']), ('impossible', []))
        self.assertTrue(any('socketable' in w and 'Not used' in w for w in r['warnings']))
        self.assertTrue(any('item level 36 or higher' in w for w in r['warnings']))
        pools = {p for (p,) in self.c.execute("select distinct pool from game_data where slot='Bows'")} - {'normal'}
        special = {(n, e) for n, e in self.c.execute(
            "select name,effect from game_data where slot='Bows' and pool<>'normal'")}
        normal = {(n, e) for n, e in self.c.execute(
            "select name,effect from game_data where slot='Bows' and pool='normal'")}
        self.assertTrue(pools)
        for lines, ilvl in [(KEY, 58), (KEY, 100), (['+150 to Accuracy Rating'], 100),
                            (['+300 to Accuracy Rating'], 70)]:
            r = self.bow(ilvl, lines)
            self.assertTrue(any('Excluded special sources' in w for w in r['warnings']))
            for e in r['explanations']:
                self.assertEqual(e['pool'], 'normal')
                for m in e['mods']:
                    self.assertIn((m['name'], m['effect']), normal)
                    self.assertNotIn((m['name'], m['effect']), special - normal)

    def test_essence_lookalike_is_flagged(self):
        r = self.bow(70, ['+300 to Accuracy Rating'])
        self.assertEqual(shape(r), [((ACC, 58),)])
        self.assertTrue(any('essence' in w and 'Line 0' in w for w in r['warnings']))

    def test_unsupported(self):
        for lines in [KEY + ['Targets can be affected by +1 of your Poisons at the same time'],
                      ['20% increased Physical Damage (rune)'],
                      ['+104 to Accuracy Rating (implicit)'],
                      KEY + ['Gain 18% of Damage as Extra Physical Damage'],
                      ['+40 to maximum Life']]:
            r = self.bow(58, lines)
            self.assertEqual((r['status'], r['explanations']), ('unsupported', []), lines)
            self.assertTrue(r['warnings'])
        self.assertEqual(fit(self.c, 'Crossbows', 58, KEY)['status'],'matched')
        r = fit(self.c, 'NonexistentPool', 58, KEY)
        self.assertEqual(r['status'], 'unsupported')
        self.assertIn('Bows', r['warnings'][0])

    def test_invalid_input(self):
        for ilvl in [0, 101, 58.0, '58', None, True]:
            self.assertEqual(fit(self.c, 'Bows', ilvl, KEY)['status'], 'invalid_input')
        for lines in [[], [''], 'x', None, [5], ['(10-20)% increased Physical Damage'],
                      ['(110—134)% increased Physical Damage']]:
            self.assertEqual(fit(self.c, 'Bows', 58, lines)['status'], 'invalid_input', lines)
        self.assertEqual(fit(self.c, 7, 58, KEY)['status'], 'invalid_input')

    def test_whitespace_and_case(self):
        self.assertEqual(shape(self.bow(58, ['  +104   to accuracy rating ', ''])), [((ACC, 26),)])

    # --- truncation ---------------------------------------------------------
    def test_truncation_is_reported(self):
        full = self.bow(82, KEY)
        r = self.bow(82, KEY, max_explanations=1)
        self.assertEqual(r['status'], 'truncated')
        self.assertEqual(len(r['explanations']), 1)
        self.assertIn(shape(r)[0], shape(full))
        self.assertTrue(any('incomplete' in w for w in r['warnings']))
        r = self.bow(58, KEY, node_budget=3)
        self.assertEqual((r['status'], r['explanations']), ('truncated', []))
        self.assertTrue(any('No impossibility follows' in w for w in r['warnings']))
        self.assertEqual(self.bow(53, KEY, node_budget=3)['status'], 'truncated')

    # --- multiplicity -------------------------------------------------------
    def test_same_wording_lines_stay_separate(self):
        # Advanced text can show both physical contributions on their own lines.
        lines = ['120% increased Physical Damage', '48% increased Physical Damage',
                 '+104 to Accuracy Rating', 'Adds 8 to 15 Physical Damage']
        r = self.bow(58, lines)
        self.assertEqual(shape(r), shape(self.bow(58, KEY)))
        self.assertTrue(any('share the same wording' in w for w in r['warnings']))
        for e in r['explanations']:
            mods = {m['family']: m for m in e['mods']}
            self.assertEqual(mods[PHYS]['contributions'][0]['line_index'], 0)
            self.assertEqual(mods[PHYS]['contributions'][0]['possible_roll'], [[120, 120]])
            self.assertEqual({c['line_index'] for c in mods[HYBRID]['contributions']}, {1, 2})
            self.assertEqual(len(e['lines']), 4)
            self.assertFalse(any(x['merged'] for x in e['lines']))
        # Two separate pure-range lines need two modifiers of one family.
        self.assertEqual(self.bow(58, ['120% increased Physical Damage', '115% increased Physical Damage'])['status'],
                         'impossible')
        # Identical twin lines are not collapsed into one.
        self.assertEqual(self.bow(58, ['+104 to Accuracy Rating', '+104 to Accuracy Rating'])['status'], 'impossible')

    def test_catalogue_multiplicity(self):
        c = sqlite3.connect(':memory:')
        c.execute('create table game_data (slot,pool,side,family,level INTEGER,db_raw_untrusted,name,effect,tags,source)')
        rows = [('P', 'A', 1, 'a1', '+(1—5) to Foo'), ('P', 'A', 1, 'a1', '+(1—5) to Foo'),
                ('P', 'A', 1, 'a1b', '+(1—5) to Foo'), ('P', 'A', 9, 'a2', '+(6—9) to Foo'),
                ('S', 'B', 1, 'b1', '+(1—5) to Foo (2—3)% more Bar'),
                ('S', 'C', 1, 'c1', 'Leeches (6—6.9)% of Baz'),
                ('P', 'D', 1, 'd1', 'Has Qux')]
        c.executemany("insert into game_data values('Bows','normal',?,?,?,'',?,?,'','src')", rows)
        c.execute("insert into game_data values('Bows','essence','P','A',1,'','Essence','+(50—60) to Foo','','src')")
        r = fit(c, 'Bows', 5, ['+3 to Foo'])
        # The repeated identical record is one modifier with a count. The differently named one stays.
        self.assertEqual(sorted((m['name'], m['catalogue_records']) for e in r['explanations'] for m in e['mods']),
                         [('a1', 2), ('a1b', 1)])
        self.assertEqual(fit(c, 'Bows', 5, ['+55 to Foo'])['status'], 'impossible')
        r = fit(c, 'Bows', 5, ['+8 to Foo', '2% more Bar'])
        self.assertEqual(len(r['explanations']), 2)
        self.assertEqual(r['explanations'][0]['mods'][0]['contributions'][0]['possible_roll'], [[3, 5]])
        self.assertEqual(fit(c, 'Bows', 5, ['Leeches 6.5% of Baz'])['status'], 'matched')
        self.assertEqual(fit(c, 'Bows', 5, ['Leeches 7% of Baz'])['status'], 'impossible')
        self.assertEqual(fit(c, 'Bows', 5, ['+3.5 to Foo'])['status'], 'impossible')
        self.assertEqual(fit(c, 'Bows', 5, ['Has Qux'])['status'], 'matched')
        c.close()

    # --- other slots --------------------------------------------------------
    def test_generic_slot_single_family(self):
        r = fit(self.c, 'Rings', 71, ['+74 to maximum Life'])
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(json.loads(json.dumps(r)), r)
        self.assertTrue(any('outside declared coverage' in w for w in r['warnings']))
        for e in r['explanations']:
            self.assertTrue(all(m['mod_level'] <= 71 for m in e['mods']))
        r = fit(self.c, 'Rings', 1, ['+74 to maximum Life'])
        self.assertEqual((r['status'], r['explanations']), ('no_match', []))  # never 'impossible' off coverage

    def test_quiver_is_covered(self):
        r = fit(self.c, 'Quivers', 73, ['+74 to Accuracy Rating', '+30 to Dexterity'])
        self.assertEqual(r['status'], 'matched')
        self.assertEqual(fit(self.c, 'Quivers', 1, ['+74 to Accuracy Rating'])['status'], 'impossible')

    def test_capacity_table(self):
        self.assertEqual(capacity('Bows'), (3, 3, True))
        self.assertEqual(capacity('Quivers'), (3, 3, True))
        self.assertEqual(capacity('Rings'), (3, 3, False))
        self.assertEqual(capacity('Ruby'), (2, 2, False))
        self.assertEqual(capacity('Charms'), (1, 1, False))

    def test_every_single_bow_tier_round_trips(self):
        # Each ordinary bow row, at its minimum and maximum roll, must be recovered at its own level.
        n = 0
        for family, level, effect in self.c.execute(
                "select family,level,effect from game_data where slot='Bows' and pool='normal'"):
            template, ranges = parse_effect(effect)
            if family in (HYBRID, LIGHT):
                continue
            for pick in (0, 1):
                it = iter(ranges)
                line = ''.join(str(next(it)[pick]) if ch == '#' else ch for ch in template)
                r = fit(self.c, 'Bows', level, [line])
                self.assertEqual(r['status'], 'matched', line)
                self.assertIn(((family, level),), shape(r), line)
                n += 1
        self.assertGreater(n, 200)

    def test_fragments_and_foreign_wordings_are_unsupported(self):
        # Another pool's or slot's shorter wording, and cut-off text, never reach 'impossible'.
        for slot, lines in [('Quivers', ['20% increased Damage']), ('Quivers', ['30% increased Critical Hit Chance']),
                            ('Bows', ['20% increased Elemental Damage']), ('Bows', ['Physical Damage']),
                            ('Rings', ['Adds 10 to 20 Cold Damage']), ('Bows', ['+104', 'to Accuracy Rating'])]:
            self.assertEqual(fit(self.c, slot, 58, lines)['status'], 'unsupported', lines)
        # A whole stat of a hybrid is still a line.
        self.assertEqual(self.bow(58, ['+115 to Accuracy Rating', '15% increased Light Radius'])['status'], 'matched')

    def test_input_validation(self):
        for lines in (['+# to Accuracy Rating'], ['+\u0661\u0660\u0664 to Accuracy Rating'],
                      ['(10\u221220)% increased Physical Damage']):
            self.assertEqual(self.bow(58, lines)['status'], 'invalid_input', lines)
        for bad in (0, None, True, 2.5):
            self.assertEqual(self.bow(58, KEY, max_explanations=bad)['status'], 'invalid_input')
            self.assertEqual(self.bow(58, KEY, node_budget=bad)['status'], 'invalid_input')
        self.assertEqual(self.bow(58, KEY, line_groups=[1])['status'], 'invalid_input')

    def test_copies_do_not_use_up_the_cap(self):
        acc = '+50 to Accuracy Rating'
        r = self.bow(82, [acc] * 3 + ['75% increased Physical Damage', '15% increased Light Radius'], max_explanations=6)
        self.assertEqual((r['status'], len(r['explanations'])), ('matched', 2))
        r = self.bow(82, [acc] * 2 + ['115% increased Physical Damage', '15% increased Light Radius'], max_explanations=4)
        self.assertEqual((r['status'], len(r['explanations'])), ('truncated', 4))
        # Copies in different caller groups are different lines.
        lines = [acc] * 2 + ['75% increased Physical Damage', '15% increased Light Radius']
        plain, split = self.bow(58, lines), self.bow(58, lines, line_groups=[True, False, False, False])
        self.assertGreater(len(split['explanations']), len(plain['explanations']))

    def test_relaxation_notes_stay_honest(self):
        r = self.bow(58, ['120% increased Physical Damage', '+200 to Accuracy Rating', '10% increased Light Radius',
                          'Adds 8 to 15 Physical Damage', 'Adds 4 to 7 Fire Damage', 'Adds 3 to 6 Cold Damage'],
                     max_explanations=1)
        self.assertTrue(any('beyond capacity' in w and 'smaller count may exist' in w for w in r['warnings']))
        r = self.bow(1, KEY, node_budget=15)
        self.assertTrue(any('higher item level' in w and 'not determined' in w for w in r['warnings']))

    def test_negative_special_range_is_noted(self):
        r = fit(self.c, 'Rings', 70, ['Enemies in your Storms have -20% to all Elemental Resistances'])
        self.assertTrue(any('bloodmark' in w for w in r['warnings']))

    def test_database_is_not_written(self):
        before = self.c.total_changes
        self.bow(58, KEY)
        self.assertEqual(self.c.total_changes, before)


if __name__ == '__main__':
    unittest.main()
