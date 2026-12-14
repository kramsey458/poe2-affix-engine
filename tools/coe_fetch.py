import requests,re,html,json,hashlib
from pathlib import Path
from urllib.parse import urljoin
root='https://www.craftofexile.com/'
s=requests.get(root+'?game=poe2',timeout=25).text
base=Path('data/coe')
base.mkdir(exist_ok=True)
assert "current_version='1.0.0'" in s
meta={}
for u in re.findall('src="(json/poe2/[^"]+)"',s):
 if 'prices' in u:continue
 r=requests.get(urljoin(root,u),timeout=40)
 r.raise_for_status()
 name=u.split('/')[-1].split('?')[0]
 meta[name]=dict(url=r.url,sha256=hashlib.sha256(r.content).hexdigest())
 print(name,len(r.content),r.content[:110],r.content[-90:])
 (base/name).write_bytes(r.content)
(base/'manifest.json').write_text(json.dumps(meta,indent=2))
for page in ['weightings','changelog']:
 s=requests.get(root+page+'?game=poe2').text
 s=html.unescape(re.sub('<[^>]+>',' ',re.sub('<script.*?</script>','',s,flags=re.S)))
 print(page,' '.join(s.split())[-4500:][:600])
 print(' '.join(s.split())[240:1390])
