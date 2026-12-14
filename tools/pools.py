from pathlib import Path
import csv,re,json,requests,time,html,datetime
def clean(s):
 return ' '.join(html.unescape(re.sub(r'<[^>]*>','',str(s).replace('<br>', ' '))).split())
slots=['Bows','Quivers','Rings','Amulets','Belts','Emerald','Sapphire','Ruby','Diamond','Life_Flasks','Mana_Flasks','Charms']+[slot+'_'+attr for slot in ['Gloves','Body_Armours','Helmets','Boots'] for attr in ['dex','int','dex_int']]
data=[]
manifest=[]
for cls in slots:
 url='https://poe2db.tw/us/'+cls
 r=requests.get(url,timeout=35)
 r.raise_for_status()
 page=r.content.decode('utf8')
 if 'new ModsView(' not in page:
  print('No table',cls)
  continue
 d=json.JSONDecoder().raw_decode(page.split("new ModsView(")[1])[0]
 assert d['normal']
 counts={}
 for k,rows in d.items():
  if not rows or k == 'ids' or k in ['baseitem','config','gen','opt']:continue
  counts[k]=len(rows)
  for m in rows:
   s={'1':'P','2':'S'}.get(str(m.get('ModGenerationTypeID')),'other')
   data.append([cls,k,s,'/'.join(m.get('ModFamilyList',[])),m.get('Level',''),m.get('DropChance',''),clean(m.get('Name','')),clean(m.get('str',m.get('Code',''))),' '.join(m.get('fossil_no',[])),url+'#ModifiersCalc'])
 print(cls,len(d['normal']),flush=True)
 manifest.append({'class':cls,'url':url,'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'counts':counts})
 time.sleep(.45)
with open('data/mods.csv','w',encoding='utf-8-sig',newline='') as out:
 w=csv.writer(out)
 w.writerow(['class','pool','side','group','level','db_raw_field_not_odds','name','effect','tags','source'])
 w.writerows(data)
Path('data/pool-index.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
print(len(data))
