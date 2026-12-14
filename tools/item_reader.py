"""Read English PoB item text or clipboard blocks into a conservative evidence record."""
import re
from contextlib import closing
from pathlib import Path

from floor_audit import evidence, mark_class
from reverse import lookup, parse
from starts import connect, snapshot

HEADER = re.compile(r"^(?:Item Class|Rarity|Item Level|Quality|Sockets|LevelReq|Rune|Requires|"
                    r"Requirements|Physical Damage|Elemental Damage|Chaos Damage|Critical Hit Chance|"
                    r"Attacks per Second|Weapon Range|Armour|Evasion Rating|Energy Shield|"
                    r"Strength|Dexterity|Intelligence|Level|Str|Dex|Int|Unique ID|Implicits):",re.I)
TAGS = {'crafted','desecrated','fractured','implicit','enchant','rune','corrupted','scourge'}
FLAGS = {'corrupted','mirrored','unidentified','split','synthesised','sanctified'}
ORDINARY = {'Bow':'Bows','Quiver':'Quivers','Amulet':'Amulets','Ring':'Rings','Belt':'Belts','Charm':'Charms'}
ARMOUR = {'Helmet':'Helmets','Body Armour':'Body_Armours','Gloves':'Gloves','Boots':'Boots'}
DEFENCE = {'Evasion':'dex','Energy Shield':'int','Evasion/Energy Shield':'dex_int'}

def equipment_slot(base):
    category=base['category']
    if category in ARMOUR and base['subtype'] in DEFENCE:
        return ARMOUR[category]+'_'+DEFENCE[base['subtype']]
    if category=='Jewel' and base['name'] in ('Sapphire','Emerald','Ruby','Diamond'):
        return base['name']
    if category=='Flask':
        for kind in ('Mana','Life'):
            if base['name'].endswith(kind+' Flask'): return kind+'_Flasks'
    return ORDINARY.get(category)

def number(lines, key, required=False):
    values=[s.split(':',1)[1].strip() for s in lines if s.lower().startswith(key.lower()+':')]
    if not values and not required: return None
    if len(values)!=1 or not re.fullmatch('[0-9]{1,3}',values[0]):
        raise ValueError(f'Expected one {key} field with a whole number.')
    return int(values[0])

def base_info(c, header, base_id):
    # Magic names carry affix names around the base. Prefer exact names and keep
    # ambiguity between different IDs. Never silently turn a Runeforged into a normal base.
    names=[s.casefold() for s in header if not HEADER.match(s)]
    if not names: raise ValueError('No base name in item header.')
    name=names[-1]
    records=c.execute('''select b.base_id,b.name,b.category,b.subtype,a.status,a.db_drop_level,
        a.db_aps,a.db_crit,a.db_phys,a.db_implicit,a.db_page from base_records b
        left join base_audit a using(base_id)''')
    found=[]
    for r in records:
        candidate=r['name'].casefold()
        if candidate in name and re.search(r'(?<!\w)'+re.escape(candidate)+r'(?!\w)',name):
            found.append(dict(r))
    exact=[r for r in found if r['name'].casefold()==name]
    if exact: found=exact
    elif found:
        longest=max(len(r['name']) for r in found)
        found=[r for r in found if len(r['name'])==longest]
    if base_id: found=[r for r in found if r['base_id']==base_id]
    if not found: raise ValueError('Unrecognized or conflicting base. Include the base name in the header.')
    if len(found)>1: raise ValueError('Ambiguous base. Supply a metadata ID from '+', '.join(r['base_id'] for r in found))
    return found[0]

def source_flags(line):
    tags=set()
    while m:=re.match(r'^\{([^{}]{1,120})\}\s*',line):
        tags.add(m[1].casefold())
        line=line[m.end():]
    while m:=re.search(r'\s+\(([a-zA-Z]+)\)$',line):
        if m[1].lower() not in TAGS: break
        tags.add(m[1].lower())
        line=line[:m.start()]
    return line,sorted(tags)

def implicit_matches(template, text):
    shape,bounds=parse(template)
    actual,values=parse(text)
    return (shape==actual and len(values)==len(bounds)
            and all(lo<=x<=hi and x==y for (lo,hi),(x,y) in zip(bounds,values)))


