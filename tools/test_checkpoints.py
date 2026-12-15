"""Player-facing constraints on locked starts and conditional budgets."""
import unittest

import desktop
from starts import connect
from checkpoints import remaining
from test_reverse_tiers import RARE, MAGIC


class Checkpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=connect()
        cls.plan=next(p.copy() for p in desktop.api_catalog(cls.c,None)['presets']
                      if '3 prefixes + 2 suffixes' in p['label'])
        cls.plan.pop('label')
        cls.keys=[g['family'] for g in cls.plan['goals']]

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def owned(self,rarity,*indices):
        return dict(self.plan,owned=dict(rarity=rarity,families=[self.keys[i] for i in indices]))

    def test_existing_prefixes(self):
        payload=self.owned('rare',0,1)
        r=desktop.api_plan(self.c,payload)['routes'][0]
        loop=r['loop']
        self.assertIsNone(loop['setup'])
        self.assertEqual(loop['nodes'][0]['before'],{'prefix':2,'suffix':0})
        self.assertNotIn('Regal Orb',r['materials'])
        self.assertEqual(loop['nodes'][0]['bill'],r['materials'])
        for node in loop['nodes']:
            for side in node['sides']:
                if all(side[k]['lo']==side[k]['hi'] for k in ('hit','brick','replan')):
                    self.assertAlmostEqual(sum(side[k]['lo'] for k in ('hit','brick','replan')),1)
                if not side['spare']:self.assertEqual(side['replan']['hi'],0)
        for a in loop['policies']['adaptive']:
            self.assertGreater(a['p'],a['static_best'])
            for node in a['nodes']:
                self.assertLessEqual(node['brick'],node['stop'])
                edges=node['keep']+node['retry']
                self.assertEqual(node['stop']+sum(e['weight'] for e in edges),node['total'])
                total=sum(e['weight']*(1 if e['next'] is None else a['nodes'][e['next']]['finish']) for e in edges)
                self.assertAlmostEqual(node['finish'],total/node['total'])
                for k,v in node['spend'].items():
                    self.assertAlmostEqual(node['repeat'][k],v/node['finish'])

    def test_one_unused_slot_on_each_side(self):
        payload=self.owned('rare',0,3)
        payload['goals']=[payload['goals'][i] for i in (0,1,3,4)]
        loop=desktop.api_plan(self.c,payload)['routes'][0]['loop']
        for policy in loop['policies']['adaptive']:
            nodes=policy['nodes']
            def spare_count(i):
                if i is None:return 0
                n=nodes[i]
                self.assertEqual(n['stop'],n['brick'])
                return max(int('names' not in edge)+spare_count(edge['next'])
                           for edge in n['keep']+n['retry'])
            self.assertEqual(spare_count(policy['root']),2)

    def test_no_exalt_at_magic_root(self):
        routes=desktop.api_plan(self.c,self.plan.copy())['routes']
        self.assertTrue(all(len(r['outline']['starting_targets'])==1 for r in routes if 'outline' in r))
        model=next(r['loop']['post_regal'] for r in routes if r.get('loop',{}).get('post_regal'))
        self.assertTrue(model['links'])
        for policy in model['adaptive']:
            self.assertIsNone(policy['root'])
            self.assertIsNone(policy['p'])
            self.assertTrue(policy['roots'])
            self.assertTrue(all(len(x['remaining'])<=2 for x in policy['roots']))

    def test_owned_one_mod_magic_augments_first(self):
        r=desktop.api_plan(self.c,self.owned('magic',0))['routes'][0]
        self.assertEqual(r['replay']['steps'][0]['action'],'Orb of Augmentation')
        self.assertEqual(r['loop']['nodes'][0]['materials'],['Orb of Augmentation'])
        self.assertIsNone(r['loop']['setup'])

    def test_invalid_start_and_lock_all(self):
        for payload in (self.owned('magic',0,1),self.owned('rare',1,1),
                        dict(self.owned('rare',0,1),current=RARE)):
            with self.assertRaises(desktop.Refused):desktop.api_plan(self.c,payload)
        r=desktop.api_plan(self.c,self.owned('rare',0,1,2,3,4))['routes'][0]
        self.assertEqual(r['materials'],{})
        self.assertEqual(r['loop']['finish'],dict(lo=1,hi=1))

    def test_lock_past_uncertainty(self):
        def step(name,p):
            return dict(chance=dict(lo=p,hi=p),materials={name:1})
        entries=[step('A',.2),step('B',.5)]
        self.assertEqual(remaining(entries)['restart']['expected']['B'],dict(lo=2,hi=2))
        self.assertEqual(remaining(entries)['spend']['B'],dict(lo=.2,hi=.2))
        entries[0]['chance']=dict(lo=0,hi=1)
        self.assertEqual(remaining(entries)['restart']['expected']['B'],dict(lo=2,hi=2))
        self.assertEqual(remaining(entries[1:])['finish'],dict(lo=.5,hi=.5))

    def test_recreate_from_hit(self):
        r=desktop.api_reverse(self.c,dict(text=RARE))['routes'][0]
        start,regal,exchange,dex,leech,well=r['checkpoints']
        self.assertEqual(start['bill'],r['materials'])
        self.assertNotIn('Regal Orb',regal['bill'])
        self.assertNotIn('Perfect Essence of Battle',exchange['bill'])
        self.assertEqual(dex['bill']['Exalted Orb'],1)
        self.assertEqual(leech['finish'],dict(lo=0,hi=1))
        self.assertEqual(well['bill'],{})
        self.assertEqual(well['finish'],dict(lo=1,hi=1))
        self.assertGreater(r['ledger']['steps'][0]['brick']['lo'],.98)
        self.assertEqual(r['ledger']['steps'][0]['brick']['hi'],1)
        self.assertNotIn('brick',r['ledger']['steps'][1])

    def test_magic_either_first_hit(self):
        r=desktop.api_reverse(self.c,dict(text=MAGIC))['routes'][0]
        for first,second in [('P','S'),('S','P')]:
            point=r['after_first'][first]
            self.assertEqual(point['finish'],r['magic_pair']['parts'][second])
            self.assertEqual(point['bill'],{'Orb of Augmentation':1})
