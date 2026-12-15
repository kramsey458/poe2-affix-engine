"""Target import: one pasted finished item becomes Design goals, or nothing with a reason.

Every item here is synthetic and written for the test. None is an observed item.
"""
import json
import random
import re
import unittest
from unittest import mock

import target_import as ti
import whole_item
from item_reader import inspect
from starts import ROOT, connect

POISON = 'Targets can be affected by +1 of your Poisons at the same time'


def block(base, ilvl, lines, implicits=(), rarity='Rare'):
    head = [f'Rarity: {rarity}'] + (['Synthetic test'] if rarity != 'Magic' else [])
    return '\n'.join(head + [base, f'Item Level: {ilvl}', f'Implicits: {len(implicits)}', *implicits, *lines])


# One crafted Essence line with an identical ordinary tier. Same text as the planner's reverse sample.
BOW = block('Warmonger Bow', 77, ['162% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage',
                                  '18% increased Attack Speed'])
# "Adds 8 to 15" fits two tiers, and the physical and accuracy lines fit with or without a hybrid.
SIX = block('Tribal Bow', 78, ['168% increased Physical Damage', 'Adds 8 to 15 Physical Damage',
                               '+104 to Accuracy Rating', '18% increased Attack Speed',
                               '+3 to Level of all Projectile Skills', '40% increased Critical Hit Chance'], [POISON])
QUIVER = '''Item Class: Quivers
Rarity: Rare
Synthetic test
Primed Quiver
--------
Requirements:
Level: 51
--------
Item Level: 65
--------
8% increased Attack Speed (implicit)
--------
38% increased Damage with Bow Skills
+1 to Level of all Projectile Skills
12% increased Attack Speed
27% increased Critical Hit Chance for Attacks'''
RING = '''Item Class: Rings
Rarity: Rare
Synthetic test
Ruby Ring
--------
Requirements:
Level: 40
--------
Item Level: 72
--------
+25% to Fire Resistance (implicit)
--------
+125 to maximum Life
+33% to Cold Resistance
+38% to Fire Resistance'''
GLOVES = block('Spined Bracers', 70, ['+110 to maximum Life', 'Adds 6 to 12 Physical Damage to Attacks',
                                      '+33% to Fire Resistance', '9% increased Attack Speed'])
BOOTS = block('Cavalry Boots', 72, ['30% increased Movement Speed', '+125 to maximum Life',
                                    '+33% to Cold Resistance'])


def goal_set(option):
    return sorted((g['family'], g['level']) for g in option['goals'])


class TargetImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = connect()
        cls.addClassCleanup(cls.c.close)
        cls.cat = whole_item.catalogue(cls.c)

    def derive(self, text):
        result = ti.derive(self.c, text)
        self.assertEqual(json.loads(json.dumps(result)), result)     # plain JSON data
        self.assertEqual(set(result), {'options', 'warnings'})
        self.assertTrue(all(isinstance(w, str) and w for w in result['warnings']))
        for option in result['options']:
            self.assertEqual(list(option), ['label', 'slot', 'base', 'ilvl', 'goals', 'notes'])
            self.assertTrue(all(list(g) == ['family', 'level', 'optional'] and g['optional'] is False
                                for g in option['goals']))
            whole_item.choices(self.c, option)                         # the planner accepts it as it stands
        self.assertEqual(len({o['label'] for o in result['options']}), len(result['options']))
        return result

    def imported(self, text, count=None):
        """Options exist, and every explicit line the reader sees is quoted by every option."""
        result = self.derive(text)
        self.assertTrue(result['options'], result['warnings'])
        if count is not None:
            self.assertEqual(len(result['options']), count)
        rows = inspect(self.c, whole_item.clipboard_text(text), result['options'][0]['base'])['rows']
        for option in result['options']:
            notes = ' '.join(option['notes'])
            for row in rows:
                if row['kind'] != 'separate':
                    self.assertIn('"%s"' % row['text'], notes)
        return result

    def held(self, text, *fragments):
        result = self.derive(text)
        self.assertEqual(result['options'], [])
        self.assertTrue(result['warnings'][0].startswith('Not imported:'), result['warnings'])
        for fragment in fragments:
            self.assertIn(fragment, ' '.join(result['warnings']))
        return result

    def base(self, slot, name):
        return next(b for s in self.cat['slots'] if s['slot'] == slot for b in s['bases'] if b['name'] == name)

    # ----- supported readings -----

    def test_bow_with_one_exact_essence_line(self):
        result = self.imported(BOW, 1)
        option = result['options'][0]
        self.assertEqual((option['slot'], option['base'], option['ilvl']),
                         ('Bows', self.base('Bows', 'Warmonger Bow')['id'], 77))
        self.assertEqual(goal_set(option), [('IncreasedAttackSpeed', 37), ('LocalPhysicalDamagePercent', 75),
                                            ('PhysicalDamage', 60)])
        self.assertEqual(option['label'], 'Tyrannical + Razor-sharp + of Acclaim')
        essence = next(n for n in option['notes'] if 'crafted line' in n)
        self.assertIn('Greater Essence of Abrasion', essence)
        self.assertIn('Razor-sharp', essence)
        self.assertIn('2 prefixes and 1 suffix', ' '.join(option['notes']))
        self.assertIn('item level 75 or above', ' '.join(option['notes']))

    def test_goals_are_accepted_on_another_base(self):
        option = self.imported(BOW, 1)['options'][0]
        other = self.base('Bows', 'Guardian Bow')
        base, level, slot, targets = whole_item.choices(self.c, dict(option, base=other['id']))
        self.assertEqual((base['name'], level, sorted(targets)), ('Guardian Bow', 77, sorted(
            g['family'] for g in option['goals'])))
        self.assertIn('another base', ' '.join(self.derive(BOW)['warnings']))

    def test_one_option_per_distinct_reading(self):
        result = self.imported(SIX, 4)
        sets = [goal_set(o) for o in result['options']]
        self.assertEqual(len({tuple(s) for s in sets}), 4)
        self.assertTrue(all(len(s) == 6 for s in sets))
        self.assertEqual({dict(s)['PhysicalDamage'] for s in sets}, {16, 33})
        hybrid = [o for o in result['options'] if 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating' in dict(goal_set(o))]
        self.assertEqual(len(hybrid), 2)
        # A label carries the tier names that differ, with their ranges. Shared tiers stay out of it.
        self.assertTrue(all('Polished · ' in o['label'] or 'Honed · ' in o['label'] for o in result['options']))
        self.assertTrue(all('of Acclaim' not in o['label'] for o in result['options']))
        self.assertTrue(all("Champion's · " in o['label'] and 'Bloodthirsty · ' in o['label'] for o in hybrid))
        # The hybrid's hidden share of the displayed total is stated.
        self.assertIn('part of "168% increased Physical Damage" (45 to 54 of it)', ' '.join(hybrid[0]['notes']))
        self.assertIn('The numbers fit 4 tier combinations', result['warnings'][0])
        self.assertIn('stop here', result['warnings'][0])
        self.assertIn(POISON, ' '.join(result['warnings']))            # the implicit is named, not dropped

    def test_quiver_from_game_text(self):
        result = self.imported(QUIVER, 1)
        self.assertEqual(goal_set(result['options'][0]),
                         [('CriticalStrikeChanceIncrease', 44), ('DamageWithWeaponTypeSkill', 60),
                          ('IncreaseSocketedGemLevel', 5), ('IncreasedAttackSpeed', 37)])
        self.assertIn('"8% increased Attack Speed" is implicit to Primed Quiver', ' '.join(result['warnings']))

    def test_unrelated_gear(self):
        for text, slot, goals in (
                (RING, 'Rings', [('ColdResistance', 60), ('FireResistance', 71), ('IncreasedLife', 54)]),
                (BOOTS, 'Boots_dex', [('ColdResistance', 60), ('IncreasedLife', 54), ('MovementVelocity', 65)])):
            with self.subTest(slot=slot):
                result = self.imported(text, 1)
                self.assertEqual((result['options'][0]['slot'], goal_set(result['options'][0])), (slot, goals))
                # Limits of the generic classes reach the player.
                self.assertIn('is an assumption, not a checked rule', ' '.join(result['warnings']))
                self.assertIn('outside declared coverage', ' '.join(result['warnings']))
        gloves = self.imported(GLOVES, 2)
        self.assertEqual({dict(goal_set(o))['PhysicalDamage'] for o in gloves['options']}, {46, 54})
        self.assertEqual({o['label'].split(' · ')[0] for o in gloves['options']}, {'Gleaming', 'Annealed'})

    def test_crafted_line_on_a_ring(self):
        text = block('Ruby Ring', 72, ['+125 to maximum Life', '{crafted}+33% to Cold Resistance',
                                       '+12% to Chaos Resistance'], ['+25% to Fire Resistance'])
        option = self.imported(text, 1)['options'][0]
        self.assertIn(('ColdResistance', 60), goal_set(option))
        self.assertIn('Greater Essence of Thawing', ' '.join(option['notes']))

    def test_crafted_tier_above_the_item_level_is_said(self):
        text = block('Rider Bow', 58, ['120% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage',
                                       '18% increased Attack Speed'])
        notes = ' '.join(self.imported(text, 1)['options'][0]['notes'])
        self.assertIn('Razor-sharp is an ordinary tier from item level 60 and the pasted item is level 58', notes)

    def test_one_or_two_lines_say_what_comes_next(self):
        one = self.imported(block('Primed Quiver', 65, ['+1 to Level of all Projectile Skills'],
                                  ['7% increased Attack Speed'], 'Magic'), 1)['options'][0]
        self.assertEqual(goal_set(one), [('IncreaseSocketedGemLevel', 5)])
        self.assertNotIn('Add at least', ' '.join(one['notes']))
        two = self.imported(block('Ruby Ring', 72, ['+125 to maximum Life', '+33% to Cold Resistance'],
                                  ['+25% to Fire Resistance']), 1)['options'][0]
        self.assertNotIn('Add at least', ' '.join(two['notes']))
        self.assertNotIn('Add at least', ' '.join(self.derive(BOW)['options'][0]['notes']))

    def test_rune_and_design_lines_are_named(self):
        rune = self.imported(BOW.replace('Implicits: 0', 'Implicits: 1\n{rune}Adds 7 to 11 Fire Damage'), 1)
        self.assertIn('"Adds 7 to 11 Fire Damage" comes from a socketed rune', ' '.join(rune['warnings']))
        design = self.imported(BOW.replace('Item Level: 77', 'Crafted: true\nItem Level: 77'), 1)
        self.assertIn('Treat it as a design, not as an observed item.', ' '.join(design['warnings']))

    def test_bases_sharing_a_name(self):
        stone = block('Two-Stone Ring', 72, ['+125 to maximum Life', '+33% to Cold Resistance'],
                      ['+14% to Fire and Lightning Resistances'])
        result = self.imported(stone, 1)
        self.assertEqual(result['options'][0]['base'], 'Metadata/Items/Rings/FourRing13b')
        self.assertIn('3 bases are called Two-Stone Ring. The pasted text fits one', result['warnings'][0])
        lines = ['30% increased Movement Speed', '+125 to maximum Life', '+33% to Cold Resistance']
        both = self.imported(block('Studded Boots', 70, lines), 2)
        self.assertEqual(len({o['base'] for o in both['options']}), 2)
        self.assertEqual(goal_set(both['options'][0]), goal_set(both['options'][1]))
        self.assertIn('Pick the base you mean', both['warnings'][0])
        low = self.imported(block('Studded Boots', 40, ['20% increased Movement Speed', '+45 to maximum Life']), 1)
        self.assertEqual(self.base('Boots_dex', 'Studded Boots')['drop'], 28)
        self.assertIn('drop level 28', low['warnings'][0])

    def test_every_class_reads_back_its_own_tiers(self):
        """One synthetic item per class, built from tiers Design goals offer: one line per modifier, lowest rolls."""
        rng = random.Random(20261214)
        audit = {r['base_id']: r for r in json.loads(
            (ROOT / 'data/equipment-bases.json').read_text(encoding='utf-8-sig'))['rows']}
        low = lambda s: re.sub(r'\((-?[0-9.]+)\s*[–—-]\s*-?[0-9.]+\)', r'\1', s)
        from base_pools import equipment,excludes
        audit=equipment()
        for slot in self.cat['slots']:
            tiers = [dict(t, family=f['family'], side=f['side']) for f in slot['families'] for t in f['tiers']]
            base = rng.choice([b for b in slot['bases'] if b['verified'] and 'allowed' not in b['implicit']])
            ilvl = rng.randint(max(base['drop'] or 1, 60), 84)
            rng.shuffle(tiers)
            chosen = {}
            for t in tiers:
                if (t['side'],t['family'],t['level'],t['name']) in excludes(base['id']):continue
                sides = [x['side'] for x in chosen.values()]
                if t['level'] <= ilvl and t['family'] not in chosen and sides.count(t['side']) < 3:
                    chosen[t['family']] = t
                if len(chosen) == 4:
                    break
            implicits = audit[base['id']]['implicit_text'] if base['id'] in audit else \
                [x for x in base['implicit'].split(' / ') if x]
            text = block(base['name'], ilvl, [low(t['effect']) for t in chosen.values()], [low(x.split(' local weapon implicit hidden ')[0]) for x in implicits])
            truth = sorted((t['family'], t['level']) for t in chosen.values())
            with self.subTest(slot=slot['slot'], base=base['name'], truth=truth):
                result = self.imported(text)
                self.assertEqual(result['options'][0]['slot'], slot['slot'])
                self.assertIn(truth, [goal_set(o) for o in result['options']])

    # ----- fail closed -----

    def test_special_states_and_rarities(self):
        self.held(BOW + '\nCorrupted', 'the item is corrupted')
        self.held(BOW + '\nMirrored', 'the item is mirrored')
        self.held(BOW.replace('Rare', 'Unique'), 'unique item')
        self.held('Rarity: Normal\nWarmonger Bow\nItem Level: 77\nImplicits: 0', 'normal item')

    def test_unverified_boundary(self):
        self.held(BOW.replace('Implicits: 0\n', ''), 'where the explicit modifiers begin is not verified',
                  'No PoB implicit count')
        self.held(BOW.replace('Implicits: 0', 'Implicits: 1\n{enchant}10% increased Attack Speed'), 'Enchant line')
        self.held(BOW.replace('Implicits: 0', 'Implicits: 1\n{rune}Adds 6 to 9 Fire Damage'),
                  'matches no socketable effect')
        self.held(BOW + '\nFractured Item', 'no line carries the fractured tag')
        self.held(block('Ruby Ring', 72, ['+125 to maximum Life'], ['+25% to Cold Resistance']),
                  'implicit lines do not match the base')
        self.held(block('Ruby Ring', 72, ['+25% to Fire Resistance', '+125 to maximum Life']),
                  'implicit lines do not match the base')

    def test_unverified_or_unsupported_base(self):
        self.held(block('Abyssal Signet', 72, ['+125 to maximum Life'], ['Inflict Abyssal Wasting on Hit']),
                  'Abyssal Signet is not an audited ordinary base')
        self.held(BOW.replace('Warmonger Bow', 'Runeforged Shortbow'), 'not an audited ordinary base')
        self.held(block('Warmonger Bow', 60, ['140% increased Physical Damage']),
                  'starts at item level 77 and the pasted item says 60')
        self.held(block('Ruby', 72, ['10% increased Fire Damage']), 'no Design goals for Ruby', 'Supported classes')
        self.assertEqual(self.imported(block('Iron Greaves', 72, ['30% increased Movement Speed']))['options'][0]['slot'],'Boots_str')
        self.held(BOW.replace('Warmonger Bow', 'Fancy Bow'), 'Unrecognized or conflicting base')

    def test_unsupported_sources(self):
        self.held(BOW.replace('162%', '{fractured}162%'), '"162% increased Physical Damage" is fractured')
        self.held(BOW + '\n{desecrated}Hits with this Weapon Penetrate 20% Fire Resistance', 'desecrated line')
        perfect = self.held(BOW.replace('{crafted}Adds 20 to 35 Physical Damage',
                                        '{crafted}+2 to Level of all Attack Skills'),
                            'Perfect Essence of Battle', 'No ordinary Bows tier has that exact effect')
        self.assertIn('IncreaseSocketedGemLevel has ordinary tiers with other effects', perfect['warnings'][0])
        self.held(block('Ruby Ring', 72, ['+125 to maximum Life', '{crafted}8% increased Attack Speed'],
                        ['+25% to Fire Resistance']), 'Swift Alloy')
        self.held(BOW.replace('{crafted}Adds 20 to 35 Physical Damage', '{crafted}+25 to Spirit'),
                  'matches no Essence record for Bows')
        self.held(BOW.replace('18% inc', '{crafted}15% inc'), 'more than one crafted line')
        self.held(block('Warmonger Bow', 77, ['{crafted}Adds 20 to 35 Physical Damage']),
                  'the only explicit line is crafted')
        self.held(block('Warmonger Bow', 77, ['{crafted}Adds 20 to 35 Physical Damage', '18% increased Attack Speed'],
                        rarity='Magic'), 'crafted line on a magic item')

    def test_lines_the_ordinary_pool_cannot_explain(self):
        self.held(BOW + '\nGrants a sample line that matches nothing',
                  '"Grants a sample line that matches nothing" has no wording match')
        self.held(BOW + '\n+104 to Accuracy Rating\nAdds 10 to 20 Cold Damage', 'cannot all be ordinary modifiers')
        self.held(block('Warmonger Bow', 77, ['162% increased Physical Damage', 'Adds 20 to 35 Physical Damage'],
                        rarity='Magic'), 'no reading fits a magic item')
        # Same family twice: the crafted line and an ordinary line.
        self.held(BOW + '\nAdds 8 to 15 Physical Damage', 'no reading fits a rare item', 'repeats a family')
        self.held(block('Cavalry Boots', 72, ['30% increased Movement Speed', '43% reduced Shock duration on you']),
                  'no reading can be entered as Design goals in full', 'of Insulation')

    def test_unreadable_text(self):
        for bad in (None, 7, '', '  \n '):
            self.held(bad, 'there is no item text')
        self.held('162% increased Physical Damage\n18% increased Attack Speed', 'Rarity', 'Paste the whole item')
        self.held(BOW + '\n' + 'x' * 25000, 'up to 24,000 characters')

    def test_truncated_or_unclassified_results_block(self):
        cut = dict(status='truncated', explanations=[], warnings=['Search stopped early (node budget 1).'])
        with mock.patch.object(ti, 'fit', lambda *a, **k: cut):
            self.held(RING, 'stopped early, so the list of readings is incomplete', 'node budget 1')
        real_fit = ti.fit

        def strange(*args, **kwargs):
            result = real_fit(*args, **kwargs)
            result['warnings'].append('A new search caution.')
            return result
        with mock.patch.object(ti, 'fit', strange):
            self.held(RING, 'A new search caution.')
        with mock.patch.object(ti, 'MAX_READINGS', 3):
            self.held(SIX, 'the numbers fit 4 tier combinations')

    def reader(self, change):
        real = ti.inspect

        def changed(c, text, base_id=None):
            item = real(c, text, base_id)
            change(item)
            return item
        return mock.patch.object(ti, 'inspect', changed)

    def test_reader_cautions_block_unless_settled(self):
        with self.reader(lambda item: item['warnings'].append('A new reader caution.')):
            self.held(BOW, 'A new reader caution.')
        with self.reader(lambda item: item['structure'].update(status='truncated', warnings=['Only the first 32.'])):
            self.held(SIX, 'Only the first 32.')
            self.imported(RING, 1)                                     # no structural reading for rings: unaffected
        with self.reader(lambda item: item['structure']['explanations'].pop()):
            self.held(SIX, 'combine the lines differently')

    def test_no_promise_in_any_wording(self):
        texts = [BOW, SIX, QUIVER, RING, GLOVES, BOOTS, BOW + '\nCorrupted', BOW.replace('162%', '{fractured}162%')]
        for text in texts:
            self.assertNotRegex(json.dumps(self.derive(text)).lower(), r'guarantee|certain|always|will roll|odds of')
        caveat = ' '.join(self.derive(BOW)['warnings'])
        self.assertIn('no roll or route is promised', caveat)
        self.assertIn('1.0.0b snapshot', caveat)


if __name__ == '__main__':
    unittest.main()
