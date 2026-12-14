"""Compare the selected base with realistic alternatives for one complete target.

Offline and read-only. Every statement is a lookup or an arithmetic consequence of local
audited data: base drop levels, native stats, implicit text and ordinary tier levels.
No probabilities, no ranking of bases, no build valuation.
"""
import json,re
import whole_item
from starts import ROOT

PATCH='1.0.0b'  # same gate as whole_item.catalogue for data/equipment-bases.json
ARMOUR=('Gloves_','Boots_','Helmets_','Body_Armours_')
LABEL={'armour':'Armour','evasion':'Evasion','energy_shield':'Energy Shield','ward':'Ward',
       'physicalmin':'Physical minimum','physicalmax':'Physical maximum','attackratebase':'Attacks per second',
       'critchancebase':'Critical hit chance %','range':'Range','level':'level','str':'Str','dex':'Dex','int':'Int'}
CAPACITY=re.compile(r'([+-]\d+) (Prefix|Suffix) Modifiers? allowed',re.I)
SIDE=whole_item.SIDE

def _num(v):
    return int(v) if float(v)==int(v) else round(float(v),3)

def _numbers(d):
    return {k.lower():_num(v) for k,v in (d or {}).items() if isinstance(v,(int,float)) and v}

def _lines(text):
    if isinstance(text,list):return [x.strip() for x in text if x.strip()]
    return [x.strip() for x in re.split(r'\\n|\n',text or '') if x.strip()]

def _audit():
    path=ROOT/'data/equipment-bases.json'
    if not path.exists():return {},[]
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if data.get('patch')!=PATCH:return {},[]
    return {r['base_id']:r for r in data['rows']},data['rows']

def details(c,base,audit):
    """Native profile of one catalogue base. Audited export first, base_records second."""
    a=audit.get(base['id'])
    row=c.execute('SELECT requirements,weapon,defences FROM base_records WHERE base_id=?',(base['id'],)).fetchone()
    load=lambda k:json.loads(row[k] or '{}') if row else {}
    stats=_numbers(a['defences']) if a and a.get('defences') else _numbers(load('defences'))
    stats.update(_numbers(load('weapon')))
    req=_numbers(a['req']) if a and a.get('req') else _numbers(load('requirements'))
    pinned=c.execute('SELECT db_req_level FROM base_audit WHERE base_id=?',(base['id'],)).fetchone()
    if pinned and pinned[0]:req['level']=int(float(pinned[0]))
    implicit=_lines(a['implicit_text']) if a and a.get('implicit_text') else _lines(base['implicit'])
    variants=[re.sub(r'^\{variant:[^}]*\}','',x) for x in implicit if x.startswith('{variant:')]
    fixed=[x for x in implicit if not x.startswith('{variant:')]
    skills=[x for x in fixed if x.startswith('Grants Skill:')]
    if len(skills)>1:  # the audited export lists every variant as its own line
        variants+=skills;fixed=[x for x in fixed if x not in skills]
    if variants:fixed.append(f"one of {len(variants)} recorded variants, e.g. {variants[0]}")
    cap={'P':3,'S':3}
    for x in fixed:
        for m in CAPACITY.finditer(x):cap[m[2][0].upper()]+=int(m[1])
    notes=[x for x in (a or {}).get('uncertainty',[]) if 'modifier table' not in x]
    return dict(base,stats=stats,req=req,implicit=fixed,capacity=cap,notes=notes)

def _show(d,order=None):
    keys=[k for k in (order or sorted(d)) if k in d]
    return ', '.join(f"{LABEL.get(k,k)} {d[k]}" for k in keys) or 'none recorded'

def _delta(a,b,key):
    """Exact native changes moving from a to b, split by sign."""
    up=[];down=[]
    for k in sorted(set(a[key])|set(b[key])):
        x,y=a[key].get(k,0),b[key].get(k,0)
        if x==y:continue
        text=f"{LABEL.get(k,k)} {x} → {y} ({'+' if y>x else ''}{_num(round(y-x,3))})"
        (up if y>x else down).append(text)
    return up,down

