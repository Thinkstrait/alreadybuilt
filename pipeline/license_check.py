"""Verify the license from the files themselves (6.3). ScanCode reads the files, the rules here decide.

These rules are technical safeguards and not legal advice.
"""
import hashlib
import re
from pathlib import Path

from source_size import CODE
from validate import COPYRIGHT_HOLDER, COPYRIGHT_LINE, LEGAL_FILE

ACCEPTED = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC")
# Fine for a part of the project, such as a copied script. The file keeps its own notice.
PERMISSIVE_PARTS = {*ACCEPTED, "0BSD", "Unlicense", "CC0-1.0", "Zlib", "BSL-1.0", "MIT-0", "WTFPL", "X11", "PSF-2.0",
                    "Python-2.0", "BlueOak-1.0.0", "Unicode-DFS-2016", "Unicode-3.0", "bzip2-1.0.6", "PostgreSQL", "NCSA",
                    "Artistic-2.0", "HPND", "Libpng", "curl", "OpenSSL", "Ruby", "PHP-3.01", "FTL", "AFL-2.1", "AFL-3.0", "NTP", "Beerware",
                    "JSON", "MIT-Modern-Variant", "MIT-Festival", "Bitstream-Vera", "Bitstream-Charter", "W3C", "ICU", "libtiff",
                    "IJG", "TCL", "Zend-2.0", "ZPL-2.1", "BSD-1-Clause", "BSD-2-Clause-Views", "BSD-3-Clause-Clear", "BSD-4-Clause",
                    "BSD-Source-Code", "Apache-1.1", "Apache-2.0", "MulanPSL-2.0", "UPL-1.0", "Info-ZIP", "SMLNJ", "Unicode-TOU",
                    "LicenseRef-scancode-dco-1.1", "LicenseRef-scancode-facebook-patent-rights-2", "LicenseRef-scancode-google-patent-license-golang"}
# Allowed, but the user should know: weak copyleft on single files, and terms for fonts, images and texts.
NOTED = re.compile(r"^(LGPL|MPL|EPL|EUPL|CDDL|OFL|CC-BY(-SA)?-[0-9]|GFDL)")
IGNORED = re.compile(r"unknown|other-permissive|warranty-disclaimer|generic-cla|other-copyleft|public-domain|free-unknown", re.I)
MIN_SCORE = 85
# Two or three words such as "strictly confidential" are often ordinary text in a user interface.
VAGUE = re.compile(r"proprietary-license|commercial-license")
MIN_VAGUE_WORDS = 10
# A whole line that only names the British state as the holder, such as "Copyright (c) 2022 Crown Copyright (Department for Education)".
CROWN_LINE = re.compile(r"\W*(copyright\b)?[\s\d(c)©,–-]*crown copyright[\s\d(c)©,–-]*(\([^()]{1,100}\))?\W*", re.I)
RESTRICTED_FOLDER = re.compile(r"(^|/)(ee|enterprise|enterprise[-_]edition|commercial|premium|pro)/", re.I)
LEGAL_NAME = re.compile(r"(^|/)(un)?(licen[cs]es?|copying|notices?|commons[-_]clause)([._-][^/]*)?$", re.I)
COMMERCIAL_TEXT = re.compile(
    r"commons clause|(may|must|can) ?not (be )?(use|used|sell|sold|resell|redistribute)\w*[^.\n]{0,60}(commercial|resale)|"
    r"(non-?commercial|personal|educational) (use|purposes?) only|commercial (use|license) (is )?(prohibited|required|requires)|"
    r"requires? a commercial license|(must|need to|have to) (buy|purchase|obtain|acquire) a[^.\n]{0,20} licen[cs]e|"
    r"free for (personal|non-?commercial|private|educational)|valid (subscription|commercial agreement|enterprise)|not for (commercial|production) use", re.I)


def leaves(expression):
    """License ids in an SPDX expression, without operators and exceptions."""
    expression = re.sub(r"\bWITH\s+[\w.+-]+", " ", expression or "")
    return [word for word in re.findall(r"[\w.+-]+", expression) if word not in ("AND", "OR")]


def allows(expression, accepts):
    """True if the expression can be satisfied with accepted licenses only. OR is a choice, AND is not."""
    tokens = re.findall(r"\(|\)|[\w.+-]+", re.sub(r"\bWITH\s+[\w.+-]+", " ", expression or ""))
    position = 0

    def choice():
        nonlocal position
        result = both()
        while position < len(tokens) and tokens[position] == "OR":
            position += 1
            result = both() or result
        return result

    def both():
        nonlocal position
        result = single()
        while position < len(tokens) and tokens[position] == "AND":
            position += 1
            result = single() and result
        return result

    def single():
        nonlocal position
        token = tokens[position]
        position += 1
        if token == "(":
            result = choice()
            position += 1
            return result
        return accepts(token)

    return bool(tokens) and choice()


def _harmless(name):
    """Only licenses that we know. An unknown one could be strong copyleft or forbid commercial use."""
    return name in PERMISSIVE_PARTS or bool(NOTED.search(name)) or bool(IGNORED.search(name))


