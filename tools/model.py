"""One ordinary side-constrained affix draw. No guesses for bench, Well, multi-roll or magic side selection."""
import math,re,sqlite3,random,json,csv,argparse
from pathlib import Path
def connect():
 c=sqlite3.connect('file:ice-shot.sqlite?mode=ro',uri=True)
 c.row_factory=sqlite3.Row
 return c
def draw(slot,ilvl,side,wanted,min_tier_level,blocked=(),trials=100000):
 c=connect()
 if type(ilvl)!=int or not (1<=ilvl<=100 and side in ('P','S') and slot in ('Bows','Quivers')):raise ValueError('Ordinary bows and quivers only')
 rows=c.execute('select slot,side,family,level,db_raw_untrusted,NULL as model_weight from game_data where pool=\'normal\' and slot=? and side=? and level<=?',(slot,side,ilvl)).fetchall()
 allowed=set(x['family'] for x in rows)
 if not set(blocked)<=allowed or len(set(blocked))!=len(blocked) or len(blocked)>2:raise ValueError('Check occupied families and open slot')
 if not set(wanted)<=allowed or set(wanted)&set(blocked):raise ValueError('Unavailable or blocked target')
 rows=[x for x in rows if x['family'] not in blocked]
 good=[x['family'] in wanted and x['level']>=min_tier_level for x in rows]
 # PoE2DB is primary. A raw value of one has not been calibrated for this patch.
 weights=[int(x['db_raw_untrusted']) for x in rows]
 if any(w<=1 for w in weights):
  c.close()
  raise ValueError('Unresolved PoE2DB weights in the eligible pool. No probability assigned.')
 assert all(w>0 for w in weights)
 hit=sum(w for w,yes in zip(weights,good) if yes)
 denom=sum(weights)
 p=hit/denom
 if not p:raise ValueError('No eligible target tier')
 def quantile(q):return math.ceil(math.log1p(-q)/math.log1p(-p)) if p<1 else 1
 rng=random.Random(1000)
 mc=sum(rng.choices(good,weights=weights,k=trials))/trials
 audit=c.execute('select * from weight_audit where slot=? and side=? and level<=?',(slot,side,ilvl)).fetchall()
 c.close()
 return dict(slot=slot,ilvl=ilvl,side=side,wanted=','.join(wanted),min_level=min_tier_level,excluded=','.join(blocked),eligible_rows=len(rows),hit_weight=hit,total_weight=denom,scenario_p=p,mean_same_inputs=1/p,median=quantile(.5),p90=quantile(.9),mc_check=mc,mc_n=trials,disagree_rows=sum(x['status']!='all match, unverified' and x['family'] not in blocked for x in audit))
if __name__=='__main__':
 examples=[('Bows',70,'P',['LocalPhysicalDamagePercent'],46),('Bows',82,'P',['LocalPhysicalDamagePercent'],75),('Bows',82,'P',['LocalIncreasedPhysicalDamagePercentAndAccuracyRating'],70,['LocalPhysicalDamagePercent','PhysicalDamage']),('Quivers',65,'P',['ColdDamage'],65),('Quivers',82,'P',['ColdDamage'],65),('Quivers',82,'P',['ColdDamage'],65,['DamageWithWeaponTypeSkill','ProjectileSpeed'])]
 out=[draw(*x) for x in examples]
 with open('data/scenarios.csv','w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=out[0]);w.writeheader();w.writerows(out)
 for row in out:
  print(row['wanted'],row['hit_weight'],row['total_weight'],round(row['scenario_p']*100,3),row['median'],row['p90'],row['disagree_rows'])
  assert abs(row['mc_check']-row['scenario_p'])<6*math.sqrt(row['scenario_p']*(1-row['scenario_p'])/row['mc_n'])
