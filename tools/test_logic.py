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

done=lambda s:s=='done'
def one(moves,closed=(),**kw):
    """Single-resource fixture."""
    return Model('fixture',['x'],moves,trusted={m:'verified' for m in moves},closed={s:'fixture' for s in closed},**kw)
def act(s,a,results,cost=(1,),full=True): return Move(s,a,tuple(results),cost,full,'synthetic','fixture')

class Uncertainty(unittest.TestCase):
    """Possibility and guarantee are separate axes. An unknown is never folded into a yes or a no."""
    def test_possible_keeps_open_sibling(self):
        m=one([act('start','roll',['done','mystery'])],['start'])
        out=m.solve('start',done,(1,),2)
        self.assertEqual((out.status,out.can,out.must),('POSSIBLE','YES','UNKNOWN'))
        self.assertIn(('mystery',None,'open action list'),out.notes)
        self.assertIn('open action list',out.reasons)
        child=out.plan[1]['mystery']
        self.assertEqual((child.status,child.budget,child.depth),('UNKNOWN',(0,),1))
    def test_possible_with_refuted_guarantee(self):
        m=one([act('start','roll',['done','miss'])],['start','miss'])
        out=m.solve('start',done,(1,),2)
        self.assertEqual((out.status,out.can,out.must),('POSSIBLE','YES','NO'))
        self.assertEqual(out.plan[1]['miss'].status,'IMPOSSIBLE')
        self.assertIn(('miss',None,'closed with no moves'),out.notes)
    def test_unknown_possibility_with_refuted_guarantee(self):
        m=one([act('start','roll',['dead','mystery'])],['start','dead'])
        out=m.solve('start',done,(1,),2)
        self.assertEqual((out.status,out.can,out.must),('UNKNOWN','UNKNOWN','NO'))
    def test_unknown_both(self):
        out=one([]).solve('anywhere',done,(1,),2)
        self.assertEqual((out.status,out.can,out.must),('UNKNOWN','UNKNOWN','UNKNOWN'))
    def test_sure_and_refuted(self):
        m=one([act('a','x',['done'])],['a'])
        out=m.solve('a',done,(1,),1)
        self.assertEqual((out.status,out.can,out.must),('GUARANTEED','YES','YES'))
        out=m.solve('a',done,(0,),1)
        self.assertEqual((out.status,out.can,out.must),('IMPOSSIBLE','NO','NO'))
        self.assertEqual(out.notes,(('a','x','budget'),))
    def test_budget_decides_unknown(self):
        """An unknown that cannot be afforded is a bounded no, attributed to the budget."""
        m=one([act('a','op',['done'],(2,),False)],['a'])
        self.assertEqual(m.solve('a',done,(2,),1).status,'UNKNOWN')
        out=m.solve('a',done,(1,),1)
        self.assertEqual((out.status,out.reasons),('IMPOSSIBLE',('budget',)))
    def test_observed_is_a_lead_not_a_proof(self):
        seen=act('a','op',['done'],full=False)
        m=Model('fixture',['x'],[seen],trusted={seen:'observed'},closed={'a':'fixture'})
        out=m.solve('a',done,(5,),5)
        self.assertEqual((out.status,out.can,out.must,out.plan),('UNKNOWN','UNKNOWN','UNKNOWN',None))
        self.assertEqual(out.notes,(('a','op','incomplete outcomes'),))
        self.assertEqual((out.guaranteed,out.possible),((),()))
    def test_listed_dead_outcome_refutes_guarantee_of_incomplete_move(self):
        seen=act('a','op',['done','dead'],full=False)
        m=Model('fixture',['x'],[seen],trusted={seen:'observed'},closed={'a':'f','dead':'f'})
        out=m.solve('a',done,(5,),5)
        self.assertEqual((out.status,out.can,out.must),('UNKNOWN','UNKNOWN','NO'))
    def test_incomplete_move_into_unexplored_state_keeps_guarantee_open(self):
        seen=act('a','op',['mystery'],full=False)
        m=Model('fixture',['x'],[seen],trusted={seen:'observed'},closed={'a':'f'})
        out=m.solve('a',done,(5,),5)
        self.assertEqual((out.status,out.can,out.must),('UNKNOWN','UNKNOWN','UNKNOWN'))
    def test_forbidden_listed_outcome(self):
        bad=act('a','op',['done','lost'],full=False)
        safe=lambda s:s!='lost'
        closed=Model('fixture',['x'],[bad],trusted={bad:'observed'},closed={'a':'f'})
        self.assertEqual(closed.solve('a',done,(1,),1,safe).status,'IMPOSSIBLE')
        opened=Model('fixture',['x'],[bad],trusted={bad:'observed'})
        out=opened.solve('a',done,(1,),1,safe)
        self.assertEqual((out.status,out.plan),('UNKNOWN',None))
        self.assertIn(('a','op','possible forbidden outcome'),out.notes)
    def test_forbidden_start_beats_goal(self):
        out=one([]).solve('done',done,(0,),0,lambda s:False)
        self.assertEqual((out.status,out.reasons),('IMPOSSIBLE',('forbidden state',)))
    def test_tampered_move_cannot_prove(self):
        m=one([act('a','x',['b'])],['a','b'])
        fake=act('a','cheat',['done'],(0,))
        m.fwd['a'].append(fake)
        out=m.solve('a',done,(1,),2)
        self.assertNotIn(out.status,('GUARANTEED','POSSIBLE'))
        self.assertIn(('a','cheat','untrusted move'),out.notes)
        self.assertEqual(out.plan,None)
    def test_trust_map_changed_after_build(self):
        move=act('a','x',['done'])
        trust={move:'verified'}
        m=Model('fixture',['x'],[move],trusted=trust,closed={'a':'f'})
        trust.clear()
        self.assertEqual(m.solve('a',done,(1,),1).status,'GUARANTEED')
        self.assertEqual(m.grades[move],'verified')

