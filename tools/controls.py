"""Generate possible one-step moves from versioned class/effect data. Never asserts a drop rate."""
import sqlite3,json,csv,re,hashlib
from collections import defaultdict
from pathlib import Path
c=sqlite3.connect("ice-shot.sqlite")
c.execute("BEGIN")
c.execute("drop table if exists control_candidates")
c.execute("create table control_candidates(slot text,from_state text,material text,add_side text,add_family text,effect text,requires_free text,source text,scope text)")
rows=[]
for slot,side,family,name,effect,source in c.execute("select distinct slot,side,family,name,effect,source from game_data where pool='essence' and side in ('P','S') order by slot,name"):
 if not name or 'Infinite' in name or not family:continue
 if 'Essence' not in name:continue
 rows.append((slot,'ordinary magic 1P1S',name,side,family,effect,'No '+family+' conflict, compatible base, final level and client acceptance',source,'generated candidate only'))
c.executemany('insert into control_candidates values (?,?,?,?,?,?,?,?,?)',rows)
c.execute('drop table if exists sample_scenarios')
with open('data/scenarios.csv',encoding='utf-8-sig') as f:
 reader=csv.reader(f)
 columns=next(reader)
 assert len(columns)==16
 c.execute('create table sample_scenarios ('+','.join(columns)+')')
 c.executemany('insert into sample_scenarios values ('+','.join(['?']*len(columns))+')',reader)

c.execute("create table if not exists review_gate(checkpoint text,scope text,status text,notes text)")
c.execute("insert into review_gate select ?,?,?,? where not exists(select 1 from review_gate)",('2026-12-14','1.0.0b','working','Consult review.md before use. No generated candidate is a validated recipe.'))

c.commit()
print('Candidate additions',len(rows))
c.close()
