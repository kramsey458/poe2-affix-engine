"""Turn two full English bow tooltip headers into a scoped comparison."""
import re
from item_reader import read_item
from upgrade import run

RANGE=re.compile(r"([0-9]{1,5})\s*[-–—]\s*([0-9]{1,5})")
FIELD=re.compile(r'(Physical|Cold|Fire|Lightning|Chaos|Elemental) Damage:\s*(.+)',re.I)
APS=re.compile(r'Attacks per Second:\s*([0-9]{1,2}(?:\.[0-9]{1,4})?)',re.I)

def read_display(c,text):
    item=read_item(c,text)
    if item['slot']!='Bows' or item['base']['status']!='ordinary' or item['rarity']=='unique':
        raise ValueError('Use an ordinary non-unique bow with its complete weapon damage header.')
    if 'unidentified' in item['flags'] or item['ilvl']<int(item['base']['db_drop_level']):
        raise ValueError('Check identification and item level before comparing.')
    display={}
    for line in text.splitlines():
        line=re.sub(r'\s*\(augmented\)\s*$','',line.strip(),flags=re.I)
        if line.lower().startswith('item level:'): break
        if m:=APS.fullmatch(line):
            if 'aps' in display: raise ValueError('Duplicate attack speed.')
            display['aps']=m[1]
        elif m:=FIELD.fullmatch(line):
            typ=m[1].lower()
            if typ in display or (typ=='elemental' and 'elemental_unassigned' in display):
                raise ValueError('Duplicate damage type.')
            pairs=[]
            for part in m[2].split(','):
                r=RANGE.fullmatch(part.strip())
                if not r or int(r[1])>int(r[2]):raise ValueError('Expected an ordered damage range.')
                pairs.append([int(r[1]),int(r[2])])
            if typ=='elemental' and len(pairs)<=3:
                display['elemental_unassigned']=pairs
            elif typ!='elemental' and len(pairs)==1:display[typ]=pairs[0]
            else: raise ValueError('Check the number of damage ranges.')
        elif re.match(r'.*damage\s*:|attacks per second',line,re.I):
            raise ValueError('Unrecognized damage or attack speed field.')
    if 'elemental_unassigned' in display and {'fire','cold','lightning'} & set(display):
        raise ValueError('Use either separate elements or a combined line, never both.')
    if not {'physical','aps'}<=set(display):
        raise ValueError('Paste the full weapon header with Physical Damage and Attacks per Second above Item Level.')
    return {'label':item['base']['name'],'display':display},item['patch']

def compare(c,current,candidate):
    a,patch=read_display(c,current)
    b,other=read_display(c,candidate)
    if other!=patch: raise ValueError('Patch mismatch.')
    result=run({'patch':patch,'op':'compare','current':a,'candidate':b,
                'scenario':{'name':'Weapon only','skill':'Ice Shot'},'rounding':'any'})
    if result['status']!='OK':raise ValueError('Check the damage ranges and attacks per second.')
    return result
