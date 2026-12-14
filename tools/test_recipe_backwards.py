import json, unittest
from item_reader import inspect, connect
from recipe_backwards import derive, EXAMPLE_BOW


def block(lines, base='Warmonger Bow', ilvl=77, rarity='Rare', implicits=()):
    head = f'Rarity: {rarity}\nTest Item\n{base}\nItem Level: {ilvl}\nImplicits: {len(implicits)}\n'
    return head + '\n'.join([*implicits, *lines])


PHYS, SPEED, LIFE = '162% increased Physical Damage', '18% increased Attack Speed', 'Gain 75 Life per enemy killed'
ABRASION = '{crafted}Adds 20 to 35 Physical Damage'
HASTE = '{crafted}15% increased Attack Speed'
ICE = '{crafted}Gain 18% of Damage as Extra Cold Damage'
HYSTERIA = '{crafted}38% increased Damage with Bow Skills'


class Backwards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)

    def run_item(self, text):
        out = derive(self.db, inspect(self.db, text))
        json.dumps(out)
        self.assertEqual(set(out), {'routes', 'warnings'})
        for r in out['routes']:
            self.assertEqual(set(r), {'start', 'steps', 'result', 'risk', 'materials'})
            self.assertTrue(all(isinstance(r[k], str) and r[k] for k in ('start', 'result', 'risk')))
            self.assertTrue(r['steps'] and all(isinstance(s, str) and s for s in r['steps']))
            self.assertTrue(r['materials'] and all(type(n) is int and n > 0 for n in r['materials'].values()))
            self.assertNotRegex(' '.join(r['steps']) + r['risk'], r'\d\s?%\s(chance|odds)|probab')
        if not out['routes']:
            self.assertTrue(out['warnings'])
        return out

    def test_greater_abrasion_exact_bow(self):
        out = self.run_item(EXAMPLE_BOW)
        first = out['routes'][0]
        self.assertEqual(first['materials'], {'Greater Essence of Abrasion': 1})
        self.assertIn('Magic Warmonger Bow, item level 77', first['start'])
        self.assertIn('"Tyrannical"', first['start'])
        self.assertIn('"of Acclaim"', first['start'])
        self.assertIn('Rebuilds 3 of 3', first['result'])
        self.assertIn('DETERMINATE_COMPLETE', first['risk'])
        self.assertEqual(len(out['routes']), 3)  # the pair and each single line
        self.assertTrue(any('PhysicalDamage itself' in s for s in out['routes'][2]['steps']))

    def test_greater_haste_from_magic_with_leftovers(self):
        out = self.run_item(block([PHYS, HASTE, LIFE, 'Adds 45 to 70 Cold Damage']))
        self.assertTrue(out['routes'])
        self.assertTrue(all(r['materials'] == {'Greater Essence of Haste': 1} for r in out['routes']))
        # Magic holds one prefix and one suffix: no start with both prefixes.
        self.assertFalse(any('Physical Damage' in r['start'] and 'Cold Damage' in r['start'] for r in out['routes']))
        self.assertTrue(all('Not reproduced by this route' in r['result'] for r in out['routes']))

    def test_perfect_ice_dextral_only(self):
        out = self.run_item(block([PHYS, ICE, SPEED]))
        self.assertEqual(len(out['routes']), 1)
        r = out['routes'][0]
        self.assertEqual(r['materials'], {'Perfect Essence of Ice': 1, 'Omen of Dextral Crystallisation': 1})
        self.assertIn('one disposable suffix', r['start'])
        self.assertIn('"Tyrannical"', r['start'])
        self.assertIn('1 of 2 modelled removal branches', r['risk'])
        self.assertIn('not odds', r['risk'])
        self.assertTrue(any('Sinistral' in w and 'pool_row' in w for w in out['warnings']))

    def test_perfect_ice_below_listed_level_is_explained(self):
        out = self.run_item(block([PHYS.replace('162', '140'), ICE], base='Ironwood Shortbow', ilvl=70))
        self.assertEqual(out['routes'], [])
        self.assertTrue(any('MISSING_EVIDENCE' in w for w in out['warnings']))

    def test_hysteria_both_directions(self):
        out = self.run_item(block([HYSTERIA, '+1 to Level of all Projectile Skills', '10% increased Attack Speed'],
                                  base='Primed Quiver', ilvl=65, implicits=['8% increased Attack Speed']))
        omens = [next(k for k in r['materials'] if 'Omen' in k) for r in out['routes']]
        self.assertEqual(omens, ['Omen of Sinistral Crystallisation', 'Omen of Dextral Crystallisation'])
        self.assertIn('Rebuilds 3 of 3', out['routes'][0]['result'])
        self.assertIn('one disposable prefix', out['routes'][0]['start'])
        self.assertIn('2 of 3 modelled removal branches', out['routes'][1]['risk'])

    def test_out_of_scope_reasons(self):
        cases = {'no {crafted} line': block([PHYS, SPEED]),
                 'more than one {crafted}': block([PHYS, ABRASION, HASTE]),
                 'finished rare': block([PHYS], rarity='Magic'),
                 'fractured': block(['{fractured}' + PHYS, ABRASION]),
                 'special item state': block([PHYS, ABRASION, 'Corrupted']),
                 'do not resolve to one structural reading': block([ABRASION]),
                 'Out of scope': block([ABRASION, PHYS], base='Tribal Bow', ilvl=58).replace('Implicits: 0\n', '')}
        for reason, text in cases.items():
            with self.subTest(reason=reason):
                out = self.run_item(text)
                self.assertEqual(out['routes'], [])
                self.assertIn(reason, out['warnings'][0])
        self.assertEqual(derive(self.db, {})['routes'], [])


if __name__ == '__main__':
    unittest.main()
