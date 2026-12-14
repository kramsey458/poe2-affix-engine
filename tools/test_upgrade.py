"""Checks the upgrade arithmetic against local samples and synthetic cases. No live game behaviour is asserted."""
import copy
import json
import re
import unittest
from fractions import Fraction as F
from pathlib import Path

import upgrade
from upgrade import PATCH, run

ROOT = Path(__file__).resolve().parent.parent


def bow(phys, aps, **other):
    return {'display': {'physical': phys, 'aps': aps, **other}}


def built(base, **parts):
    return {'build': {'base': base, **parts}}


def cmp(current, candidate, rounding='exact', **extra):
    return run({'op': 'compare', 'patch': PATCH, 'rounding': rounding, 'current': current, 'candidate': candidate, **extra})


def point(result, side, metric):
    lo, hi = result[side]['metrics'][metric]['exact']
    assert lo == hi, (metric, lo, hi)
    return F(lo)


def verdicts(result):
    return {k: v['verdict'] for k, v in result['comparison'].items()}


ICE = {'skill': 'Ice Shot'}


class RecordedArithmetic(unittest.TestCase):
    """Numbers already checked in evidence.md, data/pob-check.json and the review notes."""

    def test_video_bow_pdps(self):
        r = cmp(bow([335, 490], '1.43'), bow([335, 490], '1.43'))
        self.assertEqual(point(r, 'current', 'weapon_pdps'), F('589.875'))
        self.assertEqual(r['summary']['verdict'], 'EQUAL_ON_EVERY_REPORTED_METRIC')

    def test_build_rule_reproduces_sample_tooltips(self):
        cases = [  # (build, displayed physical, displayed aps)
            (built('Heavy Bow', quality_pct=11, increased_physical_pct=[18, 83],
                   flat=[{'type': 'physical', 'min': 15, 'max': 21}]), (134, 214), '1.15'),
            (built('Double Limb Bow', quality_pct=20, increased_physical_pct=[82], increased_attack_speed_pct=[7],
                   flat=[{'type': 'physical', 'min': 11, 'max': 19}]), (105, 162), '1.23'),
            (built('Heavy Bow', quality_pct=20), (54, 90), '1.15'),
            (built('Warmonger Bow', quality_pct=20, increased_physical_pct=[249], increased_attack_speed_pct=[19],
                   flat=[{'type': 'physical', 'min': 24, 'max': 33}]), (335, 490), '1.43'),
        ]
        for spec, shown, aps in cases:
            r = cmp(spec, spec)
            self.assertEqual(r['status'], 'OK', r)
            b = r['current']['true_value_bounds']
            got = tuple(round(F(b['physical'][k]['exact'][0])) for k in ('min', 'max'))
            self.assertEqual(got, shown)
            self.assertEqual(f"{float(F(b['aps']['exact'][0])):.2f}", aps)

    def test_every_sampled_bow_matches_its_tooltip_dps(self):
        gear = json.loads((ROOT / 'data' / 'gear.json').read_text(encoding='utf-8'))
        seen = 0
        for entry in gear:
            for text in entry['gear']:
                if 'Physical Damage:' not in text:
                    continue
                phys = [int(x) for x in re.search(r'Physical Damage: (\d+)-(\d+)', text).groups()]
                loose = []
                for line in re.findall(r'^(?:Elemental|Cold|Fire|Lightning|Chaos) Damage: (.+)$', text, re.M):
                    loose += [[int(a), int(b)] for a, b in re.findall(r'(\d+)-(\d+)', line)]
                aps = re.search(r'Attacks per Second: ([\d.]+)', text).group(1)
                shown = int(re.search(r'DPS: (\d+)', text).group(1))
                r = cmp(bow(phys, aps, elemental_unassigned=loose), bow(phys, aps), rounding='nearest')
                m = r['current']['metrics']
                self.assertLessEqual(m['weapon_total_dps']['lo'] - 0.5, shown)
                self.assertGreaterEqual(m['weapon_total_dps']['hi'] + 0.5, shown)
                split = re.search(r'\((\d+)p / (\d+)e\)', text)
                if split:
                    self.assertLessEqual(m['weapon_pdps']['lo'] - 0.5, int(split.group(1)))
                    self.assertGreaterEqual(m['weapon_pdps']['hi'] + 0.5, int(split.group(1)))
                seen += 1
        self.assertEqual(seen, 9)

    def test_flat_physical_against_flat_cold_parity(self):
        # pob-check.json: Greater Abrasion midpoint 27.5 against Greater Ice midpoint 43.75.
        # Arrow cold input is equal at 98.86% local physical, shard cold input at 59.09%.
        base = {'physical': [45, 75], 'aps': '1.15', 'aps_is_rounded': False}

        def pair(pct):
            cold = built(base, increased_physical_pct=[pct], flat=[{'type': 'cold', 'min': '34.5', 'max': '53'}])
            phys = built(base, increased_physical_pct=[pct], flat=[{'type': 'physical', 'min': '19.25', 'max': '35.75'}])
            return verdicts(cmp(cold, phys, scenario=ICE))
        arrow, shard = 'ice_shot_arrow_cold_input_per_attack', 'ice_shot_shard_cold_input_per_attack'
        self.assertEqual(pair('98.8')[arrow], 'LOWER')
        self.assertEqual(pair('98.9')[arrow], 'HIGHER')
        self.assertEqual(pair(F(4375, 22) - 100)[arrow], 'EQUAL')  # 100 x (43.75 / (27.5 x 0.8) - 1)
        self.assertEqual(pair('59')[shard], 'LOWER')
        self.assertEqual(pair('59.1')[shard], 'HIGHER')
        self.assertEqual(pair('59.1')[arrow], 'LOWER')  # the two parts disagree between the thresholds


