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
            or item['ilvl']<int(item['base']['db_drop_level'] or 0)):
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
    fractured=['fractured' in row['tags'] for _,row in ordinary]
    # Tagged and untagged copies of one wording are different lines: keep them apart in the search.
    fit_result=fit(c,item['slot'],item['ilvl'],[row['text'] for _,row in ordinary],max_explanations=200,line_groups=fractured)
    result=hold('Only structural hypotheses. Untagged lines and lone fractures are modeled as ordinary. Special sources need a separate legality check.')
    result['warnings'].extend(fit_result['warnings'])
    result['ordinary_fit_status']=fit_result['status']
    result['ordinary_row_indices']=[i for i,row in ordinary]
    if any(m['level']>item['ilvl'] for choices in special for m in choices):
        result['warnings'].append('Special modifier above item level. Verify its source-specific eligibility before attempting this craft.')
    if sum(fractured)>1:
        result['warnings'].append('Multiple fracture tags. Check whether they came from one reforge or a hybrid modifier.')
    ambiguous=partial=conflict=cut=False
    for ordinary_fit in fit_result['explanations']:
        mods=ordinary_fit['mods']
        marked=[]
        merged=False
        for index,tagged in enumerate(fractured):
            if not tagged: continue
            contributors=[m['family'] for m in mods if any(x['line_index']==index for x in m['contributions'])]
            # A tagged fracture cannot be assigned to several contributors of a merged total.
            if len(contributors)!=1: merged=True
            marked.extend(contributors)
        # A fractured hybrid shows the tag on each of its lines. A reading that needs an untagged line is not this item.
        mixed=any(m['family'] in marked and any(not fractured[x['line_index']] for x in m['contributions']) for m in mods)
        for extras in product(*special):
            sides=Counter([SIDE[m['side']] for m in mods]+[m['side'] for m in extras])
            families=[m['family'] for m in mods+list(extras)]
            if max(sides.values())>capacity or len(set(families))!=len(families):continue
            # A compound special family such as A/B occupies each family it names.
            parts=[t for f in families for t in f.split('/')]
            if len(set(parts))!=len(parts):
                conflict=True
                continue
            # Only readings that are legal with the special lines can make a fracture ambiguous.
            if merged:
                ambiguous=True
                continue
            if mixed:
                partial=True
                continue
            if len(result['explanations'])>=32:
                cut=True
                break
            result['explanations'].append(dict(prefixes=sides['P'],suffixes=sides['S'],
                    ordinary=mods,special=list(extras),fracture_families=sorted(set(marked))))
    if conflict:
        result['compound_family_conflict']=True
        result['warnings'].append('A reading was excluded: a compound special family shares a family with another modifier.')
    if partial:
        result['warnings'].append('A hybrid reading with partial fracture tags was excluded. Inspect the original tooltip.')
    if cut:
        result['warnings'].append('Only the first 32 structural matches are shown.')
    if ambiguous:
        # One legal reading splits the tagged total over several modifiers. Which one is fractured is unknown,
        # so no reading is offered at all, including the readings that looked clean.
        result['explanations']=[]
        result['fracture_ambiguous']=True
        result['warnings'].append('Ambiguous fracture on a merged stat.')
    elif cut or fit_result['status']=='truncated':
        result['status']='truncated'
        if fit_result['status']=='truncated':
            result['warnings'].append('The ordinary search stopped early. The structural list is incomplete and its count is not final.')
    elif result['explanations']:
        result['status']='candidate'
    else:
        result['warnings'].append('No complete assignment in this model. Other origins remain open.')
    result['warnings']=list(dict.fromkeys(result['warnings']))
    if capacity==1 and result['status']=='candidate' and not any(row['tags'] for _,row in ordinary):
        # A shared natural line must be established before proposing even a candidate next step.
        if any(set(row['tags'])&{'rune','enchant'} for row in item['rows']):
            result['warnings'].append('Socketed or enchanted item. No magic start is proposed.')
        elif len(result['explanations'])==1:
            lines=[(m['family'],m['mod_level']) for m in result['explanations'][0]['ordinary']]
            try:
                result['magic_start']=inspect_base(c,item['base']['base_id'],item['ilvl'],lines)
            except ValueError as exc:
                result['warnings'].append(str(exc))
        else:
            result['warnings'].append('Resolve the exact magic tiers before planning a next action.')
    return result
