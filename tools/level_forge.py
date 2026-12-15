"""Backward chaining for simultaneous Upgrading Forgemarks, Conquerors 1.0.0b."""
import re
from floor_audit import mark_class
import base_pools

def predecessors(c,slot,base_id,ilvl,targets):
    """Find exact ordinary predecessors. Reject mixed pools and ambiguous ladders."""
    if not targets or ilvl>35:return
    kind=mark_class(slot)
    marks=[(m,url) for m,classes,url in c.execute(
        "select name,classes,source from league_materials where operation='upgrade'")
        if kind in classes.split()]
    if len(marks)!=1:return
    mark,url=marks[0]
    pairs=[]
    for dest in targets:
        if dest.get('pool','normal')!='normal' or '/' in dest['family']:return
        before=[dict(row) for row in c.execute(
            """select distinct family,name,level,effect,side from game_data
            where slot=? and pool='normal' and family=? and side=? order by level""",
            (slot,dest['family'],dest['side']))
            if (row['side'],row['family'],row['level'],row['name']) not in base_pools.excludes(base_id)]
        shape=lambda x:re.sub(r'\([\d.—–-]+\)|\d+(?:\.\d+)?','#',x.lower())
        # Skill suffix groups contain separate ladders with the same levels.
        # Movement along one ladder must preserve the skill type.
        before=[m for m in before if shape(m['effect'])==shape(dest['effect'])]
        if len({m['level'] for m in before})!=len(before):return
        index=next((i for i,m in enumerate(before) if m['level']==dest['level'] and m['name']==dest['name']),None)
        if not index or before[index-1]['level']>ilvl:return
        src=before[index-1]
        src.update(tags=[],pool='normal')
        pairs.append((src,dest))
    return dict(mark=mark,link=url,pairs=pairs)

def instructions(match):
    steps=[]
    for src,dest in match['pairs']:
        steps.append('On an unfractured rare, mark '+src['name']+' ('+src['effect']+') with '+match['mark']+
                     '. Target after the bench · '+dest['name']+' ('+dest['effect']+').')
    steps.append('Place all upgrade marks before one Reforge. Check the upgraded tiers and every retained line. Fracture prevents a second pass. Stop on a mismatch.')
    return steps

def design(c,base,slot,level,goals,stock,complete,starts_for):
    """Search below a joint level floor by moving only the unreachable tiers to the bench."""
    from collections import Counter
    targets=[dict(v,family=k) for k,v in goals.items() if v['level']>level]
    match=predecessors(c,slot,base['id'],level,targets)
    if not match:return
    lower=goals.copy()
    for src,dest in match['pairs']:
        lower[src['family']]=dict(src,optional=False,rank=dest.get('rank',0)+1)
    if any(sum(m['side']==s for m in lower.values())>3 for s in 'PS'):return
    held=next(starts_for(lower),None)
    if not held or len(held)>=len(lower):return
    route=complete(base,level,lower,held,Counter(lower[k]['side'] for k in held),'magic',None,stock,False)
    if not route:return
    route.pop('_loop_input',None)
    route.pop('outline',None)
    route.pop('side_choices',None)
    route['title']='Experiment · upgrade past the ordinary item level'
    route['steps']=['Build the lower tiers below on a spare. Continue to the bench only on the exact predecessor tiers.']+route['steps']+instructions(match)
    route['start']=route['start'].replace('or higher together','together')
    route['materials'][match['mark']]=len(targets)
    route['links'].append(match['link'])
    route['result']='Bench targets · '+' / '.join(m['effect'] for m in targets)
    route['risk']='The base is under the ordinary tier requirement. This relies on a one-tier upgrade crossing it. Untested on this exact class and order. No reliable total odds.'
    route['shortfall']={k:n-stock.get(k.casefold(),0) for k,n in route['materials'].items() if n>stock.get(k.casefold(),0)} if stock else {}
    return route
