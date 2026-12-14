"""Build working rule index and map coverage. Preserve research status on rebuild."""
import sqlite3,json
from pathlib import Path
rules=json.loads(Path('data/rules.json').read_text(encoding='utf-8-sig'))
c=sqlite3.connect('ice-shot.sqlite')
with c:
    c.execute('BEGIN')
    bases=json.loads(Path('data/bases.json').read_text(encoding='utf-8-sig'))['rows']
    c.execute('DROP TABLE IF EXISTS base_records')
    c.execute('CREATE TABLE base_records(base_id TEXT PRIMARY KEY,name,category,subtype,requirements,weapon,defences,implicit,tags,source)')
    c.executemany('INSERT INTO base_records VALUES(?,?,?,?,?,?,?,?,?,?)',[[json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for v in (row[k] for k in ("base_id","name","category","subtype","requirements","weapon","defences","implicit","tags","source"))] for row in bases])
    import csv
    with open('data/base-audit.csv',encoding='utf-8-sig') as f: audit=list(csv.DictReader(f))
    assert len(audit)==48 and all(r['db_drop_level']==r['repoe_drop_level'] for r in audit)
    c.execute('DROP TABLE IF EXISTS base_audit')
    c.execute('CREATE TABLE base_audit(base_id TEXT PRIMARY KEY, status, db_req_level,db_drop_level,db_implicit,db_crit,db_aps,db_phys,db_page)')
    c.executemany('INSERT INTO base_audit VALUES(?,?,?,?,?,?,?,?,?)',[[r[k] for k in ('base_id','status','db_req_level','db_drop_level','db_implicit','db_crit','db_aps','db_phys','db_page')] for r in audit])
    assert c.execute('select count(*) from base_records join base_audit using(base_id)').fetchone()[0]==48
    c.execute('DROP TABLE IF EXISTS rule_examples')
    c.execute('DROP TABLE IF EXISTS rules')
    c.execute('CREATE TABLE rules (id TEXT PRIMARY KEY, scope, area, evidence, claim, test, sources, release)')
    c.execute('CREATE TABLE rule_examples (rule, example, PRIMARY KEY(rule,example))')
    c.execute("DELETE FROM search WHERE kind='rule'")
    for rule in rules:
        c.execute('INSERT INTO rules VALUES(?,?,?,?,?,?,?,?)',(*[rule[k] for k in ('id','scope','area','evidence','claim','test')],json.dumps(rule['sources']),rule['release']))
        c.executemany('INSERT INTO rule_examples VALUES(?,?)',[(rule['id'],x) for x in rule['examples']])
    c.execute("INSERT INTO search SELECT 'rule',id,area||' '||claim||' '||test FROM rules")
    c.execute("DELETE FROM sources WHERE kind='rule'")
    c.executemany("INSERT INTO sources VALUES('rule',?)",[(url,) for url in sorted({url for rule in rules for url in rule['sources']})])
    assert not c.execute('select example from rule_examples except select id from recipes').fetchall()
    c.execute('CREATE TABLE IF NOT EXISTS map_context (tier INTEGER PRIMARY KEY, standard_area_level INTEGER, planning_question TEXT, source TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS coverage (patch TEXT,tier INTEGER,slot TEXT,status TEXT,notes TEXT,primary key(patch,tier,slot))')
    for t in range(1,17):
        focus='baseline' if t<=4 else 'bottleneck' if t<=8 else 'preserve options' if t<=12 else 'durable upgrade' if t<=15 else 'refine'
        c.execute('INSERT OR REPLACE INTO map_context VALUES (?,?,?,?)',(t,64+t,focus,'https://poe2db.tw/us/Waystones'))
    c.execute("INSERT OR IGNORE INTO coverage SELECT DISTINCT '1.0.0b',tier,slot,'unreviewed','' FROM map_context CROSS JOIN game_data")
    assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
    print(len(rules),'research rules,',c.execute('select count(*) from coverage').fetchone()[0],'coverage cells')
c.close()
