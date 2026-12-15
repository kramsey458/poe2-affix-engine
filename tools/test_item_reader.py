import unittest
from item_reader import inspect, connect

POISON="Targets can be affected by +1 of your Poisons at the same time"
IMPLICITS={"Tribal Bow":[POISON]}

def block(level=58, base="Tribal Bow", explicit="{fractured}Gain 15 Mana per enemy killed", implicits=None):
    implicits=IMPLICITS.get(base,[]) if implicits is None else implicits
    return "\n".join([f"Rarity: Rare\nTest item\n{base}\nItem Level: {level}\nImplicits: {len(implicits)}",*implicits,explicit])

class Reader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=connect()
        cls.addClassCleanup(cls.db.close)

    def parse(self, text, **kwargs):
        return inspect(self.db,text,**kwargs)

    def test_split_bonded_flat_damage(self):
        from item_reader import rune_ok
        for element in ('Physical','Fire'):
            self.assertTrue(rune_ok(self.db,'Talismans',f'Bonded: Adds 12 to 20 {element} Damage to Attacks'))
        self.assertFalse(rune_ok(self.db,'Talismans','Bonded: Adds 12 to 22 Fire Damage to Attacks'))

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
        item=self.parse(block(explicit='{rune}Gain 15 Mana per enemy killed\nAdds 8 to 15 Physical Damage',implicits=[]).replace('Implicits: 0','Implicits: 1'))
        self.assertEqual(item['rows'][0]['kind'],'separate')
        self.assertEqual([m['level'] for m in item['rows'][1]['matches'] if m['pool']=='normal'],[16,33])
        with self.assertRaises(ValueError):
            self.parse(block().replace('Implicits: 1','Implicits: 3'))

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
        self.assertEqual(item['rows'][1]['kind'],'unresolved')
        self.assertIn('corrupted',item['flags'])
        self.assertTrue(any(m['pool']=='perfect_essence' and m['level']==72 for m in item['rows'][2]['matches']))

    def test_malformed(self):
        for bad in [block(0),block(101),block('58.0'),block('unknown'),block()+'\nItem Level: 90',
                    'Item Class: Quivers\n'+block(),block().replace('Item Level:','Level:'),
                    block(base='Fake Tribal Bow'),block()+'\n'+block(),block()+'x'*25000]:
            with self.subTest(text=bad[:80]),self.assertRaises(ValueError):
                self.parse(bad)

    def held(self,text):
        item=self.parse(text)
        self.assertEqual(item['iron_checks'],[])
        self.assertEqual(item['mark_checks'],[])
        self.assertNotIn('magic_start',item['structure'])
        return item

    def test_no_floor_verdict_without_one_trusted_reading(self):
        rare=lambda level,*lines,base='Crude Bow':block(level,base,'\n'.join(lines))
        # no implicit count, ambiguous merged fracture, forced merge, unread line
        self.assertFalse(self.held(rare(58,'{fractured}+104 to Accuracy Rating','168% increased Physical Damage',
                         'Adds 8 to 15 Physical Damage',base='Tribal Bow').replace('Implicits: 1\n'+POISON+'\n',''))['explicit_boundary'])
        item=self.held(rare(75,'{fractured}168% increased Physical Damage','Adds 8 to 15 Physical Damage','+104 to Accuracy Rating',base='Tribal Bow'))
        self.assertTrue(item['structure']['fracture_ambiguous'])
        self.assertIn('ordinary_row_indices',item['structure'])
        self.held(rare(58,'{fractured}+115 to Accuracy Rating','15% increased Light Radius'))
        self.held(rare(58,'{fractured}+104 to Accuracy Rating','168% increased Physical Damage','???',base='Tribal Bow'))
        # inline corruption is a special state
        self.assertIn('corrupted',self.held(rare(58,'{fractured}Gain 15 Mana per enemy killed','{corrupted}+104 to Accuracy Rating'))['flags'])
        # both lines tagged: hybrid or two modifiers, so the fractured family is not settled
        item=self.held(rare(58,'{fractured}45% increased Physical Damage','{fractured}+104 to Accuracy Rating'))
        self.assertEqual(item['structure']['status'],'candidate')
        # partial tags exclude the hybrid reading and leave one family
        item=self.parse(rare(58,'45% increased Physical Damage','{fractured}+104 to Accuracy Rating','Adds 8 to 15 Physical Damage'))
        self.assertEqual([(r['family'],r['side']) for r in item['iron_checks']],[('IncreasedAccuracy','P')])
        self.assertTrue(all(e['fracture_families']==['IncreasedAccuracy'] for e in item['structure']['explanations']))

    def test_fracture_tag_position_does_not_matter(self):
        lines=['{fractured}+50 to Accuracy Rating','+50 to Accuracy Rating','75% increased Physical Damage','15% increased Light Radius']
        a=self.parse(block(58,'Crude Bow','\n'.join(lines)))
        b=self.parse(block(58,'Crude Bow','\n'.join([lines[1],lines[0]]+lines[2:])))
        self.assertEqual((a['structure']['status'],a['iron_checks']),(b['structure']['status'],b['iron_checks']))

    def test_pob_metadata(self):
        item=self.parse('Rarity: RARE\nViper Thirst\nIronwood Shortbow\nUnique ID: 1234567890abcdef\nItem Level: 68\n'
                        'Quality: 20\nSockets: S S\nLevelReq: 67\nImplicits: 0\n+104 to Accuracy Rating')
        self.assertTrue(item['explicit_boundary'])
        self.assertEqual(item['structure']['status'],'candidate')
        item=self.parse('Rarity: MAGIC\nPolished Ironwood Shortbow\nCrafted: true\nPrefix: {range:0.5}LocalAddedPhysicalDamageTwoHand2\n'
                        'Suffix: None\nQuality: 20\nItem Level: 70\nImplicits: 0\nAdds 8 to 15 Physical Damage')
        self.assertTrue(item['explicit_boundary'])
        self.assertTrue(any('item crafter' in w for w in item['warnings']))
        item=self.parse('Rarity: RARE\nTest\nIronwood Shortbow\nFractured Item\nItem Level: 70\nImplicits: 0\n{fractured}Gain 15 Mana per enemy killed')
        self.assertEqual([r['family'] for r in item['iron_checks']],['ManaGainedFromEnemyDeath'])
        self.assertFalse(self.parse('Rarity: RARE\nTest\nIronwood Shortbow\nFractured Item\nItem Level: 70\nImplicits: 0\n'
                                    'Gain 15 Mana per enemy killed')['explicit_boundary'])
        # a recorded rune keeps the boundary, yet a socketed item is never a magic start
        item=self.held('Rarity: Magic\nIronwood Shortbow\nItem Level: 70\nImplicits: 1\n{rune}30% increased Ignite Magnitude\n+104 to Accuracy Rating')
        self.assertTrue(item['explicit_boundary'])

    def test_untrusted_header_or_implicit_holds(self):
        magic=lambda name,body,level=70:f'Rarity: Magic\n{name}\nItem Level: {level}\n{body}'
        acc='Implicits: 0\n+104 to Accuracy Rating'
        for text in [magic('Runeforged Tribal Bow','Implicits: 1\n'+POISON+'\n+104 to Accuracy Rating'),
                     magic('Bogus Prefix Ironwood Shortbow of Fake Suffix',acc),magic('Doom Fletch\nIronwood Shortbow',acc),
                     magic('Ironwood Shortbow','Implicits: 1\n{enchant}10% increased Attack Speed\n+104 to Accuracy Rating'),
                     magic('Primed Quiver','Implicits: 2\n{rune}Completely fake rune text\n7% increased Attack Speed\n+1 to Level of all Projectile Skills',65),
                     magic('Primed Quiver','Implicits: 1\n7.5% increased Attack Speed\n+1 to Level of all Projectile Skills',65),
                     magic('Ironwood Shortbow','Implicits: 0\n{range:0.5}+104 to Accuracy Rating'),
                     magic('Ironwood Shortbow','Implicits: 0\n+104 to Accuracy Rating\nUnique ID: 1')]:
            with self.subTest(text=text[:60]):
                item=self.held(text)
                self.assertFalse(item['explicit_boundary'])
                self.assertEqual(item['structure']['status'],'held')
        # a stat cut over two lines is never two stats
        item=self.held(magic('Ironwood Shortbow','Implicits: 0\n+104\nto Accuracy Rating'))
        self.assertEqual(item['structure']['status'],'held')
        for text in [magic('Ironwood Shortbow','Implicits: 0\n+104\x85to Accuracy Rating'),magic('Ironwood\u2028Shortbow',acc),
                     magic('Polished Ring','Implicits: 0\n+50 to maximum Life'),block('058')]:
            with self.subTest(text=text[:60]),self.assertRaises(ValueError):
                self.parse(text)

    def test_compound_special_family(self):
        for lines in ['{crafted}18% increased Physical Damage +9 to all Attributes\n+20 to Dexterity\n100% increased Physical Damage',
                      '{desecrated}15% increased Attack Speed Companions have 15% increased Attack Speed\n12% increased Attack Speed\n100% increased Physical Damage']:
            item=self.held(block(70,'Crude Bow',lines))
            self.assertFalse(item['explicit_boundary'])
            self.assertFalse(item['structure']['explanations'])

    def test_hybrid_component_lines_still_read(self):
        item=self.parse(block(58,'Crude Bow','+115 to Accuracy Rating\n15% increased Light Radius'))
        self.assertEqual((item['structure']['status'],len(item['structure']['explanations'])),('candidate',2))
        self.assertFalse(any('No complete reconstruction' in w for w in item['warnings']))

    def test_joined_bonded_record_and_minion_skill_name(self):
        from item_reader import rune_ok, implicit_matches
        line='Bonded: Add 50% of maximum Energy Shield to your {} Threshold'
        for part in ('Stun','Ailment'):
            self.assertTrue(rune_ok(self.db,'Body_Armours_dex_int',line.format(part)))
        self.assertFalse(rune_ok(self.db,'Body_Armours_dex_int',line.format('Stun').replace('50','51')))
        self.assertTrue(implicit_matches('Grants Skill: Skeletal Warrior','Grants Skill: Level 12 Skeletal Warrior Minion'))
        self.assertFalse(implicit_matches('Grants Skill: Skeletal Warrior','Grants Skill: Level 12 Skeletal Arsonist Minion'))

    def test_same_name_bases_need_a_clean_header_defence(self):
        boots=lambda head,body='+20 to Dexterity':f'Rarity: Rare\nTest item\nStudded Boots\n{head}Item Level: 70\nImplicits: 0\n{body}'
        twins={r[0]:r[1] for r in self.db.execute("SELECT base_id,defences FROM base_records WHERE name='Studded Boots'")}
        self.assertEqual(len(twins),2)
        import json
        for base_id,raw in twins.items():
            value=json.loads(raw)['Evasion']
            for quality in (0,20):
                item=self.parse(boots(f'Evasion: {int(value*(100+quality)/100)}\nQuality: {quality}\n'))
                self.assertEqual(item['base']['base_id'],base_id)
                self.assertTrue(any('share this name' in w for w in item['warnings']))
        high=max(json.loads(v)['Evasion'] for v in twins.values())
        # no defence field, a value that fits neither, a local defence line, a level requirement below the base
        for text in [boots(''),boots('Evasion: 150\n'),boots(f'Evasion: {int(high)}\n','+50 to Evasion Rating'),
                     boots(f'Evasion: {int(high)}\nLevelReq: 30\n')]:
            with self.subTest(text=text[:70]),self.assertRaisesRegex(ValueError,'Ambiguous'):
                self.parse(text)

    def test_corruption_enchant_needs_the_state_and_a_recorded_outcome(self):
        bow=lambda enchant,tail:f'Rarity: Rare\nTest item\nIronwood Shortbow\nItem Level: 70\nImplicits: 1\n{enchant}\n+104 to Accuracy Rating{tail}'
        item=self.held(bow('{enchant}8% increased Attack Speed','\nCorrupted'))
        self.assertTrue(item['explicit_boundary'])
        self.assertIn('corrupted',item['flags'])
        self.assertTrue(any('before the corruption is not known' in w for w in item['warnings']))
        for text in [bow('{enchant}8% increased Attack Speed',''),bow('{enchant}10% increased Attack Speed','\nCorrupted'),
                     bow('{enchant}8% increased Attack Speed\n{enchant}8% increased Attack Speed','\nCorrupted').replace('Implicits: 1','Implicits: 2')]:
            with self.subTest(text=text[-70:]):
                self.assertFalse(self.held(text)['explicit_boundary'])
