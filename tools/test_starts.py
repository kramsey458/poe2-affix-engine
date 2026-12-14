import unittest
from starts import connect, inspect_base, consumed, snapshot, mark_subsets
class TestStarts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.c=connect()
    @classmethod
    def tearDownClass(cls):cls.c.close()
    def bow(self,lines):return inspect_base(self.c,'Ironwood Shortbow',70,lines)
    def test_cost(self):
        self.assertIsNone(consumed(20,{'trans':20},0)['observed_bases_per_accept'])
        self.assertEqual(consumed(25,{'trans':25,'aug':6},2)['observed_spend_per_accept']['aug'],3)
    def test_batch_persists_only_in_fixture(self):
        from starts import record_batch
        import sqlite3
        dest=sqlite3.connect(':memory:')
        dest.row_factory=sqlite3.Row
        self.c.backup(dest)
        row=dict(batch_id='fixture',base_id=self.bow([('LocalPhysicalDamagePercent',60)])['id'],ilvl=70,method='fixture',target='fixture',checked=4,accepted=0,materials={'transmutation':4},evidence='fixture')
        self.assertIsNone(record_batch(dest,**row)['observed_spend_per_accept'])
        with self.assertRaises(sqlite3.IntegrityError):record_batch(dest,**row)
        self.assertEqual(dest.execute('select checked from start_batches where id=?',('fixture',)).fetchone()[0],4)
        dest.close()
    def test_no_free_pairs(self):
        x=self.bow([('LocalPhysicalDamagePercent',60)])
        out={e['name']:e for e in x['essence_leads']}
        self.assertTrue(out['Greater Essence of Haste']['augmentation_can_block'])
        self.assertFalse(out['Greater Essence of Abrasion']['augmentation_can_block'])
        self.assertEqual(out['Greater Essence of Abrasion']['if_accepted'],[2,0])
    def test_actual_pair(self):
        x=self.bow([('LocalPhysicalDamagePercent',60),('IncreasedAttackSpeed',37)])
        out={e['name']:e for e in x['essence_leads']}
        self.assertNotIn('Greater Essence of Haste',out)
        self.assertEqual(out['Greater Essence of Abrasion']['if_accepted'],[2,1])
    def test_reject(self):
        for lines in [[('LocalPhysicalDamagePercent',75)],[('LocalPhysicalDamagePercent',60),('PhysicalDamage',60)]]:
            with self.assertRaises(ValueError): self.bow(lines)
        for b in ['Runeforged Shortbow','Heartwood Shortbow','Warmonger Bow']:
            with self.assertRaises(ValueError): inspect_base(self.c,b,70,[('LocalPhysicalDamagePercent',60)])
    def test_suffix(self):
        x=inspect_base(self.c,'Primed Quiver',65,[('IncreaseSocketedGemLevel',5)])
        self.assertEqual(x['natural_lines']['S']['max_tier_level'],5)
        self.assertFalse(any(r['family']=='ColdDamage' for r in x['essence_leads']))
    def test_irreversible_and_keeper(self):
        lines=[('P','keep')]*3+[('S','junk'),('S','keep'),('S','junk')]
        self.assertFalse(mark_subsets(lines,True))
        plan=mark_subsets(lines)
        self.assertEqual(len(plan),3)
        self.assertEqual(plan[-1]['capacity_permits_P_S'],[(0,2)])
        self.assertEqual(plan[-1]['replace_zero_based'],(3,5))
        self.assertEqual(mark_subsets(lines[1:])[0]['capacity_permits_P_S'],[(0,1),(1,0)])
    def test_scope(self):
        self.assertEqual(len([x for x in snapshot()['items'] if x['operation']!='start']),17)
        self.assertEqual(self.c.execute('select count(*) from magic_candidates').fetchone()[0],241)
        self.assertEqual(self.c.execute("select count(*) from game_data where pool='bloodmark' and slot='Quivers'").fetchone()[0],0)
if __name__=='__main__':unittest.main()
