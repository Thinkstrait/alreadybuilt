"""Run with: python3 -m unittest discover -s pipeline/tests"""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "pipeline" / "build_db.py"
EXAMPLE = ROOT / "schema" / "examples" / "adhocore--go-urlsh.yml"


class BuildDb(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "catalog.db"

    def build(self, *args):
        return subprocess.run([sys.executable, SCRIPT, "--out", self.out, *args], capture_output=True, text=True)

    def test_contents(self):
        self.assertEqual(self.build("--draft", EXAMPLE).returncode, 0)
        db = sqlite3.connect(self.out)
        self.addCleanup(db.close)
        search, decide, adapt, commit = db.execute("SELECT search, decide, adapt, commit_hash FROM apps").fetchone()
        self.assertTrue(search.startswith("id: adhocore--go-urlsh\nname: urlsh\n"))
        self.assertIn("not_included:", decide)
        self.assertIn("license: MIT", decide)
        self.assertIn("Redirect short links and count the hits", decide)
        self.assertNotIn("controller/", decide)
        self.assertIn("customize:", adapt)
        self.assertNotIn("commit", search + decide + adapt)
        self.assertEqual(len(commit), 40)

        def found(word):
            return db.execute("SELECT count(*) FROM apps_fts WHERE apps_fts MATCH ?", [word]).fetchone()[0]
        self.assertEqual(found("redirects"), 1)
        self.assertEqual(found("QR"), 0, "what is not included must not be found")

    def test_only_the_normal_catalog_has_a_date(self):
        for args, dated in (((), True), (("--fixed",), False), (("--draft", EXAMPLE), False)):
            self.assertEqual(self.build(*args).returncode, 0)
            db = sqlite3.connect(self.out)
            self.addCleanup(db.close)
            rows = db.execute("SELECT value FROM meta WHERE key = 'date'").fetchall()
            self.assertEqual([int(value) > 1_700_000_000 for value, in rows], [True] if dated else [], args)

    def test_a_draft_never_enters_the_catalog_by_accident(self):
        result = self.build(EXAMPLE)
        self.assertEqual(result.returncode, 1)
        self.assertIn("verification", result.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.build("--draft").returncode, 2)

    def test_same_input_gives_the_same_file(self):
        self.build("--draft", EXAMPLE)
        first = self.out.read_bytes()
        self.build("--draft", EXAMPLE)
        self.assertEqual(self.out.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
