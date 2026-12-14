"""Capture dated references. Refuse to overwrite a snapshot or accept patch drift."""
import re, json, hashlib, html, requests
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
def sha(data):return hashlib.sha256(data).hexdigest()
def plain(x):
    return x.get('text','')+''.join(plain(y) for y in x.get('content',[]))+ ('\n' if x.get('type') in ['paragraph','heading'] else '')
def fetch(url):
    r=requests.get(url,headers={'User-Agent':'PoE2SSFIceShotResearch/1.0 (public patch research)'},timeout=25)
    r.raise_for_status()
    return r
def capture():
    saved=json.loads(Path('data/patch-index.json').read_text(encoding='utf-8-sig'))['posts']
    url='https://pathofexile2.com/internal-api/community/posts?limit=20&offset=0&sort=new&tags%5B%5D=patch-notes'
    feed=fetch(url).json()['data']
    if [(r['id'],sha(plain(r['content']).encode())) for r in feed]!=[(r['id'],r['sha256']) for r in saved]:
        raise RuntimeError('Patch feed changed. Review affected claims before advancing the snapshot.')
    out={'checked':datetime.now(timezone.utc).isoformat(),'patch':'1.0.0b','feed':url,'ids':[p['id'] for p in feed]}
    items={}
    for stem,names,classes in [
        ('Iron','Crimson Sanguine Sovereign','weapon quiver'),
        ('Hide','Scarlet Incurable Undying','armour belt'),
        ('Gold','Vermilion Auric Eternal','amulet ring')]:
        for title,minimum in zip(names.split(),[None,35,50]):
            items[title+' '+stem]=('replace',classes,minimum)
    for stem,classes in [('Copper','weapon quiver'),('Leather','armour belt'),('Silver','amulet ring')]:
        items['Crimson '+stem]=('upgrade',classes,None)
    items['Raw Bloodstone']=('replace','jewel',None)
    for name,classes in [('Komaki','weapon'),('Eldra','armour'),('Rithva','amulet ring'),('Sevira','amulet belt')]:
        items['Bloodvial of '+name]=('blood',classes,None)
    for key in ['Orb of Transmutation','Orb of Augmentation','Regal Orb','Greater Essence of Abrasion','Greater Essence of Haste','Greater Essence of Ice']:
        items[key]=('start','check class',None)
    def get(name):
        category,classes,minimum=items[name]
        url='https://poe2db.tw/us/'+name.replace(' ','_')
        raw=fetch(url).content
        page=raw.decode()
        desc=re.search(r'<meta property="og:description" content="([^"]+)"',page)
        explicit=re.search(r'<div class="explicitMod">(.*?)</div>',page,re.S)
        if not (desc or explicit): raise ValueError(name)
        text=html.unescape(desc[1] if desc else re.sub(r'<[^>]+>','',explicit[1]))
        hint=re.search(r'Right click this item then left click [^<\n]+',page)
        if category!='start' and 'mark' not in text.lower():raise ValueError(name)
        return dict(name=name,operation=category,classes=classes.split(),floor=minimum,description=' '.join(text.split()),hint=hint[0].strip() if hint else None,url=url,sha256=sha(raw))
    with ThreadPoolExecutor(3) as pool:out['items']=list(pool.map(get,items))
    for k in ['Forgemarks','Bloodmarks','Minimum_Modifier_Level','Conquerors_of_Wraeclast','Modifiers','Fractured_Modifiers']:
        link='https://poe2db.tw/us/'+k
        out[k]={'source':link,'sha256':sha(fetch(link).content)}
    with open('data/conquerors-1.0.0b.json','x',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print('Patch matched',len(feed),'posts.',len(items),'references captured.')
if __name__=='__main__':capture()