class Counterexamples(unittest.TestCase):
    def test_tooltip_dps_up_cold_input_down(self):
        v = verdicts(run(upgrade.EXAMPLES['display']))
        self.assertEqual(v['weapon_total_dps'], 'HIGHER')
        self.assertEqual(v['ice_shot_total_input_per_attack'], 'HIGHER')
        self.assertEqual(v['weapon_pdps'], 'LOWER')
        self.assertEqual(v['ice_shot_arrow_cold_input_per_attack'], 'LOWER')
        self.assertEqual(v['ice_shot_shard_cold_input_per_attack'], 'LOWER')
        self.assertEqual(run(upgrade.EXAMPLES['display'])['summary']['verdict'], 'TRADEOFF')

    def test_pdps_up_cold_input_down(self):
        r = cmp(bow([54, 90], '1.15', cold=[33, 54]), bow([70, 110], '1.15'), scenario=ICE)
        v = verdicts(r)
        self.assertEqual(v['weapon_pdps'], 'HIGHER')
        self.assertEqual(v['ice_shot_arrow_cold_input_per_attack'], 'LOWER')
        self.assertEqual(point(r, 'current', 'ice_shot_arrow_cold_input_per_attack'), F('101.1'))

    def test_faster_bow_wins_per_second_loses_per_attack(self):
        v = verdicts(cmp(bow([100, 200], '1.10'), bow([90, 180], '1.40'), scenario=ICE))
        self.assertEqual(v['weapon_pdps'], 'HIGHER')
        self.assertEqual(v['ice_shot_arrow_cold_input_per_second_at_weapon_aps'], 'HIGHER')
        self.assertEqual(v['ice_shot_arrow_cold_input_per_attack'], 'LOWER')

    def test_arrow_and_shard_can_disagree(self):
        # +10 physical, -9 cold per hit: shard +1, arrow -1.
        v = verdicts(cmp(bow([100, 100], 1, cold=[20, 20]), bow([110, 110], 1, cold=[11, 11]), scenario=ICE))
        self.assertEqual(v['ice_shot_shard_cold_input_per_attack'], 'HIGHER')
        self.assertEqual(v['ice_shot_arrow_cold_input_per_attack'], 'LOWER')

    def test_rounding_hides_a_small_difference(self):
        a, b = bow([100, 200], '1.50'), bow([101, 201], '1.49')
        self.assertEqual(verdicts(cmp(a, b))['weapon_pdps'], 'LOWER')  # 225 against 224.995 if taken literally
        for mode in ('nearest', 'any'):
            r = cmp(a, b, rounding=mode)
            self.assertEqual(verdicts(r)['weapon_pdps'], 'UNRESOLVED')
            self.assertEqual(r['summary']['verdict'], 'UNRESOLVED')

    def test_identical_tooltips_are_not_called_equal(self):
        a = bow([134, 214], '1.15')
        self.assertEqual(verdicts(cmp(a, a, rounding='any'))['weapon_pdps'], 'UNRESOLVED')

    def test_quiver_flat_is_not_scaled_by_the_bow(self):
        quiver = {'skill': 'Ice Shot', 'added_to_attacks': [{'type': 'physical', 'min': 10, 'max': 20}]}
        for pct in (0, 150):
            spec = built({'physical': [50, 70], 'aps': 1, 'aps_is_rounded': False}, increased_physical_pct=[pct])
            bare, with_quiver = cmp(spec, spec, scenario=ICE), cmp(spec, spec, scenario=quiver)
            gain = point(with_quiver, 'current', 'ice_shot_shard_cold_input_per_attack') - point(bare, 'current', 'ice_shot_shard_cold_input_per_attack')
            self.assertEqual(gain, 15)
            self.assertEqual(point(with_quiver, 'current', 'weapon_pdps'), point(bare, 'current', 'weapon_pdps'))

    def test_quiver_changes_the_ranking_of_two_bows(self):
        # Equal cold input per second with no quiver. A flat cold line favours the faster bow.
        slow, fast = bow([100, 100], 1), bow([50, 50], 2)
        metric = 'ice_shot_shard_cold_input_per_second_at_weapon_aps'
        self.assertEqual(verdicts(cmp(slow, fast, scenario=ICE))[metric], 'EQUAL')
        quiver = {'skill': 'Ice Shot', 'added_to_attacks': [{'type': 'cold', 'min': 16, 'max': 25}]}
        self.assertEqual(verdicts(cmp(slow, fast, scenario=quiver))[metric], 'HIGHER')

    def test_supplied_multipliers_can_flip_the_arrow(self):
        cur, cand = bow([100, 100], 1, cold=[20, 20]), bow([110, 110], 1, cold=[11, 11])
        metric = 'scenario_weighted_arrow_hit_per_attack'
        cold_heavy = {'skill': 'Ice Shot', 'type_multipliers': {'physical': 1, 'cold': 3}}
        phys_heavy = {'skill': 'Ice Shot', 'type_multipliers': {'physical': 3, 'cold': 1}}
        self.assertEqual(verdicts(cmp(cur, cand, scenario=cold_heavy))[metric], 'LOWER')
        r = cmp(cur, cand, scenario=phys_heavy)
        self.assertEqual(verdicts(r)[metric], 'HIGHER')
        self.assertTrue(any('caller-supplied' in x for x in r['limits']))

    def test_implicit_keeps_the_verdict_scoped(self):
        r = cmp(bow([100, 150], '1.15'), built('Double Limb Bow', quality_pct=20, increased_physical_pct=[150]), rounding='any')
        self.assertTrue(r['summary']['unmodeled_present'])
        self.assertIn('Repeat', ' '.join(r['candidate']['unmodeled']))


