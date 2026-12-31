"""Run with: python3 -m unittest discover -s pipeline/tests"""
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
import collect  # noqa: E402
import entries  # noqa: E402
import suggest  # noqa: E402
from test_collect import CANDIDATE, STATIC  # noqa: E402

SHA = "a" * 40
BOT = {"login": suggest.BOT}
DATA = {"full_name": "Example/Booking-App", "license": {"spdx_id": "MIT"}, "language": "Python", "stargazers_count": 3, "pushed_at": "2999-01-01T00:00:00Z", "size": 900,
        "description": "Appointment booking", "topics": [], "archived": False, "fork": False, "disabled": False, "is_template": False, "private": False}


class GitHub:
    """Answers like the API for one repository, and remembers what was written."""

    def __init__(self, roles=None):
        self.issues, self.events, self.comments, self.roles, self.repos = {}, {}, {}, roles or {"owner": "admin", "helper": "write"}, {}
        self.clock = 0

    def now(self):
        self.clock += 1
        return f"2999-01-01T00:{self.clock // 60:02}:{self.clock % 60:02}Z"

    def suggest(self, number, title="Example/Booking-App", labels=("suggestion",)):
        self.issues[number] = {"number": number, "title": title, "labels": set(labels), "state": "open", "user": {"login": "stranger"}, "created_at": self.now(),
                               "body": "### Link\n\nhttps://github.com/Example/Booking-App", "author_association": "NONE"}
        self.events[number], self.comments[number] = [], []

    def say(self, number, body, user=BOT):
        self.comments[number].append({"body": body, "user": user, "created_at": self.now()})

    def label(self, number, name, actor):
        self.issues[number]["labels"].add(name)
        self.events[number].append({"event": "labeled", "label": {"name": name}, "actor": {"login": actor}, "created_at": self.now()})

    def rename(self, number, title, actor):
        self.issues[number]["title"] = title
        self.events[number].append({"event": "renamed", "actor": {"login": actor}, "created_at": self.now()})

    def passed(self, number, repo="Example/Booking-App", commit=SHA):
        self.say(number, '<!-- alreadybuilt-check %s -->\nPassed' % json.dumps({"status": "passed", "repo": repo, "commit": commit}))

    def __call__(self, path, method="GET", data=None):
        path, _, query = path.partition("?")
        if not path.startswith("repos/o/r/"):
            return self.repos.get(path)
        parts = path.split("/")[3:]
        if parts[0] == "collaborators":
            return {"role_name": self.roles.get(parts[1], "read")}
        if parts == ["issues", "comments"]:
            return [item for items in self.comments.values() for item in items]
        if parts == ["issues"]:
            wanted = set(suggest.urllib.parse.parse_qs(query)["labels"][0].split(","))
            return [{**item, "labels": [{"name": name} for name in item["labels"]]} for item in self.issues.values() if wanted <= item["labels"] and (item["state"] == "open" or "state=all" in query)]
        number = int(parts[1])
        if method == "PATCH":
            if data.get("title"):
                self.rename(number, data["title"], suggest.BOT)
            self.issues[number].update({name: value for name, value in data.items() if name == "state"})
        elif parts[2:] == ["labels"]:
            if method == "PUT":
                self.issues[number]["labels"] = set(data["labels"])
            return [{"name": name} for name in self.issues[number]["labels"]]
        elif parts[2:] == ["comments"]:
            if method == "POST":
                self.say(number, data["body"])
            return self.comments[number]
        elif parts[2:] == ["events"]:
            return self.events[number]
        return {}


