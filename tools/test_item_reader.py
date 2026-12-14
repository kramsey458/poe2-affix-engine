import unittest
from item_reader import inspect, connect

def block(level=58, base="Tribal Bow", explicit="{fractured}Gain 15 Mana per enemy killed"):
    return f"Rarity: Rare\nTest item\n{base}\nItem Level: {level}\nImplicits: 0\n{explicit}"

class Reader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=connect()
        cls.addClassCleanup(cls.db.close)

    def parse(self, text, **kwargs):
        return inspect(self.db,text,**kwargs)

    def test_mana_reveal_boundary(self):
        for level,result in [(55,'family exception unresolved'),(56,'conflict with floor'),(58,'conflict with floor')]:
            r=self.parse(block(level))['iron_checks'][0]
            self.assertEqual(r['mod_level'],45)
            self.assertEqual(r['checks'][0]['result'],'meets floor only')
            self.assertEqual(r['checks'][1]['result'],result)
        self.assertEqual(self.parse(block(explicit='{fractured}Gain 21 Mana per enemy killed'))
                         ['iron_checks'][0]['checks'][1]['result'],'meets floor only')

    def test_no_floor_proof_for_unmarked_or_mixed_source(self):
        for tag in ('','{crafted}{fractured}','{fractured}{desecrated}','{rune}{fractured}'):
            self.assertEqual(self.parse(block(explicit=tag+'Gain 15 Mana per enemy killed'))['iron_checks'],[])
        self.assertEqual(self.parse(block(49))['iron_checks'],[])
        self.assertEqual(self.parse(block().replace('Rare','Unique'))['iron_checks'],[])

    def test_distinct_item_and_base_levels(self):
        item=self.parse(block(base='Volant Quiver',level=59,explicit='+1 to Level of all Projectile Skills'))
        self.assertEqual(int(item['base']['db_drop_level']),58)
        self.assertEqual(item['ilvl'],59)
        self.assertEqual([m['level'] for m in item['rows'][0]['matches'] if m['pool']=='normal'],[5])

    def test_implicit_count(self):
        item=self.parse(block(explicit='{rune}Gain 15 Mana per enemy killed\nAdds 8 to 15 Physical Damage').replace('Implicits: 0','Implicits: 1'))
        self.assertEqual(item['rows'][0]['kind'],'separate')
        self.assertEqual([m['level'] for m in item['rows'][1]['matches'] if m['pool']=='normal'],[16,33])
        with self.assertRaises(ValueError):
            self.parse(block().replace('Implicits: 0','Implicits: 3'))

    def test_magic_clipboard(self):
        item=self.parse('Item Class: Bows\r\nRarity: Magic\r\nPolished Ironwood Shortbow\r\n--------\r\nPhysical Damage: 49-91\r\n--------\r\nItem Level: 70\r\n--------\r\nAdds 8 to 15 Physical Damage')
        self.assertEqual(item['base']['name'],'Ironwood Shortbow')
        self.assertTrue(item['warnings'])

    def test_ambiguous_and_special(self):
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            self.parse(block(base='Runeforged Shortbow'))
        ids=self.db.execute("SELECT base_id FROM base_records WHERE name='Runeforged Shortbow'").fetchall()
        for r in ids:
            item=self.parse(block(base='Runeforged Shortbow'),base_id=r[0])
            self.assertEqual(item['base']['base_id'],r[0])
            self.assertFalse(item['iron_checks'])

    def test_unknown_lines_stay_visible(self):
        item=self.parse(block(explicit='???\nCorrupted\n{crafted}+2 to Level of all Attack Skills'))
        self.assertEqual(item['rows'][0]['kind'],'unresolved')
        self.assertIn('corrupted',item['flags'])
        self.assertTrue(any(m['pool']=='perfect_essence' and m['level']==72 for m in item['rows'][1]['matches']))

    def test_malformed(self):
        for bad in [block(0),block(101),block('58.0'),block('unknown'),block()+'\nItem Level: 90',
                    'Item Class: Quivers\n'+block(),block().replace('Item Level:','Level:'),
                    block(base='Fake Tribal Bow'),block()+'\n'+block(),block()+'x'*25000]:
            with self.subTest(text=bad[:80]),self.assertRaises(ValueError):
                self.parse(bad)
