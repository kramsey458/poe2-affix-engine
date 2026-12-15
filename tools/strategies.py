"""Compare directed orders and one-spare salvage from a fixed rare state.

These are sensitivity calculations under explicit weights. No server-rate claim.
"""
from collections import Counter,defaultdict
from functools import lru_cache
from fractions import Fraction as Q
from itertools import permutations,product
from craft_loop import OMENS, trials

def compare(c,rows,slot,level,held,used,rarity,essence,goals,acquired,actions):
    if (rarity!='rare' and not essence) or not actions:return
    blocked=set(held)
    counts=Counter(used)
    if essence:
        blocked.add(essence['family'])
        counts[essence['side']]+=1
    needed=tuple(sorted(set(goals)-blocked))
    if not needed:return
    by_side=defaultdict(set)
    for s,f,*rest in rows:by_side[f].add(s)
    if any(len(ss)!=1 or '/' in k for k,ss in by_side.items()):return
    labels={'P':'prefix','S':'suffix'}
    sides=''.join(goals[k]['side'] for k in needed)
    beta={(s,k,l):v for s,k,l,v in c.execute(
        "SELECT side,family,level,coe_beta FROM weight_audit WHERE slot=? AND poe2db_raw=1",(slot,)) if v and int(v)>1}
    unknown=set()
    pool=[]
    for s,k,l,n,e,w in rows:
        if k in blocked or s not in sides:continue
        if w is None:
            w=beta.get((s,k,l))
            if not w:return
            unknown.add(k)
        pool.append((s,k,l,int(w)))
    if not pool:return
    source='PoE2DB weights'
    if unknown:source+=' with Craft of Exile beta sensitivity inputs for '+', '.join(sorted(unknown))
    choices=[]
    orbs={0:'Exalted Orb',35:'Greater Exalted Orb',50:'Perfect Exalted Orb'}
    available=[x for x in orbs if x<=level]
    for fp,fs in product(available if 'P' in sides else [0],available if 'S' in sides else [0]):
        floors={'P':fp,'S':fs}
        orb=' / '.join(orbs[floors[s]]+' ('+labels[s]+')' for s in 'PS' if s in sides)
        classes={orbs[floors[s]] for s in sides}
        if len(classes)==1:orb=next(iter(classes))
        maximum={f:max(l for _,k,l,w in pool if k==f) for f in {k for s,k,l,w in pool}}
        disputed={k for k in maximum if maximum[k]<floors[next(iter(by_side[k]))] and len({l for _,f,l,w in pool if k==f})>1}
        for interpretation in (('highest','all') if disputed else ('all',)):
            eligible=[(s,f,l,w) for s,f,l,w in pool if l>=floors[s] or
                      (maximum[f]<floors[s] and (interpretation=='all' or l==maximum[f]))]
            weights=Counter();hit=Counter()
            for s,f,l,w in eligible:
                weights[s,f]+=w
                if f in needed and l>=goals[f]['level']:hit[s,f]+=w
            if any(hit[goals[f]['side'],f]==0 for f in needed):continue
            @lru_cache(None)
            def solve(order,taken,salvaged):
                if not order:return Q(1),{},[]
                occ=counts.copy()
                for key in taken:occ[next(iter(by_side[key]))]+=1
                side=order[0];other='P' if side=='S' else 'S'
                den=sum(w for (s,f),w in weights.items() if s==side and f not in taken)
                if not den:return Q(0),{},[]
                cost=Counter({orbs[floors[side]]:Q(1)})
                if occ[other]<3:cost[OMENS[side]]=Q(1)
                win=Q(0);first=[]
                for (s,f),w in weights.items():
                    if s!=side or f in taken:continue
                    if f in needed:
                        prob=Q(hit[s,f],den)
                        first.append(dict(name=goals[f]['name'],effect=goals[f]['effect'],p=float(prob)))
                        follow=order[1:];flag=salvaged
                    elif not salvaged and occ[side]+order.count(side)<3:
                        prob=Q(w,den)
                        follow=order;flag=True
                    else:continue
                    child,spent,_=solve(follow,tuple(sorted((*taken,f))),flag)
                    win+=prob*child
                    for mat,v in spent.items():cost[mat]+=prob*v
                return win,cost,first

            for order in sorted(set(permutations(sides))):
                for spare in (False,True):
                    if spare and not any(s in order and counts[s]+order.count(s)<3 for s in 'PS'):continue
                    p,cost,first=solve(order,(),not spare)
                    if not p:continue
                    cost=Counter(cost)
                    if essence:cost[essence['name']]=1
                    choices.append(dict(orb=orb,per_side={labels[s]:orbs[floors[s]] for s in sides},exalts=float(sum(cost[k] for k in classes)/p),order=[labels[s] for s in order],spare=spare,
                        exception=interpretation if disputed else None,p=float(p),tries=float(1/p),
                        median=trials(p,.5),p90=trials(p,.9),first=first,
                        spent={k:float(v/p) for k,v in cost.items()}))
    if not choices:return
    # Compress permutations by identical constraints. Compare the fewest Exalts per
    # finish and least directional Omens separately. No currency conversion.
    def omens(x):return sum(v for k,v in x['spent'].items() if k.startswith('Omen'))
    groups=defaultdict(list)
    for x in choices:groups[x['orb'],x['spare'],x['exception']].append(x)
    selected=[]
    for group in groups.values():
        winner=min(group,key=lambda x:(x['exalts'],omens(x)))
        limited=min(group,key=lambda x:(omens(x),x['exalts']))
        selected.append(winner)
        if winner!=limited:selected.append(limited)
    links=['https://poe2db.tw/us/'+s for s in ('Greater_Exalted_Orb','Perfect_Exalted_Orb','Minimum_Modifier_Level')]
    losses=[]
    for k in needed:
        goal=goals[k]
        for f in available[1:]:
            lost=sorted(set(n for s,key,l,n,e,w in rows if key==k and goal['level']<=l<f))
            if lost and maximum.get(k,0)>=f:
                losses.append(orbs[f]+' filters out acceptable '+labels[goal['side']]+' tiers · '+', '.join(lost)+'.')
    return dict(losses=losses,links=links,assumption=source,uses_beta=bool(unknown),choices=selected,owned=acquired)
