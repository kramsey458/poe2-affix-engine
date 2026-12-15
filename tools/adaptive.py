"""Bellman search over directed Exalts, allowing all usable spare slots.
One scenario per interpretation of whole-family floor exceptions.
"""
from collections import Counter, defaultdict
from fractions import Fraction as Q
from functools import lru_cache
from itertools import combinations

from craft_loop import OMENS

ORBS={0:'Exalted Orb',35:'Greater Exalted Orb',50:'Perfect Exalted Orb'}
LABEL={'P':'prefix','S':'suffix'}


def optimize(pool, rows, goals, needed, counts, grades, rule, after_regal=False):
    # Called after the strategy model checks side independence, exclusions,
    # all weights and the starting state. No assumed prefix/suffix coin flip.
    maximum=defaultdict(int)
    side_of={}
    for side,k,l,w in pool:
        maximum[k]=max(maximum[k],l)
        side_of[k]=side
    if not set(needed)<=side_of.keys():return
    effects={(s,k,l):(n,e) for s,k,l,n,e,_ in rows if k in needed}
    all_tiers=defaultdict(list)
    for (_,k,l),(n,e) in effects.items():all_tiers[k].append((l,n,e))
    options=[]
    for side in 'PS':
        for floor in grades:
            weights=Counter()
            hit=Counter()
            tiers=defaultdict(list)
            for s,k,l,w in pool:
                if s!=side:continue
                if l<floor and (maximum[k]>=floor or (rule=='highest' and l<maximum[k])):continue
                weights[k]+=w
                if k in needed and l>=goals[k]['level']:
                    hit[k]+=w
                    tiers[k].append((l,*effects[s,k,l]))
            if hit:options.append((side,ORBS[floor],weights,hit,tiers))

    plan={}
    @lru_cache(None)
    def solve(taken):
        missing=set(needed)-taken
        if not missing:return Q(1),{}
        used=counts+Counter(side_of[k] for k in taken)
        want=Counter(side_of[k] for k in missing)
        best=None
        for side,orb,weights,hit,tiers in options:
            if not want[side] or used[side]+want[side]>3:continue
            total=sum(w for k,w in weights.items() if k not in taken)
            if not total:continue
            other='P' if side=='S' else 'S'
            omen=OMENS[side] if used[other]<3 else None
            cost=Counter({orb:Q(1)})
            if omen:cost[omen]+=1
            win=Q(0)
            keep=[];retry=[];brick=0
            for k,w in weights.items():
                if k in taken:continue
                useful=k in missing
                if useful:
                    brick+=w-hit[k]
                    w=hit[k]
                elif used[side]+want[side]>=3:
                    brick+=w
                    continue
                if not w:continue
                child=taken|{k}
                success,expenses=solve(child)
                win+=w*success
                for m,n in expenses.items():cost[m]+=n*Q(w,total)
                edge=dict(family=k,weight=w,next=child)
                if useful:
                    hits=sorted(tiers[k])
                    edge.update(names=' / '.join(n for _,n,_ in hits),effect=hits[0][2],
                                levels_above_min=sum(goals[k]['level']<=l<hits[0][0] for l,_,_ in all_tiers[k]))
                    keep.append(edge)
                else:retry.append(edge)
            win/=total
            # Maximize finish chance. Among ties spend fewer directional
            # Omens, then Perfect, Greater and plain Exalts, in that order.
            score=(win,-sum(cost[m] for m in OMENS.values()),*(-cost[ORBS[f]] for f in (50,35,0)))
            if best is None or score>best:
                best=score
                chosen=cost
                plan[taken]=dict(side=LABEL[side],orb=orb,omen=omen,total=total,
                    keep=keep,retry=retry,brick=brick,stop=total-sum(x['weight'] for x in keep+retry),
                    finish=float(win),spend={m:float(v) for m,v in cost.items()},
                    repeat={m:float(v/win) for m,v in cost.items()} if win else {})
        return (best[0],chosen) if best else (Q(0),{})

    start=frozenset()
    p=None
    if not after_regal:
        p,_=solve(start)
        if not p:return
    # Only reachable states of the selected policy cross the API boundary.
    ids={};nodes=[]
    def emit(key):
        if key not in plan:return None
        if key in ids:return ids[key]
        ids[key]=len(nodes)
        node=plan[key]
        nodes.append(node)
        for edge in node['keep']+node['retry']:edge['next']=emit(edge['next'])
        return ids[key]
    root=emit(start)
    # A player may lock a different hit from the proposed first move.
    # Solve from that observed subset without charging for the opening again.
    roots=[]
    for n in range(1,len(needed)):
        for hit in combinations(needed,n):
            key=frozenset(hit)
            win,_=solve(key)
            if win:roots.append(dict(remaining=sorted(set(needed)-set(hit)),root=emit(key)))
    if root is None and not roots:return
    return dict(root=root,roots=roots,nodes=nodes,p=float(p) if p else None,rule=rule)
