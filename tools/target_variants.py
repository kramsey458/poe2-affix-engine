"""Explain alternate targets without changing the pasted item or its trust boundary."""
from collections import defaultdict
import re

from affix_fit import parse_effect, parse_line
from item_reader import read_item, base_boundary, source_flags
from source_plan import read, route
from rare_finish import candidate


def elemental(c,text,item):
    """Solve for one shared integer elemental quality across implicit and explicit stats.

    Only allow shapes with unambiguous tags, and check the entire resulting item
    at each quality before proposing the pre-quality target.
    """
    if item['slot']!='Rings' or item['base']['status']!='ordinary':return []
    template=item['base']['db_implicit'] or ''
    element=re.search(r' to (Fire|Cold|Lightning) Resistance$',template)
    if not element or re.search('(?im)^\\s*(?:Quality|Catalyst)',text):return []
    tag=element[1].lower()
    tags=defaultdict(set)
    for effect,words in c.execute("SELECT effect,tags FROM game_data WHERE slot='Rings' and pool in ('normal','desecrated','essence','perfect_essence')"):
        if effect:tags[parse_effect(effect)[0]].add(tag in (words or '').split())
    lines=text.splitlines()
    start=next((i for i,line in enumerate(lines) if line.lower().strip().startswith('implicits:')),None)
    if start is None or lines[start].lower().strip()!='implicits: 1':return []
    scaled=[]
    for i in range(start+1,len(lines)):
        content,flags=source_flags(lines[i].strip())
        if not content or content.startswith('----'):continue
        shape,values=parse_line(content)
        if tags[shape]=={False}:continue
        if tags[shape]!={True} or not values or any(v!=int(v) or v<0 for v in values):return []
        if any(f not in ('implicit','desecrated','crafted','fractured') for f in flags):return []
        if re.search(r'\d+\.\d+',content):return []
        scaled.append(i)
    if not scaled:return []
    by_tier={}
    for q in range(1,21):
        def undo(match):
            y=int(match[0])
            x=(100*y+99+q)//(100+q)
            return str(x) if x*(100+q)//100==y else '?'
        base=lines.copy()
        for i in scaled:base[i]=re.sub(r'[0-9]+',undo,lines[i])
        if any('?' in base[i] for i in scaled):continue
        before=read(c,'\n'.join(base),item['base']['base_id'],era='now')
        # The unscaled implicit must be the base's own. A remark on the implicit is not enough here.
        if not before['complete'] or not before.get('implicit_ok',True):continue
        for mods in before['readings']:
            key=tuple((m['family'],m['level'],m['name'],m['pool']) for m in mods)
            if key not in by_tier:by_tier[key]=(before,mods,[],[base[i]+' → '+lines[i] for i in scaled])
            by_tier[key][2].append(q)
    results=[]
    for before,mods,qualities,example in list(by_tier.values())[:12]:
        label=element[1]+' quality hypothesis'
        note='Unconfirmed scaling. This tier set fits at '+', '.join(map(str,qualities))+'% '+tag+' quality if each tagged value rounds down. The paste does not establish quality. '
        note+='Example before and after at '+str(qualities[0])+'% · '+' / '.join(example)+'.'
        r=route(c,before,mods)
        if r.get('gaps'):
            r=candidate(c,before,mods)
            if not r:continue
        note+=' Check base rolls first. Quality materials and exact rolls are excluded.'
        results.append(mark(r,label,note))
    return results


def mark(r,title,note):
    r.update(title=title,substitution=note,grade='Held · different start or assumption',
             risk=note+' '+r['risk'])
    return r


def alternatives(c,text,data):
    if (data['complete'] or data['flags'] or data['rarity']!='rare' or data.get('conversion')
            or not re.search(r'(?im)^\s*Implicits:\s*\d+\s*$',text)):return []
    it=read_item(c,text,data['base_id'])
    b=it['base']
    if any(w.startswith(('Unrecognized','Built in','Unknown source','Metadata after','Detached','A tagged','Marked as')) for w in it['warnings']):return []
    if data['slot']=='Rings':
        if re.search(r'(?im)^\s*(?:Quality|Catalyst)',text):return []
        if b['status']=='ordinary':
            scaled=elemental(c,text,it)
            if scaled:return scaled
    if data['unresolved'] or not data['readings']:return []
    notes=[]
    level=data['level']
    if int(b.get('db_drop_level') or 0)>level:
        level=int(b['db_drop_level'])
        notes.append(f'Different base level. Use item level {level} for the same explicit tiers. The lower-level original remains unexplained.')
    if b['status']!='ordinary':
        if b['name']!='Breach Ring' or not base_boundary(dict(b,status='ordinary'),it['rows']):return []
        notes.append('Requires an existing Breach Ring. Assumes the ordinary ring pool and normal slot limits. The base source and quality are excluded.')
    separate=[r for r in it['rows'] if r['kind']=='separate']
    if not it['explicit_boundary']:
        # Never discard a numerical implicit that could be a rolled explicit.
        if any('implicit' not in r['tags'] or set(r['tags'])-{'rune','implicit','enchant'} for r in separate):return []
        if any('enchant' in r['tags'] and 'rune' not in r['tags'] for r in separate):return []
        if not base_boundary(b,it['rows']):
            native=[r for r in separate if 'rune' not in r['tags']]
            other=[r for r in native if not r['text'].startswith('Grants Skill: ')]
            if len(native)>len(other) and base_boundary(b,other):
                notes.append('The extra granted skill is unexplained and excluded. Confirm the explicit lines in the advanced tooltip.')
            elif not native and (b.get('db_implicit') or '').startswith('Grants Skill: '):
                notes.append('The expected granted skill is missing. Confirm the base first.')
            else:return []
        elif not any(w.startswith('A rune line matches no') for w in it['warnings']):return []
        if any('rune' in r['tags'] for r in separate):
            notes.append('Socket effects excluded. Check the runes separately on the original.')
    if not notes:return []
    # Reuse only the resolved explicit readings. The separate projection can
    # raise the base level but cannot change any affix, tier or source tag.
    if any(len(m['tags'])>1 or m.get('caveat') for ms in data['readings'] for m in ms):return []
    target=dict(data,level=level,complete=True,separate=[],warnings=[])
    out=[]
    for mods in data['readings'][:8]:
        result=route(c,target,mods)
        if result['gaps']:
            result=candidate(c,target,mods) or result
        out.append(mark(result,'Explicit affixes only',' '.join(notes)))
    return out
