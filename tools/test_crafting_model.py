"""Public, anonymous cases for strategy decisions and source-preserving plans."""
import unittest
from starts import connect
import whole_item


class TestCraftingModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=connect()

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def choices(self,count):
        preset=next(p for p in whole_item.catalogue(self.c)['presets'] if '3 prefixes + 2 suffixes' in p['label'])
        payload=dict(preset,goals=list(preset['goals']),
                     owned=dict(rarity='magic',families=['LocalPhysicalDamagePercent','IncreasedAttackSpeed']))
        if count==6:
            payload['goals'].append(dict(family='CriticalStrikeMultiplier',level=44))
        route=whole_item.plan(self.c,payload)['routes'][0]
        model=route['loop']['policies']
        self.assertTrue(model['uses_beta'])
        self.assertIsNone(model['opening'])
        for node in model['nodes']:
            edges=node['keep']+node['retry']
            self.assertEqual(node['total'],node['stop']+sum(e['weight'] for e in edges))
            win=sum(e['weight']*(1 if e['next'] is None else model['nodes'][e['next']]['finish']) for e in edges)
            self.assertAlmostEqual(win/node['total'],node['finish'])
        for choice in model['choices']:
            self.assertEqual(choice['p'],model['nodes'][choice['root']]['finish'])
        return model

    def test_two_floors_with_and_without_spare(self):
        for n,expected in [(5,[217.3707,233.9287]),(6,[6640.2287,7693.2438])]:
            model=self.choices(n)
            paths=[x for x in model['choices'] if x['order'][0]=='prefix' and x['spare']==(n==5)
                   and x['per_side']=={'prefix':'Perfect Exalted Orb','suffix':'Greater Exalted Orb'}]
            self.assertEqual(len(paths),2)
            for x,budget in zip(sorted(paths,key=lambda x:x['tries']),expected):
                self.assertAlmostEqual(x['tries'],budget,places=3)
                self.assertAlmostEqual(x['stages'][0]['hit'],700/10080)
                self.assertAlmostEqual(x['spent']['Greater Essence of Abrasion'],x['tries'])
                if n==6:self.assertIn('Omen of Greater Exaltation',x['paired']['spent'])
                second=model['nodes'][model['nodes'][x['root']]['keep'][0]['next']]
                self.assertIsNone(second['omen'])
                self.assertEqual(bool(second['retry']),n==5)
                if n==5:
                    self.assertGreater(len({model['nodes'][e['next']]['finish'] for e in second['retry']}),1)

    def test_runeforged_conversion_keeps_cost_separate(self):
        r=whole_item.reverse_item(self.c,"""Rarity: Rare
Example
Runeforged Flax Sandals
Item Level: 49
Implicits: 0
25% increased Movement Speed
+45 to maximum Energy Shield
51% increased Energy Shield
+20 to Intelligence""")['routes'][0]
        self.assertEqual(r['materials']['Verisium'],125)
        self.assertIn('Prepare Flax Sandals',r['start'])
        self.assertEqual(r['start_info']['conversion']['verisium'],125)

    def test_full_replacement_instead_of_chaining_bones(self):
        r=whole_item.reverse_item(self.c,"""Rarity: Rare
Example
Volant Quiver
Item Level: 80
Implicits: 1
26% increased Arrow Speed
{desecrated}Adds 20 to 25 Cold damage to Attacks
{desecrated}Adds 2 to 45 Lightning damage to Attacks
{desecrated}29% increased Projectile Speed
{desecrated}31% increased Critical Hit Chance for Attacks
{desecrated}16% increased Critical Damage Bonus for Attack Damage
{desecrated}9% increased Attack Speed
Corrupted""")['routes'][0]
        self.assertEqual(r['materials'],{'Omen of Putrefaction':1,'Preserved Jawbone':1})
        self.assertIsNone(r['ledger']['costs'])
        self.assertEqual(r['actions'][1]['kind'],'replace_all')
        self.assertEqual(r['actions'][1]['targets'],r['source_mods'])

    def test_well_prep_precedes_reveal_and_is_optional(self):
        r=whole_item.reverse_item(self.c,"""Rarity: Rare
Example
Ironwood Shortbow
Item Level: 70
Implicits: 0
145% increased Physical Damage
15% increased Attack Speed
Adds 20 to 33 Physical Damage
{desecrated}+20 to Dexterity""")['routes'][0]
        regal,well,retry=r['actions']
        self.assertEqual([regal['kind'],well['kind'],retry['kind']],['regal','well','retry'])
        self.assertEqual(well['targets'],retry['targets'])
        self.assertEqual(well['targets'][0]['family'],'Dexterity')
        self.assertIn('Omen of Abyssal Echoes before revealing',r['steps'][well['step']-1])
        cost=r['ledger']['steps'][1]
        self.assertEqual(cost['step'],well['step'])
        self.assertEqual(list(cost['materials']),['Omen of Dextral Necromancy','Preserved Jawbone'])
        self.assertEqual(cost['chance'],{'lo':0,'hi':1})
        self.assertEqual(r['materials'],{'Regal Orb':1,**cost['materials']})

    def test_magic_pair(self):
        r=whole_item.reverse_item(self.c,"""Rarity: Magic
Ironwood Shortbow
Item Level: 70
Implicits: 0
145% increased Physical Damage
15% increased Attack Speed""")['routes'][0]
        pair=r['magic_pair']
        self.assertEqual([a['kind'] for a in r['actions']],['transmute','augment'])
        self.assertEqual([a['materials'] for a in r['actions']],
                         [{'Orb of Transmutation':1},{'Orb of Augmentation':1}])
        self.assertAlmostEqual(pair['chance']['hi'],pair['parts']['P']['hi']*pair['parts']['S']['hi'])
        self.assertIsNone(pair['costs']['attempts']['hi'])

    def test_unowned_three_affix_bow_augments_first_before_essence(self):
        cat=whole_item.catalogue(self.c)
        bow=next(b['id'] for s in cat['slots'] if s['slot']=='Bows' for b in s['bases'] if b['name']=='Warmonger Bow')
        payload=dict(slot='Bows',base=bow,ilvl=78,goals=[
            dict(family='LocalPhysicalDamagePercent',level=60,optional=False),
            dict(family='PhysicalDamage',level=60,optional=False),
            dict(family='IncreasedAttackSpeed',level=30,optional=False),
        ])
        out=whole_item.plan(self.c,payload)
        self.assertTrue(any('Starts from a 1-mod magic base' in w for w in out['warnings']))
        aug_routes=[r for r in out['routes'] if r['title']=='Augment + Greater Essence of Abrasion']
        self.assertEqual(len(aug_routes),2)
        for r in aug_routes:
            self.assertEqual(len(r['outline']['starting_targets']),1)
            self.assertEqual(r['materials'],{'Orb of Augmentation':1,'Greater Essence of Abrasion':1})
            self.assertEqual(r['randoms'],1)
            self.assertEqual(r['replay']['status'],'projection')
            self.assertEqual([s['action'] for s in r['replay']['steps']],
                             ['Orb of Augmentation','Greater Essence of Abrasion'])
            loop=r['loop']
            self.assertTrue(loop['setup']['single'])
            self.assertTrue(loop['opening']['after_augment'])
            self.assertEqual(loop['opening']['after'],{'prefix':2,'suffix':1})
            node0=loop['nodes'][0]
            self.assertEqual(node0['action'],'Orb of Augmentation')
            self.assertEqual(node0['materials'],['Orb of Augmentation'])
            self.assertEqual(node0['spend']['Orb of Augmentation'],{'lo':1.0,'hi':1.0})
            self.assertEqual(node0['spend']['Greater Essence of Abrasion'],loop['finish'])
            self.assertEqual(loop['restarts']['expected']['Greater Essence of Abrasion']['lo'],1.0)
        # On the suffix-held start, Augmentation rolls the audited prefix pool (exact weights): 1.0 Essence per finish.
        pref_aug=next(r for r in aug_routes if r['outline']['augment_side']=='P')
        self.assertEqual(pref_aug['loop']['restarts']['expected']['Greater Essence of Abrasion'],{'lo':1.0,'hi':1.0})
        self.assertAlmostEqual(pref_aug['loop']['finish']['lo'],pref_aug['loop']['finish']['hi'])

    def test_unowned_two_affix_bow_augments_to_magic_without_regal(self):
        cat=whole_item.catalogue(self.c)
        bow=next(b['id'] for s in cat['slots'] if s['slot']=='Bows' for b in s['bases'] if b['name']=='Warmonger Bow')
        payload=dict(slot='Bows',base=bow,ilvl=78,goals=[
            dict(family='LocalPhysicalDamagePercent',level=60,optional=False),
            dict(family='IncreasedAttackSpeed',level=37,optional=False),
        ])
        out=whole_item.plan(self.c,payload)
        self.assertEqual(len(out['routes']),2)
        for r in out['routes']:
            self.assertEqual(r['title'],'Augment to 2-mod magic')
            self.assertEqual(r['materials'],{'Orb of Augmentation':1})
            self.assertEqual([s['action'] for s in r['replay']['steps']],['Orb of Augmentation'])
            self.assertEqual(r['replay']['status'],'projection')
