"""Three-source provenance audit. No authoritative server probabilities are assigned."""
import json,csv,sqlite3,hashlib
from pathlib import Path
from collections import Counter
source='https://beta.craftofexile.com/json/poe2/1.0.0.1/data.json?v=1797119469'
cache=Path('data/coe-beta.raw')
if not cache.exists():
    import requests
    response=requests.get(source,timeout=45)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest()!='645e5eddd46d1f8037bbf25691ec26df94aef1b65dae508b2a5997becdab14be':
        raise ValueError('Source changed. Review before refreshing the audit.')
    cache.write_bytes(response.content)
raw=cache.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='645e5eddd46d1f8037bbf25691ec26df94aef1b65dae508b2a5997becdab14be'
s=raw.decode()
d=json.JSONDecoder().raw_decode(s[s.index('{'):])[0]
def index(k):return {str(x['id']):x for x in d[k]['entries']}
classes,mods,groups,families=map(index,['classes','mods','modgroups','families'])
values={}
for cid,slot,icon in [('57','Bows','bow_1'),('36','Quivers','quiver_v2')]:
    assert classes[cid]['icon']==icon
    for mid,w in d['classmods'][cid].items():
        m=mods[mid]
        g=groups[str(m['group'])]
        if g['domain']!=1 or g['influence']!=6 or g['type'] not in (1,2):continue
        family='/'.join(families[str(x)]['key'] for x in g['families'])
        key=(slot,'PS'[g['type']-1],family,m['minlvl'])
        assert key not in values
        values[key]=(m['key'],w)
db=sqlite3.connect('ice-shot.sqlite')
out=[]
for row in db.execute('SELECT slot,side,family,level,model_weight,cast(db_raw_untrusted as real) FROM compared ORDER BY 1,2,3,4'):
    key=row[:4]
    tag,w=values.pop(key)
    old,raw_db=row[4:]
    status='raw 1, unresolved' if raw_db==1 else 'main differs' if w==raw_db!=old else 'all match, unverified' if w==raw_db==old else 'other disagreement'
    out.append((*key,tag,old,w,raw_db,status))
assert not values and len(out)==241
with db:
    db.execute('BEGIN')
    db.execute('DROP TABLE IF EXISTS weight_audit')
    db.execute('CREATE TABLE weight_audit(slot,side,family,level,beta_id,coe_main,coe_beta,poe2db_raw,status)')
    db.executemany('INSERT INTO weight_audit VALUES(?,?,?,?,?,?,?,?,?)',out)
    db.execute("DELETE FROM sources WHERE kind='weight audit'")
    db.executemany("INSERT INTO sources VALUES('weight audit',?)",[(u,) for u in (source,'https://www.craftofexile.com/changelog?game=poe2','https://www.craftofexile.com/weightings?game=poe2','https://poe2db.tw/us/weightings')])
with open('data/weight-audit.csv','w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f)
    writer.writerow([r[1] for r in db.execute('pragma table_info(weight_audit)')])
    writer.writerows(out)
print(Counter(x[-1] for x in out))
print('main vs beta',sum(x[5]!=x[6] for x in out))
db.close()
