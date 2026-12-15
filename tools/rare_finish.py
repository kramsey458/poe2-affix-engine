"""Conditional finishes from a rare with the exact special-source lines already on it.

No special acquisition or survival probability is assigned to the precursor.
"""
from collections import Counter
from itertools import permutations

from source_odds import Ledger
from source_plan import NAME, direction, describe, url


def candidate(c, data, mods):
    if (not data['complete'] or data['rarity']!='rare' or data['flags']
            or any(len(m['tags'])>1 for m in mods)):
        return
    keep=[m for m in mods if m['tags']]
    rest=[m for m in mods if not m['tags']]
    if not keep or not rest or len(keep)>4:return
    if any(m['pool']!='normal' or m['level']>data['level'] for m in rest):return
    # A single special modifier alone would require a one-line rare.
    # Hold one ordinary target too, preferring its original highest tier.
    if len(keep)==1:
        anchor=max(rest,key=lambda m:m.get('original_level',m['level']))
        keep.append(anchor)
        rest.remove(anchor)
    if not rest:return
    counts=Counter(m['side'] for m in keep)
    def price(order):
        used=counts.copy()
        directed=0
        for m in order:
            s=m['side']
            directed+=used['S' if s=='P' else 'P']<3
            used[s]+=1
        return directed
    # Compare all clean orders without inventing an exchange rate.
    order=min(permutations(rest),key=price)
    cost=Counter()
    actions=[];steps=[]
    ledger=Ledger(c,data)
    for m in keep:ledger.hold(m)
    for m in order:
        side=m['side']
        omen=direction(side,'Exaltation') if counts['S' if side=='P' else 'P']<3 else None
        if omen:cost[omen]+=1
        counts[side]+=1
        cost['Exalted Orb']+=1
        after=f"{counts['P']} prefixes and {counts['S']} suffixes"
        steps.append(('Activate '+omen+' then use' if omen else 'The opposite side is full. Use')+
            ' an Exalted Orb for '+describe(m)+'. Check the '+NAME[side]+'. Stop on a miss.')
        actions.append(dict(step=len(steps),kind='exalt',targets=[m],after=after))
        ledger.roll(len(steps),cost,m,True)
    if data['separate']:
        steps.append('Check implicit and socket effects separately.')
        actions.append(dict(step=len(steps),kind='separate',targets=[],lines=data['separate']))
    start='Uncorrupted rare '+data['base']+' · item level '+str(data['level'])+'. Already has exactly '+ ' and '.join(
        ('['+', '.join(m['tags'])+'] ' if m['tags'] else '')+describe(m) for m in keep)
    return dict(title='Finish from an existing rare',grade='Held · conditional finish',anchor=True,
        start=start,start_info=dict(base=data['base'],level=data['level'],targets=keep,
                                   rarity='Rare',disposable=None,anchor=True),
        steps=steps,actions=actions,source_mods=mods,links=list(map(url,cost)),materials=dict(cost),
        shortfall={},gaps=[],ledger=ledger.report([]),result=' · '.join(map(describe,mods)),
        risk='Only from the stated rare, with every tag and no extra affixes. Verify the next orb is allowed on a spare. '
             'This skips acquiring the special lines. Order minimizes directional Omens on a clean finish. '
             'A miss may use a required slot or block a family.')