class Bounds(unittest.TestCase):
    def test_closed_cycle_is_not_a_depth_problem(self):
        m=one([act('a','x',['b'],(0,)),act('b','y',['a'],(0,))],['a','b'])
        out=m.solve('a',done,(5,),80)
        self.assertEqual(out.status,'IMPOSSIBLE')
        self.assertNotIn('depth limit',out.reasons)
        self.assertEqual(out.reasons,('no trusted route at any depth or budget',))
    def test_depth_limit_named_when_depth_is_the_cause(self):
        m=one([act('a','x',['b'],(0,)),act('b','y',['a'],(0,)),act('b','z',['c'],(0,)),act('c','w',['done'],(0,))],['a','b','c'])
        out=m.solve('a',done,(0,),2)
        self.assertEqual((out.status,out.reasons),('IMPOSSIBLE',('depth limit',)))
        self.assertEqual(m.solve('a',done,(0,),3).status,'GUARANTEED')
    def test_open_state_above_closed_dead_end(self):
        m=one([act('a','x',['dead'])],['dead'])
        self.assertEqual(m.solve('a',done,(1,),3).status,'UNKNOWN')
    def test_frontier_limit_never_makes_a_no(self):
        moves=[Move('s','go',('c',),(0,1),True,'synthetic','fixture'),
               Move('c','p',('done',),(2,0),True,'synthetic','fixture'),
               Move('c','q',('done',),(0,2),True,'synthetic','fixture')]
        m=fixture(moves,['s','c'])
        self.assertEqual(m.solve('s',done,(2,2),2).status,'GUARANTEED')
        out=m.solve('s',done,(2,2),2,limit=1)
        self.assertEqual((out.status,out.complete),('UNKNOWN',False))
        self.assertIn('search truncated',out.reasons)
    def test_work_limit(self):
        m=one([act('a','x',['b']),act('b','y',['done'])],['a','b'])
        out=m.solve('a',done,(2,),2,work=1)
        self.assertEqual((out.status,out.complete,out.reasons),('UNKNOWN',False,('work limit',)))
        for bad in [{'limit':0},{'limit':True},{'work':0},{'work':'9'}]:
            with self.assertRaises(ValueError): m.solve('a',done,(2,),2,**bad)
    def test_callbacks_run_once_per_state(self):
        calls=[]
        def goal(s):
            calls.append(s)
            return s=='perfect'
        m=fixture([action('a','x',['b','c']),action('b','y',['d']),action('c','z',['d']),action('d','w',['perfect'])],['a','b','c','d'])
        self.assertEqual(m.solve('a',goal,(3,0),3).status,'GUARANTEED')
        self.assertEqual(len(calls),len(set(calls)))
    def test_size(self):
        moves=[]
        for i in range(40):
            moves.append(action(f's{i}','roll',[f's{i}',f's{i+1}']))
            moves.append(action(f's{i}','pay',[f's{i+1}'],(0,2)))
        m=fixture(moves,[f's{i}' for i in range(40)])
        out=m.solve('s0',lambda s:s=='s40',(80,80),80)
        self.assertEqual(out.status,'GUARANTEED')
        self.assertEqual([o.need for o in out.guaranteed],[(0,80)])
        self.assertEqual([o.need for o in out.possible],[(i,80-2*i) for i in range(41)])

