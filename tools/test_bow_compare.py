import unittest
from test_desktop import post

def bow(damage='150-250', speed='1.25'):
    return ('Item Class: Bows\nRarity: Rare\nSynthetic bow\nIronwood Shortbow\n--------\n'
            f'Physical Damage: {damage}\nAttacks per Second: {speed}\n--------\nItem Level: 70')

def query(candidate,**extra):
    return post('/api/compare',dict(current=bow(),candidate=candidate,**extra))

class Comparison(unittest.TestCase):
    def test_tradeoff(self):
        code,d=query(bow('120–200 (augmented)\nLightning Damage: 20-150'))
        self.assertEqual(code,200)
        self.assertTrue(d['not_character_dps'])
        self.assertEqual(d['comparison']['weapon_total_dps']['verdict'],'HIGHER')
        self.assertEqual(d['comparison']['weapon_pdps']['verdict'],'LOWER')
        self.assertEqual(d['comparison']['ice_shot_arrow_cold_input_per_attack']['verdict'],'LOWER')

    def test_mixed_unknown(self):
        code,d=query(bow('120-200\nElemental Damage: 5-10, 20-150'))
        self.assertEqual(code,200)
        self.assertIn('weapon_total_dps',d['comparison'])
        self.assertNotIn('ice_shot_arrow_cold_input_per_attack',d['comparison'])
        self.assertNotIn('ice_shot_shard_cold_input_per_attack',d['comparison'])

    def test_rounding(self):
        code,d=query(bow())
        self.assertEqual(code,200)
        self.assertEqual(d['comparison']['weapon_pdps']['verdict'],'UNRESOLVED')
        self.assertEqual(d['rounding'],'any')

    def test_fail_closed(self):
        for item in (bow('10-2'),bow('10-20\nPhysical Damage: 10-30'),
                     bow('120-200\nCold Damage: 1-2\nElemental Damage: 1-2'),
                     bow('120-200\nStrange Damage: 12-23'),bow('120-200\nCold Damage: ??'),
                     bow('1-3','0'),bow('1-3','1.2\nAttacks per Second: 1.3'),
                     bow().replace('Bows','Quivers'),bow().replace('70','66'),
                     bow().replace('Rare','Unique'),bow().replace('Physical Damage','Quality'),
                     bow().replace('Attacks per Second','Other'),bow()+'\nUnidentified'):
            with self.subTest(item=item):self.assertEqual(query(item)[0],422)
        self.assertEqual(query(bow(),rounding='exact')[0],422)
