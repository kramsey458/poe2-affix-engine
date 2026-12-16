"""Read English PoB item text or clipboard blocks into a conservative evidence record."""
import re
from contextlib import closing
from pathlib import Path

import base_pools as pools
from floor_audit import evidence, mark_class
import legacy
from reverse import counted, lookup, parse, same_shape
from starts import connect, snapshot

HEADER = re.compile(r"^(?:Item Class|Rarity|Item Level|Quality|Sockets|LevelReq|Rune|Requires|"
                    r"Requirements|Physical Damage|Elemental Damage|Chaos Damage|Fire Damage|Cold Damage|"
                    r"Lightning Damage|Critical Hit Chance|Attacks per Second|Weapon Range|Reload Time|"
                    r"Armour|Evasion|Evasion Rating|Energy Shield|Ward|Spirit|Block Chance|"
                    r"Strength|Dexterity|Intelligence|Level|Str|Dex|Int|Unique ID|Implicits|"
                    # Path of Building export fields
                    r"Crafted|Prefix|Suffix|Variant|Selected Variant|Selected Alt Variant|Has Alt Variant|"
                    r"Has Variants|Catalyst|CatalystQuality|League|Source|Note|ArmourData|Radius|Limited to|Runic Ward|Base Type Id|"
                    r"Charm Slots|Stack Size|Requires Class|Base Percentile|"
                    r"(?:Armour|Evasion|EnergyShield|Ward)BasePercentile):",re.I)
# str.splitlines would also cut at these. A stat cut in two must never read as two stats.
BREAKS = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029]')
BANNERS = {'fractured item':None,'synthesised item':'synthesised','synthesized item':'synthesised'}
SOCKETED = {'socketable','bonded'}
TAGS = {'crafted','desecrated','fractured','implicit','enchant','rune','corrupted','scourge','mutated'}
FLAGS = {'corrupted','mirrored','unidentified','split','synthesised','sanctified'}
ORDINARY = {'Bow':'Bows','Quiver':'Quivers','Amulet':'Amulets','Ring':'Rings','Belt':'Belts','Charm':'Charms'}
ARMOUR = {'Helmet':'Helmets','Body Armour':'Body_Armours','Gloves':'Gloves','Boots':'Boots'}
DEFENCE = {'Evasion':'dex','Energy Shield':'int','Evasion/Energy Shield':'dex_int'}

def equipment_slot(base):
    if isinstance(base,dict) and base.get('legacy'):return base['legacy']['slot']
    extra=pools.equipment().get(base['base_id'])
    if extra and extra['slot'] in pools.slots():return extra['slot']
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
    if len(values)!=1 or not re.fullmatch('0|[1-9][0-9]{0,2}',values[0],re.A):
        raise ValueError(f'Expected one {key} field with a whole number.')
    return int(values[0])

