"""Replay checks against complete(), limits() and the pinned order_search rules. Software tests only.

They compare the replay with what the planner itself computes. They cannot verify the live game."""
import copy
import json
import random
import sqlite3
import unittest
from collections import Counter

import order_search as rules
import route_replay as rr
import whole_item
from starts import ROOT

BANNED = ('best', '%  chance', 'probab', 'likely', 'recommend', 'odds of', 'expected')
TEXT = [k for k in rr.KEYS if k not in ('materials', 'evidence')]
CURRENT = '\n'.join(['Rarity: Rare', 'Practice bow', 'Ironwood Shortbow', 'Item Level: 70', 'Implicits: 0',
                     '140% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage',
                     '15% increased Attack Speed', 'Gain 15 Mana per enemy killed'])


def total(steps):
    spent = Counter()
    for step in steps:
        spent.update(step['materials'])
    return dict(spent)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = sqlite3.connect((ROOT / 'ice-shot.sqlite').as_uri() + '?mode=ro', uri=True)
        cls.c.row_factory = sqlite3.Row
        cls.cat = whole_item.catalogue(cls.c)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def preset(self, label):
        p = next(x for x in self.cat['presets'] if x['label'].startswith(label))
        base, level, slot, goals = whole_item.choices(self.c, {k: p[k] for k in ('slot', 'base', 'ilvl', 'goals')})
        return base, level, slot, goals, whole_item.essence_map(self.c, slot, level, goals)

    def both(self, base, level, goals, held, used, rarity, essence, acquired):
        """The replay and the route from identical arguments, with the inputs checked for mutation."""
        args = (base, level, goals, held, used, rarity, essence)
        frozen = copy.deepcopy(args)
        replay = rr.explain(*args, acquired)
        self.assertEqual(args, frozen)
        return replay, whole_item.complete(*args, {}, acquired)

    def shape(self, replay):
        self.assertEqual(set(replay), {'status', 'steps', 'limits'})
        self.assertIn(replay['status'], rr.STATUSES)
        self.assertTrue(replay['limits'] and all(isinstance(x, str) and x for x in replay['limits']))
        for step in replay['steps']:
            self.assertEqual(tuple(step), rr.KEYS)
            for k in TEXT:
                self.assertTrue(isinstance(step[k], str) and step[k].strip(), k)
                self.assertNotIn('  ', step[k])
                for word in BANNED:
                    self.assertNotIn(word, step[k].lower())
            self.assertTrue(all(type(n) is int and n > 0 for n in step['materials'].values()))
            self.assertTrue(all(u.startswith('https://poe2db.tw/us/') and ' ' not in u for u in step['evidence']))
            self.assertEqual(sum(tag in step['control'] for tag in (rr.HELD, rr.UNPINNED, rr.NONE)), 1)
            self.assertTrue(step['control'].rstrip().endswith('.'))
        self.assertEqual(json.loads(json.dumps(replay, ensure_ascii=False)), replay)


