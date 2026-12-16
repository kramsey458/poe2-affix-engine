"""Recover affix groups without erasing source tags. Explicit items only."""
from collections import Counter, defaultdict
from itertools import product
from functools import lru_cache
from pathlib import Path
import json,re
import base_pools as pools
import affix_fit as fit
from item_reader import read_item,base_boundary,base_boundary_granted_skill,implicit_matches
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


def _strict(c,slot,level,texts,tags,capacity,full_replacement=False):
    # A normal tier may also be a Well choice. A source and a tier pool are distinct.
    import legacy
    pools=['normal']
    if 'crafted' in tags:pools=['essence','perfect_essence','liquid']
    elif 'desecrated' in tags:pools.append('desecrated')
    elif 'fractured' in tags:pools.append('bloodmark')
    rows=[];tiers=defaultdict(set)
    for pool in pools:
        for row in c.execute("select distinct side, family, level,name,effect,source from "+legacy.table()+" where slot=? and pool=? and side in ('P','S') and effect!='' and family!=''",(slot,pool)):
            r=dict(row)
            if pool=='normal':
                tiers[r['family'],fit.parse_effect(r['effect'])[0]].add(r['level'])
            if pool=='normal' and r['level']>level and 'fractured' not in tags:continue
            if 'of the Infinite' in r['name'] and r['family'] in ('Strength','Dexterity','Intelligence'):
                r['effect']=r['effect'].replace('Strength, Dexterity or Intelligence',r['family'])
            if pool=='essence' and 'of Enhancement' in r['name']:
                defence=slot.split('_')[-1]
                if slot.endswith('_str_dex_int'):defence=None
                elif slot.endswith('_dex_int'): defence='Evasion and Energy Shield'
                elif slot.endswith('_str_int'): defence='Armour and Energy Shield'
                elif slot.endswith('_str_dex'): defence='Armour and Evasion'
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
        if not full_replacement and ('crafted' in tags or 'desecrated' in tags) and len(sol)!=1:continue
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


@lru_cache(None)
def conversions():
    table=json.loads((ROOT/'data/armour-runeforging.json').read_text(encoding='utf8'))
    return table['rows'] if table.get('patch')=='1.0.0b' else {}


# Reader remarks that say what an item holds. They never mean the lines were read wrongly.
ADVISORY=('Crafted modifier present','Fracture present','Some lines have no single-record',
          'At least one literal tier is above item level','Exporter rune line matches a pre-1.0.0',
          'Confirm the native or triggered Grants Skill','Enchant line read as a recorded corruption outcome',
          'Special item state','Several bases share this name','Below ordinary base drop level',
          'Built in the Path of Building item crafter','Base is special or unaudited')
BOUNDARY='Uncertain explicit line boundary'
ADOPT=3   # a modifier has at most four lines


def read(c,text,base_id=None,era='auto'):
    """Read under the 1.0.0b tables. An item they cannot read whole is also read under the pre-1.0 tables.

    The better reading wins: complete first, then a matching base implicit, then fewer unread lines.
    A tie keeps 1.0.0b, and so does an item that carries the 1.0.0b implicit of its base and not the
    pre-1.0 one. A pre-1.0 reading carries 'era' and says what 1.0.0b changed.
    era='now' reads the 1.0.0b tables only. era='old' reads the pre-1.0 tables only."""
    import legacy
    if era=='old':
        if not legacy.available(c):raise ValueError('The pre-1.0 tables are not built. Run python tools/build.py.')
        with legacy.use():return _read(c,text,None)
    if era=='now':return _read(c,text,base_id)
    try:
        now=_read(c,text,base_id)
    except ValueError as err:
        if 'Ambiguous base' in str(err) or not legacy.available(c):raise
        with legacy.use():
            try:return _read(c,text,None)
            except ValueError:raise err from None
    if now['complete'] and now['implicit_ok'] or not legacy.available(c):return now
    with legacy.use():
        try:old=_read(c,text,None)
        except ValueError:return now
    # An item with the 1.0.0b implicit of its base is a 1.0.0b item, whatever else the old tables fit.
    if now['implicit_ok'] and not old['implicit_ok']:return now
    score=lambda d:(d['complete'],d['implicit_ok'],-len(d['unresolved']),bool(d['readings']))
    return old if score(old)>score(now) else now


