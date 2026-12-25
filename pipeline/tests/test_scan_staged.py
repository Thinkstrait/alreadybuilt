import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scan_staged

CARD, OLD, LOG = "catalog/entries/a--new.yml", "catalog/entries/a--old.yml", "catalog/rejected.jsonl"


class ScanStagedTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        scan_staged.git(self.repo, "init", "-q")
        self.write(OLD, "before\n")
        scan_staged.git(self.repo, "add", ".")
        scan_staged.git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "start")

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)
        scan_staged.git(self.repo, "add", ".")

    def staged(self):
        return scan_staged.git(self.repo, "diff", "--staged", "--name-only").split()

    def test_holds_back_only_the_files_with_a_finding(self):
        for path in (CARD, OLD, LOG):
            self.write(path, "after\n")
        self.assertEqual(scan_staged.hold_back(self.repo, [{"File": CARD}, {"File": OLD}, {"File": CARD}]), [CARD, OLD])
        self.assertEqual(self.staged(), [LOG])
        self.assertFalse((self.repo / CARD).exists())
        self.assertEqual((self.repo / OLD).read_text(), "before\n")

    def test_stops_if_the_file_belongs_to_every_application(self):
        self.write(LOG, "after\n")
        with self.assertRaises(SystemExit):
            scan_staged.hold_back(self.repo, [{"File": LOG}])

    def test_the_text_of_new_lines_in_a_list_is_removed(self):
        old = json.dumps({"id": "a--old", "detail": "old text"})
        self.write(LOG, old + "\n")
        scan_staged.git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "list")
        self.write(LOG, old + "\n" + json.dumps({"id": "b--new", "detail": "printed key", "code": "does_not_run"}) + "\n")
        scan_staged.shorten(self.repo, [LOG])
        shown = scan_staged.git(self.repo, "show", f":{LOG}").splitlines()
        self.assertEqual(shown[0], old)
        self.assertNotIn("printed key", shown[1])
        self.assertEqual(json.loads(shown[1])["code"], "does_not_run")

    def test_no_report_is_an_error(self):
        for output in ("null", ""):
            with mock.patch.object(scan_staged.subprocess, "run", return_value=mock.Mock(stdout=output)), self.assertRaises(ValueError):
                scan_staged.scan(self.repo)

    @unittest.skipUnless(os.environ.get("SANDBOX_TESTS"), "needs Docker")
    def test_the_scanner_finds_a_key_and_knows_the_harmless_line(self):
        key = "".join(("ghp", "_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8"))
        self.write(CARD, f"description: use {key} to sign in\n")
        harmless = "catalog/candidates/jydv402--memno.json"
        self.write(harmless, "\n" * 71 + '   "xauth",\n   "libgl1-mesa-dri",\n')
        self.write("catalog/candidates/a--other.json", '{"packages": [\n   "xauth",\n   "libgl1-mesa-dri"\n]}\n')
        findings = scan_staged.scan(self.repo)
        self.assertNotIn(key, json.dumps(findings))
        self.assertEqual({finding["File"] for finding in findings}, {CARD, "catalog/candidates/a--other.json"})


if __name__ == "__main__":
    unittest.main()
