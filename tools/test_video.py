from contextlib import closing
import unittest
from starts import connect
from starts import ROOT
import json

class VideoStudy(unittest.TestCase):
    def test_census(self):
        rows=[tuple(r.values()) for r in json.loads((ROOT/"data/video-leads.json").read_text(encoding="utf-8"))]
        self.assertEqual(len({x[0] for x in rows}),60)
        self.assertEqual(sum(r[1]=='lead' and r[7]=='reported captions' for r in rows),3)
        self.assertEqual(next(r[1] for r in rows if r[0]=='lfsACy55VkM'),'prelaunch')
    def test_index(self):
        with closing(connect()) as c:
            self.assertEqual(c.execute("select count(distinct ref) from search where kind='video lead'").fetchone()[0],14)
            self.assertEqual(c.execute("select count(*) from search where kind='video lead'").fetchone()[0],14)
            self.assertEqual(c.execute("select count(*) from video_inventory where classification is not null").fetchone()[0],60)
            self.assertEqual(c.execute("select count(*) from video_inventory").fetchone()[0],c.execute("select count(distinct ytid) from video_inventory").fetchone()[0])
            self.assertEqual(c.execute("select study_access from video_inventory where ytid='3vtyGOLlcjc'").fetchone()[0],'metadata only')
