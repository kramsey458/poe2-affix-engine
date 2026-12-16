"""The click-by-click solver against hand-worked cases, a second solver and family-level replays."""
import json
import math
import random
import re
import unittest
from pathlib import Path

import craft_policy as cp

ALL = [cp.BASE, cp.ANNUL, cp.FRACTURE, cp.WHITTLE] + list(cp.FLOOR) + [n for d in cp.OMEN.values() for n in d.values()]
REPAIR = [n for n in ALL if not n.startswith('Omen') and n != cp.FRACTURE]


def rows(*specs):
    """(side, family, level, weight) as pool rows."""
    return [(side, family, level, family, family, float(weight), 'primary') for side, family, level, weight in specs]


# Two sides, a low tier for each target, unrelated families above and below the targets.
POOL = rows(('P', 'A', 40, 30), ('P', 'A', 5, 70), ('P', 'x1', 10, 100), ('P', 'x2', 60, 100), ('P', 'x3', 20, 60), ('P', 'x4', 50, 40),
            ('S', 'B', 45, 40), ('S', 'B', 1, 80), ('S', 'y1', 12, 100), ('S', 'y2', 55, 80), ('S', 'y3', 33, 100), ('S', 'y4', 8, 60))
GOALS = {'A': ('P', 40), 'B': ('S', 45)}


def weights(**over):
    out = {n: 1. for n in ALL}
    out.update({n: 3. for n in ALL if n.startswith(('Greater', 'Omen'))})
    out.update({n: 8. for n in ALL if n.startswith('Perfect')})
    out.update(over)
    return out


def model(allowed=ALL, goals=GOALS, pool=POOL, ilvl=80, essences=(), prices=None, **kw):
    w = prices or weights()
    w.update({e[0]: 4. for e in essences if e[0] not in w})
    return cp.Model(pool, goals, ilvl, w, essences, set(allowed) | {cp.BASE} | {e[0] for e in essences}, **kw)


def state(m, codes=None, junk=None, magic=False):
    """Item with the given target codes and (soft, hard) unwanted lines per side."""
    codes, junk = codes or {}, junk or {}
    parts = [m.side[s].index[tuple(codes.get(f, cp.ABSENT) for f, _ in m.side[s].goals), *junk.get(s, (0, 0))] for s in cp.SIDES]
    n = parts[0] * m.ns + parts[1]
    return m.magic[n] if magic else n


def value_iteration(m, passes=200000):
    """Plain cost iteration on `outcomes`. Slow, and it shares none of the Policy arithmetic."""
    cost = [0.] * m.total
    live = m.live + [n for n in m.rare_of if not m.finished(n)] + [m.normal]
    table = []
    for n in live:
        acts = [(m.price(m.materials(a)), [(p, k) for p, k, _ in m.outcomes(n, a)]) for a in m.actions(n)]
        table.append((n, acts))
    for _ in range(passes):
        worst, again = 0., cost[m.normal] + m.weights[cp.BASE]
        for n, acts in table:
            best = again if n != m.normal else math.inf
            for price, flow in acts:
                best = min(best, price + sum(p * (0. if k == cp.DONE else again if k == cp.DEAD else cost[k]) for p, k in flow))
            worst = max(worst, abs(best - cost[n]) / max(best, 1))
            cost[n] = best
        if worst < 1e-11:
            return cost, cost[m.normal] + m.weights[cp.BASE]
    raise AssertionError('no convergence')


class CurrencyData(unittest.TestCase):
    def test_every_currency_the_solver_uses_has_published_wording(self):
        listed = cp.currency()
        self.assertEqual(set(listed), set(ALL) - {cp.BASE})
        for name, row in listed.items():
            self.assertEqual(row['floor'] or 0, cp.FLOOR.get(name, 0), name)
            self.assertTrue(row['text'].strip(), name)
            self.assertRegex(row['url'], r'^https://poe2db\.tw/us/\w+$')
            self.assertTrue(1 <= row['drop_level'] <= 100, name)

    def test_no_price_or_rate_is_stored(self):
        raw = json.loads((Path(cp.ROOT) / 'data' / 'currency.json').read_text('utf8'))
        self.assertEqual(raw['patch'], '1.0.0b')
        self.assertEqual({k for r in raw['items'] for k in r}, {'name', 'floor', 'drop_level', 'text', 'url'})
        self.assertFalse(re.search(r'price|chance to drop|weight', json.dumps(raw['items']), re.I))