def base_info(c, names, base_id, classes=(), lines=()):
    # Magic names carry affix names around the base. Prefer exact names and keep
    # ambiguity between different IDs. Never silently turn a Runeforged into a normal base.
    if not names: raise ValueError('No base name in item header.')
    name=names[-1].casefold()
    if legacy.active(): return legacy_base(name,classes)
    records=c.execute('''select b.base_id,b.name,b.category,b.subtype,a.status,a.db_drop_level,
        a.db_aps,a.db_crit,a.db_phys,a.db_implicit,a.db_page,b.defences,b.requirements from base_records b
        left join base_audit a using(base_id)''')
    found=[]
    for r in records:
        if r['base_id'].endswith('Base'): continue  # abstract template rows, never a real item
        candidate=r['name'].casefold()
        if candidate in name and re.search(r'(?<!\w)'+re.escape(candidate)+r'(?!\w)',name):
            found.append(dict(r))
    existing={r['base_id'] for r in found}
    for key,b in pools.equipment().items():
        if key in existing or b['slot'] not in pools.slots():continue
        candidate=b['name'].casefold()
        if candidate and candidate in name and re.search(r'(?<!\w)'+re.escape(candidate)+r'(?!\w)',name):
            found.append(dict(base_id=key,name=b['name'],category=b['item_class'],subtype='',
                status=b['status'],db_drop_level=b['drop_level'],db_aps=None,db_crit=None,db_phys=None,
                db_implicit=' / '.join(b['implicit_text']),db_page=pools.slots()[b['slot']]['url']))
    exact=[r for r in found if r['name'].casefold()==name]
    if exact: found=exact
    elif found:
        longest=max(len(r['name']) for r in found)
        found=[r for r in found if len(r['name'])==longest]
    if base_id: found=[r for r in found if r['base_id']==base_id]
    if len(found)>1 and classes:
        narrowed=[r for r in found if classes[0] in (r['category'].lower(),r['category'].lower()+'s')]
        if narrowed: found=narrowed
    resolved=None
    if len(found)>1:
        resolved=defence_twin(found,lines)
        if resolved: found=[resolved]
    if not found: raise ValueError('Unrecognized or conflicting base. Include the base name in the header.')
    if len(found)>1: raise ValueError('Ambiguous base. Supply a metadata ID from '+', '.join(r['base_id'] for r in found))
    b=found[0]
    extra=pools.equipment().get(b['base_id'])
    if extra and b['status'] is None:
        b.update(status=extra['status'],db_drop_level=extra['drop_level'],db_implicit=' / '.join(extra['implicit_text']))
    b.pop('defences',None);b.pop('requirements',None)
    if resolved: b['resolved_by']='header defence value'
    return b

def legacy_base(name,classes=()):
    """The pre-1.0 base of this header name. The affix table follows its class, so same-class twins are one base."""
    found=legacy.base_records(name)
    exact=[r for r in found if r['name'].casefold()==name]
    if exact: found=exact
    elif found:
        longest=max(len(r['name']) for r in found)
        found=[r for r in found if len(r['name'])==longest]
    if len(found)>1 and classes:
        found=[r for r in found if classes[0] in (r['category'].lower(),r['category'].lower()+'s')] or found
    if not found or len({r['legacy']['slot'] for r in found})>1:
        raise ValueError('Unrecognized or conflicting base. Include the base name in the header.')
    return found[0]

DEFENCE_FIELDS={'Armour':'armour','Evasion':'evasion','EnergyShield':'energy shield'}
DEFENCE_WORDS=re.compile(r'armour|evasion|energy shield|defences',re.I)

def defence_twin(found,lines):
    """Pick one of several bases with the same name from the header's defence values, or None.

    Only for twins of one class and subtype (the same affix table). The item must carry no line
    that touches a defence, so each header value is the base value times quality and nothing else.
    Exactly one candidate must fit every recorded defence, and the level requirement must allow it.
    """
    import json
    if len({(r['category'],r['subtype']) for r in found})!=1: return None
    field=lambda key:[s.split(':',1)[1].strip() for s in lines if s.lower().startswith(key+':')]
    head=next((i for i,s in enumerate(lines) if s.lower().startswith('implicits:')),None)
    if head is None or any(DEFENCE_WORDS.search(s) for s in lines[head+1:]): return None
    quality=field('quality') or ['0']
    need=field('levelreq')
    if len(quality)!=1 or not re.fullmatch('[0-9]{1,2}',quality[0],re.A) or len(need)>1: return None
    fits=[]
    for r in found:
        try: base=json.loads(r.get('defences') or '{}');req=json.loads(r.get('requirements') or '{}')
        except ValueError: return None
        if not base or set(base)-set(DEFENCE_FIELDS): return None
        ok=True
        for key,value in base.items():
            shown=field(DEFENCE_FIELDS[key])
            if len(shown)!=1 or not re.fullmatch('[0-9]{1,5}',shown[0],re.A): return None
            if abs(int(shown[0])-value*(100+int(quality[0]))/100)>=1: ok=False
        if need and re.fullmatch('[0-9]{1,3}',need[0],re.A) and int(need[0])<req.get('level',0): ok=False
        if ok: fits.append(r)
    return fits[0] if len(fits)==1 else None

