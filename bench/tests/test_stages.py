"""The comparison of an application that is built in stages, with made-up numbers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "analysis"))
import stages  # noqa: E402


def runs(**arms):
    return [{"arm": arm, "rep": 1, "stage": i, "total_tokens": n, "cost_usd": n / 10} for arm, values in arms.items() for i, n in enumerate(values, 1)]


class Stages(unittest.TestCase):
    def test_sums_and_the_stage_that_pays_off(self):
        # Sums of A: 10, 20, 30, 40, 50. Sums of B: 20, 25, 28, 38, 42.
        found = stages.compare(runs(A=[10] * 5, B=[20, 5, 3, 10, 4]))[1]["ratios"]["B/A"]["total_tokens"]
        self.assertAlmostEqual(found["project"], 0.84)
        self.assertAlmostEqual(found["after_the_first"], 0.55)
        self.assertAlmostEqual(found["late"], 0.4)
        self.assertEqual(found["pays_off_from_stage"], 3)

    def test_a_short_gain_does_not_count(self):
        found = stages.compare(runs(A=[10, 10, 10], B=[5, 5, 40]))[1]["ratios"]["B/A"]["cost_usd"]
        self.assertIsNone(found["pays_off_from_stage"])
        self.assertIsNone(found["late"])

    def test_only_complete_stages_are_compared(self):
        found = stages.compare(runs(A=[10, 10], B=[20], E=[30, 1]))[1]
        self.assertEqual(found["stages"], [1])
        self.assertEqual(found["ratios"]["E/A"]["total_tokens"]["project"], 3)


if __name__ == "__main__":
    unittest.main()