class Rules(unittest.TestCase):
    def test_minimum_level_keeps_a_family_that_is_wholly_below_it(self):
        pool = rows(('P', 'A', 40, 1), ('P', 'A', 10, 1), ('P', 'B', 30, 1), ('P', 'B', 20, 1))
        kept = lambda rule: [(r[1], r[2]) for r in cp.at_floor(pool, 35, rule)]
        self.assertEqual(kept('highest'), [('A', 40), ('B', 30)])
        self.assertEqual(kept('all'), [('A', 40), ('B', 30), ('B', 20)])

    def test_every_action_is_a_distribution_and_the_shortcut_agrees(self):
        m = model(essences=[('Essence of B', 'B', 45, True), ('Perfect Essence of A', 'A', 40, False)], goals={**GOALS, 'y1': ('S', 12)})
        policy = cp.Policy(m)
        rng = random.Random(4)
        for n in rng.sample(m.live, 200) + sorted(m.rare_of) + [m.normal]:
            if m.finished(n):
                continue
            for action in m.actions(n):
                flow = m.outcomes(n, action)
                self.assertAlmostEqual(sum(p for p, _, _ in flow), 1, 9, action)
                self.assertTrue(all(p > 0 for p, _, _ in flow))
        # The solver scores Chaos and Exalted through shared half-steps. `options` scores each one whole.
        for n in m.live:
            self.assertLess(abs(policy.options(n)[0][0] - policy.cost(n)), 1e-3 * policy.again)

    def test_fracture_needs_four_lines_and_happens_once(self):
        m = model()
        three = state(m, dict(A=cp.HELD, B=cp.HELD), dict(P=(0, 1)))
        four = state(m, dict(A=cp.HELD, B=cp.LOW), dict(P=(0, 1), S=(1, 0)))
        self.assertNotIn(('fracture',), m.actions(three))
        self.assertIn(('fracture',), m.actions(four))
        flow = m.outcomes(four, ('fracture',))
        self.assertEqual(sorted((p, k == cp.DEAD) for p, k, _ in flow), [(.25, False), (.75, True)])
        locked = next(k for _, k, _ in flow if k != cp.DEAD)
        self.assertNotIn(('fracture',), m.actions(locked))
        self.assertTrue(all(label[0] != 'lost' for _, _, label in m.removed(locked)))

    def test_a_crafted_line_fills_the_only_crafted_slot(self):
        swap = ('Perfect Essence of A', 'A', 40, False)
        m = model(essences=[swap, ('Perfect Essence of B', 'B', 45, False)])
        free = state(m, junk=dict(P=(0, 1), S=(0, 1)))
        self.assertTrue(any(a[0] == 'swap' for a in m.actions(free)))
        n, _ = m.craft(state(m, junk=dict(S=(0, 1))), swap)
        self.assertEqual(m.side['P'].states[n // m.ns][0], (cp.CRAFTED,))
        self.assertFalse(any(a[0] == 'swap' for a in m.actions(n)))

    def test_whittling_only_takes_lines_that_are_surely_lowest(self):
        m = model()
        self.assertEqual(m.split, 40)
        n = state(m, dict(A=cp.HELD, B=cp.LOW), dict(P=(1, 1)))
        gone = {label for _, _, label in m.removed(n, whittle=True)}
        self.assertEqual(gone, {('junk', 'P', 'soft'), ('cleared', 'S', 0)})
        clean = state(m, dict(A=cp.HELD), dict(S=(0, 1)))
        self.assertFalse(any(a[-1] == 'W' for a in m.actions(clean)))

    def test_side_omens_are_offered_only_when_they_change_something(self):
        m = model()
        one_side = state(m, dict(A=cp.HELD), dict(P=(0, 1)))
        self.assertEqual({a[2] for a in m.actions(one_side) if a[0] == 'chaos'} - {'W'}, {None})
        both = state(m, dict(A=cp.HELD), dict(S=(0, 1)))
        self.assertEqual({a[2] for a in m.actions(both) if a[0] == 'chaos'}, {None, 'P', 'S'})

    def test_orbs_stop_at_their_item_level(self):
        low = model(ilvl=49)
        self.assertEqual({a[1] for a in low.actions(state(low, junk=dict(P=(0, 1)))) if a[0] == 'chaos'}, {0, 35})

    def test_magic_items_hold_one_prefix_and_one_suffix(self):
        m = model()
        n = state(m, dict(A=cp.HELD), magic=True)
        self.assertEqual({x[0] for a in m.actions(n) if a[0] == 'augment' for _, _, (x,) in m.outcomes(n, a) if x[1] == 'P'}, set())
        self.assertFalse(any(a[0] in ('chaos', 'annul', 'exalt', 'fracture') for a in m.actions(n)))

    def test_an_occupied_slot_takes_out_the_average_family(self):
        """The compact count equals the exact mean over which unrelated family sits in the slot."""
        m = model(allowed=set(ALL) - {cp.WHITTLE})
        n = state(m, junk=dict(P=(0, 1)))
        got = {label: p for p, _, label in m.added(n, 0, 'P')}
        junk = {'x1': 100, 'x2': 100, 'x3': 60, 'x4': 40}
        left = 400 - sum(w * w / 300 for w in junk.values())
        self.assertAlmostEqual(got['hit', 'P', 0], 30 / left)
        self.assertAlmostEqual(got['low', 'P', 0], 70 / left)

    def test_even_side_reading(self):
        m = model(side_model='even')
        share = sum(p for p, _, label in m.added(state(m), 0) if label[1] == 'P')
        self.assertAlmostEqual(share, .5)
        self.assertAlmostEqual(sum(p for p, _, label in model().added(state(m), 0) if label[1] == 'P'), 400 / 860)


class Solver(unittest.TestCase):
    def test_hand_worked_single_target(self):
        """One click, one in four: four bases and four orbs."""
        pool = rows(('P', 'A', 1, 1), ('P', 'B', 1, 1), ('S', 'C', 1, 2))
        m = model([cp.TRANSMUTE[0]], {'A': ('P', 1)}, pool, prices={cp.BASE: 1., cp.TRANSMUTE[0]: .5})
        policy = cp.Policy(m)
        self.assertAlmostEqual(policy.again, 6, 3)
        bill = policy.bill()
        self.assertAlmostEqual(bill['materials'][cp.BASE], 4, 3)
        self.assertAlmostEqual(bill['materials'][cp.TRANSMUTE[0]], 4, 3)
        self.assertAlmostEqual(bill['clicks'], 4, 3)

    def test_hand_worked_repair(self):
        """With augmentation the first suffix is useful: it leaves only the prefix open.

        Transmute: 1/4 done, 1/4 wrong prefix, 1/2 suffix. Augment after a suffix: 1/2 done.
        A base finishes with chance 1/4 + 1/2 * 1/2 = 1/2 and spends 1 + .5 + .5 * .5."""
        pool = rows(('P', 'A', 1, 1), ('P', 'B', 1, 1), ('S', 'C', 1, 2))
        prices = {cp.BASE: 1., cp.TRANSMUTE[0]: .5, cp.AUGMENT[0]: .5}
        policy = cp.Policy(model([cp.TRANSMUTE[0], cp.AUGMENT[0]], {'A': ('P', 1)}, pool, prices=prices))
        self.assertAlmostEqual(policy.again, 1.75 / .5, 3)
        self.assertAlmostEqual(policy.chance[policy.model.normal], .5, 4)

    def test_matches_plain_value_iteration(self):
        essence = [('Essence of B', 'B', 45, True), ('Perfect Essence of A', 'A', 40, False)]
        for name, m in (('everything', model(max_bad=3)), ('repair', model(REPAIR)),
                        ('essences', model(REPAIR, essences=essence)), ('even sides', model(side_model='even', max_bad=2)),
                        ('all tiers', model(set(ALL) - {cp.WHITTLE}, rule='all'))):
            with self.subTest(name):
                policy = cp.Policy(m)
                cost, again = value_iteration(m)
                self.assertAlmostEqual(policy.again / again, 1, 3)
                for n in m.live:
                    self.assertLess(abs(policy.cost(n) - min(cost[n], again)) / again, 2e-3)

    def test_bill_adds_up_to_the_objective(self):
        for allowed in (REPAIR, ALL):
            policy = cp.Policy(model(allowed))
            m = policy.model
            self.assertAlmostEqual(policy.bill()['weighted'] / policy.again, 1, 3)
            for n in random.Random(2).sample(m.live, 40):
                self.assertAlmostEqual(policy.bill(n)['weighted'] / min(policy.cost(n), policy.again), 1, 2)

    def test_more_tools_never_cost_more(self):
        """Compared under one limit on unwanted lines, because that limit is part of the model."""
        steps = [[n for n in REPAIR if 'Chaos' not in n and n != cp.ANNUL], REPAIR, [n for n in ALL if n not in (cp.WHITTLE, cp.FRACTURE)],
                 [n for n in ALL if n != cp.WHITTLE], ALL]
        costs = [cp.Policy(model(allowed, max_bad=3)).again for allowed in steps]
        for before, after in zip(costs, costs[1:]):
            self.assertLessEqual(after, before * 1.001)
        self.assertLess(costs[1], costs[0] * .9)

    def test_replays_agree_with_the_solved_mean(self):
        policy = cp.Policy(model())
        out = cp.simulate(policy, 3000, 11)
        self.assertEqual(out['finished'], 3000)
        # Five percent covers what averaging the occupied families can hide in a pool this small.
        self.assertLess(abs(out['mean'] - policy.again), 1.5 * out['error'] + .05 * policy.again)

    def test_replays_are_seeded_and_respect_the_stash(self):
        policy = cp.Policy(model())
        self.assertEqual(cp.simulate(policy, 50, 3), cp.simulate(policy, 50, 3))
        stock = {n: math.inf for n in policy.model.weights}
        stock[cp.BASE] = 1
        one = cp.simulate(policy, 400, 3, stock=stock)
        self.assertLessEqual(one['materials'][cp.BASE]['p90'], 1)
        share = policy.chance[policy.model.normal]
        self.assertLess(abs(one['finished'] / 400 - share), 4 * (share * (1 - share) / 400) ** .5 + .03)

    def test_out_of_reach_is_refused_not_quoted(self):
        pool = rows(*[('P', f'T{i}', 1, 1) for i in range(3)], *[('S', f'U{i}', 1, 1) for i in range(3)],
                    ('P', 'x', 1, 1e5), ('P', 'x2', 1, 1e5), ('P', 'x3', 1, 1e5), ('S', 'y', 1, 1e5), ('S', 'y2', 1, 1e5), ('S', 'y3', 1, 1e5))
        goals = {f'{k}{i}': (s, 1) for k, s in (('T', 'P'), ('U', 'S')) for i in range(3)}
        with self.assertRaises(cp.OutOfReach):
            cp.Policy(model([n for n in REPAIR if not n.startswith(('Greater', 'Perfect'))], goals, pool))

    def test_state_budget_limits_unwanted_lines_but_keeps_the_start(self):
        goals = {**GOALS, 'x2': ('P', 60), 'y2': ('S', 55), 'y3': ('S', 33)}
        self.assertEqual(model(REPAIR).max_bad, 6)
        small, forced = model(ALL, goals), model(ALL, goals, least_bad=4)
        self.assertLess(small.max_bad, 4)
        self.assertEqual(forced.max_bad, 4)

    def test_settling_handles_slow_loops(self):
        """Two states that pass value back and forth and leak one part in a hundred thousand."""
        leak = 1e-5
        x = [0.] * 3
        plan = [(0, leak, *cp.packed([(1 - leak, 1)], 2)), (1, 0., *cp.packed([(1., 0)], 2))]
        self.assertLess(cp.converge(plan, x, 1e-9, 1e-9), 200)
        self.assertAlmostEqual(x[0], 1, 4)


if __name__ == '__main__':
    unittest.main()
