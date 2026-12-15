"""Tests for empirical observation provenance, Wilson/Beta intervals, and Plackett-Luce window weight inference."""
import unittest
from observations import (
    ACTIVE_PATCH,
    HISTORICAL_RING_STUDY,
    evaluate_observation,
    historical_ring_summary,
    wilson_interval,
    beta_credible_interval,
    window_hit_probability,
)


class ObservationsTests(unittest.TestCase):
    def test_historical_ring_study_provenance_and_bounds(self):
        p = historical_ring_summary("P")
        self.assertFalse(p["calibrated_for_active_patch"])
        self.assertEqual(p["active_patch"], ACTIVE_PATCH)
        self.assertEqual(p["side_windows"], 236)
        self.assertEqual(p["ordinary_options_per_window"]["2"]["count"], 198)
        ci = p["ordinary_options_per_window"]["2"]["wilson_ci95"]
        self.assertLess(ci["lo"], 198 / 236)
        self.assertGreater(ci["hi"], 198 / 236)
        # Verify key_findings percentages match 651/1689 = 38.5% and 1038/1689 = 61.5%
        joined = " ".join(HISTORICAL_RING_STUDY["key_findings"])
        self.assertIn("38.5%", joined)
        self.assertIn("61.5%", joined)

    def test_trials_patch_compatibility_and_intervals(self):
        active = evaluate_observation({"kind": "trials", "hits": 12, "tries": 50, "patch": ACTIVE_PATCH, "slot": "Bows"})
        self.assertTrue(active["calibrated_for_active_patch"])
        self.assertEqual(active["provenance_tier"], "empirical_observation")
        self.assertAlmostEqual(active["point_estimate"], 0.24)
        self.assertLess(active["wilson_ci95"]["lo"], 0.24)
        self.assertGreater(active["wilson_ci95"]["hi"], 0.24)
        self.assertLess(active["beta_ci95"]["lo"], 0.24)
        self.assertGreater(active["beta_ci95"]["hi"], 0.24)

        old = evaluate_observation({"kind": "trials", "hits": 12, "tries": 50, "patch": "0.4.0"})
        self.assertFalse(old["calibrated_for_active_patch"])
        self.assertEqual(old["provenance_tier"], "explicit_hypothetical")
        self.assertIn("patch_warning", old)

        # M7: missing patch defaults to "unknown" -> NOT calibrated, explicit_hypothetical
        missing = evaluate_observation({"kind": "trials", "hits": 12, "tries": 50})
        self.assertEqual(missing["patch"], "unknown")
        self.assertFalse(missing["calibrated_for_active_patch"])
        self.assertEqual(missing["provenance_tier"], "explicit_hypothetical")
        self.assertIn("patch_warning", missing)

    def test_windowed_plackett_luce_inference_and_reroll(self):
        # Synthetic 3-choice Well windows where u_common is 5x more frequent than u_rare
        windows = []
        for i in range(40):
            u_choice = "u_common" if i < 34 else "u_rare"
            o_pair = ("o_life", "o_res") if i % 2 == 0 else ("o_life", "o_mana")
            windows.append({
                "blocked": [],
                "shown": [u_choice, o_pair[0], o_pair[1]],
                "pool_tags": ["U", "O", "O"],
            })
        res = evaluate_observation({
            "kind": "windows",
            "patch": ACTIVE_PATCH,
            "windows": windows,
            "target_tokens": ["u_common"],
            "with_reroll": True,
            "n_bootstrap": 20,
            "seed": 7,
        })
        self.assertTrue(res["calibrated_for_active_patch"])
        self.assertEqual(res["sample_size"], 40)
        self.assertGreater(res["weights"]["U"]["u_common"], res["weights"]["U"]["u_rare"])
        self.assertIn("uniformity_test", res)
        self.assertLess(res["uniformity_test"]["U"]["p_value"], 0.01)
        self.assertLess(res["goodness_of_fit"]["U"]["p_value"], 0.01)
        self.assertIn("uniform", res["uniformity_test"]["U"]["null_hypothesis"])
        self.assertIn("diagnostics", res)
        self.assertIn("uninformative_tokens", res)
        self.assertIn("disconnected_components", res)
        self.assertIn("extra_components", res)
        self.assertIn("bootstrap_nonconverged", res)
        pred = res["target_prediction"]
        self.assertTrue(pred["with_reroll"])
        self.assertGreater(pred["probability"], 0.9)
        self.assertIsNotNone(pred["ci95"])
        self.assertNotIn("identifiability_warning", pred)

    def test_m6_unseen_and_disconnected_tokens_suppress_degenerate_ci(self):
        # 1. Unseen / uninformative token (always blocked -> uninformative, plus eligible 0-count token)
        windows = [
            {"blocked": ["u_blocked"], "shown": ["u_a", "o1", "o2"], "pool_tags": ["U", "O", "O"]}
            for _ in range(15)
        ] + [
            {"blocked": ["u_blocked"], "shown": ["u_b", "o1", "o3"], "pool_tags": ["U", "O", "O"]}
            for _ in range(5)
        ]
        token_pools = {
            "u_a": "U", "u_b": "U", "u_blocked": "U", "u_zero": "U",
            "o1": "O", "o2": "O", "o3": "O",
        }
        res_uninf = evaluate_observation({
            "kind": "windows",
            "windows": windows,
            "token_pools": token_pools,
            "target_tokens": ["u_blocked"],
            "n_bootstrap": 20,
            "seed": 11,
        })
        self.assertIn("u_blocked", res_uninf["uninformative_tokens"]["U"])
        self.assertIsNone(res_uninf["target_prediction"]["ci95"])
        self.assertIn("identifiability_warning", res_uninf["target_prediction"])

        res_zero = evaluate_observation({
            "kind": "windows",
            "windows": windows,
            "token_pools": token_pools,
            "target_tokens": ["u_zero"],
            "n_bootstrap": 20,
            "seed": 11,
        })
        self.assertIsNone(res_zero["target_prediction"]["ci95"])
        self.assertIn("identifiability_warning", res_zero["target_prediction"])

        # 2. Disconnected graph in U: {u1, u2} never compared against {u3, u4}
        disconn_windows = [
            {"blocked": ["u3", "u4"], "shown": ["u1", "o1", "o2"], "pool_tags": ["U", "O", "O"]}
            for _ in range(10)
        ] + [
            {"blocked": ["u3", "u4"], "shown": ["u2", "o1", "o3"], "pool_tags": ["U", "O", "O"]}
            for _ in range(5)
        ] + [
            {"blocked": ["u1", "u2"], "shown": ["u3", "o1", "o2"], "pool_tags": ["U", "O", "O"]}
            for _ in range(10)
        ] + [
            {"blocked": ["u1", "u2"], "shown": ["u4", "o2", "o3"], "pool_tags": ["U", "O", "O"]}
            for _ in range(5)
        ]
        res_disconn = evaluate_observation({
            "kind": "windows",
            "windows": disconn_windows,
            "target_tokens": ["u1"],
            "n_bootstrap": 20,
            "seed": 13,
        })
        self.assertEqual(len(res_disconn["disconnected_components"]["U"]), 2)
        self.assertIsNone(res_disconn["target_prediction"]["ci95"])
        self.assertIn("identifiability_warning", res_disconn["target_prediction"])

    def test_m7_m3_ordinary_only_window_accepted_and_missing_patch_unknown(self):
        windows = [
            {"blocked": [], "shown": ["o1", "o2", "o3"], "pool_tags": ["O", "O", "O"]},
            {"blocked": [], "shown": ["u1", "o1", "o2"], "pool_tags": ["U", "O", "O"]},
            {"blocked": [], "shown": ["u2", "o2", "o3"], "pool_tags": ["U", "O", "O"]},
            {"blocked": [], "shown": ["u1", "o1", "o3"], "pool_tags": ["U", "O", "O"]},
        ]
        res = evaluate_observation({
            "kind": "windows",
            "windows": windows,
            "target_tokens": ["u1"],
            "n_bootstrap": 15,
            "seed": 5,
        })
        self.assertEqual(res["patch"], "unknown")
        self.assertFalse(res["calibrated_for_active_patch"])
        self.assertEqual(res["provenance_tier"], "explicit_hypothetical")
        self.assertAlmostEqual(res["m_dist"]["3"], 0.25)
        self.assertEqual(res["composition"]["3"]["count"], 1)
        self.assertAlmostEqual(sum(res["m_dist"].values()), 1.0)
        self.assertGreater(res["target_prediction"]["probability"], 0.0)
        self.assertLess(res["target_prediction"]["probability"], 1.0)

    def test_window_hit_probability_exact(self):
        # 1 draw from weights {a: 1, b: 3} -> p(a) = 0.25; with reroll -> 1 - 0.75^2 = 0.4375
        p1 = window_hit_probability(["a"], {"a": 1.0, "b": 3.0}, [], {1: 1.0}, with_reroll=False)
        p2 = window_hit_probability(["a"], {"a": 1.0, "b": 3.0}, [], {1: 1.0}, with_reroll=True)
        self.assertAlmostEqual(p1["probability"], 0.25)
        self.assertAlmostEqual(p2["probability"], 0.4375)


if __name__ == "__main__":
    unittest.main()
