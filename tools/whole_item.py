"""Plan complete ordinary equipment goals. Build profiles supply data, never action rules."""
from collections import Counter,defaultdict
from itertools import permutations,product
from pathlib import Path
import json,re
import base_pools as pools
from item_reader import equipment_slot,inspect
from affix_fit import fit
from starts import ROOT
from floor_audit import mark_class
from side_choices import compare as compare_sides

SIDE={'P':'prefix','S':'suffix'}
DB='https://poe2db.tw/us/'
def url(s):return DB+s.replace(' ','_')

def catalogue(c):
    by_slot={}
    for r in c.execute("""SELECT slot,side,family,level,name,effect FROM game_data
            WHERE pool='normal' AND effect!='' ORDER BY slot,side,family,level"""):
        if not mark_class(r['slot']) and pools.slots().get(r['slot'],{}).get('kind') not in ('shield','focus','foci'):continue
        d=by_slot.setdefault(r['slot'],dict(slot=r['slot'],bases=[],families={}))
        f=d['families'].setdefault(r['family'],dict(family=r['family'],side=r['side'],tiers=[]))
        f['tiers'].append({k:r[k] for k in ('level','name','effect')})
    audit=pools.equipment()
    for b in c.execute("""SELECT b.*,a.db_drop_level,a.db_implicit,a.status,a.db_req_level FROM base_records b
            LEFT JOIN base_audit a USING(base_id) ORDER BY name"""):
        slot=equipment_slot(b)
        check=audit.get(b['base_id'],{})
        if slot not in by_slot or b['status'] not in (None,'ordinary') or check.get('status') in ('special','disabled','hidden'): continue
        drop=b['db_drop_level'] or check.get('drop_level')
        req=check.get('req') or json.loads(b['requirements'] or '{}')
        base_level=b['db_req_level'] if b['status']=='ordinary' else req.get('level') or check.get('level')
        w=json.loads(b['weapon'] or '{}')
        low,high,aps=w.get('PhysicalMin'),w.get('PhysicalMax'),w.get('AttackRateBase')
        native=dict(physical_min=low,physical_max=high,aps=aps,crit=w.get('CritChanceBase'),
                    pdps=(low+high)*aps/2 if None not in (low,high,aps) else None)
        by_slot[slot]['bases'].append(dict(id=b['base_id'],name=b['name'],native=native,drop=int(drop) if drop else None,
              base_level=int(float(base_level)) if base_level else None,
              defences=check.get('defences') or {},
              attributes={k:int(req[k]) for k in ('str','dex','int') if req.get(k)},
              implicit=b['db_implicit'] or b['implicit'] or '',verified=(b['status'] or check.get('status'))=='ordinary'))
    listed={b['id'] for x in by_slot.values() for b in x['bases']}
    for key,b in audit.items():
        if key in listed or b['slot'] not in by_slot or b['status']!='ordinary':continue
        by_slot[b['slot']]['bases'].append(dict(id=key,name=b['name'],native={},drop=b.get('drop_level'),
            base_level=b.get('level'),defences=b.get('defences',{}),attributes={},implicit=' / '.join(b['implicit_text']),verified=True))
    presets=[]
    for label,slot,name,ilvl,goals in json.loads((ROOT/'data/target-profiles.json').read_text(encoding='utf-8-sig')):
        base=next((x for x in by_slot[slot]['bases'] if x['name']==name),None)
        if base:presets.append(dict(label=label,slot=slot,base=base['id'],ilvl=ilvl,
            goals=[dict(family=k,level=v,optional=False) for k,v in goals.items()]))
    for x in by_slot.values():
        # Family plus level cannot identify distinct alternatives at the same level.
        x['families']=[f for f in x['families'].values()
                       if f['family']!='BeltFlaskRecoveryRate' and len({t['level'] for t in f['tiers']})==len(f['tiers'])]
        for f in x['families']:
            for i,t in enumerate(reversed(f['tiers']),1): t['rank']=i
    return dict(slots=[x for x in by_slot.values() if any(b['verified'] for b in x['bases'])],presets=presets)

def validate_stock(d):
    if not isinstance(d,dict) or len(d)>80 or any(not isinstance(k,str) or len(k)>100 or type(v)!=int or v<0 or v>10**8 for k,v in d.items()):
        raise ValueError('Use whole, non-negative material counts.')
    return {k.strip().casefold():v for k,v in d.items()}

def choices(c,payload):
    cat=catalogue(c)
    slot=next((x for x in cat['slots'] if x['slot']==payload.get('slot')),None)
    if not slot:raise ValueError('Select an ordinary equipment class.')
    base=next((x for x in slot['bases'] if x['id']==payload.get('base')),None)
    if not base:raise ValueError('Select an exact base in this equipment class.')
    ilvl=payload.get('ilvl')
    if type(ilvl)!=int or not 1<=ilvl<=100: raise ValueError('Use an actual item level from 1 to 100.')
    gs=payload.get('goals')
    if not isinstance(gs,list) or not 1<=len(gs)<=6:raise ValueError('Choose up to six target families.')
    targets={}
    for g in gs:
        if not isinstance(g,dict) or type(g.get('level'))!=int or type(g.get('optional',False))!=bool:raise ValueError('Check target tiers.')
        f=next((r for r in slot['families'] if r['family']==g.get('family')),None)
        if f is None or f['family'] in targets:raise ValueError('Choose distinct, supported affix families.')
        tier=next((t for t in f['tiers'] if t['level']==g['level']),None)
        if not tier:raise ValueError('Select a tier listed for this class.')
        if (f['side'],f['family'],tier['level'],tier['name']) in pools.excludes(base['id']):
            raise ValueError('This base excludes '+tier['name']+'. Choose another base or tier.')
        targets[f['family']]=dict(tier,side=f['side'],optional=g.get('optional',False))
    return base,ilvl,slot,targets

def limits(goals,level,held,used):
    missing={k:g for k,g in goals.items() if k not in held or held[k]<g['level']}
    for k,g in missing.items():
        if k in held:return f"{k} is already present below the minimum. An addition cannot overwrite it. Keep the partial item or restart on a spare."
        if g['level']>level:return f"{g['name']} needs ordinary item level {g['level']} or above. Current item level is {level}."
    for side,label in SIDE.items():
        n=sum(g['side']==side for g in missing.values())
        if used[side]+n>3:return f"Need {n} more {label} slots with only {3-used[side]} open. Use a different start or relax a target."
    return ''

def desc(g):
    return f"{g['name']} · {g['effect']} ({SIDE[g['side']]}, level {g['level']})"

def starts_for(goals):
    for k,v in goals.items():
        yield {k:v['level']}