def magic_name_ok(c,slot,name,base):
    """A magic name is [one prefix name] base [one suffix name]. Anything else is not trusted."""
    m=re.search(r'(?<!\w)'+re.escape(base.casefold())+r'(?!\w)',name.casefold())
    if not m: return False
    known={'P':set(),'S':set()}
    for n,side in c.execute("select distinct name,side from "+legacy.table()+" where slot=? and pool='normal'",(slot,)):
        if side in known and n: known[side].add(' '.join(n.casefold().split()))
    before=' '.join(name.casefold()[:m.start()].split())
    after=' '.join(name.casefold()[m.end():].split())
    return (not before or before in known['P']) and (not after or after in known['S'])

def rune_ok(c,slot,text,names=()):
    """A rune line is trusted only as a whole number of copies of one socketable record of this class."""
    bonded=bool(re.match(r'^Bonded: *',text,re.I))
    text=re.sub(r'^Bonded: *','',text,flags=re.I)
    shape,values=parse(counted(text))
    if any(x!=y for x,y in values): return False
    shown=[x for x,_ in values]
    # Sum different grades only when the export identifies the exact runes.
    if 1<len(names)<=6:
        parts=[]
        for name in names:
            options=[parse(counted(r[0])) for r in c.execute("SELECT DISTINCT effect FROM "+legacy.table()+" WHERE slot=? AND pool=? AND name=?",(slot,'bonded' if bonded else 'socketable',name)) if r[0]]
            relevant=[v for k,v in options if same_shape(k,shape,shown)]
            if len(relevant)>1:break
            if relevant:parts.append(relevant[0])
        else:
            if parts and all(sum(lo for lo,hi in group)<=v<=sum(hi for lo,hi in group)
                             for group,(v,_) in zip(zip(*parts),values)):return True
    for (effect,) in c.execute("select distinct effect from "+legacy.table()+" where slot=? and pool in ('socketable','bonded')",(slot,)):
        if bonded:
            # Multi-line bonded records are joined without a space by the original export.
            pieces=re.split(r'(?<=[a-zA-Z])(?=[+]\d|Adds? \d)',effect or '')
            if len(pieces)>1 and any(implicit_matches(part,text) or
                    any(implicit_matches(re.sub(r'\d+',lambda m:str(int(m[0])*copies),part),text)
                        for copies in range(2,7)) for part in pieces):return True
        actual,bounds=parse(counted(effect or ''))
        if len(bounds)!=len(values) or not same_shape(actual,shape,shown): continue
        for copies in range(1,7):
            if all(min(lo,hi)*copies<=v<=max(lo,hi)*copies for (lo,hi),(v,_) in zip(bounds,values)): return True
    return False

# Patch 1.0.0 buffed Body, Mind, Glacial, Desert, and Storm Runes (https://pathofexile2.com/community/post/683).
# Pre-1.0.0 PoB/poe.ninja exports may carry the older per-socket values for matching slot classes and exact grades.
HISTORICAL_RUNES = (
    ('armour', r'^\+([0-9]+) to maximum Life$', {
        'lesser body rune': (30,),
        'body rune': (45,),
        'greater body rune': (60,),
    }),
    ('martial', r'^Leeches ([0-9]+)% of Physical Damage as Mana$', {
        'lesser mind rune': (3,),
        'mind rune': (4,),
        'greater mind rune': (4, 5),
    }),
    ('martial', r'^Leeches ([0-9]+)% of Physical Damage as Life$', {
        'lesser body rune': (3,),
        'body rune': (4,),
        'greater body rune': (4, 5),
    }),
    ('caster', r'^Gain ([0-9]+)% of Damage as Extra Cold Damage$', {
        'lesser glacial rune': (6,),
        'glacial rune': (8,),
        'greater glacial rune': (10,),
    }),
    ('caster', r'^Gain ([0-9]+)% of Damage as Extra Fire Damage$', {
        'lesser desert rune': (6,),
        'desert rune': (8,),
        'greater desert rune': (10,),
    }),
    ('caster', r'^Gain ([0-9]+)% of Damage as Extra Lightning Damage$', {
        'lesser storm rune': (6,),
        'storm rune': (8,),
        'greater storm rune': (10,),
    }),
)