def reference(model,goal,allowed,state,stock,left):
    """Plain recursion over one stock. Returns (can, must) with 2 yes, 1 unknown, 0 no."""
    if not allowed(state): return 0,0
    if goal(state): return 2,2
    if left==0: return 0,0
    can=must=0 if state in model.closed else 1
    for m in model.fwd.get(state,()):
        rest=tuple(a-b for a,b in zip(stock,m.cost))
        if min(rest)<0 or not all(allowed(e) for e in m.after): continue
        kids=[reference(model,goal,allowed,e,rest,left-1) for e in m.after]
        if m.exhaustive:
            can=max(can,max(k[0] for k in kids))
            must=max(must,min(k[1] for k in kids))
        else:
            can=max(can,1)
            must=max(must,min(1,min(k[1] for k in kids)))
    return can,must

class Agreement(unittest.TestCase):
    def test_random_models_match_plain_recursion(self):
        """Seeded synthetic graphs. Every stock under the budget must agree with a direct search,
        and the alternatives found at the full budget must predict the answer at every smaller stock."""
        import random,itertools
        rng=random.Random(696)
        names=['s0','s1','s2','s3','s4','win','bad']
        word={2:'YES',1:'UNKNOWN',0:'NO'}
        goal=lambda s:s=='win'
        allowed=lambda s:s!='bad'
        for case in range(250):
            moves,trust=[],{}
            for s in names[:5]:
                for a in rng.sample(['p','q','r'],rng.randint(0,3)):
                    full=rng.random()<0.75
                    m=Move(s,a,tuple(rng.sample(names,rng.randint(1,3))),(rng.randint(0,2),rng.randint(0,2)),full,'synthetic','fixture')
                    moves.append(m)
                    trust[m]='verified' if full or rng.random()<0.5 else 'observed'
            closed={s:'fixture' for s in names if rng.random()<0.8 and any(s in (m.before,*m.after) for m in moves)}
            model=Model('fixture',['x','y'],moves,trusted=trust,closed=closed)
            budget,steps=(rng.randint(0,4),rng.randint(0,4)),rng.randint(0,5)
            top=model.solve('s0',goal,budget,steps,allowed)
            self.assertTrue(top.complete)
            for caps in ({'limit':1},{'limit':2},{'work':3}):
                cut=model.solve('s0',goal,budget,steps,allowed,**caps)
                can,must=reference(model,goal,allowed,'s0',budget,steps)
                self.assertIn(cut.can,(word[can],'UNKNOWN'),(case,caps))
                self.assertIn(cut.must,(word[must],'UNKNOWN'),(case,caps))
                self.assertTrue(not cut.complete or (cut.can,cut.must)==(top.can,top.must),(case,caps))
                self.assertFalse(not cut.complete and 'NO' in (cut.can,cut.must),(case,caps))
            for stock in itertools.product(range(budget[0]+1),range(budget[1]+1)):
                can,must=reference(model,goal,allowed,'s0',stock,steps)
                out=model.solve('s0',goal,stock,steps,allowed)
                self.assertEqual((out.can,out.must),(word[can],word[must]),(case,stock))
                self.assertEqual(must==2,any(all(a<=b for a,b in zip(o.need,stock)) for o in top.guaranteed),(case,stock))
                self.assertEqual(can==2,any(all(a<=b for a,b in zip(o.need,stock)) for o in top.possible),(case,stock))
                for options in (out.guaranteed,out.possible):
                    needs=[o.need for o in options]
                    self.assertEqual(needs,sorted(set(needs)))
                    self.assertFalse(any(a!=b and all(x<=y for x,y in zip(a,b)) for a in needs for b in needs),(case,stock))
                for option in out.guaranteed:
                    self.assertEqual(self.worst(option.plan,[]),option.need,(case,stock))
    def worst(self,plan,trail):
        """Worst-case spend of the displayed policy. Fails on a repeated state or an unproven move."""
        if plan=='stop': return (0,0)
        move,branches=plan
        self.assertNotIn(move.before,trail)
        self.assertTrue(move.exhaustive)
        self.assertEqual(tuple(branches),move.after)
        kids=[self.worst(r.plan,trail+[move.before]) for r in branches.values()]
        return tuple(c+max(k[i] for k in kids) for i,c in enumerate(move.cost))

