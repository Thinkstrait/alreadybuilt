#!/usr/bin/env python3
"""How much of a delivered application was taken over from an existing project. Usage: reuse.py RESULTS_DIR [--out FILE]

For every run that fetched projects from GitHub or used AlreadyBuilt, the non-empty lines of the delivered text files are compared with
those of each project. A line counts as taken over as often as the project has it, whatever file it is in. Short lines such as
a closing bracket also match by chance, so a few percent mean nothing. The projects are only downloaded and read, never run.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from analyze import read_log

# The name of a project in the address of a clone, archive or raw file.
URL = re.compile(r"github(?:usercontent)?\.com/([\w.-]+/[\w.-]+?)(?:\.git)?(?=[/\s\"'\\)#?]|$)")
GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", **{k: v for k, v in os.environ.items() if k in ("PATH", "HOME") or k.lower().endswith("_proxy")
                                         or k in ("GIT_SSL_CAINFO", "SSL_CERT_FILE")}}
SKIP = {"node_modules", ".gems", ".bundle", ".git", "vendor", "dist", "build", "target", "__pycache__", ".venv"}
LOCKS = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock", "go.sum", "poetry.lock", "composer.lock", "Gemfile.lock"}


def lines(folder):
    """The non-empty lines of all text files. Files that a tool wrote are left out."""
    found = Counter()
    for file in Path(folder).rglob("*"):
        if (set(file.relative_to(folder).parts) & SKIP or file.name in LOCKS or file.is_symlink() or not file.is_file()
                or re.match(r"(licen[cs]e|copying|notice|attribution)", file.name, re.I) or file.stat().st_size > 1_000_000):
            continue
        data = file.read_bytes()
        if b"\0" not in data:
            found.update(x.strip() for x in data.decode(errors="replace").splitlines() if x.strip())
    return found


def fetched(events):
    """Projects that the agent cloned or copied: name to commit, or to None for the newest one."""
    projects = {}
    for event in events:
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if event.get("type") == "assistant" and isinstance(content, list) else []:
            if block.get("type") == "tool_use" and block.get("name", "").endswith("__use_app"):  # The id is owner--name.
                projects[block["input"].get("id", "").replace("--", "/", 1)] = None
            command = (block.get("input") or {}).get("command", "") if block.get("type") == "tool_use" else ""
            if re.search(r"git clone|git fetch|codeload|tarball|archive/", command):
                projects.update({name: None for name in URL.findall(command)})
                # A loop over names: for r in owner/name owner/name; do git clone https://github.com/$r
                for names in re.findall(r"for \w+ in ([^;\n]+)", command):
                    projects.update({n: None for n in names.split() if re.fullmatch(r"[\w.-]+/[\w.-]+", n)})
    return projects


def compare(run_folder, cache):
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(run_folder / "raw.tar.gz") as tar:
            tar.extractall(tmp, filter="data")
        work = Path(tmp) / "work"
        delivered = lines(work)
        projects = fetched(read_log(run_folder))
        note = work / "ATTRIBUTION.md"
        if note.exists():
            text = note.read_text(errors="replace")
            commit = re.search(r"\b[0-9a-f]{40}\b", text)
            projects.update({name: commit and commit[0] for name in URL.findall(text)[:1]})  # The exact commit.
    best = {"project": None, "taken_over": 0}
    for name, commit in projects.items():
        target = cache / f"{name.replace('/', '__')}@{commit or 'HEAD'}"
        if not target.exists():
            subprocess.run(["git", "init", "-q", target], check=True)
            subprocess.run(["git", "-C", target, "fetch", "-q", "--depth", "1", f"https://github.com/{name}", commit or "HEAD"],
                           capture_output=True, env=GIT_ENV)
            subprocess.run(["git", "-C", target, "-c", "core.symlinks=false", "checkout", "-q", "FETCH_HEAD"], capture_output=True)
        shared = sum((delivered & lines(target)).values())
        if shared > best["taken_over"]:
            best = {"project": name, "taken_over": shared}
    total = sum(delivered.values())
    return {**best, "delivered": total, "new": total - best["taken_over"], "looked_at": sorted(projects)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results")
    parser.add_argument("--cache", default=tempfile.gettempdir() + "/reuse-projects")
    parser.add_argument("--out")
    args = parser.parse_args()
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    result = {f.parent.name: compare(f.parent, cache) for f in sorted(Path(args.results).glob("*/row.json"))}
    text = json.dumps(result, indent=1) + "\n"
    Path(args.out).write_text(text) if args.out else sys.stdout.write(text)


if __name__ == "__main__":
    main()