def _solve(c,item,slot,limit,rows,all_well,clash):
    """(groups, candidates, unresolved, cut) for explicit rows [(text, tags)] grouped by their tags.

    clash collects unresolved lines that each read alone but not as a set."""
    groups=defaultdict(list)
    for text,tags in rows:groups[tags].append(text)
    candidates=[];unresolved=[];cut_any=False
    for tags,texts in groups.items():
        if set(tags)-{'crafted','desecrated','fractured'}:
            unresolved.extend(texts);continue
        opts,cut=matches(c,slot,item['ilvl'],texts,tags,limit)
        if all_well and not opts and not cut:
            # A full replacement is a single action, not six sequential bones.
            opts,cut=_strict(c,slot,item['ilvl'],texts,tags,limit,full_replacement=True)
            opts=[mods for mods in opts if len(mods)>1]
        cut_any=cut_any or cut
        if not opts and not cut and 1<len(texts)<=14:
            # One line that nothing gives must not hide the lines around it. Only when it is the one
            # line whose removal lets the others read: two such lines leave the group unread.
            from stat_recovery import blockers
            alone=blockers(c,slot,item['ilvl'],texts,tags,limit)
            if len(alone)==1 and texts.count(alone[0])==1:
                rest=[t for t in texts if t!=alone[0]]
                opts,cut=matches(c,slot,item['ilvl'],rest,tags,limit)
                if opts and not cut:
                    unresolved.append(alone[0]);candidates.append(opts);continue
                opts=[]
        if not opts:
            unresolved.extend(texts)
            # Lines that each fit a modifier alone are not unknown stats. They do not fit together.
            if 1<len(texts)<=8 and not cut and all(matches(c,slot,item['ilvl'],[t],tags,limit)[0] for t in texts):
                clash.extend(texts)
        else:candidates.append(opts)
    return groups,candidates,unresolved,cut_any


def _join(b,limit,candidates,warnings):
    import legacy
    readings=[]
    for parts in product(*candidates):
        mods=[m for sub in parts for m in sub]
        if not legacy.active() and any(m['pool']=='normal' and (m['side'],m['family'],m['level'],m['name']) in pools.excludes(b['base_id']) for m in mods):continue
        used=Counter(m['side'] for m in mods)
        names=[k for m in mods for k in m['family'].split('/')]
        if len(set(names))!=len(names) or any(used[s]>limit[s] for s in used):continue
        if len(readings)==64:
            warnings.append('More than 64 readings. Check the named tiers.');break
        readings.append(sorted(mods,key=lambda x:x['side']))
    return readings


def _adoptions(rows):
    """Row sets where untagged lines right above a tagged line take its tag, fewest lines first.

    poe.ninja's Copy text writes a modifier of several lines with the tag on its last line only."""
    heads=[i for i,(_,tags) in enumerate(rows) if tags and (i==0 or rows[i-1][1]!=tags)]
    spans=[]
    for i in heads:
        room=0
        while room<ADOPT and i-room-1>=0 and not rows[i-room-1][1]:room+=1
        spans.append(range(room+1))
    out=[]
    for combo in product(*spans):
        if not any(combo):continue
        taken={}
        for i,n in zip(heads,combo):
            for k in range(i-n,i):taken[k]=rows[i][1]
        if len(taken)!=sum(combo):continue
        out.append((sum(combo),[(text,taken.get(k,tags)) for k,(text,tags) in enumerate(rows)],
                    [(rows[k][0],rows[i][0]) for i,n in zip(heads,combo) for k in range(i-n,i)]))
    out.sort(key=lambda v:v[0])
    return out[:24]


def _header(text,key):
    found=re.findall(r'(?im)^\s*'+key+r':[ \t]*(.+?)\s*$',text)
    return found[0] if len(found)==1 else None


def _sockets(c,slot,item,text):
    """Each socketed line with the socketables of this class that give it. Names come from the export when it has them."""
    import legacy
    from reverse import counted,parse,same_shape
    named=[s.strip() for s in re.findall(r'(?im)^\s*Rune:[ \t]*(.+?)\s*$',text)]
    out=[]
    for row in item['rows']:
        if row['kind']!='separate' or 'rune' not in row['tags']:continue
        bonded=bool(re.match(r'Bonded: *',row['text'],re.I))
        line=re.sub(r'^Bonded: *','',row['text'],flags=re.I)
        shape,values=parse(counted(line))
        names=[]
        for name,effect in c.execute('select distinct name,effect from '+legacy.table()+' where slot=? and pool=? order by name',
                                     (slot,'bonded' if bonded else 'socketable')):
            actual,bounds=parse(counted(effect or ''))
            if len(bounds)!=len(values) or not same_shape(actual,shape,[v for v,_ in values]):continue
            if any(all(min(lo,hi)*n<=v<=max(lo,hi)*n for (lo,hi),(v,_) in zip(bounds,values)) for n in range(1,7)):
                if name not in names:names.append(name)
        out.append(dict(text=row['text'],bonded=bonded,known=row['text'] not in item['checks']['runes'],
                        names=[n for n in names if n in named] or names[:4]))
    return out


