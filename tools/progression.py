"""SSF bow upgrade planner: magic start -> three-affix rare, compared with the current bow.

Research candidates only, never released recipes. Every number is a bounded weapon-level
interval from upgrade.py (tooltip rounding plus the full roll range of each named tier).
No odds, no prices, no map tier -> item level mapping, no character DPS.

    recommend(starts.connect(), {'current': tooltip, 'map_tier': 8, 'max_ilvl': 72, 'quality': 20,
                                 'stock': {'Greater Essence of Ice': 1}})
"""
import json
import re

import starts
import upgrade
from bow_compare import read_display
from item_reader import read_item

PHYS, SPEED = 'LocalPhysicalDamagePercent', 'IncreasedAttackSpeed'
# finishing family -> (essence word, damage type or None, side it lands on)
FINISH = {'ColdDamage': ('Ice', 'cold', 'P'), 'PhysicalDamage': ('Abrasion', 'physical', 'P'), SPEED: ('Haste', None, 'S')}
MODELLED = {PHYS, 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating', SPEED,
            'PhysicalDamage', 'ColdDamage', 'FireDamage', 'LightningDamage'}
ICE_KEYS = ('ice_shot_arrow_cold_input_per_second_at_weapon_aps',
            'ice_shot_shard_cold_input_per_second_at_weapon_aps',
            'ice_shot_total_input_per_second_at_weapon_aps')
SHOWN = (('weapon_pdps', 'weapon pDPS'),
         ('ice_shot_arrow_cold_input_per_second_at_weapon_aps', 'Ice Shot arrow cold input/s'),
         ('ice_shot_shard_cold_input_per_second_at_weapon_aps', 'Ice Shot one-shard cold input/s'),
         ('weapon_total_dps', 'weapon total DPS'))
NUM = re.compile(r'\((\d+)\s*[—–-]\s*(\d+)\)|(\d+)')
RANK = {'UPGRADE': 0, 'DEPENDS': 1, 'WORSE': 2}
WORDS = {'UPGRADE': 'certainly higher than the current bow at every roll in these tiers',
         'DEPENDS': 'not settled: depends on the rolls inside these tiers (or trades one input for another)',
         'WORSE': 'certainly lower than the current bow at every roll in these tiers'}


def _int(payload, key, lo, hi):
    v = payload.get(key)
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError(f'{key} must be an integer from {lo} to {hi}.')
    return v


def _ranges(effect):
    """'(31—38) to (47—59)' -> [[31, 38], [47, 59]]. Text comes from the local PoE2DB snapshot."""
    return [[int(a), int(b)] if a else [int(n), int(n)] for a, b, n in NUM.findall(effect)]


def _tiers(c, family, ilvl):
    return [dict(r) for r in c.execute(
        "SELECT family,side,name,level,effect FROM magic_candidates WHERE slot='Bows' AND family=? AND level<=? ORDER BY level",
        (family, ilvl))]


def _essences(c, family, ilvl):
    rows = c.execute("""SELECT DISTINCT name,side,family,level,effect FROM game_data WHERE slot='Bows' AND pool='essence'
        AND family=? AND name LIKE '%Essence%' AND name NOT LIKE '%Infinite%' ORDER BY level""", (family,)).fetchall()
    return [dict(r) for r in rows if r['level'] <= ilvl], [dict(r) for r in rows if r['level'] > ilvl]


def _bases(c, ilvl):
    out = []
    pinned = {r['base_id'] for r in upgrade.pin_bows()}
    for r in c.execute("""SELECT base_id,name,requirements,weapon,db_drop_level,db_implicit,db_phys,db_aps,db_crit
        FROM base_audit JOIN base_records USING(base_id) WHERE category='Bow' AND status='ordinary'"""):
        w = json.loads(r['weapon'])
        if int(r['db_drop_level']) > ilvl or 'PhysicalMin' not in w or r['base_id'] not in pinned:
            continue
        out.append(dict(r) | {'drop': int(r['db_drop_level']), 'req': json.loads(r['requirements'] or '{}'),
                              'score': (w['PhysicalMin'] + w['PhysicalMax']) / 2 * w['AttackRateBase']})
    return sorted(out, key=lambda b: (-b['score'], b['name']))


