"""Checks the upgrade planner's shape, bounds and refusals. No live game behaviour is asserted."""
import hashlib
import json
import unittest

import progression
import starts


def bow(damage='134-214', speed='1.15', extra=''):
    return ('Item Class: Bows\nRarity: Rare\nAgony Breeze\nHeavy Bow\n--------\n'
            f'Physical Damage: {damage}\n{extra}Attacks per Second: {speed}\n--------\nItem Level: 68\n--------\n'
            'Mark Skills have +1 to Limit (implicit)\n--------\n85% increased Physical Damage\n+25 to Dexterity\n')


def ask(c, **over):
    return progression.recommend(c, dict(current=bow(), map_tier=8, max_ilvl=72, quality=20) | over)


class Planner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = starts.connect()

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def test_shape(self):
        out = ask(self.c)
        json.dumps(out)
        self.assertEqual(set(out), {'summary', 'warnings', 'routes'})
        self.assertTrue(all(isinstance(w, str) for w in out['warnings']))
        for r in out['routes']:
            self.assertEqual(set(r), {'start', 'steps', 'materials', 'result', 'risk'})
            self.assertTrue(all(isinstance(s, str) for s in r['steps']))
            self.assertTrue(all(isinstance(k, str) and type(v) is int and v > 0 for k, v in r['materials'].items()))
        self.assertEqual(sum(r['start'].startswith('Keep the current') for r in out['routes']), 1)
        self.assertIn('not character DPS', out['summary'])
        self.assertTrue(any('not character DPS' in w for w in out['warnings']))
        self.assertTrue(any('+25 to Dexterity' in w for w in out['warnings']))
        self.assertTrue(any('not derived from map tier' in w for w in out['warnings']))

    def test_weak_bow_gets_named_start(self):
        out = ask(self.c)
        self.assertIn('Worth making', out['summary'])
        first = out['routes'][0]
        self.assertIn('certain on modeled weapon input only', out['summary'])
        self.assertNotIn('Cruel', first['start'])  # the headline is the minimum start, not the top pair
        self.assertIn("Ceiling for comparison, not required: 'Cruel Cavalry Bow of Acclaim'", first['result'])
        self.assertIn("'Cruel Cavalry Bow of Acclaim'", out['summary'])
        self.assertIn('Minimum qualifying start', first['result'])
        self.assertTrue(out['routes'][-1]['start'].startswith('Keep the current'))
        ice = next(r for r in out['routes'] if 'Greater Essence of Ice' in r['start'])
        self.assertEqual(ice['materials']['Greater Essence of Ice'], 1)
        self.assertIn('Adds (31—38) to (47—59) Cold Damage', ice['result'])
        self.assertTrue(any(s.startswith('Sufficient start') for s in ice['steps']))
        self.assertTrue(any('20%' in s for s in ice['steps']))

    def test_minimum_pairs_are_a_real_frontier(self):
        out = ask(self.c)
        regal = next(r for r in out['routes'] if r['start'].startswith('Regal finish'))
        text = ' '.join(regal['steps'])
        base = progression._bases(self.c, 72)[0]
        cur, patch = progression.read_display(self.c, bow())
        P, S = progression._tiers(self.c, progression.PHYS, 72), progression._tiers(self.c, progression.SPEED, 72)
        ok = {(i, j) for i, p in enumerate(P) for j, s in enumerate(S)
              if progression._try(patch, cur, progression._build(base, 20, p, s)) == 'UPGRADE'}
        edge = {t for t in ok if (t[0] == 0 or (t[0] - 1, t[1]) not in ok) and (t[1] == 0 or (t[0], t[1] - 1) not in ok)}
        self.assertTrue(edge and (len(P) - 1, len(S) - 1) in ok)
        named = [t for t in edge if f"'{progression._line(P[t[0]])}'" in text and f"'{progression._line(S[t[1]])}'" in text]
        self.assertEqual(sorted(named), sorted(edge))  # every minimum pair is named, chosen or alternative
        self.assertTrue(any(f"prefix '{P[i]['name']}' and suffix '{S[j]['name']}'" in regal['start'] for i, j in edge))
        self.assertLess(min(i + j for i, j in edge), len(P) + len(S) - 2)  # weaker than the top pair

    def test_costs_separate_found_from_rolled(self):
        out = ask(self.c, stock={'Greater Essence of Ice': 1, 'Orb of Transmutation': 2})
        text = json.dumps(out, ensure_ascii=False)
        for r in out['routes']:
            self.assertFalse({'Orb of Transmutation', 'Orb of Augmentation'} & set(r['materials']))
            self.assertLessEqual(len(r['materials']), 1)
        ice = next(r for r in out['routes'] if 'Greater Essence of Ice' in r['start'])
        self.assertTrue(any('found start costs nothing extra' in s and 'tries needed are not modelled' in s
                            and '2 x Orb of Transmutation, 0 x Orb of Augmentation' in s for s in ice['steps']))
        self.assertTrue(any('finisher for a found start is in stock' in s for s in ice['steps']))
        for banned in ('one attempt', 'All materials', 'likely', 'chance of', 'expected', 'on average'):
            self.assertNotIn(banned, text)

    def test_one_prefix_haste_start(self):
        out = ask(self.c)
        haste = next(r for r in out['routes'] if r['start'].startswith('Haste finish with Greater Essence of Haste'))
        self.assertIn('one-prefix magic', haste['start'])
        self.assertEqual(haste['materials'], {'Greater Essence of Haste': 1})
        self.assertIn('Rare 1P1S', haste['result'])
        self.assertTrue(any('one prefix only' in s and 'with no suffix' in s for s in haste['steps']))
        self.assertTrue(any('1 Orb of Transmutation on a normal base' in s for s in haste['steps']))
        self.assertTrue(any('Do not use Orb of Augmentation' in s for s in haste['steps']))
        self.assertIn('Haste fallback', out['summary'])

    def test_strong_bow_is_kept(self):
        out = ask(self.c, current=bow('600-900', '1.40'))
        self.assertIn('keep the current bow', out['summary'])
        self.assertTrue(out['routes'][0]['start'].startswith('Keep the current'))
        self.assertEqual(out['routes'][0]['materials'], {})
        self.assertFalse(any('certainly higher' in r['result'] for r in out['routes']))
        self.assertTrue(all('Sufficient start: none' in ' '.join(r['steps']) for r in out['routes'][1:]))
        self.assertFalse(any('Ceiling' in r['result'] for r in out['routes']))

    def test_stock_orders_and_flags(self):
        out = ask(self.c, stock={'essence of ice': 2})
        self.assertIn('Essence of Ice [finisher on hand]', out['routes'][0]['start'])
        self.assertNotIn('Greater', out['routes'][0]['start'])
        self.assertIn('Stronger target worth gathering', out['summary'])
        greater = next(r for r in out['routes'] if 'Greater Essence of Ice' in r['start'])
        self.assertIn('[finisher to gather]', greater['start'])
        self.assertTrue(any('Missing from stock: 1 x Greater Essence of Ice' in s for s in greater['steps']))
        empty = ask(self.c, stock={})
        self.assertIn('gather it first', empty['summary'])

    def test_item_level_limits_tiers_and_essences(self):
        out = ask(self.c, max_ilvl=45)
        text = json.dumps(out, ensure_ascii=False)
        self.assertIn('Vicious Snakewood Shortbow of Acclaim', text)
        self.assertFalse(any('Greater Essence of Ice' in r['start'] or 'Cruel' in r['start'] for r in out['routes']))
        self.assertTrue(any('above item level 45' in w for w in out['warnings']))
        low = ask(self.c, max_ilvl=1)
        self.assertEqual(len(low['routes']), 2)  # keep, and a Regal on the only base

    def test_combined_elemental_falls_back(self):
        out = ask(self.c, current=bow(extra='Elemental Damage: 5-10, 20-150\n'))
        self.assertTrue(any('combined Elemental Damage' in w for w in out['warnings']))
        self.assertNotIn('cold input', out['routes'][0]['result'])

    def test_refusals(self):
        for over in (dict(map_tier=0), dict(map_tier=17), dict(map_tier=True), dict(max_ilvl=0), dict(max_ilvl=101),
                     dict(max_ilvl='70'), dict(quality=21), dict(quality=-1), dict(quality=5.0), dict(stock=[]),
                     dict(stock={'Regal Orb': -1}), dict(stock={'Regal Orb': '1'}), dict(current=None),
                     dict(current=bow().replace('Rare', 'Unique')), dict(current=bow('10-2')), dict(extra=1)):
            with self.subTest(over=over), self.assertRaises(ValueError):
                ask(self.c, **over)
        with self.assertRaises(ValueError):
            progression.recommend(self.c, [])

    def test_read_only_and_repeatable(self):
        path = starts.ROOT / 'ice-shot.sqlite'
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(ask(self.c, stock={'Regal Orb': 1}), ask(self.c, stock={'Regal Orb': 1}))
        self.assertEqual(before, hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == '__main__':
    unittest.main()
