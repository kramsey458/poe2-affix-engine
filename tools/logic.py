"""Bounded proof over explicitly trusted finite transitions. This module cannot verify game facts.

Logic.md beside the repository README states the contract, the result fields and the residual limits.
"""
from dataclasses import dataclass,replace
from collections import defaultdict
from collections.abc import Mapping
from operator import le

GRADES=('observed','verified')
DEAD='no trusted route at any depth or budget'

@dataclass(frozen=True)
class Move:
    before: str
    action: str
    after: tuple[str,...]  # each listed state must be reachable, no speculative bounds
    cost: tuple[int,...]
    exhaustive: bool
    evidence: str
    patch: str

@dataclass(frozen=True)
class Option:
    """One nondominated alternative. plan is (Move, Branches) or 'stop'.
    In Result.guaranteed, need is the stock that covers the worst branch at every step.
    In Result.possible, need is the spend along one favourable path that ends at `toward`.
    """
    need: tuple
    steps: int
    plan: object
    toward: object=None

@dataclass(frozen=True)
class Result:
    """status keeps the four original labels. can and must carry the two questions separately,
    each 'YES', 'NO' or 'UNKNOWN'. A 'NO' holds under the returned budget and depth, the trusted
    rules and the allowed states only. notes are (state, action or None, reason) records.
    """
    status: str
    budget: tuple
    depth: int
    reasons: tuple
    plan: object=None
    can: str='UNKNOWN'
    must: str='UNKNOWN'
    guaranteed: tuple=()
    possible: tuple=()
    notes: tuple=()
    complete: bool=True

@dataclass(frozen=True)
class Lead:
    """One known incoming edge. proof is False for a move that can never enter a forward plan.
    detour marks an edge that starts in a state already at least as near to a target.
    """
    target: str
    move: Move
    distance: int
    grade: str
    proof: bool
    detour: bool

@dataclass(frozen=True)
class Leads:
    pairs: tuple
    coverage: str='UNKNOWN'  # index of known incoming edges only
    leads: tuple=()
    targets: tuple=()
    steps: int=0
    bare: tuple=()  # explored states with no known incoming edge. Not proof that none exists.
    cut: tuple=()  # states found but not expanded because of the step bound

class Branches(Mapping):
    """Read-only outcome -> Result table of one move, in the listed order."""
    __slots__=('_items','_index','_hash')
    def __init__(self,items):
        self._items=tuple(items)
        self._index=dict(self._items)
        self._hash=None
    def __getitem__(self,key): return self._index[key]
    def __iter__(self): return iter(self._index)
    def __len__(self): return len(self._index)
    def __hash__(self):
        if self._hash is None: self._hash=hash(self._items)
        return self._hash
    def __eq__(self,other): return self._items==other._items if isinstance(other,Branches) else NotImplemented
    def __repr__(self): return f'Branches({dict(self._index)!r})'

class _WorkLimit(Exception): pass

def _name(value): return isinstance(value,str) and bool(value.strip())
def _within(a,b): return all(map(le,a,b))
def _front(items,limit):
    """Nondominated (vector, steps, tag) entries in a fixed order, and whether the limit cut any."""
    out=[]
    for item in sorted(set(items),key=lambda t:(sum(t[0]),t[1],t[0],t[2])):
        if not any(_within(kept[0],item[0]) and kept[1]<=item[1] for kept in out): out.append(item)
    return tuple(out[:limit]),len(out)>limit

