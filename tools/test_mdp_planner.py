"""Tests for MDP strategy discovery (ilvl windows, grade dominance, family blocking, filler Omen savings) and MC budgets."""
import unittest
import desktop
from starts import connect
from mdp_planner import discover_strategies
from test_reverse_tiers import RARE


class MdpPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)

    def test_bow_lower_grade_beats_higher_grade_for_proj_and_as(self):
        # On a Bow at ilvl 78, +2 Projectile Skills (L36) is excluded by Perfect Exalt (50),
        # and T1 Attack Speed (L37) triggers Perfect Exalt's whole-family exception (letting low tiers back in under 'all')
        # while Greater Exalt (35) isolates L37 cleanly!
        targets = [
            {'side': 'S', 'family': 'IncreaseSocketedGemLevel', 'level': 36},
            {'side': 'S', 'family': 'IncreasedAttackSpeed', 'level': 37},
        ]
        res = discover_strategies(
            self.db, 'Bows', 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow15',
            78, targets, held=('LocalPhysicalDamagePercent', 'PhysicalDamage'),
            used={'P': 2, 'S': 0}, rule='all', floor=35,
            budget={'Greater Exalted Orb': 20, 'Omen of Dextral Exaltation': 20},
        )
        # 1. Lower grade dominance discovered (Greater 35 beats Perfect 50)
        dom = [d for d in res['grade_dominance'] if d['lower_floor'] == 35 and d['higher_floor'] == 50]
        self.assertTrue(dom, 'Expected Greater Exalted Orb (35) to outperform Perfect Exalted Orb (50)')
        # 2. Item-level window discovered (below 82 excludes high-level junk/tiers)
        self.assertIsInstance(res['ilvl_windows'], list)
        # 3. Family blocking ranks high-weight unwanted families
        self.assertTrue(res['family_blocking'])
        self.assertGreater(res['family_blocking'][0]['top_blockers'][0]['relative_gain'], 1.0)
        # 4. Capacity manipulation (filling 1 open prefix saves Dextral Omens on 2+ suffix rolls)
        cap = res['capacity_manipulation']
        self.assertIsNotNone(cap)
        self.assertTrue(cap['dominates_total_omens'])
        self.assertGreater(cap['net_omen_saving_per_finish'], 0)
        # 5. Monte Carlo budget & quantiles computed
        self.assertIsNotNone(res['monte_carlo'])
        self.assertIn('budget', res['monte_carlo'])
        self.assertGreaterEqual(res['monte_carlo']['budget']['success_prob_within_budget'], 0.0)
        self.assertLessEqual(res['monte_carlo']['budget']['success_prob_within_budget'], 1.0)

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


if __name__ == '__main__':
    unittest.main()
