"""Install, build, start and check one application with a recipe (6.5)."""
import hashlib
import json
import os
import re
import shutil
import stat
import time
from pathlib import Path

import copyable
import sandbox
from sandbox import Sandbox, SandboxError, build_toolchain, docker, visible, wait_until
from source_size import CODE, SKIPPED_FOLDERS

INSTALL_SECONDS = 900   # setup and build together
START_SECONDS = 150
MAX_SOURCE_FILE = 20_000_000
TERMINAL_SECONDS = 12
TEST_SECONDS = 300

ERROR_PAGE = re.compile(
    r"^\s*(internal server error|bad gateway|service unavailable|404|not found|cannot get /|application error)|"
    r"application error: a (client|server)-side exception|traceback \(most recent call last\)|unhandled runtime error|"
    r"failed to compile|module not found: |whoops, looks like something went wrong|whitelabel error page|"
    r"an unhandled exception (occurred|has occurred)|(database|sql)(state)? ?(connection )?(error|failed|refused)|"
    r"you need to enable javascript to run this app|index of /", re.I)

ONLY_TROUBLE = re.compile(r"\s*(fatal|error|warning|stopping at filesystem boundary)\b", re.I)
CRASH = re.compile(r"traceback \(most recent call last\)|panicked at|panic: |segmentation fault|exception in thread|unhandled exception|command not found", re.I)


class Failed(Exception):
    def __init__(self, step, detail, log=""):
        super().__init__(detail)
        self.step, self.detail, self.log = step, detail, log


def copy_tree(source, target):
    """Copy what use_app would give to a user: no git data and no files of coding agents or editors."""
    root = Path(source).resolve()

    def ignore(folder, names):
        inside = Path(folder).resolve().relative_to(root)
        return {name for name in names if name == ".git" or copyable.is_left_out(root, (inside / name).as_posix())}

    shutil.copytree(source, target, symlinks=True, ignore=ignore, dirs_exist_ok=True)