class Model:
    """Exact states including flags and rolls. Assumes a safe stop in every allowed state.
    Trusted is an external allowlist of exact (Move, grade) records, copied at construction.
    Only a verified exhaustive move can enter a plan. An observed move witnesses that its listed
    outcomes exist. It can refute a guarantee and it can keep a question open. It can never
    prove a possibility or a guarantee. A closed state needs an explicit audit reference for
    its full action list. states names extra states that no move mentions, such as a closed
    dead end. Fixed upfront costs only. There is no automatic credit for salvage or inferred
    probability.
    """
    def __init__(self,patch,resources,moves,*,trusted,closed=None,states=None):
        if not _name(patch) or type(trusted) is not dict: raise ValueError('patch and trust map required')
        if type(resources) not in (tuple,list) or not all(_name(x) for x in resources): raise ValueError('ordered resource names required')
        if type(moves) not in (tuple,list): raise ValueError('moves must be a tuple or list')
        if closed is not None and type(closed) is not dict: raise ValueError('closed must map state to audit reference')
        if states is not None and (type(states) not in (tuple,list,set,frozenset) or not all(_name(s) for s in states)): raise ValueError('states must be a collection of names')
        self.patch=patch
        self.resources=tuple(resources)
        if len(set(self.resources))!=len(self.resources): raise ValueError('duplicate resource')
        self.fwd,self.rev=defaultdict(list),defaultdict(list)
        self.closed=dict(closed or {})
        self.grades={}
        seen=set()
        known=set(states or ())
        for m in moves:
            if type(m) is not Move: raise ValueError('exact Move record required')
            if type(m.after) is not tuple or type(m.cost) is not tuple or not _name(m.evidence): raise ValueError('tuple and evidence required')
            if not m.after or m.patch!=patch:
                raise ValueError('mixed patch or empty outcomes')
            if not all(_name(s) for s in (m.before,m.action,*m.after)) or type(m.exhaustive) is not bool:
                raise ValueError('missing state or invalid completeness flag')
            if len(set(m.after))!=len(m.after): raise ValueError('duplicate outcome. Multiplicity carries no odds')
            self.check(m.cost)
            key=m.before,m.action
            if key in seen: raise ValueError('split branches')
            grade=trusted.get(m)
            if type(grade) is not str or grade not in GRADES or (m.exhaustive and grade!='verified'):
                raise ValueError('insufficient evidence grade')
            seen.add(key)
            known.update((m.before,*m.after))
            self.grades[m]=grade
            self.fwd[m.before].append(m)
            for end in m.after: self.rev[end].append(m)
        if self.closed.keys()-known or not all(_name(x) for x in self.closed.values()): raise ValueError('unknown or undocumented closed state')
    def check(self,counts):
        if type(counts) not in (tuple,list) or len(counts)!=len(self.resources) or any(type(n) is not int or n<0 for n in counts):
            raise ValueError('one nonnegative integer per resource required')
    def proof(self,move):
        """True only for a move that may enter a plan: exact trusted record, verified and exhaustive."""
        return type(move) is Move and move.exhaustive is True and self.grades.get(move)=='verified'
    def predecessors(self,targets,steps):
        """Known incoming edges within `steps` edges of a target, nearest first. Leads are single
        edges. They ignore budget, allowed states and the start, and they do not compose into a
        route. coverage stays 'UNKNOWN' because no incoming-edge audit exists. Replay forward.
        """
        if type(targets) not in (tuple,list,set,frozenset) or type(steps) is not int or not 0<=steps<=80: raise ValueError('invalid depth')
        if not all(_name(t) for t in targets): raise ValueError('target state names required')
        distance={t:0 for t in targets}
        frontier=sorted(distance)
        found=[]
        bare=[]
        for layer in range(steps):
            reached=[]
            for state in frontier:
                edges=sorted(self.rev.get(state,()),key=lambda m:(m.before,m.action))
                if not edges: bare.append(state)
                for move in edges:
                    found.append((state,move,layer+1))
                    if move.before not in distance:
                        distance[move.before]=layer+1
                        reached.append(move.before)
            frontier=sorted(reached)
            if not frontier: break
        leads=tuple(Lead(state,move,far,self.grades.get(move,'untrusted'),self.proof(move),distance[move.before]<=distance[state]) for state,move,far in found)
        return Leads(tuple((l.target,l.move) for l in leads),'UNKNOWN',leads,tuple(sorted(targets)),steps,tuple(bare),tuple(frontier))
    def solve(self,start,goal,budget,steps,allowed=lambda state:True,*,limit=256,work=200000):
        """Only returns safe plans. Unknown outcomes cannot certify safety. Recheck leads forward.
        IMPOSSIBLE applies to safe policies under the returned bounds and trusted rules only.
        guaranteed and possible list every nondominated alternative by material vector. plan is
        the first in resource order and states no preference. goal and allowed must be pure.
        Each is called once per state. limit caps each internal frontier and work caps the
        number of (state, stock, depth) records. A cap that is hit turns every 'NO' into
        'UNKNOWN' and sets complete to False.
        """
        self.check(budget)
        if type(steps) is not int or not 0<=steps<=80: raise ValueError('depth must be 0..80')
        if not _name(start) or not callable(goal) or not callable(allowed): raise ValueError('start state name and two predicates required')
        if type(limit) is not int or limit<1 or type(work) is not int or work<1: raise ValueError('positive integer caps required')
        budget=tuple(budget)
        zero=(0,)*len(budget)
        cache={}
        def facts(state):
            if state not in cache:
                cache[state]=(bool(allowed(state)),bool(goal(state)))
            return cache[state]
        ok=lambda state:facts(state)[0]
        hit=lambda state:facts(state)[1]
        moves=lambda state:sorted(self.fwd.get(state,()),key=lambda m:m.action)
        safe=lambda m:all(ok(end) for end in m.after)
        # States from which the trusted rules can still reach a goal or an unknown, ignoring every bound.
        live,back,seen,stack=set(),defaultdict(set),set(),[start]
        while stack:
            state=stack.pop()
            if state in seen or not ok(state): continue
            seen.add(state)
            if hit(state) or state not in self.closed: live.add(state)
            if hit(state): continue
            for m in moves(state):
                if m not in self.grades: live.add(state)
                elif not safe(m): continue
                elif not self.proof(m):
                    live.add(state)
                    stack.extend(m.after)  # their own standing can still refute this move's guarantee
                else:
                    for end in m.after:
                        back[end].add(state)
                        stack.append(end)
        stack=list(live)
        while stack:
            for state in back[stack.pop()]:
                if state not in live:
                    live.add(state)
                    stack.append(state)
        cut=[False]
        def front(items):
            out,lost=_front(items,limit)
            cut[0]=cut[0] or lost
            return out
        def fold(cost,fronts,count):
            """cost plus the componentwise worst case over one entry from each child front."""
            part=((zero,0,''),)
            for child in fronts:
                part=front([(v,s,'') for v,s in ((tuple(map(max,a,b)),max(s,t) if count else 0) for a,s,_ in part for b,t,_ in child)
                            if _within(map(sum,zip(cost,v)),budget)])
                if not part: break
            return [(tuple(map(sum,zip(cost,v))),s+1 if count else 0) for v,s,_ in part]
        table={}
        def node(state,left):
            """Stock-independent frontiers within the budget: sure plans, favourable paths, and the
            least stock at which a guarantee or a possibility is not yet refuted."""
            key=state,left
            if key in table: return table[key]
            sure,path,maybe_sure,maybe_path=[],[],[],[]
            if ok(state) and hit(state):
                sure,path,maybe_sure,maybe_path=[(zero,0,'')],[(zero,0,('',''))],[(zero,0,'')],[(zero,0,'')]
            elif ok(state) and state in live and left:
                if state not in self.closed:
                    maybe_sure.append((zero,0,''))
                    maybe_path.append((zero,0,''))
                for m in moves(state):
                    if not _within(m.cost,budget): continue
                    if m not in self.grades:
                        maybe_sure.append((m.cost,0,''))
                        maybe_path.append((m.cost,0,''))
                        continue
                    if not safe(m): continue
                    kids=[node(end,left-1) for end in m.after]
                    maybe_sure+=[(v,0,'') for v,_ in fold(m.cost,[k[2] for k in kids],False)]
                    if not self.proof(m):
                        maybe_path.append((m.cost,0,''))
                        continue
                    sure+=[(v,s,m.action) for v,s in fold(m.cost,[k[4] for k in kids],True)]
                    for end,kid in zip(m.after,kids):
                        for source,target,tag in ((kid[5],path,(m.action,end)),(kid[3],maybe_path,'')):
                            for v,s,_ in source:
                                total=tuple(map(sum,zip(m.cost,v)))
                                if _within(total,budget): target.append((total,s+1 if tag else 0,tag))
            sure,path,maybe_sure,maybe_path=(front(x) for x in (sure,path,maybe_sure,maybe_path))
            table[key]=material(sure),material(path),maybe_sure,maybe_path,sure,path
            return table[key]
        def material(entries):
            """Nondominated material vectors in resource order. A dominating entry is never dearer,
            so filtering this list by any stock still gives every alternative for that stock."""
            out=[]
            for item in entries:
                if not any(_within(kept[0],item[0]) for kept in out): out.append(item)
            return tuple(sorted(out,key=lambda t:(t[0],t[1],t[2])))
        def best(entries,stock): return [item for item in entries if _within(item[0],stock)]
        def any_within(entries,stock): return any(_within(item[0],stock) for item in entries)
        def steer(kid,need,toward):
            """Point each branch at its alternative that fits inside this option's own need, so that
            following plan never leaves the option. A sure option steers every branch. A favourable
            path steers only its own branch, and leaves it alone once that branch is guaranteed."""
            move,branches=kid
            rest=tuple(a-b for a,b in zip(need,move.cost))
            out,changed=[],False
            for end,child in branches.items():
                options=child.guaranteed if toward is None else child.possible if end==toward and child.must!='YES' else ()
                fit=next((o for o in options if _within(o.need,rest)),None)
                if fit and fit.plan is not child.plan:
                    child,changed=replace(child,plan=fit.plan),True
                out.append((end,child))
            return (move,Branches(out)) if changed else kid
        memo,started={},[0]
        def visit(state,stock,left):
            key=state,stock,left
            if key in memo: return memo[key]
            if started[0]>=work: raise _WorkLimit
            started[0]+=1
            notes,kids,sure,path=set(),{},(),()
            can=must='NO'
            if not ok(state): notes.add((state,None,'forbidden state'))
            elif hit(state):
                can=must='YES'
                sure=path=(Option(zero,0,'stop'),)
            elif state not in live:
                for m in moves(state): notes.add((state,m.action,DEAD if safe(m) else 'possible forbidden outcome'))
                if not notes: notes.add((state,None,'closed with no moves'))
            elif left==0: notes.add((state,None,'depth limit'))
            else:
                if state not in self.closed: notes.add((state,None,'open action list'))
                elif not self.fwd.get(state): notes.add((state,None,'closed with no moves'))
                for m in moves(state):
                    remaining=tuple(a-b for a,b in zip(stock,m.cost))
                    if min(remaining,default=0)<0: notes.add((state,m.action,'budget'))
                    elif m not in self.grades: notes.add((state,m.action,'untrusted move'))
                    elif not safe(m): notes.add((state,m.action,'possible forbidden outcome'))
                    elif not self.proof(m): notes.add((state,m.action,'incomplete outcomes'))
                    else:
                        kids[m.action]=m,Branches((end,visit(end,remaining,left-1)) for end in m.after)
                        for child in kids[m.action][1].values(): notes.update(child.notes)
                fronts=node(state,left)
                sure=tuple(Option(v,s,steer(kids[a],v,None)) for v,s,a in best(fronts[0],stock))
                path=tuple(Option(v,s,steer(kids[tag[0]],v,tag[1]),tag[1]) for v,s,tag in best(fronts[1],stock))
                must='YES' if sure else 'UNKNOWN' if any_within(fronts[2],stock) else 'NO'
                can='YES' if path else 'UNKNOWN' if any_within(fronts[3],stock) else 'NO'
                if cut[0] and 'NO' in (can,must):  # a cut frontier cannot support a negative
                    notes.add((state,None,'search truncated'))
                    can,must=(x if x=='YES' else 'UNKNOWN' for x in (can,must))
            status='GUARANTEED' if must=='YES' else 'POSSIBLE' if can=='YES' else 'UNKNOWN' if can=='UNKNOWN' else 'IMPOSSIBLE'
            reasons={reason for _,_,reason in notes}
            if status=='POSSIBLE': reasons.add('safe witness only, no odds or guarantee inferred')
            plan=sure[0].plan if sure else path[0].plan if path else None
            memo[key]=Result(status,stock,left,tuple(sorted(reasons)),plan,can,must,sure,path,
                             tuple(sorted(notes,key=lambda n:(n[0],n[1] or '',n[2]))),not cut[0])
            return memo[key]
        node(start,steps)
        try:
            while True:
                before=cut[0]
                memo.clear()
                started[0]=0
                out=visit(start,budget,steps)
                if cut[0]==before: return out
        except _WorkLimit:
            return Result('UNKNOWN',budget,steps,('work limit',),notes=((start,None,'work limit'),),complete=False)
