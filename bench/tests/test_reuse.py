import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "analysis"))
import reuse  # noqa: E402


def bash(command):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": command}}]}}


class Reuse(unittest.TestCase):
    def test_projects_in_commands(self):
        events = [bash("git clone --depth 1 https://github.com/a/one.git x"), bash("for r in b/two c/three; do git clone https://github.com/$r; done"),
                  {"type": "system", "message": "text"}, bash("curl https://api.github.com/repos/d/four"), {"type": "user", "message": {"content": "git clone https://github.com/e/five"}}]
        self.assertEqual(set(reuse.fetched(events)), {"a/one", "b/two", "c/three"})

    def test_lines_taken_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, base, work = (Path(tmp) / x for x in ("run", "cache/a__one@HEAD", "work"))
            for folder in (run, base, work / "node_modules"):
                folder.mkdir(parents=True)
            (base / "app.py").write_text("one\n\ntwo\nthree\n")
            (work / "main.py").write_text("one\n  two\ntwo\nnew\n")
            (work / "LICENSE").write_text("three\n")
            (work / "node_modules/x.js").write_text("three\n")
            (run / "run.jsonl").write_text(json.dumps(bash("git clone https://github.com/a/one")))
            with tarfile.open(run / "raw.tar.gz", "w:gz") as tar:
                tar.add(work, "work")
            result = reuse.compare(run, Path(tmp) / "cache")
        self.assertEqual((result["project"], result["taken_over"], result["new"], result["delivered"]), ("a/one", 2, 2, 4))


if __name__ == "__main__":
    unittest.main()
