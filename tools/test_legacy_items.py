"""Recreate reads an item of an older patch whole, says so once, and never stacks reader remarks.

Fixtures are single items in public text formats. No character export is stored here.
"""
import json
import re
import unittest
from collections import Counter
from contextlib import closing

import legacy
import source_plan
from item_reader import implicit_matches, rune_ok
from starts import connect
from whole_item import clipboard_text, reverse_item

# A bow from the Runes of Aldur league (game version 0.5), as Path of Building exports it.
STINGER_POB = """Rarity: RARE
Hypnotic Stinger
Obliterator Bow
Unique ID: 0000000000000000000000000000000000000000000000000000000000000000
Item Level: 80
Quality: 20
Sockets: S S
Rune: Countess Seske's Rune of Archery
Rune: Saqawal's Rune of the Sky
LevelReq: 78
Implicits: 3
{enchant}{rune}Bow Attacks fire an additional Arrow
{enchant}{rune}Gain 5% of Damage as Extra Damage of all Elements
50% reduced Projectile Range
160% increased Physical Damage
Adds 31 to 48 Physical Damage
30% reduced Attribute Requirements
+2 to Level of all Projectile Skills
{desecrated}68% increased Physical Damage
{desecrated}+153 to Accuracy Rating
{crafted}+3.76% to Critical Hit Chance"""

# The same bow as poe.ninja's Copy button writes it: no item class, no rune names, and the tag of a
# modifier with two lines on its last line only.
STINGER_NINJA = """Rarity: Rare
Hypnotic Stinger
Obliterator Bow
--------
Quality: +20% (augmented)
Physical Damage: 366-642 (augmented)
Critical Hit Chance: 8.76% (augmented)
Attacks per Second: 1.10
--------
Requires: Level 78, 114 Dex
--------
Sockets: S S
--------
Item Level: 80
--------
Bow Attacks fire an additional Arrow (rune)
Gain 5% of Damage as Extra Damage of all Elements (rune)
--------
50% reduced Projectile Range (implicit)
--------
160% increased Physical Damage
Adds 31 to 48 Physical Damage
30% reduced Attribute Requirements
+2 to Level of all Projectile Skills
68% increased Physical Damage
+153 to Accuracy Rating (desecrated)
+3.76% to Critical Hit Chance (crafted)
"""

# The 1.0.0b bow of the same name: new implicit, and the Essence now gives increased critical hit chance.
STINGER_NOW = """Rarity: RARE
Test Bow
Obliterator Bow
Item Level: 80
Implicits: 1
Bow Rain Skills fire 50% increased number of Projectiles
160% increased Physical Damage
Adds 31 to 48 Physical Damage
30% reduced Attribute Requirements
+2 to Level of all Projectile Skills
{crafted}40% increased Critical Hit Chance"""

_RANGE = re.compile(r'\((-?\d+(?:\.\d+)?)[-—](-?\d+(?:\.\d+)?)\)')


