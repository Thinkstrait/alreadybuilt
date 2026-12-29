"""The analysis on made-up runs with known answers. Needs no Docker, login or network."""
import json
import math
import random
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "analysis"))
import analyze  # noqa: E402


def run(task, arm, tokens, label="close", rep=1, **extra):
    return {"run_id": f"{task}{arm}{rep}", "task_id": task, "arm": arm, "rep": rep, "label": label, "model": "m",
            "total_tokens": tokens, "cost_usd": tokens / 1e6, "input": 1, "output": tokens // 10, "cache_read": 1,
            "cache_write": 1, "duration_s": 10, "turns": 3, "success": True, "used_app": False, "searched": arm == "B",
            "judge": [4], "timed_out": False, "is_error": False, "infra_retry": 0, "judge_tokens": 5,
            "tokens_complete": True, "price_differs": False,
            "steps": [], "first_prompt": None, **extra}


def step(prompt, *tools):
    return {"prompt": prompt, "usage": [0, 0, prompt, 0], "tools": [(t, "{}") for t in tools], "chars": 0}


SEARCH = "mcp__alreadybuilt__search_apps"


def pilot(effect, tasks=14, label="close", arms="AB", noise=0.05, seed=1):
    rng = random.Random(seed)
    rows = []
    for i in range(tasks):
        size = rng.uniform(3e5, 3e6)
        for arm in arms:
            for rep in (1, 2, 3):
                factor = effect if arm == "B" else 1
                rows.append(run(f"{label}{i}", arm, int(size * factor * math.exp(rng.gauss(0, noise))), label, rep))
    return rows


def plan(rows):
    return {"settings": {"model": "m"}, "runs": [{"run_id": r["run_id"]} for r in rows]}


class Statistics(unittest.TestCase):
    def test_signed_rank_matches_all_sign_patterns(self):
        for values in ([1, 2, 3, 4, 5, 6], [-1, 2, 3, -4, 5, 6, 7], [1, 1, -1, 2, 3, 3]):
            size = [abs(v) for v in values]
            rank = [sum(o < s for o in size) + (sum(o == s for o in size) + 1) / 2 for s in size]
            observed = sum(r for r, v in zip(rank, values) if v > 0)
            low = min(observed, sum(rank) - observed)
            sums = [sum(r for r, s in zip(rank, signs) if s) for signs in product((0, 1), repeat=len(values))]
            self.assertAlmostEqual(analyze.signed_rank(values), min(1, 2 * sum(s <= low for s in sums) / len(sums)))
        self.assertAlmostEqual(analyze.signed_rank([1, 2, 3, 4, 5, 6]), 2 / 64)
        self.assertEqual(analyze.signed_rank([0, 0]), 1)

    def test_ratio_averages_repetitions_first(self):
        rows = [run("x", "A", 100), run("x", "A", 300, rep=2), run("x", "B", 100), run("y", "A", 100), run("y", "B", 200)]
        self.assertAlmostEqual(analyze.ratio(rows, "total_tokens", "B")["ratio"], 1)  # 1/2 and 2/1

    def test_quality_is_not_certain_with_few_tasks(self):
        rows = [run(f"t{i}", arm, 10) for i in range(40) for arm in "AB"]
        self.assertEqual(analyze.quality(rows)["verdict"], "did not drop")
        self.assertEqual(analyze.quality(rows[:28])["verdict"], "inconclusive")
        for row in rows:
            row["success"] = row["arm"] == "A" or row["task_id"] in ("t0", "t1")
        self.assertEqual(analyze.quality(rows)["verdict"], "dropped")

    def test_trend_with_size(self):
        sizes = {f"t{i}": 1000 * (i + 1) for i in range(6)}
        rows = [run(t, "A", 1000) for t in sizes] + [run(t, "E", 2000 - 200 * i) for i, t in enumerate(sizes)]
        trend = analyze.size_trend(analyze.ratio(rows, "total_tokens", "E"), sizes)
        self.assertAlmostEqual(trend["rank_correlation"], -1)
        self.assertAlmostEqual(trend["p"], 2 / 720)
        self.assertGreater(trend["smaller"], trend["larger"])
        planned = {"settings": {"model": "m"}, "runs": [{"run_id": r["run_id"], "task_id": r["task_id"], "size": sizes[r["task_id"]]} for r in rows]}
        result = analyze.analyze(rows, {}, planned)
        self.assertEqual(result["by_size"]["E/A"]["total_tokens"], trend)
        self.assertIsNone(result["by_size"]["B/A"]["total_tokens"])
        self.assertIn("E", result["by_arm"])

    def test_natural_distribution(self):
        rows = [run(f"c{i}", a, 50 if a == "B" else 100) for i in range(3) for a in "AB"]
        rows += [run(f"n{i}", a, 100, "none") for i in range(3) for a in "AB"]
        pool = {**{f"c{i}": "close" for i in range(10)}, **{f"n{i}": "none" for i in range(30)}, "p": "partial"}
        result = analyze.weighted_ratio(rows, "total_tokens", pool)
        self.assertAlmostEqual(result["ratio"], 0.5 ** 0.25)
        self.assertEqual(result["labels_without_tasks"], ["partial"])


