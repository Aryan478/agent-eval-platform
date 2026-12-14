import unittest

from agenteval.gate import decide
from agenteval.metrics import percentile, summarize, wilson


def run(task, status, cost=0.0, latency=1.0, steps=1):
    return {"task": task, "status": status, "cost": cost, "latency": latency, "steps": steps,
            "tokens_in": 10, "tokens_out": 5, "injection_flagged": 0}


class MetricsTests(unittest.TestCase):
    def test_wilson_known_values(self):
        lo, hi = wilson(7, 10)
        self.assertAlmostEqual(lo, 0.397, places=2)
        self.assertAlmostEqual(hi, 0.892, places=2)
        self.assertEqual(wilson(0, 0), (0.0, 0.0))
        lo, hi = wilson(10, 10)
        self.assertEqual(hi, 1.0)
        self.assertLess(lo, 1.0)

    def test_percentile_nearest_rank(self):
        vals = list(range(1, 101))
        self.assertEqual(percentile(vals, 50), 50)
        self.assertEqual(percentile(vals, 95), 95)
        self.assertEqual(percentile([], 50), 0.0)

    def test_summarize(self):
        s = summarize([run("a", "PASS", 1.0), run("b", "TEST_FAIL", 3.0), run("c", "PASS", 2.0)])
        self.assertEqual((s["n"], s["solved"]), (3, 2))
        self.assertAlmostEqual(s["cost_per_solved"], 3.0)
        self.assertEqual(s["statuses"], {"PASS": 2, "TEST_FAIL": 1})

    def test_no_solved_means_no_cost_per_solved(self):
        self.assertIsNone(summarize([run("a", "TEST_FAIL", 1.0)])["cost_per_solved"])


class GateTests(unittest.TestCase):
    def sums(self, statuses, cost=1.0):
        return summarize([run(t, st, cost) for t, st in statuses.items()])

    def test_drop_blocks(self):
        base = self.sums({"a": "PASS", "b": "PASS", "c": "PASS", "d": "PASS"})
        cand = self.sums({"a": "PASS", "b": "TEST_FAIL", "c": "PASS", "d": "PASS"})
        d = decide("cand", cand, "base", base)
        self.assertFalse(d.ok)
        self.assertEqual(d.regressions, ["b"])

    def test_allowed_drop(self):
        base = self.sums({"a": "PASS", "b": "PASS", "c": "PASS", "d": "PASS"})
        cand = self.sums({"a": "PASS", "b": "TEST_FAIL", "c": "PASS", "d": "PASS"})
        self.assertTrue(decide("c", cand, "b", base, max_drop=0.25).ok)

    def test_equal_rate_passes_but_reports_swapped_tasks(self):
        base = self.sums({"a": "PASS", "b": "TEST_FAIL"})
        cand = self.sums({"a": "TEST_FAIL", "b": "PASS"})
        d = decide("c", cand, "b", base)
        self.assertTrue(d.ok)
        self.assertEqual(d.regressions, ["a"])
        self.assertEqual(d.improvements, ["b"])

    def test_cost_regression_blocks(self):
        base = self.sums({"a": "PASS", "b": "PASS"}, cost=1.0)
        cand = self.sums({"a": "PASS", "b": "PASS"}, cost=2.0)
        self.assertFalse(decide("c", cand, "b", base, max_cost_increase=0.5).ok)
        self.assertTrue(decide("c", cand, "b", base, max_cost_increase=1.5).ok)

    def test_overlapping_ci_noted(self):
        base = self.sums({"a": "PASS", "b": "PASS", "c": "PASS"})
        cand = self.sums({"a": "PASS", "b": "PASS", "c": "TEST_FAIL"})
        self.assertIn("noise", decide("c", cand, "b", base, max_drop=1.0).text())


if __name__ == "__main__":
    unittest.main()
