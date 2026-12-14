"""Join displayed-stat explanations to source-tagged lines. No sequence is inferred."""
from collections import Counter
from itertools import product
from affix_fit import fit
from starts import inspect_base

SPECIAL={'crafted':{'essence','perfect_essence'},'desecrated':{'desecrated'}}
SIDE={'prefix':'P','suffix':'S'}

def hold(reason):
    return dict(status='held', explanations=[], warnings=[reason])

def reconstruct(c,item):
    """Assumes untagged lines and standalone fractures came from the ordinary pool.

    Does not assume the same about tagged special lines. Unmodelled combinations
    stay unresolved. Only the action engine can test whether a history is feasible.
    """
    if (item['slot'] not in ('Bows','Quivers') or item['base']['status']!='ordinary'
            or item['flags'] or item['rarity'] not in ('magic','rare')
            or item['ilvl']<int(item['base']['db_drop_level'])):
        return hold('Requires an ordinary magic or rare bow or quiver at or above drop level without special state flags.')
    if not item['explicit_boundary']:
        return hold('Use PoB text with an explicit Implicits count. Untagged implicit lines cannot safely be counted as explicit.')
    capacity=1 if item['rarity']=='magic' else 3
    ordinary=[]
    special=[]
    special_types=set()
    for i,row in enumerate(item['rows']):
        if row['kind']=='separate': continue
        tags=row['tags']
        if not tags or tags==['fractured']:
            ordinary.append((i,row))
            continue
        if len(tags)!=1 or tags[0] not in SPECIAL or tags[0] in special_types:
            return hold('Multiple, repeated or unsupported source tags require manual review.')
        tag=tags[0]
        special_types.add(tag)
        options=[dict(m,row=i,tag=tag) for m in row['matches']
                 if m['pool'] in SPECIAL[tag] and m['side'] in ('P','S') and m['family']]
        if not options: return hold('No single special-source match for '+row['text'])
        special.append(options)
    if not ordinary or (capacity==1 and special):
        return hold('This source mix is outside the tested ordinary-start model.')
    if len(ordinary)>12: return hold('Too many lines for the tested bow and quiver model.')
    fit_result=fit(c,item['slot'],item['ilvl'],[row['text'] for _,row in ordinary],max_explanations=32)
    result=hold('Only structural hypotheses. Untagged lines and lone fractures are modeled as ordinary. Special sources need a separate legality check.')
    result['warnings'].extend(fit_result['warnings'])
    result['ordinary_fit_status']=fit_result['status']
    result['ordinary_row_indices']=[i for i,row in ordinary]
    if any(m['level']>item['ilvl'] for choices in special for m in choices):
        result['warnings'].append('Special modifier above item level. Verify its source-specific eligibility before attempting this craft.')
    if sum('fractured' in row['tags'] for _,row in ordinary)>1:
        result['warnings'].append('Multiple fracture tags. Check whether they came from one reforge or a hybrid modifier.')
    for ordinary_fit in fit_result['explanations']:
        mods=ordinary_fit['mods']
        # A tagged fracture cannot be assigned to several contributors of a merged total.
        marked=[]
        for index,(_,row) in enumerate(ordinary):
            if 'fractured' in row['tags']:
                contributors=[m['family'] for m in mods if any(x['line_index']==index for x in m['contributions'])]
                if len(contributors)!=1: return hold('Ambiguous fracture on a merged stat.')
                marked.extend(contributors)
        for m in mods:
            if m['family'] in marked and any('fractured' not in ordinary[x['line_index']][1]['tags'] for x in m['contributions']):
                result['warnings'].append('Hybrid with mixed fracture annotations. Inspect its original tooltip.')
        for extras in product(*special):
            sides=Counter([SIDE[m['side']] for m in mods]+[m['side'] for m in extras])
            families=[m['family'] for m in mods+list(extras)]
            if max(sides.values())>capacity or len(set(families))!=len(families):continue
            if len(result['explanations'])>=32:
                result['status']='truncated'
                result['warnings'].append('Only the first 32 structural matches are shown.')
                return result
            result['explanations'].append(dict(prefixes=sides['P'],suffixes=sides['S'],
                    ordinary=mods,special=list(extras),fracture_families=sorted(set(marked))))
    if fit_result['status']=='truncated':
        result['status']='truncated'
    elif result['explanations']:
        result['status']='candidate'
    else:
        result['warnings'].append('No complete assignment in this model. Other origins remain open.')
    if capacity==1 and result['status']=='candidate' and not any(row['tags'] for _,row in ordinary):
        # A shared natural line must be established before proposing even a candidate next step.
        if len(result['explanations'])==1:
            lines=[(m['family'],m['mod_level']) for m in result['explanations'][0]['ordinary']]
            try:
                result['magic_start']=inspect_base(c,item['base']['base_id'],item['ilvl'],lines)
            except ValueError as exc:
                result['warnings'].append(str(exc))
        else:
            result['warnings'].append('Resolve the exact magic tiers before planning a next action.')
    return result
