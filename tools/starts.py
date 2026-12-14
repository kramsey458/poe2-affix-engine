"""Conquerors working index. Analyses candidate states, never executes actions."""
from pathlib import Path
from itertools import combinations
import json,sqlite3,argparse,sys
ROOT=Path(__file__).resolve().parents[1]
def connect(write=False):
    c=sqlite3.connect((ROOT/'ice-shot.sqlite').as_uri()+('?mode=rw' if write else '?mode=ro'),uri=True)
    c.row_factory=sqlite3.Row
    return c

def snapshot():
    d=json.loads((ROOT/'data/conquerors-1.0.0b.json').read_text(encoding='utf-8-sig'))
    p=json.loads((ROOT/'data/patch-index.json').read_text(encoding='utf-8-sig'))
    if d['ids']!=[r['id'] for r in p['posts']] or d['ids'][0]!=8442: raise ValueError('Patch mismatch')
    return d

def register():
    d=snapshot()
    with connect(True) as c:
        c.execute('BEGIN')
        c.execute('''CREATE TABLE IF NOT EXISTS start_batches(
          id TEXT PRIMARY KEY,patch TEXT,base_id TEXT,ilvl INTEGER,method TEXT,target TEXT,
          checked INTEGER,accepted INTEGER,materials TEXT,evidence TEXT)''')
        c.execute('DROP TABLE IF EXISTS league_materials')
        c.execute('CREATE TABLE league_materials(patch,checked,name PRIMARY KEY,operation,classes,modifier_floor,source,description,hint)')
        c.execute("DELETE FROM sources WHERE kind='conquerors'")
        c.execute("DELETE FROM search WHERE kind='league'")
        for r in d['items']:
            c.execute('INSERT INTO league_materials VALUES(?,?,?,?,?,?,?,?,?)',(d['patch'],d['checked'],r['name'],r['operation'],' '.join(r['classes']),r['floor'],r['url'],r['description'],r['hint']))
            c.execute("INSERT INTO sources VALUES('conquerors',?)",(r['url'],))
        c.execute("INSERT INTO search SELECT 'league',name,description||' '||classes FROM league_materials")
        c.execute('DROP VIEW IF EXISTS magic_candidates')
        c.execute("""CREATE VIEW magic_candidates AS
        SELECT m.slot,m.side,m.family,m.name,m.level,m.effect,m.source,
        (select max(t.level) from game_data t where t.slot=m.slot and t.pool='normal' and t.family=m.family and t.side=m.side) as max_tier_level,
        (select group_concat(distinct e.name) from game_data e where e.slot=m.slot and e.pool='essence' and e.family=m.family and e.side=m.side and e.name like '%Essence%' and e.name not like '%Infinite%') as same_family_essences
        FROM game_data m WHERE pool='normal' and slot in ('Bows','Quivers')""")
        print('Snapshot',d['patch'],'magic tiers',c.execute('SELECT COUNT(*) FROM magic_candidates').fetchone()[0],'mark references',c.execute("select count(*) from league_materials where operation!='start'").fetchone()[0])

def inspect_base(c,name,ilvl,lines):
    if type(ilvl)!=int or not 1<=ilvl<=100: raise ValueError('Need the actual integer item level')
    rows=c.execute('SELECT * FROM base_records JOIN base_audit USING(base_id) WHERE (name=? COLLATE NOCASE OR base_id=?)',(name,name)).fetchall()
    if len(rows)!=1 or rows[0]['status']!='ordinary':raise ValueError('Unknown, ambiguous or special base. Check exact metadata ID and availability.')
    b=rows[0]
    if ilvl<int(b['db_drop_level']):raise ValueError('Below ordinary drop level. Special origin needs manual review.')
    slot=b['category']+'s'
    if not 1<=len(lines)<=2:raise ValueError('Supply one or two natural magic affixes')
    seen={}
    for family,level in lines:
        if type(level)!=int or level>ilvl:raise ValueError('Invalid ordinary modifier level')
        ms=c.execute('SELECT * FROM magic_candidates WHERE slot=? and family=? and level=?',(slot,family,level)).fetchall()
        if len(ms)!=1 or ms[0]['side'] in seen:raise ValueError('Missing tier, ambiguous family or duplicate magic side')
        seen[ms[0]['side']]=dict(ms[0])
    held={m['family'] for m in seen.values()}
    choices=[]
    for r in c.execute("""SELECT DISTINCT name,side,family,effect,source FROM game_data WHERE slot=? AND pool='essence'
        AND name LIKE '%Essence%' AND name NOT LIKE '%Infinite%' AND side IN ('P','S') ORDER BY name""",(slot,)):
        if r['family'] in held:continue
        p=int('P' in seen)+int(r['side']=='P')
        s=int('S' in seen)+int(r['side']=='S')
        choices.append(dict(r)|{'if_accepted':[p,s],'augmentation_can_block':r['side'] not in seen and bool(c.execute("SELECT 1 FROM magic_candidates WHERE slot=? AND family=? AND side=? AND level<=?",(slot,r['family'],r['side'],ilvl)).fetchone())})
    return {'base':b['name'],'id':b['base_id'],'ilvl':ilvl,'drop_level':b['db_drop_level'],'implicit':b['db_implicit'],'native_aps':b['db_aps'],'native_crit':b['db_crit'],'source':b['db_page'],'natural_lines':seen,'essence_leads':choices,'other_branch':'Regal adds one random line. Inspect before proposing a mark.','scope':'Research only. Ordinary uncorrupted magic candidate. Check exact rolls, requirements and currency eligibility separately. No direct marking of magic assumed.'}

