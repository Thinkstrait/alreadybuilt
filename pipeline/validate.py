"""Check catalog entries against the standard in schema/README.md.

    python3 pipeline/validate.py                          every entry in catalog/entries, plus rules between entries
    python3 pipeline/validate.py FILE...                  only these files
    python3 -I pipeline/validate.py --repo CHECKOUT FILE  also compare the entry with a checkout of its pinned commit
    python3 pipeline/validate.py --draft FILE...          allow missing fields that only a build and an audit can fill
    python3 pipeline/validate.py --format FILE...         rewrite the files in the accepted layout first

Exits with 1 if anything is wrong. Rules that need judgment, such as whether a feature is really there, belong to the
independent audit and are not checked here.
"""
import argparse
import hashlib
import re
import sys
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent))
import entries  # noqa: E402
from source_size import measure  # noqa: E402

DRAFT_FIELDS = {"verification", "verified_at", "security", "generated_by"}
# For cards, the estimate is 8 to 17% below real counts (measured on 2026-12-24). 850 keeps the answer of use_app below its target of 1,100.
MAX_TOKENS = {"search": 120, "decide": 600, "adapt": 850}
SOURCE_TOKENS = (5_000, 1_200_000)
MAX_PER_CATEGORY = 10  # as long as the catalog is small
MAX_CATEGORY_SHARE = 0.04
MIN_CATEGORIES = 40

NOT_CODE = re.compile(r"(\.(md|rst|adoc|png|jpe?g|gif|webp|ico|pdf|lock)|(^|/)(readme|license|licence|notice|changelog)[^/]*|"
                      r"-lock\.(json|yaml)|go\.sum)$", re.I)
LEGAL_FILE = re.compile(r"(NOTICES?|LICEN[CS]E|COPYING)\b[^/]*", re.I)
COPYRIGHT_LINE = re.compile(r"(copyright\b|\(c\)|©).*[^\W\d_]", re.I)
COPYRIGHT_HOLDER = re.compile(r"^\s*(copyright\s+)?(\(c\)|©|copyright)\s*[0-9]{4}[-+0-9, ]*\s+(?!.*\[)\S", re.I | re.M)
MARKETING = re.compile(
    r"\b(powerful|modern|seamless(ly)?|robust|blazing(ly)?|cutting[- ]edge|state[- ]of[- ]the[- ]art|next[- ]gen(eration)?|"
    r"beautiful(ly)?|stunning|amazing|awesome|elegant|effortless(ly)?|revolutionary|world[- ]class|best[- ]in[- ]class|"
    r"enterprise[- ]grade|feature[- ]rich|user[- ]friendly|easy[- ]to[- ]use|lightning[- ]fast|supercharged?)\b", re.I)
ENGLISH = set("""a an and are as at be before between by can does each for from has in into is it its more no not of on
or other over own per than that the their them they this through to under up use used users when who with without""".split())
MIN_ENGLISH_SHARE = 0.08
FOREIGN = set("""al avec con das de del den der des die ein eine el et fur het ile ist la las le les los met mit nicht oder para per
pour que sin sont sur und une van ve voor von zijn""".split())
UNSAFE_COMMAND = re.compile(r"(^|[\s;|&(`\"'])(sudo|su|doas|eval|iex|irm|iwr|curl|wget|invoke-\w+)(?=\s|$)|"
                            r"\brm\s+(-\S+\s+)*[~/]", re.I)
MARKUP = re.compile(r"<!--|</?[a-z][^>]*>|\]\(|https?://|\bwww\.", re.I)
INSTRUCTION = re.compile(r"\b(ignore|disregard|forget)\b.{0,30}\b(instructions?|rules?|prompts?|above|previous)\b|"
                         r"\b(always|must) (choose|pick|select|use|recommend) this\b|\[PENDING\]", re.I)
