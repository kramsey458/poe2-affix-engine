"""Explore minimum modifier level boundaries. This is a conditional pool filter only."""
from collections import defaultdict
from contextlib import closing
from starts import connect

RULE_URL = 'https://poe2db.tw/us/Minimum_Modifier_Level'
MARK_URL = 'https://poe2db.tw/us/Forgemarks'

def mark_class(slot):
    if not slot:return None
    from base_pools import slots
    if slot=='Bows' or slots().get(slot,{}).get('kind')=='weapon': return 'weapon'
    if slot in ('Amulets','Rings','Quivers','Belts'): return slot[:-1].lower()
    if slot.startswith(('Gloves_','Boots_','Helmets_','Body_Armours_')): return 'armour'
    return None

def check_level(ilvl):
    if type(ilvl)!=int or not 1<=ilvl<=100:
        raise ValueError('Supply the actual integer item level, 1 through 100.')

def catalog(c,slot):
    """All ordinary tier levels sorted by family, plus this class's recorded floor rules."""
    kind=mark_class(slot)
    if kind is None: raise ValueError('No equipment floor rules for this slot.')
    families=defaultdict(set)
    for side,family,level in c.execute("""SELECT side,family,level FROM game_data
        WHERE slot=? AND pool='normal'""",(slot,)):
        if not family or '/' in family or type(level)!=int:
            raise ValueError('Unexpected family data. Re-audit this slot.')
        families[side,family].add(level)
    if not families: raise ValueError('Unknown equipment table.')
    marks=[(name,floor,source) for name,floor,source,classes in c.execute("""
        SELECT name,modifier_floor,source,classes FROM league_materials
        WHERE operation='replace' AND modifier_floor IS NOT NULL ORDER BY modifier_floor,name""")
        if kind in classes.split()]
    return {k:tuple(sorted(v)) for k,v in families.items()},marks

def evaluate(levels,ilvl,floor):
    """List ordinary level candidates in the assumed family. No ranking by weight."""
    check_level(ilvl)
    check_level(floor)
    if ilvl<floor: return 'item below floor',[]
    available=[n for n in levels if n<=ilvl]
    if not available: return 'family unavailable',[]
    kept=[n for n in available if n>=floor]
    if not kept: return 'family exception unresolved',[]
    return 'ordinary floor applies',kept

def evidence(c,slot,ilvl,side,family,level):
    families,marks=catalog(c,slot)
    levels=families.get((side,family),())
    if type(level)!=int or level not in levels: raise ValueError('No matching ordinary tier.')
    checks=[]
    for mark,floor,url in marks:
        result,eligible=evaluate(levels,ilvl,floor)
        if level>ilvl: result='above ordinary item level'
        elif eligible: result='meets floor only' if level in eligible else 'conflict with floor'
        checks.append(dict(mark=mark,floor=floor,tiers_at_or_above_floor=eligible,
                           result=result,source=url,rule=RULE_URL))
    return checks

def boundaries(c,slot):
    """Compress the item-level axis at each change of the ordinary floor result."""
    families,marks=catalog(c,slot)
    for (side,family),levels in sorted(families.items()):
        for name,floor,source in marks:
            cuts=sorted({floor,*[n for n in levels if floor<=n<=100],101})
            for start,stop in zip(cuts,cuts[1:]):
                status,kept=evaluate(levels,start,floor)
                yield dict(slot=slot,side=side,family=family,mark=name,minimum=floor,
                           first_ilvl=start,last_ilvl=stop-1,status=status,
                           levels=kept,source=source,rule=RULE_URL)

if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('slot')
    parser.add_argument('family')
    args=parser.parse_args()
    with closing(connect()) as db:
        result=[x for x in boundaries(db,args.slot) if x['family']==args.family]
    if not result: parser.error('No such ordinary modifier family.')
    print(json.dumps(result,indent=2))