class Overhead(unittest.TestCase):
    def test_bounds(self):
        # The plugin adds 10 to each prompt. The second step only searches and adds 30, which two later steps send again.
        steps = [step(110, "Bash"), step(120, SEARCH), step(150, "Bash"), step(160)]
        self.assertEqual(analyze.overhead(steps, 10), [4 * 10 + 110 + 2 * 30] * 2)
        # Sent again means one cache write (price 8) and then reads (price 1).
        self.assertEqual(analyze.overhead(steps, 10, (0, 0, 1, 8))[0], (8 + 3) * 10 + 110 + (8 + 1) * 30)
        steps[0] = step(110, "Bash", SEARCH)
        self.assertEqual(analyze.overhead(steps, 10), [210, 210 + 100 + 2 * 10])  # The second step counts already.
        chain = [step(100, SEARCH), step(200, SEARCH), step(310, SEARCH)]
        self.assertEqual(analyze.overhead(chain, 0), [610, 610])  # Never more than the whole run.

    def test_only_steps_about_the_catalog(self):
        self.assertTrue(analyze.is_catalog_call("Skill", '{"skill": "alreadybuilt:new-app"}'))
        self.assertFalse(analyze.is_catalog_call("Skill", '{"skill": "run"}'))
        self.assertFalse(analyze.is_catalog_call("ToolSearch", '{"query": "select:WebSearch"}'))


