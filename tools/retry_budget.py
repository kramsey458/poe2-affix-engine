"""Price a fixed sequence from an observed checkpoint. No profile or trial storage."""
from collections import Counter
from math import isfinite, sqrt
from craft_loop import estimate, Q

ECHO='Omen of Abyssal Echoes'
LIGHT='Omen of Light'
ANNUL='Orb of Annulment'


def probability(entry, observation):
    if observation is None:
        p=entry['chance']
        return p['lo'],p['hi'],'pool'
    if not isinstance(observation,dict) or entry['chance']==dict(lo=1,hi=1):
        raise ValueError('Choose a random step for an observation.')
    if observation=={'model':'alternative'} and entry.get('scenario'):
        return entry['scenario']['p'],entry['scenario']['p'],'scenario'
    if set(observation)=={'percent'}:
        x=observation['percent']
        if type(x) not in (int,float) or not 1e-8<=x<=100:
            raise ValueError('Enter a scenario rate above zero, from 0.00000001% to 100%.')
        return x/100,x/100,'scenario'
    if set(observation)!={'hits','tries'}:
        raise ValueError('Use a hit percentage or observed hits and attempts.')
    k,n=observation['hits'],observation['tries']
    if type(n)!=int or type(k)!=int or not 0<=k<=n or not 1<=n<=10**8:
        raise ValueError('Count every attempt, including misses. Hits must be between zero and total attempts.')
    # Two-sided Wilson score interval, 95% for this step, no joint coverage claim.
    p=k/n
    z=1.959963984540054
    center=p+z*z/(2*n)
    spread=z*sqrt((p*(1-p)+z*z/(4*n))/n)
    den=1+z*z/n
    return (0 if not k else (center-spread)/den,1 if k==n else (center+spread)/den,'observed')


def span(lo,hi):
    return dict(lo=lo,hi=hi)


def add_cost(amounts,name,low,high):
    a,b=amounts.get(name,(0,0))
    amounts[name]=a+low,None if b is None or high is None else b+high


def calculate(route, after, observations, rounds=1, echoes=False):
    """One attempt ends on the first miss except for bounded same-item Well repeats.
    A round includes all offered choices and, when enabled, the Echoes reroll.
    """
    ledger=route.get('ledger') or {}
    if (not ledger.get('finish') or route.get('gaps') or not ledger.get('steps')
            or any(not e.get('chance') or not e.get('materials') for e in ledger['steps'])):
        raise ValueError('Need a complete, priced sequence.')
    if type(after)!=int or after not in [-1,0]+[e['step'] for e in ledger['steps']]:
        raise ValueError('Confirm the last completed step.')
    if type(rounds)!=int or not 1<=rounds<=100 or type(echoes)!=bool:
        raise ValueError('Choose 1 to 100 Well rounds.')
    actions={a['step']:a for a in route.get('actions',[])}
    entries=[e for e in ledger['steps'] if e['step']>after]
    if not entries or not isinstance(observations,dict) or set(observations)-{str(e['step']) for e in entries}:
        raise ValueError('The inputs do not match the remaining steps.')
    # Never silently drop preparation or unpriced materials.
    if sum((Counter(e['materials']) for e in ledger['steps']),Counter())!=Counter(route['materials']):
        raise ValueError('This route has unpriced preparation steps.')
    steps=[]
    for e in entries:
        i=e['step']
        lo,hi,source=probability(e,observations.get(str(i)))
        well=actions.get(i,{}).get('kind')=='well'
        limit=rounds if well else 1
        costs=dict(e['materials'])
        if well and echoes:
            if source=='pool':raise ValueError('Enter a rate or sample that includes the extra reveal.')
            costs[ECHO]=1
        if not hi:raise ValueError('No success is possible in the supplied scenario.')
        # Summing survival probabilities is stable even for tiny hit rates.
        def count(p):return sum((1-p)**j for j in range(limit))
        few,many=count(hi),count(lo)
        success=span(min(1,lo*many),min(1,hi*few))
        payments={k:span(v*few,v*many) for k,v in costs.items()}
        if limit>1:
            # Do not annul after a hit or after abandoning the final miss.
            for k in (LIGHT,ANNUL):payments[k]=span(few-1,many-1)
        steps.append(dict(step=i,rate=span(lo,hi),source=source,well=well,success=success,charges=payments,
                          reference=e['chance'],disjoint=hi<e['chance']['lo'] or lo>e['chance']['hi']))
    if (rounds!=1 or echoes) and not any(x['well'] for x in steps):
        raise ValueError('No remaining retryable Well step.')
    spend={};repeat={}
    low=high=1.
    for x in steps:
        x['reach']=span(low,high)
        for k,v in x['charges'].items():add_cost(spend,k,low*v['lo'],high*v['hi'])
        low*=x['success']['lo'];high*=x['success']['hi']
    # A first hit on either side changes which side must be hit next.
    # Preserve the joint event when neither step is overridden.
    joint=after<ledger['steps'][0]['step'] and not observations and rounds==1
    if joint:
        low,high=ledger['finish']['lo'],ledger['finish']['hi']
    # Cancel common reach factors before bounding per-finish costs. For Well
    # rounds, lower success increases both the spending and replacement cost.
    lo=hi=1.
    for x in reversed(steps):
        lo*=x['success']['lo'];hi*=x['success']['hi']
        if joint and x is steps[0]:lo,hi=low,high
        if hi==0:raise ValueError('Success rate is too small to price.')
        for k,v in x['charges'].items():
            add_cost(repeat,k,v['lo']/hi,v['hi']/lo if lo else None)
    if not all(isfinite(v) for pair in repeat.values() for v in pair if v is not None):
        raise ValueError('Expected costs exceed the supported range.')
    tries=estimate((Q(str(low)),Q(str(high))),{})
    return dict(steps=steps,finish=span(low,high),starts=tries['attempts'],median=tries['median'],p90=tries['p90'],
                spend={m:span(*v) for m,v in spend.items()},repeat={m:span(*v) for m,v in repeat.items()})
