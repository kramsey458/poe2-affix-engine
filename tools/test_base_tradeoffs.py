import sqlite3,unittest
import whole_item,base_tradeoffs as t
from starts import ROOT

KEYS={'title','start','steps','result','materials','shortfall','risk','links'}

class BaseTradeoffs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=sqlite3.connect((ROOT/'ice-shot.sqlite').as_uri()+'?mode=ro',uri=True)
        cls.c.row_factory=sqlite3.Row
        cls.cat=whole_item.catalogue(cls.c)
    @classmethod
    def tearDownClass(cls):cls.c.close()
    def preset(self,slot,**extra):
        p=next(x for x in self.cat['presets'] if x['slot']==slot)
        return dict({k:p[k] for k in ('slot','base','ilvl','goals')},**extra)
    def slot(self,name):return next(s for s in self.cat['slots'] if s['slot']==name)

    def test_every_preset_gives_standard_cards(self):
        for p in self.cat['presets']:
            r=t.compare(self.c,{k:p[k] for k in ('slot','base','ilvl','goals')})
            self.assertEqual(set(r),{'summary','warnings','routes'})
            self.assertEqual(r['routes'][0]['kind'],'selected')
            self.assertGreater(len(r['routes']),1,p['label'])
            for x in r['routes']:
                self.assertLessEqual(KEYS,set(x))
                self.assertEqual((x['materials'],x['shortfall']),({},{}))
                text=' '.join([x['title'],x['result'],x['risk']]+x['steps']).lower()
                for word in ('best','%  chance','probab','likely'):self.assertNotIn(word,text)

    def test_boots_levels_and_breakpoint(self):
        r=t.compare(self.c,self.preset('Boots_dex',ceiling=75))
        first=r['routes'][0]
        self.assertEqual((first['floor'],first['min_ilvl']),(65,65))
        self.assertTrue(any('falls from item level 65 to 60' in s for s in first['steps']))
        self.assertTrue(any('Drakeskin Boots (drop level 80)' in s for s in first['steps']))
        by={x['title']:x for x in r['routes']}
        dragon=by['Alternative · Dragonscale Boots']
        self.assertEqual(dragon['min_ilvl'],75)
        self.assertIn('Evasion 157 → 244 (+87)',dragon['gained'])
        self.assertIn('Requirement Dex 60 → 101 (+41)',dragon['lost'])
        self.assertTrue(any('cannot be item level 70' in s for s in dragon['steps']))
        self.assertTrue(any('Bound Boots' in w for w in r['warnings']))
        self.assertFalse(any('Drakeskin' in x['title'] for x in r['routes']))

    def test_other_attribute_pool_is_reported_separately(self):
        r=t.compare(self.c,self.preset('Boots_dex'))
        other=[x for x in r['routes'] if x['kind']=='other_pool']
        self.assertEqual({x['title'].split(' · ')[1] for x in other},{'Boots_dex_int','Boots_int','Boots_str','Boots_str_int','Boots_str_dex'})
        self.assertTrue(all(x['excludes']==[] for x in other))
        self.assertFalse(any('Boots_str' in w for w in r['warnings']))

    def test_family_missing_from_other_pool_is_excluded(self):
        mine={f['family'] for f in self.slot('Boots_dex')['families']}
        f=next(f for f in self.slot('Boots_dex_int')['families'] if f['family'] not in mine)
        base=max((b for b in self.slot('Boots_dex_int')['bases'] if b['drop']<=70),key=lambda b:b['drop'])
        r=t.compare(self.c,dict(slot='Boots_dex_int',base=base['id'],ilvl=70,
                    goals=[dict(family=f['family'],level=f['tiers'][0]['level'])]))
        dex=next(x for x in r['routes'] if ' · Boots_dex · ' in x['title'])
        self.assertEqual(len(dex['excludes']),1)
        self.assertIn('Cannot hold the full target',dex['result'])

    def test_jewellery_implicit_trade_and_capacity(self):
        r=t.compare(self.c,self.preset('Rings',limit=12))
        gold=next(x for x in r['routes'] if x['title']=='Alternative · Gold Ring')
        self.assertIn('Implicit: +(20-30)% to Fire Resistance',gold['lost'])
        self.assertTrue(any(x.startswith('Implicit: ') and 'Rarity' in x for x in gold['gained']))
        am=self.slot('Amulets')
        pre=[f for f in am['families'] if f['side']=='P'][:3]
        goals=[dict(family=f['family'],level=f['tiers'][0]['level']) for f in pre]
        base=next(b for b in am['bases'] if b['name']=='Stellar Amulet')
        r=t.compare(self.c,dict(slot='Amulets',base=base['id'],ilvl=60,goals=goals,limit=12))
        lament=next(x for x in r['routes'] if 'Lament Amulet' in x['title'])
        self.assertTrue(lament['excludes'])
        self.assertLess(len(lament['start']),400)
        self.assertIn('unconfirmed',lament['risk'])

    def test_item_level_below_floor_warns(self):
        r=t.compare(self.c,self.preset('Boots_dex',ilvl=60,ceiling=70))
        self.assertTrue(any('cannot hold the full target' in w for w in r['warnings']))

    def test_bad_input(self):
        for extra in (dict(ceiling=50),dict(ceiling='80'),dict(limit=0),dict(base='nope')):
            with self.assertRaises(ValueError):t.compare(self.c,self.preset('Boots_dex',**extra))

if __name__=='__main__':unittest.main()
