"""Remaining clicks on a reconstructed route. A check confirms a state, never a protective game mechanic."""
from collections import Counter
from base_pools import excludes
from craft_loop import Q, ONE, ZERO, bounds, combine, envelope, estimate, load_pool, scale
from source_odds import accepts


def remaining(entries):
    """Condition on all earlier hits, including when their chance was unknown.
    On a repeated fixed path step i is paid 1 / P(i..end) times per win.
    This cancels common reach factors before interval bounds are applied.
    """
    bill=Counter()
    mean={}
    spend={}
    finish=ONE
    for e in reversed(entries):
        p=e['chance']
        rate=(Q(str(p['lo'])),Q(str(p['hi'])))
        finish=scale(rate,finish)
        spend={m:scale(rate,val) for m,val in spend.items()}
        for m,n in e['materials'].items():
            bill[m]+=n
            spend[m]=tuple(v+n for v in spend.get(m,ZERO))
            if not finish[1]:continue
            lo,hi=mean.get(m,(0,0))
            mean[m]=(lo+n/finish[1],hi+n/finish[0] if hi is not None and finish[0] else None)
    repeat=estimate(finish,{})
    if repeat:
        repeat['expected']={m:dict(lo=float(lo),hi=float(hi) if hi is not None else None)
                            for m,(lo,hi) in mean.items()}
    return dict(finish=bounds(finish),bill=dict(bill),restart=repeat,
                spend={k:bounds(v) for k,v in spend.items()})


def risk(rows,held,counts,active,action):
    """Separate loss of the add-only path from mere changes of order.
    The disposable side of a replacement must stay unique until exchange.
    """
    target=action['targets'][0]
    reserved=action.get('reserved')
    needed=Counter(m['side'] for m in active)
    blocked=set().union(*(set(m['family'].split('/')) for m in active))
    rates=[]
    for side in 'PS':
        if counts[side]>=3 or (action['kind']=='exalt' and side!=target['side']):continue
        if side==reserved:
            rates.append(ONE)
            continue
        pool=[]
        for s,f,l,n,e,w in rows:
            groups=set(f.split('/'))
            if s!=side or groups & held:continue
            match=any(m['pool']=='normal' and m.get('tags') in ([],['fractured'])
                      and accepts(m,(s,f,l,n,e)) for m in active)
            # A different useful hit may change order. Do not count it as a brick.
            fails=not match and (bool(groups & blocked) or counts[s]+needed[s]>=3)
            pool.append((fails,w))
        rates.append(combine(pool,{True:ONE}))
    return bounds(envelope(rates))


def attach(c,result):
    # Utility instructions include their own start and use zero-based steps.
    # Only allow a lock after an actual paid action on a complete route.
    if result.get('utility'):
        for r in result['routes']:
            ledger=r.get('ledger')
            if r.get('source_mods') or not ledger or not ledger.get('finish'):continue
            entries=ledger['steps']
            if sum((Counter(e['materials']) for e in entries),Counter())!=Counter(r['materials']):continue
            r['checkpoints']=[dict(step=e['step'],utility=True,**remaining(entries[i+1:]))
                              for i,e in enumerate(entries)]
    data=result.get('reconstruction')
    if not data:return
    rows=None
    from starting_cost import opening
    for r in result['routes']:
        setup=opening(c,data,r)
        if setup:r['opening']=setup
        pair=r.get('magic_pair')
        if pair and pair.get('parts') and not r.get('gaps') and r.get('flex'):
            # The second hit depends on which side landed first. For an
            # unobserved opening, keep both marginal bounds AND the joint event.
            r['trial_ledger']=dict(finish=pair['chance'],steps=[
                dict(step=1,chance=pair['reach'],materials={'Orb of Transmutation':1}),
                dict(step=2,chance=pair['reach'],materials={'Orb of Augmentation':1})])
            r['after_first']={first:remaining([dict(chance=pair['parts'][other],
                materials={'Orb of Augmentation':1})]) for first,other in [('P','S'),('S','P')]}
        ledger=r.get('ledger')
        start=r.get('start_info')
        # A matching converted start needs one bench fee. Record that fee
        # separately so locking the starting item also removes it from retries.
        priced=r.get('trial_ledger') or ledger
        if start and start.get('conversion') and priced and priced.get('finish'):
            priced['steps'].insert(0,dict(step=0,chance=dict(lo=1,hi=1),
                materials={'Verisium':start['conversion']['verisium']},
                basis='One conversion per matching base. Finding its starting modifiers is excluded.'))
            priced['costs']=None
        if not (r.get('flex') or r.get('corruption') or r.get('upgrade_batch')) or not start or not ledger or not ledger.get('finish') or r.get('gaps'):continue
        entries=ledger['steps']
        if not entries or any(not e.get('chance') or not e.get('materials') for e in entries):continue
        if sum((Counter(e['materials']) for e in entries),Counter())!=Counter(r['materials']):continue
        if start.get('conversion'):entries=entries[1:]
        actions={a['step']:a for a in r['actions']}
        if any(e['step'] not in actions for e in entries):continue
        # Only actual successful currency steps are checkpoints. Optional
        # retries, reminders and separate socket checks do not advance odds.
        r['checkpoints']=[dict(step=0,**remaining(entries))]
        for i,e in enumerate(entries):
            r['checkpoints'].append(dict(step=e['step'],**remaining(entries[i+1:])))
        for i,pt in enumerate(r['checkpoints']):
            # Stop pricing at the first completely unknown draw. Its setup
            # remains useful even when the final reveal cannot be priced.
            for j,e in enumerate(entries[i:],i):
                if e['chance']!=dict(lo=0,hi=1):continue
                if j>i:
                    before=remaining(entries[i:j])
                    pt['until']=dict(step=e['step'],kind=actions[e['step']]['kind'],
                                     chance=before['finish'],restart=before['restart'])
                break
        if data['rarity']!='rare' or not start.get('targets'):continue
        if any(m.get('filler') for m in start['targets']):continue
        if rows is None:
            excluded=excludes(data['base_id'])
            rows=[v for v in load_pool(c,data['slot'],data['level']) if v[:4] not in excluded]
        held=set()
        counts=Counter()
        def keep(m):
            counts[m['side']]+=1
            if m.get('family'):held.update(m['family'].split('/'))
        for m in start['targets']:keep(m)
        if start.get('disposable'):counts[start['disposable']]+=1
        for i,e in enumerate(entries):
            a=actions[e['step']]
            kind=a['kind']
            if any(m.get('filler') for m in a['targets']):break
            if kind in ('regal','reserved_regal','exalt'):
                active=[m for other in entries[i:] for later in [actions[other['step']]]
                        if later['kind'] in ('regal','reserved_regal','exalt','well')
                        for m in later['targets']]
                if all(m.get('family') for m in active):
                    e['brick']=risk(rows,held,counts,active,a)
            if kind=='exchange':counts[a['reserved']]-=1
            if kind in ('regal','reserved_regal','exalt','exchange','essence','well'):
                for m in a['targets']:keep(m)
