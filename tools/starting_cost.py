"""Acquisition of the precise magic start on fresh normal copies of this base."""
from craft_loop import Q, ONE, bounds, combine, scale, envelope
from source_odds import Ledger, accepts


def opening(c, data, route):
    start=route.get('start_info',{})
    if (start.get('rarity')!='Magic' or start.get('anchor') or start.get('conversion')
            or route.get('gaps') or not route.get('ledger',{}).get('finish')):
        return
    slots={m['side']:m for m in start['targets']}
    if start.get('disposable'):slots[start['disposable']]=dict(filler=True)
    if not slots or not set(slots)<=set('PS'):return
    db=Ledger(c,dict(data,level=start['level']))
    blocked={f for m in route['source_mods'] for f in m['family'].split('/')}
    parts={}
    for s,m in slots.items():
        rows=[]
        for row in db.rows:
            if row[0]!=s:continue
            groups=set(row[1].split('/'))
            if not groups.isdisjoint(f for side,n in slots.items() if side!=s for f in n.get('family','').split('/') if f):
                # A first draw can change the second pool. Do not factor that pair.
                return
            ok=blocked.isdisjoint(groups) if m.get('filler') else accepts(m,row)
            rows.append((ok,row[5],db.beta.get(row[:3]),groups))
        if not any(x[0] for x in rows):return
        if m.get('filler') and len(slots)==2:
            other={f for a,family,*_ in db.rows if a!=s for f in family.split('/')}
            if any(not r[3].isdisjoint(other) for r in rows if r[0]):return
        model=combine([(ok,w) for ok,w,_,_ in rows],{True:ONE})
        alternative=None
        if all(w or beta for ok,w,beta,_ in rows):
            alternative=combine([(ok,w or beta) for ok,w,beta,_ in rows],{True:ONE})[0]
        parts[s]=(model,alternative)
    both=len(slots)==2
    first=envelope([p for p,_ in parts.values()]) if both else (Q(0),next(iter(parts.values()))[0][1])
    pair=scale(parts['P'][0],parts['S'][0]) if both else first
    result=dict(chance=bounds(pair),first=bounds(first),sides={s:bounds(p) for s,(p,_) in parts.items()})
    rates=[v for p,v in parts.values()]
    if all(v is not None for v in rates):
        p=sum(rates,Q(0))/2
        win=rates[0]*rates[1] if both else p
        assumptions=['50/50 first side']
        if any(a!=b for (a,b),_ in parts.values()):assumptions.append('CoE beta for unresolved weights')
        result['scenario']=dict(chance=bounds((win,win)),first=bounds((p,p)),
                                assumption=' + '.join(assumptions))
    return result


def from_normal(opening, report, scenario):
    """A failed first click spends no Augmentation. Rebuild the pair on each restart."""
    start=opening['scenario'] if scenario else opening
    pair,first=start['chance'],start['first']
    clean=report['finish']
    finish={k:pair[k]*clean[k] for k in ('lo','hi')}
    if not finish['hi']:return
    def reciprocal(p):
        return dict(lo=1/p['hi'],hi=1/p['lo'] if p['lo'] else None)
    starts=reciprocal(finish)
    repeat={'Orb of Transmutation':starts,**report['repeat']}
    spend={'Orb of Transmutation':dict(lo=1,hi=1)}
    if len(opening['sides'])==2:
        spend['Orb of Augmentation']=first
        # Conditional on the first desired side, only the opposite hit remains.
        # Under the fixed 50/50 scenario the ratio is exact.
        repeat['Orb of Augmentation']=(
            dict(lo=first['lo']/finish['hi'],hi=first['hi']/finish['lo'] if finish['lo'] else None)
            if scenario else reciprocal({k:first[k]*clean[k] for k in ('lo','hi')}))
    for name,v in report['spend'].items():
        spend[name]={k:v[k]*pair[k] for k in ('lo','hi')}
    return dict(finish=finish,starts=starts,spend=spend,repeat=repeat,first=first,chance=pair)