class SuggestTest(unittest.TestCase):
    def setUp(self):
        self.github = GitHub()
        for patch in (mock.patch.object(suggest, "api", self.github), mock.patch.dict(os.environ, GITHUB_REPOSITORY="o/r", GITHUB_RUN_ID="7")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_link(self):
        for body in ("### Link\n\nhttps://github.com/a/b", "github.com/a/b.git", "a/b", "see https://www.github.com/a/b/tree/main?x=1.", "https://github.com/a/b https://github.com/A/B"):
            self.assertEqual((suggest.requested(body) or "").lower(), "a/b", body)
        for body in (None, "", "hello", "https://github.com/a/b https://github.com/a/c", "https://gist.github.com/a/b", "https://evilgithub.com/a/b", "a/..", "https://github.com/a/..",
                     "https://github.com/a/.git", "a/b; rm -rf /", "a/$(id)"):
            self.assertIsNone(suggest.requested(body), body)

    def test_foreign_text_stays_text(self):
        text = suggest.quoted("hi `@everyone` <!-- x --> | [a](http://b) \n# new\u202e\u200b")
        self.assertEqual((text.count("`"), text[0], text[-1]), (2, "`", "`"))
        self.assertFalse(set("<>|\n\u202e\u200b") & set(text))
        self.assertEqual(suggest.quoted("```"), "none")

    def event(self, **change):
        self.github.suggest(1, "Suggest an app")
        return {"action": "opened", "issue": {**self.github.issues[1], **change}}

    def test_look(self):
        self.assertEqual(suggest.look(self.event())[0]["status"], "invalid")
        self.github.repos["repos/Example/Booking-App"] = DATA
        answer, key, found = suggest.look(self.event())
        self.assertEqual((answer["status"], key, found["stars"]), ("failed", "example--booking-app", 3))  # "failed" until the scans are done
        self.github.repos["repos/Example/Booking-App"] = {**DATA, "description": "Laravel package for bookings"}
        self.assertIn("laravel package", suggest.look(self.event())[0]["remark"])  # a guess does not refuse
        for change, code in (({"license": None}, "license_not_accepted"), ({"fork": True}, "status"), ({"language": None}, "not_an_application"), ({"size": 10**7}, "too_large")):
            self.github.repos["repos/Example/Booking-App"] = {**DATA, **change}
            answer, key, _ = suggest.look(self.event())
            self.assertEqual((answer["problem"]["code"], key), (code, None))
        self.github.repos["repos/Example/Booking-App"] = {**DATA, "private": True}
        self.assertEqual(suggest.look(self.event())[0]["status"], "invalid")
        known = entries.load(sorted(entries.ENTRIES_DIR.glob("*.yml"))[0])["source"].removeprefix("https://github.com/")
        self.github.repos["repos/Example/Booking-App"] = {**DATA, "full_name": known}
        self.assertEqual(suggest.look(self.event())[0]["status"], "known")
        self.github.repos["repos/Example/Booking-App"] = DATA
        self.github.suggest(2)  # only the title, which anybody can choose
        self.assertEqual(suggest.look(self.event())[0]["status"], "failed")
        self.github.passed(2)
        self.assertEqual(suggest.look(self.event())[0]["status"], "twice")
        for number in range(3, 9):
            self.github.suggest(number, "x")
        self.assertEqual(suggest.look(self.event())[0]["status"], "later")
        self.assertEqual(suggest.look(self.event(author_association="OWNER"))[0]["status"], "twice")

    def test_assess_and_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            state, start = collect.State(folder), {"repo": CANDIDATE["repo"], "status": "failed", "remark": None}
            state.put("k", "found", CANDIDATE)
            self.assertEqual(suggest.assess(start, state, "k")["status"], "failed")
            state.put("k", "static", STATIC)
            passed = suggest.assess(start, state, "k")
            state.put("k", "static", {**STATIC, **collect.rejected("security", "did not pass")})
            refused = suggest.assess(start, state, "k")
        self.github.suggest(1, "Suggest an app")
        suggest.post_answer(1, passed)
        issue = self.github.issues[1]
        self.assertEqual((issue["title"], issue["labels"], issue["state"]), (CANDIDATE["repo"], {"suggestion", "ready to approve"}, "open"))
        self.github.label(1, "approved", "owner")
        self.assertEqual(suggest.pick(1), [{"issue": 1, "repo": CANDIDATE["repo"], "commit": SHA}])  # what answer writes, pick can read
        self.assertEqual(issue["labels"], {"suggestion", "adding"})
        self.github.suggest(2, "Suggest an app")
        suggest.post_answer(2, refused)
        self.assertEqual((self.github.issues[2]["labels"], self.github.issues[2]["state"]), ({"suggestion", "not accepted"}, "closed"))
        self.assertNotIn("did not pass", self.github.comments[2][0]["body"].split("security check")[1])
        for status in ("invalid", "later", "failed"):
            self.assertTrue(suggest.answer_text({"status": status})[0])

    def test_only_a_maintainer_can_approve(self):
        for actor, count in (("helper", 0), ("stranger", 0), ("owner", 1)):
            self.github.suggest(1)
            self.github.passed(1)
            self.github.label(1, "approved", actor)
            self.assertEqual(len(suggest.pick()), count, actor)
            self.assertNotIn("approved", self.github.issues[1]["labels"])

    def test_approval_is_only_for_what_was_checked(self):
        def no_check(github): pass
        def forged(github): github.say(1, '<!-- alreadybuilt-check {"status": "passed", "repo": "Example/Booking-App", "commit": "%s"} -->' % SHA, {"login": "stranger"})
        def renamed(github): github.passed(1); github.rename(1, "good/app", "stranger")
        def renamed_twice(github): github.passed(1); github.rename(1, "good/app", "stranger"); github.rename(1, "Example/Booking-App", "stranger")
        def failed_later(github): github.passed(1); github.say(1, '<!-- alreadybuilt-check {"status": "failed", "repo": null, "commit": null} -->')
        for prepare in (no_check, forged, renamed, renamed_twice, failed_later):
            self.github.suggest(1)
            prepare(self.github)
            self.github.label(1, "approved", "owner")
            self.assertEqual(suggest.pick(), [], prepare.__name__)
        self.github.suggest(1)
        self.github.label(1, "approved", "owner")
        self.github.passed(1)  # approved before the check
        self.assertEqual(suggest.pick(), [])

    @mock.patch.object(suggest, "APPS_PER_DAY", 3)
    def test_daily_limit(self):
        for number in range(1, 6):
            self.github.suggest(number)
            self.github.passed(number)
            self.github.label(number, "approved", "owner")
        self.assertEqual([item["issue"] for item in suggest.pick(5)], [1, 2, 3])
        self.assertIn("limit", self.github.comments[5][-1]["body"])
        self.assertEqual(suggest.pick(), [])
        self.assertIn("approved", self.github.issues[5]["labels"])
        with mock.patch.object(suggest, "since", return_value="3000"):  # the next day
            self.assertEqual([item["issue"] for item in suggest.pick()], [4, 5])

    @mock.patch.object(suggest, "APPS_PER_DAY", 1)
    def test_second_plan_has_no_daily_limit(self):
        def approve(number, *labels):
            self.github.suggest(number, labels=("suggestion", *labels))
            self.github.passed(number)
            self.github.label(number, "approved", "owner")
        for number in (1, 2, 3):
            approve(number, suggest.SECOND)
        approve(4)
        approve(5)
        # the label alone is not enough: this run uses the first plan
        self.assertEqual([item["issue"] for item in suggest.pick(1)], [1])
        self.assertEqual([item["issue"] for item in suggest.pick(2, True)], [2, 3])
        with mock.patch.object(suggest, "since", return_value="3000"):  # the next day
            approve(6, suggest.SECOND)
            self.assertEqual([item["issue"] for item in suggest.pick(6, True)], [4, 6])
            self.assertIn("approved", self.github.issues[5]["labels"])
        approve(7, suggest.SECOND)
        self.github.issues[7]["title"] = "good/app"  # the other rules stay
        self.assertEqual(suggest.pick(7, True), [])

    @mock.patch.object(suggest, "APPS_PER_DAY", 1)
    def test_second_plan_does_not_count(self):
        for number, labels in ((1, (suggest.SECOND,)), (2, ())):
            self.github.suggest(number, labels=("suggestion", *labels))
            self.github.passed(number)
            self.github.label(number, "approved", "owner")
            self.assertEqual([item["issue"] for item in suggest.pick(number, bool(labels))], [number])

    def test_error_in_one_issue(self):
        for number in (1, 2):
            self.github.suggest(number)
            self.github.passed(number)
            self.github.label(number, "approved", "owner")
        real = suggest.approval
        with mock.patch.object(suggest, "approval", side_effect=lambda issue: real(issue) if issue["number"] == 2 else (_ for _ in ()).throw(suggest.Failed("x"))), \
                redirect_stderr(StringIO()):
            self.assertEqual([item["issue"] for item in suggest.pick()], [2])
        self.assertIn("approved", self.github.issues[1]["labels"])

    def test_prepare_and_outcome(self):
        picked = [{"issue": number, "repo": f"Example/{name}", "commit": SHA} for number, name in enumerate(("Added", "Waiting", "Refused", "Bad-Card", "Open", "Gone"), 1)]
        example = entries.load(next((entries.ROOT / "schema" / "examples").glob("*.yml")))
        with tempfile.TemporaryDirectory() as folder:
            work, catalog = Path(folder), Path(folder) / "catalog"
            state = collect.State(work)
            for item in picked[:-1]:
                self.github.repos[f"repos/{item['repo']}"] = {**DATA, "full_name": item["repo"]}
            suggest.prepare(picked, state)
            self.assertEqual(len(state.ids()), 5)
            self.assertEqual(state.get("example--added", "found")["commit"], SHA)
            state.put("example--refused", "static", {**STATIC, **collect.rejected("too_large", "9 tokens")})
            for place, key in (("entries", "example--added"), ("waiting", "example--waiting")):
                (catalog / place).mkdir(parents=True)
                (catalog / place / f"{key}.yml").write_text(entries.dump({**example, "commit": SHA}))
            (work / "cards" / "example--bad-card").mkdir(parents=True)
            (work / "cards" / "example--bad-card" / "result.json").write_text(json.dumps(collect.rejected("card_failed", "x")))
            results = suggest.outcome(picked, state, work, catalog)
        self.assertEqual([item["status"] for item in results], ["added", "waiting", "refused", "refused", "open", "refused"])
        for item in picked:
            self.github.suggest(item["issue"], item["repo"])
        suggest.report(picked, results)
        self.assertEqual([self.github.issues[number]["state"] for number in range(1, 7)], ["closed"] * 4 + ["open", "closed"])
        self.assertIn("ready to approve", self.github.issues[5]["labels"])
        suggest.report(picked[:1], [])  # the run broke before there were results
        self.assertIn("not finished", self.github.comments[1][-1]["body"])
        with mock.patch.object(suggest, "comment", side_effect=[suggest.Failed("x"), None]) as said, redirect_stdout(StringIO()):
            self.assertFalse(suggest.report(picked[:2], results))
        self.assertEqual(said.call_count, 2)


if __name__ == "__main__":
    unittest.main()
