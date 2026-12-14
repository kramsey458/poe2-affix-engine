import requests, re, hashlib, json, pathlib
from datetime import datetime,timezone
from pathlib import Path
h={'User-Agent':'PoE2SSFIceShotResearch/1.0 (public patch research)'}
u="https://pathofexile2.com/internal-api/community/posts?limit=20&offset=0&sort=new&tags%5B%5D=patch-notes"
j=requests.get(u,headers=h,timeout=30).json()
print(j.keys(),type(j['data']))
print(str(j['data'])[:180])
def flatten(d):
 return d.get('text','')+''.join(flatten(x) for x in d.get('content',[]))+ ('\n' if d.get('type') in ['paragraph','heading'] else '')
rows=[]
for post in j['data']:
 txt=flatten(post['content'])
 print(post.get('id'), post.get('title'), len(txt))
 lines=[a for a in txt.splitlines() if re.search(r'ice shot|quiver|fracturable|desecrated modifiers now|bow is now|abyssal omens|projectile acceleration|forgemark|Reforging Bench|[Cc]rystallisation|tornado shot|[Vv]arric|[Cc]onqueror.*key',a,re.I)]
 print('\n'.join(lines)[:3100])
 rows.append(dict(id=post['id'],title=post['title'],url='https://pathofexile2.com/community/post/'+str(post['id']),sha256=hashlib.sha256(txt.encode()).hexdigest(),matches=len(lines)))
Path('data/patch-index.json').write_text(json.dumps({'checked':datetime.now(timezone.utc).isoformat(),'posts':rows},ensure_ascii=False,indent=2),encoding='utf8')
