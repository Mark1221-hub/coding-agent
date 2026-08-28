import unittest

from agent.llm.costing import CostTracker, compute_cost


class TestCosting(unittest.TestCase):
    def test_compute_cost(self):
        usage = {
            "prompt_tokens": 1_000_000,
            "completion_tokens": 1_000_000,
            "prompt_cache_hit_tokens": 400_000,
        }
        cost = compute_cost(usage, price_input=0.27, price_output=1.10, price_cache_hit=0.07)
        expected = 0.4 * 0.07 + 0.6 * 0.27 + 1.10
        self.assertAlmostEqual(cost, expected)

    def test_no_usage_no_cost(self):
        self.assertEqual(compute_cost({}, 0.27, 1.10, 0.07), 0.0)

    def test_tracker_accumulates(self):
        tracker = CostTracker()
        tracker.add({"prompt_tokens": 1000, "completion_tokens": 500})
        tracker.add({"prompt_tokens": 2000, "completion_tokens": 1000, "prompt_cache_hit_tokens": 1000})
        summary = tracker.summary()
        self.assertEqual(summary["calls"], 2)
        self.assertEqual(summary["prompt_tokens"], 3000)
        self.assertEqual(summary["completion_tokens"], 1500)
        self.assertEqual(summary["cache_hit_tokens"], 1000)
        self.assertEqual(summary["total_tokens"], 4500)
        self.assertGreater(summary["cost_usd"], 0)


if __name__ == "__main__":
    unittest.main()

