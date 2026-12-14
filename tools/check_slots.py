import csv, re
rows=list(csv.DictReader(open('data/mods.csv',encoding='utf-8-sig')))
for slot in ['Rings','Gloves_dex','Helmets_int','Body_Armours_dex','Boots_dex','Belts','Amulets','Emerald','Sapphire','Mana_Flasks','Charms']:
 d={}
 for r in rows:
  if r['class']==slot and r['pool']=='normal' and re.search('Projectile Skills|to maximum Life|to maximum Mana|to maximum Energy Shield|increased Energy Shield|increased Evasion|to Evasion|Attack Speed|Movement Speed|Cold damage to Attacks|Physical Damage to Attacks|Mana on Kill|Mana per Enemy|quiver|to Spirit|increased Mana Recovery|Mana Recovery from|increased amount recovered|increased Duration|Mana on Killing|mana gained on',r['effect'],re.I):d[r['group']]=r
 print(slot,' | '.join(r['side']+r['level']+' '+r['effect'] for r in d.values())[:470])