def consumed(starts,spent,successful):
    """Account for a recorded batch. Denominator includes rejected starts, even zero success."""
    if type(starts)!=int or type(successful)!=int or not 0<=successful<=starts or starts<1 or any(type(n)!=int or n<0 for n in spent.values()):raise ValueError('Bad batch counts')
    return {'bases_checked':starts,'materials_spent':spent,'accepted':successful,
        'observed_bases_per_accept':starts/successful if successful else None,
        'observed_spend_per_accept':{k:v/successful for k,v in spent.items()} if successful else None}

def record_batch(c, *, batch_id, base_id, ilvl, method, target, checked, accepted, materials, evidence):
    if not all(isinstance(v,str) and v.strip() for v in [batch_id,base_id,method,target,evidence]):
        raise ValueError('Need an exact base, method, target and recorded batch source')
    row=c.execute("select * from base_audit where base_id=? AND status='ordinary'",(base_id,)).fetchone()
    if not row or type(ilvl)!=int or not int(row['db_drop_level'])<=ilvl<=100:raise ValueError('Check base and item level')
    if not isinstance(materials,dict) or not all(isinstance(k,str) and k.strip() for k in materials):
        raise ValueError('Count each currency separately')
    result=consumed(checked,materials,accepted)
    c.execute('insert into start_batches values (?,?,?,?,?,?,?,?,?,?)',
              (batch_id,snapshot()['patch'],base_id,ilvl,method,target,checked,accepted,json.dumps(materials,sort_keys=True),evidence))
    return result

def mark_subsets(affixes,fractured=False):
    """(side, disposition) for ordinary rare explicit lines. Only enumerate junk replacement sets.
    Counts are structural deductions for a full refill under 3+3 capacity. No random rolls inferred.
    """
    if fractured:return []
    if any(s not in ('P','S') or d not in ('keep','junk') for s,d in affixes):raise ValueError('Inspect each ordinary line')
    if any(sum(s==side for s,d in affixes)>3 for side in 'PS'):raise ValueError('Outside ordinary rare capacity')
    junk=[i for i,(_,d) in enumerate(affixes) if d=='junk']
    result=[]
    for n in range(1,len(junk)+1):
        for indices in combinations(junk,n):
            free=[3-sum(s==side and i not in indices for i,(s,d) in enumerate(affixes)) for side in 'PS']
            splits=[(p,n-p) for p in range(n+1) if p<=free[0] and n-p<=free[1]]
            result.append({'replace_zero_based':indices,'marks':n,'capacity_permits_P_S':splits})
    return result

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--register',action='store_true')
    p.add_argument('--batch',type=Path,help='Journal one observed batch from a JSON file')
    p.add_argument('--base')
    p.add_argument('--ilvl',type=int)
    p.add_argument('--line',nargs=2,action='append',metavar=('FAMILY','MOD_LEVEL'))
    a=p.parse_args()
    if a.register:register()
    elif a.batch:
        with connect(True) as c:print(json.dumps(record_batch(c,**json.loads(a.batch.read_text(encoding='utf-8-sig'))),indent=2))
    elif a.base and a.line:
        try:print(json.dumps(inspect_base(connect(),a.base,a.ilvl,[(f,int(v)) for f,v in a.line]),ensure_ascii=False,indent=2))
        except ValueError as e:p.error(str(e))
    else:p.error('Provide --base, --ilvl and --line or --register')
