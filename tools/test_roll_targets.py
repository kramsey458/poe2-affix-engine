"""Roll minimums against the local snapshot. Read only. Every item here is synthetic."""
import copy
import json
import unittest
from collections import Counter
from itertools import product

import roll_targets as rt
import whole_item
from affix_fit import parse_effect
from starts import connect


def goal(family, level, roll=None, optional=False):
    g = dict(family=family, level=level, optional=optional)
    if roll is not None:
        g['roll_min'] = roll
    return g


def block(base, level, lines, rarity='Rare', implicits=(), name='Test Item'):
    head = [f'Rarity: {rarity}'] + ([name] if rarity == 'Rare' else []) + [base]
    return '\n'.join(head + [f'Item Level: {level}', f'Implicits: {len(implicits)}', *implicits, *lines])


def tier(effect, name='Tier', level=1):
    return dict(name=name, level=level, effect=effect)


class Snapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)
        cls.cat = whole_item.catalogue(cls.db)

    def slot(self, name):
        return next(s for s in self.cat['slots'] if s['slot'] == name)

    def tiers(self, slot, family):
        return next(f['tiers'] for f in self.slot(slot)['families'] if f['family'] == family)

    def base(self, slot, name):
        return next(b['id'] for b in self.slot(slot)['bases'] if b['name'] == name)


class Controls(Snapshot):
    def test_single_whole_number_stats(self):
        cases = [('Bows', 'LocalPhysicalDamagePercent', 82, '#% increased Physical Damage', 170, 179),
                 ('Bows', 'IncreasedAttackSpeed', 37, '#% increased Attack Speed', 17, 19),
                 ('Rings', 'IncreasedLife', 54, '+# to maximum Life', 120, 139),
                 ('Rings', 'FireResistance', 60, '+#% to Fire Resistance', 31, 35),
                 ('Boots_dex', 'IncreasedLife', 60, '+# to maximum Life', 140, 159)]
        for slot, family, level, label, low, high in cases:
            t = next(x for x in self.tiers(slot, family) if x['level'] == level)
            self.assertEqual(rt.controls(t), [dict(label=label, min=low, max=high)], (slot, family))

    def test_flat_damage_has_one_control_per_rolled_end(self):
        self.assertEqual(rt.controls(tier('Adds (26—39) to (44—66) Physical Damage')),
                         [dict(label='Adds # to … Physical Damage', min=26, max=39),
                          dict(label='Adds … to # Physical Damage', min=44, max=66)])
        # A fixed end is not a choice. Its number stays in the label.
        self.assertEqual(rt.controls(tier('Adds 1 to (13—19) Lightning Damage')),
                         [dict(label='Adds 1 to # Lightning Damage', min=13, max=19)])
        self.assertEqual(rt.controls(tier('Adds (1—2) to 3 Fire damage to Attacks')),
                         [dict(label='Adds # to 3 Fire damage to Attacks', min=1, max=2)])
        self.assertEqual(len(rt.controls(tier('(14—21) to (22—32) Physical Thorns damage'))), 2)

    def test_unsupported_effects_get_no_control(self):
        for effect in ['(75—79)% increased Physical Damage +(175—200) to Accuracy Rating',   # hybrid
                       '+(41—60) to Accuracy Rating 15% increased Light Radius',            # second stat is fixed
                       'Leeches (6—6.9)% of Physical Damage as Life',                        # decimal
                       '+4 to Level of all Projectile Skills', '35% increased Movement Speed',  # nothing rolls
                       '-(10—5)% to Fire Resistance', '(-10—-5)% to Fire Resistance',       # negative
                       '(0—5)% increased Rarity of Items found',                             # not positive
                       'Adds (10—20) to (15—30) Fire Damage',                                # ends can cross
                       'Adds (1—2) to (3—4) Fire Damage for (2—3) seconds',                  # not plain flat damage
                       'Mark of the Abyssal Lord', '', '   ', 'x' * 400]:
            self.assertEqual(rt.controls(tier(effect)), [], effect)
        for bad in [None, {}, dict(effect=None), dict(effect=175), [], 'text', dict(name='x', level=1)]:
            self.assertEqual(rt.controls(bad), [], bad)

    def test_every_catalogue_tier_is_json_ready(self):
        seen = 0
        for slot in self.cat['slots']:
            for family in slot['families']:
                for t in family['tiers']:
                    found = rt.controls(t)
                    json.dumps(found)
                    template, ranges = parse_effect(t['effect'])
                    for spec in found:
                        seen += 1
                        self.assertEqual(set(spec), {'label', 'min', 'max'})
                        self.assertTrue(type(spec['min']) is int and type(spec['max']) is int)
                        self.assertTrue(1 <= spec['min'] < spec['max'], t)
                        self.assertEqual(spec['label'].count('#'), 1, t)
                    # Exactly the rolled numbers of the effect, in the order the effect shows them.
                    if found:
                        self.assertEqual([(s['min'], s['max']) for s in found], [(a, b) for a, b in ranges if a < b], t)
        self.assertGreater(seen, 1500)

    def test_hybrid_and_decimal_families_are_left_alone(self):
        for family in ('LocalIncreasedPhysicalDamagePercentAndAccuracyRating', 'LifeLeech', 'IncreaseSocketedGemLevel'):
            self.assertTrue(all(rt.controls(t) == [] for t in self.tiers('Bows', family)), family)

    def test_whole_tier_of_a_decimal_family_is_refused_with_its_siblings(self):
        # "(1—2) Life Regeneration per second" sits under "(2.1—3)". A shown 2 may be a rounded roll.
        regen = self.tiers('Amulets', 'LifeRegeneration')
        self.assertEqual(rt.controls(regen[0])[0]['max'], 2)
        self.assertEqual(rt.controls(regen[0], regen), [])
        with self.assertRaisesRegex(ValueError, 'no whole-number roll'):
            rt.classify(regen, regen[0]['level'], 80, [2])
        bow = self.tiers('Bows', 'LocalPhysicalDamagePercent')
        self.assertEqual(rt.controls(bow[-1], bow), rt.controls(bow[-1]))
        self.assertEqual(rt.controls(bow[-1], [None, 'x', {}]), rt.controls(bow[-1]))