_ARMOUR_SLOTS = {'Bucklers', 'Crest_Shields', 'Tower_Shields', 'Targes', 'Foci', 'Focus'}
_ARMOUR_PREFIXES = ('Body_Armours', 'Helmets', 'Gloves', 'Boots', 'Shields')
_MARTIAL_SLOTS = {'Bows', 'Crossbows', 'Quarterstaves', 'Spears', 'Flails', 'Daggers', 'Claws', 'Talismans', 'Traps'}
_MARTIAL_PREFIXES = ('One_Hand_', 'Two_Hand_')
_CASTER_SLOTS = {'Wands', 'Staves'}


def _rune_slot_class(slot):
    if not isinstance(slot, str):
        return None
    if slot in _ARMOUR_SLOTS or slot.startswith(_ARMOUR_PREFIXES):
        return 'armour'
    if slot in _MARTIAL_SLOTS or slot.startswith(_MARTIAL_PREFIXES):
        return 'martial'
    if slot in _CASTER_SLOTS:
        return 'caster'
    return None


def historical_rune_ok(slot, text, names):
    """True when an exported rune line matches a documented pre-1.0.0 value for this slot class and exact rune grades."""
    if not names or re.match(r'^Bonded:\s*', text, re.I):
        return False
    slot_class = _rune_slot_class(slot)
    if slot_class is None:
        return False
    from collections import Counter
    norm_names = [' '.join(n.split()).casefold() for n in names if isinstance(n, str)]
    for cls, pattern, grade_values in HISTORICAL_RUNES:
        if cls != slot_class:
            continue
        m = re.fullmatch(pattern, text, re.I)
        if not m:
            continue
        observed = int(m.group(1))
        counts = Counter(n for n in norm_names if n in grade_values)
        if not counts:
            continue
        possible = {0}
        for rune_name, cnt in counts.items():
            possible = {total + val * cnt for total in possible for val in grade_values[rune_name]}
        if observed in possible:
            return True
    return False

def corruption_enchant(c,slot,text):
    """True when the line is a recorded corruption outcome for this class. Says nothing about the item before it."""
    return any(implicit_matches(effect,text) for (effect,) in c.execute(
        "select distinct effect from "+legacy.table()+" where slot=? and pool in ('corrupted','corruption_upgrade')",(slot,)) if effect)

RUNE_MISS='A rune line matches no socketable effect recorded for this class. Structural reconstruction held.'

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
    # A count of one is shown in the singular or in words: "Has 1 Charm Slot", "fire an additional Arrow".
    text=counted(text);template=counted(template)
    if template.startswith('Grants Skill: '):
        text=re.sub(r'^Grants Skill: Level [0-9]+ ', 'Grants Skill: ',text)
        # A minion skill is exported under its gem name: "Skeletal Warrior Minion".
        if text==template+' Minion': text=template
    template=re.sub(r' local weapon implicit hidden .*$', '', template)
    shape,bounds=parse(template)
    actual,values=parse(text)
    whole=lambda n:n==n.to_integral_value()
    return (len(values)==len(bounds) and same_shape(shape,actual,[x for x,_ in values])
            and all(lo<=x<=hi and x==y and (whole(x) or (shape=="# life regeneration per second" and whole(x*10)) or not (whole(lo) and whole(hi)))
                    for (lo,hi),(x,y) in zip(bounds,values)))


def base_boundary(base,rows):
    if base['status']!='ordinary':return False
    expected=base['db_implicit'].split(' / ') if base['db_implicit'] else []
    actual=[r['text'] for r in rows if r['kind']=='separate' and 'rune' not in r['tags'] and 'enchant' not in r['tags']]
    # Multi-implicit belts export the native stat and charm slots in either order.
    from itertools import permutations
    return len(expected)==len(actual) and len(actual)<=5 and any(
        all(implicit_matches(t,x) for t,x in zip(expected,order)) for order in permutations(actual))


