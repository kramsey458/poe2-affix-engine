"""Bounded proof over explicitly trusted finite transitions. This module cannot verify game facts."""
from dataclasses import dataclass
from functools import lru_cache
from collections import defaultdict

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
class Result:
    status: str
    budget: tuple
    depth: int
    reasons: tuple
    plan: object=None

@dataclass(frozen=True)
class Leads:
    pairs: tuple
    coverage: str='UNKNOWN'  # index of known incoming edges only

class Model:
    """Exact states including flags and rolls. Assumes a safe stop in every allowed state.
    Trusted is an external allowlist of exact (Move, grade) records. Observations witness
    existence only. A closed state needs an explicit audit reference for its full action list.
    Fixed upfront costs only. There is no automatic credit for salvage or inferred probability.
    """
    def __init__(self,patch,resources,moves,*,trusted,closed=None):
        if not isinstance(patch,str) or not patch.strip() or not isinstance(trusted,dict):raise ValueError('patch and trust map required')
        if type(resources) not in (tuple,list) or not all(isinstance(x,str) and x.strip() for x in resources):raise ValueError('ordered resource names required')
        self.resources=tuple(resources)
        if len(set(self.resources))!=len(self.resources): raise ValueError('duplicate resource')
        self.fwd,self.rev=defaultdict(list),defaultdict(list)
        self.closed=dict(closed or {})
        seen=set()
        states=set()
        for m in moves:
            if type(m.after)!=tuple or type(m.cost)!=tuple or not isinstance(m.evidence,str) or not m.evidence.strip():raise ValueError('tuple and evidence required')
            key=m.before,m.action
            if key in seen or m.patch!=patch or not m.evidence or not m.after:
                raise ValueError('mixed patch, missing evidence, empty outcomes or split branches')
            if not all(isinstance(s,str) and s.strip() for s in (m.before,m.action,patch,*m.after)) or type(m.exhaustive) is not bool:
                raise ValueError('missing state or invalid completeness flag')
            grade=trusted.get(m)
            if grade not in ('observed','verified') or (m.exhaustive and grade!='verified'):
                raise ValueError('insufficient evidence grade')
            self.check(m.cost)
            seen.add(key)
            states.update((m.before,*m.after))
            self.fwd[m.before].append(m)
            for end in set(m.after): self.rev[end].append(m)
        if self.closed.keys()-states or not all(isinstance(x,str) and x.strip() for x in self.closed.values()): raise ValueError('unknown or undocumented closed state')
    def check(self,counts):
        if type(counts) not in (tuple,list) or len(counts)!=len(self.resources) or any(type(n) is not int or n<0 for n in counts):
            raise ValueError('one nonnegative integer per resource required')
    def predecessors(self,targets,steps):
        if type(targets) not in (tuple,list,set,frozenset) or type(steps) is not int or not 0<=steps<=80: raise ValueError('invalid depth')
        frontier=set(targets)
        seen=set()
        out=[]
        for _ in range(steps):
            previous=set()
            for state in sorted(frontier-seen):
                seen.add(state)
                for move in self.rev.get(state,()):
                    out.append((state,move))
                    previous.add(move.before)
            frontier=previous
            if not frontier: break
        return Leads(tuple(out))
    def solve(self,start,goal,budget,steps,allowed=lambda state:True):
        """Only returns safe plans. Unknown outcomes cannot certify safety. Recheck leads forward.
        IMPOSSIBLE applies to safe policies under the returned bounds and trusted rules only.
        """
        self.check(budget)
        if type(steps) is not int or not 0<=steps<=80: raise ValueError('depth must be 0..80')
        @lru_cache(None)
        def visit(state,stock,left):
            def result(status,reasons=(),plan=None): return Result(status,stock,left,tuple(sorted(set(reasons))),plan)
            if not allowed(state): return result('IMPOSSIBLE',['forbidden state'])
            if goal(state): return result('GUARANTEED',plan='stop')
            if left==0: return result('IMPOSSIBLE',['depth limit'])
            unknown=state not in self.closed
            reasons=['open action list'] if unknown else []
            witness=None
            for m in self.fwd.get(state,()):
                remaining=tuple(a-b for a,b in zip(stock,m.cost))
                if min(remaining,default=0)<0:
                    reasons.append('budget')
                    continue
                if not all(allowed(end) for end in m.after):
                    reasons.append('possible forbidden outcome')
                    continue
                if not m.exhaustive:
                    unknown=True
                    reasons.append('incomplete outcomes')
                    continue
                branches={end:visit(end,remaining,left-1) for end in m.after}
                statuses={r.status for r in branches.values()}
                if statuses=={'GUARANTEED'}:return result('GUARANTEED',plan=(m,branches))
                if statuses & {'POSSIBLE','GUARANTEED'}:
                    witness=(m,branches)
                if 'UNKNOWN' in statuses: unknown=True
                for r in branches.values():reasons.extend(r.reasons)
            if witness:return result('POSSIBLE',reasons+['safe witness only, no odds or guarantee inferred'],witness)
            return result('UNKNOWN' if unknown else 'IMPOSSIBLE',reasons or ['closed with no moves'])
        return visit(start,tuple(budget),steps)
