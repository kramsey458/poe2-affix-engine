"""The guide as the interface sees it: payloads in, plain facts out, on the real snapshot."""
import copy
import json
import math
import unittest

import craft_guide as cg
import craft_policy as cp
import desktop
import whole_item
from starts import connect
from test_roll_targets import block

VERDICTS = {'done', 'keep', 'up', 'same', 'down', 'over'}


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)
        cls.presets = whole_item.catalogue(cls.db)['presets']

    def preset(self, i, **extra):
        p = self.presets[i]
        return dict(slot=p['slot'], base=p['base'], ilvl=p['ilvl'], goals=copy.deepcopy(p['goals']), **extra)

    def ask(self, payload):
        out = cg.guide(self.db, payload)
        json.dumps(out, allow_nan=False)
        return out

    def refused(self, pattern, payload):
        with self.assertRaisesRegex(ValueError, pattern):
            cg.guide(self.db, payload)

    # ----- advice -----
    def test_every_preset_gets_complete_advice(self):
        for i in (0, 2, 3, 4, 5):
            out = self.ask(self.preset(i))
            with self.subTest(self.presets[i]['label'].encode('ascii', 'replace').decode()):
                self.assertAlmostEqual(sum(o['chance'] for o in out['best']['outcomes']), 1, 9)
                self.assertLessEqual({o['verdict'] for o in out['best']['outcomes']}, VERDICTS)
                self.assertTrue(out['complete'])
                self.assertTrue(all(o['extra'] > -1e-3 for o in out['others']))
                # A fresh item costs its restart price less the base already in hand, and the list adds up to it.
                self.assertLess(out['cost']['here'], out['cost']['fresh'])
                spend = sum(m['spend'] for m in out['bill']['materials'])
                self.assertAlmostEqual(spend / out['cost']['fresh'], 1, 2)
                self.assertAlmostEqual(out['finish'] * out['bill']['bases'], 1, 2)

    def test_following_the_route_finishes_the_item(self):
        payload = self.preset(4)
        out = self.ask(payload)
        for step in range(40):
            if out['best']['kind'] == 'restart':
                self.fail('The route should not end in a restart.')
            good = max((o for o in out['best']['outcomes'] if o['verdict'] in ('done', 'keep', 'up')),
                       key=lambda o: o['chance'] * (out['cost']['here'] - o['cost']))
            if good['verdict'] == 'done':
                break
            out = self.ask(dict(payload, item=good["item"]))
            self.assertEqual(out['item'], good['item'])
            self.assertAlmostEqual(out['cost']['here'], good['cost'], 6)
        else:
            self.fail('No finish in 40 good results.')
        self.assertGreater(step, 1)

    def test_an_abandoned_target_roll_is_explained(self):
        item = dict(rarity='magic', targets={}, other={'P': [0, 0], 'S': [0, 1]})
        out = self.ask(self.preset(0, item=item))
        dropped = [o for o in out['best']['outcomes'] if o['events'] == ['hit'] and o['verdict'] == 'over']
        self.assertTrue(dropped)
        self.assertTrue(any('not a mistake' in f for f in out['best']['facts']))

    def test_item_states_survive_the_round_trip(self):
        request = cg.Request(self.db, self.preset(0))
        model = request.solve().model
        for n in model.live[::7] + sorted(model.rare_of) + [model.normal]:
            if model.finished(n):
                continue
            item = cg.from_state(model, n)
            self.assertEqual(cg.to_state(model, cg.check_item(request, item)), n)

    def test_a_finished_item_says_stop(self):
        item = dict(rarity='rare', targets={g['family']: 'have' for g in self.preset(4)['goals']}, other={'P': [0, 2], 'S': [0, 0]})
        out = self.ask(self.preset(4, item=item))
        self.assertTrue(out['finished'])
        self.assertNotIn('best', out)

    def test_repair_beats_starting_over_on_every_miss(self):
        """The reason the guide exists. Same weights, same pool, only the allowed ways of working differ."""
        for i in (0, 2, 5):
            cost = {m: cg.guide(self.db, self.preset(i, view='variant', variant=dict(method=m)))['cost'] for m in ('add', 'plain', 'full')}
            self.assertGreater(cost['add'], 1.1 * cost['plain'])
            self.assertGreater(cost['plain'], cost['full'])

    def test_optional_targets_are_left_out_and_named(self):
        payload = self.preset(0)
        payload['goals'][3]['optional'] = True
        out = self.ask(payload)
        self.assertEqual(len(out['target']), 3)
        self.assertEqual(len(out['optional']), 1)

    # ----- toolbox -----
    def test_toolbox_starts_from_listed_drop_levels(self):
        tools = lambda **box: {t['name']: t for t in self.ask(self.preset(4, toolbox=box))['tools']}
        early = tools(area=70)
        self.assertFalse(early['Perfect Exalted Orb']['on'])
        self.assertIn('79', early['Perfect Exalted Orb']['why'])
        self.assertTrue(early['Chaos Orb']['on'])
        self.assertTrue(tools(area=70, on=['Perfect Exalted Orb'])['Perfect Exalted Orb']['on'])
        self.assertFalse(tools(off=['Chaos Orb'])['Chaos Orb']['on'])
        self.assertTrue(early[cp.BASE]['on'])

    def test_whittling_waits_while_the_erasure_omens_are_on(self):
        whittle = lambda **box: next(t for t in self.ask(self.preset(4, toolbox=box))['tools'] if t['name'] == cp.WHITTLE)
        self.assertFalse(whittle()['on'])
        self.assertTrue(whittle(on=[cp.WHITTLE])['on'])
        self.assertTrue(whittle(area=78)['on'])
        self.assertEqual(self.ask(self.preset(4, toolbox=dict(on=[cp.WHITTLE])))['split'], min(g['level'] for g in self.preset(4)['goals']))

    def test_scarcity_changes_the_plan_not_the_odds(self):
        cheap = self.ask(self.preset(4))
        dear = self.ask(self.preset(4, toolbox=dict(scarcity={'Chaos Orb': 500, 'Greater Chaos Orb': 500, 'Perfect Chaos Orb': 500})))
        uses = lambda out: sum(m['mean'] for m in out['bill']['materials'] if 'Chaos' in m['name'])
        self.assertGreater(uses(cheap), 1)
        self.assertLess(uses(dear), uses(cheap) / 5)

    def test_equal_requests_share_one_solution(self):
        a = cg.Request(self.db, self.preset(4)).solve()
        item = dict(rarity='magic', targets={'IncreasedLife': 'have'}, other={})
        self.assertIs(cg.Request(self.db, self.preset(4, item=item)).solve(), a)
        self.assertIsNot(cg.Request(self.db, self.preset(4, toolbox=dict(off=['Chaos Orb']))).solve(), a)
        self.assertLessEqual(len(cg._solved), cg.MAX_SOLVED)

    # ----- questions about the plan -----
    def test_variants(self):
        base = self.ask(self.preset(4))['cost']['fresh']
        ask = lambda **v: cg.guide(self.db, self.preset(4, view='variant', variant=v))
        self.assertAlmostEqual(ask(method='full')['cost'] / base, 1, 6)
        for goal in self.preset(4)['goals']:
            self.assertLess(ask(relax=goal['family'])['cost'], base)
            self.assertLess(ask(drop=goal['family'])['cost'], base)
        for reading in ('even', 'all'):
            out = ask(assume=reading)
            self.assertTrue(out['next']['names'])
            self.assertTrue(.5 < out['cost'] / base < 2)
        payload = self.preset(4, view='variant', variant=dict(relax='IncreasedLife'))
        next(g for g in payload['goals'] if g['family'] == 'IncreasedLife')['level'] = 1
        self.assertIn('unavailable', cg.guide(self.db, payload))

    def test_stash_replay_reports_its_own_noise(self):
        payload = self.preset(4, view='stash')
        free = self.ask(payload)
        self.assertEqual(free['finished'], free['runs'])
        self.assertEqual(free['runs'], cg.REPLAYS[1])
        tight = self.ask(dict(payload, stash={cp.BASE: 1}))
        self.assertLess(tight['finished'], tight['runs'])
        self.assertTrue(tight['low'] <= tight['finished'] / tight['runs'] <= tight['high'])
        self.assertEqual(tight, self.ask(dict(payload, stash={cp.BASE: 1})))
        empty = self.ask(dict(payload, stash={'Orb of Transmutation': 0, 'Greater Orb of Transmutation': 0, 'Perfect Orb of Transmutation': 0}))
        self.assertEqual((empty['finished'], empty['low']), (0, 0))

    def test_far_out_of_reach_targets_get_no_number(self):
        payload = self.preset(1, toolbox=dict(area=70))
        out = self.ask(payload)
        self.assertTrue(out['unreachable'])
        self.assertFalse({'cost', 'bill', 'best'} & set(out))
        self.assertTrue(out['tools'])
        # Every way of working stops at the same ceiling, so a huge figure never sits next to a refusal.
        for method in ('add', 'plain'):
            self.assertEqual(cg.guide(self.db, self.preset(1, view='variant', variant=dict(method=method))), dict(unreachable=True))

    # ----- pasted items -----
    def bow(self, lines, level=70):
        return block('Ironwood Shortbow', level, lines)

    def test_pasted_item_lands_in_the_right_state(self):
        out = self.ask(self.preset(0, text=self.bow(['140% increased Physical Damage', '7% increased Attack Speed', 'Gain 15 Mana per enemy killed'])))
        self.assertEqual(out['item'], dict(rarity='rare', other={'P': [0, 0], 'S': [0, 1]}, targets=dict(
            LocalPhysicalDamagePercent='have', PhysicalDamage='missing', IncreasedAttackSpeed='low', IncreaseSocketedGemLevel='missing')))
        self.assertTrue(out['best']['names'])

    def test_pasted_fracture_is_kept_or_refused(self):
        out = self.ask(self.preset(0, text=self.bow(['{fractured}140% increased Physical Damage', 'Gain 15 Mana per enemy killed'])))
        self.assertEqual(out['item']['targets']['LocalPhysicalDamagePercent'], 'locked')
        self.assertTrue(all(o['removed'] is None or 'Physical' not in o['removed'] for o in out['best']['outcomes']))
        self.refused('can never leave', self.preset(0, text=self.bow(['140% increased Physical Damage', '{fractured}Gain 15 Mana per enemy killed'])))

    def test_ambiguous_tiers_are_asked_about(self):
        base = next(b['id'] for s in whole_item.catalogue(self.db)['slots'] if s['slot'] == 'Bows' for b in s['bases'] if b['name'] == 'Warmonger Bow')
        payload = dict(slot='Bows', base=base, ilvl=82, goals=[dict(family='PhysicalDamage', level=75), dict(family='IncreasedAttackSpeed', level=37)],
                       text=block('Warmonger Bow', 82, ['Adds 30 to 50 Physical Damage']))
        ask = self.ask(payload)['ask']
        states = {self.ask(dict(payload, reading=r['value']))['item']['targets']['PhysicalDamage'] for r in ask['readings']}
        self.assertEqual(states, {'have', 'low'})

    # ----- refusals -----
    def test_bad_requests_are_explained(self):
        item = lambda **x: self.preset(4, item=dict(dict(rarity='rare', targets={}, other={}), **x))
        for pattern, payload in [
                ('Unexpected request fields', self.preset(4, shell='x')),
                ('Unexpected toolbox fields', self.preset(4, toolbox=dict(prices={}))),
                ('Unknown currency', self.preset(4, toolbox=dict(on=['Mirror of Kalandra']))),
                ('Scarcity must be', self.preset(4, toolbox=dict(scarcity={'Chaos Orb': math.nan}))),
                ('Scarcity must be', self.preset(4, toolbox=dict(scarcity={'Chaos Orb': -1}))),
                ('area must be', self.preset(4, toolbox=dict(area=math.inf))),
                ('Unknown assumption', self.preset(4, assume=dict(sides='coin'))),
                ('Unknown view', self.preset(4, view='admin')),
                ('one thing at a time', self.preset(4, view='variant', variant={})),
                ('whole, non-negative', self.preset(4, view='stash', stash={'Chaos Orb': 1.5})),
                ('normal, magic or rare', item(rarity='unique')),
                ('no modifiers', item(rarity='normal', other={'P': [0, 1]})),
                ('at most 1 prefix', item(rarity='magic', other={'P': [0, 2]})),
                ('at most 3 prefixes', item(targets={'IncreasedLife': 'have'}, other={'P': [0, 3]})),
                ('missing, have, low', item(targets={'IncreasedLife': 'great'})),
                ('missing, have, low', item(targets={'Sneaky': 'have'})),
                ('one crafted and one fractured', item(targets={'ColdResistance': 'locked', 'FireResistance': 'locked'}))]:
            with self.subTest(pattern):
                self.refused(pattern, payload)
        payload = self.preset(4)
        payload['goals'][0]['level'] = 9999
        with self.assertRaises(ValueError):
            cg.guide(self.db, payload)

    def test_classes_without_weights_are_refused_not_guessed(self):
        cat = whole_item.catalogue(self.db)
        slot = next(s for s in cat['slots'] if s['slot'] == 'Tower_Shields')
        base = next(b for b in slot['bases'] if b['verified'] and (b['drop'] or 1) <= 80)
        family = next(f for f in slot['families'] if f['tiers'])
        payload = dict(slot=slot['slot'], base=base['id'], ilvl=80, goals=[dict(family=family['family'], level=min(t['level'] for t in family['tiers']))])
        self.refused('no usable weight', payload)

    def test_api_wraps_refusals(self):
        self.assertTrue(desktop.api_guide(self.db, self.preset(4))['best'])
        for bad in ([], {}, dict(slot='Bows'), self.preset(4, text=5)):
            with self.assertRaises(desktop.Refused) as caught:
                desktop.api_guide(self.db, bad)
            self.assertEqual(caught.exception.status, 422)


class Wording(unittest.TestCase):
    def test_short_labels(self):
        self.assertEqual(cg.short('(135—154)% increased Physical Damage'), '#% increased Physical Damage')
        self.assertEqual(cg.short('Adds (16—24) to (28—42) Physical Damage'), 'Adds # Physical Damage')
        self.assertEqual(cg.short('+3 to Level of all Projectile Skills'), '+# to Level of all Projectile Skills')
        self.assertEqual(cg.short('+(36—40)% to Cold Resistance'), '+#% to Cold Resistance')

    def test_percent(self):
        self.assertEqual([cg.percent(x) for x in (.5, .06, .0123, .00037, 1e-6)], ['50%', '6%', '1.2%', '0.037%', '<0.01%'])

    def test_wilson_interval(self):
        low, high = cg.wilson(50, 100)
        self.assertAlmostEqual(low, .404, 3)
        self.assertAlmostEqual(high, .596, 3)
        self.assertEqual(cg.wilson(0, 40)[0], 0)
        self.assertEqual(cg.wilson(40, 40)[1], 1)


if __name__ == '__main__':
    unittest.main()