_SKILL_STOPWORDS = {
    'a', 'an', 'and', 'as', 'at', 'by', 'for', 'from', 'in', 'into',
    'level', 'minion', 'of', 'on', 'or', 'skill', 'the', 'to', 'trigger', 'with',
}


def _skill_tokens(text):
    return {w for w in re.findall(r'[a-z]+', text.lower()) if len(w) >= 3 and w not in _SKILL_STOPWORDS}


def _skill_matches_trigger(skill_name, trigger_line):
    m = re.match(r'^Trigger\s+(.+)$', trigger_line, re.I)
    if not m:
        return False
    phrase = re.split(r'\b(?:when|on|if|while|after)\b', m.group(1), maxsplit=1, flags=re.I)[0]
    s_tokens = _skill_tokens(skill_name)
    t_tokens = _skill_tokens(phrase)
    for sw in s_tokens:
        for tw in t_tokens:
            if sw == tw:
                return True
            if min(len(sw), len(tw)) >= 5 and (sw.startswith(tw) or tw.startswith(sw)):
                return True
    return False


def base_boundary_granted_skill(base, rows):
    """True when the only implicit mismatch is a native Grants Skill omitted by PoB or one extra Grants Skill from a Trigger explicit."""
    expected = base['db_implicit'].split(' / ') if base['db_implicit'] else []
    actual = [r['text'] for r in rows if r['kind'] == 'separate' and 'rune' not in r['tags'] and 'enchant' not in r['tags']]
    exp_non_skill = [t for t in expected if not t.startswith('Grants Skill: ')]
    act_non_skill = [x for x in actual if not x.startswith('Grants Skill: ')]
    if len(exp_non_skill) != len(act_non_skill) or len(act_non_skill) > 5:
        return False
    from itertools import permutations
    if not any(all(implicit_matches(t, x) for t, x in zip(exp_non_skill, order)) for order in permutations(act_non_skill)):
        return False
    exp_skills = [t for t in expected if t.startswith('Grants Skill: ')]
    act_skills = [x for x in actual if x.startswith('Grants Skill: ')]
    if exp_skills and not act_skills:
        return True
    if len(act_skills) == len(exp_skills) + 1:
        explicit_texts = [r['text'] for r in rows if r['kind'] != 'separate']
        triggers = [t for t in explicit_texts if re.match(r'^Trigger\s+', t, re.I)]
        if not triggers:
            return False
        for i, extra in enumerate(act_skills):
            rest = act_skills[:i] + act_skills[i + 1:]
            if not any(all(implicit_matches(t, x) for t, x in zip(exp_skills, order)) for order in permutations(rest)):
                continue
            m = re.fullmatch(r'Grants Skill:\s*Level\s+[0-9]+\s+(.+)', extra, re.I)
            if m and any(_skill_matches_trigger(m.group(1), tr) for tr in triggers):
                return True
    return False


