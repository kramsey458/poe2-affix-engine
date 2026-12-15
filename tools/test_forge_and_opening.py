"""Tests for multi-Forgemark batching, equivalent ordinary routes, normal-base opening costs, and filler odds."""
import unittest
import desktop
from craft_loop import Q, envelope
from starts import connect
from test_reverse_tiers import RARE


MULTI_FRAC_BOW = """Rarity: RARE
Test Bow
Warmonger Bow
Item Level: 78
Implicits: 0
{fractured}162% increased Physical Damage
{fractured}Adds 26 to 45 Physical Damage
19% increased Attack Speed
+3 to Level of all Projectile Skills
+140 to Accuracy Rating
+30 to Dexterity
"""

LOW_FRAC_HELM = """Rarity: RARE
Test Mask
Tribal Mask
Item Level: 44
Implicits: 0
{fractured}+55 to maximum Life
+22% to Fire Resistance
+20% to Cold Resistance
"""

RING_WELL = """Rarity: RARE
Test Ring
Gold Ring
Item Level: 80
Implicits: 1
10% increased Rarity of Items found
+90 to maximum Life
Adds 10 to 18 Physical Damage to Attacks
{desecrated}+35% to Fire Resistance
+30% to Cold Resistance
+25 to Dexterity
"""


class ForgeAndOpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)

    def test_envelope_handles_generators(self):
        gen = ((Q(i, 10), Q(i + 1, 10)) for i in (1, 3, 2))
        self.assertEqual(envelope(gen), (Q(1, 10), Q(4, 10)))
        self.assertEqual(envelope(x for x in ()), (Q(0), Q(1)))

    def test_multi_fracture_mark_batch_and_equivalent_route(self):
        res = desktop.api_reverse(self.db, {'text': MULTI_FRAC_BOW})
        routes = res['routes']
        batch_routes = [r for r in routes if any(a.get('kind') == 'mark_batch' for a in r.get('actions', []))]
        self.assertTrue(batch_routes, 'Expected a mark_batch route for two ordinary fractured prefixes')
        r = batch_routes[0]
        self.assertFalse(r['gaps'])
        self.assertTrue(r['conditions'])
        equiv = [x for x in routes if x.get('equivalent')]
        self.assertTrue(equiv, 'Expected an equivalent ordinary route without fracture tags')
        self.assertFalse(equiv[0]['gaps'])

    def test_low_count_fracture_warns_on_open_opposite_side(self):
        res = desktop.api_reverse(self.db, {'text': LOW_FRAC_HELM})
        batch_routes = [r for r in res['routes'] if any(a.get('kind') == 'mark_batch' for a in r.get('actions', []))]
        self.assertTrue(batch_routes)
        conds = ' '.join(batch_routes[0].get('conditions', []))
        self.assertIn('opposite-side slot is open', conds)
        self.assertIn('item-level cap of 64', conds)

    def test_normal_base_opening_and_retry_pricing(self):
        res = desktop.api_reverse(self.db, {'text': RARE})
        r = res['routes'][0]
        self.assertIn('opening', r)
        self.assertIn('chance', r['opening'])
        priced = desktop.api_retry(self.db, {
            'text': RARE, 'route': 0, 'after': -1,
            'observations': {'5': {'percent': 25}}, 'rounds': 1, 'normal': 'pool',
        })
        self.assertIn('normal', priced)
        self.assertIn('Orb of Transmutation', priced['normal']['spend'])
        self.assertEqual(priced['normal']['spend']['Orb of Transmutation'], {'lo': 1, 'hi': 1})
        self.assertLessEqual(priced['normal']['finish']['hi'], priced['finish']['hi'])

    def test_ring_desecration_historical_scenario_and_echo_guard(self):
        res = desktop.api_reverse(self.db, {'text': RING_WELL})
        r = res['routes'][0]
        well_steps = [e for e in r['ledger']['steps'] if e.get('scenario') and e['scenario'].get('no_echo')]
        self.assertTrue(well_steps, 'Expected historical 563-window ring scenario on ordinary-pool desecrated ring mod')
        step_id = str(well_steps[0]['step'])
        ok = desktop.api_retry(self.db, {
            'text': RING_WELL, 'route': 0, 'after': well_steps[0]['step'] - 1,
            'observations': {step_id: {'model': 'alternative'}}, 'rounds': 2, 'echoes': False,
        })
        self.assertGreater(ok['finish']['lo'], 0)
        with self.assertRaises(desktop.Refused):
            desktop.api_retry(self.db, {
                'text': RING_WELL, 'route': 0, 'after': well_steps[0]['step'] - 1,
                'observations': {step_id: {'model': 'alternative'}}, 'rounds': 2, 'echoes': True,
            })


if __name__ == '__main__':
    unittest.main()
