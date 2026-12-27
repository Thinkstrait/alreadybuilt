"""Guides to the code of single applications, which use_app returns together with the card (D36 in docs/DECISIONS.md).

    python3 pipeline/guides.py                       check every guide in catalog/guides
    python3 pipeline/guides.py ID --repo FOLDER      also check one guide against the code of its pinned commit

A guide is catalog/guides/<id>.md. Its first line names the commit that it describes, so a guide never outlives an update of its entry.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copyable  # noqa: E402
import entries  # noqa: E402

GUIDES_DIR = entries.ROOT / "catalog" / "guides"
MAX_TOKENS = 2500
FIRST_LINE = re.compile(r"commit: ([0-9a-f]{40})\n\n")
# `path/to/file.go`, or `path/to/file.go:name` for something inside the file.
REFERENCE = re.compile(r"`([\w.@()\[\]$+-]+(?:/[\w.@()\[\]$+-]+)*\.\w+)(?::([A-Za-z_$][\w$.]*))?`")


def split(text):
    """(commit, guide)"""
    first = FIRST_LINE.match(text)
    if not first:
        raise ValueError("the first line must be 'commit: <40 characters>', followed by an empty line")
    return first[1], text[first.end():].strip()


def errors(text, entry, repo=None):
    try:
        commit, guide = split(text)
    except ValueError as error:
        return [str(error)]
    found = []
    if commit != entry["commit"]:
        found.append("describes another commit than the entry")
    if (tokens := entries.estimate_tokens(guide)) > MAX_TOKENS:
        found.append(f"about {tokens} tokens, the limit is {MAX_TOKENS}")
    if repo is not None:
        for path, name in dict.fromkeys(REFERENCE.findall(guide)):
            file = Path(repo, path)
            if "/" not in path and not file.is_file():
                continue  # a name such as `app.use`, not a path
            if not file.is_file() or copyable.is_agent_file(path):
                found.append(f"{path} is not in the copy")
            elif name and any(part not in file.read_text(encoding="utf-8", errors="replace") for part in name.split(".")):
                found.append(f"{path} has no {name}")
    return found


def load(catalog, folder=GUIDES_DIR):
    """{id: guide} for the entries of a catalog. Raises ValueError for a guide that is not valid."""
    by_id, guides = {entry["id"]: entry for entry in catalog}, {}
    for path in sorted(Path(folder).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        wrong = errors(text, by_id[path.stem]) if path.stem in by_id else ["there is no such entry"]
        if wrong:
            raise ValueError(f"{path.name}: {'; '.join(wrong)}")
        guides[path.stem] = split(text)[1]
    return guides


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("id", nargs="?")
    parser.add_argument("--repo", type=Path)
    args = parser.parse_args()
    if bool(args.id) != bool(args.repo):
        parser.error("an id needs --repo, and --repo an id")
    try:
        guides = load([entries.load(path) for path in sorted(entries.ENTRIES_DIR.glob("*.yml"))])
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if args.id:
        wrong = errors((GUIDES_DIR / f"{args.id}.md").read_text(encoding="utf-8"), entries.load(entries.ENTRIES_DIR / f"{args.id}.yml"), args.repo)
        for error in wrong:
            print(error, file=sys.stderr)
        if wrong:
            return 1
    print(f"{len(guides)} guides are valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