def read_item(c,text,base_id=None):
    if not isinstance(text,str) or len(text)>24000: raise ValueError('Expected one item (up to 24,000 characters).')
    text=text.lstrip('\ufeff')
    if BREAKS.search(text):
        raise ValueError('Unsupported control or line-break character. Paste plain text with one stat per line.')
    lines=[s.strip() for s in re.split('\r\n|\n|\r',text) if s.strip()]
    if any(len(s)>512 for s in lines) or len(lines)>150: raise ValueError('Item block is too large.')
    rarity=[s.split(':',1)[1].strip().lower() for s in lines if s.lower().startswith('rarity:')]
    if len(rarity)!=1 or rarity[0] not in ('normal','magic','rare','unique'):
        raise ValueError('Include a single Rarity field in English.')
    ilvl=number(lines,'Item Level',True)
    if not 1<=ilvl<=100: raise ValueError('Item level must be 1 to 100.')
    implicit_count=number(lines,'Implicits')
    separator=lambda s: bool(re.fullmatch('-{4,}',s))
    marker=lambda s: s.lower() in FLAGS or s.lower() in BANNERS
    end=next(i for i,s in enumerate(lines) if separator(s) or s.lower().startswith('item level:'))
    classes=[s.split(':',1)[1].strip().lower() for s in lines if s.lower().startswith('item class:')]
    # Name lines are whatever the header holds besides fields and state markers. PoB puts
    # Unique ID, Quality and its crafting fields between the base name and Item Level.
    names=[s for s in lines[:end] if not HEADER.match(s) and not marker(s)]
    ids=[s.split(':',1)[1].strip() for s in lines if s.lower().startswith('base type id:')]
    if len(ids)>1 or (ids and base_id and base_id!=ids[0]):raise ValueError('Conflicting base IDs.')
    b=base_info(c,names,ids[0] if ids else base_id,classes,lines)
    slot=equipment_slot(b)
    if len(names)>2: raise ValueError('Too many name lines in the item header.')
    if rarity[0]!='magic' and names[-1].casefold()!=b['name'].casefold():
        raise ValueError('The base must be an exact name on its own line for a non-magic item.')
    category=b['category'].lower()
    aliases={category,category+'s',(slot or '').lower().replace('_',' ').split(' dex')[0].split(' int')[0]}
    if len(classes)>1 or (classes and classes[0] not in aliases):
        raise ValueError('Conflicting item class and base name.')
    if not slot: raise ValueError('No audited table mapping for this base type.')
    warnings=[]
    unsafe=[]  # reasons the explicit lines cannot be trusted as the complete, exact set
    if rarity[0] in ('magic','normal') and len(names)!=1:
        unsafe.append('A magic or normal item has one name line. This header has more. Structural reconstruction held.')
    elif rarity[0]=='magic' and not magic_name_ok(c,slot,names[0],b['name']):
        unsafe.append('The magic item name holds words that are not one ordinary prefix name and one ordinary suffix name '
                      'for this class. The base or the header is not trusted. Structural reconstruction held.')
    if b.get('resolved_by'):
        warnings.append('Several bases share this name. This one was chosen from the header defence value and quality. Supply a metadata ID to be certain.')
    if b['status']!='ordinary': warnings.append('Base is special or unaudited. Verify ordinary availability.')
    if b['db_drop_level'] and ilvl<int(b['db_drop_level']):
        warnings.append('Below ordinary base drop level. Check the origin.')
    if rarity[0]=='unique': warnings.append('Unique properties cannot be inferred from ordinary affix tables.')
    flags={s.lower() for s in lines}&FLAGS
    flags|={BANNERS[s.lower()] for s in lines if BANNERS.get(s.lower())}
    if any(s.lower().startswith('crafted:') and s.split(':',1)[1].strip().lower()=='true' for s in lines):
        warnings.append('Built in the Path of Building item crafter. Treat it as a design, not as an observed item.')
    if implicit_count is None: warnings.append('No PoB implicit count. Confirm all implicit, enchant and socket effects before counting explicit lines.')
    level_index=next(i for i,s in enumerate(lines) if s.lower().startswith('item level:'))
    start=level_index
    if implicit_count is not None:
        start=next(i for i,s in enumerate(lines) if s.lower().startswith('implicits:'))
    if start<level_index:
        raise ValueError('Expected the implicit count after the item level.')
    runes=[s.split(':',1)[1].strip() for s in lines if s.lower().startswith('rune:')]
    rows=[]
    rune_misses=[]
    enchants=0
    corrupt=any(s.lower()=='corrupted' for s in lines)
    remaining=implicit_count or 0
    loose=[s for s in lines[end:start] if not (HEADER.match(s) or separator(s) or marker(s))]
    boundary=implicit_count is not None and not loose
    if implicit_count is not None and loose:
        warnings.append('Unrecognized lines before the implicit count. Structural reconstruction held.')
    elif loose:
        warnings.append('Lines above the item level were not read: '+' | '.join(loose[:3])+('' if len(loose)<4 else ' ...'))
    for original in lines[start+1:]:
        if separator(original) or marker(original): continue
        if HEADER.match(original):
            boundary=False
            warnings.append('Metadata after item level needs manual review.')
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
        if set(tags)-TAGS: unsafe.append('Unknown source annotation. Keep this item out of automated plans.')
        if any(k in tags for k in ('implicit','enchant','rune')):
            if 'implicit' not in tags or set(tags)-{'enchant','rune','implicit'}: boundary=False
            if 'enchant' in tags and 'rune' not in tags and not (slot=='Amulets' and line.startswith('Allocates ')):
                enchants+=1
                if corrupt and enchants==1 and corruption_enchant(c,slot,line):
                    warnings.append('Enchant line read as a recorded corruption outcome. The item before the corruption is not known.')
                else: unsafe.append('Enchant line present. Its origin is not modelled. Structural reconstruction held.')
            elif 'rune' in tags and not rune_ok(c,slot,line,runes):
                if historical_rune_ok(slot, line, runes):
                    warnings.append('Exporter rune line matches a pre-1.0.0 Body/Glacial/Mind/Elemental Rune value (buffed in 1.0.0); explicit affixes are unaffected.')
                else:
                    rune_misses.append(line)
                    unsafe.append(RUNE_MISS)
            rows.append(dict(text=line,tags=tags,matches=[],kind='separate'))
            continue
        flags|={t for t in tags if t in ('corrupted','scourge')}
        matches=[]
        for status,pool,side,family,level,name,effect,url in lookup(c,slot,line,ilvl):
            matches.append(dict(status=status,pool=pool,side=side,family=family,level=level,name=name,effect=effect,url=url))
        rows.append(dict(text=line,tags=tags,matches=matches,kind='candidate' if matches else 'unresolved'))
    flags=sorted(flags)
    if flags: warnings.append('Special item state. No ordinary crafting assumption.')
    explicit=[r for r in rows if r['kind']!='separate']
    if rarity[0]=='normal' and explicit:
        unsafe.append('A normal item cannot carry explicit lines. Check the rarity and the implicit count.')
    if any(s.lower()=='fractured item' for s in lines) and not any('fractured' in r['tags'] for r in explicit):
        unsafe.append('Marked as a fractured item, but no line carries the fractured tag. The fractured line is unknown.')
    # A special line whose family names several families blocks each of them.
    for r in explicit:
        if not set(r['tags'])&{'crafted','desecrated'}: continue
        joint={t for m in r['matches'] if m['pool']!='normal' and '/' in (m['family'] or '') for t in m['family'].split('/')}
        if any(m['pool']=='normal' and m['family'] in joint for o in explicit if o is not r for m in o['matches']):
            unsafe.append('A tagged special line shares a compound family with another line. Not a legal combination in this model.')
    if any(m['status']=='below ordinary threshold' for r in rows for m in r['matches']):
        warnings.append('At least one literal tier is above item level. Consider merged effects or another source.')
    if any('crafted' in r['tags'] for r in rows):
        warnings.append('Crafted modifier present. Do not assume another crafted addition is available.')
    if any('fractured' in r['tags'] for r in rows):
        warnings.append('Fracture present. Mark checks, when shown, only test possible prior history, not eligibility for a new mark.')
    if remaining: raise ValueError('Fewer implicit lines than declared.')
    # What a caller needs to tell a line boundary problem from a base or socket record that differs.
    native=[r for r in rows if r['kind']=='separate' and 'rune' not in r['tags'] and 'enchant' not in r['tags']]
    checks=dict(lines=boundary,implicit=True,runes=rune_misses,unsafe=[u for u in unsafe if u!=RUNE_MISS],
                implicit_count=len(native)==len(b['db_implicit'].split(' / ') if b['db_implicit'] else []))
    if b['status']=='ordinary' and not base_boundary(b,rows):
        if base_boundary_granted_skill(b, rows):
            warnings.append('Confirm the native or triggered Grants Skill implicit in-game; the export added or omitted a Grants Skill line.')
        else:
            warnings.append('The implicit lines do not match the base. Check the implicit count before planning.')
            boundary=False
            checks['implicit']=False
    if unsafe:
        boundary=False
        warnings.extend(unsafe)
    if implicit_count is not None and not boundary: warnings.append('Uncertain explicit line boundary. Review the input manually.')
    if any(r['kind']=='unresolved' for r in rows):
        warnings.append('Some lines have no single-record literal match. They may be merged or hybrid stats, advanced text, special effects or unsupported.')
    return dict(patch=snapshot()['patch'],base=b,slot=slot,ilvl=ilvl,rarity=rarity[0],flags=flags,explicit_boundary=boundary,
                warnings=list(dict.fromkeys(warnings)),rows=rows,checks=checks,
                scope='Individual line candidates only. A matching effect does not prove its origin or crafting order.')