def file_hash(path):
    """Hash of a source file, or what else is there. Commands of the application could have replaced it by a pipe, a link or a huge file."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return "unreadable"
    with open(handle, "rb") as file:
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SOURCE_FILE:
            return f"not a normal source file, {info.st_size} bytes"
        return hashlib.sha256(file.read(MAX_SOURCE_FILE)).hexdigest()


def fingerprint(root, only=None):
    """Hashes of the source files, to prove that the recipe did not change, remove or replace them."""
    result = {}
    for folder, folders, names in os.walk(root, followlinks=False):
        folders[:] = [name for name in folders if name not in SKIPPED_FOLDERS]
        for name in names:
            path = Path(folder, name)
            inside = path.relative_to(root).as_posix()
            if (only is not None and inside not in only) or path.suffix[1:].lower() not in CODE:
                continue
            result[inside] = file_hash(path)
    return result


# Errors that a missing library from another server causes. With internet they do not happen.
MISSING_LIBRARY = re.compile(r"is not defined|is undefined|cannot read propert|is not a function|is not a constructor", re.I)
STILL_LOADING = re.compile(r"\W*(loading|please wait|initiali[sz]ing)\W*", re.I)


def judge_web(facts):
    """None, or why the page does not count as working. Also used for pages of extensions."""
    if not facts.get("origin") and "loaded" not in facts:
        return f"no answer on the port: {facts.get('error')}"
    if facts.get("error"):
        return f"the page did not load: {facts['error']}"
    if (facts.get("status") or 0) >= 400:
        return f"the page answers with HTTP {facts['status']}"
    text = facts.get("text", "")
    if match := ERROR_PAGE.search(text[:1500]):
        return f"the page shows an error: {' '.join(match.group().split())}"
    if STILL_LOADING.fullmatch(text):
        return "the page only says that it is loading"
    if facts.get("failed_local"):
        return f"files of the page are missing: {', '.join(facts['failed_local'][:3])}"
    if len(text.strip()) < 3 and not facts.get("elements"):
        return "the page is empty" + (f", errors: {facts['page_errors'][0]}" if facts.get("page_errors") else "")
    for error in facts.get("page_errors") or []:
        if not facts.get("blocked_scripts") or not MISSING_LIBRARY.search(error):
            return f"the page has a script error: {error}"
    return None


def judge_api(facts):
    if not facts.get("origin"):
        return f"no answer on the port: {facts.get('error')}"
    if facts["status"] >= 400:
        return f"the request answers with HTTP {facts['status']}: {facts.get('text', '')[:200]}"
    return None


def judge_extension(facts):
    if not facts.get("loaded"):
        return "the browser does not load the extension" + (f": {facts['error']}" if facts.get("error") else "")
    if facts.get("errors"):
        return f"the extension has an error: {facts['errors'][0]}"
    return judge_web({**facts, "status": 200}) if "page" in facts else None


def versions(recipe):
    """The requires field: what a developer needs, from the recipe that worked."""
    image, _, tag = recipe["image"].partition(":")
    names = {"golang": "go", "eclipse-temurin": "java", "maven": "maven", "gradle": "gradle", "oven/bun": "bun", "denoland/deno": "deno",
             "mcr.microsoft.com/dotnet/sdk": "dotnet sdk", "sbtscala/scala-sbt": "sbt", "gcc": "gcc", "node": "node",
             "crystallang/crystal": "crystal", "nimlang/nim": "nim", "ocaml/opam": "ocaml opam", "haskell": "ghc",
             "ghcr.io/cirruslabs/flutter": "flutter", "ghcr.io/cirruslabs/android-sdk": "android sdk"}
    number = re.match(r"[0-9]+(\.[0-9]+)*", tag)
    result = [] if image in ("debian", "buildpack-deps") else [f"{names.get(image, image)}{' ' + number.group() if number else ''}"]
    if java := re.search(r"(?:temurin-|jdk-?|openjdk-?)([0-9]+)", tag):
        result.append(f"java {java.group(1)}") if image != "eclipse-temurin" else None
    if image == "php":
        result.append("composer")
        if recipe["php_extensions"]:
            text = "php extensions " + ", ".join(sorted(recipe["php_extensions"]))
            result.append(text if len(text) <= 40 else "php extensions in composer.json")
    if recipe["node"] and image != "node":
        result.append(f"node {recipe['node']}")
    if recipe["packages"]:
        text = "apt"
        for name in sorted(recipe["packages"]):
            if text != "apt" and len(text) + len(name) + 1 > 40:
                result.append(text)
                text = "apt"
            text = f"{text} {name}" if len(name) <= 36 else name[:40]
        result.append(text)
    return result[:8]


def desktop_command(command):
    return f"Xvfb :99 -screen 0 1280x800x24 -nolisten tcp >/dev/null 2>&1 & sleep 2; export DISPLAY=:99; dbus-run-session -- bash -c {sandbox.quote(command)}"


def check_application(box, recipe, env, output):
    """Start the application and decide if it works. Returns the facts for the card."""
    kind = recipe["verify"]
    if kind == "cli":
        facts = {}
        for name in ("run", "example"):
            code, text = box.run(recipe[name], 90, env)
            if code or not visible(text).strip():
                raise Failed(name, f"exit code {code}" if code else "it shows nothing", visible(text)[-5000:])
            if not [line for line in visible(text).splitlines() if line.strip() and not ONLY_TROUBLE.match(line)]:
                raise Failed(name, "it shows only errors and no result", visible(text)[-5000:])
            facts[f"{name}_output"] = visible(text)[-3000:]
        return facts
    if kind == "extension":
        folder = f"/work/app/{recipe['extension_dir']}"
        if box.run(f"test -f {sandbox.quote(folder)}/manifest.json", 10)[0]:
            raise Failed("check", f"there is no manifest.json in {recipe['extension_dir']}")
        # The whole disk is mounted, so that a link in it cannot lead to a file of the host.
        box.check(json.dumps({"kind": "extension", "dir": folder}), output, files=True)
        facts = read_facts(output)
        if problem := judge_extension(facts):
            raise Failed("check", problem, json.dumps(facts)[:3000])
        return facts
    if kind == "terminal":
        # It gets a terminal whose keyboard is never used, and is stopped after a while. 124 means that it was still running.
        code, text = box.run(f"stty cols 120 rows 40; {recipe['run']}", TERMINAL_SECONDS, {"TERM": "xterm-256color", **env}, terminal=True)
        screen = visible(text)
        if code not in (0, 124):
            raise Failed("run", f"the program ended with exit code {code}", screen[-5000:])
        if len(re.sub(r"\s", "", screen)) < 10:
            raise Failed("check", "the terminal stays empty", screen[-5000:])
        if match := CRASH.search(screen):
            raise Failed("check", f"the program shows an error: {match.group()}", screen[-5000:])
        return {"screen": screen[-3000:]}
    if kind == "desktop":
        # Bash waits for dbus-run-session, which ends when the application ends.
        box.start(desktop_command(recipe["run"]), env)

        def windows():
            _, text = box.run("DISPLAY=:99 xwininfo -root -tree 2>/dev/null", 20)
            sizes = re.findall(r'^\s+0x[0-9a-f]+ (.*?): .*?\s([0-9]+)x([0-9]+)\+', text, re.M)
            return [name for name, width, height in sizes if name.startswith('"') and int(width) >= 100 and int(height) >= 100] or box.exited() is not None

        found = wait_until(windows, 90, 3)
        time.sleep(8)
        if box.exited() is not None:
            raise Failed("run", f"the program ended with exit code {box.exited()}", visible(box.log())[-5000:])
        if not found or found is True or not (still := windows()) or still is True:
            raise Failed("check", "no window opened", visible(box.log())[-5000:])
        box.run("DISPLAY=:99 import -window root -quality 70 /work/tmp/screenshot.jpg", 60)
        picture = box.fetch("/work/tmp/screenshot.jpg", 5_000_000)
        if picture and picture.startswith(b"\xff\xd8"):
            output.mkdir(parents=True, exist_ok=True)
            (output / "screenshot.jpg").write_bytes(picture)
        return {"windows": [name[:100] for name in still[:5]]}

    box.start(recipe["run"], env)
    box.check(json.dumps({"kind": kind, "port": recipe["port"], "open": recipe["open"], "body": recipe["request_body"],
                          "wait": START_SECONDS}), output)
    facts = read_facts(output)
    if problem := (judge_web if kind == "web" else judge_api)(facts):
        code = box.exited()
        ended = f". The command ended with exit code {code}" if code is not None else ""
        raise Failed("check", problem + ended, visible(box.log())[-5000:])
    return facts


def read_facts(output):
    path = Path(output, "check.json")
    if not path.is_file():
        raise SandboxError("the browser check wrote no result")
    return json.loads(path.read_text(encoding="utf-8"))


def install_and_check(box, checkout, recipe, env, output, result, keep_test):
    app = box.mount / "app"
    copy_tree(checkout, app)
    before = fingerprint(app)
    for item in recipe["config_files"]:
        path = app / item["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(item["content"], encoding="utf-8")
    box.own()
    end = time.monotonic() + INSTALL_SECONDS
    for step, command in [*(("setup", item) for item in recipe["setup"]), *([("build", recipe["build"])] if recipe["build"] else [])]:
        left = int(end - time.monotonic())
        code, log = box.run(command, left, env) if left > 5 else (124, "")
        if code:
            detail = "took too long" if code in (124, 137) and left < INSTALL_SECONDS else f"exit code {code}"
            raise Failed(step, f"`{command}`: {detail}", visible(log)[-5000:])
    after = fingerprint(app, before)
    if changed := [path for path, value in before.items() if after.get(path) != value]:
        raise Failed("setup", f"the recipe changed source files, which is not allowed: {', '.join(changed[:5])}")
    box.go_offline()
    if recipe["verify"] == "build":
        result.update({"ok": True, "verification": "build", "facts": {}})
    else:
        result.update({"facts": check_application(box, recipe, env, output), "verification": "run", "ok": True})
    result["log"] = visible(box.log())[-3000:]
    if recipe["test"] and keep_test:
        code, log = box.run(recipe["test"], TEST_SECONDS, env)
        result["test"] = {"passed": code == 0, "exit": code, "log": visible(log)[-1500:]}


def attempt(checkout, recipe, folder, output, keep_test=True):
    """Returns {"ok": bool, "step", "detail", "log", ...}. Raises SandboxError if our own side failed."""
    started = time.monotonic()
    env = {item["name"]: item["value"] for item in recipe["env"]}
    image = f"alreadybuilt-app-{Path(folder).name}".lower()
    result = {"ok": False, "network": []}
    try:
        code, log = build_toolchain(image, recipe)
        if code:
            raise Failed("toolchain", "the image could not be built, check image, packages and php_extensions", visible(log))
        with Sandbox(folder, image, recipe["services"]) as box:
            try:
                install_and_check(box, checkout, recipe, env, output, result, keep_test)
            finally:
                result["network"] = box.proxy_hosts()
    except Failed as failure:
        result |= {"step": failure.step, "detail": failure.detail[:600], "log": failure.log}
        refused = sorted({line.removeprefix("refused ").strip() for line in result["network"] or [] if line.startswith("refused ")})
        if refused:
            result["detail"] += f" (not reachable: {', '.join(refused[:5])})"
    finally:
        docker("rmi", "-f", image, check=False)
        shutil.rmtree(folder, ignore_errors=True)
    result["seconds"] = round(time.monotonic() - started)
    return result
