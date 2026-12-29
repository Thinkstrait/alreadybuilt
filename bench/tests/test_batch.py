"""The harness with a stand-in for Claude Code and a made-up task. Needs git, but no Docker, login or network."""
import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
import batch  # noqa: E402
import make_plan  # noqa: E402
import measure  # noqa: E402

SETTINGS = {"model": "m", "effort": "low", "run_cap": 1, "timeout": 20, "judges": ["j1"]}
# Asks a question first and delivers only after an answer.
FAKE_CLAUDE = """
import json, sys, pathlib
usage = 0
for line in sys.stdin:
    text = json.loads(line)["message"]["content"]
    usage += 10
    if text.startswith("Judge"):
        out = 'Here: {"fit":4,"usability":4,"maintainability":3,"economy":5}'
    elif text == "Use your best judgment and continue.":
        pathlib.Path("run.sh").write_text("#!/bin/sh\\n"); out = "done"
    else:
        out = "Which colour?"
    print(json.dumps({"type": "result", "is_error": MODE == "limit", "result": out, "num_turns": 1,
                      "modelUsage": {"m": {"inputTokens": usage}}}), flush=True)
"""


class Plan(unittest.TestCase):
    spec = {"seed": 3, "settings": SETTINGS, "labels": {"a": "close"}, "bases": {"a": {"source": "s", "commit": "c"}},
            "parts": [{"tasks": ["a", "b"], "arms": ["A", "B"], "reps": 3}, {"tasks": ["a"], "arms": ["C"], "reps": 1, "model": "m2"}]}

    def test_plan_is_repeatable_complete_and_interleaved(self):
        plan = make_plan.make(self.spec)
        self.assertEqual(plan, make_plan.make(self.spec))
        self.assertEqual(len(plan["runs"]), 13)
        self.assertEqual(len({r["run_id"] for r in plan["runs"]}), 13)
        main = [r for r in plan["runs"] if r["arm"] != "C"]
        for first, second in zip(main[::2], main[1::2]):
            self.assertEqual((first["task_id"], first["rep"]), (second["task_id"], second["rep"]))
            self.assertEqual({first["arm"], second["arm"]}, {"A", "B"})
        self.assertEqual([r["base"]["commit"] for r in plan["runs"] if r["arm"] == "C"], ["c"])


    def test_the_stages_of_an_application_follow_each_other(self):
        runs = make_plan.make({"seed": 1, "settings": SETTINGS, "parts": [
            {"tasks": ["s1", "s2", "s3"], "arms": ["A", "B"], "reps": 1, "stages": True}]})["runs"]
        self.assertEqual([(r["stage"], r["task_id"]) for r in runs], [(1, "s1"), (1, "s1"), (2, "s2"), (2, "s2"), (3, "s3"), (3, "s3")])
        by_id = {r["run_id"]: r for r in runs}
        self.assertEqual(len(by_id), 6)
        for run in runs[2:]:
            before = by_id[run["after"]]
            self.assertEqual((before["arm"], before["stage"]), (run["arm"], run["stage"] - 1))
        self.assertEqual(runs[-1]["earlier"], ["s1", "s2"])
        self.assertNotIn("after", runs[0])