def _floor(c,item):
    """(checks, fractured lines left without a verdict because their family is not settled)."""
    if not mark_class(item['slot']) or item['base']['status']!='ordinary':return [],[]
    if item['rarity']!='rare' or item['flags'] or not item['explicit_boundary']:return [],[]
    if item['base']['db_drop_level'] and item['ilvl']<int(item['base']['db_drop_level']):return [],[]
    structure=item.get('structure') or {}
    if structure.get('status')!='candidate' or not structure.get('explanations'):return [],[]
    results,open_lines=[],[]
    seen=set()
    for idx,row in enumerate(item['rows']):
        if row['tags']!=['fractured'] or row['kind']=='separate' or idx not in structure['ordinary_row_indices']: continue
        line=structure['ordinary_row_indices'].index(idx)
        options=[]
        for ex in structure['explanations']:
            for m in ex['ordinary']:
                key=('P' if m['side']=='prefix' else 'S',m['family'],m['mod_level'])
                if key not in options and any(x['line_index']==line for x in m['contributions']): options.append(key)
        # Several tiers of one family stay conditional readings. Several families mean the modifier is not identified.
        if len({(side,family) for side,family,_ in options})!=1:
            open_lines.append(row['text'])
            continue
        for side,family,level in options:
            if (side,family,level) in seen:continue
            seen.add((side,family,level))
            checks=evidence(c,item['slot'],item['ilvl'],side,family,level)
            results.append(dict(text=row['text'],side=side,family=family,mod_level=level,checks=checks,
                 assumption='Conditional tier reading only. Only if this exact ordinary tier was revealed on this base at this item level and never transformed.'))
    return results,open_lines

