"""Tier minimums for an existing source order. Preserve the original item and all sources."""
from collections import defaultdict
from copy import deepcopy

from affix_fit import parse_effect
from base_pools import excludes
from craft_loop import load_pool
from source_odds import magic_pair
import source_plan


def utility_targets(c, text, result):
    """Add a normal-base affix path for clean magic flasks and charms.

    Keep the utility planner's other starts, including its quality guidance.
    """
    import utility_items as utility
    if not result.get('routes'):
        return
    item = utility.read(c,text)
    if (not item or item['kind'] not in ('flask','charm') or item['rarity']!='magic'
            or item['warnings'] or item['flags'] or (item['quality'] or 0)>utility.QUALITY_CAP):
        return
    found = utility.match(c,item)
    readings = []
    for parts in found['readings'][:3]:
        if not parts or any(m['source']!='ordinary' for m in parts):
            return
        mods = []
        for m in parts:
            row = m['row']
            mod = {k:row[k] for k in ('family','level','name','side','effect','pool','source')}
            mod.update(tags=[],lines=[item['explicit'][j]['text'] for j in m['lines']],
                       tier=1+utility._tiers(found['rows'],row).index(row))
            mods.append(mod)
        readings.append(mods)
    if not readings:
        return
    data = dict(base=item['base']['name'],base_id=item['base']['base_id'],slot=item['slot'],
                level=item['ilvl'],rarity='magic',flags=[],readings=readings,complete=True,
                separate=[],warnings=[],unresolved=[],quality=item['quality'])
    result['reconstruction'] = data
    result['routes'][:0] = [_route(c,data,mods) for mods in readings]


def _route(c,data,targets):
    r = source_plan.route(c,data,targets)
    if data['rarity']=='magic' and len(targets)==2:
        r['magic_pair'] = magic_pair(c,data['slot'],data['level'],data['base_id'],targets)
        if r['magic_pair']:
            r.pop('ledger',None)
    if data.get('quality'):
        r['steps'].append(f"Affixes only. The pasted {data['quality']}% quality is separate and excluded from the cost.")
        r['actions'].append(dict(kind='check',step=len(r['steps']),targets=[]))
    return r


def _pool(c, data):
    """Use the same tier ranks as the reader, before limiting to this particular base."""
    slot = data['slot']
    excluded = excludes(data['base_id'])
    levels = defaultdict(set)
    choices = defaultdict(dict)
    for side, family, level, name, effect, weight in load_pool(c, slot, 100):
        if not family or not effect or side not in ('P','S'):
            continue
        shape = parse_effect(effect)[0]
        levels[family, shape].add(level)
        if level <= data['level'] and (side, family, level, name) not in excluded:
            choices[side, family, shape][level, name, effect] = weight
    available = {}
    for key, values in choices.items():
        side, family, shape = key
        ranks = {l:i for i,l in enumerate(sorted(levels[family,shape], reverse=True),1)}
        options = []
        weights = {}
        for (level,name,effect), weight in sorted(values.items(), reverse=True):
            rank = ranks[level]
            if rank in weights:
                # One rank cannot distinguish these alternatives.
                break
            options.append(dict(tier=rank, name=name, effect=effect, level=level))
            weights[rank] = weight
        else:
            available[key] = options, weights
    # Offer a different Essence only if its guaranteed effect maps one-to-one
    # to an available ordinary tier on this base. Never mix in Perfect replacements.
    grades = defaultdict(dict)
    for s,f,l,n,e in c.execute('''SELECT DISTINCT side,family,level,name,effect FROM game_data
            WHERE slot=? AND pool='essence' AND level<=? AND effect!='' AND family!='' ''',
            (slot,data['level'])):
        if not n or 'of the Infinite' in n or 'of Enhancement' in n:
            continue
        key = s,f,parse_effect(e)[0]
        for t in available.get(key,([],{}))[0]:
            if (t['effect'],t['level'])==(e,l):
                grades[key,n.removeprefix('Lesser ').removeprefix('Greater ')][t['tier']] = dict(t,name=n)
    for key,group in grades.items():
        available[key] = [group[i] for i in sorted(group)], {}
    return available


def _tiers(pool, m):
    if m['pool']=='essence':
        key = m['side'],m['family'],parse_effect(m['effect'])[0]
        base = m['name'].removeprefix('Lesser ').removeprefix('Greater ')
        options,_ = pool.get((key,base),([],{}))
        for t in options:
            if len(options)>1 and all(t[k]==m[k] for k in ('name','effect','level')):
                m['tier'] = t['tier']
                return options, {}, ''
    if m['pool'] != 'normal':
        return [], {}, 'This source has no ordinary tier ladder.'
    key = m['side'],m['family'],parse_effect(m['effect'])[0]
    options, weights = pool.get(key, ([],{}))
    if not any(all(m.get(k)==v for k,v in row.items()) for row in options):
        return [], {}, 'No unambiguous tier ladder for this base.'
    if len(options)<2:
        return [], {}, 'Only one tier is available here.'
    return options, weights, ''