def _base_text(b):
    req = ', '.join(f'{int(v)} {k.capitalize()}' if k != 'level' else f'level {int(v)}' for k, v in sorted(b['req'].items(), key=lambda kv: kv[0] != 'level'))
    return (f"{b['name']} (base {b['db_phys']} physical, {b['db_aps']} aps, {b['db_crit']}% crit, drops from item level {b['drop']}"
            + (f", requires {req}" if req else '') + (f", implicit: {b['db_implicit']}" if b['db_implicit'] else ', no implicit') + ')')


def _build(base, quality, phys=None, speed=None, flat=None):
    """flat: (damage type, effect text)."""
    b = {'base': {'base_id': base['base_id']}, 'quality_pct': quality}
    if phys:
        b['increased_physical_pct'] = [_ranges(phys['effect'])[0]]
    if speed:
        b['increased_attack_speed_pct'] = [_ranges(speed['effect'])[0]]
    if flat:
        lo, hi = _ranges(flat[1])
        b['flat'] = [{'type': flat[0], 'min': lo, 'max': hi}]
    return {'label': base['name'], 'build': b}


def _compare(patch, cur, cand):
    r = upgrade.run({'patch': patch, 'op': 'compare', 'current': cur, 'candidate': cand,
                     'scenario': {'name': 'Weapon only', 'skill': 'Ice Shot'}, 'rounding': 'any'})
    if r['status'] != 'OK':
        raise ValueError('; '.join(f"{s['code']}: {s['detail']}" for s in r['stops']))
    keys = [k for k in ICE_KEYS if k in r['comparison']] or ['weapon_total_dps']
    seen = {r['comparison'][k]['verdict'] for k in keys}
    verdict = 'UPGRADE' if seen == {'HIGHER'} else 'WORSE' if seen == {'LOWER'} else 'DEPENDS'
    return r, verdict, keys


def _span(m):
    return f"{m['lo']:.1f}–{m['hi']:.1f}"


def _numbers(r, side):
    m = r[side]['metrics']
    return '; '.join(f'{label} {_span(m[k])}' for k, label in SHOWN if k in m and k in r['comparison'])


def _line(row):
    return f"{row['name']}: {row['effect']}"


def _have(stock, name):
    return None if stock is None else stock.get(name.casefold(), 0)