def essence_map(c,slot,level,goals):
    # Compare actual tier effects. Matching a raw family or threshold alone is insufficient.
    rows=c.execute("""SELECT DISTINCT name,family,side,effect,level FROM game_data WHERE slot=? AND pool='essence'
           AND name LIKE '%Essence%' AND name NOT LIKE '%Infinite%' AND level<=? ORDER BY level DESC""",(slot['slot'],level))
    grouped=defaultdict(list)
    for r in rows:grouped[r['name']].append(dict(r))
    out={}
    for name,rs in grouped.items():
        if len(rs)!=1:continue
        r=rs[0]
        k=r['family']
        if k not in goals or goals[k]['side']!=r['side']:continue
        tiers=next(f['tiers'] for f in slot['families'] if f['family']==k)
        match=next((t for t in tiers if goals[k]['level']<=t['level']<=level and t['effect'].casefold()==r['effect'].casefold()),None)
        if match:out.setdefault(k,dict(r,equivalent=match))
    return out

def complete(base,level,goals,held,used,rarity,essence,stock,acquired):
    missing=[k for k in goals if k not in held]
    if essence and essence['family'] not in missing:return
    actions=[]
    order=[]
    steps=[];cost=Counter();risk=[];links=[];randoms=0
    p=used.copy()
    def position():return f"{p['P']}P / {p['S']}S"
    if acquired:
        start=f"Your {rarity} {base['name']} · item level {level} · {position()}. Keep all existing lines."
    elif len(held)==1 and next(iter(held)) in goals:
        only_k=next(iter(held))
        start=f"Magic {base['name']} · item level {level} with {desc(goals[only_k])}."
    else:
        start=f"Magic {base['name']} · item level {level}. Find these tiers or higher together: "+' + '.join(desc(goals[k]) for k in held)
    augment_side=None
    aug_targets=[]
    if rarity=='magic' and sum(used.values())==1:
        open_side='S' if used['P']==1 else 'P'
        aug_targets=[k for k in missing if goals[k]['side']==open_side and (not essence or k!=essence['family'])]
        if aug_targets:
            augment_side=open_side
            actions.append(('Orb of Augmentation',open_side))
            order.append(f'Orb of Augmentation ({SIDE[open_side]})')
            cost['Orb of Augmentation']+=1;links.append(url('Orb of Augmentation'));randoms+=1
            p[open_side]+=1
            steps.append(f"Use an Orb of Augmentation. A magic item holds at most 1 prefix and 1 suffix, so it rolls the open {SIDE[open_side]} with no Omen needed. Keep a hit on {' / '.join(goals[k]['effect'] for k in aug_targets)}; otherwise stop and try another 1-mod magic base.")
            risk.append('Augmenting before upgrading protects your Essence or Regal Orb. Stop on a miss before moving to rare.')
    if essence:
        family=essence['family']
        p[essence['side']]+=1
        steps.append(f"Apply {essence['name']} directly. The item becomes rare at {position()} with {essence['effect']}. Keep the original lines.")
        cost[essence['name']]+=1
        links.append(url(essence['name']))
        missing.remove(family)
        risk.append('The Essence fixes a tier, not its exact roll. Reserve the crafted slot for this step.')
    # Side schedules are equivalent within each side. Enumerate orders to avoid wasting omens when a side fills.
    extra=0
    sides_list=[goals[k]['side'] for k in missing]
    if augment_side:
        sides_list.remove(augment_side)
    sides=tuple(sides_list)
    regal=rarity=='magic' and not essence and bool(sides)
    post_aug=[k for k in missing if not (len(aug_targets)==1 and k==aug_targets[0])]
    if regal:
        actions.append(('Regal Orb',None))
        order.append('Regal Orb (either side)')
        cost['Regal Orb']+=1;links.append(url('Regal Orb'))
        steps.append('Use a Regal Orb. It adds one random line and makes the item rare. A clean hit is any of these remaining targets at its minimum tier or better: '+' / '.join(goals[k]['effect'] for k in post_aug)+'.')
        risk.append('The Regal result is random. Continue only if each missing family is still available with room on its side.')
        randoms+=1
    # Compare the two policies at the same rare state, before the first Exalt.
    after_aug_missing=[goals[k] for k in missing if not (augment_side and k==aug_targets[0])]
    comparison = None if regal else compare_sides(p, after_aug_missing, stock,
                                                  essence['name'] if essence else None)
    fills_all = bool(sides) and all(p[s]+sides.count(s)==3 for s in SIDE)
    if fills_all:
        # Along a clean branch, each side has exactly as many slots as outstanding goals.
        # Induction: accepting a hit decreases need and capacity on that side together.
        extra=len(sides)-int(regal)
        if extra:
            actions.extend([('Exalted Orb',None)]*extra)
            cost['Exalted Orb']+=extra;links.append(url('Exalted Orb'));randoms+=extra
            order.append(f"{extra} × Exalted Orb (either side)")
            steps.append(f"Reserve the directional Omens. Every open slot is needed. After each target hit, either side that can still roll has a target left. Use up to {extra} plain Exalted Orb(s), one at a time. Cross off each new minimum tier or better from the remaining list.")
            steps.append("Stop at 3P / 3S or immediately on a miss. One unwanted affix leaves too few slots for the full target. Replan before any more additions.")
            risk.append("This saves side-control currency on the clean path. It does not establish better odds. The argument fails as soon as a side has spare capacity beyond its remaining goals.")
    elif regal:
        # The first random result can be on either side. Give an adaptive rule rather than a fictitious fixed side.
        extra=len(sides)-1
        if extra:
            order.append(f"{extra} × Exalted Orb (recheck the side after each hit)")
            steps.append(f"After a target hit, use up to {extra} Exalted Orb(s), one at a time. Recheck after each. Once only one side is needed, check the optional Omens under Before you spend.")
            actions.extend([('Exalted Orb',None)]*extra)
            cost['Exalted Orb']+=extra;links.append(url('Exalted Orb'));randoms+=extra
    elif sides:
        def schedule(order):
            counts=p.copy();ops=[]
            for s in order:
                other='S' if s=='P' else 'P'
                direction=('Sinistral' if s=='P' else 'Dextral') if counts[other]<3 else None
                ops.append((s,direction));counts[s]+=1
            return ops
        ops=min((schedule(order) for order in sorted(set(permutations(sides)))),key=lambda x:sum(bool(o) for s,o in x))
        left=Counter(sides)
        for s,direction in ops:
            opener='Use an Exalted Orb'
            if direction:
                omen=f'Omen of {direction} Exaltation'
                opener=f'Activate {omen}, then use an Exalted Orb'
                cost[omen]+=1;links.append(url(omen))
            else:opener+=' alone because the opposite side is full'
            actions.append(('Exalted Orb',s if direction else None))
            order.append((omen+' + ' if direction else '')+'Exalted Orb for a '+SIDE[s])
            p[s]+=1;left[s]-=1
            wanted=[goals[k]['effect'] for k in post_aug if goals[k]['side']==s]
            steps.append(f"{opener}. At {position()} check the new {SIDE[s]} for "+' or '.join(wanted)+(' (any still missing)' if len(wanted)>1 else '')+'.')
            randoms+=1;cost['Exalted Orb']+=1;links.append(url('Exalted Orb'))
    if missing:
        risk.append('Family and tier remain random. A lower tier of a needed family blocks further additions of it. Paste any miss to check for recovery before committing more materials.')
    if regal and extra and not fills_all:
        risk.append('Optional side control while both sides are open costs one Omen of Sinistral Exaltation for a prefix or Dextral Exaltation for a suffix per attempt. These optional omens are outside the listed cost.')
    if not steps:
        steps=['Stop here. Your existing item meets these tier targets.' if acquired else 'Once you find this magic item, the required modifiers are already present. You can stop here.']
    if augment_side:
        if essence:
            title=f"Augment + {essence['name']}"
            if sides:
                title+=' · roll '+', '.join(goals[k]['name'] for k in post_aug)
        elif regal:
            title='Augment + Regal route'
        else:
            title='Augment to 2-mod magic'
    else:
        title=essence['name'] if essence else ('Natural Regal route' if rarity=='magic' and missing else 'Continue from your item')
        if not cost and not acquired:title='Find the magic base'
        if missing and essence:
            title+=' · roll '+', '.join(goals[k]['name'] for k in missing)
    guaranteed=len(goals)-len(missing)
    result=f"{guaranteed} of {len(goals)} target families accounted for before random additions. "
    result+=('Still need '+', '.join(desc(goals[k]) for k in missing)+'. Costs assume every random addition lands a needed tier.' if missing else 'All requested tiers accounted for in this model. Stop at the target.')
    outline=dict(base=base['name'],ilvl=level,rarity=rarity,owned=acquired,order=order,augment_side=augment_side,
        starting_targets=[goals[k] for k in held if k in goals],
        opening_target=dict(essence.get('equivalent') or essence,side=essence['side']) if essence else None,
        start=[goals[k]['effect'] for k in held if k in goals],
        added=essence['effect'] if essence else None,
        via=essence['name'] if essence else None,
        random=[goals[k]['effect'] for k in missing])
    loop_input=dict(held=dict(held),used=dict(used),rarity=rarity,essence=dict(essence) if essence else None,
                    goals=goals,acquired=acquired,actions=actions,augment_side=augment_side)
    return dict(_loop_input=loop_input,side_choices=comparison,outline=outline,title=title,start=start,steps=steps,materials=dict(cost),shortfall={n:v-stock.get(n.casefold(),0) for n,v in cost.items() if v>stock.get(n.casefold(),0)} if stock else {},
        result=result,risk=' '.join(risk) or 'No spend needed.',links=list(dict.fromkeys(links)),randoms=randoms)

