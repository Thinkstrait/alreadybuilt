"""Run with: python3 -m unittest discover -s pipeline/tests"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import build_db  # noqa: E402
import entries  # noqa: E402
import guides  # noqa: E402

COMMIT = "a" * 40
ENTRY = {"id": "one--app", "commit": COMMIT}


class Guides(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def check(self, body, commit=COMMIT, repo=None):
        return guides.errors(f"commit: {commit}\n\n{body}\n", ENTRY, repo)

    def test_a_guide_belongs_to_one_commit(self):
        self.assertEqual(self.check("Text"), [])
        self.assertIn("another commit", self.check("Text", "b" * 40)[0])
        self.assertIn("first line", guides.errors("Text", ENTRY)[0])

    def test_length(self):
        self.assertIn("limit", self.check("word " * 3000)[0])

    def test_references_exist(self):
        (self.folder / "src").mkdir()
        (self.folder / "src/a.ts").write_text("export function start() {}")
        self.assertEqual(self.check("`src/a.ts`, `src/a.ts:start` and `app.use`", repo=self.folder), [])
        self.assertEqual(self.check("`src/b.ts`", repo=self.folder), ["src/b.ts is not in the copy"])
        self.assertEqual(self.check("`src/a.ts:stop`", repo=self.folder), ["src/a.ts has no stop"])

    def test_load(self):
        (self.folder / "one--app.md").write_text(f"commit: {COMMIT}\n\nText\n")
        self.assertEqual(guides.load([ENTRY], self.folder), {"one--app": "Text"})
        with self.assertRaisesRegex(ValueError, "no such entry"):
            guides.load([], self.folder)

    def test_use_app_returns_the_guide(self):
        entry = entries.load(entries.ROOT / "schema/examples/adhocore--go-urlsh.yml")
        out = self.folder / "catalog.db"
        build_db.build([entry], entries.load_categories(), out, texts={entry["id"]: "Where things are"})
        db = sqlite3.connect(out)
        self.addCleanup(db.close)
        adapt, decide = db.execute("SELECT adapt, decide FROM apps").fetchone()
        self.assertTrue(adapt.endswith("\nguide:\nWhere things are\n"))
        self.assertNotIn("guide:", decide)


if __name__ == "__main__":
    unittest.main()
