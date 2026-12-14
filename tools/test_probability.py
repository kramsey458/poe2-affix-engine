"""Bench tests for probability.py.

Every probability here is SYNTHETIC: invented round numbers chosen so the
expected answers can be worked out by hand. None of it is game data.
Run: python tools/test_probability.py
"""

import os
import sys
import unittest
from fractions import Fraction as F

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from probability import (  # noqa: E402
    Action, Interval, ModelError, Outcome, State, Tree, STOPPED, UNAFFORDABLE,
    UNKNOWN, evaluate, naive_repeat, table_policy, threshold_uplift, uplift)

EV = "SYNTHETIC test odds"


def O(to, p):
    return Outcome(to, p, EV)


def retry_tree(p_done, p_brick, p_stay):
    """base --craft(1 orb)--> done / bricked / base. bricked can be repaired for 2 scrap."""
    outs = [O("done", p_done), O("base", p_stay)]
    if p_brick is not None:
        outs.append(O("bricked", p_brick))
    return Tree("base", [
        State("base", 0, [Action("craft", {"orb": 1}, outs)]),
        State("bricked", 0, [Action("repair", {"scrap": 2}, [O("base", 1)])]),
        State("done", 10),
    ])


CRAFT = table_policy({"base": "craft"})
CRAFT_REPAIR = table_policy({"base": "craft", "bricked": "repair"})


class IidCase(unittest.TestCase):
    def test_matches_naive_when_attempts_really_are_iid(self):
        tree = retry_tree("1/4", None, "3/4")
        for n in range(6):
            r = evaluate(tree, {"orb": n}, CRAFT)
            self.assertEqual(r.prob_at_least(10), Interval(naive_repeat("1/4", n),
                                                           naive_repeat("1/4", n)))
            self.assertEqual(r.unknown_mass, 0)

    def test_expected_spend_stops_on_success(self):
        # 3 orbs, p=1/4: use 1 always, 2nd w.p. 3/4, 3rd w.p. 9/16.
        r = evaluate(retry_tree("1/4", None, "3/4"), {"orb": 3}, CRAFT)
        self.assertEqual(r.expected_spend()["orb"], Interval(F(37, 16), F(37, 16)))
        dist, unknown = r.spend_distribution("orb")
        self.assertEqual(dist, {1: F(1, 4), 2: F(3, 16), 3: F(9, 16)})
        self.assertEqual(unknown, 0)


class NaiveIsWrong(unittest.TestCase):
    def test_brick_ends_the_sequence(self):
        # done 1/4, brick 1/4, stay 1/2, 3 orbs, no repair.
        # exact = 1/4 * (1 + 1/2 + 1/4) = 7/16; naive says 37/64.
        r = evaluate(retry_tree("1/4", "1/4", "1/2"), {"orb": 3}, CRAFT)
        self.assertEqual(r.prob_at_least(10).lo, F(7, 16))
        self.assertTrue(r.prob_at_least(10).is_exact)
        self.assertEqual(naive_repeat("1/4", 3), F(37, 64))
        self.assertLess(r.prob_at_least(10).lo, naive_repeat("1/4", 3))
        # bricked runs stop with orbs left over
        self.assertEqual(r.terminal_distribution()[("bricked", STOPPED)], F(7, 16))

    def test_recovery_costs_a_different_material(self):
        # 2 orbs, 2 scrap. Success: 1st (1/4) + stay then 2nd (1/2*1/4)
        # + brick, repair, 2nd (1/4*1/4) = 7/16.
        r = evaluate(retry_tree("1/4", "1/4", "1/2"), {"orb": 2, "scrap": 2}, CRAFT_REPAIR)
        self.assertEqual(r.prob_at_least(10), Interval(F(7, 16), F(7, 16)))
        spend = r.expected_spend()
        self.assertEqual(spend["orb"].lo, F(7, 4))     # 1 + (1/2 + 1/4)
        # Repairs happen after a brick on try 1 (1/4) and after stay-then-brick
        # (1/2 * 1/4): the second one is paid for even though no orb is left.
        self.assertEqual(spend["scrap"].lo, 2 * (F(1, 4) + F(1, 8)))
        td = r.terminal_distribution()
        # brick, repair, brick -> no scrap left -> repair is unaffordable
        self.assertEqual(td[("bricked", UNAFFORDABLE)], F(1, 4) * F(1, 4))
        # out of orbs at base: stay,stay / brick,repair,stay / stay,brick,repair
        self.assertEqual(td[("base", UNAFFORDABLE)],
                         F(1, 2) * F(1, 2) + F(1, 4) * F(1, 2) + F(1, 2) * F(1, 4))
        self.assertEqual(td[("done", STOPPED)], F(7, 16))

    def test_without_scrap_recovery_is_unavailable(self):
        r = evaluate(retry_tree("1/4", "1/4", "1/2"), {"orb": 2}, CRAFT_REPAIR)
        self.assertEqual(r.prob_at_least(10).lo, F(3, 8))
        base = evaluate(retry_tree("1/4", "1/4", "1/2"), {"orb": 2, "scrap": 2}, CRAFT_REPAIR)
        self.assertEqual(threshold_uplift(base, r, 10), Interval(F(1, 16), F(1, 16)))