class Costs(unittest.TestCase):
    """Alternatives are compared on whole material vectors. No exchange rate is assumed."""
    def test_cheaper_route_wins_at_any_budget_and_order(self):
        hi,lo=act('start','hi',['done'],(10,)),act('start','lo',['done'],(1,))
        for moves in ([hi,lo],[lo,hi]):
            m=one(moves,['start'])
            for stock in ((5,),(10,),(50,)):
                out=m.solve('start',done,stock,1)
                self.assertEqual((out.plan[0],out.guaranteed[0].need),(lo,(1,)))
                self.assertEqual(len(out.guaranteed),1)
                self.assertEqual(out.plan[1]['done'].budget,(stock[0]-1,))
    def test_no_circular_guarantee(self):
        burn,win=act('a','burn',['a']),act('a','win',['done'])
        for moves in ([burn,win],[win,burn]):
            out=one(moves,['a']).solve('a',done,(4,),4)
            self.assertEqual((out.status,out.plan[0]),('GUARANTEED',win))
            self.assertEqual([(o.need,o.steps) for o in out.guaranteed],[((1,),1)])
    def test_no_free_circular_guarantee(self):
        spin,win=act('a','aaa-spin',['a'],(0,)),act('a','win',['done'])
        out=one([spin,win],['a']).solve('a',done,(4,),4)
        self.assertEqual((out.plan[0],out.guaranteed[0].steps),(win,1))
    def test_no_self_sabotaging_witness(self):
        win,risk=act('a','win',['done','miss']),act('a','risk',['a','miss'])
        for moves in ([win,risk],[risk,win]):
            out=one(moves,['a','miss']).solve('a',done,(3,),3)
            self.assertEqual((out.status,out.plan[0]),('POSSIBLE',win))
            self.assertEqual([(o.need,o.steps,o.toward) for o in out.possible],[((1,),1,'done')])
    def test_retry_is_one_click_then_a_fresh_decision(self):
        m=fixture([action('a','roll',['a','perfect'])],['a'])
        out=m.solve('a',lambda s:s=='perfect',(30,0),30)
        self.assertEqual((out.status,out.must),('POSSIBLE','NO'))
        self.assertEqual([(o.need,o.steps) for o in out.possible],[((1,0),1)])
        again=out.plan[1]['a']
        self.assertEqual((again.status,again.budget,again.depth),('POSSIBLE',(29,0),29))
    def test_incomparable_routes_are_both_kept(self):
        a,b,c=action('s','a',['done'],(1,0)),action('s','b',['done'],(0,1)),action('s','c',['done'],(2,1))
        for moves in ([a,b,c],[c,b,a]):
            out=fixture(moves,['s']).solve('s',done,(5,5),1)
            self.assertEqual([(o.need,o.plan[0]) for o in out.guaranteed],[((0,1),b),((1,0),a)])
            self.assertEqual(out.plan[0],b)
        out=fixture([a,b,c],['s']).solve('s',done,(5,0),1)
        self.assertEqual([o.need for o in out.guaranteed],[(1,0)])
    def test_guarantee_needs_the_worst_of_every_branch(self):
        moves=[action('s','roll',['m1','m2'],(1,0)),action('m1','fix',['done'],(0,2)),action('m2','fix',['done'],(3,0))]
        m=fixture(moves,['s','m1','m2'])
        out=m.solve('s',done,(4,2),2)
        self.assertEqual([(o.need,o.steps) for o in out.guaranteed],[((4,2),2)])
        self.assertEqual([o.need for o in out.possible],[(1,2),(4,0)])
        self.assertEqual(out.plan[1]['m1'].budget,(3,2))
        short=m.solve('s',done,(4,1),2)
        self.assertEqual((short.status,short.must),('POSSIBLE','NO'))
        self.assertEqual([(o.need,o.toward) for o in short.possible],[((4,0),'m2')])
    def test_order_of_two_steps_matters(self):
        moves=[act('raw','isolate',['lone']),act('lone','replace',['done']),
               act('raw','replace',['done','lost']),act('lost','isolate',['lost2'])]
        m=one(moves,['raw','lone','lost','lost2'])
        out=m.solve('raw',done,(2,),2)
        self.assertEqual((out.status,out.plan[0].action),('GUARANTEED','isolate'))
        self.assertEqual([(o.need,o.plan[0].action) for o in out.possible],[((1,),'replace')])
        out=m.solve('raw',done,(1,),2)
        self.assertEqual((out.status,out.must,out.plan[0].action),('POSSIBLE','NO','replace'))
    def test_alternative_stays_inside_its_own_need(self):
        """Following plan from an alternative never loops back or spends outside that alternative."""
        moves=[action('s','z',['done'],(0,2)),action('s','a',['c'],(1,0)),action('c','p',['done'],(5,0)),action('c','b',['s'],(0,1))]
        out=fixture(moves,['s','c']).solve('s',done,(6,3),4)
        chains=[]
        for option in out.guaranteed:
            chain,plan=[],option.plan
            while plan!='stop':
                chain.append(plan[0].action)
                plan=plan[1][plan[0].after[0]].plan
            chains.append((option.need,chain))
        self.assertEqual(chains,[((0,2),['z']),((6,0),['a','p'])])
        child=out.guaranteed[1].plan[1]['c']
        self.assertEqual((child.budget,[o.need for o in child.guaranteed]),((5,3),[(0,3),(5,0)]))
    def test_witness_stays_on_its_own_path(self):
        moves=[action('s','z',['done','miss'],(0,2)),action('s','a',['c'],(1,0)),action('c','p',['done','miss'],(5,0)),action('c','b',['s'],(0,1))]
        out=fixture(moves,['s','c','miss']).solve('s',done,(6,3),4)
        self.assertEqual(out.status,'POSSIBLE')
        chains=[]
        for option in out.possible:
            chain,plan,end=[],option.plan,option.toward
            while plan:
                chain.append(plan[0].action)
                step=plan[1][end]
                plan,end=(step.plan,step.possible[0].toward) if step.plan!='stop' else (None,None)
                if plan: end=[o for o in step.possible if o.plan is plan][0].toward
            chains.append((option.need,chain))
        self.assertEqual(chains,[((0,2),['z']),((6,0),['a','p'])])
    def test_result_is_immutable_and_hashable(self):
        out=one([act('a','x',['done','miss'])],['a','miss']).solve('a',done,(1,),1)
        hash(out)
        with self.assertRaises(TypeError): out.plan[1]['done']=None
        self.assertEqual(sorted(out.plan[1]),['done','miss'])

