"""Measure the source code of a repository for the size field and the size rule in section 6.2 of the specification.

    python3 -I pipeline/source_size.py path/to/checkout

Counts code, templates and styles, including tests. Leaves out dependencies, generated and minified files, data,
translations, images and documentation. Expects a fresh checkout. Only reads files and never follows symbolic links.
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from entries import estimate_tokens  # noqa: E402

SKIPPED_FOLDERS = {".git", "node_modules", "bower_components", "third_party", "pods", ".venv", "venv",
                   "site-packages", "__pycache__"}
# These names are also used for real code, such as the vendor pages of a shop, so they only count outside src and app.
SKIPPED_OUTSIDE_SOURCE = {"vendor", "dist"}
CODE = set("""
    adb ads asm astro axaml bas bash c cc cjs clj cljc cljs coffee cpp cr cs cshtml css cu cxx d dart dpr eex ejs elm
    erb erl ex exs f90 fish frag fs fsx gd gleam glsl go gql gradle graphql groovy h haml hbs heex hh hpp hrl hs htm html hx
    ino ipynb java jinja jinja2 j2 jl js jsp jsx kt kts leex less liquid lisp lua m mjs ml mli mm mts mustache nim nix njk pas php phtml pl pm proto ps1 pug
    purs py pyw pyx qml r razor rb re res rkt rs s sass scala scm scss sh slim sol sql styl svelte swift tcl templ tf ts tsx twig v
    vala vb vert vhd vhdl vue wgsl xaml zig zsh
""".split())
GENERATED_NAME = re.compile(r"(\.min\.\w+|\.bundle\.js|\.g\.dart|\.freezed\.dart|\.designer\.cs|\.pb\.\w+|_pb2\w*\.py)$")
GENERATED_MARK = re.compile(r"@generated|code generated .{0,80}do not edit|\b(this|file|code)\b.{0,40}\bauto(matically|-)? ?generated", re.I)
MAX_AVERAGE_LINE = 300
LANGUAGES = {
    "js": "JavaScript", "jsx": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript", "vue": "Vue",
    "svelte": "Svelte", "py": "Python", "php": "PHP", "rb": "Ruby", "go": "Go", "rs": "Rust", "java": "Java", "kt": "Kotlin", "cs": "C#", "c": "C",
    "cpp": "C++", "cc": "C++", "ex": "Elixir", "exs": "Elixir", "dart": "Dart", "scala": "Scala", "sh": "Shell", "lua": "Lua", "pl": "Perl",
}


def is_source(path, text):
    if GENERATED_NAME.search(path.name.lower()) or GENERATED_MARK.search(text[:600]):
        return False
    return len(text) <= MAX_AVERAGE_LINE * (text.count("\n") + 1)


def sources(root):
    """(path, text) of every file that counts as source code."""
    for folder, folders, names in os.walk(root, followlinks=False):
        in_source = {"src", "app"} & {part.lower() for part in Path(folder).relative_to(root).parts}
        skipped = SKIPPED_FOLDERS if in_source else SKIPPED_FOLDERS | SKIPPED_OUTSIDE_SOURCE
        folders[:] = [name for name in folders if name.lower() not in skipped]
        for name in names:
            path = Path(folder, name)
            if path.suffix[1:].lower() not in CODE or path.is_symlink() or not path.is_file():
                continue
            data = path.read_bytes()
            if b"\0" in data:
                continue
            text = data.decode("utf-8", errors="replace")
            if text.strip() and is_source(path, text):
                yield path, text


def measure(root):
    files = lines = tokens = 0
    for _, text in sources(root):
        files += 1
        lines += sum(1 for line in text.splitlines() if line.strip())
        tokens += estimate_tokens(text)
    return {"files": files, "loc": lines, "tokens": tokens}


def program_language(root):
    """The programming language with the most source code, without templates and styles. None if there is none."""
    found = Counter()
    for path, text in sources(root):
        if language := LANGUAGES.get(path.suffix[1:].lower()):
            found[language] += len(text)
    return found.most_common(1)[0][0] if found else None


if __name__ == "__main__":
    print(json.dumps(measure(sys.argv[1])))