def plan(c,payload):
    base,level,slot,all_goals=choices(c,payload)
    stock=validate_stock(payload.get('stock',{}))
    text=payload.get('current','')
    if not isinstance(text,str):raise ValueError('Paste one item as text.')
    warnings=[];current=None;actual=[]
    if base['drop'] and base['drop']>level:raise ValueError(f"Ordinary {base['name']} starts at item level {base['drop']}. Change the base or level.")
    if not base['verified'] or re.search(r'Modifiers? allowed',base['implicit'],re.I):
        return dict(summary='Base comparison only',routes=[],warnings=['This base has an unconfirmed ordinary drop gate or nonstandard affix limits. Use an audited alternative before planning a craft.'])
    crafted=False
    owned=payload.get('owned')
    if owned is not None:
        if text.strip() or not isinstance(owned,dict) or set(owned)!={'rarity','families'}:
            raise ValueError('Choose either locked modifiers or a pasted item.')
        rarity=owned['rarity']
        keys=owned['families']
        if (rarity not in ('magic','rare') or not isinstance(keys,list) or not keys
                or any(not isinstance(k,str) or k not in all_goals for k in keys)
                or len(set(keys))!=len(keys)):
            raise ValueError('Lock distinct target modifiers that your item already has.')
        held={k:all_goals[k]['level'] for k in keys}
        used=Counter(all_goals[k]['side'] for k in keys)
        if max(used.values())>(1 if rarity=='magic' else 3):
            raise ValueError('Magic items can have one prefix and one suffix. Check rarity and occupied slots.')
        if any(n>level for n in held.values()):
            raise ValueError('A locked tier exceeds this item level. Paste the item in Continue for special sources.')
        if any(g.get('roll_min') and g['family'] in held for g in payload['goals']):
            raise ValueError('Use Continue with the actual item to check exact values on locked modifiers.')
        current=(rarity,held,used)
        actual=[desc(all_goals[k]) for k in held]
        warnings.append('Starting from the locked ordinary modifiers only. Paste a full item in Continue if any other lines occupy slots.')
    if text.strip():
        current,crafted=read_start(c,text,base,level,slot,all_goals,payload.get('reading'),actual)
        if isinstance(current,dict):return current
    floors = {g['family']:g['roll_min'] for g in payload['goals'] if g.get('roll_min') is not None}
    checked = {}
    if floors:
        from roll_targets import evaluate
        audit=evaluate(c,payload)
        checked={r['family']:r for r in audit['checks']}
        warnings.extend(audit['warnings'])
        if set(checked)!=set(floors):
            return dict(summary='Cannot establish every minimum roll.',routes=[],
                        warnings=warnings+['Check the requested rolls before spending materials.'])
    def solve(goals):
        blocked=[entry['message'] for k,entry in checked.items() if k in goals and entry['status'] not in ('open','met')]
        if blocked:return [],' '.join(blocked)
        if not goals:return [],'No mandatory target selected.'
        essences=essence_map(c,slot,level,goals)
        reason=limits(goals,level,{},Counter())
        if reason:
            if not current and not floors and level<=35:
                from level_forge import design
                candidate=design(c,base,slot['slot'],level,goals,stock,complete,starts_for)
                if candidate:return [candidate],reason+' The bench alternative below is experimental.'
            return [],reason
        if current:
            rarity,held,used=current
            reason=limits(goals,level,held,used)
            if reason:return [],reason
            starts=[current]
        else:
            starts=[('magic',held,Counter(goals[k]['side'] for k in held)) for held in starts_for(goals)]
        candidates=[]
        for rarity,held,used in starts:
            options=[None]+(list(essences.values()) if rarity=='magic' else [])
            for e in options:
                r=complete(base,level,goals,held,used,rarity,e,stock,current is not None)
                if r:candidates.append(r)
        if owned is None and (not current or not crafted):
            exchanges=list(exchange_routes(c,base,level,slot,goals,stock,current))
            # Preserve a live replacement precursor. A clean add-only finish is a different objective path.
            if current and exchanges and any(not r['title'].startswith('Stop') for r in exchanges):
                return exchanges,'Reserved removal side. No add-only route is shown for this item.'
            candidates.extend(exchanges)
        candidates.sort(key=lambda r:(r['randoms'],sum(r['shortfall'].values()),sum(r['materials'].values())))
        seen=set();routes=[]
        for r in candidates:
            key=(r['title'],r['randoms'],r['start'] if r['randoms'] and r['title']!='Natural Regal route' else '')
            if key not in seen:
                seen.add(key);routes.append(r)
        return routes[:8],''
    routes,reason=solve(all_goals)
    if reason:warnings.append(reason)
    required={k:g for k,g in all_goals.items() if not g['optional'] or (current and k in current[1] and current[1][k]>=g['level'])}
    if required and len(required)<len(all_goals):
        backup,why=solve(required)
        if backup:
            backup[0]['title']='Mandatory targets only · '+backup[0]['title']
            backup[0]['result']+=' Skips '+', '.join(g['effect'] for k,g in all_goals.items() if k not in required)+'.'
            routes.append(backup[0])
        elif why and why!=reason:warnings.append(why)
    if current and not routes and owned is None:
        rarity,held,used=current
        bad=[k for k in held if k in all_goals and held[k]<all_goals[k]['level']]
        if not crafted and not floors and slot['slot'] in ('Bows','Quivers') and rarity=='rare' and len(bad)==1 and all(n>=0 for n in held.values()):
            key=bad[0]
            side=all_goals[key]['side']
            stable={k:n for k,n in held.items() if k!=key}
            after=used.copy()
            after[side]-=1
            if used[side]==1 and len(stable)>=2 and not limits(all_goals,level,stable,after):
                omen='Omen of '+('Sinistral' if side=='P' else 'Dextral')+' Annulment'
                r=complete(base,level,all_goals,stable,after,'rare',None,stock,True)
                r['start']=f"Your rare {base['name']} at {used['P']}P / {used['S']}S. The only {SIDE[side]} is below target."
                recovery=r.pop('_loop_input')
                r['removal']=dict(omen=omen,side=side,target=all_goals[key],after=dict(after),
                                  missing=[g for k,g in all_goals.items() if k not in stable],
                                  actions=recovery['actions'])
                r.pop('outline')
                r.pop('side_choices',None)
                r['title']='Recovery candidate - remove only the blocked family'
                r['steps'].insert(0,f"Verify {key} is the sole removable {SIDE[side]}. If it is a line you want to keep, stop. Otherwise activate {omen} and apply an Orb of Annulment. Confirm {after['P']}P / {after['S']}S before continuing.")
                r['materials'].update({omen:1,'Orb of Annulment':1})
                r['links'].extend([url(omen),url('Orb of Annulment')])
                r['shortfall']={m:n-stock.get(m.casefold(),0) for m,n in r['materials'].items() if n>stock.get(m.casefold(),0)} if stock else {}
                r['risk']='You give up the current roll permanently. Replacement may be worse. '+r['risk']
                routes.append(r)

        replacement=plan(c,dict(payload,current=''))
        for r in replacement['routes'][:2]:
            r['title']='Restart on a spare - '+r['title']
            routes.append(r)
        warnings.append('Restart alternatives always require a separate base. Keep your equipped item until a replacement wins.')
    if not current:warnings.append('Starts from a 1-mod magic base (finding that single tier is separate from the crafting steps below).')
    warnings.append('Odds use a conditional pool model. Side selection alone does not choose the modifier.')
    import craft_loop
    pool=[row for row in craft_loop.load_pool(c,slot['slot'],level) if row[:4] not in pools.excludes(base['id'])]
    for r in routes:
        inputs=r.pop('_loop_input',None)
        if inputs and len(inputs['held'])!=sum(inputs['used'].values()):
            # A compound item modifier blocks multiple families while using
            # one slot. The independent text replay uses a one-to-one shape.
            r['risk']='Compound modifier. Each affected family is blocked, with physical slots counted separately. '+r['risk']
        if inputs:
            import route_replay
            replay=route_replay.explain(base,level,**{k:v for k,v in inputs.items() if k!='actions'})
            r['replay']=route_replay.reconcile(replay,r)
            r['loop']=craft_loop.build(pool,slot['slot'],level,**inputs,
                thresholds=[g for g in payload['goals'] if g.get('roll_min')])
            if not floors and len(inputs['actions'])<=5:
                import strategies
                aug_side=inputs.get('augment_side')
                aug_n=sum(1 for k in inputs['goals'] if k not in inputs['held']
                          and inputs['goals'][k]['side']==aug_side
                          and (not inputs['essence'] or k!=inputs['essence']['family'])) if aug_side else 0
                post_aug=len(inputs['actions'])-(1 if aug_side else 0)
                if (inputs['rarity']=='magic' and not inputs['essence'] and post_aug>1) or (aug_side and aug_n>1 and post_aug>=1):
                    r['loop']['post_regal']=strategies.compare(c,pool,slot['slot'],level,**inputs,after_regal=True)
                else:
                    r['loop']['policies']=strategies.compare(c,pool,slot['slot'],level,**inputs)
        if r.get('outline',{}).get('owned'):
            r['outline']['start']=actual
            r['start']+=' '+' / '.join(actual)
        if checked and not r['title'].startswith('Restart on a spare'):
            skip=r['title'].startswith('Mandatory targets only')
            r['minimums']={k:v for k,v in floors.items() if not skip or not all_goals[k]['optional']}
            r['roll_notes']=[]
            for k,entry in checked.items():
                if skip and all_goals[k]['optional']:continue
                r['roll_notes'].append(entry['message'])
            if any(entry['status']=='open' and not (skip and all_goals[k]['optional']) for k,entry in checked.items()):
                r['roll_notes'].append('Check the exact roll before continuing. Matching the tier alone can miss this target.')
                r['result']='The sequence below covers tiers only. Exact roll limits must also pass. '+r['result']
        spends=r['materials']
        experimental=r['title'].startswith('Experiment') or any('Crystallisation' in m or 'Annulment' in m for m in spends)
        unpinned=any('Exalt' in m or 'Annulment' in m for m in spends)
        r['grade']='Stop' if not spends else 'Experiment · irreversible' if experimental else 'Projected path' if unpinned else 'Research candidate'
        if unpinned:
            r['risk']='Exaltation or annulment steps are outside the pinned replay rules. '+r['risk']
        if r['randoms']>=2:
            r['risk']=f"Requires {r['randoms']} consecutive target hits. One-attempt quantities cover the clean path. See the loop for restart estimates where available. "+r['risk']
        if experimental:
            r['risk']='Held for review. Do not spend on a keeper. '+r['risk']
    routes.sort(key=lambda r:r['grade'].startswith('Experiment'))
    return dict(summary=f"{base['name']} · item level {level} · {len(all_goals)} target affixes. "+('Compare starting requirements and random steps.' if routes else 'No complete add-only path under these constraints.'),routes=routes,warnings=warnings)


