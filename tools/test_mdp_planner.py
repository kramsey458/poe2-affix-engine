"""Tests for MDP strategy discovery (ilvl windows, grade dominance, family blocking, filler Omen savings) and MC budgets."""
import sqlite3
import time
import unittest
import desktop
from starts import connect
from mdp_planner import (
    discover_filler_omen_savings,
    discover_ilvl_windows,
    discover_strategies,
    simulate_policy_budget,
)
from retry_budget import _mc_quantiles_and_budget, calculate
from test_reverse_tiers import RARE

WARMONGER_BOW = 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow8Endgame'


class MdpPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)

    def test_bow_lower_grade_beats_higher_grade_for_proj_and_as(self):
        # On a Warmonger Bow (drop_level 77) at ilvl 78, +2 Projectile Skills (L36) is excluded by Perfect Exalt (50),
        # and T1 Attack Speed (L37) triggers Perfect Exalt's whole-family exception (letting low tiers back in under 'all')
        # while Greater Exalt (35) isolates L37 cleanly!
        targets = [
            {'side': 'S', 'family': 'IncreaseSocketedGemLevel', 'level': 36},
            {'side': 'S', 'family': 'IncreasedAttackSpeed', 'level': 37},
        ]
        res = discover_strategies(
            self.db, 'Bows', WARMONGER_BOW,
            78, targets, held=('LocalPhysicalDamagePercent', 'PhysicalDamage'),
            used={'P': 2, 'S': 0}, rule='all', floor=35,
            budget={'Greater Exalted Orb': 20, 'Omen of Dextral Exaltation': 20},
        )
        # 1. Lower grade dominance discovered (Greater 35 beats Perfect 50)
        dom = [d for d in res['grade_dominance'] if d['lower_floor'] == 35 and d['higher_floor'] == 50]
        self.assertTrue(dom, 'Expected Greater Exalted Orb (35) to outperform Perfect Exalted Orb (50)')
        # 2. Item-level window respects Warmonger Bow drop_level (77) and baseline_ilvl (78)
        self.assertIsInstance(res['ilvl_windows'], list)
        for w in res['ilvl_windows']:
            self.assertGreaterEqual(w['optimal_ilvl'], 77)
            self.assertEqual(w['baseline_ilvl'], 78)
            self.assertNotIn('single-step', w['summary'])
        # 3. Family blocking ranks high-weight unwanted families
        self.assertTrue(res['family_blocking'])
        self.assertGreater(res['family_blocking'][0]['top_blockers'][0]['relative_gain'], 1.0)
        # 4. Capacity manipulation clarifies currency tradeoff without claiming strict Omen dominance
        cap = res['capacity_manipulation']
        self.assertIsNotNone(cap)
        self.assertNotIn('dominates_total_omens', cap)
        self.assertTrue(cap['saves_target_omens'])
        self.assertGreater(cap['net_omen_count_delta'], 0)
        self.assertIn('not a strict dominance', cap['tradeoff_note'])
        # 5. Click-level Monte Carlo budget & quantiles computed with explicit wins/simulations precision
        self.assertIsNotNone(res['monte_carlo'])
        self.assertTrue(res['monte_carlo']['click_level'])
        self.assertIn('budget', res['monte_carlo'])
        b = res['monte_carlo']['budget']
        self.assertIn('wins', b)
        self.assertIn('simulations', b)
        self.assertGreater(b['simulations'], 0)
        self.assertGreaterEqual(b['success_prob_within_budget'], 0.0)
        self.assertLessEqual(b['success_prob_within_budget'], 1.0)

    def test_boots_ilvl_window_and_blocking(self):
        # Boots targeting 30% Movement Speed (L65) + Life (L54)
        targets = [
            {'side': 'P', 'family': 'MovementVelocity', 'level': 65},
            {'side': 'P', 'family': 'IncreasedLife', 'level': 54},
        ]
        res = discover_strategies(
            self.db, 'Boots_dex', None, 82, targets, used={'P': 0, 'S': 2},
        )
        self.assertTrue(res['family_blocking'])
        self.assertIsNotNone(res['capacity_manipulation'])
        self.assertGreater(res['capacity_manipulation']['saved_target_side_omens_per_finish'], 0)

    def test_m1_m2_drop_level_floor_baseline_ilvl_beta_flag_and_validation(self):
        # Drop-level floor: Warmonger Bow has drop_level 77, so optimal_ilvl must NEVER be < 77
        targets = [
            {'side': 'S', 'family': 'IncreaseSocketedGemLevel', 'level': 36},
            {'side': 'S', 'family': 'IncreasedAttackSpeed', 'level': 37},
        ]
        wins = discover_ilvl_windows(
            self.db, 'Bows', WARMONGER_BOW, targets, baseline_ilvl=82,
        )
        self.assertTrue(wins)
        self.assertGreaterEqual(wins[0]['optimal_ilvl'], 77)
        self.assertEqual(wins[0]['baseline_ilvl'], 82)
        self.assertEqual(wins[0]['drop_level_floor'], 77)
        self.assertIn('target hit share', wins[0]['summary'])
        self.assertNotIn('single-step', wins[0]['summary'])

        # At baseline_ilvl == drop_level (77), no lower ilvl window is possible
        self.assertEqual(
            discover_ilvl_windows(self.db, 'Bows', WARMONGER_BOW, targets, baseline_ilvl=77),
            [],
        )

        # Mixed-side wording must say "prefix × suffix hit product", never "single-step"
        mixed = discover_ilvl_windows(
            self.db, 'Bows', None,
            [
                {'side': 'P', 'family': 'LocalPhysicalDamagePercent', 'level': 46},
                {'side': 'S', 'family': 'IncreasedAttackSpeed', 'level': 37},
            ],
            baseline_ilvl=82,
        )
        self.assertTrue(mixed)
        self.assertIn('prefix × suffix hit product', mixed[0]['summary'])
        self.assertNotIn('single-step', mixed[0]['summary'])

        # M2: Body_Armours_int has CoE beta rows ONLY at L48/66/81.
        # At baseline_ilvl=50, optimal_ilvl=44 has used_beta=False while baseline ilvl=50 has used_beta=True -> flag MUST be True!
        beta_wins = discover_ilvl_windows(
            self.db, 'Body_Armours_int', None,
            [{'side': 'S', 'family': 'Intelligence', 'level': 30}],
            baseline_ilvl=50,
        )
        self.assertTrue(beta_wins)
        self.assertEqual(beta_wins[0]['baseline_ilvl'], 50)
        self.assertLess(beta_wins[0]['optimal_ilvl'], 48)
        self.assertTrue(beta_wins[0]['used_beta_sensitivity'])

        # Slot and base_id validation
        with self.assertRaises(ValueError):
            discover_ilvl_windows(self.db, 'NotARealSlot', None, targets)
        with self.assertRaises(ValueError):
            discover_ilvl_windows(self.db, 'Bows', 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow15', targets)

    def test_m3_compound_family_dead_branch_stops_immediately(self):
        # Synthetic pool with compound family Strength/Intelligence blocking target Strength.
        # used={'P': 2, 'S': 1} leaves spares_left=1 on suffixes and 1 open prefix.
        mem = sqlite3.connect(':memory:')
        self.addCleanup(mem.close)
        mem.execute(
            'CREATE TABLE game_data (slot TEXT, pool TEXT, side TEXT, family TEXT, level INT, '
            'db_raw_untrusted TEXT, name TEXT, effect TEXT, tags TEXT, source TEXT)'
        )
        mem.execute(
            'CREATE TABLE weight_audit (slot TEXT, side TEXT, family TEXT, level INT, poe2db_raw INT, coe_beta INT)'
        )
        mem.executemany(
            'INSERT INTO game_data VALUES (?,?,?,?,?,?,?,?,?,?)',
            [
                ('TestSlot', 'normal', 'S', 'Strength', 1, '100', 'of the Brute', '+10 Str', '', ''),
                ('TestSlot', 'normal', 'S', 'Strength/Intelligence', 1, '100', 'of the Savant', '+5 Str/Int', '', ''),
                ('TestSlot', 'normal', 'S', 'Life', 1, '100', 'of the Hale', '+10 Life', '', ''),
            ],
        )
        res = discover_filler_omen_savings(
            mem, 'TestSlot', None, 50,
            [{'side': 'S', 'family': 'Strength', 'level': 1}],
            used={'P': 2, 'S': 1},
        )
        self.assertIsNotNone(res)
        # Click 1: 1/3 hit (0 extra), 1/3 compound brick (0 extra — stops immediately!), 1/3 Life spare (+1 click, 1/2 hit)
        # Exact win = 1/3 + (1/3)*(1/2) = 1/2; exact expected clicks = 1 + 1/3 = 4/3 (NOT 5/3!)
        self.assertAlmostEqual(res['finish_prob_one_attempt'], 0.5, places=12)
        self.assertAlmostEqual(res['expected_target_clicks_per_attempt'], 4.0 / 3.0, places=12)
        self.assertNotIn('dominates_total_omens', res)
        self.assertTrue(res['saves_target_omens'])

    def test_m4_click_level_simulation_fast_at_tiny_prob_and_partial_budget(self):
        # Partial budget (1 orb) with 2-step click model: must spend 1 orb on click 1 rather than 0 from rounding 1.5 -> 2
        res_partial = simulate_policy_budget(
            0.25, 1.5, 'Exalted Orb', 'Omen of Dextral Exaltation',
            budget={'Exalted Orb': 1, 'Omen of Dextral Exaltation': 1},
            step_probs=[0.5, 0.5], n_sims=200, seed=7,
        )
        self.assertEqual(res_partial['budget']['wins'], 0)
        self.assertEqual(res_partial['budget']['simulations'], 200)
        self.assertAlmostEqual(res_partial['budget']['expected_spend_before_abandon']['Exalted Orb'], 1.0)

        # Tiny probability (p = 1e-6) must finish in < 0.2s and report wins/simulations
        t0 = time.perf_counter()
        res_tiny = simulate_policy_budget(
            1e-6, 1.2, 'Exalted Orb', 'Omen of Dextral Exaltation',
            budget={'Exalted Orb': 10000, 'Omen of Dextral Exaltation': 10000},
            n_sims=2000, seed=42,
        )
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.25)
        self.assertEqual(res_tiny['attempts_quantiles_method'], 'exact_geometric')
        self.assertNotIn('quantiles_per_finish', res_tiny)
        self.assertIn('quantiles_note', res_tiny)
        self.assertIn('wins', res_tiny['budget'])
        self.assertIn('simulations', res_tiny['budget'])

    def test_retry_budget_p95_and_finite_budget_mc(self):
        report = desktop.api_retry(self.db, {
            'text': RARE, 'route': 0, 'after': 4,
            'observations': {'5': {'percent': 25}}, 'rounds': 3, 'echoes': True,
        })
        self.assertIn('p95', report)
        self.assertIn('monte_carlo', report)
        mc = report['monte_carlo']
        self.assertIn('Preserved Jawbone', mc['spend_quantiles'])
        q = mc['spend_quantiles']['Preserved Jawbone']
        self.assertLessEqual(q['p50'], q['p90'])
        self.assertLessEqual(q['p90'], q['p95'])

    def test_b4_retry_budget_fast_at_low_prob_and_uncapped_or_partial_budget(self):
        # 2-step route where step 0 spends Exalted Orb (p=0.0001) and step 1 spends Preserved Jawbone (p=0.01)
        steps = [
            {
                'step': 1, 'rate': {'lo': 1e-4, 'hi': 1e-4}, 'source': 'scenario', 'well': False,
                'success': {'lo': 1e-4, 'hi': 1e-4}, 'charges': {'Exalted Orb': {'lo': 1.0, 'hi': 1.0}},
            },
            {
                'step': 2, 'rate': {'lo': 1e-2, 'hi': 1e-2}, 'source': 'scenario', 'well': False,
                'success': {'lo': 1e-2, 'hi': 1e-2}, 'charges': {'Preserved Jawbone': {'lo': 1.0, 'hi': 1.0}},
            },
        ]
        # 1. Uncapped / irrelevant currency in budget (never spent by route)
        t0 = time.perf_counter()
        mc_uncapped = _mc_quantiles_and_budget(steps, rounds=1, echoes=False, budget={'Chaos Orb': 50})
        self.assertLess(time.perf_counter() - t0, 0.25)
        self.assertEqual(mc_uncapped['attempts_quantiles_method'], 'exact_geometric')
        self.assertNotIn('spend_quantiles', mc_uncapped)
        self.assertIn('spend_quantiles_note', mc_uncapped)
        self.assertTrue(mc_uncapped['budget']['budget_unconstrained'])
        self.assertEqual(mc_uncapped['budget']['success_prob_within_budget'], 1.0)

        # 2. Partial budget: step 1 currency budgeted, step 0 currency uncapped (p_joint = 1e-6)
        t1 = time.perf_counter()
        mc_partial = _mc_quantiles_and_budget(steps, rounds=1, echoes=False, budget={'Preserved Jawbone': 10})
        self.assertLess(time.perf_counter() - t1, 0.25)
        self.assertIn('wins', mc_partial['budget'])
        self.assertIn('simulations', mc_partial['budget'])
        self.assertIn('note', mc_partial['budget'])

        # 3. Single step at p = 1e-6 with huge budget on step 0 currency
        single_step = [
            {
                'step': 1, 'rate': {'lo': 1e-6, 'hi': 1e-6}, 'source': 'scenario', 'well': False,
                'success': {'lo': 1e-6, 'hi': 1e-6}, 'charges': {'Exalted Orb': {'lo': 1.0, 'hi': 1.0}},
            },
        ]
        t2 = time.perf_counter()
        mc_huge = _mc_quantiles_and_budget(single_step, rounds=1, echoes=False, budget={'Exalted Orb': 100000})
        self.assertLess(time.perf_counter() - t2, 0.25)
        self.assertEqual(mc_huge['budget']['method'], 'exact_geometric')
        self.assertAlmostEqual(mc_huge['budget']['success_prob_within_budget'], 1.0 - (1.0 - 1e-6) ** 100000, places=6)


if __name__ == '__main__':
    unittest.main()