class Agreement(Base):
    """Every replay must describe the plan complete() builds from the same arguments, or say unsupported."""

    def junk(self, slot, goals, held, side, rng):
        pool = [f['family'] for f in slot['families'] if f['side'] == side and f['family'] not in goals
                and f['family'] not in held]
        return rng.choice(pool) if pool else None

    def cases(self):
        """Fresh starts as plan() builds them, then owned magic and rare states, for every class."""
        for slot in self.cat['slots']:
            rng = random.Random(slot['slot'])
            level = 75
            base = next(b for b in slot['bases'] if b['verified'] and b['drop'] and b['drop'] <= level
                        and 'allowed' not in b['implicit'])
            fams = [(f, [t for t in f['tiers'] if t['level'] <= level]) for f in slot['families']]
            fams = [(f, tiers) for f, tiers in fams if tiers]
            for size in (2, 3, 3, 4, 4, 4, 5, 5, 6, 6):
                rng.shuffle(fams)
                goals = {}
                for f, tiers in fams:
                    if len(goals) < size and sum(g['side'] == f['side'] for g in goals.values()) < rr.CAP:
                        goals[f['family']] = dict(rng.choice(tiers), side=f['side'], optional=False)
                essences = list(whole_item.essence_map(self.c, slot, level, goals).values())
                for held in whole_item.starts_for(goals):
                    used = Counter(goals[k]['side'] for k in held)
                    for e in [None] + essences:
                        yield slot, base, level, goals, held, used, 'magic', e, False
                for _ in range(12):
                    rarity = rng.choice(('magic', 'rare', 'rare'))
                    cap = 1 if rarity == 'magic' else rr.CAP
                    held, used = {}, Counter()
                    for k in rng.sample(list(goals), rng.randint(0, len(goals))):
                        if used[goals[k]['side']] < cap:
                            held[k] = goals[k]['level'] + rng.choice((0, 0, 20))
                            used[goals[k]['side']] += 1
                    for s in rr.SIDE:
                        for _ in range(rng.randint(0, cap - used[s])):
                            other=self.junk(slot, goals, held, s, rng)
                            if not other:break
                            held[other] = 1
                            used[s] += 1
                    if held:
                        e = rng.choice([None, None] + essences) if rarity == 'magic' else None
                        yield slot, base, level, goals, held, used, rarity, e, True

    def test_replay_matches_complete_in_every_class(self):
        seen, modes, slots = Counter(), Counter(), set()
        for slot, base, level, goals, held, used, rarity, e, acquired in self.cases():
            replay, route = self.both(base, level, goals, held, used, rarity, e, acquired)
            self.shape(replay)
            legal = not whole_item.limits(goals, level, held, used)
            if not legal or route is None:
                self.assertEqual(replay['status'], 'unsupported', (slot['slot'], held, used))
                seen['unsupported'] += 1
                continue
            label = (slot['slot'], rarity, dict(held), dict(used), e and e['name'])
            self.assertNotEqual(replay['status'], 'unsupported', (label, replay['limits']))
            self.assertEqual(rr.mismatches(replay, route), [], label)
            self.assertIs(rr.reconcile(replay, route), replay)
            self.assertEqual(total(replay['steps']), route['materials'], label)
            rolls = sum(any(m in s['materials'] for m in rr.RANDOM) for s in replay['steps'])
            self.assertEqual(rolls, route['randoms'], label)
            self.assertEqual(len(replay['steps']), max(1, rolls + bool(e)), label)
            self.assertEqual(replay['status'], 'stop' if not route['materials'] else
                             'projection' if rolls else 'determinate', label)
            self.assertLessEqual(set(route['links']), {u for s in replay['steps'] for u in s['evidence']})
            seen[replay['status']] += 1
            slots.add(slot['slot'])
            modes.update(self.walk(slot, base, level, goals, held, used, rarity, e, acquired, label))
        self.assertEqual(len(slots), len(self.cat['slots']))
        for status in rr.STATUSES:
            self.assertGreater(seen[status], 10, seen)
        for mode in ('forced', 'tight', 'adaptive', 'directed', 'still fits', 'no longer fits'):
            self.assertGreater(modes[mode], 50, modes)
        self.counts = seen, modes

    def walk(self, slot, base, level, goals, held, used, rarity, e, acquired, label):
        """Follow one no-miss path click by click and ask the planner the same questions at each state.

        After a hit, complete() from the new state must list the materials of the remaining steps.
        After each possible miss, limits() must agree on whether the full target still fits."""
        rng = random.Random(repr(label))
        build = rr._Replay(base, level, goals, held, {s: used.get(s, 0) for s in rr.SIDE}, rarity, e, acquired, rr._pinned())
        steps = build.build()['steps']
        held, used, spot, modes = dict(held), Counter(used), build.first, Counter()
        for i, (click, spots) in enumerate(build.trace):
            self.assertIn(spot, spots, label)
            self.assertEqual((spot.P, spot.S), (used['P'], used['S']))
            missing = [k for k in goals if k not in held]
            modes[click.mode] += 1
            if click.kind == 'essence':
                family = e['family']
            else:
                lands = [click.side] if click.mode == 'directed' or click.kind == 'augment' else [s for s in rr.SIDE if spot.open(s) > 0]
                for s in lands:
                    after = dict(held, **{self.junk(slot, goals, held, s, rng): 1})
                    fits = not whole_item.limits(goals, level, after, used + Counter(s))
                    self.assertEqual(fits, spot.fits(s) or not spot.need(s), (label, i, s))
                    phrase = 'still fits' if fits else 'no longer fits'
                    self.assertIn(phrase, steps[i]['on_miss'], (label, i, s))
                    modes[phrase] += 1
                low = rng.choice(missing)
                self.assertIn('below the minimum', whole_item.limits(
                    goals, level, dict(held, **{low: goals[low]['level'] - 1}), used + Counter(goals[low]['side'])))
                self.assertIn('lower tier of a missing family', steps[i]['on_miss'].lower())
                family = rng.choice([k for k in missing if goals[k]['side'] in lands
                                     and not (click.kind == 'augment' and e and k == e['family'])])
            held[family] = goals[family]['level']
            used[goals[family]['side']] += 1
            spot = spot.add(goals[family]['side'], True)
            self.assertIn(spot.occ, steps[i]['after'] + steps[i]['on_hit'], label)
            next_rarity = 'magic' if click.kind == 'augment' else 'rare'
            next_e = e if click.kind == 'augment' else None
            again = whole_item.complete(base, level, goals, held, used, next_rarity, next_e, {}, True)
            rest = total(steps[i + 1:])
            if any(c.mode == 'adaptive' for c, _ in build.trace[i + 1:]):
                # The fresh route lists plain orbs and names the omens as optional. A replan lists them.
                self.assertEqual(again['materials'].get('Exalted Orb', 0), rest.get('Exalted Orb', 0), label)
                for omen in set(again['materials']) - set(rest):
                    self.assertTrue(any('Optional ' + omen in s['control'] for s in steps[i + 1:]), (label, omen))
            else:
                self.assertEqual(again['materials'], rest, (label, i))
        self.assertEqual(spot.missing, 0)
        self.assertFalse([k for k in goals if k not in held])
        return modes

    def test_plan_routes_agree_with_their_replay_or_withhold_it(self):
        """explain() at the entry of complete(), reconcile() on the route plan() finally returns."""
        plain = whole_item.complete

        def wired(base, level, goals, held, used, rarity, essence, stock, acquired):
            replay = rr.explain(base, level, goals, held, used, rarity, essence, acquired)
            route = plain(base, level, goals, held, used, rarity, essence, stock, acquired)
            return route and dict(route, _at_entry=replay)
        whole_item.complete = wired
        try:
            seen = Counter()
            payloads = [{k: p[k] for k in ('slot', 'base', 'ilvl', 'goals')} for p in self.cat['presets']]
            payloads.append(dict(payloads[0], current=CURRENT))
            payloads.append(dict(payloads[0], current=CURRENT.replace('{crafted}Adds 20 to 35','Adds 22 to 37').replace('15% increased Attack Speed\nGain 15 Mana per enemy killed',
                                                                      '6% increased Attack Speed')))
            for payload in payloads:
                for route in whole_item.plan(self.c, payload)['routes']:
                    if '_at_entry' not in route:  # not built by complete(), for example a rare replacement
                        self.assertNotIn('replay', route)
                        seen['no replay'] += 1
                        continue
                    final = rr.reconcile(route['_at_entry'], route)
                    self.shape(final)
                    seen[final['status']] += 1
                    if 'Annulment' in ' '.join(route['materials']):
                        # plan() put a removal in front of the add-only finish. That replay must not be shown.
                        self.assertEqual(final['status'], 'unsupported', route['title'])
                        self.assertIn('Annulment', final['limits'][0])
                        self.assertNotEqual(route.get('replay', final)['status'], 'projection')
                        seen['withheld recovery'] += 1
                        continue
                    self.assertIs(final, route['_at_entry'], route['title'])
                    self.assertEqual(total(final['steps']), route['materials'], route['title'])
                    if 'replay' in route:  # the planner's own wiring must give the same answer
                        self.assertEqual(route['replay'], final, route['title'])
        finally:
            whole_item.complete = plain
        for key in ('projection', 'no replay', 'withheld recovery'):
            self.assertGreater(seen[key], 0, seen)