def _profile(d):
    return (tuple(sorted(d['stats'].items())),tuple(sorted(d['req'].items())),tuple(d['implicit']))

def _floor(goals):
    return max((g['level'] for g in goals.values()),default=1)

def _fits(goals,cap):
    """Affix-capacity conflicts between the target and an implicit that changes allowed modifiers."""
    out=[]
    for s,label in SIDE.items():
        n=sum(g['side']==s for g in goals.values())
        if n>cap[s]:out.append(f"{n} target {label}es against {cap[s]} allowed {label} modifier(s) by its implicit text")
    return out

def _tier(g):
    return f"{g['name']} ({g['effect']}, level {g['level']})"

def breakpoints(slot,goals,bases,steps=4):
    """Lower joint item-level floors reached by accepting the next lower tier of the binding family."""
    ladder={f['family']:f['tiers'] for f in slot['families']}
    now={k:dict(level=g['level'],name=g['name'],effect=g['effect']) for k,g in goals.items()}
    out=[]
    for _ in range(steps):
        top=max(g['level'] for g in now.values())
        binding=[k for k,g in now.items() if g['level']==top]
        swaps=[]
        for k in binding:
            lower=[t for t in ladder[k] if t['level']<top]
            if not lower:
                out.append(f"{now[k]['name']} ({now[k]['effect']}) is the lowest listed tier of {k}. The floor cannot go below item level {top} while {k} stays in the target.")
                return out
            swaps.append((k,lower[-1]))
        for k,t in swaps:now[k]=dict(t)
        new=max(g['level'] for g in now.values())
        usable=[b for b in bases if b['verified'] and b['drop'] and b['drop']<=new]
        best=max(usable,key=lambda b:b['drop'],default=None)
        out.append('Accept '+' and '.join(f"{t['name']} ({t['effect']}) for {k}" for k,t in swaps)
                   +f" and the joint floor falls from item level {top} to {new}."
                   +(f" Highest-drop base that can exist at item level {new}: {best['name']} (drop level {best['drop']})." if best else ' No listed base has a drop level that low.'))
        if new==1:break
    return out

def headroom(slot,goals,ceiling):
    """Higher tiers of the target families: inside the ceiling, and the next one above it."""
    inside=[];above=[]
    for f in slot['families']:
        g=goals.get(f['family'])
        if not g:continue
        higher=[t for t in f['tiers'] if t['level']>g['level']]
        inside+=[f"{t['name']} ({t['effect']}, level {t['level']})" for t in higher if t['level']<=ceiling]
        nxt=next((t for t in higher if t['level']>ceiling),None)
        if nxt:above.append(f"{nxt['name']} ({nxt['effect']}) at item level {nxt['level']}")
    return inside,above

def _levels(d,floor,ceiling,ilvl):
    need=max(floor,d['drop'])
    if d['drop']>floor:
        why=f"The target only needs item level {floor}, but this base has drop level {d['drop']}. The base sets the minimum: item level {need}."
    elif d['drop']<floor:
        why=f"Drop level {d['drop']} is below the target floor. Copies under item level {floor} cannot hold the full target. The target sets the minimum: item level {need}."
    else:
        why=f"Drop level and target floor coincide at item level {need}."
    why+=f" Usable window under your ceiling: item level {need} to {ceiling}." if need<=ceiling else f" That is above your ceiling of {ceiling}."
    if d['req'].get('level'):why+=f" Base level requirement is {d['req']['level']}. Other lines can raise the requirement."
    return need,why

def _card(kind,title,d,steps,result,risk,**extra):
    start=f"{d['name']} · drop level {d['drop']} · requires {_show(d['req'],('level','str','dex','int'))} · native {_show(d['stats'])} · implicit {'; '.join(d['implicit']) or 'none recorded'}"
    return dict(title=title,start=start,steps=steps,result=result,materials={},shortfall={},risk=risk,
                links=[whole_item.url(d['name'])],kind=kind,base=d['id'],**extra)