def exchange_routes(c,base,ilvl,slot,goals,stock,current=None):
    """Invert a replace-one action. Replay with the desired lines protected."""
    import order_search as rules
    if slot['slot'] not in rules.SLOTS or len(goals)<3:return
    snap=rules.Snapshot.load()
    for line in snap.lines:
        if (line.slot!=slot['slot'] or line.pool!='perfect_essence' or line.family not in goals
                or line.level>ilvl or line.level<goals[line.family]['level']):continue
        tier=next((x for x in snap.tiers if x.slot==line.slot and x.family==line.family
                   and x.level==line.level and x.effect==line.effect),None)
        if tier is None:continue
        keep={k:g for k,g in goals.items() if k!=line.family}
        for omen,(side,name) in rules.OMENS.items():
            if any(g['side']==side for g in keep.values()):continue
            held=current[1] if current else {}
            if current and line.family in held:continue
            if current and any(held[k]<g['level'] for k,g in keep.items() if k in held):continue
            remaining=[g for k,g in keep.items() if k not in held]
            bridge=len(keep)==3 and side==line.side
            if current and remaining and not bridge:continue
            junk=next((x for x in snap.pool(line.slot,side,ilvl) if x.family not in goals and x.effect
                       and (not current or held.get(x.family)==x.level)),None)
            if not junk:continue
            seed=[(k,held.get(k,g['level']),'keep') for k,g in keep.items()]+[(junk.family,junk.level,'disposable')]
            state=rules.observed_rare(snap,base['id'],ilvl,seed,evidence='Hypothetical precursor for replay only')
            action=rules.rare_essence(line.material,omen)
            model=rules.OrderSearch(snap,[rules.Target(k,v['level']) for k,v in goals.items()])
            replay=model.replay(state,[action])
            if replay['status']!='DETERMINATE_COMPLETE' or replay.get('unsupported_steps'):continue
            costs={name:1,line.material:1}
            rank=next((t['rank'] for f in slot['families'] if f['family']==line.family
                       for t in f['tiers'] if t['level']==line.level and t['effect']==line.effect),None)
            replacement=dict(kept=list(keep.values()),side=side,omen=name,essence=line.material,
                             target=dict(side=line.side,effect=line.effect,name=tier.name,rank=rank),
                             disposable=junk.effect,owned=bool(current),base=base['name'],level=ilvl)
            finish=dict(replacement=replacement,title=f'Rare replacement · {line.material}',randoms=0,
              start=f"Uncrafted, unfractured rare {base['name']} at item level {ilvl}. Keep "+' + '.join(desc(x) for x in keep.values())+
                 f". Its only {SIDE[side]} must be disposable, e.g. {junk.name} ({junk.effect}). No other lines.",
              steps=[f"Verify there is exactly one removable {SIDE[side]} and no existing {line.family} or crafted modifier.",
                     f"Activate {name}. Use {line.material} once. The only {SIDE[side]} is selected for removal in this model.",
                     f"Check for {line.effect} and all {len(keep)} kept affixes. Stop."],
              result=f"{len(goals)} of {len(goals)} target tiers accounted for if the placement rules hold. Exact values still roll.",
              risk=f"The rare start has to exist first. A second {SIDE[side]} on the removal side defeats the forced removal. Do not switch omen direction. This is a rule deduction pending game evidence.",
              materials=costs,shortfall={m:1 for m in costs if stock and stock.get(m.casefold(),0)<1},
              links=[url(name),url(line.material)])

            if current and bridge and current[2][side]>1:
                yield dict(title='Stop · replacement condition lost',start=f"Your item now has {current[2][side]} {SIDE[side]}es.",
                           steps=['Keep the partial item. Do not use the finishing pair or add more lines for this route.'],
                           result='The sole disposable line can no longer be selected by side alone. Restart this method on a spare.',
                           risk='Another line could be removed. This stop applies to the reserved-side strategy.',materials={},shortfall={},randoms=0,links=[url(name)])
                continue
            if current and len(held)!=1+len(keep)-len(remaining):continue
            if current and not remaining:
                finish['start']=f"Your rare {base['name']} has a single {SIDE[side]} ({junk.name}, {junk.effect}). Only consider sacrificing it if you can lose it."
                finish['risk']="Irreversible. Verify the item is uncrafted, unmarked and unfractured before spending. "+finish['risk']
            if not current or not remaining:
                yield finish
            if not bridge or (current and not remaining):continue
            other='S' if side=='P' else 'P'
            directed='Omen of '+('Dextral' if other=='S' else 'Sinistral')+' Exaltation'
            one,*rest=keep.values()
            start=f"Magic {base['name']}, item level {ilvl}. Start with {desc(one)} or better and a disposable {SIDE[side]} such as {junk.name} ({junk.effect}). No crafted lines or marks."
            magic=True
            if current:
                rest=remaining
                magic=current[0]=='magic'
                start=f"Your {current[0]} {base['name']} at {current[2]['P']}P / {current[2]['S']}S. Reserve {junk.name} ({junk.effect}) as the sole disposable {SIDE[side]}. Stop if this is a keeper."
            costs=costs.copy()
            need=' or '.join(desc(g) for g in rest)
            before=[]
            if magic:
                costs['Regal Orb']=1
                before.append(f"Regal Orb. Continue only on {need} or better. A second {SIDE[side]} spoils targeted removal. A different {SIDE[other]} consumes required space. Stop on either miss.")
            count=len(rest)-int(magic)
            if count:
                costs['Exalted Orb']=costs[directed]=count
                before.append(f"Reserve the only {SIDE[side]}. For each outstanding {SIDE[other]} (up to {count}), pair {directed} with an Exalted Orb. Only accept a still-missing target from {need} or better. Stop on a miss and keep the partial item. Do not spend the finishing pair.")
            precursor=dict(replacement,magic=magic,remaining=rest,directed=directed,
                           kept=[g for g in keep.values() if g not in rest])
            yield dict(finish,replacement=precursor,title='Build the precursor · reserve the '+SIDE[side],randoms=len(rest),
                start=start,steps=before+finish['steps'],
                result=f"{len(keep)-len(rest)} of {len(goals)} targets on the start. Hit {len(rest)} more before the experimental replacement. Stop on the first miss.",
                risk=f"Random additions still needed: {len(rest)}. Delay {line.material} until all three {SIDE[other]}es are secured. This preserves materials on a miss. The final replacement is a deduction pending game evidence.",
                materials=costs,shortfall={m:n-stock.get(m.casefold(),0) for m,n in costs.items() if stock and stock.get(m.casefold(),0)<n},
                links=[url(m) for m in costs])