def recommend(c, payload):
    if not isinstance(payload, dict) or set(payload) - {'current', 'map_tier', 'max_ilvl', 'quality', 'stock'}:
        raise ValueError('Expected current, map_tier, max_ilvl, quality and optional stock.')
    if not isinstance(payload.get('current'), str):
        raise ValueError('Paste the current bow tooltip as text.')
    tier, ilvl, quality = _int(payload, 'map_tier', 1, 16), _int(payload, 'max_ilvl', 1, 100), _int(payload, 'quality', 0, 20)
    stock = payload.get('stock')
    if stock is not None:
        if not isinstance(stock, dict) or any(not isinstance(k, str) or type(v) is not int or v < 0 for k, v in stock.items()):
            raise ValueError('stock must map material names to whole counts.')
        stock = {k.strip().casefold(): v for k, v in stock.items()}

    cur, patch = read_display(c, payload['current'])
    item = read_item(c, payload['current'])
    cur['label'] = 'current ' + cur['label']
    warnings = ['Weapon-level numbers only (physical, cold, attack speed on the bow). This is not character DPS: '
                'crit, accuracy, supports, passives, quiver and enemy defences are outside the comparison.',
                'Research candidates, not released recipes. ' + ' '.join(r['notes'] for r in c.execute('SELECT notes FROM review_gate'))]
    warnings += [f'Current bow: {w}' for w in item['warnings']]
    outside = [r['text'] for r in item['rows'] if 'implicit' not in r['tags']
               and not any(m['family'] in MODELLED for m in r['matches'])]
    if outside:
        warnings.append('Current bow lines the comparison does not value (you lose them on a swap): ' + ' | '.join(outside))
    ctx = c.execute('SELECT * FROM map_context WHERE tier=?', (tier,)).fetchone()
    context = f'Map tier {tier}'
    if ctx:
        context += f" (standard area level {ctx['standard_area_level']} per PoE2DB Waystones, planning window: {ctx['planning_question']})"
    warnings.append(f'Item level {ilvl} is your own figure. It is not derived from map tier {tier}; read the item level on every base you pick up.')

    bases = _bases(c, ilvl)
    if not bases:
        raise ValueError('No audited ordinary bow base drops at this item level.')
    base = bases[0]
    others = [b for b in bases[1:3]]
    mine = next((b for b in bases if b['base_id'] == item['base']['base_id']), None)
    if mine and mine is not base and mine not in others:
        others.append(mine)
    if (base['db_implicit'] or '') != (item['base']['db_implicit'] or ''):
        warnings.append(f"Base implicit changes: current '{item['base']['db_implicit'] or 'none'}' -> {base['name']} "
                        f"'{base['db_implicit'] or 'none'}'. Implicits are not valued here.")
    if base['db_crit'] != item['base']['db_crit']:
        warnings.append(f"Base critical hit chance changes: {item['base']['db_crit']}% -> {base['db_crit']}%. Not valued here.")

    phys_tiers, speed_tiers = _tiers(c, PHYS, ilvl), _tiers(c, SPEED, ilvl)
    if not phys_tiers or not speed_tiers:
        raise ValueError('No pinned physical or attack speed tier at this item level.')
    phys, speed = phys_tiers[-1], speed_tiers[-1]
    for fam, top in ((PHYS, phys), (SPEED, speed)):
        nxt = c.execute("SELECT name,level FROM magic_candidates WHERE slot='Bows' AND family=? AND level>? ORDER BY level LIMIT 1", (fam, ilvl)).fetchone()
        if nxt:
            warnings.append(f"Next tier above '{top['name']}' is '{nxt['name']}' at modifier level {nxt['level']}: needs a base of item level {nxt['level']} or higher.")

    cur_run, _, keys = _compare(patch, cur, cur)
    total_only = keys == ['weapon_total_dps']
    metric = 'Total weapon DPS alone' if total_only else 'Modeled Ice Shot weapon input'
    if total_only:
        warnings.append('The current tooltip has a combined Elemental Damage line, so cold input cannot be separated. Verdicts fall back to weapon total DPS.')
    cur_numbers = _numbers(cur_run, 'current')

    def minimum(flat, with_speed):
        """Lowest pure physical tier whose whole roll range is a certain upgrade on this finish."""
        return next((t for t in phys_tiers
                     if _try(patch, cur, _build(base, quality, t, speed if with_speed else None, flat)) == 'UPGRADE'), None)

    def start_steps(name, need, lines, floor, floor_note):
        s = [f"Base: {_base_text(base)}. Take one at item level {need} or higher (your ceiling: {ilvl})."
             + (' Other bases at this item level: ' + '; '.join(_base_text(b) for b in others) + '. Numbers below are for the first base only.' if others else ''),
             f"Start wanted: magic '{name}' = " + ' + '.join(lines) + '. Either find it as a drop, or use Orb of Transmutation on a '
             'normal base and Orb of Augmentation for the second line. Both lines are random and no odds are modelled: '
             'compare the affixes to the useful minimum below before setting a start aside.']
        if floor is None:
            s.append(f"Useful minimum: none. Even the top prefix '{phys['name']}' is not a certain upgrade on this route{floor_note}.")
        elif floor['level'] < phys['level']:
            s.append(f"Useful minimum: prefix '{_line(floor)}' already clears the modeled comparison on this route{floor_note}. "
                     f"Stronger target: '{_line(phys)}'.")
        else:
            s.append(f"Useful minimum: only the top prefix '{_line(phys)}' clears the modeled comparison on this route{floor_note}.")
        if quality:
            s.append(f'Quality: bring the bow to {quality}% (the numbers assume it). The whetstone count is not modelled.')
        return s

    def shortfall(materials):
        if stock is None:
            return 'Stock not given: check you hold every material.', None
        missing = {k: n - _have(stock, k) for k, n in materials.items() if _have(stock, k) < n}
        if missing:
            return 'Missing from stock: ' + ', '.join(f'{n} x {k}' for k, n in missing.items()) + '.', False
        return 'All materials for one attempt are in stock.', True

    warnings.append('Listed costs include one attempt to roll a starting pair. If you find that pair, skip Transmutation and Augmentation. Finding it can take many attempts. Quality materials are excluded.')
    routes = []

    def add(label, start, steps, materials, parts, cand, risk, finisher):
        try:
            r, verdict, _ = _compare(patch, cur, cand)
        except ValueError as e:
            warnings.append(f'{label}: skipped ({e}).')
            return
        note, ready = shortfall(materials)
        on_hand = None if stock is None else _have(stock, finisher) >= 1
        tag = '' if on_hand is None else ' [finisher on hand]' if on_hand else ' [finisher to gather]'
        routes.append({'start': f'{label}{tag}: {start}', 'steps': steps + [note], 'materials': materials,
                       'result': f"{parts}. Bounded range: {_numbers(r, 'candidate')}. Current: {cur_numbers}. "
                                 f"{metric} is {WORDS[verdict]}.",
                       'risk': risk, '_v': verdict, '_ready': on_hand, '_all': ready,
                       '_lo': r['candidate']['metrics'][keys[-1]]['lo'], '_label': label, '_start': start,
                       '_numbers': _numbers(r, 'candidate')})

    full = f"{phys['name']} {base['name']} {speed['name']}"
    need_start = max(base['drop'], phys['level'], speed['level'])
    start_lines = [_line(phys), _line(speed)]
    crafted = c.execute("SELECT claim FROM rules WHERE id='crafted'").fetchone()
    crafted = crafted['claim'] if crafted else 'Treat the essence line as Crafted.'
    documented = {r['name'] for r in c.execute("SELECT name FROM league_materials WHERE operation='start'")}

    for family, (word, dmg, side) in FINISH.items():
        allowed, blocked = _essences(c, family, ilvl)
        if blocked:
            warnings.append(f"{blocked[0]['name']} carries a modifier level {blocked[0]['level']} line, above item level {ilvl}. "
                            'Left out as a conservative choice: acceptance on a lower base is not verified locally.')
        if not allowed:
            continue
        picks = [allowed[-1]]
        if stock is not None:
            held = [e for e in allowed if _have(stock, e['name']) >= 1]
            if held and held[-1] is not allowed[-1]:
                picks.insert(0, held[-1])
        if family == SPEED:
            picks = picks[:1]  # fallback route: one variant is enough
        for e in picks:
            haste = family == SPEED
            try:
                probe = starts.inspect_base(c, base['base_id'], max(need_start, e['level']) if not haste else max(base['drop'], phys['level'], e['level']),
                                            [(PHYS, phys['level'])] + ([] if haste else [(SPEED, speed['level'])]))
            except ValueError as err:
                warnings.append(f"{e['name']} route: skipped ({err}).")
                continue
            lead = next((l for l in probe['essence_leads'] if l['name'] == e['name'] and l['family'] == family), None)
            if not lead:
                warnings.append(f"{e['name']} route: skipped, the start already holds that family.")
                continue
            if e['name'] not in documented:
                warnings.append(f"{e['name']}: the magic-to-rare behaviour is recorded locally for Greater essences only. "
                                "Confirm its tooltip reads 'Upgrades a Magic item to a Rare item' before use.")
            materials = {e['name']: 1, 'Orb of Transmutation': 1, 'Orb of Augmentation': 1}
            finish = [f"Finish: apply 1 {e['name']} to the magic bow. It becomes Rare and gains the guaranteed line "
                      f"'{e['effect']}'. Existing lines stay.",
                      f'Stop there and compare the finished tooltip with the current bow before equipping. {crafted}']
            if haste:
                name = f"{phys['name']} {base['name']} with any suffix that is not attack speed"
                # the essence supplies the speed line; test the minimum with it in place
                floor = next((t for t in phys_tiers if _try(patch, cur, _build(base, quality, t, e)) == 'UPGRADE'), None)
                steps = start_steps(name, max(base['drop'], phys['level'], e['level']),
                                    [_line(phys), 'one other suffix (not valued here)'], floor, ' with the essence speed line')
                if lead['augmentation_can_block']:
                    steps.append(f"If the Augmentation rolls attack speed itself ('{speed['name']}' is {speed['effect']}), "
                                 f"this essence no longer fits: switch to an Ice or Abrasion finish.")
                add(f"Haste finish with {e['name']}", name, steps + finish, materials,
                    f"Rare 1P2S {base['name']}: {_line(phys)} + essence {e['effect']} + one unvalued suffix",
                    _build(base, quality, phys, e), 'Fallback for a start with the right prefix and the wrong suffix. '
                    f"The essence speed line ({e['effect']}) is fixed" + (f", below a natural '{speed['name']}' ({speed['effect']})" if _ranges(speed['effect'])[0][1] > _ranges(e['effect'])[0][1] else '')
                    + '. The prefix is the random part; no odds modelled.', e['name'])
            else:
                flat = (dmg, e['effect'])
                steps = start_steps(full, max(need_start, e['level']), start_lines, minimum(flat, True), f" with '{speed['name']}' and this essence")
                add(f"{word} finish with {e['name']}", full, steps + finish, materials,
                    f"Rare 2P1S {base['name']}: {_line(phys)} + {_line(speed)} + essence {e['effect']}",
                    _build(base, quality, phys, speed, flat),
                    'The finishing line is fixed by the essence. The random part is getting the two-line start; '
                    'no odds modelled. Rolls inside each tier are random and the verdict already covers the whole range.', e['name'])

    add('Regal finish, no essence', full,
        start_steps(full, need_start, start_lines, minimum(None, True), f" with '{speed['name']}' and no third line counted")
        + ['Finish: apply 1 Regal Orb. The bow becomes Rare with one more random line (prefix or suffix).',
           'Compare the finished tooltip with the current bow before equipping.'],
        {'Regal Orb': 1, 'Orb of Transmutation': 1, 'Orb of Augmentation': 1},
        f"Rare three-affix {base['name']}: {_line(phys)} + {_line(speed)} + one random line counted as nothing",
        _build(base, quality, phys, speed),
        'The third line is fully random and may add nothing; the range shown is the floor from the two known lines. '
        'It also uses the slot an essence would have filled.', 'Regal Orb')

    routes.sort(key=lambda r: (r['_ready'] is False, RANK[r['_v']], -r['_lo']))
    wins = [r for r in routes if r['_v'] == 'UPGRADE']
    ready = [r for r in wins if r['_ready'] is not False]
    keep = {'start': f"Keep the current {item['base']['name']} (zero spend)", 'materials': {},
            'result': f'Current: {cur_numbers}.',
            'risk': 'None. Nothing is spent and every current line stays.',
            'steps': (['No route at this item level is a certain upgrade on Ice Shot weapon input. Keep the bow and save the essences.']
                      if not wins else ['Keep it equipped until a finished bow is in hand and compared: every route needs a start you may not find quickly.'])
                     + ['Leave it alone if the current setup already clears comfortably, or if a line listed under warnings is one the character needs.',
                        'Reassess when you can pick up bases at a higher item level or hold a stronger essence.']}
    head = f'{context}. Current {item["base"]["name"]}: {cur_numbers}. '
    if not wins:
        summary = head + (f'No magic-to-rare route on a {base["name"]} at item level {ilvl} is a certain upgrade on Ice Shot weapon input: keep the current bow. '
                          + ('Some routes can still come out ahead on good rolls; see each result.' if any(r['_v'] == 'DEPENDS' for r in routes) else ''))
        out = [keep] + routes
    else:
        best = (ready or wins)[0]
        summary = head + (f"Worth making: {best['_label']}, from a magic '{best['_start']}'. Its bounded range: {best['_numbers']}, "
                          'higher modeled Ice Shot weapon inputs across the specified rolls.')
        if stock is not None and not ready:
            summary += ' You do not hold its finisher yet: gather it first, and keep the current bow meanwhile.'
        elif ready and (better := [r for r in wins if r['_ready'] is False and r['_lo'] > best['_lo']]):
            summary += f" Stronger target worth gathering: {better[0]['_label']}."
        out = routes + [keep]
    if total_only:
        summary = head + 'Only total weapon DPS can be compared. Supply separate elemental damage values before choosing an Ice Shot upgrade. Keep the current bow pending that comparison.'
        keep['steps'] = ['Retain your bow until you can separate its cold damage from the other elements.']
        out = [keep] + routes
    summary += ' Weapon-level comparison, not character DPS.'
    return {'summary': ' '.join(summary.split()), 'warnings': list(dict.fromkeys(warnings)),
            'routes': [{k: r[k] for k in ('start', 'steps', 'materials', 'result', 'risk')} for r in out]}


def _try(patch, cur, cand):
    try:
        return _compare(patch, cur, cand)[1]
    except ValueError:
        return None