class MissingMass(unittest.TestCase):
    def setUp(self):
        # done 1/4, stay 1/2, the other 1/4 is NOT supplied.
        self.tree = Tree("base", [
            State("base", 0, [Action("craft", {"orb": 1}, [O("done", "1/4"), O("base", "1/2")])]),
            State("done", 10),
        ])

    def test_bounds_not_fabricated(self):
        r = evaluate(self.tree, {"orb": 2}, CRAFT)
        self.assertEqual(r.unknown_mass, F(3, 8))            # 1/4 + 1/2*1/4
        self.assertEqual(r.prob_at_least(10), Interval(F(3, 8), F(3, 4)))
        self.assertEqual(r.prob_at_least(10).width, r.unknown_mass)
        self.assertEqual(r.terminal_distribution()[("base", UNKNOWN)], F(3, 8))

    def test_spend_bounds(self):
        r = evaluate(self.tree, {"orb": 2}, CRAFT)
        # lo: 1 + 1/2. hi: the 1/4 that went unknown on try 1 may spend 1 more.
        self.assertEqual(r.expected_spend()["orb"], Interval(F(3, 2), F(7, 4)))
        dist, unknown = r.spend_distribution("orb")
        self.assertEqual(sum(dist.values()) + unknown, 1)

    def test_uplift_can_be_inconclusive(self):
        plan = evaluate(self.tree, {"orb": 2}, CRAFT)        # [3/8, 3/4]
        self.assertEqual(threshold_uplift(plan, "1/2", 10), Interval(F(-1, 8), F(1, 4)))
        self.assertEqual(threshold_uplift(plan, "1/4", 10).lo, F(1, 8))  # conclusively better
        self.assertEqual(uplift(Interval(F(1, 2), F(3, 4)), Interval(F(1, 4), F(3, 8))),
                         Interval(F(1, 8), F(1, 2)))


