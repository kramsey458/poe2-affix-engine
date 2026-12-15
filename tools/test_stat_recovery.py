import json
import unittest
from unittest import mock

import source_plan
import stat_recovery as sr
from starts import connect

RARE = {'P': 3, 'S': 3}
# Synthetic groups. Every value is chosen from the catalogue ranges, none is a recorded item.
REGEN = ['Adds 5 to 10 Physical Damage to Attacks', '+70 to maximum Mana', '+27% to Fire Resistance',
         '+12% to Cold Resistance', '1.4 Life Regeneration per second']
ABOVE = ['+110 to maximum Life', '+14 to Strength', '+34% to Lightning Resistance']
PINNED = 'Pinned you inflict on Rare or Unique targets can be Consumed +1 time before being removed'
BETWEEN = ['Adds 12 to 15 Fire damage to Attacks', '+57 to maximum Life']


def mod(family, line, effect='(1—2) Life Regeneration per second'):
    return dict(side='S', level=1, family=family, name='x', pool='normal', effect=effect, source='', tags=[],
                lines=[line], tier=1)


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = connect()
        cls.addClassCleanup(cls.c.close)

    def strict(self, slot, level, texts, tags=(), capacity=RARE):
        return source_plan.matches(self.c, slot, level, texts, tags, capacity, allow_recovery=False)

    def recover(self, slot, level, texts, tags=(), capacity=RARE):
        return sr.recover(self.c, slot, level, texts, tags, capacity)

    def by_family(self, mods):
        return {m['family']: m for m in mods}

    # ------------------------------------------------------------ decimal display
    def test_fraction_inside_whole_bounds(self):
        self.assertEqual(self.strict('Rings', 48, REGEN), ([], False))
        readings, cut = self.recover('Rings', 48, REGEN)
        self.assertFalse(cut)
        self.assertEqual(sorted(self.by_family(r)['PhysicalDamage']['level'] for r in readings), [33, 46])
        for mods in readings:
            regen = self.by_family(mods)['LifeRegeneration']
            self.assertEqual((regen['level'], regen['side'], regen['pool'], regen['tier']), (1, 'S', 'normal', 7))
            self.assertEqual(regen['lines'], ['1.4 Life Regeneration per second'])
            self.assertEqual(regen['recovery'], [sr.DECIMAL])
            self.assertEqual([m for m in mods if 'caveat' in m], [])
            self.assertEqual([m['family'] for m in mods if 'recovery' in m], ['LifeRegeneration'])
            self.assertEqual(sorted(t for m in mods for t in m['lines']), sorted(REGEN))
        self.assertEqual(sr.caveats(readings), [])
        json.dumps(readings)

    def test_fractional_bounds_stay_strict(self):
        texts = ['17.4 Life Regeneration per second']
        strict = self.strict('Rings', 49, texts)
        self.assertEqual(len(strict[0]), 1)
        self.assertEqual(self.recover('Rings', 49, texts), strict)
        self.assertNotIn('recovery', strict[0][0][0])

    def test_no_decimal_reading_without_catalogue_evidence(self):
        for texts in (['+15.5 to Dexterity'],                    # the class lists whole bounds only
                      ['1.45 Life Regeneration per second'],     # finer than any listed bound
                      ['33.5 Life Regeneration per second']):    # above every tier
            self.assertEqual(self.recover('Rings', 82, texts), ([], False), texts)

    def test_fraction_keeps_the_level_gate_and_capacity(self):
        self.assertEqual(len(self.recover('Rings', 1, ['1.4 Life Regeneration per second'])[0]), 1)
        four = ['+27% to Fire Resistance', '+12% to Cold Resistance', '+14 to Strength', '1.4 Life Regeneration per second']
        self.assertEqual(self.recover('Rings', 48, four), ([], False))
        self.assertEqual(len(self.recover('Rings', 48, four, capacity={'P': 3, 'S': 4})[0]), 1)

    def test_fraction_in_a_fractured_group(self):
        readings, _ = self.recover('Rings', 48, ['1.4 Life Regeneration per second'], ('fractured',))
        self.assertEqual([(m['family'], m['tags'], m['recovery']) for m in readings[0]],
                         [('LifeRegeneration', ['fractured'], [sr.DECIMAL])])

    def test_summed_fraction_is_not_read(self):
        line = '1.4 Life Regeneration per second'

        def fake(c, slot, level, texts, tags, capacity, *, allow_recovery=True):
            return ([], False) if texts == [line] else ([[mod('A', texts[0]), mod('B', texts[0])]], False)
        with mock.patch.object(source_plan, 'matches', fake):
            self.assertEqual(self.recover('Rings', 48, [line]), ([], False))

    def test_reading_must_hold_the_displayed_value(self):
        line = '1.4 Life Regeneration per second'

        def fake(c, slot, level, texts, tags, capacity, *, allow_recovery=True):
            # A row that holds the stand-in 2 but not the displayed 1.4.
            return ([], False) if texts == [line] else ([[mod('A', texts[0], '(2—3) Life Regeneration per second')]], True)
        with mock.patch.object(source_plan, 'matches', fake):
            self.assertEqual(self.recover('Rings', 48, [line]), ([], True))

    # ------------------------------------------------------------ singular wording
    def test_singular_of_a_listed_plural(self):
        self.assertEqual(self.strict('Gloves_int', 79, [PINNED], ('fractured',)), ([], False))
        readings, cut = self.recover('Gloves_int', 79, [PINNED], ('fractured',))
        self.assertEqual((len(readings), cut), (1, False))
        (found,) = readings[0]
        self.assertEqual((found['family'], found['pool'], found['lines'], found['recovery']),
                         ('PinBuildup', 'bloodmark', [PINNED], [sr.SINGULAR]))
        self.assertIn('+1 times', found['effect'])
        self.assertNotIn('caveat', found)
        self.assertEqual(self.recover('Gloves_int', 79, [PINNED]), ([], False))  # untagged: not an ordinary row

    def test_plural_only_for_a_wording_the_class_does_not_list(self):
        rows = sr._catalogue(self.c, 'Rings')
        self.assertEqual(sr._plural('Adds 1 to 31 Lightning damage to Attacks', rows), [])
        self.assertEqual(sr._plural('+1 to Level of all Projectile Skills', sr._catalogue(self.c, 'Amulets')), [])
        self.assertEqual(sr._plural(PINNED.replace('+1 time', '+11 time'), sr._catalogue(self.c, 'Gloves_int')), [])
        self.assertEqual(sr._plural('Hits 1 time', {'hits # times': []}), ['Hits 1 times'])
        self.assertEqual(sr._plural('Hits 1 time', {'hits # times': [], 'hits # time': []}), [])
        self.assertEqual(sr._plural('Hits 1 time', {'deals # damage hits # time more': [], 'hits # times': []}), [])

    # ------------------------------------------------------------ tier above item level
    def test_tier_above_item_level_is_a_caveated_literal_reading(self):
        self.assertEqual(self.strict('Rings', 51, ABOVE), ([], False))
        readings, cut = self.recover('Rings', 51, ABOVE)
        self.assertEqual((len(readings), cut), (1, False))
        mods = self.by_family(readings[0])
        res = mods['LightningResistance']
        self.assertEqual((res['level'], res['recovery']), (60, [sr.LEVEL]))
        for part in ('needs item level 60', 'The item is level 51', '(level 49)', 'unverified'):
            self.assertIn(part, res['caveat'])
        self.assertEqual([f for f, m in mods.items() if 'caveat' in m or 'recovery' in m], ['LightningResistance'])
        self.assertEqual(sr.caveats(readings), [res['caveat']])
        self.assertEqual(self.recover('Rings', 60, ABOVE), self.strict('Rings', 60, ABOVE))

    def test_tier_above_level_with_a_fraction(self):
        readings, _ = self.recover('Rings', 51, ABOVE + ['1.4 Life Regeneration per second'])
        mods = self.by_family(readings[0])
        self.assertEqual(mods['LifeRegeneration']['recovery'], [sr.DECIMAL])
        self.assertNotIn('caveat', mods['LifeRegeneration'])
        self.assertEqual(mods['LightningResistance']['recovery'], [sr.LEVEL])

    def test_tagged_groups_never_get_a_level_exception(self):
        line = ['+34% to Lightning Resistance']
        self.assertEqual(self.recover('Rings', 51, line, ('desecrated',)), ([], False))
        # The strict matcher reads the crafted line from the essence pool. Nothing is added to it.
        crafted = self.recover('Rings', 51, line, ('crafted',))
        self.assertEqual(crafted, self.strict('Rings', 51, line, ('crafted',)))
        self.assertEqual([m['pool'] for mods in crafted[0] for m in mods if 'recovery' not in m], ['essence'])

    # ------------------------------------------------------------ left unread
    def test_value_between_tiers_stays_unread(self):
        self.assertEqual(self.recover('Rings', 50, BETWEEN), ([], False))
        self.assertEqual(sr.blockers(self.c, 'Rings', 50, BETWEEN, (), RARE), [BETWEEN[0]])
        self.assertEqual(sr.blockers(self.c, 'Rings', 50, BETWEEN + ['1.4 Life Regeneration per second'], (), RARE),
                         [BETWEEN[0]])
        self.assertEqual(sr.blockers(self.c, 'Rings', 48, REGEN[:2], (), RARE), REGEN[:2])  # each rest reads

    def test_several_desecrated_lines_stay_unread(self):
        lines = ['29% increased Projectile Speed', '9% increased Attack Speed']
        self.assertEqual(len(self.strict('Quivers', 80, lines)[0]), 1)  # ordinary rows fit both
        self.assertEqual(self.recover('Quivers', 80, lines, ('desecrated',)), ([], False))

    def test_empty_and_malformed_groups(self):
        for texts in ([], ['# to Dexterity'], ['no such stat'], ['1.4 Life Regeneration per second'] * 15):
            self.assertEqual(self.recover('Rings', 48, texts), ([], False), texts)

    # ------------------------------------------------------------ contract
    def test_readable_group_is_returned_unchanged(self):
        texts = REGEN[:4]
        strict = self.strict('Rings', 48, texts)
        self.assertEqual(len(strict[0]), 2)
        self.assertEqual(self.recover('Rings', 48, texts), strict)

    def test_strict_matcher_is_called_without_recovery(self):
        real, seen = source_plan.matches, []

        def spy(c, slot, level, texts, tags, capacity, *, allow_recovery=True):
            seen.append(allow_recovery)
            return real(c, slot, level, texts, tags, capacity, allow_recovery=False)
        with mock.patch.object(source_plan, 'matches', spy):
            self.assertEqual(len(self.recover('Rings', 48, REGEN)[0]), 2)
            self.assertEqual(len(self.recover('Rings', 51, ABOVE)[0]), 1)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {False})

    def test_matcher_without_the_keyword(self):
        real = source_plan.matches

        def old(c, slot, level, texts, tags, capacity):
            return real(c, slot, level, texts, tags, capacity, allow_recovery=False)
        with mock.patch.object(source_plan, 'matches', old):
            self.assertEqual(len(self.recover('Rings', 48, REGEN)[0]), 2)

    def test_search_cut_is_reported(self):
        real = source_plan.matches

        def short(c, slot, level, texts, tags, capacity, *, allow_recovery=True):
            return real(c, slot, level, texts, tags, capacity, allow_recovery=False)[0], True
        with mock.patch.object(source_plan, 'matches', short):
            self.assertTrue(self.recover('Rings', 48, REGEN)[1])
            self.assertEqual(self.recover('Rings', 50, BETWEEN), ([], True))

    def test_inputs_are_not_changed(self):
        texts, tags, capacity = list(REGEN), ('fractured',), dict(RARE)
        self.recover('Rings', 48, texts, tags, capacity)
        self.assertEqual((texts, tags, capacity), (REGEN, ('fractured',), RARE))

    def test_variants_are_bounded_and_unambiguous(self):
        rows = sr._catalogue(self.c, 'Rings')
        one = '1.4 Life Regeneration per second'
        (same, none), *changed = sr._variants([one], rows)
        self.assertEqual((same, none), ([one], {}))
        self.assertEqual(sorted(v[0] for v, _ in changed), ['1 Life Regeneration per second', '2 Life Regeneration per second'])
        self.assertEqual({tuple(c.items()) for _, c in changed}, {((0, sr.DECIMAL),)})
        # No stand-in unless the value sits inside whole bounds of a listed row of this wording.
        for line in ('17.4 Life Regeneration per second', '33.5 Life Regeneration per second', '+15.5 to Dexterity'):
            self.assertEqual(sr._decimal(line, rows), [], line)
        self.assertIsNone(sr._variants([one, one], rows))                                   # lines cannot be told apart
        self.assertIsNone(sr._variants([one, '1 Life Regeneration per second'], rows))      # stand-in equals a line
        self.assertIsNone(sr._variants([f'1.{n} Life Regeneration per second' for n in range(1, 5)], rows))
        self.assertEqual(self.recover('Rings', 48, [one, one]), ([], False))


if __name__ == '__main__':
    unittest.main()