class Tiers(Snapshot):
    def rows(self, slot, family, level, ilvl, roll):
        result = rt.classify(self.tiers(slot, family), level, ilvl, roll)
        json.dumps(result)
        return result, {r['level']: r for r in result['tiers']}

    def test_exact_roll_inside_the_only_tier(self):
        result, rows = self.rows('Bows', 'LocalPhysicalDamagePercent', 82, 82, [175])
        self.assertEqual(result['kind'], 'exact_roll')
        self.assertEqual(result['requirement'], '175% increased Physical Damage')
        self.assertEqual(result['needs'], [dict(label='#% increased Physical Damage', min=175)])
        self.assertEqual(list(rows), [82])
        self.assertEqual((rows[82]['relation'], rows[82]['clears']), ('overlap', [[175, 179]]))
        _, rows = self.rows('Bows', 'LocalPhysicalDamagePercent', 82, 82, [179])
        self.assertEqual(rows[82]['clears'], [[179, 179]])

    def test_whole_tier_always_clears_its_own_floor(self):
        result, rows = self.rows('Bows', 'LocalPhysicalDamagePercent', 75, 82, [155])
        self.assertEqual(result['kind'], 'whole_tier')
        self.assertEqual([r['relation'] for r in rows.values()], ['always', 'always'])

    def test_higher_tier_clears_only_when_it_can_roll(self):
        result, rows = self.rows('Bows', 'LocalPhysicalDamagePercent', 75, 82, [160])
        self.assertEqual((rows[75]['relation'], rows[82]['relation']), ('overlap', 'always'))
        self.assertTrue(rows[82]['available'])
        result, rows = self.rows('Bows', 'LocalPhysicalDamagePercent', 75, 77, [160])
        self.assertFalse(rows[82]['available'])
        self.assertEqual(result['kind'], 'exact_roll')
        # The floor of the selected tier is a whole-tier target only while no better tier is needed.
        self.assertEqual(self.rows('Bows', 'LocalPhysicalDamagePercent', 82, 77, [170])[0]['kind'], 'unavailable')

    def test_higher_flat_damage_tier_is_not_assumed_to_clear(self):
        # Tempered (21—31) to (36—53) and Flaring (26—39) to (44—66) overlap.
        result, rows = self.rows('Bows', 'PhysicalDamage', 65, 77, [28, 50])
        self.assertEqual(result['kind'], 'exact_roll')
        self.assertEqual(result['requirement'], 'Adds 28 to 50 Physical Damage')
        self.assertEqual((rows[65]['relation'], rows[65]['clears']), ('overlap', [[28, 31], [50, 53]]))
        self.assertEqual((rows[75]['relation'], rows[75]['clears']), ('overlap', [[28, 39], [50, 66]]))
        _, rows = self.rows('Bows', 'PhysicalDamage', 65, 77, [26, 44])
        self.assertEqual(rows[75]['relation'], 'always')

    def test_higher_tier_can_roll_under_a_lower_tiers_floor(self):
        # Gloves: Flaming is (12—13) to (18—20). The next tier, Scorching, starts at 11.
        result, rows = self.rows('Gloves_dex', 'FireDamage', 46, 60, [12, 18])
        self.assertEqual((rows[46]['relation'], rows[54]['relation'], rows[60]['relation']),
                         ('always', 'overlap', 'always'))
        self.assertEqual(result['kind'], 'exact_roll')
        self.assertEqual(self.rows('Gloves_dex', 'FireDamage', 46, 53, [12, 18])[0]['kind'], 'whole_tier')

    def test_fixed_end_takes_no_minimum(self):
        result, rows = self.rows('Bows', 'LightningDamage', 8, 81, [15])
        self.assertEqual(result['requirement'], 'Adds 1 to 15 Lightning Damage')
        self.assertEqual(rows[8]['clears'], [[15, 19]])
        self.assertTrue(all(r['relation'] == 'always' for level, r in rows.items() if level > 8))

    def test_other_wording_is_never_comparable(self):
        family = [tier('(10—20)% increased Amount Recovered', 'Low', 1),
                  tier('(30—40)% more Recovery if used while on Low Life', 'Odd', 5),
                  tier('(21—30)% increased Amount Recovered', 'High', 9)]
        result = rt.classify(family, 1, 100, [15])
        self.assertEqual([r['relation'] for r in result['tiers']], ['overlap', 'different', 'always'])
        self.assertEqual(result['tiers'][1]['clears'], None)
        self.assertEqual(result['kind'], 'exact_roll')
        falling = [tier('(30—40)% increased Example', 'First', 1), tier('(10—20)% increased Example', 'Second', 5)]
        self.assertEqual([r['relation'] for r in rt.classify(falling, 1, 100, [35])['tiers']], ['overlap', 'never'])

    def test_relations_match_every_possible_roll(self):
        checked = 0
        for slot in ('Bows', 'Quivers', 'Rings', 'Gloves_dex', 'Boots_dex'):
            for family in self.slot(slot)['families']:
                for t in family['tiers']:
                    spec = rt.controls(t, family['tiers'])
                    if not spec:
                        continue
                    for roll in ([s['min'] for s in spec], [s['max'] for s in spec],
                                 [(s['min'] + s['max'] + 1) // 2 for s in spec]):
                        result = rt.classify(family['tiers'], t['level'], 100, roll)
                        template, ranges = parse_effect(t['effect'])
                        spots = [k for k, (a, b) in enumerate(ranges) if a < b]
                        for row in result['tiers']:
                            other, spans = parse_effect(row['effect'])
                            if other != template:
                                self.assertEqual(row['relation'], 'different')
                                continue
                            rolls = list(product(*(range(int(spans[k][0]), int(spans[k][1]) + 1) for k in spots)))
                            wins = [r for r in rolls if all(x >= need for x, need in zip(r, roll))]
                            want = 'always' if len(wins) == len(rolls) else 'overlap' if wins else 'never'
                            self.assertEqual(row['relation'], want, (slot, family['family'], t['level'], roll, row))
                            if wins:
                                self.assertEqual(row['clears'], [[min(r[i] for r in wins), max(r[i] for r in wins)]
                                                                 for i in range(len(spots))])
                            checked += 1
                        if result['kind'] == 'whole_tier':
                            self.assertTrue(all(r['relation'] == 'always' for r in result['tiers']))
        self.assertGreater(checked, 3000)

    def test_rejects_a_minimum_the_tier_cannot_carry(self):
        bow = self.tiers('Bows', 'LocalPhysicalDamagePercent')
        for roll in ([169], [180], [], [175, 175], [175.0], ['175'], [True], [None], 175, None, (175,)):
            with self.subTest(roll=roll), self.assertRaises(ValueError):
                rt.classify(bow, 82, 82, roll)
        for level, ilvl in ((83, 82), (82, 0), (82, 101), ('82', 82), (82, 82.0)):
            with self.subTest(level=level, ilvl=ilvl), self.assertRaises(ValueError):
                rt.classify(bow, level, ilvl, [175])
        with self.assertRaisesRegex(ValueError, 'no whole-number roll'):
            rt.classify(self.tiers('Bows', 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating'), 81, 82, [75])
        with self.assertRaises(ValueError):
            rt.classify(self.tiers('Bows', 'PhysicalDamage'), 75, 82, [30])


class Evaluate(Snapshot):
    def run_check(self, slot, base, ilvl, goals, lines=None, **item):
        payload = dict(slot=slot, base=self.base(slot, base), ilvl=ilvl, goals=goals)
        if lines is not None:
            payload['current'] = block(base, ilvl, lines, **item)
        return self.send(payload)

    def send(self, payload):
        before = copy.deepcopy(payload)
        result = rt.evaluate(self.db, payload)
        self.assertEqual(payload, before)
        self.assertEqual(set(result), {'checks', 'warnings'})
        json.dumps(result)
        for check in result['checks']:
            self.assertEqual(set(check), {'family', 'status', 'message'})
            self.assertIn(check['status'], rt.STATUSES)
            self.assertTrue(check['message'].strip())
        self.assertTrue(all(isinstance(w, str) and w for w in result['warnings']))
        self.last = result
        return {x['family']: x['status'] for x in result['checks']}

    def message(self, family):
        return next(x['message'] for x in self.last['checks'] if x['family'] == family)

    def test_design_mode_reports_each_roll_goal_as_open(self):
        goals = [goal('LocalPhysicalDamagePercent', 75, [160]), goal('PhysicalDamage', 65, [28, 50]),
                 goal('IncreasedAttackSpeed', 37), goal('IncreaseSocketedGemLevel', 55, optional=True)]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals),
                         dict(LocalPhysicalDamagePercent='open', PhysicalDamage='open'))
        self.assertEqual([x['family'] for x in self.last['checks']], ['LocalPhysicalDamagePercent', 'PhysicalDamage'])
        text = self.message('LocalPhysicalDamagePercent')
        self.assertIn('"160% increased Physical Damage"', text)
        self.assertIn('Tyrannical ((155—169)% increased Physical Damage, level 75) can miss it', text)
        self.assertIn('clears with 160 to 169', text)
        self.assertIn('Merciless ((170—179)% increased Physical Damage, level 82) always clears it', text)
        flat = self.message('PhysicalDamage')
        self.assertIn('Flaring (Adds (26—39) to (44—66) Physical Damage, level 75) can miss it', flat)
        self.assertTrue(any('higher tier does not guarantee' in w and 'Flaring' in w for w in self.last['warnings']))
        # One item level lower the better tier is gone, and the message says so.
        self.run_check('Bows', 'Warmonger Bow', 77, goals[:1] + goals[2:])
        self.assertIn('Above item level 77, Merciless (level 82) would always clear it', self.message('LocalPhysicalDamagePercent'))

    def test_whole_tier_minimum_needs_no_number_check(self):
        self.run_check('Bows', 'Warmonger Bow', 82, [goal('LocalPhysicalDamagePercent', 75, [155]),
                                                     goal('IncreasedAttackSpeed', 37), goal('PhysicalDamage', 65)])
        self.assertIn('Every roll of Tyrannical and Merciless clears it', self.message('LocalPhysicalDamagePercent'))
        self.assertEqual(self.last['warnings'], [rt.SCOPE])

    def test_goals_without_a_minimum_give_no_check(self):
        goals = [goal('LocalPhysicalDamagePercent', 75), goal('IncreasedAttackSpeed', 37), dict(goal('PhysicalDamage', 65), roll_min=None)]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals), {})
        self.assertEqual(self.last, dict(checks=[], warnings=[]))
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals, ['160% increased Physical Damage']), {})

    def test_plain_line_is_met_or_missed_by_its_own_number(self):
        lines = ['160% increased Physical Damage', '18% increased Attack Speed']
        goals = lambda speed: [goal('LocalPhysicalDamagePercent', 75, [158]), goal('IncreasedAttackSpeed', 37, [speed])]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(18), lines),
                         dict(LocalPhysicalDamagePercent='met', IncreasedAttackSpeed='met'))
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(19), lines),
                         dict(LocalPhysicalDamagePercent='met', IncreasedAttackSpeed='missed'))
        text = self.message('IncreasedAttackSpeed')
        self.assertIn('of Acclaim shows 18% increased Attack Speed, below the minimum', text)
        self.assertIn('Another addition cannot replace or reroll it', text)

    def test_blocked_family_is_told_apart_from_an_open_one(self):
        goals = [goal('IncreasedAttackSpeed', 37, [19]), goal('CriticalStrikeChanceIncrease', 59, [50])]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals, ['17% increased Attack Speed']),
                         dict(IncreasedAttackSpeed='missed', CriticalStrikeChanceIncrease='open'))
        self.assertIn('occupied below your minimum', self.message('IncreasedAttackSpeed'))
        self.assertIn('Not on the item', self.message('CriticalStrikeChanceIncrease'))
        self.assertIn('of Unmaking ((57—66)% increased Critical Hit Chance, level 73) always clears it',
                      self.message('CriticalStrikeChanceIncrease'))

    def test_hybrid_total_is_proven_only_outside_its_span(self):
        # 250% is Merciless (170—179) plus Dictator's (75—79). The text leaves 171 to 175 for Merciless.
        # The flat damage line fills the third prefix, so no small accuracy prefix can join a lower hybrid.
        lines = ['250% increased Physical Damage', '+180 to Accuracy Rating', 'Adds 30 to 50 Physical Damage']
        for roll, want in ((170, 'met'), (171, 'met'), (172, 'unknown'), (175, 'unknown'), (176, 'missed'), (179, 'missed')):
            goals = [goal('LocalPhysicalDamagePercent', 82, [roll]), goal('PhysicalDamage', 65)]
            self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals, lines),
                             dict(LocalPhysicalDamagePercent=want), roll)
        self.run_check('Bows', 'Warmonger Bow', 82, [goal('LocalPhysicalDamagePercent', 82, [174])], lines)
        text = self.message('LocalPhysicalDamagePercent')
        self.assertIn('Merciless holds 171 to 175% increased Physical Damage of the total "250% increased Physical Damage"', text)
        self.assertIn("shared with Dictator's", text)
        self.assertIn('advanced item description', text)
        # With a free prefix a third reading appears: Precise, Emperor's and a Merciless roll of 176 to 179.
        self.run_check('Bows', 'Warmonger Bow', 82, [goal('LocalPhysicalDamagePercent', 82, [176])], lines[:2])
        self.assertEqual(self.last['checks'][0]['status'], 'unknown')
        self.assertIn("shared with Emperor's", self.message('LocalPhysicalDamagePercent'))

    def test_verdicts_never_contradict_the_rolls_that_made_the_item(self):
        # Items are built from known rolls. A proven status has to agree with them. Unknown is always allowed.
        payload = dict(slot='Bows', base=self.base('Bows', 'Warmonger Bow'), ilvl=82)
        seen = Counter()
        for own, hybrid, roll in product((170, 179), (75, 79), (170, 174, 179)):
            text = block('Warmonger Bow', 82, [f'{own + hybrid}% increased Physical Damage', '+180 to Accuracy Rating'])
            status = self.send(dict(payload, current=text, goals=[goal('LocalPhysicalDamagePercent', 82, [roll])]))
            self.assertIn(status['LocalPhysicalDamagePercent'], ('unknown', 'met' if own >= roll else 'missed'), (own, hybrid, roll))
            seen[status['LocalPhysicalDamagePercent']] += 1
        flat = {65: ((21, 31), (36, 53)), 75: ((26, 39), (44, 66))}
        for level, (low, high) in flat.items():
            for (a, b), (chosen, need) in product(product(low, high), ((65, [28, 50]), (75, [28, 50]), (75, [39, 66]))):
                text = block('Warmonger Bow', 82, [f'Adds {a} to {b} Physical Damage'])
                status = self.send(dict(payload, current=text, goals=[goal('PhysicalDamage', chosen, need)]))
                truth = level >= chosen and a >= need[0] and b >= need[1]
                self.assertIn(status['PhysicalDamage'], ('unknown', 'met' if truth else 'missed'), (level, a, b, chosen, need))
                seen[status['PhysicalDamage']] += 1
        self.assertTrue(seen['met'] and seen['missed'] and seen['unknown'], seen)

    def test_tier_readings_that_disagree_stay_unknown_until_one_is_picked(self):
        # "Adds 30 to 50" fits Tempered (level 65) and Flaring (level 75).
        goals = [goal('LocalPhysicalDamagePercent', 75, [158]), goal('PhysicalDamage', 75, [28, 46])]
        lines = ['160% increased Physical Damage', 'Adds 30 to 50 Physical Damage']
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals, lines),
                         dict(LocalPhysicalDamagePercent='met', PhysicalDamage='unknown'))
        self.assertIn('2 readings that disagree', self.message('PhysicalDamage'))
        payload = dict(slot='Bows', base=self.base('Bows', 'Warmonger Bow'), ilvl=82, goals=goals,
                       current=block('Warmonger Bow', 82, lines))
        options = whole_item.plan(self.db, payload)['readings']
        self.assertEqual(len(options), 2)
        got = {}
        for option in options:
            self.send(dict(payload, reading=option['value']))
            got['Flaring' in option['label']] = (self.last['checks'][1]['status'], self.message('PhysicalDamage'))
        self.assertEqual((got[True][0], got[False][0]), ('met', 'missed'))
        self.assertIn('Using the reading you selected', got[True][1])
        # The lower tier blocks the goal even though its numbers clear, and the message says what would change that.
        self.assertIn('Tempered (level 65) is below the selected Flaring (level 75)', got[False][1])
        self.assertIn('select Tempered as the minimum tier', got[False][1])
        self.assertEqual(self.send(dict(payload, reading='[]')), dict(LocalPhysicalDamagePercent='unknown', PhysicalDamage='unknown'))

    def test_readings_that_agree_are_proven_together(self):
        # Both tiers fit "Adds 26 to 44", and both sit below "Adds 28 to 50".
        goals = [goal('PhysicalDamage', 65, [28, 50]), goal('IncreasedAttackSpeed', 37)]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 77, goals, ['Adds 26 to 44 Physical Damage']),
                         dict(PhysicalDamage='missed'))
        self.assertIn('2 readings that agree', self.message('PhysicalDamage'))
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 77, goals, ['Adds 30 to 52 Physical Damage']),
                         dict(PhysicalDamage='met'))
        # One number short is a miss, whichever tier it is.
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 77, goals, ['Adds 31 to 49 Physical Damage']),
                         dict(PhysicalDamage='missed'))

    def test_lower_tier_agrees_with_the_planner(self):
        goals = [goal('LocalPhysicalDamagePercent', 82, [172]), goal('IncreasedAttackSpeed', 37), goal('PhysicalDamage', 65)]
        lines = ['160% increased Physical Damage']
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals, lines), dict(LocalPhysicalDamagePercent='missed'))
        self.assertIn('Tyrannical (level 75) is below the selected Merciless (level 82)', self.message('LocalPhysicalDamagePercent'))
        # The planner's own reader holds the same line below the selected tier.
        payload = dict(slot='Bows', base=self.base('Bows', 'Warmonger Bow'), ilvl=82, goals=goals)
        base, ilvl, slot, targets = whole_item.choices(self.db, payload)
        (rarity, held, used), crafted = whole_item.read_start(self.db, block('Warmonger Bow', 82, lines), base, ilvl, slot, targets)
        self.assertLess(held['LocalPhysicalDamagePercent'], targets['LocalPhysicalDamagePercent']['level'])

    def test_magic_item(self):
        goals = [goal('LocalPhysicalDamagePercent', 82, [175]), goal('IncreasedAttackSpeed', 37, [18])]
        got = self.run_check('Bows', 'Warmonger Bow', 82, goals, ['176% increased Physical Damage'],
                             rarity='Magic')
        self.assertEqual(got, dict(LocalPhysicalDamagePercent='met', IncreasedAttackSpeed='open'))

    def test_crafted_line_alone_is_read_by_its_number(self):
        lines = ['{crafted}15% increased Attack Speed', '160% increased Physical Damage', 'Adds 30 to 50 Physical Damage']
        goals = lambda speed: [goal('IncreasedAttackSpeed', 30, [speed]), goal('LocalPhysicalDamagePercent', 75, [158])]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(15), lines),
                         dict(IncreasedAttackSpeed='met', LocalPhysicalDamagePercent='met'))
        self.assertTrue(any('crafted line' in w for w in self.last['warnings']))
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(16), lines)['IncreasedAttackSpeed'], 'missed')
        self.assertIn('The crafted line shows "15% increased Attack Speed", below the minimum', self.message('IncreasedAttackSpeed'))
        # Greater Essence of Haste equals Renown (level 30). It is not Acclaim (level 37).
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, [goal('IncreasedAttackSpeed', 37, [17])], lines),
                         dict(IncreasedAttackSpeed='missed'))
        flat = ['{crafted}Adds 20 to 35 Physical Damage', '160% increased Physical Damage']
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, [goal('PhysicalDamage', 60, [20, 35])], flat),
                         dict(PhysicalDamage='met'))
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, [goal('PhysicalDamage', 60, [20, 36])], flat),
                         dict(PhysicalDamage='missed'))

    def test_crafted_number_that_could_hide_a_hybrid_proves_no_pass(self):
        # A hybrid physical and accuracy prefix could sit in both lines. The untagged reader cannot see it.
        lines = ['{crafted}+300 to Accuracy Rating', '60% increased Physical Damage', '12% increased Attack Speed']
        goals = lambda accuracy: [goal('IncreasedAccuracy', 58, [accuracy]), goal('LocalPhysicalDamagePercent', 8, [55]),
                                  goal('IncreasedAttackSpeed', 22, [12])]
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(250), lines),
                         dict(IncreasedAccuracy='unknown', LocalPhysicalDamagePercent='unknown', IncreasedAttackSpeed='met'))
        self.assertIn('only if that number is this modifier alone', self.message('IncreasedAccuracy'))
        self.assertIn('merged into the crafted line', self.message('LocalPhysicalDamagePercent'))
        # Below the minimum stays a miss: a merged total could only lower the modifier's own share.
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(310), lines)['IncreasedAccuracy'], 'missed')
        # With no physical line on the item, no hybrid can hide.
        clean = ['{crafted}+300 to Accuracy Rating', '12% increased Attack Speed']
        self.assertEqual(self.run_check('Bows', 'Warmonger Bow', 82, goals(250)[::2], clean),
                         dict(IncreasedAccuracy='met', IncreasedAttackSpeed='met'))

    def test_item_that_cannot_be_read_proves_nothing(self):
        goals = [goal('IncreasedAttackSpeed', 37, [18]), goal('LocalPhysicalDamagePercent', 75)]
        good = block('Warmonger Bow', 82, ['18% increased Attack Speed'])
        bow = self.base('Bows', 'Warmonger Bow')
        payload = lambda text, **more: dict(dict(slot='Bows', base=bow, ilvl=82, goals=goals, current=text), **more)
        self.assertEqual(self.send(payload(good)), dict(IncreasedAttackSpeed='met'))
        for text in [good.replace('Implicits: 0\n', ''),                                   # no line boundary
                     good.replace('18% increased', '{fractured}18% increased'),            # tag the planner refuses
                     good + '\n{crafted}+300 to Accuracy Rating\n{crafted}Adds 20 to 35 Physical Damage',
                     good + '\nCorrupted', good.replace('Rare', 'Unique'), good.replace('Rare\nTest Item', 'Normal'),
                     good.replace('Item Level: 82', 'Item Level: 81'), good.replace('Warmonger Bow', 'Ironwood Shortbow'),
                     good + '\nA line no table knows', good.replace('18%', '99%'), 'not an item']:
            with self.subTest(text=text[-60:]):
                self.assertEqual(self.send(payload(text)), dict(IncreasedAttackSpeed='unknown'))
                self.assertIn('Nothing is proven from the pasted item', self.message('IncreasedAttackSpeed'))
                self.assertTrue(any(w.startswith('Roll checks held.') for w in self.last['warnings']))

    def test_same_rules_on_other_classes(self):
        goals = [goal('IncreasedLife', 38, [90]), goal('ColdResistance', 60, [34]), goal('FireResistance', 48, [28]),
                 goal('LightningResistance', 60, [33])]
        lines = ['+95 to maximum Life', '+33% to Cold Resistance', '+28% to Fire Resistance']
        got = self.run_check('Rings', 'Ruby Ring', 70, goals, lines, implicits=['+25% to Fire Resistance'])
        self.assertEqual(got, dict(IncreasedLife='met', ColdResistance='missed', FireResistance='met', LightningResistance='open'))
        self.assertTrue(any('outside the cross-checked' in w for w in self.last['warnings']))
        # Catalyst quality scales what the ring displays. The roll underneath is then not readable.
        ring = block('Ruby Ring', 70, lines, implicits=['+25% to Fire Resistance'])
        payload = dict(slot='Rings', base=self.base('Rings', 'Ruby Ring'), ilvl=70, goals=goals[:1])
        for field in ('Catalyst: Flesh\nCatalystQuality: 20', 'Quality (Life Modifiers): +20% (augmented)'):
            text = ring.replace('Item Level: 70', field + '\nItem Level: 70')
            self.assertEqual(self.send(dict(payload, current=text)), dict(IncreasedLife='unknown'), field)
        self.assertEqual(self.send(dict(payload, current=ring.replace('Item Level: 70', 'Quality: 20\nItem Level: 70'))),
                         dict(IncreasedLife='met'))
        goals = [goal('IncreasedLife', 54, [130]), goal('MovementVelocity', 65), goal('ColdResistance', 60, [31])]
        got = self.run_check('Boots_dex', 'Flared Boots', 70, goals, ['+128 to maximum Life', '30% increased Movement Speed'])
        self.assertEqual(got, dict(IncreasedLife='missed', ColdResistance='open'))
        self.assertIn('Every roll of of the Polar Bear clears it', self.message('ColdResistance'))

    def test_malformed_targets_raise_like_the_planner(self):
        bow = self.base('Bows', 'Warmonger Bow')
        send = lambda goals, **more: rt.evaluate(self.db, dict(dict(slot='Bows', base=bow, ilvl=82, goals=goals), **more))
        for roll in ([180], [169], [], [175, 176], [175.5], ['175'], [True], 175, {'0': 175}):
            with self.subTest(roll=roll), self.assertRaises(ValueError):
                send([goal('LocalPhysicalDamagePercent', 82, roll)])
        with self.assertRaisesRegex(ValueError, 'no whole-number roll'):
            send([goal('LocalIncreasedPhysicalDamagePercentAndAccuracyRating', 81, [75])])
        with self.assertRaisesRegex(ValueError, 'no whole-number roll'):
            send([goal('IncreaseSocketedGemLevel', 55, [3])])
        with self.assertRaises(ValueError):
            send([goal('LocalPhysicalDamagePercent', 82, [175])], current=['text'])
        for bad in (dict(slot='Bows', base=bow, ilvl=82, goals=[]), dict(slot='Nope', base=bow, ilvl=82, goals=[goal('X', 1)]),
                    dict(slot='Bows', base=bow, ilvl=82, goals=[goal('LocalPhysicalDamagePercent', 81, [175])])):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(ValueError):
                rt.evaluate(self.db, bad)

    def test_tier_above_item_level_is_flagged(self):
        got = self.run_check('Bows', 'Warmonger Bow', 77, [goal('LocalPhysicalDamagePercent', 82, [175])])
        self.assertEqual(got, dict(LocalPhysicalDamagePercent='open'))
        self.assertIn('Nothing at or above it can roll at item level 77', self.message('LocalPhysicalDamagePercent'))
        self.assertTrue(any('cannot be met at item level 77' in w for w in self.last['warnings']))

    def test_database_stays_read_only(self):
        self.run_check('Bows', 'Warmonger Bow', 82, [goal('IncreasedAttackSpeed', 37, [18])], ['18% increased Attack Speed'])
        self.assertEqual(self.db.total_changes, 0)


if __name__ == '__main__':
    unittest.main()