class Thresholds(unittest.TestCase):
    def request(self, **solve):
        req = copy.deepcopy(upgrade.EXAMPLES['threshold'])
        req['solve'].update(solve)
        return req

    def test_example(self):
        t = run(self.request())
        row = t['thresholds']['weapon_pdps']
        self.assertEqual(t['roll_range'], [110, 134])
        self.assertEqual(row['classification'], 'DEPENDS_ON_ROLL')
        self.assertEqual(row['min_integer_roll_certainly_higher'], 112)
        self.assertIsNone(row['max_integer_roll_certainly_lower'])

    def test_threshold_agrees_with_compare_at_every_roll(self):
        cases = [('increased_physical_pct', [60, 140], None), ('flat_physical_sum', [0, 120], [{'range': [58, 62]}]),
                 ('increased_attack_speed_pct', [0, 40], [100]), ('quality_pct', [0, 40], [95])]
        for stat, roll, inc in cases:
            for rounding in ('any', 'nearest'):
                req = self.request(stat=stat, roll=roll, metrics=None)
                req['rounding'] = rounding
                if inc:
                    req['candidate']['build']['increased_physical_pct'] = inc
                if stat == 'quality_pct':
                    del req['candidate']['build']['quality_pct']
                req['scenario'] = {'skill': 'Ice Shot', 'added_to_attacks': [{'type': 'cold', 'family': 'ColdDamage', 'level': 65}]}
                t = run(req)
                self.assertEqual(t['status'], 'OK', t)
                hits = {'HIGHER': 0, 'LOWER': 0, 'UNRESOLVED': 0}
                for x in range(roll[0], roll[1] + 1):
                    one = copy.deepcopy(req)
                    one['op'] = 'compare'
                    del one['solve']
                    b = one['candidate']['build']
                    if stat == 'flat_physical_sum':
                        b['flat'] = b['flat'] + [{'type': 'physical', 'min': x // 2, 'max': x - x // 2}]
                    elif stat == 'quality_pct':
                        b['quality_pct'] = x
                    else:
                        b[stat] = list(b.get(stat, [])) + [x]
                    seen = verdicts(run(one))
                    for metric, row in t['thresholds'].items():
                        if not row['affected']:
                            self.assertEqual(seen[metric], row['verdict_at_any_roll'])
                            continue
                        win, loss = row['min_integer_roll_certainly_higher'], row['max_integer_roll_certainly_lower']
                        want = 'HIGHER' if win is not None and x >= win else 'LOWER' if loss is not None and x <= loss else 'UNRESOLVED'
                        self.assertEqual(seen[metric], want, (stat, rounding, x, metric))
                        hits[want] += 1
                self.assertTrue(hits['HIGHER'] and hits['LOWER'] and hits['UNRESOLVED'], (stat, hits))

    def test_classes(self):
        row = lambda **s: run(self.request(**s))['thresholds']['weapon_pdps']
        self.assertEqual(row(roll={'family': 'LocalPhysicalDamagePercent', 'level': 75})['classification'], 'EVERY_ROLL_CERTAINLY_HIGHER')
        self.assertEqual(row(roll={'family': 'LocalPhysicalDamagePercent', 'level': 33})['classification'], 'DEPENDS_ON_ROLL')
        self.assertEqual(row(roll={'family': 'LocalPhysicalDamagePercent', 'level': 16})['classification'], 'EVERY_ROLL_CERTAINLY_LOWER')
        self.assertEqual(row(roll=[103, 110])['classification'], 'UNRESOLVED_AT_EVERY_ROLL')
        self.assertNotIn('classification', run(self.request(roll=None) | {'solve': {'stat': 'increased_physical_pct'}})['thresholds']['weapon_pdps'])

    def test_stat_that_cannot_move_a_metric(self):
        t = run(self.request(stat='increased_attack_speed_pct', roll=[5, 7], metrics=['weapon_physical_per_hit', 'weapon_pdps']))
        self.assertFalse(t['thresholds']['weapon_physical_per_hit']['affected'])
        self.assertTrue(t['thresholds']['weapon_pdps']['affected'])

    def test_flat_tier_roll_is_the_sum_of_both_ends(self):
        t = run(self.request(stat='flat_cold_sum', roll={'family': 'ColdDamage', 'level': 65}, metrics=['weapon_cold_dps']))
        self.assertEqual(t['roll_range'], [102, 133])

    def test_threshold_stops(self):
        req = self.request()
        req['candidate'] = bow([100, 200], '1.2')
        self.assertEqual(run(req)['stops'][0]['code'], 'threshold-needs-build')
        self.assertEqual(run(self.request(stat='crit'))['stops'][0]['code'], 'bad-solve')
        self.assertEqual(run(self.request(roll=['110.5', 134]))['stops'][0]['code'], 'bad-solve')
        self.assertEqual(run(self.request(metrics=['ice_shot_arrow_cold_input_per_attack']))['stops'][0]['code'], 'metric-unavailable')


class Stops(unittest.TestCase):
    def code(self, result):
        self.assertEqual(result['status'], 'STOP', result)
        self.assertNotIn('comparison', result)
        return result['stops'][0]['code']

    def test_patch(self):
        a = bow([1, 2], 1)
        for patch in ('1.0.0', '1.0.0c', None):
            self.assertEqual(self.code(run({'op': 'compare', 'patch': patch, 'current': a, 'candidate': a})), 'patch-mismatch')

    def test_inputs(self):
        a = bow([100, 200], '1.2')
        self.assertEqual(self.code(cmp(a, built('Runeforged Shortbow'))), 'base-ambiguous')
        self.assertEqual(self.code(cmp(a, built('Imaginary Bow'))), 'base-not-pinned')
        self.assertEqual(self.code(cmp(a, bow([200, 100], '1.2'))), 'bad-range')
        self.assertEqual(self.code(cmp(a, bow([100, 200], 0))), 'bad-number')
        self.assertEqual(self.code(cmp(a, bow([100, 200], float('nan')))), 'bad-number')
        self.assertEqual(self.code(cmp(a, bow([True, 200], 1))), 'bad-number')
        self.assertEqual(self.code(cmp(a, bow([-1, 200], 1))), 'negative-number')
        self.assertEqual(self.code(cmp(a, {'display': a['display'], 'build': {'base': 'Heavy Bow'}})), 'bad-bow')
        self.assertEqual(self.code(cmp(a, bow([1, 2], 1, crit=[1, 2]))), 'bad-display')
        self.assertEqual(self.code(cmp(a, built('Heavy Bow', sockets=2))), 'bad-build')
        self.assertEqual(self.code(cmp(a, a, rounding='floor')), 'bad-rounding')
        self.assertEqual(self.code(run({'op': 'craft', 'patch': PATCH})), 'bad-op')
        self.assertEqual(self.code(run([])), 'bad-op')

    def test_pin_lookups(self):
        a = bow([100, 200], '1.2')
        tiered = lambda **e: built('Heavy Bow', increased_physical_pct=[e])
        self.assertEqual(self.code(cmp(a, tiered(family='LocalPhysicalDamagePercent', level=61))), 'tier-not-pinned')
        self.assertEqual(self.code(cmp(a, tiered(family='IncreasedAccuracy', level=82))), 'family-not-allowed')
        self.assertEqual(self.code(cmp(a, tiered(family='LocalPhysicalDamagePercent', level='60'))), 'bad-level')
        self.assertEqual(self.code(cmp(a, built('Heavy Bow', attack_time_ms=800))), 'aps-mismatch')

    def test_scenarios(self):
        a = bow([100, 200], '1.2')
        self.assertEqual(self.code(cmp(a, a, scenario={'skill': 'Snipe'})), 'skill-not-supported')
        self.assertEqual(self.code(cmp(a, a, scenario={'skill': 'Ice Shot', 'gain_as_extra_cold': 15})), 'bad-scenario')
        self.assertEqual(self.code(cmp(a, a, candidate_scenario=ICE)), 'bad-scenario')
        self.assertEqual(self.code(cmp(a, a, scenario={'skill': 'Ice Shot', 'conversion': {'arrow': 2, 'shard': 1}})), 'bad-scenario')
        self.assertEqual(self.code(cmp(a, a, scenario={'skill': 'Ice Shot', 'added_to_attacks': [{'type': 'cold', 'family': 'FireDamage', 'level': 65}]})), 'family-not-allowed')
        fire = bow([100, 200], '1.2', fire=[5, 9])
        self.assertEqual(self.code(cmp(a, fire, scenario={'skill': 'Ice Shot', 'type_multipliers': {'physical': 1, 'cold': 2}})), 'multiplier-missing')

    def test_unassigned_elemental_withholds_cold(self):
        mixed = bow([54, 90], '1.15', elemental_unassigned=[[29, 50], [33, 54], [10, 198]])
        r = cmp(bow([159, 272], '1.15'), mixed, scenario=ICE)
        self.assertEqual(r['status'], 'OK')
        self.assertIn('weapon_total_dps', r['comparison'])
        self.assertFalse([k for k in r['comparison'] if 'cold' in k or 'ice_shot' in k])
        self.assertTrue(any('Cold metrics withheld' in x for x in r['limits']))


class Contract(unittest.TestCase):
    def walk(self, x, path=''):
        if isinstance(x, dict):
            for k, v in x.items():
                self.assertIsInstance(k, str)
                yield path + '/' + k
                yield from self.walk(v, path + '/' + k)
        elif isinstance(x, list):
            for v in x:
                yield from self.walk(v, path)

    def test_examples_are_json_and_stay_in_scope(self):
        for name, req in upgrade.EXAMPLES.items():
            before = json.dumps(req)
            out = run(req)
            self.assertEqual(json.dumps(req), before, 'request mutated')
            self.assertEqual(out['status'], 'OK', (name, out))
            self.assertEqual(json.loads(json.dumps(out)), out)
            self.assertTrue(out['not_character_dps'])
            self.assertEqual(out['kind'], 'research_candidate')
            for key in self.walk(out):
                self.assertNotRegex(key.rsplit('/', 1)[1], r'(?i)prob|odds|chance|expected|recipe', key)
        self.assertEqual(json.loads(json.dumps(run({'op': 'describe'})))['status'], 'OK')

    def test_metric_names_keep_the_three_things_apart(self):
        r = run(upgrade.EXAMPLES['scenario'])
        self.assertEqual(set(r['comparison']), set(upgrade.METRICS) - {'scenario_weighted_arrow_hit_per_attack', 'scenario_weighted_shard_hit_per_attack'})
        m = r['candidate']['metrics']
        self.assertNotEqual(m['weapon_pdps'], m['ice_shot_arrow_cold_input_per_second_at_weapon_aps'])
        self.assertEqual(r['summary']['auxiliary_not_counted'], ['scenario_attacks_per_second'])
        self.assertNotIn('scenario_attacks_per_second', r['summary']['unresolved'])
        self.assertIn('critical hits', r['excluded'])

    def test_open_rolls_widen_and_never_narrow(self):
        fixed = built('Heavy Bow', increased_physical_pct=[140])
        ranged = built('Heavy Bow', increased_physical_pct=[{'family': 'LocalPhysicalDamagePercent', 'level': 60}])
        a = cmp(fixed, fixed, rounding='any')['current']['metrics']['weapon_pdps']
        b = cmp(ranged, ranged, rounding='any')['current']['metrics']['weapon_pdps']
        self.assertLess(b['lo'], a['lo'])
        self.assertGreater(b['hi'], a['hi'])

    def test_exact_attack_time_removes_base_speed_width(self):
        r = cmp(built('Heavy Bow', attack_time_ms=870), built('Heavy Bow'), rounding='nearest')
        self.assertEqual(r['current']['true_value_bounds']['aps']['exact'], ['100/87', '100/87'])
        self.assertEqual(r['candidate']['true_value_bounds']['aps']['exact'], ['229/200', '231/200'])

    def test_pinned_rows_read_as_the_engine_assumes(self):
        tiers = upgrade.pin_tiers()
        patterns = {'increased_physical_pct': r'^\(\d+—\d+\)% increased Physical Damage', 'increased_attack_speed_pct': r'^\(\d+—\d+\)% increased Attack Speed$',
                    'physical': r'^Adds .+ to .+ Physical Damage', 'cold': r'^Adds .+ to .+ Cold [Dd]amage',
                    'fire': r'^Adds .+ to .+ Fire [Dd]amage', 'lightning': r'^Adds .+ to .+ Lightning [Dd]amage'}
        checked = 0
        for (slot, kind), families in upgrade.FAMILIES.items():
            for (s, family, level), row in tiers.items():
                if s == slot and family in families:
                    self.assertRegex(row['effect'], patterns[kind])
                    self.assertEqual('to Attacks' in row['effect'], slot == 'Quivers')
                    rolls, _ = upgrade.tier(slot, kind, {'family': family, 'level': level}, 'test')
                    first = re.findall(r'\((\d+)—(\d+)\)|(\d+)', row['effect'])[0]
                    lo, hi = (first[0], first[1]) if first[0] else (first[2], first[2])
                    self.assertEqual(rolls[0], (F(lo), F(hi)))
                    checked += 1
        self.assertGreater(checked, 90)

    def test_offline_and_read_only(self):
        import ast
        source = Path(upgrade.__file__).read_text(encoding='utf-8')
        names = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module)
        self.assertEqual(names, {'__future__', 'csv', 'json', 'math', 'sys', 'fractions', 'functools', 'pathlib'})
        for word in ('write_text', 'write_bytes', "'w'", "'a'", 'unlink', 'random'):
            self.assertNotIn(word, source)


if __name__ == '__main__':
    unittest.main()