def floor_check(c,item):
    """Test the tier gate on an assumed historical reveal, never prove its provenance.

    Covers audited bow and quiver bases only: every verdict needs a trusted line boundary and a
    complete structural reading that names one family for the fractured line. A held, truncated
    or ambiguous structure gives no verdict at all.
    """
    return _floor(c,item)[0]

def inspect(c,text,base_id=None):
    from reconstruct import reconstruct
    result=read_item(c,text,base_id)
    result['structure']=reconstruct(c,result)
    if result['structure'].get('compound_family_conflict') and result['explicit_boundary']:
        # Callers that only look at the boundary must not plan from an illegal source mix.
        result['explicit_boundary']=False
        result['warnings'].append('A tagged special line shares a compound family with another line. Not a legal combination in this model.')
        result['warnings']=list(dict.fromkeys(result['warnings']))
    result['mark_checks'],open_lines=_floor(c,result)
    result['iron_checks']=result['mark_checks'] if result['slot'] in ('Bows','Quivers') else []
    fractured=[r for r in result['rows'] if r['tags']==['fractured'] and r['kind']!='separate']
    if open_lines:
        result['warnings'].append('No mark check for a fractured line that fits several modifier families: '+' | '.join(open_lines))
    elif fractured and not result['mark_checks']:
        result['warnings'].append('No mark check is shown: it needs a rare, unflagged, audited bow or quiver base with a '
                                  'trusted line boundary and one complete, unambiguous structural reading.')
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