def clipboard_text(text):
    """Count only explicitly labelled built-in stats on separated English game tooltips.
    The item reader still has to match this boundary to the exact ordinary base.
    """
    from item_reader import source_flags
    if re.search(r'(?im)^\s*implicits:',text) or not re.search(r'(?im)^\s*(?:item class:|rarity:)',text):
        return text
    lines=[s.strip() for s in re.split(r'\r\n?|\n',text) if s.strip()]
    divider=lambda s:bool(re.fullmatch('-{4,}',s))
    cut=next((i for i,s in enumerate(lines) if divider(s)),None)
    levels=[i for i,s in enumerate(lines) if s.lower().startswith('item level:')]
    if cut is None or len(levels)!=1 or levels[0]<=cut:return text
    idx=levels[0]
    if idx+1>=len(lines) or not divider(lines[idx+1]):return text
    from item_reader import HEADER
    head=[]
    for line in lines[cut:idx]:
        # Between the name and the item level a tooltip holds properties only: the class word
        # ("Bow"), damage, defences, requirements. A line that is no known field is not a stat.
        if not divider(line) and not HEADER.match(line):continue
        line=re.sub(r'\s*\(augmented\)\s*$','',line)
        line=re.sub(r'(?i)^evasion rating:','Evasion:',line)  # the header name a same-name base is told apart by
        if line.lower().startswith('quality:'):line='Quality: '+re.sub(r'[+%\s]','',line.split(':',1)[1])
        need=re.match(r'(?i)requires:.*?\blevel (\d+)',line)
        head.append(line)
        if need:head.append('LevelReq: '+need[1])
    lines[cut:idx]=head
    idx=cut+len(head)
    lines=['Corrupted' if s.lower()=='twice corrupted' else s for s in lines]
    count=0
    for line in lines[idx+1:]:
        if divider(line):continue
        tags=source_flags(line)[1]
        # A granted skill sits with the implicit lines and carries no tag.
        if {'implicit','rune','enchant'}.intersection(tags) or line.startswith('Grants Skill: '):count+=1
        else:break
    return '\n'.join(lines[:idx+1]+[f'Implicits: {count}']+lines[idx+1:])