def _read(c,text,base_id=None):
    import legacy
    old=legacy.active()
    item=read_item(c,text,base_id)
    slot=item['slot'];b=item['base'];checks=item['checks']
    audit=records().get(b['base_id'])
    if audit and b['status'] is None:
        imp=audit.get('implicit_text') or []
        b.update(status=audit['status'],db_drop_level=audit.get('drop_level'),
                 db_implicit=' / '.join(imp) if isinstance(imp,list) else imp)
    p,s,_=fit.capacity(slot)
    limit={'P':p,'S':s}
    if slot.startswith('Time-Lost_'):limit={'P':2,'S':2}
    if item['rarity']=='magic':limit={'P':1,'S':1}
    separate=[r['text'] for r in item['rows'] if r['kind']=='separate']
    rows=[(r['text'],tuple(r['tags'])) for r in item['rows'] if r['kind']!='separate']
    tagsets={tags for _,tags in rows}
    warnings=[];notes=[]
    all_well=(item['rarity']=='rare' and item['flags']==['corrupted'] and
              tagsets=={('desecrated',)} and len(rows)>1)
    # The lines are delimited when the item states its own implicit count or tags. A base implicit or a
    # socketed effect that differs from the record is then a remark on the base, not on the affixes.
    declared=checks['lines'] and not checks['unsafe']
    if not item['explicit_boundary'] and not declared:
        reasons=[w for w in item['warnings'] if not w.startswith(ADVISORY)
                 and w!='The implicit lines do not match the base. Check the implicit count before planning.']
        if any(not w.startswith(BOUNDARY) for w in reasons):reasons=[w for w in reasons if not w.startswith(BOUNDARY)]
        warnings.extend(reasons)
    elif checks['runes']:
        notes.append('Socketed effect not in the recorded list for this class: '+' / '.join(checks['runes'])+
                     '. It is shown as pasted. The explicit modifiers do not depend on it.')
    if item['rarity'] not in ('rare','magic'):warnings.append('Only rare or magic equipment is supported.')
    if item['rarity']=='magic' and any(tagsets):warnings.append('A tagged magic line has no established application sequence.')
    if any(len(tags)>1 for tags in tagsets):warnings.append('Multiple source tags share a line. Verify the source order.')
    if any(w.startswith('Built in the Path') for w in item['warnings']):warnings.append('Simulated item. Ordinary acquisition is unconfirmed.')
    conversion=None if old else conversions().get(b['base_id'])
    base_conditions=[]
    for w in item['warnings']:
        if w.startswith(('Exporter rune line matches a pre-1.0.0', 'Confirm the native or triggered Grants Skill')):
            base_conditions.append(w)
    if conversion and item['ilvl']<conversion['level']:
        base_conditions.append(f"Item level {item['ilvl']} is below the source armour drop level ({conversion['level']}). Confirm how to obtain this base at this item level.")
    implicit_ok=True
    if b['status']!='ordinary' and not conversion:
        if base_boundary(dict(b,status='ordinary'),item['rows']) or base_boundary_granted_skill(b,item['rows']):
            base_conditions.append(f"Special base ({b['name']}). Ordinary drop availability is unconfirmed; confirm how to acquire this base before crafting.")
        else:
            warnings.append('Ordinary availability of the base needs review.')
    elif not base_boundary(dict(b,status='ordinary') if conversion else b,item['rows']) and not base_boundary_granted_skill(b,item['rows']):
        implicit_ok=False
        recorded=b['db_implicit'] or 'no implicit'
        # Catalyst quality scales the implicit of a ring, amulet or belt and its modifiers alike. There an
        # implicit off the record puts every tier below in doubt. On other classes it is a remark on the base.
        scaled=mark_class(slot) in ('ring','amulet','belt')
        if declared and checks['implicit_count'] and not scaled:
            notes.append(f"The implicit line differs from the recorded {b['name']} implicit ({recorded}). "
                         'The explicit modifiers are read from the lines the item marks as explicit.')
        elif scaled and checks['implicit_count']:
            warnings.append(f"The implicit does not match {b['name']} (recorded: {recorded}). Catalyst quality scales the implicit "
                            'and the modifiers alike, so the tiers below are not certain.')
        else:
            warnings.append(f"The implicit lines do not match {b['name']} (recorded: {recorded}). Check which lines are implicit.")
    if b['db_drop_level'] and item['ilvl']<int(b['db_drop_level']):
        base_conditions.append(f"Item level {item['ilvl']} is below the recorded ordinary drop level ({b['db_drop_level']}) for {b['name']}. Confirm how to acquire this base at this item level.")
    clash=[]
    groups,candidates,unresolved,cut=_solve(c,item,slot,limit,rows,all_well,clash)
    readings=_join(b,limit,candidates,warnings) if candidates else []
    if (unresolved or not readings) and any(tagsets) and not warnings:
        for _,trial,pairs in _adoptions(rows):
            g2,c2,u2,cut2=_solve(c,item,slot,limit,trial,False,[])
            if u2 or not c2:continue
            r2=_join(b,limit,c2,[])
            if r2:
                groups,candidates,unresolved,cut,readings,rows=g2,c2,u2,cut2,r2,trial
                clash=[]
                notes.append('The pasted text tags only the last line of a modifier with several lines. Read as one modifier: '+
                             ' · '.join(f'{first} + {last}' for first,last in pairs)+'.')
                break
    tagsets={tags for _,tags in rows}
    if len({tags for tags in tagsets if 'crafted' in tags})>1 or len({tags for tags in tagsets if 'desecrated' in tags})>1:
        warnings.append('The item may exceed the ordinary crafted or desecrated limit.')
    if cut:warnings.append('The possible tier combinations exceeded the search budget.')
    from stat_recovery import caveats
    warnings.extend(caveats(readings))
    if not readings and groups and not unresolved:warnings.append('No joint reading satisfies family and slot limits.')
    if not groups:warnings.append('No explicit modifiers could be identified.')
    warnings=list(dict.fromkeys(warnings))
    data=dict(base=b['name'],base_id=b['base_id'],slot=slot,level=item['ilvl'],rarity=item['rarity'],
                corruption_effects=[r['text'] for r in item['rows'] if 'enchant' in r['tags'] and 'rune' not in r['tags']
                                    and r['kind']=='separate' and 'corrupted' in item['flags']],
                resolved_by=b.get('resolved_by'),conversion=conversion,plain=groups.get((),[]) if len(groups)==1 else [],separate=separate,flags=item['flags'],readings=readings,unresolved=unresolved,
                warnings=warnings,notes=notes,conditions=base_conditions,implicit_ok=implicit_ok,
                clash=[t for t in clash if t in unresolved],
                complete=bool(readings and not warnings and not unresolved))
    quality=re.search(r'\d+',_header(text,'Quality') or '')
    sockets=_header(text,'Sockets')
    data['build']=dict(
        quality=int(quality[0]) if quality else None,
        sockets=len(re.findall(r'[A-Za-z]',sockets)) if sockets else None,
        socketed=_sockets(c,slot,item,text),
        implicits=[r['text'] for r in item['rows'] if r['kind']=='separate' and not {'rune','enchant'}&set(r['tags'])],
        enchants=[r['text'] for r in item['rows'] if r['kind']=='separate' and 'enchant' in r['tags'] and 'rune' not in r['tags']])
    if old:
        changes=legacy.base_changes(c,b)
        for mods in readings:
            for m in mods:
                diff=legacy.compare(c,slot,m)
                if diff:
                    m['legacy']=diff
                    if diff['text'] not in changes:changes.append(diff['text'])
        data['era']=dict(legacy.era(),changes=changes,base=b.get('legacy'))
    return data