def _caveats(d,names):
    out=[]
    if not d['verified']:out.append('Ordinary availability of this base is unconfirmed in the local audit.')
    if names.get(d['name'],0)>1:out.append(f"{names[d['name']]} listed bases share the name {d['name']}. Identify it by its stats or implicit.")
    out+=[x[0].upper()+x[1:]+'.' for x in d['notes'] if 'share this name' not in x]
    return out

def _pool_changes(goals,other,ceiling):
    """How each target tier maps into another attribute pool. Family name and effect text only."""
    fams={f['family']:f for f in other['families']}
    kept=[];changed=[];lost=[];mapped=0
    for k,g in goals.items():
        f=fams.get(k)
        if not f:lost.append(f"{_tier(g)}: family {k} is not in the {other['slot']} table");continue
        if any(t['level']==g['level'] and t['effect']==g['effect'] for t in f['tiers']) and f['side']==g['side']:
            if g['level']>ceiling:lost.append(f"{g['effect']} needs item level {g['level']}, above your ceiling.")
            else:kept.append(g['effect'])
            continue
        near=next((t for t in f['tiers'] if g['level']<=t['level']<=ceiling),None)
        if near and (f['side'] != g['side'] or re.sub(r'[\d.]+', '#', near['effect']) != re.sub(r'[\d.]+', '#', g['effect'])):
            lost.append(f"{g['effect']} is not reproduced by {near['effect']}")
            continue
        if near:mapped=max(mapped,near['level']);changed.append(f"{g['effect']} becomes {near['effect']} ({SIDE[f['side']]}, level {near['level']})")
        else:
            below=[t for t in f['tiers'] if t['level']<g['level'] and t['level']<=ceiling]
            lost.append(f"{_tier(g)}: {other['slot']} lists {k} only "+(f"up to {below[-1]['effect']} (level {below[-1]['level']})" if below else f"above your ceiling of {ceiling}")+' within reach')
    return kept,changed,lost,mapped

