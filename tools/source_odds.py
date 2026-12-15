"""Conditional probability ledger for a reconstructed tier order."""
from collections import Counter
from craft_loop import Q,ONE,ZERO,UNKNOWN,combine,scale,bounds,estimate,load_pool
from base_pools import excludes

class Ledger:
    def __init__(self,c,data):
        self.rows=[x for x in load_pool(c,data['slot'],data['level']) if x[:4] not in excludes(data['base_id'])]
        self.locked=set()
        self.lines=[]
        self.costs=Counter()
        self.prob=ONE
        self.spending={}
        self.spare=False

    def hold(self,mod):
        if not mod.get('family'):self.spare=True
        else:self.locked.update(mod['family'].split('/'))

    def add(self,idx,amounts,why,p=UNKNOWN,side=None):
        materials=amounts-self.costs
        self.costs=amounts.copy()
        for name,n in materials.items():
            prev=self.spending.get(name,ZERO)
            self.spending[name]=tuple(prev[i]+n*self.prob[i] for i in range(2))
        self.prob=scale(self.prob,p)
        self.lines.append(dict(step=idx,materials=dict(materials),basis=why,chance=bounds(p),
                               cumulative=bounds(self.prob),given_side=bounds(side) if side else None))

    def roll(self,idx,costs,mod,directed):
        """One named tier, excluding stronger alternatives. Per-value rolls stay unknown."""
        target=mod.get('family')
        if not target or self.spare:
            self.add(idx,costs,'Unspecified disposable family changes the remaining pool.')
        else:
            eligible=[]
            for s,f,l,n,e,w in self.rows:
                if s!=mod['side'] or self.locked.intersection(f.split('/')):continue
                hit=(f,l,n,e)==(target,mod['level'],mod['name'],mod['effect'])
                eligible.append((hit,w))
            if not any(k for k,w in eligible):
                self.add(idx,costs,'No exact ordinary tier weight for this source.')
            else:
                chance=combine(eligible,{True:ONE})
                description='Named tier in the remaining '+('prefix' if mod['side']=='P' else 'suffix')+' pool.'
                if not directed:description+=' The chance of selecting that side is unknown.'
                self.add(idx,costs,description,chance if directed else (Q(0),chance[1]),None if directed else chance)
        self.hold(mod)

    def report(self,gaps):
        return dict(steps=self.lines,finish=None if gaps else bounds(self.prob),
                    costs=estimate(self.prob,self.spending) if not gaps and self.prob[0] else None)


def magic_pair(c,slot,level,base_id,mods):
    """Accept either order. First-side selection cancels out of the pair probability."""
    if len(mods)!=2 or {m['side'] for m in mods}!={'P','S'}:return
    eligible=[r for r in load_pool(c,slot,level) if r[:4] not in excludes(base_id)]
    parts={}
    for m in mods:
        target=tuple(m[k] for k in ('side','family','level','name','effect'))
        if not any(r[:5]==target for r in eligible):return
        parts[m['side']]=combine([(r[:5]==target,r[-1]) for r in eligible if r[0]==m['side']],{True:ONE})
    pair=scale(parts['P'],parts['S'])
    reach=(min(p[0] for p in parts.values()),max(p[1] for p in parts.values()))
    if pair==UNKNOWN:
        # No defensible point odds. An equal-row calculation is a separate sensitivity check.
        sample={}
        for m in mods:
            pool=[r for r in eligible if r[0]==m['side']]
            if any(r[-1] is not None for r in pool):return
            target=tuple(m[k] for k in ('side','family','level','name','effect'))
            sample[m['side']]=Q(sum(r[:5]==target for r in pool),len(pool))
        return dict(uniform=True,parts={s:bounds((v,v)) for s,v in sample.items()},
                    chance=None,rows={s:int(1/v) for s,v in sample.items()},
                    example=float(sample['P']*sample['S']))
    costs=estimate(pair,{'Orb of Transmutation':ONE,'Orb of Augmentation':reach})
    if costs:
        # The Augmentation is used only after a successful first roll.
        # Mean spend is between the two reciprocal conditional chances.
        costs['expected']['Orb of Augmentation']=estimate(reach,{})['attempts']
    return dict(parts={s:bounds(v) for s,v in parts.items()},chance=bounds(pair),reach=bounds(reach),costs=costs)
