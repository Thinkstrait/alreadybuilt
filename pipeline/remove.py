#!/usr/bin/env python3
"""Remove a project from the catalog because its owner asks for it (REMOVAL.md), and make sure that it is not added again.

    python3 pipeline/remove.py https://github.com/OWNER/REPO [...]

Merge the change into main. The workflow "Publish catalog" then sends it to all installed servers.
"""
import argparse
import json
import re
from datetime import date
from pathlib import Path

import entries

REMOVED = "removed"  # the code in rejected.jsonl. collect.py never replaces such a line


def remove(source, catalog, today=None):
    """The files that were deleted. A project that is not in the catalog is still listed, so that it is never added."""
    match = re.fullmatch(r"(?:https://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?", source.strip())
    if not match:
        raise ValueError(f"not a GitHub repository: {source}")
    key = "--".join(match.groups()).lower()
    deleted = []
    for path in (catalog / "entries" / f"{key}.yml", catalog / "waiting" / f"{key}.yml", catalog / "candidates" / f"{key}.json"):
        if path.is_file():
            path.unlink()
            deleted.append(path)
    for name in ("card-log.jsonl", "rejected.jsonl"):
        path = catalog / name
        lines = {json.loads(line)["id"]: line for line in path.read_text(encoding="utf-8").splitlines() if line} if path.is_file() else {}
        lines.pop(key, None)
        if name == "rejected.jsonl":  # no reason and no details, because the owner does not have to give any
            lines[key] = json.dumps({"id": key, "stage": REMOVED, "code": REMOVED, "decided_at": today or date.today().isoformat()})
        path.write_text("".join(lines[item] + "\n" for item in sorted(lines)), encoding="utf-8")
    return deleted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="+")
    for item in parser.parse_args().source:
        gone = remove(item, entries.ROOT / "catalog")
        print(f"{item}: " + (f"deleted {', '.join(path.relative_to(entries.ROOT).as_posix() for path in gone)}" if gone else "was not in the catalog")
              + ". It is listed and will not be added")