def read_start(c,text,base,ilvl,slot,goals,reading=None,actual=None):
    item=inspect(c,clipboard_text(text),base['id'])
    if item['base']['base_id']!=base['id'] or item['ilvl']!=ilvl:raise ValueError('Match the selected base and item level to the pasted item.')
    if item['flags'] or item['rarity'] not in ('magic','rare') or not item['explicit_boundary']:
        raise ValueError('Use a modifiable magic or rare item. Paste the full English Ctrl+C text, including separators and implicit tags, or a PoB item with its Implicits count.')
    if slot['slot'] not in ('Bows','Quivers'):
        from item_reader import base_boundary
        row=pools.equipment().get(base['id'])
        if not row or not base_boundary(dict(status=row['status'],db_implicit=' / '.join(row['implicit_text'])),item['rows']):
            raise ValueError('The implicit stats do not match this base. Check the Implicits count and the original item.')
    if any(set(row['tags']) & {'fractured','desecrated'} or ('crafted' in row['tags'] and any('/' in m['family'] for m in row['matches'])) for row in item['rows']):
        import source_plan
        # A craft continues under 1.0.0b. A pre-1.0 reading explains an old item and plans nothing.
        source=source_plan.read(c,clipboard_text(text),base['id'],era='now')
        if not source['complete'] or item['rarity']!='rare':
            raise ValueError('Resolve the tagged modifiers in Recreate before continuing. '+ ' '.join(source['warnings']+source['unresolved']))
        readings={}
        for mods in source['readings']:
            held={}
            for m in mods:
                for family in m['family'].split('/'):
                    level=m['level'] if m['pool']=='normal' else -1
                    if level<0 and family==m['family'] and family in goals:
                        # Only exact whole-tier equivalents count. A shared
                        # exclusion group alone never satisfies a target.
                        same=c.execute("SELECT MIN(level) FROM game_data WHERE slot=? AND pool='normal' AND side=? AND family=? AND lower(effect)=lower(?)",
                            (slot['slot'],m['side'],family,m['effect'])).fetchone()[0]
                        if same is not None:level=same
                    held[family]=level
            token=json.dumps(sorted((k,min(v,goals[k]['level']) if k in goals else v) for k,v in held.items()))
            readings[token]=(mods,held)
        if reading is None and len(readings)>1:
            return dict(summary='Confirm the source tiers',routes=[],warnings=['Check the advanced modifier names.'],
                        readings=[dict(value=k,label=' + '.join(m['name'] for m in ms)) for k,(ms,_) in readings.items()]),True
        if reading is not None and reading not in readings:raise ValueError('Recheck the reading for this item.')
        mods,held=readings[reading or next(iter(readings))]
        if actual is not None:
            actual.extend(row['text']+' '.join(' ('+t+')' for t in row['tags']) for row in item['rows'] if row['kind']!='separate')
        return ('rare',held,Counter(m['side'] for m in mods)),True
    natural=[];special=[];used=Counter()
    for row in item['rows']:
        if row['kind']=='separate':continue
        if actual is not None:actual.append(row['text'])
        if not row['tags']:natural.append(row['text']);continue
        if row['tags']!=['crafted'] or item['rarity']!='rare' or special:
            raise ValueError('Only a single tagged Essence line is supported alongside ordinary affixes.')
        candidates={(m['family'],m['level'],m['side']) for m in row['matches'] if m['pool'] in ('essence','perfect_essence')}
        if len(candidates)!=1:raise ValueError('The crafted source is ambiguous. Inspect the affix before spending.')
        family,n,side=candidates.pop()
        normal=c.execute("SELECT level FROM game_data WHERE slot=? AND pool='normal' AND family=? AND side=? AND lower(effect) IN ("+
            ','.join('?' for m in row['matches'] if m['pool'] in ('essence','perfect_essence'))+")",
            [slot['slot'],family,side]+[m['effect'].lower() for m in row['matches'] if m['pool'] in ('essence','perfect_essence')]).fetchall()
        # Non-equivalent crafted effects occupy the family without meeting its ordinary target.
        special.append((family,min((r['level'] for r in normal),default=-1),side))
    possibilities=fit(c,slot['slot'],ilvl,natural,max_explanations=32)
    if possibilities['status']!='matched' or not possibilities['explanations']:
        raise ValueError('Could not resolve the existing ordinary lines. Check the complete PoB item text.')
    assignments=set(); labels={}
    for ex in possibilities['explanations']:
        lines=[(m['family'],m['mod_level'],m['side'][0].upper()) for m in ex['mods']]+special
        if len(set(k for k,n,s in lines))!=len(lines):continue
        if max(Counter(s for k,n,s in lines).values())>(1 if item['rarity']=='magic' else 3):continue
        signature=tuple(sorted(lines))
        assignments.add(signature)
        labels[signature]={(m['family'],m['mod_level']):m['name']+' · '+m['effect'] for m in ex['mods']}
    if reading is not None:
        assignments={x for x in assignments if json.dumps(x)==reading}
    if len(assignments)>1:
        # Only collapse uncertainty for target tiers. Never infer a disposable line from a merged reading.
        def decision(lines):
            return tuple((k,goals[k]['level'] if k in goals and n>=goals[k]['level'] else n,s) for k,n,s in lines)
        if len({decision(lines) for lines in assignments})==1:
            assignments={min(assignments)}
        else:
            shared=set.intersection(*(set(labels[x]) for x in assignments))
            options=[dict(value=json.dumps(x),label=' + '.join(v for k,v in labels[x].items() if k not in shared))
                     for x in sorted(assignments)]
            return dict(summary='Which modifiers does your item have?',routes=[],readings=options,
                        warnings=['The rolls overlap. Check the names in the advanced item description. If you cannot confirm the names, stop here.']),False
    if not assignments:raise ValueError('No valid combination of sources and slots. Inspect the item before spending.')
    lines=assignments.pop()
    return (item['rarity'],{k:n for k,n,s in lines},Counter(s for k,n,s in lines)), bool(special)