def compare(c,payload):
    """payload: whole_item.plan fields (slot, base, ilvl, goals) plus optional ceiling and limit."""
    base,ilvl,slot,goals=whole_item.choices(c,payload)
    ceiling=payload.get('ceiling',ilvl)
    limit=payload.get('limit',6)
    if type(ceiling)!=int or not ilvl<=ceiling<=100:raise ValueError('Use an item-level ceiling from the item level to 100.')
    if type(limit)!=int or not 1<=limit<=12:raise ValueError('Use a shortlist size from 1 to 12.')
    audit,rows=_audit()
    names={}
    for b in slot['bases']:names[b['name']]=names.get(b['name'],0)+1
    mandatory={k:g for k,g in goals.items() if not g['optional']}
    floor=_floor(goals);hard=_floor(mandatory) if mandatory else floor
    warnings=[];routes=[]
    binding=[_tier(g) for g in goals.values() if g['level']==floor]
    sel=details(c,base,audit)

    # Selected base: level picture and breakpoints.
    steps=[]
    if sel['drop'] is None:
        warnings.append(f"No drop level is recorded for {sel['name']}. Level statements for it are omitted.")
        need=floor
    else:
        need,why=_levels(sel,floor,ceiling,ilvl);steps.append(why)
    steps.append(f"Joint target floor is item level {floor}, set by {' and '.join(binding)}."
                 +(f" Mandatory targets alone need item level {hard}." if hard!=floor else ''))
    if ilvl<need:
        steps.append(f"Your item level {ilvl} is below the required {need}. The full target does not fit this item as entered.")
        warnings.append(f"Item level {ilvl} cannot hold the full target on {sel['name']}. It needs item level {need}.")
    else:
        steps.append(f"Your item level {ilvl} is {ilvl-need} above the required {need}.")
    known=[b for b in slot['bases'] if b['drop']]
    steps+=breakpoints(slot,goals,known)
    inside,above=headroom(slot,goals,ceiling)
    if inside:steps.append(f"Higher tiers of your target families that exist at or under item level {ceiling}: "+'; '.join(inside[:8])+'.')
    if above:steps.append('Next higher tiers above your ceiling: '+'; '.join(above[:6])+'.')
    beyond=sorted((b for b in known if b['drop']>ceiling),key=lambda b:b['drop'])
    if beyond:
        first=[b for b in beyond if b['drop']==beyond[0]['drop']]
        steps.append(f"Ceiling {ceiling} excludes {len(beyond)} listed base(s) in this class. Nearest: "+', '.join(f"{b['name']} (drop level {b['drop']})" for b in first)+'.')
    conflict=_fits(goals,sel['capacity'])
    if conflict:warnings.append(f"{sel['name']}: "+'; '.join(conflict)+'.')
    routes.append(_card('selected','Selected base · '+sel['name'],sel,steps,
        f"Full target needs item level {need} or above on this base."+(' Affix capacity conflict: '+'; '.join(conflict)+'.' if conflict else ''),
        ' '.join(_caveats(sel,names)+['Item level, drop level and equip requirement are three different numbers. A higher item level never removes a lower tier from the pool.']),
        min_ilvl=need,floor=floor,mandatory_floor=hard,lost=[],gained=[]))

    # Same modifier table: only native stats, implicit, requirements and levels differ.
    seen={_profile(sel):sel['name']};twins=[];pool=[]
    for b in known:
        if b['id']==base['id'] or b['drop']>ceiling:continue
        d=details(c,b,audit);p=_profile(d)
        if p==_profile(sel):twins.append(d['name']);continue
        if p in seen:continue
        seen[p]=d['name'];pool.append(d)
    if twins:warnings.append(f"Same recorded native profile as {sel['name']}: {', '.join(sorted(set(twins)))}. Only the drop level can differ.")
    numeric=bool(sel['stats'])
    pool.sort(key=lambda d:(not d['verified'],-d['drop'],d['name']) if numeric else (not d['verified'],d['implicit']==sel['implicit'],-d['drop'],d['name']))
    if len(pool)>limit:
        warnings.append(f"Shortlist shows {limit} of {len(pool)} distinct bases under item level {ceiling}"+(' (highest drop level first)' if numeric else '')+'. Not shown: '+', '.join(d['name'] for d in pool[limit:])+'.')
    for d in pool[:limit]:
        up,down=_delta(sel,d,'stats');more,less=_delta(sel,d,'req')
        gi=[x for x in d['implicit'] if x not in sel['implicit']];li=[x for x in sel['implicit'] if x not in d['implicit']]
        gained=up+['Implicit: '+x for x in gi]+['Requirement '+x for x in less]
        lost=down+['Implicit: '+x for x in li]+['Requirement '+x for x in more]
        need_d,why=_levels(d,floor,ceiling,ilvl)
        steps=['Gained: '+('; '.join(gained) or 'nothing recorded')+'.','Lost: '+('; '.join(lost) or 'nothing recorded')+'.',why]
        conflict=_fits(goals,d['capacity']);hardfail=_fits(mandatory,d['capacity'])
        if not conflict and need_d<need:steps.append(f"The full target fits from item level {need_d} here, against {need} on {sel['name']}.")
        if not conflict and need_d>need:steps.append(f"The full target needs item level {need_d} here, against {need} on {sel['name']}.")
        if d['drop']>ilvl:steps.append(f"An item of this base cannot be item level {ilvl}. Any copy is item level {d['drop']} or above.")
        if conflict:
            steps.append('Excludes the full target: '+'; '.join(conflict)+'.'+('' if hardfail else ' The mandatory targets alone still fit.'))
            result='Same modifier table, but the implicit text leaves too few affix slots for the full target.'
        elif need_d>ceiling:result=f"Same modifier table. Out of reach under ceiling {ceiling}."
        else:result=f"Same modifier table as {sel['name']}. Every target tier stays eligible from item level {need_d}. Only the listed native differences change."
        routes.append(_card('same_pool','Alternative · '+d['name']+(' ('+'; '.join(gi)+')' if names.get(d['name'],0)>1 and gi else ''),d,steps,result,
            ' '.join(_caveats(d,names)+['Which side of this trade matters depends on the character. No value is assigned here.']),
            min_ilvl=need_d,lost=lost,gained=gained,excludes=conflict))

    # Other attribute variants of the same armour piece use a different modifier table.
    prefix=next((p for p in ARMOUR if slot['slot'].startswith(p)),None)
    if prefix:
        cat=whole_item.catalogue(c)
        for other in cat['slots']:
            if other['slot']==slot['slot'] or not other['slot'].startswith(prefix) or (prefix=='Body_Armours_')!=other['slot'].startswith('Body_Armours_'):continue
            reach=[b for b in other['bases'] if b['drop'] and b['drop']<=ceiling]
            if not reach:continue
            d=details(c,max(reach,key=lambda b:(b['verified'],b['drop'])),audit)
            kept,changed,lost_t,mapped=_pool_changes(goals,other,ceiling)
            mine={f['family'] for f in slot['families']}
            new=[f for f in other['families'] if f['family'] not in mine]
            up,down=_delta(sel,d,'stats');more,less=_delta(sel,d,'req')
            up+=['Implicit: '+x for x in d['implicit'] if x not in sel['implicit']]
            down+=['Implicit: '+x for x in sel['implicit'] if x not in d['implicit']]
            need_d,why=_levels(d,max(floor,mapped),ceiling,ilvl)
            steps=['Gained: '+('; '.join(up+['Requirement '+x for x in less]) or 'nothing recorded')+'.',
                   'Lost: '+('; '.join(down+['Requirement '+x for x in more]) or 'nothing recorded')+'.']
            if kept:steps.append(f"{len(kept)} of {len(goals)} target tiers are listed identically in {other['slot']}: "+'; '.join(kept)+'.')
            if changed:steps.append('Same family, different tier text: '+'; '.join(changed)+'.')
            if lost_t:steps.append('Excluded on this pool: '+'; '.join(lost_t)+'.')
            if new:steps.append(f"Families listed for {other['slot']} and not for {slot['slot']}: "+'; '.join(f"{f['family']} (up to {[t for t in f['tiers'] if t['level']<=ceiling][-1]['effect']})" for f in new[:6] if any(t['level']<=ceiling for t in f['tiers']))+'.')
            if not lost_t and not changed:steps.append(why)
            result=(f"Cannot hold the full target: {len(lost_t)} target tier(s) excluded." if lost_t else
                    'Holds the target only with the changed tier text above.' if changed else
                    f"All {len(goals)} target tiers are listed identically. Full target fits from item level {need_d}.")
            routes.append(_card('other_pool',f"Other attribute pool · {other['slot']} · {d['name']}",d,steps,result,
                ' '.join(_caveats(d,names={})+[f"{d['name']} is the highest-drop {other['slot']} base under your ceiling, shown as a representative. Tier comparison is by family name and effect text between two local tables."]),
                min_ilvl=need_d,lost=down+lost_t,gained=up,excludes=lost_t))
        have={s['slot'] for s in cat['slots']}
        missing=sorted({r['slot'] for r in rows if r.get('slot') and r['slot'].startswith(prefix) and r['status']=='ordinary' and r['slot'] not in have})
        if missing:warnings.append('No ordinary modifier table is ingested for '+', '.join(missing)+'. Those attribute variants are not compared.')

    warnings.append('Drop level comes from one export source per base and does not say where or how often a base drops. No probabilities are used and no base is ranked.')
    n=len(routes)-1
    summary=(f"{sel['name']} · item level {ilvl} · ceiling {ceiling} · {len(goals)} target affixes. "
             f"Full target needs item level {need}. {n} alternative base card(s) compared on native stats, implicit, requirements and levels.")
    return dict(summary=summary,warnings=warnings,routes=routes)

if __name__=='__main__':
    import sqlite3,sys
    c=sqlite3.connect((ROOT/'ice-shot.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
    preset=whole_item.catalogue(c)['presets'][int(sys.argv[1]) if len(sys.argv)>1 else 3]
    payload={k:preset[k] for k in ('slot','base','ilvl','goals')}
    if len(sys.argv)>2:payload['ceiling']=int(sys.argv[2])
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(compare(c,payload),indent=1,ensure_ascii=False))