class Derivation(Base):
    """Hand-checked cases. Each names the deduction a player should be able to read off the replay."""

    def test_regal_branches_by_side_and_names_optional_omens(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 60, 'IncreasedAttackSpeed': 30}
        replay, route = self.both(base, level, goals, held, Counter('PS'), 'magic', None, False)
        regal, exalt = replay['steps']
        self.assertEqual((replay['status'], regal['action'], exalt['action']), ('projection', 'Regal Orb', 'Exalted Orb'))
        self.assertIn('A prefix hit (Razor-sharp) gives 2P / 1S, still missing of the Marksman (suffix, 2 open)', regal['on_hit'])
        self.assertIn('a suffix hit (of the Marksman) gives 1P / 2S, still missing Razor-sharp (prefix, 2 open)', regal['on_hit'])
        self.assertIn('2P / 1S if it is a prefix, 1P / 2S if it is a suffix', regal['after'])
        # One spare slot on each side: an unwanted line costs the orb, not the target.
        self.assertIn('still fits', regal['on_miss'])
        self.assertNotIn('no longer fits', regal['on_miss'])
        self.assertIn('2P / 1S, still missing of the Marksman', exalt['before'])
        self.assertIn('1P / 2S, still missing Razor-sharp', exalt['before'])
        self.assertIn('At 2P / 1S: only a suffix is needed but a prefix slot is open', exalt['control'])
        self.assertIn('Optional Omen of Dextral Exaltation forces a suffix. It is outside the listed materials', exalt['control'])
        self.assertIn('Optional Omen of Sinistral Exaltation forces a prefix', exalt['control'])
        self.assertIn('a prefix (3P / 1S) lands on a side that needs nothing', exalt['on_miss'])
        self.assertIn('all 4 targets present', exalt['on_hit'])
        self.assertIn('Stop there', exalt['on_hit'])
        self.assertEqual(route['materials'], {'Regal Orb': 1, 'Exalted Orb': 1})
        self.assertTrue(any('Optional Exaltation omens' in x for x in replay['limits']))

    def test_every_slot_needed_means_no_omen_and_any_miss_ends_it(self):
        base, level, slot, goals, ess = self.preset('Physical bow · six')
        held = {'LocalPhysicalDamagePercent': 75, 'IncreasedAttackSpeed': 37}
        for e, clicks in ((None, 4), (ess['PhysicalDamage'], 4)):
            replay, route = self.both(base, level, goals, held, Counter('PS'), 'magic', e, False)
            self.assertEqual(len(replay['steps']), clicks)
            self.assertFalse(any('Omen' in m for s in replay['steps'] for m in s['materials']))
            for step in replay['steps'][1:]:
                self.assertEqual(step['action'], 'Exalted Orb')
                self.assertIn('every open slot is needed by a missing target', step['control'])
                self.assertIn('no longer fits', step['on_miss'])
                self.assertNotIn('still fits', step['on_miss'])
            last = replay['steps'][-1]
            self.assertIn('At 3P / 2S: prefixes are full, so the line must be a suffix', last['control'])
            self.assertIn('gives 3P / 3S, all 6 targets present', last['on_hit'])
            self.assertIn('no missing target can still be added', last['on_miss'])
        self.assertIn('3P / 1S or 2P / 2S or 1P / 3S', self.both(
            base, level, goals, held, Counter('PS'), 'magic', None, False)[0]['steps'][1]['after'])

    def test_side_order_fills_one_side_first_to_save_omens(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 75, 'ColdDamage': 60}
        replay, route = self.both(base, level, goals, held, Counter('PP'), 'rare', None, True)
        self.assertEqual([s['action'] for s in replay['steps']],
                         ['Omen of Sinistral Exaltation + Exalted Orb', 'Exalted Orb', 'Exalted Orb'])
        first, second, third = replay['steps']
        self.assertIn('Order matters: prefixes first', first['control'])
        self.assertIn('This order spends 1 directional omen. Suffixes first would spend 3.', first['control'])
        self.assertIn('leaves no open prefix slot for 1 missing prefix target', first['on_miss'])
        self.assertIn('Side fixed by capacity, not by an omen: prefixes are full', second['control'])
        self.assertIn('still missing either of Renown or of the Marksman (suffix, 2 open)', second['on_hit'])
        self.assertIn('still leaves 2 open suffix slots for 2 missing suffix targets', second['on_miss'])
        self.assertIn('of Renown or of the Marksman, whichever is still missing', third['on_hit'])
        self.assertIn('1 other line kept as found: ColdDamage', first['before'])
        self.assertEqual(route['materials'], {'Omen of Sinistral Exaltation': 1, 'Exalted Orb': 3})

    def test_side_order_is_free_when_neither_side_fills(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 60, 'IncreasedAttackSpeed': 30}
        replay, _ = self.both(base, level, goals, held, Counter('PS'), 'rare', None, True)
        self.assertEqual([s['action'] for s in replay['steps']],
                         ['Omen of Sinistral Exaltation + Exalted Orb', 'Omen of Dextral Exaltation + Exalted Orb'])
        self.assertIn('Side order is free here: every order spends 2 directional omens', replay['steps'][0]['control'])
        self.assertNotIn('Side order', replay['steps'][1]['control'])

    def test_capacity_alone_can_fix_the_side(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 75, 'PhysicalDamage': 60, 'ColdDamage': 60, 'IncreasedAttackSpeed': 30}
        replay, route = self.both(base, level, goals, held, Counter('PPPS'), 'rare', None, True)
        step, = replay['steps']
        self.assertEqual((step['action'], step['materials']), ('Exalted Orb', {'Exalted Orb': 1}))
        self.assertIn('only suffixes are missing and prefixes are already full', step['control'])
        self.assertIn('Holds 3 of 4 targets', step['before'])

    def test_essence_step_is_forced_and_held(self):
        base, level, slot, goals, ess = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 60, 'IncreasedAttackSpeed': 30}
        replay, route = self.both(base, level, goals, held, Counter('PS'), 'magic', ess['PhysicalDamage'], False)
        first, second = replay['steps']
        self.assertEqual(first['action'], 'Greater Essence of Abrasion')
        self.assertIn('Rare · 2P / 1S. New crafted prefix: Adds (16—24) to (28—42) Physical Damage', first['after'])
        self.assertIn('No miss branch for the line', first['on_miss'])
        self.assertIn('Order: this is the first click because the essence needs a magic item', first['control'])
        self.assertIn(rr.HELD + ' Greater Essence of Abrasion text pinned in the 1.0.0b snapshot: '
                      '“Upgrades a Magic item to a Rare item, adding a guaranteed modifier”', first['control'])
        self.assertEqual(first['evidence'], ['https://poe2db.tw/us/Greater_Essence_of_Abrasion',
                                             'https://poe2db.tw/us/Crafted_Modifiers'])
        self.assertEqual(second['action'], 'Omen of Dextral Exaltation + Exalted Orb')
        self.assertIn(rr.UNPINNED, second['control'])
        self.assertIn('assumption of the route with no pinned text behind it', second['control'])
        self.assertIn('Held evidence (pinned in the snapshot, under review): step 1. '
                      'Unpinned (outside the pinned replay rules): step 2.', replay['limits'])

    def test_determinate_essence_on_a_ring_without_pinned_tooltip(self):
        base, level, slot, goals, ess = self.preset('Defensive ring')
        held = {'IncreasedLife': 54, 'FireResistance': 60}
        replay, route = self.both(base, level, goals, held, Counter('PS'), 'magic', ess['ColdResistance'], False)
        step, = replay['steps']
        self.assertEqual((replay['status'], route['randoms']), ('determinate', 0))
        self.assertIn(rr.HELD + ' No tooltip text is pinned for Greater Essence of Thawing. '
                      'The pinned class essence pool row is the only support', step['control'])
        self.assertIn('all 3 targets present. Stop there', step['on_hit'])
        regal, _ = self.both(base, level, goals, held, Counter('PS'), 'magic', None, False)
        self.assertIn('No prefix target is missing, so only a suffix can be a hit', regal['steps'][0]['control'])
        self.assertIn('A prefix (2P / 1S) lands on a side that needs nothing', regal['steps'][0]['on_miss'])
        self.assertIn(rr.HELD + ' Regal Orb text pinned', regal['steps'][0]['control'])

    def test_stop_states(self):
        base, level, slot, goals, _ = self.preset('Defensive ring')
        done = {'IncreasedLife': 60, 'FireResistance': 60, 'ColdResistance': 60}
        replay, route = self.both(base, level, goals, done, Counter('PSS'), 'rare', None, True)
        self.assertEqual((replay['status'], replay['steps'][0]['action'], route['materials']), ('stop', 'Stop', {}))
        self.assertIn(rr.NONE, replay['steps'][0]['control'])
        two = {k: goals[k] for k in ('IncreasedLife', 'FireResistance')}
        replay, route = self.both(base, level, two, {'IncreasedLife': 54, 'FireResistance': 60}, Counter('PS'), 'magic', None, False)
        self.assertEqual((replay['status'], replay['steps'][0]['action']), ('stop', 'Find the magic base'))
        self.assertIn('How often this start appears and what it costs to find are unknown', replay['steps'][0]['control'])
        self.assertEqual(route['title'], 'Find the magic base')

    def test_unsupported_states_say_why(self):
        base, level, slot, goals, ess = self.preset('Physical bow · four')
        held, used = {'LocalPhysicalDamagePercent': 60, 'IncreasedAttackSpeed': 30}, Counter('PS')
        cold = next(f for f in slot['families'] if f['family'] == 'ColdDamage')['family']
        cases = {
            'below the minimum': (base, level, goals, dict(held, PhysicalDamage=8), Counter('PPS'), 'rare', None, True),
            'complete() returns no route': (base, level, goals, held, used, 'magic', ess['IncreasedAttackSpeed'], False),
            'needs a magic item': (base, level, goals, held, used, 'rare', ess['PhysicalDamage'], True),
            'more prefix slots with only 0 open': (base, level, goals, {'LocalPhysicalDamagePercent': 60, cold: 60, 'FireDamage': 60},
                                                   Counter('PPP'), 'rare', None, True),
            'needs ordinary item level': (base, 40, goals, held, used, 'magic', None, True),
            'starts at item level 67': (base, 40, {k: dict(g, level=1) for k, g in goals.items()}, {}, Counter(), 'magic', None, True),
            'nonstandard affix limits': (dict(base, implicit='-1 Prefix Modifier allowed'), level, goals, held, used, 'magic', None, False),
            'unconfirmed ordinary drop gate': (dict(base, verified=False), level, goals, held, used, 'magic', None, False),
            'modelled as a magic item only': (base, level, goals, held, used, 'rare', None, False),
            'at most 1 of each side': (base, level, goals, held, Counter('PPS'), 'magic', None, True),
            'occupied slots disagree': (base, level, goals, held, Counter('P'), 'magic', None, True),
            'Only magic and rare': (base, level, goals, held, used, 'normal', None, True),
            'shapes complete() uses': (base, level, {'X': {}}, {}, Counter(), 'magic', None, True),
        }
        for reason, args in cases.items():
            replay = rr.explain(*args)
            self.shape(replay)
            self.assertEqual((replay['status'], replay['steps']), ('unsupported', []), reason)
            self.assertIn(reason, ' '.join(replay['limits']), reason)

    def test_unverifiable_snapshot_withholds_the_replay(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        real = rr.snapshot

        def broken():
            raise ValueError('Patch mismatch')
        rr._pinned.cache_clear()
        rr.snapshot = broken
        try:
            replay = rr.explain(base, level, goals, {'LocalPhysicalDamagePercent': 60}, Counter('P'), 'magic', None, True)
        finally:
            rr.snapshot = real
            rr._pinned.cache_clear()
        self.assertEqual(replay['status'], 'unsupported')
        self.assertIn('could not be verified', replay['limits'][0])

    def test_reconcile_withholds_a_replay_the_route_outgrew(self):
        base, level, slot, goals, _ = self.preset('Physical bow · four')
        held = {'LocalPhysicalDamagePercent': 60, 'IncreasedAttackSpeed': 30}
        replay, route = self.both(base, level, goals, held, Counter('PS'), 'magic', None, False)
        self.assertIs(rr.reconcile(replay, route), replay)
        edited = dict(route, materials=dict(route['materials'], **{'Orb of Annulment': 1}))
        out = rr.reconcile(replay, edited)
        self.assertEqual((out['status'], out['steps']), ('unsupported', []))
        self.assertIn('Orb of Annulment', out['limits'][0])
        self.assertEqual(rr.reconcile(replay, None)['status'], 'unsupported')
        self.assertIn('random additions', rr.reconcile(replay, dict(route, randoms=5))['limits'][0])
        self.assertIn('sources', rr.reconcile(replay, dict(route, links=route['links'] + ['https://poe2db.tw/us/Other']))['limits'][0])
        self.assertEqual(replay['status'], 'projection')

    def test_augment_first_before_essence_and_regal_on_one_mod_magic(self):
        base, level, slot, goals, ess = self.preset('Physical bow · four')
        three = {k: goals[k] for k in ('LocalPhysicalDamagePercent', 'PhysicalDamage', 'IncreasedAttackSpeed')}
        held = {'LocalPhysicalDamagePercent': 60}
        # 1. Augment + Essence (0 Exalts, 0 Omens)
        replay, route = self.both(base, level, three, held, Counter('P'), 'magic', ess['PhysicalDamage'], False)
        self.assertIs(rr.reconcile(replay, route), replay)
        aug, essence_step = replay['steps']
        self.assertEqual((aug['action'], essence_step['action']), ('Orb of Augmentation', 'Greater Essence of Abrasion'))
        self.assertIn('Magic · 1P / 1S. Added suffix from the ordinary pool. Existing line kept.', aug['after'])
        self.assertIn(rr.HELD, aug['control'])
        self.assertIn('Magic · 1P / 1S', essence_step['before'])
        self.assertIn('Rare · 2P / 1S', essence_step['after'])
        self.assertEqual(route['materials'], {'Orb of Augmentation': 1, 'Greater Essence of Abrasion': 1})
        # 2. Augment + Regal (no Essence)
        replay_r, route_r = self.both(base, level, three, held, Counter('P'), 'magic', None, False)
        self.assertIs(rr.reconcile(replay_r, route_r), replay_r)
        self.assertEqual([s['action'] for s in replay_r['steps']], ['Orb of Augmentation', 'Regal Orb'])
        self.assertIn('Magic · 1P / 1S', replay_r['steps'][1]['before'])
        self.assertEqual(route_r['title'], 'Augment + Regal route')
        # 3. Augment to 2-mod magic (no Regal needed)
        two = {k: goals[k] for k in ('LocalPhysicalDamagePercent', 'IncreasedAttackSpeed')}
        replay_2, route_2 = self.both(base, level, two, held, Counter('P'), 'magic', None, False)
        self.assertIs(rr.reconcile(replay_2, route_2), replay_2)
        self.assertEqual([s['action'] for s in replay_2['steps']], ['Orb of Augmentation'])
        self.assertEqual(route_2['title'], 'Augment to 2-mod magic')
        self.assertEqual(route_2['materials'], {'Orb of Augmentation': 1})


class PinnedRules(Base):
    """Where order_search pins a rule for the click, the replay must branch the way that rule does."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.snap = rules.Snapshot.load()

    def test_regal_and_essence_steps_agree_with_the_pinned_rules(self):
        checked = Counter()
        for p in self.cat['presets']:
            if p['slot'] not in rules.SLOTS:
                continue
            base, level, slot, goals = whole_item.choices(self.c, {k: p[k] for k in ('slot', 'base', 'ilvl', 'goals')})
            split = {k: (g['level'],) for k, g in goals.items()}
            # Check both 1-mod magic starts (from starts_for) and 2-mod magic pairs (1P + 1S).
            starts = list(whole_item.starts_for(goals))
            p_keys = [k for k, v in goals.items() if v['side'] == 'P']
            s_keys = [k for k, v in goals.items() if v['side'] == 'S']
            if p_keys and s_keys:
                starts.append({p_keys[0]: goals[p_keys[0]]['level'], s_keys[0]: goals[s_keys[0]]['level']})
            for held in starts:
                used = Counter(goals[k]['side'] for k in held)
                state = rules.magic_start(self.snap, base['id'], level, list(held.items()))
                missing = [k for k in goals if k not in held]
                for e in [None] + list(whole_item.essence_map(self.c, slot, level, goals).values()):
                    replay = rr.explain(base, level, goals, held, used, 'magic', e, False)
                    aug_side = rr._augment_side(goals, missing, {s: used.get(s, 0) for s in rr.SIDE}, 'magic', e)
                    if replay['status'] == 'unsupported':
                        action = rules.essence(e['name']) if e else rules.REGAL
                        ap = rules.apply(self.snap, state, action, split=split)
                        self.assertTrue(ap.refusal and ap.refusal.rule == 'family', (p['label'], held, e))
                        checked['refused'] += 1
                        continue
                    step = replay['steps'][0]
                    if aug_side:
                        ap = rules.apply(self.snap, state, rules.AUGMENT, split=split)
                        self.assertIsNone(ap.refusal)
                        self.assertEqual(ap.evidence.grade in rules.ACCEPT, rr.HELD in step['control'])
                        self.assertTrue(all(o.state.rarity == 'magic' and o.removed is None for o in ap.outcomes))
                        self.assertEqual(ap.kind, 'random_addition')
                        aug_missing = [k for k in missing if goals[k]['side'] == aug_side and (not e or k != e['family'])]
                        hits = {o.added.side for o in ap.outcomes
                                if o.added.family in aug_missing and min(o.added.levels) >= goals[o.added.family]['level']}
                        self.assertEqual(hits, {aug_side})
                        self.assertIn(f"{rr.SIDE[aug_side]} hit (", step['on_hit'].lower())
                        for o in ap.outcomes:
                            self.assertIn(f"{o.state.count('P')}P / {o.state.count('S')}S", step['after'])
                        checked['augment'] += 1
                        continue
                    action = rules.essence(e['name']) if e else rules.REGAL
                    ap = rules.apply(self.snap, state, action, split=split)
                    self.assertIsNone(ap.refusal)
                    self.assertEqual(ap.evidence.grade in rules.ACCEPT, rr.HELD in step['control'], (e and e['name']))
                    self.assertTrue(all(o.state.rarity == 'rare' and o.removed is None for o in ap.outcomes))
                    if e:
                        out, = ap.outcomes
                        self.assertEqual((ap.kind, out.added.family, out.added.side, out.added.crafted),
                                         ('forced', e['family'], e['side'], True))
                        self.assertIn(f"Rare · {out.state.count('P')}P / {out.state.count('S')}S", step['after'])
                        checked['essence'] += 1
                        continue
                    self.assertEqual(ap.kind, 'random_addition')
                    hits = {o.added.side for o in ap.outcomes
                            if o.added.family in missing and min(o.added.levels) >= goals[o.added.family]['level']}
                    low = [o for o in ap.outcomes
                           if o.added.family in missing and max(o.added.levels) < goals[o.added.family]['level']]
                    self.assertEqual(hits, {goals[k]['side'] for k in missing})
                    for s, word in rr.SIDE.items():
                        self.assertEqual(f"{word} hit (" in step['on_hit'].lower(), s in hits)
                    for o in ap.outcomes:
                        self.assertIn(f"{o.state.count('P')}P / {o.state.count('S')}S", step['after'])
                    self.assertTrue(low)  # the pinned pool does hold lower tiers of a missing family
                    self.assertIn('lower tier of a missing family', step['on_miss'].lower())
                    checked['regal'] += 1
        for kind in ('augment', 'regal', 'essence', 'refused'):
            self.assertGreater(checked[kind], 0, checked)


if __name__ == '__main__':
    unittest.main()
