import json,pathlib
def grab(k):
 return json.loads(pathlib.Path('data/coe/poec_'+k+'.json').read_text(encoding='utf8').split('=',1)[1])
d=grab('data')
mods={x['id_modifier']:x for x in d['modifiers']['seq']}
if __name__=='__main__':
 print([(x['id_mgroup'],x['name_mgroup']) for x in d["mgroups"]['seq']][:45])
 print(mods[d['basemods']['4'][0]])
 for base in ['20','4']:
  for m in d['basemods'][base]:
   mod=mods[m]
   if mod['id_mgroup']=='1':
    print(base,m,mod['name_modifier'][:42],','.join(t['ilvl']+'/'+t['weighting'] for t in d['tiers'][m][base]))
