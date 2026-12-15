"""Finite affix plan. Outcomes are grouped by family only after tier filtering.
Fractions describe the assumed pool model. Unknown weights and side choice yield bounds.
"""
from collections import Counter
from fractions import Fraction as Q
from functools import lru_cache
from math import ceil, log1p

SIDES={'P':'prefix','S':'suffix'}
OMENS={'P':'Omen of Sinistral Exaltation','S':'Omen of Dextral Exaltation'}
ZERO=(Q(0),Q(0))
ONE=(Q(1),Q(1))
UNKNOWN=(Q(0),Q(1))


def bounds(interval):
    return dict(lo=float(interval[0]),hi=float(interval[1]))


def combine(pool, values):
    """Expectation over arbitrary unknown nonnegative weights and fixed relative known weights."""
    total=sum(w for _,w in pool if w is not None)
    fixed=[(values.get(k,ZERO),w) for k,w in pool if w is not None]
    candidates=[values.get(k,ZERO) for k,w in pool if w is None]
    if total:
        candidates.append(tuple(sum((v[i]*w for v,w in fixed),Q(0))/total for i in (0,1)))
    return envelope(candidates)


def envelope(pairs):
    pairs=list(pairs)
    return (min(p[0] for p in pairs),max(p[1] for p in pairs)) if pairs else UNKNOWN


def scale(a,b):
    return a[0]*b[0],a[1]*b[1]


def trials(p,quantile):
    if not p:return None
    if p==1:return 1
    return ceil(log1p(-quantile)/log1p(-float(p)))


def estimate(chance, spending):
    low,high=chance
    if high==0:return None
    def ratio(pair):
        return dict(lo=float(pair[0]/high),hi=float(pair[1]/low) if low else None)
    return dict(attempts=ratio(ONE), median=[trials(v,.5) for v in (high,low)],
                p90=[trials(v,.9) for v in (high,low)],
                p95=[trials(v,.95) for v in (high,low)],
                expected={k:ratio(pair) for k,pair in spending.items()})


def load_pool(c,slot,level):
    # Only apply weights on a class with a matching snapshot audit.
    rows=c.execute("""SELECT g.side,g.family,g.level,g.name,g.effect,g.db_raw_untrusted,
        a.poe2db_raw FROM game_data g LEFT JOIN weight_audit a
        ON (a.slot,a.side,a.family,a.level)=(g.slot,g.side,g.family,g.level)
        WHERE g.pool='normal' AND g.slot=? AND g.level<=?""",(slot,level))
    result=[]
    for row in rows:
        side,family,ml,name,effect,raw,audited=row
        weight=int(raw) if raw and str(raw).isdigit() else None
        # Outside the two audited classes use the snapshot's raw positive weights
        # directly by row, never a family-level join that could multiply siblings.
        if not weight or weight<=1 or (slot in ('Bows','Quivers') and weight!=audited):weight=None
        result.append((side,family,ml,name,effect,weight))
    return result