class Guards(unittest.TestCase):
    def build(self,move,**kw): return Model('fixture',['x'],[move],trusted={move:'verified'},**kw)
    def test_malformed_moves(self):
        ok=act('s','a',['b'])
        bad=[Move('s','a',(e for e in ['b']),(1,),True,'e','fixture'),
             Move('s','a','ab',(1,),True,'e','fixture'),
             Move('s','a',['b'],(1,),True,'e','fixture'),
             Move('s','a',('b',),[1],True,'e','fixture'),
             Move('s','a',('b',),frozenset({1}),True,'e','fixture'),
             Move('s','a',('b',),(True,),True,'e','fixture'),
             Move('s','a',('b','b'),(1,),True,'e','fixture'),
             Move('s','a',('b',' '),(1,),True,'e','fixture'),
             Move('s','a',('b',),(1,),1,'e','fixture'),
             Move('s','a',('b',),(1,),True,'  ','fixture'),
             Move('s','a',('b',),(1,),True,None,'fixture'),
             Move('s',3,('b',),(1,),True,'e','fixture'),
             ('s','a',('b',),(1,),True,'e','fixture')]
        for move in bad:
            with self.assertRaises(ValueError,msg=repr(move)): Model('fixture',['x'],[move],trusted={ok:'verified'})
        class Loud(Move): pass
        with self.assertRaises(ValueError): Model('fixture',['x'],[Loud(*[getattr(ok,f) for f in ok.__dataclass_fields__])],trusted={ok:'verified'})
    def test_malformed_model(self):
        ok=act('s','a',['b'])
        for kw in [{'closed':['sb']},{'closed':{'s':' '}},{'closed':{'s':None}},{'states':'sb'},{'states':['']},{'closed':{'zz':'ref'}}]:
            with self.assertRaises(ValueError,msg=repr(kw)): self.build(ok,**kw)
        for args in [('',['x']),('fixture','x'),('fixture',[' ']),('fixture',('x' for _ in [1]))]:
            with self.assertRaises(ValueError,msg=repr(args)): Model(*args,[],trusted={})
        with self.assertRaises(ValueError): Model('fixture',['x'],(m for m in [ok]),trusted={ok:'verified'})
        with self.assertRaises(ValueError): Model('fixture',['x'],[],trusted=None)
        with self.assertRaises(ValueError): Model('fixture',['x'],[ok],trusted={ok:['verified']})
        self.assertEqual(self.build(ok).patch,'fixture')
    def test_standalone_closed_dead_end(self):
        m=Model('fixture',['x'],[],trusted={},closed={'corrupted':'audit'},states=['corrupted'])
        out=m.solve('corrupted',done,(9,),9)
        self.assertEqual((out.status,out.reasons),('IMPOSSIBLE',('closed with no moves',)))
    def test_malformed_queries(self):
        m=self.build(act('s','a',['done']),closed={'s':'f'})
        for budget in [{1:0},{5},'5',5,(True,),(1,1),(-1,),(1.0,)]:
            with self.assertRaises(ValueError,msg=repr(budget)): m.solve('s',done,budget,1)
        for start in [None,'',' ',('s',)]:
            with self.assertRaises(ValueError,msg=repr(start)): m.solve(start,done,(1,),1)
        for steps in [True,-1,81,1.0]:
            with self.assertRaises(ValueError,msg=repr(steps)): m.solve('s',done,(1,),steps)
        with self.assertRaises(ValueError): m.solve('s','done',(1,),1)
        with self.assertRaises(ValueError): m.solve('s',done,(1,),1,None)
        for targets in ['done',[1,'a'],[''],(t for t in ['done']),None]:
            with self.assertRaises(ValueError,msg=repr(targets)): m.predecessors(targets,1)
        for steps in [81,True,-1]:
            with self.assertRaises(ValueError): m.predecessors(['done'],steps)

