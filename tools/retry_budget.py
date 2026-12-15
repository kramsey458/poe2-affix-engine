"""Price a fixed sequence from an observed checkpoint. No profile or trial storage."""
from collections import Counter
from math import expm1, isfinite, log1p, sqrt
import random
from craft_loop import estimate, Q, trials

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


QUANTILE_MIN_P = 0.005
QUANTILE_MAX_ATTEMPTS_PER_SIM = 2000
BUDGET_MAX_ATTEMPTS_PER_SIM = 500
MAX_TOTAL_ATTEMPTS = 200_000


def _mc_quantiles_and_budget(steps, rounds, echoes, budget=None, n_sims=4000, seed=42):
    """Seeded Monte Carlo evaluation of branch-dependent spend quantiles (p50, p90, p95)
    and optional finite-budget success/abandonment metrics.
    Uses point probabilities when lo==hi; returns None if any step has an unresolved interval.
    All rollouts enforce strict per-simulation and aggregate iteration caps so low probabilities
    or uncapped currencies can never hang.
    """
    if not steps or any(abs(s['rate']['hi'] - s['rate']['lo']) > 1e-12 for s in steps):
        return None
    if any(s['rate']['hi'] <= 0 for s in steps):
        return None

    joint_p = 1.0
    step_specs = []
    attempt_spend = Counter()
    reach = 1.0
    for s in steps:
        p = s['rate']['hi']
        lim = rounds if s['well'] else 1
        few = sum((1.0 - p) ** j for j in range(lim))
        base_costs = {k: v for k, v in s['charges'].items() if k not in (LIGHT, ANNUL)}
        unit_costs = {k: max(1, round(v['hi'] / few)) for k, v in base_costs.items()} if few > 0 else {}
        step_specs.append((p, lim, tuple(unit_costs.items())))
        for k, v in s['charges'].items():
            attempt_spend[k] += reach * v['hi']
        reach *= s['success']['hi']
        joint_p *= s['success']['hi']

    if joint_p <= 0:
        return None

    rng = random.Random(seed)
    rand = rng.random
    currencies = sorted({m for s in steps for m in s['charges']})
    all_route_currencies = set(currencies)
    step0_currencies = {k for k, _ in step_specs[0][2]}

    def pct(vals, q):
        if not vals:
            return None
        s = sorted(vals)
        idx = min(len(s) - 1, max(0, int(q * (len(s) - 1) + 0.999999)))
        return s[idx]

    out = {'seed': seed, 'simulations': n_sims}
    if joint_p >= QUANTILE_MIN_P:
        per_cur = {k: [] for k in currencies}
        attempts_list = []
        total_q_attempts = 0
        capped_q_sims = 0
        for _ in range(n_sims):
            if total_q_attempts >= MAX_TOTAL_ATTEMPTS:
                break
            total = {k: 0 for k in currencies}
            tries = 0
            finished = False
            for _try in range(QUANTILE_MAX_ATTEMPTS_PER_SIM):
                tries += 1
                total_q_attempts += 1
                attempt_ok = True
                for p, lim, unit_items in step_specs:
                    hit = False
                    for r in range(lim):
                        for k, amt in unit_items:
                            total[k] += amt
                        if rand() < p:
                            hit = True
                            break
                        if r + 1 < lim:
                            total[LIGHT] += 1
                            total[ANNUL] += 1
                    if not hit:
                        attempt_ok = False
                        break
                if attempt_ok:
                    finished = True
                    break
            if not finished:
                capped_q_sims += 1
            attempts_list.append(tries)
            for k in currencies:
                per_cur[k].append(total[k])
        out['simulations'] = len(attempts_list)
        out['attempts_quantiles'] = {
            'p50': pct(attempts_list, 0.50),
            'p90': pct(attempts_list, 0.90),
            'p95': pct(attempts_list, 0.95),
        }
        out['spend_quantiles'] = {
            k: {'p50': pct(per_cur[k], 0.50), 'p90': pct(per_cur[k], 0.90), 'p95': pct(per_cur[k], 0.95)}
            for k in currencies
        }
        if capped_q_sims:
            out['quantiles_capped_sims'] = capped_q_sims
            out['quantiles_note'] = (
                f'{capped_q_sims} of {len(attempts_list)} rollouts reached the '
                f'{QUANTILE_MAX_ATTEMPTS_PER_SIM}-attempt per-simulation cap.'
            )
    else:
        out['attempts_quantiles'] = {
            'p50': trials(joint_p, 0.50),
            'p90': trials(joint_p, 0.90),
            'p95': trials(joint_p, 0.95),
        }
        out['attempts_quantiles_method'] = 'exact_geometric'
        out['spend_quantiles_note'] = (
            f'Monte Carlo spend quantiles omitted because joint finish probability ({joint_p:.6g}) '
            'is below 0.5%; attempts quantiles are exact closed-form geometric quantiles.'
        )

    if budget:
        clean_budget = {}
        for k, v in budget.items():
            if type(v) is not int or v < 0:
                raise ValueError('Budget quantities must be non-negative integers.')
            clean_budget[k] = v

        all_budget_keys = sorted(all_route_currencies | set(clean_budget))
        route_budgeted = bool(set(clean_budget) & all_route_currencies)
        step0_budgeted = bool(set(clean_budget) & step0_currencies)

        if not route_budgeted:
            out['budget'] = {
                'limits': clean_budget,
                'wins': n_sims,
                'simulations': n_sims,
                'success_prob_within_budget': 1.0,
                'abandon_prob': 0.0,
                'expected_spend_before_abandon': {
                    k: (attempt_spend[k] / joint_p if k in attempt_spend else 0.0)
                    for k in all_budget_keys
                },
                'budget_unconstrained': True,
                'note': 'None of the budgeted currencies are consumed by the remaining steps; budget does not limit attempts.',
            }
            return out

        # Single non-Well step with fixed per-attempt spend: use exact geometric formula when budget allows many attempts.
        if len(step_specs) == 1 and step_specs[0][1] == 1 and step0_budgeted:
            unit0 = dict(step_specs[0][2])
            max_affordable = min(
                clean_budget[k] // amt
                for k, amt in unit0.items()
                if k in clean_budget and amt > 0
            )
            if max_affordable == 0 or max_affordable > BUDGET_MAX_ATTEMPTS_PER_SIM:
                if max_affordable == 0:
                    p_win = 0.0
                    e_attempts = 0.0
                elif joint_p >= 1.0:
                    p_win = 1.0
                    e_attempts = 1.0
                else:
                    p_win = min(1.0, max(0.0, -expm1(max_affordable * log1p(-joint_p))))
                    e_attempts = p_win / joint_p
                out['budget'] = {
                    'limits': clean_budget,
                    'wins': round(p_win * n_sims),
                    'simulations': n_sims,
                    'method': 'exact_geometric',
                    'success_prob_within_budget': p_win,
                    'abandon_prob': 1.0 - p_win,
                    'expected_spend_before_abandon': {
                        k: unit0.get(k, 0) * e_attempts for k in all_budget_keys
                    },
                }
                return out

        wins = 0
        spend_sums = {k: 0 for k in all_budget_keys}
        actual_b_sims = 0
        total_b_attempts = 0
        capped_b_sims = 0
        light_budgeted = LIGHT in clean_budget
        annul_budgeted = ANNUL in clean_budget
        for _ in range(n_sims):
            if total_b_attempts >= MAX_TOTAL_ATTEMPTS:
                break
            actual_b_sims += 1
            rem = dict(clean_budget)
            finished = False
            exhausted = False
            for _attempt in range(BUDGET_MAX_ATTEMPTS_PER_SIM):
                total_b_attempts += 1
                can_continue = True
                attempt_ok = True
                for p, lim, unit_items in step_specs:
                    hit = False
                    for r in range(lim):
                        for k, amt in unit_items:
                            if k in rem and rem[k] < amt:
                                can_continue = False
                                attempt_ok = False
                                break
                        if not can_continue:
                            break
                        for k, amt in unit_items:
                            if k in rem:
                                rem[k] -= amt
                            spend_sums[k] += amt
                        if rand() < p:
                            hit = True
                            break
                        if r + 1 < lim:
                            if (light_budgeted and rem[LIGHT] < 1) or (annul_budgeted and rem[ANNUL] < 1):
                                can_continue = False
                                attempt_ok = False
                                break
                            if light_budgeted:
                                rem[LIGHT] -= 1
                            if annul_budgeted:
                                rem[ANNUL] -= 1
                            spend_sums[LIGHT] += 1
                            spend_sums[ANNUL] += 1
                    if not can_continue or not hit:
                        attempt_ok = False
                        break
                if attempt_ok:
                    finished = True
                    break
                if not can_continue:
                    exhausted = True
                    break
            if finished:
                wins += 1
            elif not exhausted:
                capped_b_sims += 1

        denom = max(1, actual_b_sims)
        budget_out = {
            'limits': clean_budget,
            'wins': wins,
            'simulations': actual_b_sims,
            'success_prob_within_budget': wins / denom,
            'abandon_prob': 1.0 - wins / denom,
            'expected_spend_before_abandon': {k: spend_sums[k] / denom for k in all_budget_keys},
        }
        if not step0_budgeted or capped_b_sims:
            budget_out['capped_sims'] = capped_b_sims
            budget_out['max_attempts_per_sim'] = BUDGET_MAX_ATTEMPTS_PER_SIM
            reasons = []
            if not step0_budgeted:
                reasons.append('step 0 consumes no budgeted currency')
            if capped_b_sims:
                reasons.append(
                    f'{capped_b_sims} of {actual_b_sims} rollouts hit the {BUDGET_MAX_ATTEMPTS_PER_SIM}-attempt cap'
                )
            budget_out['note'] = 'Budget simulation was bounded (' + '; '.join(reasons) + ').'
        out['budget'] = budget_out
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
