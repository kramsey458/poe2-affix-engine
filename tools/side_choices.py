"""Compare two policies for the SAME sequence of remaining ordinary rare additions.

Structural comparison only. Enumerate useful sides, never assign likelihood to them.
No item or build names, no assumption that the player can obtain either Omen.
"""
from collections import Counter
from itertools import permutations

SIDES = ('P', 'S')
NAME = {'P': 'prefix', 'S': 'suffix'}
OMEN = {'P': 'Omen of Sinistral Exaltation', 'S': 'Omen of Dextral Exaltation'}


def compare(used, missing, stock, after=None):
    """After any fixed opening step, compare fixed vs reactive directional control."""
    needs = Counter(g['side'] for g in missing)
    if not all(needs[s] for s in SIDES):
        return None
    if any(used[s] + needs[s] > 3 for s in SIDES):
        return None

    def path(order, wait):
        slots = Counter(used)
        left = needs.copy()
        costs, actions = Counter(), []
        for s in order:
            other = 'S' if s == 'P' else 'P'
            directed = slots[other] < 3 and not (wait and left[other])
            costs['Exalted Orb'] += 1
            if directed:
                costs[OMEN[s]] += 1
            actions.append(dict(side=NAME[s], omen=OMEN[s] if directed else None,
                                why='choose' if directed else 'full' if slots[other] == 3 else 'either'))
            slots[s] += 1
            left[s] -= 1
        short = {m: n-stock.get(m.casefold(), 0) for m,n in costs.items()
                 if n > stock.get(m.casefold(), 0)} if stock else {}
        return dict(actions=actions, costs=dict(costs), shortfall=short,
                    omens=sum(costs[name] for name in OMEN.values()))

    # Capacity is 3+3, so at most twenty distinct clean side sequences.
    orders = sorted(set(permutations(needs.elements())))
    fixed = min((path(order,False) for order in orders),
                key=lambda row: (row['omens'], sum(row['shortfall'].values())))
    branches = [path(order,True) for order in orders]
    low, high = min(b['omens'] for b in branches), max(b['omens'] for b in branches)
    if not fixed['omens']:
        return None
    return dict(used={NAME[s]:used[s] for s in SIDES}, after=after,
                targets={NAME[s]:[g['effect'] for g in missing if g['side']==s] for s in SIDES},
                fixed=fixed, branches=branches, minimum=low, maximum=high,
                stock_checked=bool(stock), patch='1.0.0b', status='conditional',
                sources=['https://poe2db.tw/us/'+name.replace(' ','_')
                         for name in ('Exalted Orb', *OMEN.values())])
