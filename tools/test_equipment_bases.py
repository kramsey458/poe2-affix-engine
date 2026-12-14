"""Checks on data/equipment-bases.json. Run from the project root: python tools/test_equipment_bases.py"""
import json, re
from pathlib import Path

doc = json.loads(Path('data/equipment-bases.json').read_text(encoding='utf8'))
rows = doc['rows']
by = {r['base_id'].rsplit('/', 1)[1]: r for r in rows}

assert doc['patch'] == '1.0.0b' and not doc['problems']
assert len({r['base_id'] for r in rows}) == len(rows)
assert not any('/Bows/' in r['base_id'] or '/Quivers/' in r['base_id'] for r in rows)
assert {r['status'] for r in rows} <= {'ordinary', 'special', 'unverified'}
for r in rows:
    assert isinstance(r['drop_level'], int) and r['drop_level'] >= 1, r['base_id']
    if r['status'] == 'ordinary':
        assert r['slot'] and r['db_listed'] and not r['db_differences'] and r['release_state'] == 'released', r['base_id']
        assert not ({'runeforged', 'demigods', 'not_for_sale'} & set(r['tags'])) and not r['pin_hidden'], r['base_id']
        assert not re.search('Unique|Verisium|Demigod|Lake|Breach|Delirium', r['base_id']), r['base_id']
    else:
        assert r['status_reasons'], r['base_id']

assert by['FourRing4']['name'] == 'Sapphire Ring' and by['FourRing4']['slot'] == 'Rings' and by['FourRing4']['status'] == 'ordinary'
assert by['FourBootsDexInt2']['slot'] == 'Boots_dex_int' and by['FourBootsDexInt2']['drop_level'] == 16
assert by['FourBodyStr5']['slot'] == 'Body_Armours_str' and not by['FourBodyStr5']['slot_has_mods']
assert by['RingDemigods1']['status'] == 'special' and by['FourRingBreach']['status'] == 'special'
assert by['FourBelt9VerisiumUnique1']['status'] == 'special' and by['FourRingB1']['status'] == 'unverified'
assert by['FourRing13a']['ids_sharing_name'] == 3 and by['FourRing13a']['uncertainty']
print('ok', len(rows), 'rows')
