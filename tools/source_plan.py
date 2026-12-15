"""Recover affix groups without erasing source tags. Explicit items only."""
from collections import Counter, defaultdict
from itertools import product
from functools import lru_cache
from pathlib import Path
import json,re
import base_pools as pools
import affix_fit as fit
from item_reader import read_item,base_boundary
from floor_audit import mark_class,evidence
from starts import ROOT

NAME={'P':'prefix','S':'suffix'}
def url(name):return 'https://poe2db.tw/us/'+name.replace(' ','_')

@lru_cache(None)
def records():
    info={}
    for file in ('equipment-bases.json','expanded-pools.json'):
        p=ROOT/'data'/file
        if p.exists():
            data=json.loads(p.read_text(encoding='utf-8-sig'))
            if data.get('patch')=='1.0.0b':
                for b in data.get('rows',data.get('bases',[])):info[b['base_id']]=b
    return info


def matches(c,slot,level,texts,tags,capacity,*,allow_recovery=True):
    options,cut=_strict(c,slot,level,texts,tags,capacity)
    if options or cut or not allow_recovery or not texts or len(texts)>14:return options,cut
    from stat_recovery import recover
    return recover(c,slot,level,texts,tags,capacity)


def _strict(c,slot,level,texts,tags,capacity):
    # A normal tier may also be a Well choice. A source and a tier pool are distinct.
    pools=['normal']
    if 'crafted' in tags:pools=['essence','perfect_essence','liquid']
    elif 'desecrated' in tags:pools.append('desecrated')
    elif 'fractured' in tags:pools.append('bloodmark')
    rows=[];tiers=defaultdict(set)
    for pool in pools:
        for row in c.execute("select distinct side, family, level,name,effect,source from game_data where slot=? and pool=? and side in ('P','S') and effect!='' and family!=''",(slot,pool)):
            r=dict(row)
            if pool=='normal':
                tiers[r['family'],fit.parse_effect(r['effect'])[0]].add(r['level'])
            if pool=='normal' and r['level']>level and 'fractured' not in tags:continue
            if pool=='essence' and 'of the Infinite' in r['name']:
                for stat in ('Strength','Dexterity','Intelligence'):
                    e=r['effect'].replace('Strength, Dexterity or Intelligence',stat)
                    tpl,values=fit.parse_effect(e)
                    rows.append(dict(r,pool=pool,template=tpl,ranges=values,records=1,effect=e))
            if pool=='essence' and 'of Enhancement' in r['name']:
                defence=slot.split('_')[-1]
                if slot.endswith('_dex_int'): defence='Evasion and Energy Shield'
                else: defence={'dex':'Evasion Rating','str':'Armour','int':'Energy Shield'}.get(defence)
                if defence:r['effect']=r['effect'].replace('Armour, Evasion and Energy Shield',defence)
            tpl,values=fit.parse_effect(r['effect'])
            r.update(pool=pool,template=tpl,ranges=values,records=1)
            rows.append(r)
    if not texts or len(texts)>14:return [],False
    parsed=[fit.parse_line(t) for t in texts]
    if any(not t or '#' in t for t in texts):return [],False
    families=fit._build(rows,parsed,None)
    # Tags cannot be shared across ordinary and fractured parts of one hybrid.
    if not families:return [],False
    solutions,cut=fit._search(families,parsed,capacity,120000,256)
    out=[];seen=set()
    for sol in solutions:
        if ('crafted' in tags or 'desecrated' in tags) and len(sol)!=1:continue
        mods=[]
        for row,assign in sol:
            item={k:row[k] for k in ('side','level','family','name','pool','effect','source')}
            item.update(tags=list(tags),lines=[texts[i] for i,_ in assign])
            if item['pool']=='normal':
                item['tier']=1+sum(l>item['level'] for l in tiers[item['family'],row['template']])
            mods.append(item)
        key=tuple((x['family'],x['level'],x['side'],x['name'],x['pool']) for x in mods)
        if key not in seen:out.append(mods);seen.add(key)
    return out,cut


