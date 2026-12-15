"""Tests for empirical observation provenance, Wilson/Beta intervals, and Plackett-Luce window weight inference."""
import unittest
from observations import (
    ACTIVE_PATCH,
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
            "windows": windows,
            "target_tokens": ["u_common"],
            "with_reroll": True,
            "n_bootstrap": 20,
            "seed": 7,
        })
        self.assertEqual(res["sample_size"], 40)
        self.assertGreater(res["weights"]["U"]["u_common"], res["weights"]["U"]["u_rare"])
        self.assertLess(res["goodness_of_fit"]["U"]["p_value"], 0.01)
        pred = res["target_prediction"]
        self.assertTrue(pred["with_reroll"])
        self.assertGreater(pred["probability"], 0.9)

    def test_window_hit_probability_exact(self):
        # 1 draw from weights {a: 1, b: 3} -> p(a) = 0.25; with reroll -> 1 - 0.75^2 = 0.4375
        p1 = window_hit_probability(["a"], {"a": 1.0, "b": 3.0}, [], {1: 1.0}, with_reroll=False)
        p2 = window_hit_probability(["a"], {"a": 1.0, "b": 3.0}, [], {1: 1.0}, with_reroll=True)
        self.assertAlmostEqual(p1["probability"], 0.25)
        self.assertAlmostEqual(p2["probability"], 0.4375)


if __name__ == "__main__":
    unittest.main()
