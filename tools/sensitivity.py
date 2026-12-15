"""Build the separately labelled comparison inputs from the pinned CoE beta file."""
import sys
import sqlite3
from functools import lru_cache
from pathlib import Path
import json,hashlib
from collections import Counter,defaultdict

ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/'data'/'sensitivity.json'
SOURCE='https://beta.craftofexile.com/json/poe2/1.0.0.1/data.json?v=1797119469'
DIGEST='645e5eddd46d1f8037bbf25691ec26df94aef1b65dae508b2a5997becdab14be'
# Explicit class identities matter. Some one- and two-handed family tables coincide.
IDS={'Body_Armours_dex_int':2,'Body_Armours_int':3,'Body_Armours_str_dex_int':6,'Body_Armours_str_int':7,
     'Gloves_dex':17,'Gloves_dex_int':18,'Gloves_int':19,'Gloves_str':20,'Gloves_str_dex':21,'Gloves_str_int':23,
     'Rings':33,'Amulets':34,'Belts':35,'Foci':39,'Spears':43,'Flails':44,'Wands':45,'Daggers':51,'Claws':52,
     'One_Hand_Axes':53,'One_Hand_Swords':54,'One_Hand_Maces':55,'Sceptres':56,'Staves':59,'Quarterstaves':65,
     'Two_Hand_Axes':66,'Two_Hand_Swords':67,'Two_Hand_Maces':68,'Talismans':90,'Traps':107}

def build(raw,c):
    if hashlib.sha256(raw).hexdigest()!=DIGEST:raise ValueError('Unexpected beta snapshot')
    text=raw.decode()
    data=json.JSONDecoder().raw_decode(text[text.index('{'):])[0]
    def index(k):return {str(x['id']):x for x in data[k]['entries']}
    mods,groups,families=map(index,['mods','modgroups','families'])
    result={}
    for slot,cid in IDS.items():
        dest=defaultdict(list)
        for mid,w in data['classmods'][str(cid)].items():
            m=mods[mid]
            g=groups[str(m['group'])]
            if g['domain']!=1 or g['influence']!=6 or g['type'] not in (1,2):continue
            fam='/'.join(families[str(x)]['key'] for x in g['families'])
            dest['PS'[g['type']-1],fam,m['minlvl']].append(w)
        rows=list(c.execute("""SELECT side,family,level,cast(db_raw_untrusted as integer)
            FROM game_data WHERE pool='normal' AND slot=?""",(slot,)))
        if not rows or Counter(k[:3] for k in rows)!=Counter({k:len(v) for k,v in dest.items()}):
            raise ValueError('Pool does not match '+slot)
        if any(v>1 and v not in dest[s,f,l] for s,f,l,v in rows):
            raise ValueError('Published weights differ for '+slot)
        # Collisions can contribute only if every sibling has the same weight.
        result[slot]=sorted({(s,f,l,dest[s,f,l][0]) for s,f,l,v in rows if v==1
                             and len(set(dest[s,f,l]))==1 and dest[s,f,l][0]>1})
    return dict(patch='1.0.0b',source=SOURCE,sha256=DIGEST,classes=IDS,rows=result)

@lru_cache(None)
def inputs(slot):
    data=json.loads(FILE.read_text('utf8'))
    if data['patch']!='1.0.0b' or data['sha256']!=DIGEST or data['classes']!=IDS:return {}
    return {(s,k,l):w for s,k,l,w in data['rows'].get(slot,[])}

if __name__=='__main__':
    with sqlite3.connect((ROOT/'ice-shot.sqlite').as_uri()+'?mode=ro',uri=True) as c:
        table=build(Path(sys.argv[1]).read_bytes(),c)
    FILE.write_text(json.dumps(table,sort_keys=True)+'\n',encoding='utf8',newline='\n')
    print(len(table['rows']),sum(map(len,table['rows'].values())))