class AdaptiveStop(unittest.TestCase):
    def setUp(self):
        self.tree = Tree("raw", [
            State("raw", 0, [Action("roll", {"orb": 1}, [O("good", "1/2"), O("raw", "1/2")])]),
            State("good", 5, [Action("gamble", {"gem": 1}, [O("great", "1/2"), O("raw", "1/2")])]),
            State("great", 10),
        ])
        self.budget = {"orb": 2, "gem": 1}
        self.keep = evaluate(self.tree, self.budget, table_policy({"raw": "roll"}))
        self.push = evaluate(self.tree, self.budget,
                             table_policy({"raw": "roll", "good": "gamble"}))

    def test_stop_at_good(self):
        self.assertEqual(self.keep.prob_at_least(5).lo, F(3, 4))
        self.assertEqual(self.keep.prob_at_least(10).lo, 0)
        self.assertEqual(self.keep.expected_spend()["gem"].lo, 0)

    def test_push_on(self):
        # great: good on try 1 (1/2)*1/2 + raw,good (1/4)*1/2 = 3/8
        self.assertEqual(self.push.prob_at_least(10).lo, F(3, 8))
        # >=5 at the end: great 3/8, plus good-with-no-gem:
        # good(1/2) gamble fails(1/2) -> raw, roll -> good(1/2), gem gone = 1/8
        self.assertEqual(self.push.prob_at_least(5).lo, F(1, 2))
        self.assertEqual(self.push.terminal_distribution()[("good", UNAFFORDABLE)], F(1, 8))

    def test_which_policy_is_better_depends_on_threshold(self):
        self.assertEqual(threshold_uplift(self.push, self.keep, 10).lo, F(3, 8))
        self.assertEqual(threshold_uplift(self.push, self.keep, 5).lo, F(-1, 4))

    def test_custom_policy_sees_remaining_budget(self):
        # Gamble only while a spare orb remains to re-roll after a failed gamble.
        def cautious(state, remaining):
            if state.name == "raw":
                return "roll"
            if state.name == "good" and remaining["orb"] >= 1:
                return "gamble"
            return None
        r = evaluate(self.tree, self.budget, cautious)
        # try1 good(1/2): gamble -> great 1/4, raw 1/4 -> roll -> good 1/8 / raw 1/8
        # try1 raw(1/2): roll -> good 1/4 (orb=0, stop) / raw 1/4
        self.assertEqual(r.prob_at_least(10).lo, F(1, 4))
        self.assertEqual(r.prob_at_least(5).lo, F(1, 4) + F(1, 8) + F(1, 4))

    def test_preference_list_falls_back(self):
        tree = Tree("s", [
            State("s", 0, [Action("big", {"gem": 2}, [O("win", "1/2"), O("s", "1/2")]),
                           Action("small", {"gem": 1}, [O("win", "1/4"), O("s", "3/4")])]),
            State("win", 1),
        ])
        r = evaluate(tree, {"gem": 3}, table_policy({"s": ["big", "small"]}))
        self.assertEqual(r.prob_at_least(1).lo, F(1, 2) + F(1, 2) * F(1, 4))


class Bookkeeping(unittest.TestCase):
    def test_mass_sums_to_one_and_evidence_is_reported(self):
        r = evaluate(retry_tree("1/4", "1/4", "2/5"), {"orb": 4, "scrap": 4}, CRAFT_REPAIR)
        self.assertEqual(sum(t.p for t in r.terminals), 1)
        self.assertEqual(r.evidence, (EV,))
        self.assertTrue(r.synthetic)
        self.assertIn("SYNTHETIC", r.report(threshold=10))

    def test_zero_budget(self):
        r = evaluate(retry_tree("1/4", None, "3/4"), {}, CRAFT)
        self.assertEqual(r.prob_at_least(10).hi, 0)
        self.assertEqual(r.terminal_distribution(), {("base", UNAFFORDABLE): F(1)})

    def test_decimal_strings_are_exact(self):
        self.assertEqual(Outcome("x", "0.05", EV).p, F(1, 20))


class Validation(unittest.TestCase):
    def bad(self, fn):
        self.assertRaises(ModelError, fn)

    def test_refusals(self):
        self.bad(lambda: Outcome("x", 0.25, EV))                       # float
        self.bad(lambda: Outcome("x", "1/4", ""))                      # no evidence
        self.bad(lambda: Outcome("x", "5/4", EV))                      # > 1
        self.bad(lambda: Action("a", {"orb": 1}, [O("x", "3/4"), O("y", "1/2")]))  # sum > 1
        self.bad(lambda: Action("a", {}, [O("x", 1)]))                 # free action
        self.bad(lambda: Action("a", {"orb": 0}, [O("x", 1)]))
        self.bad(lambda: Action("a", {"orb": -1}, [O("x", 1)]))
        self.bad(lambda: Action("a", {"orb": 1}, []))
        self.bad(lambda: Tree("s", [State("s", 0, [Action("a", {"orb": 1}, [O("nowhere", 1)])])]))
        self.bad(lambda: Tree("missing", [State("s", 0)]))
        self.bad(lambda: Tree("s", [State("s", 0), State("s", 1)]))
        self.bad(lambda: State("s", 1.5))
        self.bad(lambda: naive_repeat(0.5, 2))

    def test_policy_naming_unknown_action(self):
        tree = retry_tree("1/4", None, "3/4")
        self.bad(lambda: evaluate(tree, {"orb": 1}, lambda s, rem: "nope"))
        self.bad(lambda: evaluate(tree, {"orb": 1.0}, CRAFT))


if __name__ == "__main__":
    unittest.main()
