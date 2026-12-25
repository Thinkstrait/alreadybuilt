import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
from choose_tasks import choose  # noqa: E402

LABELS = {f"{label}{i}": label for label, n in (("close", 3), ("partial", 9), ("trap", 5), ("none", 43)) for i in range(n)}


class Choose(unittest.TestCase):
    def test_missing_places_are_filled_in_order(self):
        chosen = choose(LABELS, 1, {"close": 14, "partial": 4, "trap": 7, "none": 7})
        # 13 places are free: 5 more partial tasks, then 8 none tasks.
        self.assertEqual(Counter(chosen.values()), {"close": 3, "partial": 9, "trap": 5, "none": 15})

    def test_seed_and_order_of_the_file(self):
        wanted = {"none": 5}
        self.assertEqual(choose(LABELS, 1, wanted), choose(dict(reversed(LABELS.items())), 1, wanted))
        self.assertNotEqual(choose(LABELS, 1, wanted), choose(LABELS, 2, wanted))

    def test_unknown_label(self):
        with self.assertRaises(ValueError):
            choose({"a": "closed"}, 1, {"close": 1})


if __name__ == "__main__":
    unittest.main()
