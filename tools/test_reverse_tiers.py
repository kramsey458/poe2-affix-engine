"""Per-step minimums must change the hit set without changing the pasted item."""
import unittest

import desktop
from starts import connect
from source_odds import accepts

RARE = """Rarity: Rare
Example
Ironwood Shortbow
Item Level: 82
Implicits: 0
58% increased Physical Damage
+132 to Accuracy Rating
Adds 22 to 37 Physical Damage
+32 to Dexterity
Leeches 8.4% of Physical Damage as Life
{desecrated}95% increased Physical Damage
{crafted}+2 to Level of all Attack Skills"""

ESSENCE = """Rarity: Rare
Example
Ironwood Shortbow
Item Level: 70
Implicits: 0
145% increased Physical Damage
15% increased Attack Speed
{crafted}Adds 20 to 33 Physical Damage"""

MAGIC = """Rarity: Magic
Ironwood Shortbow
Item Level: 70
Implicits: 0
145% increased Physical Damage
15% increased Attack Speed"""


class TierChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = connect()

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def read(self, text=RARE, mins=None, i=0):
        request = {'text':text}
        if mins is not None:
            request['adjust'] = dict(reading=i, minimums=mins)
        return desktop.api_reverse(self.c, request)

    def test_compares_same_reading_and_order(self):
        old = self.read()
        new = self.read(mins={'0':5, '1':4, '2':6, '3':2})
        self.assertEqual(old['reconstruction'], new['reconstruction'])
        self.assertEqual(old['routes'][1], new['routes'][1])
        r, original = new['routes'][0], old['routes'][0]
        self.assertEqual(r['source_mods'], original['source_mods'])
        self.assertEqual(r['materials'], original['materials'])
        self.assertEqual(r['start_info']['targets'][0]['tier'], 5)
        self.assertEqual(r['actions'][0]['targets'][0]['tier'], 4)
        self.assertEqual(r['actions'][4]['targets'][0]['tags'], ['desecrated'])
        self.assertEqual(r['actions'][5]['targets'], r['actions'][4]['targets'])
        self.assertEqual(r['ledger']['steps'][-1]['chance'], dict(lo=0,hi=1))
        self.assertIn('T4 or better',r['steps'][0])
        self.assertEqual(old, self.read(mins={}))

    def test_actual_weight_gain_and_side_uncertainty(self):
        exact = self.read()['routes'][0]
        self.assertEqual(exact['flex']['suggestion'],dict(index=1,step=1,tier=4,factor=3.25))
        for tier,weight in [(1,100),(2,300),(3,700),(4,1300)]:
            r = self.read(mins={'1':tier})['routes'][0]
            first = r['ledger']['steps'][0]
            self.assertAlmostEqual(first['given_side']['hi'],weight/39455)
            self.assertEqual(first['chance']['lo'],0)
            self.assertAlmostEqual(r['ledger']['finish']['hi']/exact['ledger']['finish']['hi'],weight/400)
            self.assertEqual(r['flex']['original_finish'],exact['ledger']['finish'])
            self.assertIsNone(r['ledger']['costs'])

    def test_accepted_identities(self):
        r = self.read(mins={'1':4})['routes'][0]
        target = r['actions'][0]['targets'][0]
        for option in r['flex']['rows'][1]['options']:
            key = ('P','PhysicalDamage',option['level'],option['name'],option['effect'])
            self.assertEqual(accepts(target,key),option['tier']<=4)
            self.assertFalse(accepts(target,(*key[:-1],'Other stat')))
            self.assertFalse(accepts(target,('S', *key[1:])))

    def test_magic_cost_changes_and_level_gate(self):
        old = self.read(MAGIC)['routes'][0]
        new = self.read(MAGIC,{'0':4,'1':3})['routes'][0]
        a,b = old['magic_pair'],new['magic_pair']
        self.assertGreater(b['chance']['hi'],a['chance']['hi'])
        self.assertLess(b['costs']['attempts']['lo'],a['costs']['attempts']['lo'])
        self.assertEqual(new['actions'][0]['targets'],new['actions'][1]['targets'])
        self.assertNotIn(1,[o['tier'] for o in new['flex']['rows'][0]['options']])
        with self.assertRaises(desktop.Refused):
            self.read(MAGIC,{'0':1})

    def test_essence_changes_cost_and_action(self):
        r = self.read(ESSENCE,{'1':5})['routes'][0]
        self.assertEqual(r['materials'],{'Essence of Abrasion':1})
        self.assertEqual(r['ledger']['steps'][0]['materials'],r['materials'])
        self.assertEqual(r['actions'][0]['targets'][0]['name'],'Essence of Abrasion')
        self.assertEqual(r['source_mods'][1]['name'],'Greater Essence of Abrasion')
        with self.assertRaises(desktop.Refused):
            self.read(ESSENCE,{'1':4})

    def test_fixed_and_invalid(self):
        for bad in ({'5':1},{'0':True},{'0':0},{'1':99},{'1':'2'},{'-1':2},{'1':None}):
            with self.assertRaises(desktop.Refused):
                self.read(mins=bad)
        with self.assertRaises(desktop.Refused):
            self.read(mins={},i=-1)

    def test_magic_flask_unknown_weights(self):
        text = """Rarity: Magic
Ultimate Mana Flask
Item Level: 69
Implicits: 0
53% increased Amount Recovered
27% reduced Charges per use"""
        r = self.read(text,{'0':7})['routes'][0]
        self.assertEqual(r['actions'][0]['targets'][0]['tier'],7)
        self.assertEqual(r['magic_pair']['chance'],dict(lo=0,hi=1))
        self.assertIsNone(r['flex']['suggestion'])
