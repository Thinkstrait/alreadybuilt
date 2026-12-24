"""Let a model write the commands that install and start an application, and check them before they are used (6.5).

The model sees the repository only as text and has no tools. What it writes runs only in the sandbox.
"""
import json
import os
import re
import secrets
from pathlib import Path

import entries
import llm
from sandbox import SERVICES
from security_check import SAMPLE_PATH, clean
from source_size import CODE, SKIPPED_FOLDERS, SKIPPED_OUTSIDE_SOURCE
from validate import UNSAFE_COMMAND

PROMPT_PATH = Path(__file__).parent / "prompts" / "recipe.md"
MIN_REASON_WORDS = 5
PROMPT_VERSION = 3
MODEL = "claude-sonnet-5-6"
MAX_ATTEMPTS = 3

IMAGES = re.compile(
    r"(node|python|golang|rust|ruby|php|eclipse-temurin|maven|gradle|elixir|erlang|dart|haskell|gcc|debian|buildpack-deps|perl|julia|clojure|swift|"
    r"mcr\.microsoft\.com/dotnet/sdk|oven/bun|denoland/deno|sbtscala/scala-sbt|crystallang/crystal|nimlang/nim|ocaml/opam|"
    r"ghcr\.io/cirruslabs/(flutter|android-sdk)):[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
VERIFY = ("web", "api", "cli", "terminal", "desktop", "extension", "build")
# These come from SERVICES. A server installed by hand would end up in the commands for the user.
SERVER_PACKAGES = re.compile(r"(postgresql|mysql-server|mariadb-server|default-mysql-server|redis(-server)?|mongodb.*|memcached|rabbitmq-server)$")
BUILD_ONLY = ("mobile", "bot", "desktop", "other")
EDITS_SOURCE = re.compile(r"\b(sed\s+(-\w+\s+)*-i|perl\s+-\w*i|patch\s|git\s+apply|ed\s+-s)|(^|[;&|(]\s*)(docker|systemctl|apt(-get)?|apk|yum)\s", re.I)

MANIFESTS = re.compile(
    r"^(package\.json|dockerfile[\w.-]*|[\w.-]*\.dockerfile|(docker-)?compose[\w.-]*\.ya?ml|\.env[\w.-]*(example|sample|template|dist)[\w.-]*|"
    r"(example|sample)\.env|makefile|justfile|taskfile\.ya?ml|procfile|pyproject\.toml|requirements[\w.-]*\.txt|setup\.(py|cfg)|pipfile|"
    r"go\.mod|cargo\.toml|gemfile|composer\.json|pom\.xml|build\.gradle(\.kts)?|settings\.gradle(\.kts)?|[\w.-]+\.(cs|fs|vb)proj|global\.json|"
    r"mix\.exs|pubspec\.yaml|deno\.jsonc?|build\.sbt|stack\.yaml|[\w.-]+\.cabal|shard\.yml|cmakelists\.txt|meson\.build|\.nvmrc|"
    r"\.node-version|\.python-version|\.ruby-version|\.tool-versions|rust-toolchain(\.toml)?|manifest\.json|wxt\.config\.\w+|"
    r"vite\.config\.\w+|next\.config\.\w+|(install|installation|setup|development|contributing|getting[-_]started)\.(md|rst))$", re.I)
MAX_FILE = 5_000
MAX_README = 12_000
MAX_TOTAL = 60_000
MAX_PATHS = 350


def digest(root):
    """The part of a repository that says how to start it: the list of files, the README and the build files."""
    root = Path(root)
    paths, manifests, readme = [], [], None
    for folder, folders, names in os.walk(root, followlinks=False):
        relative = Path(folder).relative_to(root)
        folders[:] = sorted(name for name in folders if name.lower() not in SKIPPED_FOLDERS | SKIPPED_OUTSIDE_SOURCE)
        for name in sorted(names):
            path = Path(folder, name)
            if path.is_symlink() or not path.is_file():
                continue
            inside = (relative / name).as_posix()
            paths.append(inside)
            depth = len(relative.parts)
            if depth == 0 and re.match(r"readme(\.(md|rst|txt|adoc))?$", name, re.I) and (readme is None or name.lower() == "readme.md"):
                readme = path
            elif (depth <= 3 and MANIFESTS.match(name) and not SAMPLE_PATH.search(relative.as_posix() + "/")) or (
                    relative.as_posix() == ".github/workflows" and name.endswith((".yml", ".yaml"))):
                manifests.append((depth if not inside.startswith(".github") else 9, inside, path))
    shown = paths
    if len(paths) > MAX_PATHS:  # everything near the top, then as many source files as fit
        shown = sorted(paths, key=lambda item: (item.count("/") > 1, item.rsplit(".", 1)[-1].lower() not in CODE, item.count("/")))[:MAX_PATHS]
    parts = [f"Files ({len(shown)} of {len(paths)}):\n" + "\n".join(sorted(shown))]
    if readme:
        parts.append(f"=== {readme.name}\n" + clean(readme.read_text(encoding="utf-8", errors="replace"), MAX_README))
    total = sum(map(len, parts))
    for _, inside, path in sorted(manifests):
        text = f"=== {inside}\n" + clean(path.read_text(encoding="utf-8", errors="replace"), MAX_FILE)
        if total + len(text) <= MAX_TOTAL:
            parts.append(text)
            total += len(text)
    return "\n\n".join(parts)


def _nullable(kind):
    return {"anyOf": [{"type": kind}, {"type": "null"}]}


def schema(categories):
    text, texts = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
    pairs = lambda *names: {"type": "array", "items": {"type": "object", "properties": {name: text for name in names},
                                                       "required": list(names), "additionalProperties": False}}
    properties = {
        "is_application": {"type": "boolean"}, "runnable": {"type": "boolean"}, "reason": text,
        "category": {"type": "string", "enum": list(categories)},
        "app_type": {"type": "string", "enum": entries.SCHEMA["properties"]["app_type"]["enum"]},
        "verify": {"type": "string", "enum": list(VERIFY)},
        "image": text, "packages": texts, "php_extensions": texts, "node": _nullable("string"),
        "services": {"type": "array", "items": {"type": "string", "enum": list(SERVICES)}},
        "env": pairs("name", "value"), "config_files": pairs("path", "content", "purpose"),
        "setup": texts, "build": _nullable("string"), "run": _nullable("string"), "test": _nullable("string"),
        "example": _nullable("string"), "port": _nullable("integer"), "open": _nullable("string"),
        "request_body": _nullable("string"), "extension_dir": _nullable("string"),
    }
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def problems(recipe, root=None):
    """Everything that is wrong with a recipe, in words that the model can use to correct it."""
    found = []
    if not IMAGES.fullmatch(recipe["image"]) or re.search(r"alpine|slim|windows|nanoserver", recipe["image"]):
        found.append(f"image {recipe['image']} is not one of the allowed Debian based images")
    found += [f"{name} is not a package name" for name in recipe["packages"] if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]{1,60}", name)]
    found += [f"use services instead of the package {name}" for name in recipe["packages"] if SERVER_PACKAGES.match(name)]
    found += [f"{name} is not a PHP extension" for name in recipe["php_extensions"] if not re.fullmatch(r"[a-z0-9_]{2,30}", name)]
    if recipe["node"] is not None and not re.fullmatch(r"[0-9]{2}", recipe["node"]):
        found.append("node must be a major version such as 22")
    fields = entries.SCHEMA["properties"]
    commands = [*recipe["setup"], *(recipe[name] for name in ("build", "run", "test", "example") if recipe[name])]
    for command in commands:
        if len(command) > 200 or "\n" in command:
            found.append(f"command is longer than 200 characters or has several lines: {command[:80]}")
        if UNSAFE_COMMAND.search(command) or EDITS_SOURCE.search(command):
            found.append(f"command is not allowed: {command[:120]}")
        if "/work" in command:
            found.append(f"command must use paths relative to the repository: {command[:120]}")
    found += [f"variable {item['name']} must not contain /work" for item in recipe["env"] if "/work" in item["value"]]
    if len(recipe["setup"]) > fields["setup"]["maxItems"]:
        found.append("setup has more than 10 commands")
    found += [f"{item['name']} is not a variable name" for item in recipe["env"]
              if not re.fullmatch(fields["env_required"]["items"]["pattern"], item["name"]) or len(item["name"]) > 60]
    if len({item["name"] for item in recipe["env"]}) != len(recipe["env"]) or len(recipe["env"]) > 20:
        found.append("env has a name twice or more than 20 names")
    if len(recipe["config_files"]) > 5:
        found.append("more than 5 config_files")
    path_rule = re.compile(entries.SCHEMA["$defs"]["path"]["pattern"])
    for item in recipe["config_files"]:
        if not path_rule.search(item["path"]) or not 1 <= len(item["purpose"]) <= 120:
            found.append(f"config file {item['path'][:80]} needs a path inside the repository and a purpose of at most 120 characters")
        elif root and (Path(root, item["path"]).exists() or not Path(root, item["path"]).resolve().is_relative_to(Path(root).resolve())):
            found.append(f"config file {item['path']} is already in the repository")
    verify = recipe["verify"]
    if verify in ("web", "api"):
        if not recipe["run"] or not recipe["port"] or not 1 <= recipe["port"] <= 65535 or not recipe["open"]:
            found.append(f"{verify} needs run, port and open")
        elif not re.search(fields["open"]["anyOf"][0]["pattern"], recipe["open"]) or len(recipe["open"]) > 120:
            found.append("open must be a path such as / or POST /api/items")
    if recipe["app_type"] in ("web", "api") and verify not in ("web", "api"):
        found.append(f"an application of type {recipe['app_type']} must be verified as web or api")
    if verify == "cli" and not (recipe["run"] and recipe["example"]):
        found.append("cli needs run and example")
    if verify in ("desktop", "terminal") and not recipe["run"]:
        found.append(f"{verify} needs run")
    if verify == "build" and recipe["app_type"] not in BUILD_ONLY:
        found.append(f"an application of type {recipe['app_type']} must be started, verify build is only for {', '.join(BUILD_ONLY)}")
    if verify == "extension" and (not recipe["extension_dir"] or not (recipe["extension_dir"] == "." or path_rule.search(recipe["extension_dir"]))):
        found.append("extension needs extension_dir, a folder inside the repository or .")
    if verify == "build" and not recipe["build"]:
        found.append("verify build needs a build command")
    return found


def reason_problems(recipe):
    """A refusal ends the check of a repository, so it needs a reason that a person can judge."""
    if (recipe["is_application"] and recipe["runnable"]) or len(recipe["reason"].split()) >= MIN_REASON_WORDS:
        return []
    return ["reason must be a sentence that says why this repository is not an application or cannot run here"]


def message(repo_digest, candidate, attempts):
    # A random name for the tags, so that text from a repository cannot end its own block.
    mark = secrets.token_hex(6)
    parts = [f"<repository-{mark} name=\"{candidate['repo']}\">\n{repo_digest}\n</repository-{mark}>"]
    if attempts:
        tried = []
        for number, (recipe, result) in enumerate(attempts, 1):
            log = clean(result.get("log", ""), 6000)
            tried.append(f"Attempt {number}:\n{json.dumps(recipe, ensure_ascii=False)}\nFailed at: {result['step']}. {result['detail']}\n<log-{mark}>\n{log}\n</log-{mark}>")
        parts.append(f"<previous_attempts-{mark}>\n" + "\n\n".join(tried) + f"\n</previous_attempts-{mark}>")
    parts.append("Write the recipe.")
    return "\n\n".join(parts)


def write(repo_digest, candidate, attempts, categories, model=MODEL):
    """Ask the model for a recipe. Returns (recipe, usage)."""
    return llm.ask(PROMPT_PATH.read_text(encoding="utf-8"), message(repo_digest, candidate, attempts), schema(categories), model,
                   effort="medium" if attempts else "low")