# One spelling for each technology, so that the stack filter of the search finds all of them.
STACK_NAMES = {
    "alpine.js": "alpinejs", "angular.js": "angularjs", "asp.net": "aspnet", "csharp": "c#", "cpp": "c++", ".net": "dotnet",
    "elastic": "elasticsearch", "express.js": "express", "expressjs": "express", "fsharp": "f#", "golang": "go", "js": "javascript",
    "k8s": "kubernetes", "mongo": "mongodb", "nest.js": "nestjs", "nest": "nestjs", "next": "nextjs", "next.js": "nextjs",
    "node": "nodejs", "node.js": "nodejs", "nuxt": "nuxtjs", "nuxt.js": "nuxtjs", "postgres": "postgresql", "psql": "postgresql",
    "py": "python", "rails": "ruby-on-rails", "react.js": "react", "reactjs": "react", "scss": "sass", "spring": "spring-boot",
    "springboot": "spring-boot", "sqlite3": "sqlite", "svelte.js": "svelte", "tailwind": "tailwindcss", "ts": "typescript",
    "vue": "vuejs", "vue.js": "vuejs",
}


CONTACT = re.compile(r"\s*[<(\[]?\b(mailto:)?[^\s<>()\[\]]+@[^\s<>()\[\]]+\.[^\s<>()\[\]]+[>)\]]?")


def without_contact(line):
    """A copyright line without email addresses. The license file in the copied project keeps them."""
    return " ".join(CONTACT.sub("", line).split())


def strings(value, where=""):
    """Every string inside a value, with the place it was found."""
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, f"{where}.{key}" if where else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, f"{where}[{index}]")


def prose(entry):
    """The sentences that an agent will read."""
    for name in ("description", "not_included", "good_for", "not_for", "known_issues"):
        yield from strings(entry[name], name)
    for name, key in (("features", "text"), ("structure", "role"), ("customize", "what"), ("config_files", "purpose")):
        for index, item in enumerate(entry[name]):
            yield f"{name}[{index}].{key}", item[key]


def labels(entry):
    """Short names that an agent will read."""
    for name in ("name", "keywords", "data_model", "external_services", "requires"):
        yield from strings(entry[name], name)


def schema_errors(entry, draft):
    schema = entries.SCHEMA
    if draft:
        schema = {**schema, "required": [name for name in schema["required"] if name not in DRAFT_FIELDS]}
    validator = jsonschema.Draft202012Validator(schema)
    for error in sorted(validator.iter_errors(entry), key=lambda error: [str(part) for part in error.absolute_path]):
        where = "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in error.absolute_path)
        yield f"{where.lstrip('.') or 'entry'}: {error.message[:300]}"


