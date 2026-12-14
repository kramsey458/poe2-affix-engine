"""Pin base data separately from modifier tables and never infer ilvl from level requirement."""
import requests,re,json,hashlib
from pathlib import Path
pob=json.loads(Path('data/pob-check.json').read_text(encoding='utf-8-sig'))
rows=[]
manifest={}
for slot in 'bow quiver body boots gloves helmet belt amulet ring jewel flask'.split():
    url=pob['source']+'Data/Bases/'+slot+'.lua'
    r=requests.get(url,timeout=20)
    if r.status_code==404:
        print('missing',slot)
        continue
    r.raise_for_status()
    manifest[slot]=dict(url=url,sha256=hashlib.sha256(r.content).hexdigest())
    for key,block in re.findall(r'itemBases\["([^"]+)"\] = \{(.*?)\n\}',r.text,re.S):
        def field(k):
            m=re.search(r'\b'+k+r' = "([^"]*)"',block)
            return m[1] if m else None
        def fields(k):
            part=re.search(r'\b'+k+r' = \{([^}]*)\}',block)
            return {a:float(b) for a,b in re.findall(r'(\w+) = (-?[0-9.]+)',part[1])} if part else {}
        weapon=fields('weapon')
        tags=re.findall(r'(\w+) = true',block)
        rows.append(dict(base_id=key,name=field('name'),category=field('type'),subtype=field('subType'),requirements=fields('req'),weapon=weapon,defences=fields('armour'),implicit=field('implicit'),tags=tags,source=url))
    print(slot,len(rows))
assert all(x['name'] for x in rows)
Path('data/bases.json').write_text(json.dumps(dict(manifest=manifest,rows=rows),ensure_ascii=False,indent=2),encoding='utf8')
print([r for r in rows if r['name'] in ('Primed Quiver','Ironwood Shortbow')])
