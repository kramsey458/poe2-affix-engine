"""Price a fixed sequence from an observed checkpoint. No profile or trial storage."""
from collections import Counter
from math import isfinite, sqrt
import random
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


def _mc_quantiles_and_budget(steps, rounds, echoes, budget=None, n_sims=4000, seed=42):
    """Seeded Monte Carlo evaluation of branch-dependent spend quantiles (p50, p90, p95)
    and optional finite-budget success/abandonment metrics.
    Uses point probabilities when lo==hi; returns None if any step has an unresolved interval.
    """
    if not steps or any(abs(s['rate']['hi'] - s['rate']['lo']) > 1e-12 for s in steps):
        return None
    if any(s['rate']['hi'] <= 0 for s in steps):
        return None
    # Guard against astronomically tiny probabilities that would stall unbounded finish rollouts.
    joint_p = 1.0
    for s in steps:
        joint_p *= s['success']['hi']
    rng = random.Random(seed)
    currencies = sorted({m for s in steps for m in s['charges']})

    def one_attempt():
        spent = Counter()
        for s in steps:
            p = s['rate']['hi']
            lim = rounds if s['well'] else 1
            base_costs = {k: v for k, v in s['charges'].items() if k not in (LIGHT, ANNUL)}
            # Recover per-click cost from charges / expected_clicks
            few = sum((1.0 - p) ** j for j in range(lim))
            unit_costs = {k: max(1, round(v['hi'] / few)) for k, v in base_costs.items()} if few > 0 else {}
            hit = False
            for r in range(lim):
                for k, amt in unit_costs.items():
                    spent[k] += amt
                if rng.random() < p:
                    hit = True
                    break
                if r + 1 < lim:
                    spent[LIGHT] += 1
                    spent[ANNUL] += 1
            if not hit:
                return False, spent
        return True, spent

    def pct(vals, q):
        if not vals:
            return None
        s = sorted(vals)
        idx = min(len(s) - 1, max(0, int(q * (len(s) - 1) + 0.999999)))
        return s[idx]

    out = {'seed': seed, 'simulations': n_sims}
    if joint_p >= 1e-4:
        per_cur = {k: [] for k in currencies}
        attempts_list = []
        for _ in range(n_sims):
            total = Counter()
            tries = 0
            while True:
                tries += 1
                ok, spent = one_attempt()
                total.update(spent)
                if ok:
                    break
            attempts_list.append(tries)
            for k in currencies:
                per_cur[k].append(total[k])
        out['attempts_quantiles'] = {
            'p50': pct(attempts_list, 0.50),
            'p90': pct(attempts_list, 0.90),
            'p95': pct(attempts_list, 0.95),
        }
        out['spend_quantiles'] = {
            k: {'p50': pct(per_cur[k], 0.50), 'p90': pct(per_cur[k], 0.90), 'p95': pct(per_cur[k], 0.95)}
            for k in currencies
        }

    if budget:
        clean_budget = {}
        for k, v in budget.items():
            if type(v) is not int or v < 0:
                raise ValueError('Budget quantities must be non-negative integers.')
            clean_budget[k] = v
        wins = 0
        spend_sums = Counter()
        for _ in range(n_sims):
            rem = Counter(clean_budget)
            spent_total = Counter()
            finished = False
            while True:
                # Check if we can even start step 0
                can_continue = True
                attempt_ok = True
                for s in steps:
                    p = s['rate']['hi']
                    lim = rounds if s['well'] else 1
                    few = sum((1.0 - p) ** j for j in range(lim))
                    base_costs = {k: v for k, v in s['charges'].items() if k not in (LIGHT, ANNUL)}
                    unit_costs = {k: max(1, round(v['hi'] / few)) for k, v in base_costs.items()} if few > 0 else {}
                    hit = False
                    for r in range(lim):
                        if any(k in clean_budget and rem[k] < amt for k, amt in unit_costs.items()):
                            can_continue = False
                            attempt_ok = False
                            break
                        for k, amt in unit_costs.items():
                            if k in clean_budget:
                                rem[k] -= amt
                            spent_total[k] += amt
                        if rng.random() < p:
                            hit = True
                            break
                        if r + 1 < lim:
                            if ((LIGHT in clean_budget and rem[LIGHT] < 1) or
                                    (ANNUL in clean_budget and rem[ANNUL] < 1)):
                                can_continue = False
                                attempt_ok = False
                                break
                            if LIGHT in clean_budget:
                                rem[LIGHT] -= 1
                            if ANNUL in clean_budget:
                                rem[ANNUL] -= 1
                            spent_total[LIGHT] += 1
                            spent_total[ANNUL] += 1
                    if not can_continue or not hit:
                        attempt_ok = False
                        break
                if attempt_ok:
                    finished = True
                    break
                if not can_continue:
                    break
            if finished:
                wins += 1
            spend_sums.update(spent_total)
        out['budget'] = {
            'limits': clean_budget,
            'success_prob_within_budget': wins / n_sims,
            'abandon_prob': 1.0 - wins / n_sims,
            'expected_spend_before_abandon': {k: spend_sums[k] / n_sims for k in sorted(set(currencies) | set(clean_budget))},
        }
    return out


def calculate(route, after, observations, rounds=1, echoes=False, budget=None):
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
            if observations.get(str(i))=={'model':'alternative'} and e['scenario'].get('no_echo'):
                raise ValueError('The historical ring scenario excludes Echoes. Enter a rate that includes the reroll.')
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
    result=dict(steps=steps,finish=span(low,high),starts=tries['attempts'],median=tries['median'],p90=tries['p90'],p95=tries['p95'],
                spend={m:span(*v) for m,v in spend.items()},repeat={m:span(*v) for m,v in repeat.items()})
    mc=_mc_quantiles_and_budget(steps,rounds,echoes,budget=budget)
    if mc:
        result['monte_carlo']=mc
    return result
