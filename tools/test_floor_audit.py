import unittest
from collections import defaultdict
from starts import connect
from floor_audit import mark_class, evidence, evaluate, catalog, boundaries

class Floor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=connect()
        cls.addClassCleanup(cls.db.close)

    def test_all_windows_against_uncompressed_reference(self):
        slots=[r[0] for r in self.db.execute('SELECT DISTINCT slot FROM game_data') if mark_class(r[0])]
        self.assertTrue({"Bows","Quivers","Crossbows","Daggers","Boots_str"} <= set(slots))
        for slot in slots:
            groups=defaultdict(list)
            levels,marks=catalog(self.db,slot)
            self.assertEqual([m[1] for m in marks],[35,50])
            for row in boundaries(self.db,slot):
                groups[row['side'],row['family'],row['mark']].append(row)
            for (side,family),tiers in levels.items():
                for mark,minimum,_ in marks:
                    covered=[]
                    for w in groups[side,family,mark]:
                        for ilvl in range(w['first_ilvl'],w['last_ilvl']+1):
                            covered.append(ilvl)
                            direct=[t for t in tiers if minimum<=t<=ilvl]
                            self.assertEqual(w['levels'],direct)
                            if not direct:
                                self.assertEqual(w['status'],'family unavailable' if ilvl<min(tiers)
                                                 else 'family exception unresolved')
                    self.assertEqual(covered,list(range(minimum,101)))

    def test_quiver_level_five_is_not_auto_excluded(self):
        checks=evidence(self.db,'Quivers',81,'S','IncreaseSocketedGemLevel',5)
        self.assertEqual(len(checks),2)
        self.assertTrue(all(r['result']=='family exception unresolved' for r in checks))

    def test_floor_invalid_input(self):
        for bad in (-1,0,101,True,50.5,'50'):
            with self.assertRaises(ValueError):evaluate((1,8),bad,35)
        for slot in ('Charms','Ruby','Gloves_unmapped'):
            with self.assertRaises(ValueError):catalog(self.db,slot)
        with self.assertRaises(ValueError):evidence(self.db,'Bows',60,'S','ManaGainedFromEnemyDeath',42)

    def test_one_family_does_not_force_the_pool(self):
        def ranks(n):
            return [r for r in boundaries(self.db,'Bows') if r['mark']=='Sovereign Iron'
                and r['first_ilvl']<=n<=r['last_ilvl'] and r['side']=='S']
        self.assertGreater(len([r for r in ranks(58) if r['levels']]),1)
        projectiles=lambda n: next(r for r in ranks(n) if r['family']=='IncreaseSocketedGemLevel')
        self.assertEqual(projectiles(80)['levels'],[55])
        self.assertEqual(projectiles(81)['levels'],[55,81])