def _probability(route, step, side):
    if route.get('magic_pair'):
        return route['magic_pair']['parts'][side]
    return next((x['chance'] for x in route.get('ledger',{}).get('steps',[])
                 if x['step']==step), None)


def _gain(row, weights):
    """One step, holding the denominator and preceding family locks constant."""
    base = row['selected'] or row['original']
    lower = [t for t in weights if t>base]
    if not lower or not row['step'] or not row['after']:
        return
    if row['after']==dict(lo=0,hi=1):
        return
    upto = min(lower)
    if any(w is None for t,w in weights.items() if t<=upto):
        return
    old = weights[base] if row['selected'] is None else sum(w for t,w in weights.items() if t<=base)
    new = sum(w for t,w in weights.items() if t<=upto)
    return dict(index=row['index'], tier=upto, factor=new/old, step=row['step'])


def _custom_route(c, data, original, pool, reading, minimums):
    # Different readings can share a modifier but place it at different indices.
    # Keep UI indexes local to this route, leaving the tooltip snapshot unchanged.
    original = deepcopy(original)
    mods = original['source_mods']
    if not set(minimums).issubset(str(i) for i in range(len(mods))):
        raise ValueError('That modifier is not in this reading.')
    positions = {}
    for m in original.get('start_info',{}).get('targets',[]):
        if m.get('family'):positions[m['family']] = 0
    for a in original['actions']:
        for m in a['targets']:
            if m.get('family'):
                positions.setdefault(m['family'], a['step'])
    targets, rows, weights = [], [], []
    for i,m in enumerate(mods):
        options, w, reason = _tiers(pool,m)
        step = positions.get(m['family'])
        if step is None:
            options,w,reason = [],{},'The source of this target is unresolved.'
        selected = minimums.get(str(i))
        m.update(index=i,minimum=False)
        target = dict(m,minimum=selected is not None)
        if str(i) in minimums:
            if type(selected) is not int or selected not in {t['tier'] for t in options}:
                raise ValueError('Choose an available tier for this modifier and item level.')
            accepted = [t for t in options if t['tier']==selected or
                        (m['pool']=='normal' and t['tier']<selected)]
            target.update(accepted[-1],accepted=accepted,original_level=m['level'])
        targets.append(target)
        weights.append(w)
        rows.append(dict(index=i,step=step,source=m['pool'],original=m.get('tier'),selected=selected,
                         options=options,reason=reason,before=_probability(original,step,m['side'])))
    if minimums:
        if original.get('anchor'):
            from rare_finish import candidate
            r = candidate(c,data,targets)
            if r:r['parent_reading']=original['parent_reading']
        else:
            r = _route(c,data,targets)
        if not r or r['gaps']:
            raise ValueError('The adjusted source order could not be established.')
        if original.get('equivalent'):
            r.update(equivalent=True,substitution=original['substitution'],parent_reading=original['parent_reading'])
            r['risk']=r['substitution']+' '+r['risk']
        r['source_mods'] = mods
        r['title'] = 'Finish from an existing rare · adjusted tiers' if r.get('anchor') else 'Adjusted tier targets'
        r['risk'] = ('Selected ordinary minimums accept better tiers. Essence grades and unchanged targets stay fixed. '
                     'Starting requirements and roll ranges may differ from the pasted item. '+r['risk'])
    else:
        r = original
    suggestions = []
    for row,w,m in zip(rows,weights,mods):
        row['after'] = _probability(r,row['step'],m['side'])
        if w and not any(a.get('kind') in ('mark_batch','well') and a['step']==row['step']
                         for a in r['actions']):
            gain = _gain(row,w)
            if gain:
                suggestions.append(gain)
    finish = (original.get('magic_pair') or {}).get('chance') or original.get('ledger',{}).get('finish')
    r['flex'] = dict(reading=reading, minimums=minimums, rows=rows, original_finish=finish,
                     suggestion=max(suggestions,key=lambda s:s['factor'],default=None))
    return r


def customize(c, result, adjust):
    selected = None
    if adjust is not None:
        if (not isinstance(adjust,dict) or set(adjust)!={'reading','minimums'}
                or type(adjust['reading']) is not int or not isinstance(adjust['minimums'],dict)):
            raise ValueError('Choose one reading and its minimum tiers.')
        selected = adjust['reading']
    data = result.get('reconstruction')
    applied = False
    if data and data['complete'] and not data['flags']:
        pool = _pool(c,data)
        for i,route in enumerate(result['routes']):
            if (route.get('gaps') or not route.get('actions') or not route.get('source_mods')
                    or any(a['kind']=='upgrade_mark' for a in route['actions'])):
                continue
            minimums = adjust['minimums'] if selected==i else {}
            result['routes'][i] = _custom_route(c,data,route,pool,i,minimums)
            if selected==i:
                applied = True
    if selected is not None and not applied:
        raise ValueError('Choose a complete equipment reading with an established tier order.')
    return result
