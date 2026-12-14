"""Optional local import after fetching Craft of Exile main tables."""
from coe import d,mods
import csv,json,sqlite3,re,hashlib
from pathlib import Path
def read(f):return json.loads(Path(f).read_text(encoding="utf-8-sig"))
def csvrows(f):
 with open(f,encoding='utf-8-sig',newline='') as src:return list(csv.reader(src))[1:]
conn=sqlite3.connect('ice-shot.sqlite')
conn.execute('BEGIN')
def table(name,columns,rows):
 conn.execute(f'DROP TABLE IF EXISTS {name}')
 conn.execute(f'CREATE TABLE {name} ({columns})')
 marks=','.join('?' for _ in columns.split(','))
 conn.executemany(f'INSERT INTO {name} VALUES ({marks})',rows)
 print(name,conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0])
def obj(x):return json.dumps(x,ensure_ascii=False)
for key in ['bases','bitems','essences','socketables','catalysts','modifiers','mtypes','mgroups']:
 n={'bitems':'bitem','bases':'base','essences':'essence','socketables':'socketable','catalysts':'catalyst','modifiers':'modifier','mtypes':'mtype','mgroups':'mgroup'}[key]
 table('coe_'+key,'id text,name text,record text',[(x.get('id_'+n),x.get('name_'+n),obj(x)) for x in d[key]['seq']])
classes={x['id_base']:x['name_base'] for x in d['bases']['seq']}
ty={x['id_mtype']:x['name_mtype'] for x in d['mtypes']['seq']}
categories={x['id_mgroup']:x['name_mgroup'] for x in d['mgroups']['seq']}
tiers=[]
for mid,bases in d['tiers'].items():
 m=mods[mid]
 for base,entries in bases.items():
  for e in entries:
   tags=' '.join(ty.get(x,x) for x in (m.get('mtypes') or '').split('|') if x)
   tiers.append([base,classes.get(base),mid,categories.get(m['id_mgroup']),m['affix'],'/'.join(json.loads(m['modgroups']) or []),m['name_modifier'],tags,e['ilvl'],e['weighting'],e['nvalues'],e.get('tord')])
table('coe_tiers','base_id text,slot text,mod_id text,pool text,side text,family text,description text,tags text,level integer,model_weight real,rolls text,tier_order integer',tiers)

conn.commit()
conn.close()