def base_boundary(base,rows):
    if base['status']!='ordinary':return False
    expected=base['db_implicit'].split(' / ') if base['db_implicit'] else []
    actual=[r['text'] for r in rows if r['kind']=='separate' and 'rune' not in r['tags'] and 'enchant' not in r['tags']]
    return len(expected)==len(actual) and all(implicit_matches(t,x) for t,x in zip(expected,actual))


def read_item(c,text,base_id=None):
    if not isinstance(text,str) or len(text)>24000: raise ValueError('Expected one item (up to 24,000 characters).')
    lines=[s.strip() for s in text.lstrip('\ufeff').splitlines() if s.strip()]
    if any(len(s)>512 for s in lines) or len(lines)>150: raise ValueError('Item block is too large.')
    rarity=[s.split(':',1)[1].strip().lower() for s in lines if s.lower().startswith('rarity:')]
    if len(rarity)!=1 or rarity[0] not in ('normal','magic','rare','unique'):
        raise ValueError('Include a single Rarity field in English.')
    ilvl=number(lines,'Item Level',True)
    if not 1<=ilvl<=100: raise ValueError('Item level must be 1 to 100.')
    implicit_count=number(lines,'Implicits')
    separator=lambda s: bool(re.fullmatch('-{4,}',s))
    end=next(i for i,s in enumerate(lines) if separator(s) or s.lower().startswith('item level:'))
    b=base_info(c,lines[:end],base_id)
    slot=equipment_slot(b)
    if rarity[0]!='magic' and lines[end-1].casefold()!=b['name'].casefold():
        raise ValueError('The base must be an exact name on its own line for a non-magic item.')
    classes=[s.split(':',1)[1].strip().lower() for s in lines if s.lower().startswith('item class:')]
    category=b['category'].lower()
    aliases={category,category+'s',(slot or '').lower().replace('_',' ').split(' dex')[0].split(' int')[0]}
    if len(classes)>1 or (classes and classes[0] not in aliases):
        raise ValueError('Conflicting item class and base name.')
    if not slot: raise ValueError('No audited table mapping for this base type.')
    warnings=[]
    if b['status']!='ordinary': warnings.append('Base is special or unaudited. Verify ordinary availability.')
    if b['db_drop_level'] and ilvl<int(b['db_drop_level']):
        warnings.append('Below ordinary base drop level. Check the origin.')
    if rarity[0]=='unique': warnings.append('Unique properties cannot be inferred from ordinary affix tables.')
    flags=sorted({s.lower() for s in lines}&FLAGS)
    if flags: warnings.append('Special item state. No ordinary crafting assumption.')
    if implicit_count is None: warnings.append('No PoB implicit count. Confirm all implicit, enchant and socket effects before counting explicit lines.')
    level_index=next(i for i,s in enumerate(lines) if s.lower().startswith('item level:'))
    start=level_index
    if implicit_count is not None:
        start=next(i for i,s in enumerate(lines) if s.lower().startswith('implicits:'))
    if start<level_index:
        raise ValueError('Expected the implicit count after the item level.')
    rows=[]
    remaining=implicit_count or 0
    boundary=implicit_count is not None and all(HEADER.match(s) or separator(s) for s in lines[end:start])
    if implicit_count is not None and not boundary:
        warnings.append('Unrecognized lines before the implicit count. Structural reconstruction held.')
    for original in lines[start+1:]:
        if separator(original) or original.lower() in FLAGS: continue
        if HEADER.match(original):
            boundary=False
            if not original.lower().startswith('unique id:'): warnings.append('Metadata after item level needs manual review.')
            continue
        line,tags=source_flags(original)
        if not line:
            boundary=False
            warnings.append('Detached source annotation. Inspect advanced item text manually.')
            continue
        if 'implicit' in tags and not remaining:
            boundary=False
        if remaining:
            remaining-=1
            tags=sorted(set(tags)|{'implicit'})
        if set(tags)-TAGS: warnings.append('Unknown source annotation. Keep this item out of automated plans.')
        if any(k in tags for k in ('implicit','enchant','rune')):
            if 'implicit' not in tags or set(tags)-{'enchant','rune','implicit'}: boundary=False
            rows.append(dict(text=line,tags=tags,matches=[],kind='separate'))
            continue
        matches=[]
        for status,pool,side,family,level,name,effect,url in lookup(c,slot,line,ilvl):
            matches.append(dict(status=status,pool=pool,side=side,family=family,level=level,name=name,effect=effect,url=url))
        rows.append(dict(text=line,tags=tags,matches=matches,kind='candidate' if matches else 'unresolved'))
    if any(m['status']=='below ordinary threshold' for r in rows for m in r['matches']):
        warnings.append('At least one literal tier is above item level. Consider merged effects or another source.')
    if any('crafted' in r['tags'] for r in rows):
        warnings.append('Crafted modifier present. Do not assume another crafted addition is available.')
    if any('fractured' in r['tags'] for r in rows):
        warnings.append('Fracture present. Mark checks only test possible prior history, not eligibility for a new mark.')
    if implicit_count is not None and not boundary: warnings.append('Uncertain explicit line boundary. Review the input manually.')
    if b['status']=='ordinary' and not base_boundary(b,rows):
        warnings.append('The implicit lines do not match the base. Check the implicit count before planning.')
        boundary=False
    if remaining: raise ValueError('Fewer implicit lines than declared.')
    if any(r['kind']=='unresolved' for r in rows):
        warnings.append('Some lines may be merged, advanced text, special effects or unsupported. No complete reconstruction.')
    return dict(patch=snapshot()['patch'],base=b,slot=slot,ilvl=ilvl,rarity=rarity[0],flags=flags,explicit_boundary=boundary,
                warnings=list(dict.fromkeys(warnings)),rows=rows,
                scope='Individual line candidates only. A matching effect does not prove its origin or crafting order.')