class Reverse(unittest.TestCase):
    """Leads keep their metadata. A lead is one known incoming edge and never a route."""
    def setUp(self):
        self.seen=act('odd','glimpse',['T'],full=False)
        self.moves=[act('A','direct',['T'],(10,)),act('S','open',['A']),act('A','side',['M']),act('M','finish',['T']),act('T','spin',['T'],(0,))]
        trust={m:'verified' for m in self.moves}
        trust[self.seen]='observed'
        self.model=Model('fixture',['x'],self.moves+[self.seen],trusted=trust,closed={s:'f' for s in 'SAMT'})
    def test_metadata(self):
        out=self.model.predecessors(['T'],2)
        self.assertEqual(out.coverage,'UNKNOWN')
        self.assertEqual((out.targets,out.steps),(('T',),2))
        self.assertEqual(out.pairs,tuple((l.target,l.move) for l in out.leads))
        by={l.move.action:l for l in out.leads}
        self.assertEqual({a:l.distance for a,l in by.items()},{'direct':1,'finish':1,'glimpse':1,'spin':1,'side':2,'open':2})
        self.assertEqual((by['glimpse'].grade,by['glimpse'].proof),('observed',False))
        self.assertEqual((by['direct'].grade,by['direct'].proof),('verified',True))
        self.assertTrue(by['spin'].detour)
        self.assertFalse(by['finish'].detour or by['open'].detour)
        self.assertEqual(out.bare,('odd',))
        self.assertEqual(out.cut,('S',))
    def test_leads_are_not_routes(self):
        """Every edge of S>A>M>T is a lead within two steps. The route needs three. Forward replay decides."""
        self.assertEqual(len(self.model.predecessors(['T'],2).leads),6)
        goal=lambda s:s=='T'
        out=self.model.solve('S',goal,(3,),2)
        self.assertEqual((out.status,out.reasons),('IMPOSSIBLE',('budget','depth limit')))
        self.assertEqual(self.model.solve('S',goal,(3,),3).guaranteed[0].need,(3,))
    def test_empty_and_zero(self):
        out=self.model.predecessors(['nowhere'],5)
        self.assertEqual((out.pairs,out.coverage,out.bare,out.cut),((),'UNKNOWN',('nowhere',),()))
        out=self.model.predecessors(['T'],0)
        self.assertEqual((out.pairs,out.cut,out.coverage),((),('T',),'UNKNOWN'))
    def test_order_independent(self):
        trust={m:'verified' for m in self.moves}
        trust[self.seen]='observed'
        other=Model('fixture',['x'],[self.seen]+self.moves[::-1],trusted=trust,closed={s:'f' for s in 'SAMT'})
        self.assertEqual(other.predecessors({'T'},3),self.model.predecessors(['T'],3))
if __name__=='__main__':unittest.main()
