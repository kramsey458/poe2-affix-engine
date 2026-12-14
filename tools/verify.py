"""Run from project root. Compare pinned PoB data with the current snapshot, without touching a PoB install."""
import csv, hashlib, json, re
from pathlib import Path
import requests
commit="3d6df1a6600976d50131baa5698e606f31e51db5"
url="https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/"+commit+"/src/"
audit={"version":"PoB-PoE2 v0.26.0","commit":commit,"source":url,"hashes":{}}
def load(name):
 r=requests.get(url+name,timeout=20)
 r.raise_for_status()
 audit['hashes'][name]=hashlib.sha256(r.content).hexdigest()
 return r.text
gem=load('Data/Skills/act_dex.lua').split('["IceShotPlayer"]')[1].split('\nskills[')[0]
assert '"base_number_of_projectiles", 7' in gem and '"number_of_projectiles_cannot_be_modified"' in gem
assert '"active_skill_base_physical_damage_%_to_convert_to_cold", 80' in gem
mods=load('Data/ModItem.lua').splitlines()
def mod(k):
 return next(x for x in mods if '["'+k+'"]' in x)
assert 'weightVal = { 0, 1, 0 }' in mod('GlobalProjectileSkillGemLevel2') and '"quiver", "amulet"' in mod('GlobalProjectileSkillGemLevel2')
assert 'level = 5,' in mod('GlobalProjectileSkillGemLevel1') and 'weightVal = { 1, 1, 0 }' in mod('GlobalProjectileSkillGemLevel1')
assert 'level = 81,' in mod('DamageWithBows6') and 'level = 82,' in mod('ProjectileSpeed5')
bow=load('Data/Bases/bow.lua')
assert 'Repeatable Attacks have (20-25)% chance to Repeat' in bow
assert 'Bow Rain Skills' in bow
assert 'ProjectileSpeedAppliesToBowDamage' in load('Modules/ModParser.lua')
assert 'ProjectileSpeedAppliesToBowDamage' in load('Modules/CalcOffence.lua')
rows=list(csv.DictReader(open('data/mods.csv',encoding='utf-8-sig')))
def pool(slot,group,kind='normal'):
 return [r for r in rows if r['class']==slot and r['group']==group and r['pool']==kind]
assert [int(x['level']) for x in pool('Quivers','IncreaseSocketedGemLevel')]==[5]
assert [int(x['level']) for x in pool('Bows','IncreaseSocketedGemLevel')]==[18,36,55,81]
assert len([x for x in pool('Quivers','ProjectileDamage','desecrated') if 'Ulaman' in x['name']])==1
for k,v in [('DamageWithWeaponTypeSkill',81),('ProjectileSpeed',82),('ColdDamage',65),('PhysicalDamage',75)]:
 assert max(int(r['level']) for r in pool('Quivers',k))==v
assert len([x for x in rows if x['class']=='Bows' and x['pool']=='bloodmark'])==4
def essence(name):
 row=next(x for x in rows if x['pool']=='essence' and x['class']=='Bows' and x['name']=='Greater Essence of '+name)
 a,b,c,d=map(int,re.findall(r'\d+',row['effect']))
 return [(a+c)/2,(a+b+c+d)/4,(b+d)/2]
phys,cold=essence('Abrasion'),essence('Ice')
audit.update(phys_low_mid_high=phys,cold_low_mid_high=cold)
for part,f in [('arrow',.8),('shard',1.)]:
 audit[part+'_local_pct_midpoint_parity']=100*(cold[1]/(phys[1]*f)-1)
 audit[part+'_physical_floor_beats_cold_ceiling_above_pct']=100*(cold[2]/(phys[0]*f)-1)
lvl={int(n):(float(m),int(cost)) for n,m,cost in re.findall(r'\[(\d+)\] = \{ attackSpeedMultiplier = -10, baseMultiplier = ([.\d]+),.*?Mana = (\d+)',gem)}
assert lvl[20]==(3.44,40) and lvl[22]==(3.91,47)
audit['Ice_Shot_hit_multiplier_and_base_mana']=lvl
audit['skill_20_to_22_hit_per_mana_pct']=100*((lvl[22][0]/lvl[22][1])/(lvl[20][0]/lvl[20][1])-1)
audit['displayed_bow_pdps']=(335+490)*1.43/2
audit['two_masterworks_pct_on_209_local']=100*(349/345-1)
Path('data/pob-check.json').write_text(json.dumps(audit,indent=2),encoding='utf8')
print('PASS',len(rows),len(lvl),audit['arrow_local_pct_midpoint_parity'],audit['skill_20_to_22_hit_per_mana_pct'])
