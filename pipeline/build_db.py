"""Build catalog.db, the read-only search database that the MCP server ships with.

    python3 pipeline/build_db.py --out catalog.db                   the whole catalog
    python3 pipeline/build_db.py --out fixed.db --fixed             the whole catalog, and the server never replaces it
    python3 pipeline/build_db.py --out test.db --draft FILE...      trial cards, for tests only. Also fixed

Refuses entries that do not pass validate.py. The texts for the agent are prepared here, so the server needs no YAML
parser.
"""
import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import entries  # noqa: E402
import guides  # noqa: E402
import validate  # noqa: E402

FORMAT = 1  # The server refuses any other number. Raise it when the tables change.
TABLES = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE stack_names (alias TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE apps (
    rowid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, stack TEXT NOT NULL, app_type TEXT NOT NULL,
    tokens INTEGER NOT NULL, search TEXT NOT NULL, decide TEXT NOT NULL, adapt TEXT NOT NULL, source TEXT NOT NULL,
    commit_hash TEXT NOT NULL, license TEXT NOT NULL, license_files TEXT NOT NULL, copyright TEXT
);
CREATE VIRTUAL TABLE apps_fts USING fts5 (
    name, category, keywords, description, features, stack, tokenize = 'porter unicode61 remove_diacritics 2'
);
"""


def commit_date():
    """When the current commit was made, in seconds. The server uses the catalog with the latest date."""
    return int(subprocess.run(["git", "-C", entries.ROOT, "log", "-1", "--format=%ct"], capture_output=True, text=True, check=True).stdout)


def build(catalog, categories, out, date=None, texts=None):
    """Write the entries to a new database. Without a date it is fixed: the server does not look for a newer one.

    not_included is left out of the index: it would match what is missing.
    texts has the guides by id. A guide goes to the end of the adapt text, so servers that are installed already return it too.
    """
    out = Path(out)
    out.unlink(missing_ok=True)
    db = sqlite3.connect(out)
    with db:
        db.executescript(TABLES)
        db.execute("INSERT INTO meta VALUES ('format', ?)", [str(FORMAT)])
        if date is not None:
            db.execute("INSERT INTO meta VALUES ('date', ?)", [str(date)])
        db.executemany("INSERT INTO stack_names VALUES (?, ?)", sorted(validate.STACK_NAMES.items()))
        for row, entry in enumerate(sorted(catalog, key=lambda entry: entry["id"]), 1):
            decide = {"id": entry["id"], **entries.tier(entry, "decide"), "license": entry["license"]}
            # The evidence proves a feature to the auditor. An agent that only decides does not need the paths.
            decide["features"] = [item["text"] for item in entry["features"]]
            if "verification" in entry:
                decide["verification"] = entry["verification"]
            adapt = entries.dump(entries.tier(entry, "adapt"))
            if guide := (texts or {}).get(entry["id"]):
                adapt += f"\nguide:\n{guide}\n"
            db.execute(f"INSERT INTO apps VALUES ({', '.join('?' * 14)})", [
                row, entry["id"], entry["name"], json.dumps(entry["stack"]), entry["app_type"], entry["size"]["tokens"],
                entries.dump(entries.tier(entry, "search")), entries.dump(decide), adapt,
                entry["source"], entry["commit"], entry["license"], json.dumps(entry["license_files"]), entry["copyright"]])
            db.execute("INSERT INTO apps_fts (rowid, name, category, keywords, description, features, stack) VALUES (?, ?, ?, ?, ?, ?, ?)", [
                row, entry["name"], f"{entry['category']} {categories[entry['category']]}", ", ".join(entry["keywords"]),
                entry["description"], ". ".join(item["text"] for item in entry["features"]), " ".join(entry["stack"])])
    db.execute("INSERT INTO apps_fts (apps_fts) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--fixed", action="store_true")
    args = parser.parse_args()
    if args.draft and not args.files:
        parser.error("--draft needs files: the real catalog has no drafts")

    categories = entries.load_categories()
    catalog, failed = [], False
    for path in args.files or sorted(entries.ENTRIES_DIR.glob("*.yml")):
        entry, errors = validate.check_file(path, categories, args.draft)
        for error in errors:
            failed = True
            print(f"{path}: {error}", file=sys.stderr)
        catalog.append(entry)
    if not failed:
        for error in validate.catalog_errors(catalog):
            failed = True
            print(f"catalog: {error}", file=sys.stderr)
    texts = {}
    if not failed and not args.files:
        try:
            texts = guides.load(catalog)
        except ValueError as error:
            failed = True
            print(f"guides: {error}", file=sys.stderr)
    if failed:
        return 1
    build(catalog, categories, args.out, None if args.fixed or args.draft else commit_date(), texts)
    print(f"{args.out}: {len(catalog)} applications")
    return 0


if __name__ == "__main__":
    sys.exit(main())
