"""Read-only search. A match is a candidate to inspect, never automatic approval."""
import sqlite3,argparse,sys
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("query",nargs="?",default="")
p.add_argument("--base",help="PoB base name or fragment")
p.add_argument("--slot",help="PoE2DB class e.g. Bows or Gloves_dex")
p.add_argument("--ilvl",type=int,default=100)
p.add_argument("--side",choices=["P","S"])
p.add_argument("--pool",default="normal")
p.add_argument("--state",nargs=4,metavar=("SLOT","RARITY","P","S"))
p.add_argument("--limit",type=int,default=25)
a=p.parse_args()
sys.stdout.reconfigure(encoding='utf8')
db=Path(__file__).resolve().parent.parent/'ice-shot.sqlite'
c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
if a.base:
 print('First fields: name, ID, status, primary requirement, drop level, crit, APS, physical, implicit, source. Remaining fields are secondary PoB data. None are actual item level. Null primary fields mean unaudited.')
 rows=c.execute('SELECT name,base_id,status,db_req_level,db_drop_level,db_crit,db_aps,db_phys,db_implicit,db_page,requirements,weapon,defences,implicit,source FROM base_records LEFT JOIN base_audit USING(base_id) where name like ? limit ?',('%'+a.base+'%',a.limit))
elif a.state:
 slot,rarity,np,ns=a.state
 if slot not in ['Bow','Quiver'] or rarity not in ['magic','rare'] or max(int(np),int(ns))>(1 if rarity=='magic' else 3) or min(int(np),int(ns))<0:p.error('Use singular Bow or Quiver and a valid magic or rare state.')
 print('Research candidates only. Read review.md. Check level, occupied groups, crafting flags, locks, item requirements and materials manually.')
 sql="""SELECT id,evidence,conditions,materials,steps,outcome,recovery,sources FROM recipes
 WHERE (slot=? OR slot='Bow or Quiver') AND rarity=? AND (prefixes IS NULL OR prefixes=?) AND (suffixes IS NULL OR suffixes=?) AND evidence!='experiment' ORDER BY id"""
 rows=c.execute(sql,(slot,rarity,int(np),int(ns)))
elif a.slot:
 rows=c.execute("""SELECT slot,side,level,name,effect,family,tags FROM game_data WHERE slot=? AND pool=?
 AND (?!='normal' OR level<=?) AND (? IS NULL OR side=?) AND (name||' '||effect||' '||family||' '||tags) LIKE ? ORDER BY family,level DESC LIMIT ?""",(a.slot,a.pool,a.pool,a.ilvl,a.side,a.side,'%'+a.query+'%',a.limit))
elif a.query:
 rows=c.execute('SELECT kind,ref,body FROM search WHERE search MATCH ? ORDER BY rank LIMIT ?',('"'+a.query.replace('"','""')+'"',a.limit))
else:p.error('Enter a phrase, --slot, or --state')
for row in rows:print(' | '.join(str(x) for x in row),end='\n\n')