def floor_check(c,item):
    """Test the tier gate on an assumed historical reveal, never prove its provenance."""
    if not mark_class(item['slot']) or item['base']['status'] not in (None,'ordinary'):return []
    if item['rarity']!='rare' or item['flags'] or item['base']['status']!='ordinary':return []
    if item['base']['db_drop_level'] and item['ilvl']<int(item['base']['db_drop_level']):return []
    results=[]
    structure=item.get('structure',{})
    for idx,row in enumerate(item['rows']):
        if row['tags']!=['fractured'] or row['kind']=='separate': continue
        options=row['matches']
        if structure.get('explanations') and idx in structure['ordinary_row_indices']:
            line=structure['ordinary_row_indices'].index(idx)
            options=[dict(pool='normal',side='P' if m['side']=='prefix' else 'S',family=m['family'],level=m['mod_level'])
                     for ex in structure['explanations'] for m in ex['ordinary']
                     if any(x['line_index']==line for x in m['contributions'])]
        seen=set()
        for m in options:
            key=(m['family'],m['level'])
            if m['pool']!='normal' or key in seen:continue
            seen.add(key)
            family=m['family']
            checks=evidence(c,item['slot'],item['ilvl'],m['side'],family,m['level'])
            results.append(dict(text=row['text'],family=family,mod_level=m['level'],checks=checks,
                     assumption='Conditional tier reading only. Only if this exact ordinary tier was revealed on this base at this item level and never transformed.'))
    return results

def inspect(c,text,base_id=None):
    from reconstruct import reconstruct
    result=read_item(c,text,base_id)
    result['structure']=reconstruct(c,result)
    result['mark_checks']=floor_check(c,result)
    result['iron_checks']=result['mark_checks'] if result['slot'] in ('Bows','Quivers') else []
    return result

if __name__=='__main__':
    import argparse,json,sys
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',nargs='?',type=Path)
    p.add_argument('--base-id')
    args=p.parse_args()
    raw=args.file.read_text(encoding='utf-8-sig') if args.file else sys.stdin.read()
    try:
        with closing(connect()) as c:
            print(json.dumps(inspect(c,raw,args.base_id),indent=2))
    except ValueError as err:p.error(str(err))
