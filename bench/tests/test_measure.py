"""Run with: python3 -m unittest discover -s bench/tests

The events are hand-written in the shape that Claude Code 2.1.358 emits. They are not real measurements.
"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
import measure  # noqa: E402

INIT = {"type": "system", "subtype": "init", "claude_code_version": "2.1.358", "model": "m", "tools": []}


def model_usage(i, o, r, w):
    return {"inputTokens": i, "outputTokens": o, "cacheReadInputTokens": r, "cacheCreationInputTokens": w}


def result(**kw):
    return {"type": "result", "is_error": False, "num_turns": 1, "total_cost_usd": 0.5,
            "terminal_reason": "completed", "usage": {"input_tokens": 1}, "modelUsage": {}, **kw}


def tool(name, **args):
    return {"type": "assistant", "message": {"usage": {"input_tokens": 999},
            "content": [{"type": "tool_use", "name": name, "input": args}]}}


def lines(*events):
    return [json.dumps(e) for e in events]


class Parse(unittest.TestCase):
    def test_sums_all_models_and_ignores_message_usage(self):
        row = measure.parse(lines(INIT, tool("Bash"), result(
            modelUsage={"a": model_usage(1, 2, 3, 4), "b": model_usage(10, 20, 30, 40)})))
        self.assertEqual((row["input"], row["output"], row["cache_read"], row["cache_write"]), (11, 22, 33, 44))
        self.assertEqual(row["total_tokens"], 110)
        self.assertEqual(row["models_used"], ["a", "b"])
        self.assertFalse(row["infra_error"])

    def test_running_totals_are_not_added_up(self):
        row = measure.parse(lines(INIT, result(modelUsage={"a": model_usage(1, 0, 0, 0)}),
                                  result(modelUsage={"a": model_usage(5, 0, 0, 0)}, total_cost_usd=0.9)))
        self.assertEqual((row["input"], row["cost_usd"], row["turns"]), (5, 0.9, 2))

    def test_crash_with_zeroed_totals_keeps_earlier_totals(self):
        row = measure.parse(lines(INIT, result(modelUsage={"a": model_usage(5, 0, 0, 0)}),
                                  result(is_error=True, total_cost_usd=0, terminal_reason="crash")))
        self.assertEqual((row["input"], row["is_error"], row["terminal_reason"]), (5, True, "crash"))

    def test_work_after_the_last_result_is_noticed(self):
        first, last = result(modelUsage={"a": model_usage(5, 0, 0, 0)}), result(modelUsage={"a": model_usage(9, 0, 0, 0)})
        self.assertTrue(measure.parse(lines(INIT, first, tool("Bash")))["cut_off"])
        self.assertFalse(measure.parse(lines(INIT, first, tool("Bash"), last))["cut_off"])
        self.assertFalse(measure.parse(lines(INIT, tool("Bash")))["cut_off"])

    def test_catalog_use(self):
        row = measure.parse(lines(INIT, tool("mcp__alreadybuilt__search_apps", query="q"),
                                  tool("mcp__alreadybuilt__use_app", id="x--y"), result()))
        self.assertEqual((row["searched"], row["used_app"], row["selected_app"]), (True, True, "x--y"))

    def test_limit_is_infrastructure_but_recovered_error_is_not(self):
        limit = {"type": "assistant", "error": "rate_limit", "message": {"content": []}}
        self.assertTrue(measure.parse(lines(INIT, limit, result(is_error=True)))["infra_error"])
        self.assertFalse(measure.parse(lines(INIT, limit, tool("Bash"), result()))["infra_error"])

    def test_no_result_and_bad_lines(self):
        row = measure.parse(lines(INIT) + ["not json", "3", ""])
        self.assertEqual((row["infra_error"], row["is_error"], row["bad_lines"]), (True, True, 2))


class Record(unittest.TestCase):
    def record(self, *events, timed_out=False):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {measure.TOKEN_VAR: "x"}), \
                mock.patch.object(measure, "execute", lambda *a: (lines(*events), 1, timed_out, 1.0)):
            return measure.run_and_record(argparse.Namespace(out=tmp), "p")

    def test_an_agent_that_dies_while_working_has_failed(self):
        row = self.record(INIT, tool("Bash"))
        self.assertEqual((row["infra_error"], row["is_error"], row["tokens_complete"]), (False, True, False))

    def test_totals_that_leave_out_later_work_are_not_complete(self):
        done = result(modelUsage={"a": model_usage(5, 0, 0, 0)})
        self.assertTrue(self.record(INIT, done)["tokens_complete"])
        self.assertFalse(self.record(INIT, done, tool("Bash"))["tokens_complete"])

    def test_an_agent_that_never_started_is_an_infrastructure_error(self):
        self.assertTrue(self.record(INIT)["infra_error"])


class Command(unittest.TestCase):
    def build(self, **kw):
        args = argparse.Namespace(**{"no_token": False, "plugin": None, "mcp_config": None, "image": "i",
                                     "model": "m", "effort": "high", "run_cap": 1.0, "no_strict": False, "tools": None, **kw})
        with mock.patch.dict("os.environ", {measure.TOKEN_VAR: "sk-secret"}):
            return measure.command(args, "n", "/w")

    def test_token_value_never_on_the_command_line(self):
        self.assertNotIn("sk-secret", " ".join(self.build()))
        self.assertIn(measure.TOKEN_VAR, self.build())
        self.assertNotIn(measure.TOKEN_VAR, self.build(no_token=True))

    def test_background_work_is_not_stopped(self):
        self.assertIn("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0", self.build())

    def test_fallback_model_is_never_set(self):
        self.assertNotIn("--fallback-model", self.build())


if __name__ == "__main__":
    unittest.main()