def _middle(text):
    def value(m):
        a, b = m[1], m[2]
        if '.' in a or '.' in b:
            return ('%.2f' % ((float(a) + float(b)) / 2)).rstrip('0').rstrip('.')
        return str((int(a) + int(b)) // 2)
    return _RANGE.sub(value, text)


def _one_line(effect):
    rest = re.sub(r'^Adds \S+ to \S+ ', 'Adds ', re.sub(r' to \(?\d', ' to#', effect))
    return not re.search(r'\S (?=[+-]?\(?\d)', rest)


def synthetic(c, base, ilvl=82):
    """A rare pre-1.0 item of this base: two prefixes and two suffixes, the pre-1.0-only tiers first."""
    slot = base['slot']
    now = {tuple(r) for r in c.execute("select side,name,level,effect from game_data where slot=? and pool='normal'", (slot,))}
    old = [tuple(r) for r in c.execute("select side,family,name,level,effect from legacy_data where slot=? and "
                                       "pool='normal' and level<=? order by level desc", (slot, ilvl))]
    picks, families, sides = [], set(), Counter()
    for side, family, name, level, effect in sorted(old, key=lambda r: ((r[0], r[2], r[3], r[4]) in now, -r[3])):
        if family in families or sides[side] >= 2 or not _one_line(effect):
            continue
        families.add(family)
        sides[side] += 1
        picks.append(effect)
    implicit = [re.sub(r'Level \((\d+)-(\d+)\)', lambda m: 'Level ' + m[2], t) if t.startswith('Grants Skill')
                else _middle(t) for t in base['implicit']]
    return '\n'.join(['Rarity: RARE', 'Test Item', base['name'], f'Item Level: {ilvl}', f'Implicits: {len(implicit)}']
                     + implicit + [_middle(t) for t in picks])


class Stinger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with closing(connect()) as c:
            cls.pob = reverse_item(c, STINGER_POB)
            cls.ninja = reverse_item(c, STINGER_NINJA)

    def test_both_formats_read_whole_without_blockers(self):
        for out in (self.pob, self.ninja):
            data = out['reconstruction']
            self.assertTrue(data['complete'])
            self.assertEqual(out['warnings'], [])
            self.assertEqual(data['unresolved'], [])
            self.assertEqual(data['era']['id'], 'pre-1.0')
            self.assertEqual(len(data['readings']), 2)  # Tempered T2 or Flaring T1 for Adds 31 to 48
            json.dumps(out, allow_nan=False)

    def test_every_modifier_has_its_source(self):
        for out in (self.pob, self.ninja):
            mods = {m['name']: m for m in out['routes'][0]['source_mods']}
            self.assertEqual(set(mods), {'Tyrannical', 'Tempered', "Emperor's", 'of the Sharpshooter', 'of the Skilled',
                                         'Greater Essence of Seeking'})
            essence = mods['Greater Essence of Seeking']
            self.assertEqual((essence['pool'], essence['tags'], essence['lines']),
                             ('essence', ['crafted'], ['+3.76% to Critical Hit Chance']))
            self.assertIn('Greater Essence of Seeking, used on the magic item', essence['origin'])
            self.assertEqual(essence['legacy']['kind'], 'changed')
            hybrid = mods["Emperor's"]
            self.assertEqual(hybrid['tags'], ['desecrated'])
            self.assertEqual(hybrid['lines'], ['68% increased Physical Damage', '+153 to Accuracy Rating'])
            self.assertIn('Preserved Jawbone', hybrid['origin'])
            self.assertIn('Ordinary prefix', mods['Tyrannical']['origin'])
            self.assertNotIn('legacy', mods['Tyrannical'])  # the same tier in 1.0.0b

    def test_full_sequence_with_no_gap_and_no_borrowed_odds(self):
        for out in (self.pob, self.ninja):
            self.assertEqual([r['title'] for r in out['routes']], ['Source-preserving order'] * 2)
            for route in out['routes']:
                self.assertEqual(route['gaps'], [])
                self.assertNotIn('ledger', route)  # 1.0.0b weights do not describe a pre-1.0 pool
                steps = ' '.join(route['steps'])
                for word in ('Greater Essence of Seeking', 'Exalted Orb', 'Preserved Jawbone', 'Well of Souls',
                             "Countess Seske's Rune of Archery", "Saqawal's Rune of the Sky", 'Raise quality to 20%'):
                    self.assertIn(word, steps)
                self.assertTrue(route['steps'][-1].startswith('Finish the item.'))
                self.assertEqual(route['actions'][-1]['kind'], 'separate')
                self.assertEqual(len(route['actions'][-1]['finish']), 3)

    def test_one_provenance_note_names_what_changed(self):
        for out in (self.pob, self.ninja):
            self.assertIn('Made before patch 1.0.0', out['era']['note'])
            self.assertIn('Runes of Aldur', out['era']['note'])
            changes = out['era']['changes']
            self.assertEqual(len(changes), 3)
            self.assertIn('50% reduced Projectile Range', changes[0])
            self.assertIn('Bow Rain Skills fire 50% increased number of Projectiles', changes[0])
            self.assertIn('62–115 physical damage at 1.10', changes[1])
            self.assertIn('Greater Essence of Seeking gave +(3.11—3.8)% to Critical Hit Chance', changes[2])
            self.assertIn('(37—46)% increased Critical Hit Chance', changes[2])

    def test_parts_that_are_not_affixes(self):
        for out in (self.pob, self.ninja):
            parts = {(row['part'], row['shows'][0]): row['how'] for row in out['made']}
            self.assertIn(('Base', 'Obliterator Bow · item level 80'), parts)
            self.assertEqual(parts[('Socketed', 'Bow Attacks fire an additional Arrow')], "Countess Seske's Rune of Archery")
            self.assertEqual(parts[('Socketed', 'Gain 5% of Damage as Extra Damage of all Elements')], "Saqawal's Rune of the Sky")
            self.assertIn(('Sockets', '2 sockets'), parts)
            self.assertIn(('Quality', '+20%'), parts)

    def test_copy_text_note_is_a_note(self):
        self.assertEqual(len(self.pob['notes']), 1)
        self.assertEqual(len(self.ninja['notes']), 2)
        self.assertIn('tags only the last line', self.ninja['notes'][0])
        self.assertIn('68% increased Physical Damage + +153 to Accuracy Rating', self.ninja['notes'][0])

    def test_craft_guide_gets_the_current_counterpart(self):
        target = self.pob['target']
        self.assertEqual(target['action'], 'Plan the 1.0.0b counterpart in the Craft Guide')
        option, = target['options']
        self.assertEqual(option['base'], 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow9Endgame')
        self.assertEqual(len(option['goals']), 6)
        self.assertIn(dict(family='CriticalStrikeChanceIncrease', level=44, optional=False), option['goals'])
        self.assertTrue(any('(37—46)% increased Critical Hit Chance' in note for note in option['notes']))


class Eras(unittest.TestCase):
    def setUp(self):
        self.c = connect()
        self.addCleanup(self.c.close)

    def test_a_current_item_stays_on_the_current_tables(self):
        out = reverse_item(self.c, STINGER_NOW)
        self.assertTrue(out['reconstruction']['complete'])
        self.assertNotIn('era', out)
        self.assertNotIn('era', out['reconstruction'])
        self.assertEqual(out['warnings'], [])
        self.assertIn('ledger', out['routes'][0])

    def test_old_tables_never_leak_into_the_current_reader(self):
        self.assertEqual(legacy.table(), 'game_data')
        with legacy.use():
            self.assertEqual(legacy.table(), 'legacy_data')
        self.assertEqual(legacy.table(), 'game_data')
        now = source_plan.read(self.c, STINGER_POB, era='now')
        self.assertFalse(now['complete'])
        self.assertEqual(now['unresolved'], ['+3.76% to Critical Hit Chance'])
        self.assertFalse(now['implicit_ok'])

    def test_table_is_the_pinned_snapshot(self):
        self.assertEqual([tuple(r) for r in self.c.execute('select * from legacy_data order by 1,2,3,4,5,6,7,8,9,10')],
                         legacy.rows())
        control = legacy.load()['control']['ordinary']
        self.assertEqual(len(control), 52)
        # The same derivation on the 1.0 export gives back at least 96% of every 1.0.0b class table.
        self.assertTrue(all(v['shared'] >= 0.96 * v['snapshot'] for v in control.values()))

    def test_one_item_of_every_class_reads_whole(self):
        seen = set()
        for base in legacy.load()['bases']:
            slot = base['slot']
            if slot in seen or slot not in legacy.load()['slots']:
                continue
            seen.add(slot)
            out = reverse_item(self.c, synthetic(self.c, base))
            self.assertTrue(out['reconstruction']['complete'], base['name'])
            self.assertEqual(out['warnings'], [], base['name'])
            self.assertGreaterEqual(len(out['routes'][0]['source_mods']), 4, base['name'])
        self.assertEqual(len(seen), 52)

    def test_renamed_and_removed_bases(self):
        bases = {b['name']: b for b in legacy.load()['bases']}
        renamed = reverse_item(self.c, synthetic(self.c, bases['Slayer Armour']))
        self.assertTrue(renamed['reconstruction']['complete'])
        self.assertIn('Slayer Armour is named Overclad Armour in 1.0.0b.', renamed['era']['changes'])
        gone = reverse_item(self.c, synthetic(self.c, bases['Iron Greatsword'], 40))
        self.assertTrue(gone['reconstruction']['complete'])
        self.assertIn('Iron Greatsword has no base of that name in the 1.0.0b tables.', gone['era']['changes'])
        self.assertNotIn('target', gone)  # nothing to hand to a 1.0.0b plan


    def test_same_name_bases_resolve_alike_from_both_formats(self):
        # Two Studded Boots share the name. The header defence tells them apart: "Evasion" or "Evasion Rating".
        pob = ('Rarity: RARE\nTest Step\nStudded Boots\nEvasion: 223\nQuality: 20\nLevelReq: 54\nItem Level: 80\n'
               'Implicits: 0\n+90 to maximum Life\n+30% to Fire Resistance')
        copied = ('Rarity: Rare\nTest Step\nStudded Boots\n--------\nQuality: +20% (augmented)\n'
                  'Evasion Rating: 223 (augmented)\n--------\nRequires: Level 54, 72 Dex\n--------\nItem Level: 80\n'
                  '--------\n+90 to maximum Life\n+30% to Fire Resistance\n')
        for text in (pob, copied):
            out = reverse_item(self.c, text)
            self.assertEqual(out['reconstruction']['base_id'], 'Metadata/Items/Armours/Boots/FourBootsDex4Cruel')
            self.assertTrue(out['reconstruction']['complete'])
            self.assertNotIn('era', out)
            self.assertEqual(out['warnings'], [])

    def test_an_ambiguous_current_name_is_never_called_old(self):
        # Both 1.0.0b variants read whole. The pre-1.0 tables must not take the item over.
        text = ('Rarity: RARE\nTest Step\nRuneforged Studded Boots\nItem Level: 80\nImplicits: 0\n'
                '+90 to maximum Life\n+30% to Fire Resistance')
        out = reverse_item(self.c, text)
        self.assertEqual(out['summary'], 'Several base variants have this name.')
        self.assertNotIn('era', out)


class Wording(unittest.TestCase):
    def setUp(self):
        self.c = connect()
        self.addCleanup(self.c.close)

    def test_a_count_of_one_in_words_or_in_the_singular(self):
        self.assertTrue(implicit_matches('Bow Attacks fire 1 additional Arrows', 'Bow Attacks fire an additional Arrow'))
        self.assertTrue(implicit_matches('Bow Attacks fire an additional Arrow', 'Bow Attacks fire 1 additional Arrows'))
        self.assertTrue(implicit_matches('Has (1-3) Charm Slots', 'Has 1 Charm Slot'))
        self.assertTrue(implicit_matches('Grants 1 additional Skill Slots', 'Grants 1 additional Skill Slot'))
        self.assertTrue(implicit_matches('Attacks Chain (1-2) additional times', 'Attacks Chain an additional time'))
        self.assertTrue(implicit_matches('Grenade Skills have +1 Cooldown Uses', 'Grenade Skills have +1 Cooldown Use'))
        self.assertFalse(implicit_matches('Has (1-3) Charm Slots', 'Has 2 Charm Slot'))
        self.assertFalse(implicit_matches('Bow Attacks fire 1 additional Arrows', 'Bow Attacks fire 2 additional Arrows'))
        self.assertFalse(implicit_matches('Bow Attacks fire 1 additional Arrows', 'Crossbow Attacks fire an additional Bolt'))

    def test_rune_lines_in_both_wordings(self):
        for text in ('Bow Attacks fire an additional Arrow', 'Bow Attacks fire 1 additional Arrows'):
            self.assertTrue(rune_ok(self.c, 'Bows', text))
            with legacy.use():
                self.assertTrue(rune_ok(self.c, 'Bows', text))
        self.assertFalse(rune_ok(self.c, 'Bows', 'Bow Attacks fire 9 additional Arrows'))


class Notes(unittest.TestCase):
    def setUp(self):
        self.c = connect()
        self.addCleanup(self.c.close)

    def test_an_implicit_value_off_the_record_is_a_note(self):
        out = reverse_item(self.c, STINGER_NOW.replace('fire 50% increased', 'fire 55% increased'))
        self.assertTrue(out['reconstruction']['complete'])
        self.assertEqual(out['warnings'], [])
        self.assertEqual(sum('implicit line differs' in note for note in out['notes']), 1)

    def test_a_scaled_jewellery_implicit_still_blocks(self):
        # Catalyst quality scales a ring's implicit and its modifiers alike: the tiers are in doubt.
        text = ('Rarity: RARE\nTest Loop\nRuby Ring\nItem Level: 50\nImplicits: 1\n+32% to Fire Resistance\n'
                '+57 to maximum Life\n+12% to Cold Resistance')
        out = reverse_item(self.c, text)
        self.assertFalse(out['reconstruction']['complete'])
        self.assertEqual(sum('Catalyst quality' in w for w in out['warnings']), 1)

    def test_a_wrong_implicit_count_still_blocks_once(self):
        out = reverse_item(self.c, STINGER_NOW.replace('Implicits: 1', 'Implicits: 2'))
        self.assertFalse(out['reconstruction']['complete'])
        self.assertEqual(sum('implicit' in w.lower() for w in out['warnings']), 1)
        self.assertEqual(len(out['warnings']), len(set(out['warnings'])))

    def test_an_unrecorded_rune_is_a_note(self):
        text = STINGER_NOW.replace('Implicits: 1', 'Implicits: 2\n{enchant}{rune}Grants 3 imaginary Charges')
        out = reverse_item(self.c, text)
        self.assertTrue(out['reconstruction']['complete'])
        self.assertEqual(out['warnings'], [])
        self.assertEqual(sum('Socketed effect not in the recorded list' in note for note in out['notes']), 1)

    def test_an_unknown_line_is_one_blocker(self):
        out = reverse_item(self.c, STINGER_NOW + '\n17% increased Imaginary Damage')
        self.assertFalse(out['reconstruction']['complete'])
        self.assertEqual(out['warnings'], ['Unmatched stats · 17% increased Imaginary Damage'])
        route = out['routes'][0]
        self.assertEqual(route['title'], 'Partial reconstruction')
        self.assertEqual(len(route['source_mods']), 5)  # the other lines keep their reading and their order
        self.assertEqual(len(route['gaps']), 1)
        self.assertIn('Not read: 17% increased Imaginary Damage', route['gaps'][0])
        self.assertNotIn('ledger', route)


    def test_lines_that_fit_alone_but_not_together_are_not_unknown_stats(self):
        # Both lines are prefixes on a bow. A magic item has one prefix.
        text = ('Item Class: Bows\nRarity: Magic\nBurnished Crude Bow of the Marksman\n--------\nBow\n--------\n'
                'Item Level: 12\n--------\nAdds 5 to 9 Physical Damage\n+25 to Accuracy Rating\n')
        out = reverse_item(self.c, text)
        self.assertEqual(len(out['warnings']), 1)
        self.assertIn('each fit a modifier of this class, but not together', out['warnings'][0])
        self.assertNotIn('Unmatched stats', out['warnings'][0])

    def test_a_desecrated_name_is_compared_within_its_family(self):
        # Many desecrated modifiers share one name. Another family's text is not "what it is now".
        row = self.c.execute("select family,level,effect from legacy_data where slot='Wands' and pool='desecrated' "
                             "and name=? and effect like '%Magnitude of Bleeding%'", ("Ulaman's",)).fetchone()
        mod = dict(pool='desecrated', side='P', name="Ulaman's", family=row['family'], level=row['level'], effect=row['effect'])
        diff = legacy.compare(self.c, 'Wands', mod)
        self.assertTrue(diff is None or all('Magnitude of Bleeding' in text for text in diff['now']))


class CopyText(unittest.TestCase):
    def test_properties_of_any_class_are_not_stats(self):
        text = ('Rarity: Rare\nGale Shell\nExample Vest\n--------\nBody Armour\nQuality: +20% (augmented)\n'
                'Evasion Rating: 812 (augmented)\nSome New Property: 4\n--------\nRequires: Level 65, 121 Dex\n--------\n'
                'Sockets: S S\n--------\nItem Level: 81\n--------\n+30 to Spirit (rune)\n--------\n'
                'Grants Skill: Level 11 Example\n--------\n+90 to maximum Life\n+12% to Fire Resistance (crafted)\n'
                '--------\nTwice Corrupted\n')
        lines = clipboard_text(text).split('\n')
        self.assertNotIn('Body Armour', lines)
        self.assertNotIn('Some New Property: 4', lines)
        self.assertIn('Quality: 20', lines)
        self.assertIn('Evasion: 812', lines)  # the header name that tells same-name bases apart
        self.assertIn('LevelReq: 65', lines)
        self.assertIn('Implicits: 2', lines)
        self.assertIn('Corrupted', lines)
        self.assertNotIn('Twice Corrupted', lines)
        self.assertEqual(clipboard_text(STINGER_POB), STINGER_POB)


if __name__ == '__main__':
    unittest.main()
