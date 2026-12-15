"""Resolve a pinned equipment class and its base-specific pool exclusions."""
import json
from pathlib import Path
from functools import lru_cache

data=Path(__file__).resolve().parents[1]/'data'
@lru_cache(None)
def file(name):
    d=json.loads((data/name).read_text('utf-8-sig'))
    if d['patch']!='1.0.0b':raise ValueError('Base data needs a patch review.')
    return d

@lru_cache(None)
def slots():
    return {s['slot']:s for s in file('expanded-pools.json')['slots'] if s['equipment']}

@lru_cache(None)
def equipment():
    src=file('expanded-pools.json')
    out={b['base_id']:b for b in file('equipment-bases.json')['rows']}
    for b in src['bases']:
        if b['slot'] not in slots():continue
        origin=out.get(b['base_id'],{})
        out[b['base_id']]={**b,**origin,'item_class':slots()[b['slot']]['item_class']}
    return out

@lru_cache(None)
def excludes(key):
    variant=equipment().get(key,{}).get('variant')
    if not variant:return frozenset()
    return frozenset(tuple(x) for x in file('expanded-pools.json')['pool_variants'][variant]['excluded'])
