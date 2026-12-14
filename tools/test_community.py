import unittest
from contextlib import closing
from starts import connect
class CommunityChecks(unittest.TestCase):
    def test_ordinary_bow_window(self):
        with closing(connect()) as c:
            names={r['name'] for r in c.execute("select name from magic_candidates where slot='Bows' and side='P' and level=75")}
            self.assertTrue({'Flaring','Tyrannical','Entombing'}<=names)
            for ilvl,expected in [(75,74),(76,74),(77,77)]:
                row=c.execute("select max(level) from magic_candidates where slot='Bows' and side='S' and level<=?",(ilvl,)).fetchone()
                self.assertEqual(row[0],expected)
            self.assertEqual(c.execute("select name from magic_candidates where slot='Bows' and side='S' and level=77").fetchone()[0],'of Legend')
    def test_no_duplicate(self):
        with closing(connect()) as c:
            self.assertEqual(c.execute("select count(*) from community_leads").fetchone()[0],17)
            self.assertEqual(c.execute("select count(*) from search where kind='community'").fetchone()[0],17)
