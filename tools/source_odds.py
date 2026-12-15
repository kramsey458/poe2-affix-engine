"""Conditional probability ledger for a reconstructed tier order."""
from collections import Counter
from itertools import combinations
from craft_loop import Q,ONE,ZERO,UNKNOWN,combine,scale,bounds,estimate,load_pool,envelope
from base_pools import excludes

def accepts(mod,row):
    # Compare full tier identities. A family may contain different stats at the same level.
    if row[:2] != (mod['side'],mod['family']):
        return False
    return any(row[2:5]==(t['level'],t['name'],t['effect']) for t in mod.get('accepted',[mod]))


class Ledger:
    def __init__(self,c,data):
        self.rows=[x for x in load_pool(c,data['slot'],data['level']) if x[:4] not in excludes(data['base_id'])]
        slot=data['slot']
        if slot in ('Bows','Quivers'):
            self.beta={(s,f,l):w for s,f,l,w in c.execute(
                'select side,family,level,coe_beta from weight_audit where slot=? and poe2db_raw=1',(slot,))
                       if w and int(w)>1}
        else:
            from sensitivity import inputs
            self.beta=inputs(slot)
        self.locked=set()
        self.lines=[]
        self.costs=Counter()
        self.prob=ONE
        self.spending={}
        self.spare=Counter()
        self.protected=set()

    def hold(self,mod):
        if not mod.get('family'):self.spare[mod['side']]+=1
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
        """One named tier or a validated set on the same side and family. Per-value rolls stay unknown."""
        target=mod.get('family')
        if mod.get('filler') or self.spare[mod['side']]:
            # An unknown earlier filler can be any unrelated family on its side.
            # Bound the next chance over every legal identity, never a uniform draw.
            rows=[r for r in self.rows if r[0]==mod['side'] and self.locked.isdisjoint(r[1].split('/'))]
            filler=sorted({r[1] for r in rows if self.protected.isdisjoint(r[1].split('/'))})
            spare_count=self.spare[mod['side']]
            def fraction(held_tokens):
                return combine([((self.protected.isdisjoint(row[1].split('/')) if mod.get('filler') else accepts(mod,row)),row[5])
                                for row in rows if held_tokens.isdisjoint(row[1].split('/'))],{True:ONE})
            picks=[]
            for pick in combinations(filler,spare_count):
                tokens=set()
                valid=True
                for fam in pick:
                    parts=fam.split('/')
                    if not tokens.isdisjoint(parts):
                        valid=False
                        break
                    tokens.update(parts)
                if valid:
                    picks.append(fraction(tokens))
            chance=envelope(picks)
            why=('Any remaining unrelated family on the required side. ' if mod.get('filler') else 'Named target on the required side. ')
            if spare_count:why+='Includes the possible families used by earlier disposable rolls. '
            if not directed:why+='The side chance is unknown.'
            self.add(idx,costs,why,chance if directed else (Q(0),chance[1]),None if directed else chance)
        elif not target:
            self.add(idx,costs,'Unspecified family changes the remaining pool.')
        else:
            eligible=[];what_if=[]
            for s,f,l,n,e,w in self.rows:
                if s!=mod['side'] or self.locked.intersection(f.split('/')):continue
                hit=accepts(mod,(s,f,l,n,e))
                eligible.append((hit,w))
                what_if.append((hit,w or self.beta.get((s,f,l))))
            if not any(k for k,w in eligible):
                self.add(idx,costs,'No exact ordinary tier weight for this source.')
            else:
                chance=combine(eligible,{True:ONE})
                description=('Accepted tiers' if mod.get('minimum') else 'Named tier')+' in the remaining '+('prefix' if mod['side']=='P' else 'suffix')+' pool.'
                if not directed:description+=' The chance of selecting that side is unknown.'
                self.add(idx,costs,description,chance if directed else (Q(0),chance[1]),None if directed else chance)
                # Optional, visibly separate assumptions. Never replace the pinned ledger.
                if all(w for _,w in what_if) and (not directed or eligible!=what_if):
                    rate=combine(what_if,{True:ONE})[0]
                    assumptions=[]
                    if eligible!=what_if:assumptions.append('CoE beta weights for unresolved tiers')
                    if not directed:
                        rate/=2
                        assumptions.append('50/50 side split')
                    self.lines[-1]['scenario']=dict(p=float(rate),assumption=' + '.join(assumptions))
        self.hold(mod)

    def ring_window(self, target):
        # Historical 563-window ring study, not calibrated for this patch.
        # https://www.reddit.com/r/PathOfExile2/comments/1uslcts/
        # Each window has three choices. Condition on its number of ordinary
        # options, then draw those by weight without repeating a family.
        side=target['side']
        if self.spare[side] or target['pool']!='normal':return
        counts={'P':(1,37,198),'S':(4,41,282)}[side]  # 0, 1 or 2 ordinary options
        families=Counter()
        hit=0
        beta=False
        target_tokens=set(target['family'].split('/'))
        for r in self.rows:
            if r[0]!=side or not self.locked.isdisjoint(r[1].split('/')):continue
            w=r[5] or self.beta.get(r[:3])
            if not w:return
            beta=beta or not r[5]
            families[r[1]]+=w
            if accepts(target,r):hit+=w
        if not hit or len(families)<2:return
        total=sum(families.values())
        once=Q(hit,total)
        # A first draw in the correct family below the requested tier
        # blocks the second draw just like a hit in that family.
        twice=once+sum(Q(w,total)*Q(hit,total-w) for f,w in families.items() if target_tokens.isdisjoint(f.split('/')))
        prob=(counts[1]*once+counts[2]*twice)/sum(counts)
        self.lines[-1]['scenario']=dict(p=float(prob),no_echo=True,
            assumption=f'Historical mix of {sum(counts)} ring reveals on this side. Assumes ordinary options are weighted by remaining family and each family appears once. No Echoes.'+
                (' Includes CoE beta weights.' if beta else ''))

    def report(self,gaps):
        return dict(steps=self.lines,finish=None if gaps else bounds(self.prob),
                    costs=estimate(self.prob,self.spending) if not gaps and self.prob[0] else None)


def magic_pair(c,slot,level,base_id,mods):
    """Accept either order. First-side selection cancels out of the pair probability."""
    if len(mods)!=2 or {m['side'] for m in mods}!={'P','S'}:return
    eligible=[r for r in load_pool(c,slot,level) if r[:4] not in excludes(base_id)]
    parts={}
    for m in mods:
        if not any(accepts(m,r) for r in eligible):return
        parts[m['side']]=combine([(accepts(m,r),r[-1]) for r in eligible if r[0]==m['side']],{True:ONE})
    pair=scale(parts['P'],parts['S'])
    reach=(min(p[0] for p in parts.values()),max(p[1] for p in parts.values()))
    if pair==UNKNOWN:
        # Keep the usable step checks. Equal row counts are not hit probabilities.
        return dict(parts={s:bounds(v) for s,v in parts.items()},chance=bounds(pair),
                    reach=bounds(reach),costs=None)
    costs=estimate(pair,{'Orb of Transmutation':ONE,'Orb of Augmentation':reach})
    if costs:
        # The Augmentation is used only after a successful first roll.
        # Mean spend is between the two reciprocal conditional chances.
        costs['expected']['Orb of Augmentation']=estimate(reach,{})['attempts']
    return dict(parts={s:bounds(v) for s,v in parts.items()},chance=bounds(pair),reach=bounds(reach),costs=costs)
