import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evaluate  # noqa: E402

SLOTS = evaluate.plan()


class Plan(unittest.TestCase):
    def test_the_sets_have_the_sizes_of_the_specification(self):
        self.assertEqual(len({slot["id"] for slot in SLOTS}), 150)
        self.assertEqual(Counter(slot["split"] for slot in SLOTS), {"dev": 50, "test": 100})
        self.assertEqual(Counter(slot["split"] for slot in SLOTS if slot["kind"] == "unusual"), {"dev": 15, "test": 30})
        self.assertEqual(sum(slot["language"] == "Turkish" for slot in SLOTS), 20)

    def test_a_stopped_run_continues(self):
        asked = []

        def answer(system, question, *_, **__):
            asked.append(question)
            if len(asked) == 3:
                raise evaluate.llm.LimitReached("limit")
            return {"items": [{"purpose": f"p{len(asked)}", "request": "x"}] * 10}, {"m": {"input": 1}}

        with tempfile.TemporaryDirectory() as data, mock.patch.object(evaluate.llm, "ask", answer):
            with self.assertRaises(evaluate.llm.LimitReached):
                evaluate.write(data)
            evaluate.write(data)
            sizes = [len(evaluate.Store(data, split).read("requests")) for split in ("dev", "test")]
            self.assertEqual(sizes, [50, 100])
            self.assertEqual(evaluate.Store(data, "dev").read("usage"), {"write": {"m": {"input": 15}}})
        self.assertEqual(len(asked), 16)
        self.assertIn("- p1", asked[1])


class Sets(unittest.TestCase):
    def test_the_sets_stay_separate(self):
        requests = {"r1": {"kind": "ordinary"}, "r2": {"kind": "unusual"}, "c1": {"kind": "category"}}
        self.assertEqual(evaluate.in_sets(requests), {"free": ["r1", "r2"], "by category": ["c1"]})


class Metrics(unittest.TestCase):
    def test_metrics(self):
        grades = {"hit": {"a": 1, "b": 2}, "first": {"a": 3}, "missed": {"a": 2}, "right none": {"a": 1}, "wrong none": {"a": 1}}
        shown = {"hit": ["a", "b"], "first": ["a"], "missed": [], "right none": [], "wrong none": ["a"]}
        report, _ = evaluate.metrics({key: {"shown": ids, "characters": 270} for key, ids in shown.items()}, grades)
        value = {name: row["value"] for name, row in report.items()}
        self.assertEqual(value, {"recall_at_5": 0.667, "first_result": 0.333, "no_match": 0.5, "average_tokens": 100,
                                 "first_result_when_shown": 0.333, "right_decision": 0.6})
        self.assertFalse(report["recall_at_5"]["passed"])
        self.assertTrue(report["average_tokens"]["passed"])

    def test_results_without_a_grade_stop_the_calculation(self):
        with self.assertRaisesRegex(ValueError, "without a grade: b"):
            evaluate.metrics({"x": {"shown": ["b"], "characters": 1}}, {"x": {"a": 1}})

    def test_agreement_uses_only_what_both_judged(self):
        same = evaluate.agreement({"x": {"a": 0, "b": 3, "c": 1}}, {"x": {"a": 0, "b": 3}})
        self.assertEqual((same["candidates"], same["same_grade"], same["weighted_kappa"]), (2, 1.0, 1.0))
        self.assertEqual(evaluate.agreement({"x": {"a": 1}}, {"x": {"a": 2}})["same_side_of_suitable"], 0.0)


if __name__ == "__main__":
    unittest.main()