def read(c,text,base_id=None):
    item=read_item(c,text,base_id)
    slot=item['slot'];b=item['base']
    audit=records().get(b['base_id'])
    if audit and b['status'] is None:
        imp=audit.get('implicit_text') or []
        b.update(status=audit['status'],db_drop_level=audit.get('drop_level'),
                 db_implicit=' / '.join(imp) if isinstance(imp,list) else imp)
    p,s,_=fit.capacity(slot)
    limit={'P':p,'S':s}
    if slot.startswith('Time-Lost_'):limit={'P':2,'S':2}
    if item['rarity']=='magic':limit={'P':1,'S':1}
    groups=defaultdict(list);separate=[];warnings=[];unresolved=[]
    for row in item['rows']:
        if row['kind']=='separate':
            separate.append(row['text']); continue
        tags=tuple(row['tags'])
        groups[tags].append(row['text'])
    candidates=[]
    if not item['explicit_boundary']:warnings.extend(item['warnings'])
    if len({tags for tags in groups if 'crafted' in tags})>1 or len({tags for tags in groups if 'desecrated' in tags})>1:
        warnings.append('The item may exceed the ordinary crafted or desecrated limit.')
    if b['status']!='ordinary':warnings.append('Ordinary availability of the base needs review.')
    elif not base_boundary(b,item['rows']):warnings.append('The listed implicit does not match the base.')
    if b['db_drop_level'] and item['ilvl']<int(b['db_drop_level']):warnings.append('Item below the ordinary drop level.')
    for tags,texts in groups.items():
        if set(tags)-{'crafted','desecrated','fractured'}:
            unresolved.extend(texts);continue
        opts,cut=matches(c,slot,item['ilvl'],texts,tags,limit)
        if cut:warnings.append('The possible tier combinations exceeded the search budget.')
        if not opts:unresolved.extend(texts)
        else:candidates.append(opts)
    readings=[]
    if candidates:
        for parts in product(*candidates):
            mods=[m for sub in parts for m in sub]
            if any(m['pool']=='normal' and (m['side'],m['family'],m['level'],m['name']) in pools.excludes(b['base_id']) for m in mods):continue
            used=Counter(m['side'] for m in mods)
            names=[k for m in mods for k in m['family'].split('/')]
            if len(set(names))!=len(names) or any(used[s]>limit[s] for s in used):continue
            if len(readings)==64:
                warnings.append('More than 64 readings. Check the named tiers.');break
            readings.append(sorted(mods,key=lambda x:x['side']))
    from stat_recovery import caveats
    warnings.extend(caveats(readings))
    if not readings and groups and not unresolved:warnings.append('No joint reading satisfies family and slot limits.')
    if not groups:warnings.append('No explicit modifiers could be identified.')
    return dict(base=b['name'],base_id=b['base_id'],slot=slot,level=item['ilvl'],rarity=item['rarity'],
                separate=separate,flags=item['flags'],readings=readings,unresolved=unresolved,
                warnings=warnings,complete=bool(readings and not warnings and not unresolved))

def describe(m):
    return m['name']+' · '+m['effect']


def bone(slot):
    kind=mark_class(slot)
    if kind in ('weapon','quiver'):return 'Preserved Jawbone'
    if kind in ('ring','amulet','belt'):return 'Preserved Collarbone'
    if kind=='armour':return 'Preserved Rib'
    return None


def direction(side,kind):
    return 'Omen of '+('Sinistral' if side=='P' else 'Dextral')+' '+kind