def without_crown_copyright(root, item, path):
    """ScanCode reads the two words "Crown Copyright" as a proprietary license, also in a plain MIT license. Drop that match only."""
    def misread(match):
        if not VAGUE.search(match.get("license_expression_spdx") or "") or match.get("matched_length", 99) > 2 or match.get("start_line") != match.get("end_line"):
            return False
        lines = Path(root, path).read_text(encoding="utf-8", errors="replace").split("\n")
        line = lines[match["start_line"] - 1]
        return len(line) <= 200 and bool(CROWN_LINE.fullmatch(line))

    detections = item.get("license_detections") or []
    kept = [[match for match in detection["matches"] if not misread(match)] for detection in detections]
    if sum(map(len, kept)) == sum(len(detection["matches"]) for detection in detections):
        return item
    names = list(dict.fromkeys(match["license_expression_spdx"] for matches in kept for match in matches if match["license_expression_spdx"]))
    return {**item, "license_detections": [{"matches": matches} for matches in kept if matches],
            "detected_license_expression_spdx": " AND ".join(f"({name})" if " " in name else name for name in names) or None}


def is_legal(path):
    return bool(LEGAL_NAME.search(path)) and path.rsplit(".", 1)[-1].lower() not in CODE


def legal_files(root):
    """License and NOTICE files in the main folder, main license first."""
    def order(path):
        name = path.name.lower()
        return not name.startswith(("licen", "copying")), len(name), name

    return sorted((path for path in Path(root).iterdir()
                   if path.is_file() and not path.is_symlink() and LEGAL_FILE.fullmatch(path.name)), key=order)


def copyright_line(texts):
    """The line that names the holder. It must be copied exactly, because the attribution is made from it."""
    for text in texts:
        for line in text.splitlines():
            if COPYRIGHT_HOLDER.match(line):
                return " ".join(line.split())[:300]
    for text in texts:
        for line in text.splitlines()[:15]:
            line = " ".join(line.split())
            if COPYRIGHT_LINE.match(line) and len(line) <= 120 and "[" not in line and "<" not in line and "notice" not in line.lower():
                return line
    return None


def check(root, scan, reported):
    """scan: ScanCode's output for root. reported: the license according to GitHub.

    Returns (problem, facts). problem is None or (code, detail).
    """
    files = legal_files(root)
    if not files:
        return ("license_missing", "no license file in the main folder"), {}
    texts = [path.read_text(encoding="utf-8", errors="replace") for path in files]
    detected = {item["path"].split("/", 1)[-1]: item for item in scan["files"] if item["type"] == "file"}
    detected = {path: without_crown_copyright(root, item, path) if is_legal(path) else item for path, item in detected.items()}

    # Several license files usually mean a choice (LICENSE-MIT, LICENSE-APACHE) or an addition (NOTICE).
    chosen = []
    for path in files:
        found = detected.get(path.name, {}).get("detected_license_expression_spdx")
        if path.name.lower().startswith("notice"):
            continue
        names = {name for name in leaves(found) if not IGNORED.search(name)}
        if not names:
            return ("license_mismatch", f"{path.name} is not a license that the scanner knows"), {}
        if not allows(found, lambda name: name in PERMISSIVE_PARTS or bool(IGNORED.search(name)) or bool(NOTED.match(name) and "CC-BY" in name)):
            return ("license_mismatch", f"{path.name} is {found[:120]}"), {}
        chosen += [name for name in leaves(found) if name in ACCEPTED and name not in chosen]
    if reported not in chosen:
        return ("license_mismatch", f"GitHub reports {reported}, the files contain {', '.join(chosen) or 'no accepted license'}"), {}
    readmes = [path for path in Path(root).iterdir() if path.name.lower().startswith("readme") and path.is_file() and not path.is_symlink()]
    inner = [Path(root, path) for path in sorted(detected) if "/" in path and is_legal(path)]
    for path in [*files, *readmes, *inner]:
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() and not path.is_symlink() else ""
        if match := COMMERCIAL_TEXT.search(text):
            return ("license_restriction", f"{path.relative_to(root)} adds a restriction: {' '.join(match.group().split())[:80]}"), {}

    notes = {}
    for path, item in sorted(detected.items()):
        if is_legal(path) and not re.search(r"(^|/)notice", path, re.I) and not leaves(item.get("detected_license_expression_spdx")):
            return ("license_subfolder", f"{path} is not a license that the scanner knows"), {}
        for detection in item.get("license_detections") or []:
            strong = [match for match in detection["matches"] if match["score"] >= MIN_SCORE and (
                is_legal(path) or match.get("matched_length", 99) >= MIN_VAGUE_WORDS
                or not VAGUE.search(match["license_expression_spdx"] or ""))]
            for expression in {match["license_expression_spdx"] or "" for match in strong}:
                if not expression:
                    continue
                suffix = path.rsplit(".", 1)[-1].lower()
                own = (suffix in CODE or is_legal(path) or item.get("is_manifest")
                       or (item.get("is_readme") and "/" not in path))
                if own and not allows(expression, _harmless):
                    code = "license_subfolder" if RESTRICTED_FOLDER.search(path) or is_legal(path) else "license_restricted_files"
                    return (code, f"{path} is {expression[:120]}"), {}
                for name in leaves(expression):
                    if own and NOTED.search(name) and not allows(expression, lambda part: part in PERMISSIVE_PARTS):
                        notes.setdefault(name, path)
    if len(files) > 6:
        return ("license_mismatch", f"{len(files)} license files in the main folder"), {}
    return None, {
        "license": reported,
        "license_files": [{"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in files],
        "copyright": copyright_line(texts),
        "license_notes": [f"{path} is under {name}" for name, path in sorted(notes.items())][:6],
    }
