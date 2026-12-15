"""Public synthetic inputs for conditional starts, corruption and retry policies."""
import unittest
import desktop
from starts import connect
from test_reverse_tiers import RARE
from retry_budget import probability, LIGHT, ANNUL, ECHO


class Repeat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=connect()
        cls.addClassCleanup(cls.db.close)

    def price(self,**kw):
        return desktop.api_retry(self.db,dict(dict(text=RARE,route=0,after=4,
            observations={'5':{'percent':25}},rounds=3),**kw))

    def test_reveals_and_removals(self):
        result=self.price(echoes=True)
        self.assertEqual(result['finish']['lo'],1-.75**3)
        self.assertEqual(result['spend']['Preserved Jawbone']['hi'],1+.75+.75**2)
        self.assertEqual(result['spend'][LIGHT]['hi'],.75+.75**2)
        self.assertEqual(result['repeat'][ECHO]['hi'],4)
        self.assertEqual(result['repeat'][ANNUL],result['repeat'][LIGHT])
        self.assertNotIn(ANNUL,self.price(rounds=1)['repeat'])

    def test_earlier_steps_consumed_only_on_new_bases(self):
        a=self.price(after=3,observations={'4':{'percent':10},'5':{'percent':25}})
        self.assertAlmostEqual(a['repeat']['Exalted Orb']['lo'],1/(.1*(1-.75**3)))
        self.assertAlmostEqual(a['spend']['Preserved Jawbone']['lo'],.1*2.3125)
        self.assertTrue(a['steps'][0]['disjoint'])
        self.assertNotIn('Regal Orb',a['repeat'])

    def test_zero_hits_and_no_evidence(self):
        a=self.price(observations={'5':{'hits':0,'tries':50}})
        self.assertGreater(a['finish']['hi'],0)
        self.assertIsNone(a['starts']['hi'])
        self.assertEqual(self.price(observations={})['finish'],dict(lo=0,hi=1))
        for args in [dict(after=5),dict(rounds=0),dict(echoes=True,observations={}),
                     dict(observations={'5':{'tries':3,'hits':4}}),dict(observations={'3':{'percent':80}})]:
            with self.assertRaises(desktop.Refused):self.price(**args)

    def test_rare_held_start(self):
        held=desktop.api_reverse(self.db,dict(text=RARE))['routes'][2]
        self.assertTrue(held['anchor'])
        self.assertCountEqual([m['tags'] for m in held['start_info']['targets']],[['desecrated'],['crafted']])
        self.assertEqual(held['materials'],{'Exalted Orb':4,'Omen of Sinistral Exaltation':2})
        self.assertEqual(held['checkpoints'][1]['bill']['Exalted Orb'],3)
        adj=desktop.api_reverse(self.db,dict(text=RARE,adjust=dict(reading=2,minimums={'0':5})))['routes'][2]
        self.assertTrue(adj['anchor'])
        self.assertIn('Held',adj['grade'])
        self.assertEqual(adj['parent_reading'],0)
        self.assertTrue(adj['actions'][0]['targets'][0]['minimum'])

    def test_what_if_keeps_pinned_ledger(self):
        r=desktop.api_reverse(self.db,dict(text=RARE))['routes'][0]
        step=r['ledger']['steps'][0]
        self.assertEqual(step['chance']['lo'],0)
        p=probability(step,{'model':'alternative'})
        self.assertEqual(p[0],step['given_side']['hi']/2)
        self.assertEqual(step['chance']['lo'],0)

    def test_rare_jewel_prices_only_the_remaining_exalt(self):
        from test_utility_items import Utility, roll, text
        sample=Utility()
        sample.db=self.db
        item=text('rare','Emerald',80,[roll(m['effect']) for m in sample.jewel()])
        r=desktop.api_reverse(self.db,{'text':item})['routes'][0]
        at=r['checkpoints'][-2]
        self.assertEqual(at['bill'],{'Exalted Orb':1})
        step=r['ledger']['steps'][-1]['step']
        report=self.price(text=item,after=at['step'],observations={str(step):{'percent':10}},rounds=1)
        self.assertEqual(report['repeat'],{'Exalted Orb':{'lo':10,'hi':10}})

    def test_clipboard_enchant_upgrade_is_not_a_single_vaal(self):
        def tagged(line):
            raw=RARE.replace('Item Level: 82\nImplicits: 0',
                             '--------\nItem Level: 82\n--------\n'+line+' (enchant)\n--------')
            return desktop.api_reverse(self.db,dict(text=raw+'\nCorrupted'))['routes'][0]
        basic=tagged('8% increased Attack Speed')
        self.assertEqual(basic['materials']['Vaal Orb'],1)
        self.assertEqual(basic['actions'][-2]['enchants'],['8% increased Attack Speed'])
        upgraded=tagged('Bow Attacks fire 2 additional Arrows')
        self.assertTrue(upgraded['gaps'])
        self.assertIn('Orb of Sacrifice',upgraded['risk'])
        self.assertNotIn('Vaal Orb',upgraded['materials'])

    def test_fracture_before_paying_for_well(self):
        raw=RARE.replace('{crafted}+2 to Level of all Attack Skills','{fractured}18% increased Attack Speed')
        route=desktop.api_reverse(self.db,dict(text=raw))['routes'][0]
        kinds=[a['kind'] for a in route['actions']]
        self.assertLess(kinds.index('fracture'),kinds.index('well'))
        self.assertEqual(route['checkpoints'][-2]['bill'],{'Preserved Jawbone':1})

    def test_terminal_vaal(self):
        r=desktop.api_reverse(self.db,dict(text=RARE+'\nCorrupted'))['routes'][0]
        self.assertTrue(r['corruption'])
        self.assertEqual(r['actions'][-1]['kind'],'corrupt')
        self.assertEqual(r['checkpoints'][-2]['bill'],{'Vaal Orb':1})
        self.assertEqual(r['ledger']['finish']['lo'],0)
        self.assertNotIn('flex',r)

    def test_scaled_elemental_affixes_not_promoted(self):
        text="""Rarity: Rare
Example
Ruby Ring
Item Level: 50
Implicits: 1
+32% to Fire Resistance
Adds 12 to 15 Fire damage to Attacks
+57 to maximum Life
+12% to Fire Resistance"""
        out=desktop.api_reverse(self.db,dict(text=text))
        self.assertFalse(out['reconstruction']['complete'])
        self.assertIn('quality hypothesis',out['routes'][0]['title'])
        self.assertIn('Unconfirmed',out['routes'][0]['substitution'])
        self.assertNotIn('target',out)
        out=desktop.api_reverse(self.db,dict(text=text.replace('+32%','+92%')))
        self.assertFalse(any('quality hypothesis' in r['title'] for r in out['routes']))