def build(rows,slot,level,held,used,rarity,essence,goals,acquired,actions,
          capacity=None,thresholds=(),augment_side=None):
    """All hit orders for one specified plan. Stop on first miss and replace the start.
    Decisions depend on the actual state, never a selected item, skill or preset.
    """
    cap=capacity or {'P':3,'S':3}
    locked=set(held)
    initial=Counter(used)
    left=tuple(k for k in goals if k not in locked)
    nodes=[]
    def target(k):
        g=goals[k]
        return dict(family=k,side=SIDES[g['side']],tier=g['name'],rank=g.get('rank'),
                    effect=g['effect'],level=g['level'])
    def pool_for(side,blocked,missing):
        eligible=[];unknown=set()
        for s,f,ml,n,e,w in rows:
            if s!=side or any(k in blocked for k in f.split('/')):continue
            key=f if f in missing and ml>=goals[f]['level'] else None
            eligible.append((key,w))
            if w is None:unknown.add(f)
        return eligible,sorted(unknown)
    def position(counts):
        return {SIDES[s]:counts[s] for s in cap}
    def step_cost(action):
        material,direction=action
        if material=='Orb of Augmentation':
            return ['Orb of Augmentation']
        return [material]+([OMENS[direction]] if direction else [])
    start=[target(k) for k in held if k in goals]
    setup=None
    setup_prob=None
    if not acquired and rarity=='magic' and len(start)==2 and len({g['side'] for g in start})==2:
        pair=ONE
        parts=[]
        for k in held:
            pool,unknown=pool_for(goals[k]['side'],(),(k,))
            hit=combine(pool,{k:ONE})
            pair=scale(pair,hit)
            parts.append(dict(target=target(k),chance=bounds(hit),unknown=unknown))
        setup=dict(parts=parts,chance=bounds(pair),attempts=estimate(pair,{}))
        setup_prob=pair
    elif not acquired and rarity=='magic' and len(start)==1:
        only_k=next(k for k in held if k in goals)
        pool,unknown=pool_for(goals[only_k]['side'],(),(only_k,))
        hit=combine(pool,{only_k:ONE})
        transmute=(Q(0),hit[1])
        setup=dict(single=True,parts=[dict(target=target(only_k),chance=bounds(hit),unknown=unknown)],
                   chance=bounds(transmute),given_side=bounds(hit),attempts=estimate(transmute,{}))
        setup_prob=transmute
    opening=None
    deferred_essence=bool(augment_side and essence)
    if essence:
        k=essence['family']
        left=tuple(x for x in left if x!=k)
        if deferred_essence:
            opening=dict(name=essence['name'],target=target(k),effect=essence['effect'],
                         after=position(initial+Counter([augment_side,essence['side']])),
                         after_augment=True)
        else:
            locked.add(k)
            initial[essence['side']]+=1
            opening=dict(name=essence['name'],target=target(k),effect=essence['effect'],after=position(initial))
    if len(left)!=len(actions):raise ValueError('Action order does not cover the requested modifiers.')
    @lru_cache(None)
    def visit(missing):
        if not missing:return None,ONE,{}
        index=len(left)-len(missing)
        taken=set(left)-set(missing)
        ess_applied=deferred_essence and index>0
        occupied=locked|taken|({essence['family']} if ess_applied else set())
        counts=initial+Counter(goals[k]['side'] for k in taken)+(Counter({essence['side']:1}) if ess_applied else Counter())
        material,direction=actions[index]
        sides=[s for s in cap if counts[s]<cap[s] and direction in (s,None)]
        if not sides:raise ValueError('No open slot for the planned addition.')
        node=dict(id=len(nodes),step=index+1,action=material,materials=step_cost(actions[index]),
                  before=position(counts),remaining=[target(k) for k in missing],sides=[])
        nodes.append(node)
        suffix_costs=set(m for a in actions[index+1:] for m in step_cost(a))
        if deferred_essence and index==0:
            suffix_costs.add(essence['name'])
        allcost={m:[] for m in suffix_costs}
        chances=[];hits=[];bricks=[];spares=[]
        for s in sides:
            eligible,unknown=pool_for(s,occupied,missing)
            wanted=[k for k in missing if goals[k]['side']==s]
            after=counts.copy();after[s]+=1
            choices=[];future={};downstream={}
            for k in wanted:
                child,prob,cost=visit(tuple(x for x in missing if x!=k))
                if deferred_essence and index==0:
                    cost=dict(cost)
                    cost[essence['name']]=tuple(x+1 for x in cost.get(essence['name'],ZERO))
                future[k]=prob
                downstream[k]=cost
                choices.append(dict(**target(k),chance=bounds(combine(eligible,{k:ONE})),next=child))
            hits.append(combine(eligible,dict.fromkeys(wanted,ONE)))
            chances.append(combine(eligible,future))
            for m in suffix_costs:
                allcost[m].append(combine(eligible,{k:v.get(m,ZERO) for k,v in downstream.items()}))
            extra_need=1 if (deferred_essence and index==0 and essence['side']==s) else 0
            spare=cap[s]-counts[s]-len(wanted)-extra_need
            blocked_if_rolled=set(missing)|({essence['family']} if deferred_essence and index==0 else set())
            # An unrelated family can use a spare. A weak roll of a needed
            # family blocks the target even when there is still space.
            outcomes=[]
            for side,f,ml,n,e,w in rows:
                groups=set(f.split('/'))
                if side!=s or groups & occupied:continue
                if f in wanted and ml>=goals[f]['level']:outcome='hit'
                elif groups.intersection(blocked_if_rolled) or spare<=0:outcome='brick'
                else:outcome='spare'
                outcomes.append((outcome,w))
            bricks.append(combine(outcomes,{'brick':ONE}))
            spares.append(combine(outcomes,{'spare':ONE}))
            node['sides'].append(dict(side=SIDES[s],after=position(after),targets=choices,spare=spare,
                    brick=bounds(bricks[-1]),replan=bounds(spares[-1]),
                    hit=bounds(hits[-1]),pool=len(eligible),unknown=unknown,
                    known_weight=sum(w or 0 for _,w in eligible),hit_weight=sum(w or 0 for k,w in eligible if k)))
        node['hit']=bounds(envelope(hits))
        node['brick']=bounds(envelope(bricks))
        node['replan']=bounds(envelope(spares))
        chance=envelope(chances)
        node['finish']=bounds(chance)
        costs={m:envelope(v) for m,v in allcost.items()}
        for m in node['materials']:
            costs[m]=tuple(x+1 for x in costs.get(m,ZERO))
        bill=Counter(m for a in actions[index:] for m in step_cost(a))
        if deferred_essence and index==0:
            bill[essence['name']]+=1
        node['bill']=dict(bill)
        node['spend']={m:bounds(v) for m,v in costs.items()}
        if not thresholds and chance[1]:
            restart=estimate(chance,costs)
            for m,v in restart['expected'].items():
                v['lo']=max(v['lo'],bill[m])
            node['restart']=restart
        return node['id'],chance,costs

    root,prob,costs=visit(left)
    if essence and not deferred_essence:costs[essence['name']]=ONE
    # A threshold inside a tier or an unaudited distribution cannot be promoted to a roll probability.
    restricted=bool(thresholds)
    report=dict(slot=slot,ilvl=level,patch='1.0.0b',capacity=cap,acquired=acquired,start=start,
                opening=opening,root=root,nodes=nodes,setup=setup if not restricted else None,
                tier_only=restricted,finish=bounds(prob),restarts=estimate(prob,costs) if not restricted and not acquired else None)
    if report['restarts']:
        # Every successful run pays the entire fixed no-miss bill at least once.
        bill=Counter(m for a in actions for m in step_cost(a))
        if essence:bill[essence['name']]+=1
        for m,cost_range in report['restarts']['expected'].items():
            cost_range['lo']=max(cost_range['lo'],bill[m])
    if setup and setup_prob and not restricted and not any(part['unknown'] for part in setup['parts']):
        report['from_normal']=dict(chance=bounds(scale(setup_prob,prob)),cost=estimate(scale(setup_prob,prob),{}))
    # Counterfactuals start at this same rare state, with exactly this opening.
    # They require side control whenever the wrong side still has room. Each
    # policy is recomputed from its own occupied families and remaining slots.
    if left and (rarity=='rare' or (essence and not augment_side)) and not restricted:
        families={}
        for side,f,*_ in rows:
            families.setdefault(f,set()).add(side)
        if all(len(sides)==1 and '/' not in k for k,sides in families.items()):
            @lru_cache(None)
            def policy(side,wanted,extra,allow_spare):
                if not wanted:return ONE
                room=cap[side]-initial[side]-len(extra)
                if room<len(wanted):return ZERO
                blocked=locked|set(extra)
                future={}
                eligible=[]
                for s,f,ml,n,e,w in rows:
                    if s!=side or f in blocked:continue
                    good=f in wanted and ml>=goals[f]['level']
                    # An unrelated roll is tolerable only when the side has room.
                    follow=good or (allow_spare and f not in wanted and room>len(wanted))
                    eligible.append((f if follow else None,w))
                    if follow and f not in future:
                        future[f]=policy(side,tuple(x for x in wanted if x!=f),
                                         tuple(sorted((*extra,f))),allow_spare)
                return combine(eligible,future)
            def strategy(req,extra):
                ans=ONE
                for side in cap:
                    keys=tuple(x for x in req if goals[x]['side']==side)
                    ans=scale(ans,policy(side,keys,(),extra))
                return bounds(ans)
            report['compare']=[dict(goal=target(k),finish=strategy(tuple(x for x in left if x!=k),False))
                               for k in left]
            report['controlled']=strategy(left,False)
            if any(0<sum(goals[k]['side']==s for k in left)<cap[s]-initial[s] for s in cap):
                report['use_spares']=strategy(left,True)
    return report
