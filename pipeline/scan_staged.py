"""Scan staged results for secrets before a workflow commits them to this public repository.

Usage: python3 pipeline/scan_staged.py REPOSITORY

A card or candidate with a finding is taken out of the commit and stays only in the artifact of the run. In the two lists of all
applications, the free text of the new lines is removed. A finding in any other file stops the commit. The log names the file, the rule and the
line, never the value.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

GITLEAKS = "zricethezav/gitleaks:v8.30.1"
KNOWN = Path(__file__).resolve().parents[1] / ".gitleaksignore"
LISTS = ("catalog/rejected.jsonl", "catalog/card-log.jsonl")
ONE_APPLICATION = re.compile(r"catalog/(candidates|entries|waiting)/[^/]+")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def scan(repo):
    """Findings in the staged changes. The same scan as in CI, which reads changes and not whole files."""
    command = ["docker", "run", "--rm", "--network", "none", "-v", f"{Path(repo).resolve()}:/repo:ro", "-v", f"{KNOWN}:/known:ro", GITLEAKS,
               "git", "/repo", "--pre-commit", "--staged", "--redact", "--no-banner", "--log-level", "error", "--exit-code", "0",
               "--gitleaks-ignore-path", "/known", "-f", "json", "-r", "-"]
    findings = json.loads(subprocess.run(command, check=True, capture_output=True, text=True, timeout=300).stdout)
    if not isinstance(findings, list):  # no report must never look like a clean result
        raise ValueError("the scanner gave no report")
    return findings


def shorten(repo, paths):
    """Remove the free text from the new lines of the lists. It can quote what an application printed, and one of them must not stop the others."""
    for path in paths:
        known = set(git(repo, "show", f"HEAD:{path}").splitlines()) if git(repo, "ls-tree", "HEAD", "--", path) else set()
        lines = (Path(repo) / path).read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines):
            if line and line not in known:
                data = json.loads(line)
                data.update({name: empty for name, empty in (("detail", "not shown, the secret scan found something"), ("objections", [])) if name in data})
                lines[number] = json.dumps(data, ensure_ascii=False)
        (Path(repo) / path).write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        git(repo, "add", "--", path)


def hold_back(repo, findings):
    """Take files with a finding out of the commit. Returns their paths, and raises if one cannot be left out."""
    paths = sorted({finding["File"] for finding in findings})
    if fixed := [path for path in paths if not ONE_APPLICATION.fullmatch(path)]:
        raise SystemExit(f"Nothing was committed, because of a finding in {', '.join(fixed)}")
    if paths:
        git(repo, "reset", "-q", "--", *paths)
        known = set(git(repo, "ls-files", "--", *paths).splitlines())
        for path in paths:
            if path in known:
                git(repo, "checkout", "-q", "--", path)
            else:
                (Path(repo) / path).unlink()
    return paths


def main():
    repo = sys.argv[1]
    findings = scan(repo)
    if lists := {finding["File"] for finding in findings} & set(LISTS):
        shorten(repo, lists)
        findings = scan(repo)
    for finding in findings:
        print(f"::warning::Possible secret, not committed: {finding['File']}:{finding['RuleID']}:{finding['StartLine']}. "
              "If it is harmless, add this to .gitleaksignore on main and continue this run with resume_run")
    print(f"{len(hold_back(repo, findings))} files held back")


if __name__ == "__main__":
    main()