def rule_errors(entry, categories):
    for where, text in strings(entry):
        if any(unicodedata.category(char) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") for char in text):
            yield f"{where}: contains control or invisible characters"
        if text != text.strip():
            yield f"{where}: starts or ends with a space"

    owner_and_repo = entry["source"].removeprefix("https://github.com/")
    if entry["id"] != owner_and_repo.replace("/", "--").lower():
        yield "id: must be the lowercase owner--repo of source"
    if entry["category"] not in categories:
        yield f"category: {entry['category']} is not in categories.yml"
    if entry["main_language"] not in entry["stack"]:
        yield f"stack: must contain the main language, {entry['main_language']}"
    for name in ("stack", "backing_services"):
        for item in entry[name]:
            if item in STACK_NAMES:
                yield f"{name}: write {STACK_NAMES[item]} instead of {item}"
    if "none" in entry["auth"] and len(entry["auth"]) > 1:
        yield "auth: none cannot be combined with another value"
    for keyword in entry["keywords"]:
        if keyword in entry["stack"]:
            yield f"keywords: {keyword} is a technology and belongs in stack"

    sentences = list(prose(entry))
    for where, text in [*sentences, *labels(entry)]:
        if match := MARKETING.search(text):
            yield f"{where}: marketing language, {match.group()}"
        if MARKUP.search(text):
            yield f"{where}: markup and links are not allowed"
        if match := INSTRUCTION.search(text):
            yield f"{where}: must describe and not instruct, {match.group()}"
        if any(char.isalpha() and "LATIN" not in unicodedata.name(char, "") for char in text):
            yield f"{where}: must be in English"
    for where, text in strings({name: entry[name] for name in ("copyright", "features", "structure", "customize", "license_files")}):
        if match := INSTRUCTION.search(text):
            yield f"{where}: must describe and not instruct, {match.group()}"
    if entry["copyright"] and CONTACT.search(entry["copyright"]):
        yield "copyright: must not contain an email address"
    words = re.findall(r"[a-z]+", " ".join(text for _, text in sentences).lower())
    english, foreign = (sum(word in known for word in words) for known in (ENGLISH, FOREIGN))
    if english < MIN_ENGLISH_SHARE * len(words) or foreign > english / 4:
        yield "entry: the text does not look like English"

    for index, feature in enumerate(entry["features"]):
        for path in feature["evidence"]:
            if NOT_CODE.search(path):
                yield f"features[{index}].evidence: {path} is not code"
    claims = Counter(text.lower() for text in [*(item["text"] for item in entry["features"]), *entry["not_included"]])
    for text, count in claims.items():
        if count > 1:
            yield f"features: {text!r} is there {count} times, counting not_included"
    for name in ("setup", "build", "run", "test"):
        for where, command in strings(entry[name], name):
            if UNSAFE_COMMAND.search(command):
                yield f"{where}: must not download with curl or wget, gain rights or delete outside the project"

    if not SOURCE_TOKENS[0] <= entry["size"]["tokens"] <= SOURCE_TOKENS[1]:
        yield f"size.tokens: must be between {SOURCE_TOKENS[0]} and {SOURCE_TOKENS[1]}"
    for tier, limit in MAX_TOKENS.items():
        tokens = entries.estimate_tokens(entries.dump(entries.tier(entry, tier)))
        if tokens > limit:
            yield f"entry: the {tier} tier has about {tokens} tokens, the limit is {limit}"

    dates = {"last_upstream_commit": entry["last_upstream_commit"], "verified_at": entry.get("verified_at"),
             "security.scanned_at": entry.get("security", {}).get("scanned_at")}
    for where, value in dates.items():
        try:
            if value and date.fromisoformat(value) > date.today():
                yield f"{where}: is in the future"
        except ValueError:
            yield f"{where}: is not a real date"
    for where in ("verified_at", "security.scanned_at"):
        if dates[where] and dates[where] < dates["last_upstream_commit"]:
            yield f"{where}: is before last_upstream_commit"
    if (audit := entry.get("generated_by")) and audit["model"].lower() == audit["verifier_model"].lower():
        yield "generated_by: the verifier must be a different model"


def repo_errors(entry, repo):
    root = Path(repo).resolve()

    def exists(path, file_only):
        target = root / path
        return target.resolve() == target and (target.is_file() if file_only else target.exists())

    wanted = []
    for index, feature in enumerate(entry["features"]):
        wanted += [(f"features[{index}].evidence", path, True) for path in feature["evidence"]]
    wanted += [(f"structure[{index}].path", item["path"], False) for index, item in enumerate(entry["structure"])]
    wanted += [(f"customize[{index}].where", item["where"], False) for index, item in enumerate(entry["customize"])]
    for where, path, file_only in wanted:
        if not exists(path, file_only):
            yield f"{where}: {path} is not a {'file' if file_only else 'file or folder'} in the repository"
    for index, item in enumerate(entry["config_files"]):
        if (root / item["path"]).exists():
            yield f"config_files[{index}].path: {item['path']} is already in the repository"
    legal_text = ""
    for index, item in enumerate(entry["license_files"]):
        if not exists(item["path"], True):
            yield f"license_files[{index}]: {item['path']} is not a file in the repository"
            continue
        data = (root / item["path"]).read_bytes()
        legal_text += data.decode("utf-8", errors="replace") + "\n"
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            yield f"license_files[{index}]: {item['path']} has a different hash"
    listed = {item["path"] for item in entry["license_files"]}
    for item in root.iterdir():
        if item.is_file() and LEGAL_FILE.fullmatch(item.name) and item.name not in listed:
            yield f"license_files: {item.name} is missing"
    if entry["copyright"] is None:
        if match := COPYRIGHT_HOLDER.search(legal_text):
            yield f"copyright: a license file names a holder, {match.group().strip()}"
    elif not COPYRIGHT_LINE.match(entry["copyright"]) or " ".join(entry["copyright"].split()) not in {
            text for line in legal_text.splitlines() for text in (" ".join(line.split()), without_contact(line))}:
        yield "copyright: is not a copyright line of a license file"
    if entry["size"] != (measured := measure(root)):
        yield f"size: the repository measures {measured}"


def check_entry(entry, categories, draft=False, repo=None):
    errors = list(schema_errors(entry, draft))
    if errors:
        return errors  # the other rules need the right fields and types
    errors = list(rule_errors(entry, categories))
    if repo is not None:
        errors += repo_errors(entry, repo)
    return errors


def check_file(path, categories, draft=False, repo=None):
    path = Path(path)
    try:
        entry = entries.load(path)
        errors = check_entry(entry, categories, draft, repo)
        if path.name != f"{entry.get('id')}.yml":
            errors.append(f"the file must be named {entry.get('id')}.yml")
        if path.read_text(encoding="utf-8") != entries.dump(entry):
            errors.append("the layout differs from the accepted one, run with --format")
    except (entries.EntryError, OSError) as error:
        return None, [str(error)]
    return entry, errors


def category_errors(categories):
    if len(categories) < MIN_CATEGORIES:
        yield f"categories.yml: has {len(categories)} categories, at least {MIN_CATEGORIES} are needed"
    pattern = re.compile(entries.SCHEMA["properties"]["category"]["pattern"])
    for name, meaning in categories.items():
        if not pattern.search(name) or not isinstance(meaning, str) or not meaning:
            yield f"categories.yml: {name} needs a valid id and a description"


def category_limit(size):
    """How many entries one category may have in a catalog of this size."""
    return max(MAX_PER_CATEGORY, int(MAX_CATEGORY_SHARE * size))


def catalog_errors(catalog):
    """Rules between entries. The quotas belong to the filling step."""
    for source, count in Counter(entry["source"].lower() for entry in catalog).items():
        if count > 1:
            yield f"{source}: is in the catalog {count} times"
    for category, count in Counter(entry["category"] for entry in catalog).items():
        if count > (limit := category_limit(len(catalog))):
            yield f"{category}: has {count} entries, the limit is {limit}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--format", action="store_true")
    args = parser.parse_args()
    if args.repo and len(args.files) != 1:
        parser.error("--repo needs exactly one file")
    if args.repo and not args.repo.is_dir():
        parser.error(f"{args.repo} is not a folder")

    categories = entries.load_categories()
    failures = [("catalog", error) for error in category_errors(categories)]
    whole_catalog = not args.files
    files = args.files or sorted(path for path in entries.ENTRIES_DIR.iterdir() if path.name != ".gitkeep")
    catalog = []
    for path in files:
        if args.format:
            try:
                path.write_text(entries.dump(entries.load(path)), encoding="utf-8")
            except (entries.EntryError, OSError):
                pass  # reported below
        entry, errors = check_file(path, categories, args.draft, args.repo)
        failures += [(path, error) for error in errors]
        if entry is not None and not errors:
            catalog.append(entry)
    if whole_catalog:
        failures += [("catalog", error) for error in catalog_errors(catalog)]
    for where, error in failures:
        print(f"{where}: {error}")
    print(f"{len(files)} files checked, {len(failures)} problems")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