def describe(m):
    if m.get('minimum') and m.get('pool')=='normal':
        return f"T{m['tier']} or better ({m['name']} · {m['effect']} at the minimum)"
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
    conversion=data.get('conversion')
    if conversion and data['complete']:
        result=route(c,dict(data,conversion=None),mods)
        result['start']='Prepare '+conversion['base']+' at item level '+str(level)+' with '+str(conversion['verisium'])+' Verisium at the Runeforging bench. Verify the base, rarity and item level before chasing any modifiers. Required start after conversion · '+result['start']
        result['materials']['Verisium']=conversion['verisium']
        if 'start_info' in result:
            result['start_info']['conversion']=conversion
        result['links'].append(url('Runeforging'))
        result['risk']='Runeforged armour is a conversion. The listed price covers one base. Obtaining the starting modifiers after conversion is extra. '+result['risk']
        return result
    ordinary=[m for m in mods if not m['tags']]
    frac=[m for m in mods if 'fractured' in m['tags']]
    well=[m for m in mods if 'desecrated' in m['tags']]
    craft=[m for m in mods if 'crafted' in m['tags']]
    flags=data['flags']
    from source_odds import Ledger,ONE
    odds=Ledger(c,data)
    odds.protected={f for m in mods for f in m['family'].split('/')}
    cost=Counter(); steps=[]; gaps=[];links=[];conditions=list(data.get('conditions') or [])
    def spend(name,count=1):
        cost[name]+=count
        if url(name) not in links:links.append(url(name))
    def state():
        return ' and '.join(str(counts[k])+' '+NAME[k]+('es' if counts[k]!=1 else '') for k in 'PS')
    # Keep the original recipe for export. Attach the actual targets while they
    # are known, including lower-tier precursors and disposable placeholders.
    actions=[]
    def note(msg, kind='check', targets=(), **details):
        steps.append(msg)
        actions.append(dict(step=len(steps),kind=kind,targets=list(targets),**details))
    def stop(msg):
        gaps.append(msg)
    counts=Counter()
    # A special source is never silently substituted by a numerically similar ordinary line.
    if any(len(m['tags'])>1 for m in mods):stop('Combined source tags on a single modifier need a separate order check.')
    if set(flags)-{'corrupted'}:stop('End state includes '+', '.join(flags)+'. Plan only the pre-state. Never spend on a locked item.')
    overlevel=any(m['level']>level for m in mods)
    if overlevel and any(m['level']>level and not m['tags'] for m in mods):stop('An ordinary tier is above item level.')
    blood=[m for m in frac if m['pool']=='bloodmark']
    vial=None
    if blood:
        vials=[name for name,classes in c.execute("SELECT name,classes FROM league_materials WHERE operation='blood'")
               if mark_class(slot) in classes.split()]
        if len(frac)!=1 or len(vials)!=1 or blood[0]['side']!='S' or data['rarity']!='rare':
            stop('No unique Bloodvial sequence established. Do not mix Bloodmarks with ordinary Forgemarks.')
        else:vial=vials[0]
    for line in data.get('corruption_effects',[]):
        if not any(effect and implicit_matches(effect,line) for (effect,) in c.execute(
                "SELECT effect FROM game_data WHERE slot=? AND pool='corrupted'",(slot,))):
            orb={'weapon':'Yaomac','quiver':'Yaomac','armour':'Kopec',
                 'ring':'Kamasa','amulet':'Kamasa','belt':'Kamasa'}.get(mark_class(slot))
            need=(orb+"'s Orb of Sacrifice removes a random modifier. Its precursor and loss are unresolved."
                  if orb else 'The upgrade and its precursor are unresolved.')
            stop('A single Vaal Orb cannot explain the upgraded enchantment '+line+'. '+need)
            links.append(url('Corrupted Items'))
    if not data['complete']:stop('Only a partial reading is available. Do not use this as a full sequence.')
    if gaps:
        return dict(title='Partial reconstruction',grade='Held experiment',start=f'{base} · item level {level}',
                    steps=['Resolve the item state and source restrictions before spending.'],materials={},shortfall={},
                    links=links,result=' · '.join(describe(m) for m in mods),source_mods=mods,gaps=gaps,risk=' '.join(gaps))
    if len(well)==len(mods)>1 and flags==['corrupted'] and bone(slot):
        material=bone(slot)
        spend('Omen of Putrefaction');spend(material)
        note('Use only a spare, uncorrupted rare with no prior Desecration or fracture. Every explicit modifier is at risk.')
        note('Activate Omen of Putrefaction and use '+material+'. It replaces the entire set and corrupts the base. Up to six unrevealed modifiers can result.', 'replace_all', mods)
        odds.add(len(steps),cost,'Number and distribution of unrevealed modifiers are unknown.')
        note('At the Well of Souls, check the count, families and tiers against the target. Keep only a matching result. A miss requires another base, not an Annulment.')
        return dict(title='Full Desecration · destructive',grade='Experiment · irreversible',start=f'Spare rare {base} · item level {level}',
                    steps=steps,materials=dict(cost),shortfall={},links=links+[url('Omen')],result=' · '.join(map(describe,mods)),
                    actions=actions,source_mods=mods,gaps=[],ledger=odds.report([]),risk='Total replacement. The count, options, values and chance of success are unknown. This explains the combination of tags, not its history.')
    if flags and data['rarity']=='rare':
        # Conditional terminal transition. The supplied item itself cannot be edited.
        # If all its explicit tiers already fit, isolate the unknown survival event.
        pre=route(c,dict(data,flags=[],separate=[]),mods)
        if pre.get('ledger') and not pre.get('gaps') and pre['ledger'].get('finish'):
            enchants=data.get('corruption_effects',[])
            text='Corruption experiment only. Start with a fresh uncorrupted spare. Required outcome: retain every explicit tier'
            text+=(' and gain '+' / '.join(enchants) if enchants else '')+'. No matching result is guaranteed. Never risk an equipped item.'
            if pre.get('upgrade_batch'):
                text='Two unverified outcomes. Stop unless the bench first produces the exact fractured tiers and keeps all other targets. '+text
            pre['title']='Corruption last · survival unknown'
            pre['grade']='Experiment · irreversible'
            pre['corruption']=True
            pre['start']='Uncorrupted spare only. '+pre['start']
            pre['risk']=text+' The pasted item cannot be modified. The original precursor is unknown. '+pre['risk']
            pre['steps'].append('On the matching spare only, a Vaal Orb would corrupt it. '+text)
            index=len(pre['steps'])
            pre['actions'].append(dict(step=index,kind='corrupt',targets=[],enchants=enchants))
            pre['materials']['Vaal Orb']=1
            pre['links'].append(url('Vaal Orb'))
            upper=pre['ledger']['finish']['hi']
            pre['ledger']['steps'].append(dict(step=index,materials={'Vaal Orb':1},basis=text,
                    chance=dict(lo=0,hi=1),cumulative=dict(lo=0,hi=upper),given_side=None))
            pre['ledger'].update(finish=dict(lo=0,hi=upper),costs=None)
            if data['separate']:
                pre['steps'].append('Check sockets and implicit effects separately. Their costs are excluded.')
                pre['actions'].append(dict(step=index+1,kind='separate',targets=[],lines=data['separate']))
            return pre
    if flags:stop('Rebuild on a different, uncorrupted base. Corruption can change the final modifiers.')
    if overlevel and frac and all(m['level']<=level or 'fractured' in m['tags'] for m in mods):
        from level_forge import predecessors,instructions
        match=predecessors(c,slot,data['base_id'],level,frac)
        if match and data['rarity']=='rare':
            lower=ordinary+well+craft+[src for src,dest in match['pairs']]
            a=route(c,dict(data,flags=[],separate=[]),lower)
            if not a['gaps']:
                a['source_mods']=mods
                a['title']='Upgrading Forgemark · one tier beyond the base'
                a['materials'][match['mark']]=len(frac)
                for src,dest in match['pairs']:
                    a['actions'].append(dict(step=len(a['actions'])+1,kind='upgrade_mark',
                                              targets=[dest],precursor=src,materials={match['mark']:1}))
                a['steps'].extend(instructions(match))
                a['actions'].append(dict(step=len(a['steps']),kind='reforge',targets=frac))
                a['links'].append(match['link'])
                a['result']=' · '.join(describe(m) for m in mods)
                a['risk']='A lower tier fits this item level. The proposed one-pass upgrade explains the higher fractured line, but this specific bench result is unverified. '+a['risk']
                # Treat all pending marks and their single reveal as one random
                # event. The materials are consumed before the result is known.
                a['upgrade_batch']=True
                high=a['ledger']['finish']['hi']
                a['ledger'].update(finish=dict(lo=0,hi=high),costs=None)
                a['ledger']['steps'].append(dict(step=len(a['steps']),chance=dict(lo=0,hi=1),
                    materials={match['mark']:len(frac)},cumulative=dict(lo=0,hi=high),given_side=None,
                    basis='All marks must be placed first. Upgrading across the item level and preserving the other lines are hypotheses.'))
                if data['separate']:
                    a['steps'].append('Check implicit and socket effects separately after the reforge.')
                    a['actions'].append(dict(step=len(a['steps']),kind='separate',targets=[],lines=data['separate']))
                return a
        return dict(title='No verified upgrade path',grade='Held experiment',start=f'{base} · item level {level}',
                    steps=['The target fracture is above item level. No safe one-tier precursor was established.'],materials={},shortfall={},
                    links=[],result=' · '.join(describe(m) for m in mods),source_mods=mods,gaps=['Level exception'],risk='Do not roll the target as an ordinary modifier at this level.')
    if overlevel:
        high=[m for m in mods if m['level']>level]
        if high and all((m['tags']==['crafted'] and m['pool']=='essence') or
                        (m['tags']==['desecrated'] and m['pool']=='desecrated') for m in high):
            conditions.append('Check source eligibility first. '+', '.join(
                m['name']+' (modifier level '+str(m['level'])+')' for m in high)+
                ' exceeds item level '+str(level)+'. This projection requires the special source to work at this level. '
                'Confirm on a spare before spending. The export alone cannot establish the rule.')
        else:
            stop('Source-specific level exception needed. Check eligibility on a spare first. Do not infer eligibility from the exported item.')
    startmods=[]
    start_rarity="Normal" if data["rarity"]=="magic" else "Magic"
    disposable=None
    if data['rarity']=='magic':
        if any(m['tags'] for m in mods):stop('The origin of a special magic modifier is unresolved.')
        start=f"Normal {base} · item level {level}"
        spend('Orb of Transmutation')
        note('Transmute. Keep only a hit on '+ ' or '.join(map(describe,mods))+'. Otherwise keep the miss separate and try a fresh base.', 'transmute', mods, materials={'Orb of Transmutation':1})
        if len(mods)==1:odds.roll(len(steps),cost,mods[0],False)
        else:odds.add(len(steps),cost,'Either required modifier can land first.')
        if len(mods)>1:
            spend('Orb of Augmentation')
            note('Augment for the remaining modifier. Check the actual tier and restart on a fresh base on a miss.', 'augment', mods, materials={'Orb of Augmentation':1})
            odds.add(len(steps),cost,'The first roll determines the remaining target.')
    else:
        from forge_path import batch as bench_plan, compatible_filler
        marks=bench_plan(c,data,frac) if frac and not vial and (len(frac)>1 or len(ordinary)+len(frac)<4) else None
        batch=len(frac)>1 or bool(vial) or bool(marks)
        # Multiple fractures need a simultaneous source. Allocate replaceable slots,
        # never consume a kept modifier or re-mark a fractured item.
        desired=list(ordinary)+([] if batch else frac)
        # Changing the acceptance threshold must not move a roll onto the starting base.
        desired.sort(key=lambda m:(m['side'], -m.get('original_level',m['level'])))
        essence=craft[0] if craft else None
        exchange=essence and essence['pool']=='perfect_essence'
        upgrade=essence and essence['pool']=='essence'
        if essence and not (exchange or upgrade):stop('The crafted source has no verified application rule.')
        spare=[]
        if batch:
            examples={s:compatible_filler(c,data,mods,s) for s in 'PS'}
            for m in frac:
                example=next(examples[m['side']],None)
                if not example:stop('No independent filler family is available on this side.')
                desc='Any distinct family outside the targets'
                if example:desc+=' · for example '+example[1]+' '+example[2]
                spare.append(dict(name='Replaceable '+NAME[m['side']],side=m['side'],
                    effect=desc,tags=[],level=0,filler=True))
        pending=desired+spare
        if exchange:
            disposable=essence['side']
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
                note('Regal for '+describe(other)+'. Stop on any other outcome. A second '+NAME[essence['side']]+' would put the wrong line at risk.', 'reserved_regal', [other], reserved=disposable)
                counts[opp]+=1
                pending.remove(other)
                odds.roll(len(steps),cost,other,False)
            elif keep:
                start_rarity='Rare'
                start=start.replace('Magic ','Rare ',1)
                stop('This branch requires a pre-existing two-line rare. How to obtain it is not resolved.')
            else:stop('No safe opposite-side anchor for the replacement.')
            omen=direction(essence['side'],'Crystallisation')
            spend(omen);spend(essence['name'])
            note('Check for exactly one removable '+NAME[essence['side']]+'. Activate '+omen+' and apply '+essence['name']+' for '+essence['effect']+'. Stop if the reserved line is no longer disposable. Expected state · '+state()+'.', 'exchange', [essence], after=state(), reserved=disposable)
            odds.hold(essence)
            if 'of the Infinite' in essence['name']:
                odds.add(len(steps),cost,'The replacement attribute is random. Stop on a different attribute.')
            else:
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
                note('Apply '+essence['name']+' to the magic start. Check for '+essence['effect']+'. The tier does not fix the exact roll. Expected rare · '+state()+'.', 'essence', [essence], after=state())
                odds.hold(essence)
                if 'of the Infinite' in essence['name']:
                    odds.add(len(steps),cost,'The Essence picks an attribute. The desired attribute is not assured.')
                    note('Stop if the wrong attribute is added. The crafted slot is spent.')
                else:odds.add(len(steps),cost,'Fixed tier if the Essence is legal on this magic start.',ONE)
            elif pending:
                first=pending.pop(0)
                spend('Regal Orb');counts[first['side']]+=1
                note('Use a Regal Orb. This path needs '+describe(first)+'. If another required tier lands, replan around it. Otherwise stop. Expected rare · '+state()+'.', 'regal', [first], after=state())
                odds.roll(len(steps),cost,first,False)
            else:
                start_rarity='Rare'
                start=start.replace('Magic ','Rare ',1)
                stop('Requires an existing rare precursor. The ordinary opening is not established.')
        for m in pending:
            side=m['side'];other='P' if side=='S' else 'S'
            opener=''
            if counts[other]<3:
                omen=direction(side,'Exaltation');spend(omen);opener='Activate '+omen+' and '
            spend('Exalted Orb');counts[side]+=1
            note(opener+'use an Exalted Orb for '+describe(m)+'. Expected · '+state()+'. Stop on a miss. An unwanted tier blocks the family.', 'exalt', [m], after=state())
            odds.roll(len(steps),cost,m,True)
        if frac and not batch:
            links.append(url('Fractured Modifiers'))
            if len(desired)>=4:
                spend('Fracturing Orb')
                if well:note('Before spending on the fracture, verify the bone works on a fractured spare. This order relies on keeping the fracture through Desecration.')
                note('Only if four or more modifiers are confirmed fracturable, consider one Fracturing Orb on a spare. Desired lock · '+describe(frac[0])+'. The selection is random. A different lock ends this source match. Keep a functional item rather than rerolling a locked line.', 'fracture', frac)
                odds.add(len(steps),cost,'The selection weights among eligible modifiers are unknown.')
                if not craft:
                    odds.lines[-1]['scenario']=dict(p=1/len(desired),
                        assumption='Equal fracture chance for each of '+str(len(desired))+' eligible modifiers')
            else:stop('Fewer than four clearly fracturable ordinary lines. Source requires a pre-fractured start or an independently checked mark path.')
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
            note(('Activate '+omen+' first. ' if omen else 'The opposite side is full. ')+'Use '+material+' for the open '+NAME[side]+'. At the Well of Souls, optionally activate Omen of Abyssal Echoes before revealing for one reroll (extra cost). Look for '+describe(m)+'. The intended side is constrained. The choices are random. Stop if absent.', 'well', [m], after=state())
            odds.add(len(steps),cost,'Open side constrained. No validated distribution for the Well choices.')
            if slot=='Rings':odds.ring_window(m)
            note('Optional retry loop. Omen of Abyssal Echoes gives one reroll of reveal options when active before revealing. If no option works, confirm a disposable choice. Omen of Light with an Orb of Annulment targets the desecrated line. Confirm the slot reopened and repeat the bone step. Never use a plain annulment here.', 'retry', [m])
            links.extend(map(url,['Omen of Abyssal Echoes','Omen of Light','Desecrated Modifiers']))
        if vial:
            spend(vial)
            note('On the unfractured rare, use '+vial+' on the reserved disposable suffix. Do not add any other mark. Reforge once and check for '+describe(blood[0])+'. The result fractures. A miss requires a fresh base.', 'bloodmark', blood)
            odds.add(len(steps),cost,'The Bloodmark outcome distribution is unknown.')
            if counts['P']!=3:stop('The opposite side is open. Verify the replacement side before spending.')
            if well:conditions.append('Verify that a Bloodmark can replace the reserved suffix while preserving the desecrated line. This interaction is unverified.')
        elif marks:
            from forge_path import LIMIT_SOURCE
            links.append(url('Forgemarks'))
            instructions=[]
            for spec in marks:
                spend(spec['name'],spec['count'])
                if not spec['floor']:links.append(LIMIT_SOURCE)
                instructions.append(str(spec['count'])+' × '+spec['name']+' on disposable '+NAME[spec['side']]+
                                    ' slots for '+' and '.join(describe(m) for m in spec['targets']))
            note('On an unfractured spare, apply '+' / '.join(instructions)+
                 '. Reforge once after placing all marks. Check every target together. A wrong fracture prevents a second pass.',
                 'mark_batch',frac,marks=marks)
            conditions.append('Experimental bench order. Confirm all marks fit before committing. It requires every unmarked line to survive and every replacement to land together. A miss can permanently spoil the match.')
            if any(counts['P' if spec['side']=='S' else 'S']<3 for spec in marks):
                conditions.append('An opposite-side slot is open during reforge. Whether Forgemarks preserve prefix/suffix side on items with fewer than six modifiers is unverified in 1.0.0b.')
            if any(not x['floor'] for x in marks):
                conditions.append('The basic mark uses the reported item-level cap of 64. Confirm the tooltip first.')
            odds.add(len(steps),cost,'One joint reforge. The mark distribution, side selection and survival of unmarked lines are unmeasured. Count the whole batch as one trial.')
        elif batch:
            links.append(url('Forgemarks'))
            selected=[]; marked=[]
            for m in frac:
                try:checks=evidence(c,slot,level,m['side'],m['family'],m['level'])
                except (ValueError,AttributeError):checks=[]
                ok=[v for v in checks if v['result']=='meets floor only']
                conditional=[v for v in checks if v['result']=='family exception unresolved']
                if not ok and not conditional:
                    stop('No eligible replacement mark established for '+describe(m)+'.');continue
                choice=(ok or conditional)[0]
                spend(choice['mark'])
                marked.append(m)
                suffix='' if ok else ' (below-floor family exception unresolved)'
                selected.append(choice['mark']+' on one disposable '+NAME[m['side']]+' → '+describe(m)+suffix)
                if not ok:stop('Family exception needed for '+m['name']+'. The tier and simultaneous reveal are unverified.')
            if selected:
                note('Research only. On an unfractured spare, the proposed batch is '+' / '.join(selected)+'. Place all marks before a single Reforge. Replacements are random. Verify every retained line. Stop on any miss because the fracture blocks another pass.', 'mark_batch', marked)
                odds.add(len(steps),cost,'Replacement weights and interactions between marks are unresolved.')
            stop('Multiple marked replacements and safety of unmarked lines need game evidence. No deterministic multi-fracture claim.')
        if counts!=Counter(m['side'] for m in mods):stop('The projected slot counts do not cover every requested modifier.')
    if flags:note('Corrupted finish. The original pre-corruption stats and outcome are unknown. Stop before risking this item.')
    if data['separate']:
        build=data.get('build') or {}
        finish=[]
        for entry in build.get('socketed') or []:
            finish.append('Socket '+(' or '.join(entry['names']) or 'the socketable')+' for '+entry['text']+'.')
        if build.get('quality'):finish.append('Raise quality to '+str(build['quality'])+'%.')
        native=build.get('implicits') or []
        if finish:
            note('Finish the item. '+' '.join(finish)+(' The implicit '+' / '.join(native)+' comes with the base.' if native else '')+
                 ' Sockets, socketed items and quality never change the modifiers. Their cost is not counted.',
                 'separate', lines=data['separate'], finish=finish)
        else:
            note('Check implicits and socket effects separately · '+' / '.join(data['separate'])+'. Their acquisition and activation are outside the affix cost.', 'separate', lines=data['separate'])
    result=' · '.join(describe(m) for m in mods)
    title='Partial reconstruction' if gaps else 'Conditional source order' if conditions else 'Source-preserving order'
    return dict(title=title,conditions=conditions,
                grade='Held experiment',start=start,steps=steps,materials=dict(cost),shortfall={},
                start_info=dict(base=base,level=level,rarity=start_rarity,targets=startmods,disposable=disposable),
                actions=actions,links=list(dict.fromkeys(links)),result=result,source_mods=mods,gaps=gaps,ledger=odds.report(gaps),
                risk=' '.join(conditions+gaps+['This is a possible order. Exact rolls, starting-item frequency and special-source odds are unknown. Material counts exclude retries.']))

