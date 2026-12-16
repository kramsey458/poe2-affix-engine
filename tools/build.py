"""Create the offline SQLite index from the public snapshot, preserving local journals."""
import csv
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8-sig"))

def csvrows(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))[1:]

def rebuild(c):
    def table(name, columns, rows):
        c.execute(f"DROP TABLE IF EXISTS {name}")
        c.execute(f"CREATE TABLE {name} ({columns})")
        args = ",".join("?" for _ in columns.split(","))
        c.executemany(f"INSERT INTO {name} VALUES ({args})", rows)

    def records(table_name, filename):
        data = load(filename)
        keys = list(data[0])
        if not all(k.isidentifier() and k.isascii() for k in keys):
            raise ValueError("Invalid record field")
        table(table_name, ",".join(keys), ([row[k] for k in keys] for row in data))

    c.execute("BEGIN")
    table("game_data", "slot,pool,side,family,level INTEGER,db_raw_untrusted,name,effect,tags,source", csvrows("mods.csv")+csvrows("expanded-mods.csv"))
    table("recipes", "id,slot,rarity,prefixes INTEGER,suffixes INTEGER,conditions,materials,steps,outcome,recovery,evidence,sources", load("recipes.json"))
    table("compared", "slot,side,family,level INTEGER,name,effect,mod_id,model_weight REAL,rolls,db_raw_untrusted,source", csvrows("bow-quiver-audit.csv"))
    table("weight_audit", "slot,side,family,level INTEGER,beta_id,coe_main REAL,coe_beta REAL,poe2db_raw REAL,status", csvrows("weight-audit.csv"))
    table("patches", "id INTEGER,title,url,sha256", ((p["id"],p["title"],p["url"],p["sha256"]) for p in load("patch-index.json")["posts"]))
    table("meta", "league,levels,sample INTEGER,source,section,metric,display_pct REAL", ((p["league"],p["levels"],p["sample"],p["source"],*row) for p in load("meta.json") for row in p["rows"]))
    table("gear", "sample_no INTEGER,char_level INTEGER,item_text", ((i,p["level"],item) for i,p in enumerate(load("gear.json"),1) for item in p["gear"]))
    table("creators", "url,creator,title,published,views INTEGER,caption_status,language,caption_type,seconds INTEGER,after_launch", csvrows("creators.csv"))
    table("video_events", "video_id,seconds INTEGER,kind,action,result", load("events.json"))
    records("community_leads","community.json")
    records("video_leads","video-leads.json")
    records("video_observations","video-inventory.json")
    c.execute("DROP VIEW IF EXISTS video_inventory")
    c.execute("CREATE VIEW video_inventory AS SELECT a.*,b.classification,b.study_access FROM video_observations a LEFT JOIN video_leads b USING(ytid)")
    c.execute("CREATE INDEX game_lookup ON game_data(slot,pool,side,level)")
    # Pre-1.0 tables: only for reading an item made before patch 1.0.0. Never for a 1.0.0b plan.
    import legacy
    legacy.rebuild(c)
    for name in ("compared","weight_audit"):
        c.execute(f"CREATE UNIQUE INDEX {name}_lookup ON {name}(slot,side,family,level)")
    n=c.execute("""SELECT count(*) FROM game_data g
        JOIN compared a USING(slot,side,family,level) JOIN weight_audit w USING(slot,side,family,level)
        WHERE g.pool='normal' AND g.effect=a.effect AND g.name=a.name
        AND CAST(g.db_raw_untrusted AS REAL)=w.poe2db_raw""").fetchone()[0]
    if n!=241:
        raise ValueError("Affix or audit snapshot changed. Reconcile the data before rebuilding.")
    c.execute("CREATE TABLE IF NOT EXISTS trials(recorded_utc,patch,recipe,before_item,inputs,after_item,decision)")
    table("sources","kind,url",sorted({("recipe",x) for r in load("recipes.json") for x in r[-1].split()}))
    for kind,source in [("patch","patches"),("video","creators"),("community","community_leads"),("video lead","video_leads")]:
        c.execute(f"INSERT INTO sources SELECT DISTINCT ?,url FROM {source}",(kind,))
    c.execute("INSERT INTO sources SELECT DISTINCT 'game',source FROM game_data")
    c.execute("INSERT INTO sources SELECT DISTINCT 'ladder',source FROM meta")
    c.execute("DROP TABLE IF EXISTS search")
    c.execute("CREATE VIRTUAL TABLE search USING fts5(kind,ref,body)")
    for query in (
        "SELECT 'recipe',id,slot||' '||conditions||' '||materials||' '||steps||' '||outcome||' '||recovery FROM recipes",
        "SELECT 'affix',slot,family||' '||effect||' '||tags FROM game_data",
        "SELECT 'video',video_id||'@'||coalesce(seconds,'-'),action||' '||result FROM video_events",
        "SELECT 'equipment',sample_no,item_text FROM gear",
        "SELECT 'community',entry,language||' '||patch_note||' '||url FROM community_leads",
        "SELECT 'video lead',ytid,study_access||' '||creator||' '||title||' '||stamp||' '||reported_steps||' '||url FROM video_leads WHERE classification='lead'",
    ):
        c.execute("INSERT INTO search "+query)

def main():
    db=ROOT/"ice-shot.sqlite"
    with closing(sqlite3.connect(db)) as c,c:
        rebuild(c)
    for args in (["register.py"],["controls.py"],["starts.py","--register"],["index.py"]):
        subprocess.run([sys.executable,"tools/"+args[0],*args[1:]],check=True,cwd=ROOT)
    with closing(sqlite3.connect(db)) as c:
        if c.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Database integrity check failed")
    print("Built ice-shot.sqlite and Affix-index.html")

if __name__=="__main__":
    main()
