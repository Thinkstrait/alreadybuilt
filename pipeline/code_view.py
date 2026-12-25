"""The code of a repository as text for a model: everything if it is small, otherwise the files and searches that the model asks for."""
import os
import re
from pathlib import Path

import copyable
from recipe import MANIFESTS, MAX_README
from security_check import clean
from source_size import CODE, GENERATED_NAME, SKIPPED_FOLDERS, SKIPPED_OUTSIDE_SOURCE, is_source

BUDGET = 200_000  # characters of code in one question, about 74,000 tokens
MAX_FILE = 60_000
MAX_LISTED = 1_500
MAX_LISTING = 60_000
MAX_READ = 2_000_000
MAX_SEARCHES = 30
HITS = 10
README = re.compile(r"readme(\.(md|rst|txt|adoc))?$", re.I)
LOCK = re.compile(r"(\.lock|-lock\.(json|yaml)|go\.sum|\.lockb)$", re.I)


class CodeView:
    def __init__(self, root, budget=BUDGET, listing=MAX_LISTING):
        self.root, self.budget, self.max_listing = Path(root), budget, listing
        self.texts, self.others, readme = {}, [], None  # texts: files a model may read, others: names only
        source, hidden = [], False
        for folder, folders, names in os.walk(self.root, followlinks=False):
            inside = Path(folder).relative_to(self.root)
            in_source = {"src", "app"} & {part.lower() for part in inside.parts}
            skipped = SKIPPED_FOLDERS if in_source else SKIPPED_FOLDERS | SKIPPED_OUTSIDE_SOURCE
            folders[:] = sorted(name for name in folders if name.lower() not in skipped)
            for name in sorted(names):
                path, key = Path(folder, name), (inside / name).as_posix()
                if path.is_symlink() or not path.is_file() or copyable.is_left_out(self.root, key):
                    continue
                data = path.read_bytes() if path.stat().st_size <= MAX_READ else b"\0"
                if b"\0" in data or LOCK.search(name):
                    self.others.append(key)
                    hidden |= path.suffix[1:].lower() in CODE
                    continue
                raw = data.decode("utf-8", errors="replace")
                text = self.texts[key] = clean(raw, MAX_READ)
                if not inside.parts and README.fullmatch(name) and (readme is None or name.lower() == "readme.md"):
                    readme = key
                elif text.strip() and (MANIFESTS.match(name) and len(inside.parts) <= 3 or name.endswith(".prisma")
                                       or path.suffix[1:].lower() in CODE and is_source(path, raw)):
                    source.append(key)
        self.readme, self.source = readme, source
        # True only if a question can show every line of source code. Nobody may conclude from a cut file that something is missing.
        lengths = [len(self.texts[key]) for key in source]
        self.complete = not hidden and max(lengths, default=0) <= MAX_FILE and sum(lengths) <= budget

    def listing(self):
        """All paths, with the size of those that can be read. If there are too many, source code comes first."""
        source = set(self.source)
        order = sorted([*self.texts, *self.others], key=lambda key: (key not in source, key not in self.texts, key.count("/"), key))
        lines, total = [], 0
        for key in order[:MAX_LISTED]:
            total += len(key) + 10
            if total > self.max_listing:
                break
            lines.append(f"{key} ({len(self.texts[key])})" if key in self.texts else key)
        lines.sort()
        return f"Files ({len(lines)} of {len(order)}, with their length in characters):\n" + "\n".join(lines)

    def overview(self, readme=True):
        parts = [self.listing()]
        if self.readme and readme:
            parts.append(f"=== {self.readme}\n" + self.texts[self.readme][:MAX_README])
        return "\n\n".join(parts)

    def read(self, wanted, budget=None):
        """(text, paths) of the wanted files, as many as fit. Unknown names are ignored."""
        parts, used, total, budget = [], [], 0, budget or self.budget
        for key in dict.fromkeys(wanted):
            if key not in self.texts or key == self.readme:
                continue
            text = self.texts[key]
            text = text if len(text) <= MAX_FILE else text[:MAX_FILE] + f"\n[cut, {len(text) - MAX_FILE} more characters]"
            if total + len(text) > budget:
                continue  # a smaller one can still fit
            parts.append(f"=== {key}\n{text}")
            used.append(key)
            total += len(text)
        return "\n\n".join(parts), used

    def search(self, words):
        """Where plain texts appear, ignoring case, so that a model can find out that something is missing."""
        parts = []
        for word in list(dict.fromkeys(word.strip() for word in words if len(word.strip()) >= 3))[:MAX_SEARCHES]:
            hits, files = [], 0
            for key, text in self.texts.items():
                if GENERATED_NAME.search(key.lower()) or word.lower() not in text.lower():
                    continue
                files += 1
                found = 0
                for number, line in enumerate(text.splitlines(), 1):
                    if len(hits) < HITS and found < 3 and word.lower() in line.lower():
                        start = max(0, line.lower().find(word.lower()) - 60)
                        hits.append(f"  {key}:{number}: {line[start:start + 160].strip()}")
                        found += 1
            parts.append(f"{clean(word, 80)!r}: in {files} files\n" + "\n".join(hits))
        return "\n".join(parts)