class Verdicts(unittest.TestCase):
    def verdict(self, rows):
        return analyze.analyze(rows, {}, plan(rows))["verdict"]

    def none(self, search_prompt):
        rows = []
        for i in range(26):
            rows += [run(f"none{i}", "A", 1_000_000, "none", steps=[step(1000)], first_prompt=1000),
                     run(f"none{i}", "B", 1_000_000, "none", steps=[step(1000, SEARCH), step(search_prompt)], first_prompt=1000)]
        return rows

    def test_no_effect_is_inconclusive(self):
        self.assertEqual(self.verdict(pilot(1, noise=0.3)), "inconclusive")

    def test_gain_without_the_rest_is_limited(self):
        self.assertEqual(self.verdict(pilot(0.6)), "limited")

    def test_strong_needs_everything(self):
        rows = pilot(0.6, arms="ABD") + self.none(2000)
        self.assertEqual(self.verdict(rows), "strong")
        self.assertEqual(self.verdict(pilot(0.85, arms="ABD") + self.none(2000)), "limited")
        self.assertEqual(self.verdict(pilot(0.6) + self.none(2000)), "limited")
        self.assertEqual(self.verdict(rows + pilot(3, tasks=30, label="trap")), "limited")

    def test_harm_where_nothing_fits_is_negative(self):
        self.assertEqual(self.verdict(pilot(1, noise=0.01) + pilot(1.5, label="trap", seed=2)), "negative")

    def test_quality_comes_first(self):
        rows = pilot(0.6)
        for row in rows:
            row["success"] = row["arm"] == "A"
        self.assertEqual(self.verdict(rows), "negative")

    def test_incomplete(self):
        rows = pilot(0.6)
        self.assertEqual(analyze.analyze(rows[:-4], {}, plan(rows))["verdict"], "incomplete")

    def test_runs_without_any_tokens_do_not_stop_the_analysis(self):
        rows = pilot(0.6) + self.none(2000)
        rows[-2]["total_tokens"] = rows[0]["total_tokens"] = 0
        self.assertEqual(self.verdict(rows), "limited")

    def test_loss_is_negative(self):
        self.assertEqual(self.verdict(pilot(1.3)), "negative")

    def test_metrics_that_disagree_are_mixed(self):
        rows = pilot(0.6)
        for row in rows:
            row["cost_usd"] = 1 / row["total_tokens"]
        self.assertEqual(self.verdict(rows), "mixed")

    def test_few_tasks_prove_nothing(self):
        self.assertEqual(self.verdict(pilot(0.5, tasks=5)), "inconclusive")


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def folder(self, name, extra, events):
        (self.tmp / name).mkdir()
        (self.tmp / name / "row.json").write_text(json.dumps({**run("t", "B", 100, run_id=name), **extra}))
        (self.tmp / name / "run.jsonl").write_text("broken\n" + "\n".join(map(json.dumps, events)))
        return self.tmp

    def test_load(self):
        usage = {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 4}
        events = [
            {"type": "rate_limit_event", "written_at": "1",
             "rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": 0.3, "resetsAt": 9}}}},
            {"type": "assistant", "message": {"id": "a", "usage": usage, "content": [{"type": "text"}]}},
            {"type": "assistant", "message": {"id": "a", "usage": usage, "content": [{"type": "tool_use", "name": SEARCH, "input": {}}]}},
            {"type": "assistant", "parent_tool_use_id": "x", "message": {"id": "b", "usage": usage, "content": []}},
        ]
        self.folder("r1", {"tokens_complete": False, "total_tokens": 0, "timed_out": True}, events)
        runs, limits = analyze.load(self.folder("r2", {"output": 1}, events))
        self.assertEqual(runs[0]["total_tokens"], 74)  # Both requests, each once, with the subagent's.
        self.assertAlmostEqual(runs[0]["cost_usd"], 74e-6)
        self.assertEqual([len(s["tools"]) for s in runs[1]["steps"]], [1])
        self.assertEqual(len(limits["seven_day"]), 2)
        with mock.patch.dict(analyze.PRICES, m=(1, 1, 1, 1)):
            runs, _ = analyze.load(self.folder("r3", {"models_used": ["m"], "cost_usd": 1}, []))
        self.assertTrue(runs[2]["price_differs"])

    def test_output_of_a_killed_run_is_estimated(self):
        def log(size):
            return [{"type": "assistant", "message": {"id": "a", "usage": {"output_tokens": 1}, "content": [{"type": "text", "text": "x" * size}]}}]
        self.folder("r1", {"output": 100}, log(1000))
        runs, _ = analyze.load(self.folder("r2", {"total_tokens": 0}, log(500)))
        self.assertEqual((runs[1]["output"], runs[1]["tokens_complete"]), (50, False))

    def test_work_after_the_last_result_is_counted_from_the_log(self):
        def request(name):
            usage = {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 4}
            return {"type": "assistant", "message": {"id": name, "usage": usage, "content": []}}
        runs, _ = analyze.load(self.folder("r1", {"total_tokens": 37}, [request("a"), {"type": "result"}, request("b")]))
        self.assertEqual((runs[0]["total_tokens"], runs[0]["tokens_complete"]), (74, False))

    def test_long_prompts_of_the_reader_cost_more(self):
        def events(reported):
            return [{"type": "assistant", "parent_tool_use_id": "x", "message": {
                        "id": i, "model": "claude-haiku-5-5", "usage": {"input_tokens": n}, "content": []}} for i, n in (("a", 50_000), ("b", 200_000))] + [
                    {"type": "result", "modelUsage": {"claude-haiku-5-5": {"inputTokens": 250_000, "costUSD": reported}, "m": {}}}]
        extra = {"models_used": ["claude-haiku-5-5", "m"], "cost_usd": 1}
        self.folder("r1", extra, events(0.025))  # As if every prompt was short.
        self.folder("r2", extra, events(0.105))  # Already right.
        runs, _ = analyze.load(self.folder("r3", {**extra, "model": "claude-opus-5-6", "total_tokens": 0}, events(0)))
        for got, cost in zip(runs, (1.08, 1, 0.105)):
            self.assertAlmostEqual(got["cost_usd"], cost)

    def test_limit_use_across_a_reset(self):
        values = [("1", 1, 0.5), ("2", 1, 0.7), ("3", 1, 0.69), ("4", 2, 0.1), ("5", 2, 0.15)]
        self.assertAlmostEqual(analyze.limit_use({"five_hour": values})["five_hour"], 0.35)


if __name__ == "__main__":
    unittest.main()
