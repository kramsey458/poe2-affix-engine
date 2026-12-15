"""Compare directed orders and one-spare salvage from a fixed rare state.

These are sensitivity calculations under explicit weights. No server-rate claim.
"""
from collections import Counter,defaultdict
from functools import lru_cache
from fractions import Fraction as Q
from itertools import permutations,product
from craft_loop import OMENS, trials

def compare(c,rows,slot,level,held,used,rarity,essence,goals,acquired,actions,after_regal=False,augment_side=None):
    if (rarity!='rare' and not essence and not after_regal) or not actions:return
    blocked=set(held)
    counts=Counter(used)
    if augment_side:
        aug_candidates=[k for k in goals if k not in held and goals[k]['side']==augment_side and (not essence or k!=essence['family'])]
        if actions and actions[0][0]=='Orb of Augmentation':
            actions=actions[1:]
        if not actions:return
        if len(aug_candidates)==1:
            k=aug_candidates[0]
            blocked.add(k)
            counts[augment_side]+=1
        elif not after_regal:
            return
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
    if slot not in ('Bows','Quivers'):
        from sensitivity import inputs
        beta=inputs(slot)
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
    source='PoE2DB pool model'
    if slot not in ('Bows','Quivers'):source+=' using unaudited raw weights for this class'
    base_source=source
    opening=None
    if not acquired and rarity=='magic' and len(held)==2 and {goals[k]['side'] for k in held}=={'P','S'}:
        rates={}
        for key in held:
            side=goals[key]['side']
            total=keep=0
            for s,k,l,n,e,w in rows:
                if s!=side:continue
                if w is None:
                    w=beta.get((s,k,l))
                    if not w:break
                    unknown.add(k)
                total+=int(w)
                if k==key and l>=goals[key]['level']:keep+=int(w)
            else:
                if keep:rates[side]=Q(keep,total)
        if len(rates)==2:
            opening=dict(prefix=float(rates['P']),suffix=float(rates['S']),pair=float(rates['P']*rates['S']))
    if unknown:source=base_source+' with Craft of Exile beta sensitivity inputs for '+', '.join(sorted(unknown))
    choices=[];nodes=[];families={}
    orbs={0:'Exalted Orb',35:'Greater Exalted Orb',50:'Perfect Exalted Orb'}
    available=[x for x in orbs if x<=level]
    maximum={f:max(l for _,k,l,w in pool if k==f) for f in {k for s,k,l,w in pool}}
    for fp,fs in (() if after_regal else product(available if 'P' in sides else [0],available if 'S' in sides else [0])):
        floors={'P':fp,'S':fs}
        orb=' / '.join(orbs[floors[s]]+' ('+labels[s]+')' for s in 'PS' if s in sides)
        classes={orbs[floors[s]] for s in sides}
        if len(classes)==1:orb=next(iter(classes))
        disputed={k for k in maximum if maximum[k]<floors[next(iter(by_side[k]))] and len({l for _,f,l,w in pool if k==f})>1}
        for interpretation in (('highest','all') if disputed else ('all',)):
            eligible=[(s,f,l,w) for s,f,l,w in pool if l>=floors[s] or
                      (maximum[f]<floors[s] and (interpretation=='all' or l==maximum[f]))]
            weights=Counter();hit=Counter()
            for s,f,l,w in eligible:
                weights[s,f]+=w
                if f in needed and l>=goals[f]['level']:hit[s,f]+=w
            if any(hit[goals[f]['side'],f]==0 for f in needed):continue
            graph={}
            for (side,key),weight in weights.items():
                if key not in families:
                    examples=[(l,e) for s,k,l,n,e,w in rows if k==key]
                    families[key]=min(examples)[1]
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
                idx=len(nodes)
                graph[order,taken,salvaged]=idx
                node=dict(side=labels[side],omen=OMENS[side] if occ[other]<3 else None,
                          total=den,keep=[],retry=[])
                nodes.append(node)
                for (s,f),w in weights.items():
                    if s!=side or f in taken:continue
                    if f in needed:
                        prob=Q(hit[s,f],den)
                        allowed=sorted((l,n,e) for s,k,l,n,e,w in rows if k==f and l>=goals[f]['level'] and (l>=floors[s] or maximum[f]<floors[s] and (interpretation=='all' or l==maximum[f])))
                        first.append(dict(family=f,name=' / '.join(n for l,n,e in allowed),effect=allowed[0][2],p=float(prob)))
                        follow=order[1:];flag=salvaged
                    elif not salvaged and occ[side]+order.count(side)<3:
                        prob=Q(w,den)
                        follow=order;flag=True
                    else:continue
                    child,spent,_=solve(follow,tuple(sorted((*taken,f))),flag)
                    edge=dict(family=f,weight=hit[s,f] if f in needed else w,
                              next=graph.get((follow,tuple(sorted((*taken,f))),flag)))
                    if f in needed:
                        edge.update(names=first[-1]['name'],effect=first[-1]['effect'],
                                    levels_above_min=len({l for s,k,l,n,e,w in rows if k==f and goals[f]['level']<=l<allowed[0][0]}))
                        node['keep'].append(edge)
                    else:
                        node['retry'].append(edge)
                    win+=prob*child
                    for mat,v in spent.items():cost[mat]+=prob*v
                node['finish']=float(win)
                node['stop']=den-sum(e['weight'] for e in node['keep']+node['retry'])
                return win,cost,first

            for order in sorted(set(permutations(sides))):
                for spare in (False,True):
                    if spare and not any(s in order and counts[s]+order.count(s)<3 for s in 'PS'):continue
                    p,cost,first=solve(order,(),not spare)
                    if not p:continue
                    cost=Counter(cost)
                    if essence:cost[essence['name']]=1
                    # Report unconditioned reach and per-click rates conditional on reaching
                    # each stage. Multiple useful hits merge only after the next pool is updated.
                    frontier={(order,(),not spare):Q(1)}
                    stages=[]
                    while frontier:
                        reach=sum(frontier.values())
                        hits=Q(0);saves=Q(0);moves=defaultdict(Q);next_states=defaultdict(Q)
                        for (seq,taken,spent_spare),mass in frontier.items():
                            side=seq[0];other='S' if side=='P' else 'P'
                            occ=counts.copy()
                            for key in taken:occ[next(iter(by_side[key]))]+=1
                            moves[orbs[floors[side]]+' · '+labels[side]+(' (use '+OMENS[side]+')' if occ[other]<3 else ' (opposite side full)')]+=mass
                            den=sum(w for (s,f),w in weights.items() if s==side and f not in taken)
                            if not den:continue
                            for (s,f),w in weights.items():
                                if s!=side or f in taken:continue
                                if f in needed:
                                    flow=mass*Q(hit[s,f],den)
                                    hits+=flow;seq2=seq[1:];flag=spent_spare
                                elif not spent_spare and occ[side]+seq.count(side)<3:
                                    flow=mass*Q(w,den)
                                    saves+=flow;seq2=seq;flag=True
                                else:continue
                                if seq2 and flow:next_states[seq2,tuple(sorted((*taken,f))),flag]+=flow
                        stages.append(dict(reach=float(reach),hit=float(hits/reach),retry=float(saves/reach),
                                           actions={k:float(v/reach) for k,v in moves.items()}))
                        frontier=next_states
                    choices.append(dict(root=graph[order,(),not spare],stages=stages,orb=orb,per_side={labels[s]:orbs[floors[s]] for s in sides},exalts=float(sum(cost[k] for k in classes)/p),order=[labels[s] for s in order],spare=spare,
                        exception=interpretation if disputed else None,p=float(p),tries=float(1/p),
                        median=trials(p,.5),p90=trials(p,.9),first=first,
                        spent={k:float(v/p) for k,v in cost.items()}))
    if not choices and not after_regal:return
    # Present every order. Comparing counts of different grades as one resource
    # would silently impose an exchange rate. Paired rolls are a separate scenario.
    selected=choices
    for x in selected:
        if x['spare']:continue
        for j,(a,b) in enumerate(zip(x['order'],x['order'][1:])):
            if a!=b:continue
            price=x['spent'].copy()
            earlier=x['stages'][j]['reach']*x['tries']
            later=x['stages'][j+1]['reach']*x['tries']
            # One orb and one directional Omen replace the two sequential clicks.
            # The second cost was charged only if the first drew a target.
            side='P' if a=='prefix' else 'S'
            price[x['per_side'][a]]-=later
            if any(OMENS[side] in k for k in x['stages'][j]['actions']):
                price[OMENS[side]]-=later
            price['Omen of Greater Exaltation']=earlier
            x['paired']=dict(at=j+1,spent=price)
            break
    links=['https://poe2db.tw/us/'+s for s in ('Greater_Exalted_Orb','Perfect_Exalted_Orb','Minimum_Modifier_Level','Omen_of_Greater_Exaltation')]
    losses=[];filtered=[]
    for k in needed:
        goal=goals[k]
        for f in available[1:]:
            lost=sorted(set(n for s,key,l,n,e,w in rows if key==k and goal['level']<=l<f))
            if lost and maximum.get(k,0)>=f:
                filtered.append(k)
                losses.append(orbs[f]+' filters out acceptable '+labels[goal['side']]+' tiers · '+', '.join(lost)+'.')
    from adaptive import optimize
    adaptive=[]
    disputed=any(maximum[k]<max(available) and l<maximum[k] for _,k,l,w in pool)
    for rule in (('highest','all') if disputed else ('all',)):
        policy=optimize(pool,rows,goals,needed,counts,available,rule,after_regal=after_regal)
        if policy:
            policy['static_best']=max((x['p'] for x in choices if x['exception'] in (None,rule)),default=None)
            adaptive.append(policy)
    if after_regal:families={k:e for s,k,l,n,e,w in rows if k not in blocked}
    result=dict(adaptive=adaptive,families=families,losses=losses,filtered=filtered,links=links,
                assumption=source,uses_beta=bool(unknown),owned=acquired,after_regal=after_regal,
                opening_essence=essence['name'] if essence else None)
    if not after_regal:result.update(opening=opening,nodes=nodes,choices=selected)
    return result
