"""Read-only refresh gate. Compare current release notes, selected class pools and league material references."""
from starts import connect, snapshot,ROOT
from conquerors_snapshot import plain,fetch,sha
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json,re,html
def clean(s):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>','',str(s).replace('<br>', ' '))).split())
def recheck():
    index=snapshot()
    posts=json.loads((ROOT/'data/patch-index.json').read_text(encoding='utf-8-sig'))['posts']
    live=fetch(index['feed']).json()['data']
    # https://pathofexile2.com/community/post/8957 reviewed 2026-12-15 UTC.
    # Encounter, Mutable Star and crash changes. Keep the ingest pin immutable.
    reviewed=[(8957,'30aca6d3973642ab83914978186440b9f7990806ddfb5d9519d675de49aa39a2')]
    expected=reviewed+[(x['id'],x['sha256']) for x in posts]
    if [(x['id'],sha(plain(x['content']).encode())) for x in live]!=expected:raise ValueError('Changed GGG feed. Review before use.')
    print('GGG posts match reviewed feed',len(expected))
    c=connect()
    for slot in ['Bows','Quivers']:
        page=fetch('https://poe2db.tw/us/'+slot).content.decode()
        d=json.JSONDecoder().raw_decode(page.split('new ModsView(')[1])[0]
        for pool in ('normal','essence','perfect_essence','desecrated','bloodmark'):
            cur=Counter(({'1':'P','2':'S'}.get(str(m.get('ModGenerationTypeID')),'other'),'/'.join(m.get('ModFamilyList',[])),int(m['Level']),str(m.get('DropChance','')),clean(m.get('Name','')),clean(m.get('str',m.get('Code',''))),' '.join(m.get('fossil_no',[]))) for m in d.get(pool,[]))
            prev=Counter(tuple(r) for r in c.execute('SELECT side,family,level,db_raw_untrusted,name,effect,tags FROM game_data WHERE slot=? AND pool=?',(slot,pool)))
            if cur!=prev:raise ValueError((slot,pool,'compare changes',list((cur-prev).items())[:2]))
            print(slot,pool,sum(cur.values()))
    def material(r):
        text=fetch(r['url']).content.decode()
        desc=re.search(r'<meta property="og:description" content="([^"]+)"',text)
        explicit=re.search(r'<div class="explicitMod">(.*?)</div>',text,re.S)
        value=html.unescape(desc[1] if desc else re.sub(r'<[^>]+>','',explicit[1]))
        hint=re.search(r'Right click this item then left click [^<\n]+',text)
        if ' '.join(value.split())!=r['description'] or (hint[0].strip() if hint else None)!=r['hint']:raise ValueError(r['name'])
    with ThreadPoolExecutor(3) as pool:list(pool.map(material,index['items']))
    print('Material descriptions unchanged',len(index['items']))
    c.close()
if __name__=='__main__':recheck()
