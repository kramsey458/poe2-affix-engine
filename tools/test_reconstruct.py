import json
import unittest
from item_reader import connect,inspect

RARE="""Rarity: Rare
Synthetic test
Tribal Bow
Item Level: 58
Quality: 20
Implicits: 1
Targets can be affected by +1 of your Poisons at the same time
{fractured}Gain 15 Mana per enemy killed
168% increased Physical Damage
Adds 8 to 15 Physical Damage
+104 to Accuracy Rating
{desecrated}Projectile Attacks have a 13% chance to fire two additional Projectiles while moving
{crafted}+2 to Level of all Attack Skills"""
MAGIC="""Rarity: Magic
Primed Quiver
Item Level: 65
Implicits: 1
7% increased Attack Speed
+1 to Level of all Projectile Skills"""

class Reconstruct(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=connect()
        cls.addClassCleanup(cls.c.close)

    def read(self,text):
        return json.loads(json.dumps(inspect(self.c,text)))['structure']

    def test_full_rare(self):
        result=self.read(RARE)
        self.assertEqual(result['status'],'candidate')
        self.assertEqual(len(result['explanations']),2)
        flats=set()
        for r in result['explanations']:
            self.assertEqual((r['prefixes'],r['suffixes']),(3,3))
            self.assertEqual(r['fracture_families'],['ManaGainedFromEnemyDeath'])
            self.assertEqual({m['level'] for m in r['special']},{65,72})
            flat=next(m for m in r['ordinary'] if m['family']=='PhysicalDamage')
            flats.add(flat['mod_level'])
            phys=next(m for m in r['ordinary'] if m['family']=='LocalPhysicalDamagePercent')
            self.assertEqual(phys['contributions'][0]['possible_roll'],[[114,123]])
        self.assertEqual(flats,{16,33})
        self.assertNotIn('magic_start',result)

    def test_special_conflicts(self):
        for line in ['+1 to Level of all Projectile Skills','+15 to Dexterity','{crafted}+2 to Level of all Attack Skills']:
            result=self.read(RARE+'\n'+line)
            self.assertFalse(result['explanations'])
        self.assertFalse(self.read(RARE.replace('Gain 15 Mana per enemy killed','+1 to Level of all Projectile Skills'))['explanations'])

    def test_magic_start(self):
        r=self.read(MAGIC)
        self.assertEqual(r['magic_start']['natural_lines']['S']['level'],5)
        self.assertEqual(r['magic_start']['base'],'Primed Quiver')
        self.assertTrue(r['magic_start']['essence_leads'])
        self.assertNotIn('magic_start',self.read(MAGIC.replace('+1 to Level','{fractured}+1 to Level')))
        self.assertNotIn('magic_start',self.read(MAGIC+'\nCorrupted'))

    def test_partial_source_never_a_start(self):
        for item in (MAGIC.replace('Implicits: 1\n',''),MAGIC.replace('Implicits:', 'unparsed\nImplicits:'),
                     MAGIC.replace('+1 to Level','{unrecognized}+1 to Level'),MAGIC+'\nUnidentified'):
            self.assertNotIn('magic_start',self.read(item))

    def test_unresolved_tier(self):
        r=self.read('Rarity: Magic\nIronwood Shortbow\nItem Level: 70\nImplicits: 0\nAdds 8 to 15 Physical Damage')
        self.assertEqual(len(r['explanations']),2)
        self.assertNotIn('magic_start',r)

    def test_special_capacity_is_checked_before_fracture_ambiguity(self):
        head='Rarity: Rare\nT\nTribal Bow\nItem Level: 75\nImplicits: 1\nTargets can be affected by +1 of your Poisons at the same time\n'
        lines='{fractured}168% increased Physical Damage\nAdds 8 to 15 Physical Damage\n+104 to Accuracy Rating'
        r=self.read(head+lines)
        self.assertEqual((r['status'],r['explanations'],r.get('fracture_ambiguous')),('held',[],True))
        self.assertEqual(r['ordinary_fit_status'],'matched')
        self.assertEqual(r['ordinary_row_indices'],[1,2,3])
        # With a crafted prefix no reading fits three prefixes at all: not a fracture question.
        r=self.read(head+lines+'\n{crafted}Adds 20 to 32 Fire Damage')
        self.assertEqual(r['status'],'held')
        self.assertNotIn('fracture_ambiguous',r)
        self.assertEqual(len(r['warnings']),len(set(r['warnings'])))

    def test_split_stat_is_held(self):
        r=self.read('Rarity: Magic\nIronwood Shortbow\nItem Level: 70\nImplicits: 0\n+104\nto Accuracy Rating')
        self.assertEqual((r['status'],r['ordinary_fit_status']),('held','unsupported'))
        self.assertNotIn('magic_start',r)