def nearby(c,data):
    """A named alternative when exactly one ordinary stat is outside all eligible ranges.
    Re-fit the entire item after changing that one line. Never accept it as the original."""
    if data['flags'] or data['warnings'] or data['complete'] or not data.get('plain'):return []
    texts=data['plain']
    if not 1<=len(texts)<=9:return []
    capacity=dict(P=1,S=1) if data['rarity']=='magic' else dict(P=3,S=3)
    trials=[]
    for i,line in enumerate(texts):
        shape,values=fit.parse_line(line)
        if not values or any(v<0 or int(v)!=v for v in values):continue
        candidates=[]
        for r in c.execute("select side,family,level,name,effect from game_data where slot=? and pool='normal' and level<=?",(data['slot'],data['level'])):
            if tuple(r)[:4] in pools.excludes(data['base_id']):continue
            template,ranges=fit.parse_effect(r['effect'])
            if template!=shape or len(values)!=len(ranges):continue
            nearest=[min(hi,max(lo,v)) for (lo,hi),v in zip(ranges,values)]
            delta=sum(abs(a-b) for a,b in zip(nearest,values))
            if any(int(n)!=n for n in nearest):continue
            candidates.append((delta,nearest))
        if not candidates or min(candidates)[0]==0:continue
        for delta,nearest in sorted(candidates)[:2]:
            if delta>min(candidates)[0]:break
            it=iter(nearest)
            replacement=re.sub(r'\d+(?:\.\d+)?',lambda m:str(int(next(it))),line)
            options,cut=matches(c,data['slot'],data['level'],texts[:i]+[replacement]+texts[i+1:],(),capacity,allow_recovery=False)
            if cut:continue
            for mods in options:
                if any((m['side'],m['family'],m['level'],m['name']) in pools.excludes(data['base_id']) for m in mods):continue
                if len(mods)!=len(set(m['family'] for m in mods)):continue
                a=route(c,dict(data,complete=True),mods)
                msg='Different target. '+line+' does not fit the ordinary tiers here. This substitute uses '+replacement+'.'
                a.update(title='Nearby tier only',risk=msg+' '+a['risk'],substitution=msg)
                trials.append(a)
        if trials:break
    return trials