def reverse_item(c,text,adjust=None):
    from reverse_tiers import customize
    from checkpoints import attach
    result=_reverse_item(c,text)
    if result.get('era'):return result
    result=customize(c,result,adjust)
    attach(c,result)
    return result


def origin(data,m):
    """Where one modifier of a reading comes from, in one sentence."""
    import source_plan
    side=SIDE[m['side']]
    if 'crafted' in m['tags']:
        if m['pool']=='essence':return f"{m['name']}, used on the magic item. It makes the item rare and adds this {side}."
        if m['pool']=='perfect_essence':return f"{m['name']}, used on the rare item. It replaces one modifier with this {side}."
        return f"{m['name']}. Crafted {side}."
    if 'desecrated' in m['tags']:
        material=source_plan.bone(data['slot']) or 'A bone'
        return (f"Desecrated {side}. {material} on the rare item, then chosen at the Well of Souls."+
                (' The same tier also rolls as an ordinary modifier.' if m['pool']=='normal' else ''))
    if 'fractured' in m['tags']:
        if m['pool']=='bloodmark':return f"Bloodmark {side}. A Bloodvial reforge adds and fractures it."
        return f"Fractured {side}. An ordinary roll that a Fracturing Orb or a Forgemark locked."
    return f"Ordinary {side}. Rolled with a Transmutation, Augmentation, Regal or Exalted Orb."


def made(data):
    """The parts of the item that are not affixes: base, sockets, quality, final state. Shown as pasted."""
    build=data.get('build') or {}
    conversion=data.get('conversion')
    rows=[dict(part='Base',shows=[f"{data['base']} · item level {data['level']}"]+list(build.get('implicits') or []),
               how=(f"Runeforged from {conversion['base']} with {conversion['verisium']} Verisium. The implicit lines come with the base."
                    if conversion else 'Find this base at this item level. The implicit lines come with the base.'))]
    socketed=build.get('socketed') or []
    if build.get('sockets') or socketed:
        count=build.get('sockets')
        rows.append(dict(part='Sockets',shows=[f"{count} socket{'' if count==1 else 's'}" if count else 'Socketed effects'],
                         how='Sockets and socketed items never change the modifiers. Add them at any point.'))
    for entry in socketed:
        names=entry['names']
        rows.append(dict(part='Bonded effect' if entry['bonded'] else 'Socketed',shows=[entry['text']],
                         how=(' or '.join(names) if names else 'No socketable of this class is recorded with this effect.')+
                             ('' if len(names)<2 else ' (each gives this line; several copies add up)')))
    if build.get('quality'):
        rows.append(dict(part='Quality',shows=[f"+{build['quality']}%"],
                         how='Quality currency for this class. Quality never changes the modifiers.'))
    enchants=list(build.get('enchants') or [])
    if 'corrupted' in data['flags']:
        rows.append(dict(part='Corruption',shows=['Corrupted']+enchants,
                         how='A Vaal Orb as the last step. Its outcome is random and cannot be undone.'))
    elif enchants:
        rows.append(dict(part='Enchantment',shows=enchants,how='Not an affix. Its source is not modelled.'))
    other=[f for f in data['flags'] if f!='corrupted']
    if other:rows.append(dict(part='Final state',shows=[f.capitalize() for f in other],how='Not modelled. The item can no longer be changed in the ordinary way.'))
    return rows


def counterpart(c,data,mods):
    """Design goals for the ordinary 1.0.0b tiers of one reading, for the Craft Guide.

    A goal means that tier or better on a new craft. A line with no ordinary 1.0.0b tier is named, never dropped in silence."""
    goals=[];notes=[];left=[]
    for m in mods:
        lines=' + '.join(m['lines'])
        effects=[m['effect']]
        if m.get('legacy'):effects=m['legacy']['now']
        found=None
        if '/' not in m['family']:
            rows=c.execute("SELECT level,effect,name FROM game_data WHERE slot=? AND pool='normal' AND side=? AND family=? ORDER BY level",
                           (data['slot'],m['side'],m['family'])).fetchall()
            if m['pool']=='normal' and not m.get('legacy'):
                found=next((r for r in rows if r['level']==m['level'] and r['name']==m['name']),None)
            else:
                found=next((r for r in rows if r['effect'] in effects),None)
        if not found or found['level']>data['level']:
            left.append(lines);continue
        goals.append(dict(family=m['family'],level=found['level'],optional=False))
        if m.get('legacy'):notes.append(f"{lines} becomes {found['name']} · {found['effect']} in 1.0.0b.")
        elif m['tags']:notes.append(f"{lines} is entered as the ordinary tier {found['name']}. Its {' and '.join(m['tags'])} source is not a Design goal.")
    if not goals:return None
    payload=dict(slot=data['slot'],base=data['base_id'],ilvl=data['level'],goals=goals)
    try:choices(c,payload)
    except ValueError:return None
    warnings=[f"Not a goal: {line} has no ordinary 1.0.0b tier at item level {data['level']}." for line in left]
    warnings.append('A goal means that tier or better on a new 1.0.0b craft. It does not repeat how the pasted item was made.')
    label=('1.0.0b counterpart' if data.get('era') else 'Ordinary tiers of this item')+' · '+str(len(goals))+' of '+str(len(mods))+' modifiers'
    return dict(options=[dict(label=label,**payload,notes=notes)],warnings=warnings,
                action='Plan the 1.0.0b counterpart in the Craft Guide' if data.get('era') else 'Plan these tiers in the Craft Guide')


