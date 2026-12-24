"""What use_app will copy to a user (D16 and D17 in docs/DECISIONS.md). An application must work with exactly these files.

The names come from server/src/paths.ts, so that there is only one list.
"""
import os
import re
import unicodedata
from pathlib import Path, PurePosixPath

PATHS_TS = Path(__file__).resolve().parents[1] / "server" / "src" / "paths.ts"
MAX_FILES = 20_000
MAX_BYTES = 200 * 1024 * 1024
MAX_PATH, MAX_NAME = 1024, 255  # as in paths.ts


def _names(constant):
    block = re.search(rf"const {constant} = new Set\(\[(.*?)\]\)", PATHS_TS.read_text(encoding="utf-8"), re.S).group(1)
    return set(re.findall(r'"([^"]+)"', block))


AGENT_NAMES = _names("AGENT_NAMES")
GITHUB_AGENT_NAMES = _names("GITHUB_AGENT_NAMES")


def fold(name):
    name = "".join(char for char in unicodedata.normalize("NFKC", name) if unicodedata.category(char) != "Cf")
    return name.upper().lower().rstrip(". ")


def is_agent_file(path):
    """True if the path belongs to a coding agent or an editor and is left out of the copy."""
    names = [fold(part) for part in PurePosixPath(path).parts]
    return any(name in AGENT_NAMES or (name in GITHUB_AGENT_NAMES and index and names[index - 1] == ".github")
               for index, name in enumerate(names))


def is_left_out(root, inside):
    """True if the path, or the place that a link leads to, belongs to a coding agent or an editor."""
    path = Path(root, inside)
    if is_agent_file(inside):
        return True
    return path.is_symlink() and is_agent_file(os.path.normpath(PurePosixPath(inside).parent / os.readlink(path)))


def every_path(root):
    for folder, folders, names in os.walk(root, followlinks=False):
        for name in [*names, *folders]:
            yield Path(folder, name)


def problem(root):
    """Why use_app would refuse the project, or None."""
    root = Path(root).resolve()
    seen, files, size = {}, 0, 0
    for path in every_path(root):
        inside = path.relative_to(root).as_posix()
        if inside == ".git" or inside.startswith(".git/"):
            continue
        if len(inside) > MAX_PATH or len(path.name) > MAX_NAME:
            return f"a name is too long: {ascii(inside[:80])}"
        if other := seen.get(key := "/".join(map(fold, inside.split("/")))):
            return f"two names differ only in case: {other[:80]} and {inside[:80]}"
        seen[key] = inside
        if re.search(r"[\\:\x00-\x1f\x7f]", inside) or re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", fold(path.name)):
            return f"a name does not work on every system: {ascii(inside[:80])}"
        if path.is_symlink():
            target = os.readlink(path)
            plain = target.removesuffix("/")
            if os.path.isabs(target) or os.path.normpath(plain) != plain or not path.resolve().is_relative_to(root):
                return f"a link leaves the project: {inside[:80]}"
        elif path.is_file():
            files, size = files + 1, size + path.stat().st_size
    if files > MAX_FILES or size > MAX_BYTES:
        return f"{files} files with {size // 2**20} MB"
    return None