def route(c,data,mods):
    """Solve a source-preserving order. Return a partial order with explicit gaps if necessary."""
    base,level,slot=data['base'],data['level'],data['slot']
    ordinary=[m for m in mods if not m['tags']]
    frac=[m for m in mods if 'fractured' in m['tags']]
    well=[m for m in mods if 'desecrated' in m['tags']]
    craft=[m for m in mods if 'crafted' in m['tags']]
    flags=data['flags']
    from source_odds import Ledger,ONE
    odds=Ledger(c,data)
    cost=Counter(); steps=[]; gaps=[];links=[]
    def spend(name,count=1):
        cost[name]+=count
        if url(name) not in links:links.append(url(name))
    def state():
        return ' and '.join(str(counts[k])+' '+NAME[k]+('es' if counts[k]!=1 else '') for k in 'PS')
    def note(msg):
        steps.append(msg)
    def stop(msg):
        gaps.append(msg)
    counts=Counter()
    # A special source is never silently substituted by a numerically similar ordinary line.
    if any(len(m['tags'])>1 for m in mods):stop('Combined source tags on a single modifier need a separate order check.')
    if set(flags)-{'corrupted'}:stop('End state includes '+', '.join(flags)+'. Plan only the pre-state. Never spend on a locked item.')
    overlevel=any(m['level']>level for m in mods)
    if overlevel and any(m['level']>level and not m['tags'] for m in mods):stop('An ordinary tier is above item level.')
    if any(m['pool']=='bloodmark' for m in frac):stop('A Bloodmark result requires its own Bloodvial. Do not mix it with ordinary Forgemarks.')
    if not data['complete']:stop('Only a partial reading is available. Do not use this as a full sequence.')
    if gaps:
        return dict(title='Partial reconstruction',grade='Held experiment',start=f'{base} · item level {level}',
                    steps=['Resolve the item state and source restrictions before spending.'],materials={},shortfall={},
                    links=[],result=' · '.join(describe(m) for m in mods),source_mods=mods,gaps=gaps,risk=' '.join(gaps))
    if flags:stop('Rebuild on a different, uncorrupted base. Corruption can change the final modifiers.')
    if overlevel:stop('Source-specific level exception needed. Check eligibility on a spare first. Do not infer eligibility from the exported item.')
    if data['rarity']=='magic':
        if any(m['tags'] for m in mods):stop('The origin of a special magic modifier is unresolved.')
        start=f"Normal {base} · item level {level}"
        spend('Orb of Transmutation')
        note('Transmute. Keep only a hit on '+ ' or '.join(map(describe,mods))+'. Otherwise keep the miss separate and try a fresh base.')
        if len(mods)==1:odds.roll(len(steps),cost,mods[0],False)
        else:odds.add(len(steps),cost,'Either required modifier can land first.')
        if len(mods)>1:
            spend('Orb of Augmentation')
            note('Augment for the remaining modifier. Check the actual tier and restart on a fresh base on a miss.')
            odds.add(len(steps),cost,'The first roll determines the remaining target.')
    else:
        batch=len(frac)>1
        # Multiple fractures need a simultaneous source. Allocate replaceable slots,
        # never consume a kept modifier or re-mark a fractured item.
        desired=list(ordinary)+([] if batch else frac)
        desired.sort(key=lambda m:(m['side'], -m['level']))
        essence=craft[0] if craft else None
        exchange=essence and essence['pool']=='perfect_essence'
        upgrade=essence and essence['pool']=='essence'
        if essence and not (exchange or upgrade):stop('The crafted source has no verified application rule.')
        spare=[]
        if batch:
            for m in frac:
                spare.append(dict(name='Replaceable '+NAME[m['side']],side=m['side'],
                    effect='a disposable family outside all targets',tags=[],level=0))
        pending=desired+spare
        startmods=[]
        if exchange:
            # Build a rare with exactly one disposable line on the removal side.
            opp='P' if essence['side']=='S' else 'S'
            keep=[m for m in pending if m['side']==opp]
            if keep:
                startmods=[keep[0]]
                pending.remove(keep[0])
                counts[opp]+=1
            counts[essence['side']]+=1
            start=f"Magic {base} · item level {level}. "+('Keep '+describe(keep[0])+'. ' if keep else '')+'Use one expendable '+NAME[essence['side']]+' outside all target families. No prior craft.'
            for m in startmods:odds.hold(m)
            if len(keep)>=2:
                other=keep[1]
                spend('Regal Orb')
                note('Regal for '+describe(other)+'. Stop on any other outcome. A second '+NAME[essence['side']]+' would put the wrong line at risk.')
                counts[opp]+=1
                pending.remove(other)
                odds.roll(len(steps),cost,other,False)
            elif keep:
                start=start.replace('Magic ','Rare ',1)
                stop('This branch requires a pre-existing two-line rare. How to obtain it is not resolved.')
            else:stop('No safe opposite-side anchor for the replacement.')
            omen=direction(essence['side'],'Crystallisation')
            spend(omen);spend(essence['name'])
            note('Check for exactly one removable '+NAME[essence['side']]+'. Activate '+omen+' and apply '+essence['name']+' for '+essence['effect']+'. Stop if the reserved line is no longer disposable. Expected state · '+state()+'.')
            odds.hold(essence)
            odds.add(len(steps),cost,'Conditional on the sole removable line, a free crafted slot, no family conflict and legal currency use. The new tier is fixed.',ONE)
        else:
            for s in ('P','S'):
                chosen=next((m for m in pending if m['side']==s),None)
                if chosen:
                    pending.remove(chosen);counts[s]+=1;startmods.append(chosen)
            start=f"Magic {base} · item level {level}. Find together · "+' and '.join(map(describe,startmods))
            for m in startmods:odds.hold(m)
            if not startmods:stop('Starting magic state is not established.')
            if upgrade:
                spend(essence['name']);counts[essence['side']]+=1
                note('Apply '+essence['name']+' to the magic start. Check for '+essence['effect']+'. The tier does not fix the exact roll. Expected rare · '+state()+'.')
                odds.hold(essence)
                odds.add(len(steps),cost,'Fixed tier if the Essence is legal on this magic start.',ONE)
            elif pending:
                first=pending.pop(0)
                spend('Regal Orb');counts[first['side']]+=1
                note('Use a Regal Orb. This path needs '+describe(first)+'. If another required tier lands, replan around it. Otherwise stop. Expected rare · '+state()+'.')
                odds.roll(len(steps),cost,first,False)
            else:
                start=start.replace('Magic ','Rare ',1)
                stop('Requires an existing rare precursor. The ordinary opening is not established.')
        for m in pending:
            side=m['side'];other='P' if side=='S' else 'S'
            opener=''
            if counts[other]<3:
                omen=direction(side,'Exaltation');spend(omen);opener='Activate '+omen+' and '
            spend('Exalted Orb');counts[side]+=1
            note(opener+'use an Exalted Orb for '+describe(m)+'. Expected · '+state()+'. Stop on a miss. An unwanted tier blocks the family.')
            odds.roll(len(steps),cost,m,True)
        for m in well:
            material=bone(slot)
            if not material:
                stop('Desecration material for this class is unresolved.');continue
            side=m['side'];other='P' if side=='S' else 'S'
            if counts[side]>=3 or sum(counts.values())>=6:
                stop('No safe slot for Desecration. A full item risks random loss.');continue
            omen=direction(side,'Necromancy') if counts[other]<3 else None
            if omen:spend(omen)
            spend(material);counts[side]+=1
            note(('Activate '+omen+' first. ' if omen else 'The opposite side is full. ')+'Use '+material+' for the open '+NAME[side]+'. At the Well of Souls look for '+describe(m)+'. The side is constrained, the choices are random. Stop if absent.')
            odds.add(len(steps),cost,'Open side constrained. No validated distribution for the Well choices.')
            note('Optional retry loop. Omen of Abyssal Echoes gives one reroll of reveal options when active before revealing. If no option works, confirm a disposable choice. Omen of Light with an Orb of Annulment targets the desecrated line. Confirm the slot reopened and repeat the bone step. Never use a plain annulment here.')
            links.extend(map(url,['Omen of Abyssal Echoes','Omen of Light','Desecrated Modifiers']))
        if batch:
            links.append(url('Forgemarks'))
            selected=[]
            for m in frac:
                try:checks=evidence(c,slot,level,m['side'],m['family'],m['level'])
                except (ValueError,AttributeError):checks=[]
                ok=[v for v in checks if v['result']=='meets floor only']
                conditional=[v for v in checks if v['result']=='family exception unresolved']
                if not ok and not conditional:
                    stop('No eligible replacement mark established for '+describe(m)+'.');continue
                choice=(ok or conditional)[0]
                spend(choice['mark'])
                suffix='' if ok else ' (below-floor family exception unresolved)'
                selected.append(choice['mark']+' on one disposable '+NAME[m['side']]+' → '+describe(m)+suffix)
                if not ok:stop('Family exception needed for '+m['name']+'. The tier and simultaneous reveal are unverified.')
            if selected:
                note('Research only. On an unfractured spare, the proposed batch is '+' / '.join(selected)+'. Place all marks before a single Reforge. Replacements are random. Verify every retained line. Stop on any miss because the fracture blocks another pass.')
                odds.add(len(steps),cost,'Replacement weights and interactions between marks are unresolved.')
            stop('Multiple marked replacements and safety of unmarked lines need game evidence. No deterministic multi-fracture claim.')
        elif frac:
            links.append(url('Fractured Modifiers'))
            if len(desired)>=4:
                spend('Fracturing Orb')
                note('Only if four or more modifiers are confirmed fracturable, consider one Fracturing Orb on a spare. Desired lock · '+describe(frac[0])+'. The selection is random. A different lock ends this source match. Keep a functional item rather than rerolling a locked line.')
                odds.add(len(steps),cost,'The selection weights among eligible modifiers are unknown.')
            else:stop('Fewer than four clearly fracturable ordinary lines. Source requires a pre-fractured start or an independently checked mark path.')
        if counts!=Counter(m['side'] for m in mods):stop('The projected slot counts do not cover every requested modifier.')
    if flags:note('Corrupted finish. The original pre-corruption stats and outcome are unknown. Stop before risking this item.')
    if data['separate']:note('Check implicits and socket effects separately · '+' / '.join(data['separate'])+'. Their acquisition and activation are outside the affix cost.')
    result=' · '.join(describe(m) for m in mods)
    return dict(title='Source-preserving order' if not gaps else 'Partial reconstruction',
                grade='Held experiment',start=start,steps=steps,materials=dict(cost),shortfall={},
                links=list(dict.fromkeys(links)),result=result,source_mods=mods,gaps=gaps,ledger=odds.report(gaps),
                risk=' '.join(gaps+['This is a possible order. Exact rolls, starting-item frequency and special-source odds are unknown. Material counts exclude retries.']))
