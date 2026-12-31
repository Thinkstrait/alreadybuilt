"""How complete each translation of an application is, counted from its translation files, so that no model has to guess it from file names.

The files are untrusted. They are only read with plain patterns, never run and never given to a parser that follows references.
"""
import json
import re
from collections import Counter

LANGUAGES = set("aa ab af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fil fj fo fr "
                "fy ga gd gl gn gsw gu gv ha haw he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kab kg ki kk kl km kmr kn ko kr ks ku kv kw ky la "
                "lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd nds ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd "
                "se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo yue za zh zu".split())
TAG = re.compile(r"([a-z]{2,3})(?:[-_](?:[A-Za-z]{4}))?(?:[-_](?:[A-Za-z]{2}|[0-9]{3}))?")
# Every pattern looks at a limited number of characters from each start, so that a strange file cannot keep it busy for long.
QUOTED = r"""(?:'((?:[^'\\\n]|\\.){0,2000})'|"((?:[^"\\\n]|\\.){0,2000})"|`((?:[^`\\]|\\.){0,2000})`)"""
CODE_TEXT = re.compile(r"""['"]?([\w.\- ]{1,200})['"]?[ \t]*(?:=>|:)[ \t]*""" + QUOTED)
YAML_TEXT = re.compile(r"^[ \t]*['\"]?([^\s:#'\"][^:\n'\"]{0,200})['\"]?:[ \t]+(\S[^\n]*)$", re.M)
PO_LINES = r'((?:"[^\n]{0,2000}"[ \t]*\n){1,50})'
PO_TEXT = re.compile(r"^msgid[ \t]+" + PO_LINES + r"(?:msgid_plural[ \t]+" + PO_LINES.replace("((", "(?:(", 1) + r")?msgstr(?:\[0\])?[ \t]+" + PO_LINES, re.M)
XLF_TEXT = re.compile(r"<source[^>]{0,200}>(.{0,2000}?)</source>\s{0,200}<target[^>]{0,200}>(.{0,2000}?)</target>", re.S)
LINE_TEXT = re.compile(r"^[ \t]*([\w.\-]{1,200})[ \t]*=[ \t]*(\S[^\n]*)$", re.M)
READERS = {"json": None, "arb": None, "yml": YAML_TEXT, "yaml": YAML_TEXT, "po": PO_TEXT, "xlf": XLF_TEXT, "xliff": XLF_TEXT, "properties": LINE_TEXT, "ini": LINE_TEXT,
           "toml": LINE_TEXT, "ftl": LINE_TEXT, **dict.fromkeys(("php", "ts", "js", "mjs", "cjs", "py"), CODE_TEXT)}
MAX_FILE = 1_000_000
MIN_TEXTS = 10  # fewer are not the texts of an interface
MAX_SETS = 6
MAX_LANGUAGES = 120
MAX_TABLE = 12_000


def language(word):
    match = TAG.fullmatch(word)
    return word.replace("_", "-") if match and match[1] in LANGUAGES else None


def place(path):
    """(folder and name of the set, language) of a translation file, or None. lang/de/shop.php and messages.de.xlf both name their language."""
    *folders, name = path.split("/")
    stem, _, ending = name.rpartition(".")
    if ending.lower() not in READERS:
        return None
    pieces = stem.split(".")
    for index in range(len(pieces) - 1, -1, -1):
        if found := language(pieces[index]):
            return "/".join([*folders, ".".join([*pieces[:index], "*", *pieces[index + 1:], ending])]), found
    for index in range(len(folders) - 1, -1, -1):
        if found := language(folders[index]):
            return "/".join([*folders[:index], "*"]), found
    return None


def leaves(data):
    waiting, found = [("", data)], []
    while waiting:
        name, value = waiting.pop()
        if isinstance(value, dict):
            waiting += [(f"{name}.{key}", item) for key, item in value.items() if not key.startswith("@")]
        elif isinstance(value, list):
            waiting += [(f"{name}.{index}", item) for index, item in enumerate(value)]
        elif isinstance(value, str):
            found.append((name, value))
    return found


def texts(path, content):
    """{name: text} of one file, without empty texts."""
    pattern, content = READERS[path.rpartition(".")[2].lower()], content[:MAX_FILE] + "\n"
    if pattern is None:
        try:
            pairs = leaves(json.loads(content))
        except (ValueError, RecursionError):
            return {}
    else:
        pairs = [(match[1], next((part for part in match.groups()[1:] if part), "")) for match in pattern.finditer(content)]
    seen, result = Counter(), {}
    for name, text in pairs:
        seen[name] += 1  # the same name can appear in several parts of a file
        if (text := text.strip().strip("\"'").replace('"\n"', "").strip()) and text not in ("|", ">", "|-", ">-", "{}", "[]"):
            result[name, seen[name]] = text
    return result


def measure(files):
    """[(set, {language: {place of a text: text}})] of all files {path: content}, the largest set first."""
    sets = {}
    for path, content in files.items():
        if found := place(path):
            pattern, tag = found
            inside = path if pattern.endswith("/*") or pattern == "*" else ""
            part = inside.split("/", pattern.count("/") + 1)[-1]
            sets.setdefault(pattern, {}).setdefault(tag, {}).update({(part, *name): text for name, text in texts(path, content).items()})
    kept = [(pattern, found) for pattern, found in sets.items() if len(found) > 1 and max(map(len, found.values())) >= MIN_TEXTS]
    return sorted(kept, key=lambda item: -max(map(len, item[1].values())))


def base(found):
    """The language that the others are translated from: English if it is there and not nearly empty, otherwise the one with the most texts."""
    most = max(found, key=lambda tag: len(found[tag]))
    english = [tag for tag in found if tag.split("-")[0] == "en" and len(found[tag]) >= len(found[most]) / 2]
    return min(english, key=len) if english else most


def table(files):
    """Text for a model, or "" if there are no translation files."""
    parts = []
    for pattern, found in measure(files)[:MAX_SETS]:
        source = base(found)
        origin = found[source]
        rows = []
        for tag in sorted(found)[:MAX_LANGUAGES]:
            if tag != source:
                there = [name for name in origin if name in found[tag]]
                own = sum(found[tag][name] != origin[name] for name in there)
                rows.append(f"{tag}: {len(there) * 100 // len(origin)}% there, {own * 100 // len(origin)}% differ from {source}")
        parts.append(f"{pattern}\n{source}: {len(origin)} texts, the others are compared with it\n" + "\n".join(rows))
    if not parts:
        return ""
    return ("Translation files, counted by a program. \"there\" means that the file has the text, \"differ\" that it is not the same as in "
            "the first language. Texts that do not differ are mostly not translated. The program does not know which languages the application offers or whether a set "
            "is used for the interface.\n\n" + "\n\n".join(parts)[:MAX_TABLE])