class EndToEnd(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.bench, self.results = self.tmp / "bench", self.tmp / "results"
        task = self.bench / "tasks/dev/secret-task"
        task.mkdir(parents=True)
        (task / "request.md").write_text("Build it\n")
        (self.bench / "lib").mkdir()
        (self.bench / "lib/prompt.py").write_text("print('Build it please')\n")
        (self.bench / "plans").mkdir()
        batch.write(self.bench / "plans/p.json", make_plan.make(
            {"seed": 1, "settings": SETTINGS, "parts": [{"tasks": ["secret-task"], "arms": ["A"], "reps": 2}]}))
        for cmd in (["init", "-q", "--bare", self.tmp / "remote"], ["init", "-q", "-b", "results", self.results],
                    ["-C", self.results, "remote", "add", "origin", self.tmp / "remote"]):
            subprocess.run(["git", *cmd], check=True)

    def step(self, action, run="run", mode="ok", index=0):
        fake = ["env", "-C", str(self.tmp / run / "agent/work" if action == "agent" else self.tmp), sys.executable, "-c",
                FAKE_CLAUDE.replace("MODE", repr(mode))]
        argv = ["batch.py", action, "--bench", str(self.bench), "--results", str(self.results), "--plan", "p",
                "--index", str(index), "--run", str(self.tmp / run)]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), \
                mock.patch.object(measure, "command", lambda *a: fake), \
                mock.patch.dict(os.environ, {measure.TOKEN_VAR: "sk-secret"}):
            code = batch.main()
        self.assertNotIn("secret", out.getvalue())
        return code, out.getvalue().strip()

    def test_a_run_is_stored_and_not_repeated(self):
        self.assertEqual(self.step("next"), (0, "[0, 1]"))
        self.assertEqual(self.step("prepare")[0], 0)
        self.assertEqual(self.step("agent"), (0, "agent: ok"))
        run = self.tmp / "run"
        batch.write(run / "grade.json", {"tests_passed": 4, "tests_total": 5, "critical_ok": True, "success": True})
        (run / "agent/work/LICENSE").write_text("MIT")
        self.assertEqual(self.step("judge")[0], 0)
        self.assertFalse((run / "judged/app/LICENSE").exists())
        self.assertEqual(self.step("finish")[0], 0)
        row = batch.read(next(self.results.glob("results/p/*/row.json")))
        self.assertEqual((row["total_tokens"], row["result_messages"], row["success"], row["judge"], row["infra_retry"]),
                         (20, 2, True, [4.0], 0))
        self.assertEqual(self.step("next"), (0, "[1]"))
        stored = subprocess.run(["git", "-C", self.tmp / "remote", "ls-tree", "-r", "--name-only", "results"],
                                capture_output=True, text=True).stdout
        self.assertIn("raw.tar.gz", stored)

    def test_the_limit_is_not_a_result_and_pauses_the_plan(self):
        self.step("prepare")
        with mock.patch.dict(measure.__dict__, parse=lambda lines: {
                "infra_error": True, "api_error": "rate_limit", "total_tokens": 10, "is_error": True, "requests": 1, "cut_off": False}):
            self.step("agent", mode="limit")
        self.step("grade")
        self.step("finish")
        self.assertEqual(self.step("next"), (0, "[]"))
        with mock.patch.object(time, "time", lambda now=time.time(): now + 3600):
            self.assertEqual(self.step("next"), (0, "[0, 1]"))
        self.step("prepare", run="again")
        self.assertEqual(batch.read(self.tmp / "again/run.json")["infra_retry"], 1)

    def staged(self, **settings):
        for name in ("one", "two"):
            task = self.bench / f"tasks/dev/secret-{name}"
            task.mkdir()
            (task / "request.md").write_text("Build it\n")
            batch.write(task / "task.json", {"requirements": [1]})
        batch.write(self.bench / "plans/p.json", make_plan.make({
            "seed": 1, "settings": {**SETTINGS, "judges": [], "arm_text": {"A": "Only at first."}, **settings},
            "parts": [{"tasks": ["secret-one", "secret-two"], "arms": ["A"], "reps": 1, "stages": True}]}))

    def test_a_stage_starts_from_the_code_of_the_one_before(self):
        self.staged()
        self.assertEqual(self.step("next"), (0, "[0]"))
        self.step("prepare")
        self.assertIn("Only at first.", (self.tmp / "run/prompt.md").read_text())
        self.step("agent")
        work = self.tmp / "run/agent/work"
        for name in (".hidden", "vendor/assets/a.js", "vendor/bundle/gem.rb", "node_modules/x.js"):
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_text("x")
        self.assertEqual((self.step("grade")[0], self.step("finish")[0]), (0, 0))
        self.assertEqual(self.step("next"), (0, "[1]"))
        self.assertEqual(self.step("prepare", run="later", index=1)[0], 0)
        self.assertNotIn("Only at first.", (self.tmp / "later/prompt.md").read_text())
        files = {str(f.relative_to(self.tmp / "later/start")) for f in (self.tmp / "later/start").rglob("*") if f.is_file()}
        self.assertEqual(files, {"run.sh", ".hidden", "vendor/assets/a.js"})
        # The stand-in asks first. run.sh is there already, but nothing has changed, so it still gets the fixed answer.
        self.step("agent", run="later")
        self.assertEqual(batch.read(self.tmp / "later/agent/row.json")["result_messages"], 2)
        self.assertEqual((self.step("grade", run="later")[0], self.step("finish", run="later")[0]), (0, 0))
        row = batch.read(self.results / "results/p/r001/row.json")
        self.assertEqual((row["stage"], row["earlier"]), (2, {"secret-one": [0, 1, False]}))

    def test_nothing_starts_when_too_much_of_the_subscription_is_used(self):
        self.staged(max_used={"seven_day": 0.5})
        event = json.dumps({"rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": 0.5}, "five_hour": {"utilization": 0.1}}}})
        for lines, used in (([event], {"seven_day": 0.5, "five_hour": 0.1}), ([], {})):
            run = f"run{len(lines)}"
            self.step("prepare", run=run)
            with mock.patch.object(measure, "execute", lambda *a, found=lines: (found, 0, False, 1)), \
                    mock.patch.object(measure, "run_and_record") as record:
                self.step("agent", run=run)
            record.assert_not_called()
            self.step("finish", run=run)
            self.assertEqual(self.step("next"), (0, "[]"))
            self.assertIn(used, [batch.read(f)["used"] for f in self.results.glob("results/p/r000/infra-*.json")])

    def test_an_application_that_breaks_the_grader_has_failed(self):
        self.step("prepare")
        self.step("agent")
        batch.write(self.bench / "tasks/dev/secret-task/task.json", {"requirements": [1, 2, 3]})
        self.assertEqual(self.step("grade"), (0, "grade: ok"))  # The grader does not exist here, so it fails twice.
        self.assertEqual(self.step("finish")[0], 0)
        row = batch.read(next(self.results.glob("results/p/*/row.json")))
        self.assertEqual((row["success"], row["tests_total"], row["grader_failed"]), (False, 3, True))

    def test_an_error_text_stays_out_of_the_public_log(self):
        self.assertEqual(self.step("agent"), (1, "agent: failed"))
        self.assertIn("Traceback", (self.tmp / "run/log.txt").read_text())


