"""Synthetic fixtures only. No game behavior asserted."""
from logic import Model,Move
import unittest
def action(s,a,results,cost=(1,0),closed=True):
    return Move(s,a,tuple(results),cost,closed,'synthetic','fixture')
def fixture(moves,closed=()):
    return Model('fixture',['x','y'],moves,trusted={m:'verified' for m in moves},closed={s:'fixture' for s in closed})
class Checks(unittest.TestCase):
    def setUp(self):
        self.roll=action('start','roll',['perfect','miss'])
        self.recover=action('miss','repair',['usable'],(0,1))
        self.model=fixture([self.roll,self.recover],['start','miss','usable','perfect'])
        self.good=lambda x:x in {'perfect','usable'}
        self.exact=lambda x:x=='perfect'
    def test_same_model(self):
        self.assertEqual(self.model.solve('start',self.good,(1,1),2).status,'GUARANTEED')
        self.assertEqual(self.model.solve('start',self.exact,(1,1),2).status,'POSSIBLE')
        self.assertEqual(self.model.solve('start',self.good,(1,0),2).status,'POSSIBLE')
        self.assertEqual(self.model.predecessors(['usable'],2).pairs,(('usable',self.recover),('miss',self.roll)))
        self.assertEqual(self.model.predecessors(['unseen'],2).coverage,'UNKNOWN')
    def test_forbidden_loss(self):
        out=self.model.solve('start',self.good,(1,1),2,lambda s:s!='miss')
        self.assertEqual(out.status,'IMPOSSIBLE')
        self.assertIn('possible forbidden outcome',out.reasons)
        self.assertIn('budget',self.model.solve('start',self.good,(0,1),2).reasons)
        self.assertEqual(self.model.solve('perfect',self.good,(0,0),0).status,'GUARANTEED')
    def test_incomplete(self):
        model=fixture([action('a','op',['perfect'],closed=False)],['a'])
        self.assertEqual(model.solve('a',self.good,(1,0),1).status,'UNKNOWN')
        self.assertEqual(model.solve('b',self.good,(1,0),1).status,'UNKNOWN')
    def test_guard(self):
        for moves in [[self.roll,self.roll],[action('s','a',[])],[action('s','a',['b'],(-1,0))]]:
            with self.assertRaises(ValueError): fixture(moves)
        with self.assertRaises(ValueError): fixture([self.roll],['phantom'])
        for grade in ['hypothesis','observed',None]:
            with self.assertRaises(ValueError): Model('fixture',['x','y'],[self.roll],trusted={self.roll:grade})
        with self.assertRaises(ValueError): Model('old',['x','y'],[self.roll],trusted={self.roll:'verified'})
    def test_extra_roll_breaks_isolation(self):
        m=fixture([action('alone','replace',['protected']),action('two','replace',['protected','lost'])])
        self.assertEqual(m.solve('alone',lambda x:x=='protected',(1,0),1).status,'GUARANTEED')
        self.assertEqual(m.solve('two',lambda x:x=='protected',(1,0),1).status,'POSSIBLE')
    def test_depth(self):
        m=fixture([action('a','x',['b']),action('b','y',['perfect'])],['a','b'])
        self.assertIn('depth limit',m.solve('a',self.good,(2,0),1).reasons)
        self.assertEqual(m.solve('a',self.good,(2,0),2).status,'GUARANTEED')
        with self.assertRaises(ValueError):m.solve('a',self.good,(2,0),3000)
    def test_retry(self):
        m=fixture([action('a','roll',['a','perfect'])],['a'])
        self.assertEqual(m.solve('a',self.good,(30,0),30).status,'POSSIBLE')
if __name__=='__main__':unittest.main()