def _reverse_item(c,text):
    """Keep origin and tier distinct. Only substitute sources in editable alternatives."""
    import source_plan
    from target_import import derive
    import utility_items
    utility=utility_items.derive(c,text,with_odds=True)
    if utility is not None:
        from reverse_tiers import utility_targets
        utility['utility']=True
        utility_targets(c,text,utility)
        return utility
    normalized=clipboard_text(text)
    if not re.search(r'(?im)^\s*rarity:\s*(?:magic|rare)\s*$',normalized):
        raise ValueError('Paste one rare or magic item.')
    try:
        data=source_plan.read(c,normalized)
    except ValueError as exc:
        if 'Ambiguous base' not in str(exc):raise
        alternatives=[]
        refused=None
        for base_id in str(exc).split(' from ')[-1].split(', '):
            try:d=source_plan.read(c,normalized,base_id,era='now')
            except ValueError as err:
                refused=err;continue
            if d['complete']:alternatives.append(d)
        if not alternatives:
            # No 1.0.0b variant reads whole. The name may be one exact pre-1.0 base.
            try:old=source_plan.read(c,normalized,era='old')
            except ValueError:old=None
            if old and old['complete'] and old['implicit_ok']:alternatives=[old]
            elif refused:raise refused
        if len(alternatives)!=1:
            routes=[]
            for d in alternatives:
                for mods in d['readings']:
                    r=source_plan.route(c,d,mods)
                    r['title']='Possible base · '+d['base_id'].split('/')[-1]
                    r['start']=r['title']+'. '+r['start']
                    r['gaps'].append('Confirm the base ID first.')
                    r['risk']='Several bases have the same name. Confirm the exact base ID first. '+r['risk']
                    routes.append(r)
            return dict(summary='Several base variants have this name.',warnings=[str(exc)],routes=routes,target=derive(c,text))
        data=alternatives[0]
    # warnings: what stops a full reading. notes: what the reader saw or assumed. Each said once.
    warnings=data['warnings'][:];notes=list(data.get('notes') or [])
    era=data.get('era')
    if data.get('resolved_by'):notes.append('Same-name bases. Inferred from the header defence and quality. Confirm the exact base before spending.')
    clash=data.get('clash') or []
    unread=[t for t in data['unresolved'] if t not in clash]
    if unread:warnings.append('Unmatched stats · '+' / '.join(unread))
    if clash:warnings.append('These lines each fit a modifier of this class, but not together under the prefix, suffix and family limits · '+' / '.join(clash))
    if data['flags']:notes.append('Final state · '+', '.join(data['flags']))
    if len(data['readings'])>1:notes.append('Multiple tiers fit. Each reading has its own route. Compare the names in your advanced tooltip before choosing an order.')
    routes=[source_plan.route(c,data,mods) for mods in data['readings']]
    if data['unresolved'] and data['readings'] and not data['warnings']:
        # Every other line was read. Show their order, and say which line it leaves out.
        left='Not read: '+' / '.join(data['unresolved'])+'. The sequence covers the other modifiers only. The unread line also takes an affix slot.'
        for index,mods in enumerate(data['readings']):
            r=source_plan.route(c,dict(data,complete=True),mods)
            r.pop('ledger',None)
            r.update(title='Partial reconstruction',grade='Held experiment',gaps=[left]+r['gaps'],partial=True,
                     risk=' '.join([left]+r['gaps']))
            routes[index]=r
    for r in routes:
        for m in r.get('source_mods') or []:m['origin']=origin(data,m)
    if era:
        # The pre-1.0 tables explain the item. The 1.0.0b weights do not describe them, so no odds are shown.
        for r in routes:
            for key in ('ledger','side_choices'):r.pop(key,None)
            r['era']=era['id']
            r['risk']=r['risk']+' Pre-1.0 sequence. No odds are shown: the 1.0.0b weights do not describe the pre-1.0 pools.' 
        result=dict(summary=f"{data['base']} · item level {data['level']} · {data['rarity']}",routes=routes,
                    warnings=list(dict.fromkeys(warnings)),notes=list(dict.fromkeys(notes)),reconstruction=data,
                    made=made(data),era=dict(era,
                        title='Made before patch 1.0.0' if data['complete'] else 'Probably made before patch 1.0.0',
                        note=(f"Made before patch 1.0.0. This item fits the pre-1.0 tables ({era['league']}, game version "
                              f"{era['game_version']}) and not the {era['current_patch']} tables. The sequence is how it was made then."
                              if data['complete'] else
                              f"The pre-1.0 tables ({era['league']}, game version {era['game_version']}) read more of this item "
                              f"than the {era['current_patch']} tables, but not all of it. Treat the reading as partial.")))
        if data['complete'] and data['rarity']=='rare' and not data['flags']:
            target=counterpart(c,data,data['readings'][0])
            if target:result['target']=target
        return result
    # Keep the original route and its evidence gaps. A held rare is a different
    # starting state, never a way to infer how a special modifier was made.
    from rare_finish import candidate
    for index,mods in enumerate(data['readings']):
        if any('fractured' in m['tags'] or 'desecrated' in m['tags'] for m in mods) or routes[index]['gaps']:
            alt=candidate(c,data,mods)
            if alt:
                alt['parent_reading']=index
                routes.append(alt)
    from forge_path import equivalent
    for index,mods in enumerate(data['readings']):
        alt=equivalent(c,data,mods)
        if alt:
            alt['parent_reading']=index
            routes.append(alt)
    if data['complete'] and data['rarity']=='magic' and not data['flags']:
        from source_odds import magic_pair
        for r in routes:
            r['magic_pair']=magic_pair(c,data['slot'],data['level'],data['base_id'],r['source_mods'])
            if r['magic_pair']:
                # The two placements are dependent. The joint ledger covers either order.
                r.pop('ledger',None)
    if not data['complete']:
        from target_variants import alternatives
        other=alternatives(c,normalized,data)
        if other:
            routes=other+routes
            warnings.append('The original reading remains unresolved. The alternative below has separate assumptions.')
    if data['unresolved'] and all(r.get('partial') for r in routes):
        near=source_plan.nearby(c,data)
        routes=near+routes
    for r in routes:
        for m in r.get('source_mods') or []:m.setdefault('origin',origin(data,m))
    result=dict(summary=f"{data['base']} · item level {data['level']} · {data['rarity']}",
                routes=routes,warnings=warnings,notes=notes,reconstruction=data,made=made(data))
    if data['complete'] and data['rarity']=='rare' and not data['flags'] and any(
            set(m['tags'])-{'crafted'} for mods in data['readings'] for m in mods):
        # A tagged line cannot be imported as it stands. Offer its ordinary tiers to the Craft Guide instead.
        target=counterpart(c,data,data['readings'][0])
        if target:result['target']=target
    if data['complete'] and not data['flags'] and not any(
            set(m['tags'])-{'crafted'} for mods in data['readings'] for m in mods):
        target=derive(c,text)
        if target['options']:
            result['target']=target
            if len(target['options'])==1 and data['rarity']=='rare':
                try:
                    alts=plan(c,target['options'][0])
                except ValueError as err:
                    warnings.append(str(err))
                else:
                    for r in alts['routes']:
                        r['title']='Tier-equivalent target · '+r['title']
                        routes.append(r)
    return result