class Product(unittest.TestCase):
    def test_the_servers_of_the_plugin_are_passed_on(self):
        servers = {"x": {"command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/s.mjs"]}}
        for inline in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                plugin = Path(tmp)
                (plugin / ".claude-plugin").mkdir()
                batch.write(plugin / ".claude-plugin/plugin.json", {"name": "p", **({"mcpServers": servers} if inline else {})})
                batch.write(plugin / ".mcp.json", {"mcpServers": servers})
                config = batch.read(batch.mcp_config(plugin, plugin / "out.json"))
                self.assertEqual(config["mcpServers"]["x"]["args"], ["/opt/plugin/s.mjs"])


class Arms(unittest.TestCase):
    def test_each_arm_gets_its_plugin_and_sentence(self):
        for arm, plugin in {"A": None, "B": "plugin", "E": "plugin-reader"}.items():
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                for name in ("plugin", "plugin-reader"):
                    (tmp / name / ".claude-plugin").mkdir(parents=True)
                    batch.write(tmp / name / ".claude-plugin/plugin.json", {"mcpServers": {}})
                task = tmp / "tasks/dev/x"
                task.mkdir(parents=True)
                (task / "request.md").write_text("Build it")
                (tmp / "lib").mkdir()
                (tmp / "lib/prompt.py").write_text("print('Build it')")
                (tmp / "plans").mkdir()
                batch.write(tmp / "plans/p.json", make_plan.make({
                    "seed": 1, "settings": {**SETTINGS, "arm_text": {"B": "Use it.", "E": "Use it."}}, "sizes": {"x": 12},
                    "parts": [{"tasks": ["x"], "arms": [arm], "reps": 1}]}))
                (tmp / "run").mkdir()
                batch.prepare(argparse.Namespace(bench=tmp, results=tmp, plan="p", index=0, run=tmp / "run"))
                self.assertEqual((tmp / "run/prompt.md").read_text(), "Build it\n" + ("\nUse it.\n" if plugin else ""))
                self.assertEqual(batch.read(tmp / "run/run.json")["size"], 12)
                with mock.patch.object(batch, "PRODUCT", tmp), mock.patch.object(measure, "run_and_record") as record:
                    batch.agent(argparse.Namespace(run=tmp / "run"))
                self.assertEqual(record.call_args[0][0].plugin, plugin and tmp / plugin)


class Copy(unittest.TestCase):
    def test_judges_do_not_see_where_the_code_came_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "a"
            (source / "node_modules").mkdir(parents=True)
            for name, text in {"LICENSE.txt": "x", "ATTRIBUTION.md": "x", "README.md": "Hi\nFrom AlreadyBuilt\n", "a.js": "1"}.items():
                (source / name).write_text(text)
            batch.copy_code(source, Path(tmp) / "b", for_judges=True)
            self.assertEqual(sorted(p.name for p in (Path(tmp) / "b").iterdir()), ["README.md", "a.js"])
            self.assertEqual((Path(tmp) / "b/README.md").read_text(), "Hi\n")


if __name__ == "__main__":
    unittest.main()
