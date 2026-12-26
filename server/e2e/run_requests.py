#!/usr/bin/env python3
"""Run five real requests through Claude Code with the plugin, then check that the results work.

    run_requests.py run OUT [NAME...]    needs a Claude login and Docker. The plugin must be built with the trial cards
    run_requests.py check OUT            builds and starts what was made, in containers without any login

NAME is a request from requests.json. With +upfront, as in timer+upfront, Claude Code loads the tools at the start instead of
through tool search. With +reader it uses plugin-reader/, in which a cheaper model reads the copied project.

Two steps, because the applications are code from strangers: Claude may only read and write files, and the code runs only
in the second step, where there is no secret. The prompts are not benchmark tasks.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUESTS = {request["name"]: request for request in json.loads((Path(__file__).parent / "requests.json").read_text())}
FILE_TOOLS = "Read,Edit,Write,Glob,Grep,Skill,ToolSearch"
KEPT = ("searched", "selected_app", "total_tokens", "input", "output", "cache_read", "cache_write", "tokens_by_model", "cost_usd", "turns",
        "tool_calls", "duration_s")
EXTRA = os.environ.get("E2E_DOCKER_ARGS", "").split()  # for a proxy


def upfront_plugin(folder):
    """A copy of the plugin whose tools are not held back."""
    shutil.copytree(ROOT / "plugin", folder)
    path = folder / ".claude-plugin" / "plugin.json"
    manifest = json.loads(path.read_text())
    manifest["mcpServers"]["alreadybuilt"]["alwaysLoad"] = True
    path.write_text(json.dumps(manifest))
    return folder


def ask(out, name):
    request = REQUESTS[name.split("+")[0]]
    plugin = ROOT / ("plugin-reader" if name.endswith("+reader") else "plugin")
    if name.endswith("+upfront"):
        plugin = upfront_plugin(out / f"{name}-plugin")
    prompt = out / f"{name}.md"
    prompt.write_text(request["prompt"])
    code = subprocess.run([sys.executable, ROOT / "bench/harness/measure.py", "run", "--prompt", prompt, "--out", out / name,
                           "--plugin", plugin, "--no-strict", "--tools", FILE_TOOLS, "--effort", "medium",
                           "--run-cap", "4", "--timeout", "1200"], stdout=subprocess.DEVNULL).returncode
    print(f"{name}: exit {code}", flush=True)
    return code != 0


def run(out, names):
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        return any(list(pool.map(lambda name: ask(out, name), names or REQUESTS)))


def docker(image, script, work, *args, timeout=1500):
    """Run a script in a new container that sees only the application."""
    cmd = ["docker", "run", "--rm", "--memory", "6g", "--pids-limit", "2048", "--security-opt", "no-new-privileges",
           "-v", f"{work}:/app", "-w", "/app", *EXTRA, *args, image, "sh", "-ec", script]
    subprocess.run(["docker", "pull", "-q", image], stdout=subprocess.DEVNULL)
    done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout)
    return done.returncode == 0, done.stdout


def check_game(app):
    return docker("node:24-bookworm", """
        npm install --no-audit --no-fund >/dev/null 2>&1; npm run build >/dev/null 2>&1
        ln -sfn public breaklock; python3 -m http.server 8000 >/dev/null 2>&1 & sleep 2
        curl -fsS http://127.0.0.1:8000/breaklock/ | grep -i '<title>[^<]*Pattern Detective'""", app)


def check_timer(app):
    return docker("rust:1-bookworm", """
        apt-get update -qq >/dev/null; apt-get install -qqy libasound2-dev pkg-config >/dev/null 2>&1
        cargo build --release --quiet; ./target/release/tomato --help | grep 'Tomato timer for the kitchen team'""", app)


def check_extension(app):
    """Built from the catalog's project or written without a build step: both are fine if the popup and its scripts are complete."""
    build = "npm install --no-audit --no-fund >/dev/null 2>&1; make build-dev >/dev/null 2>&1; make test 2>&1 | tail -5"
    return docker("node:20-bookworm", f"""
        if [ -f package.json ]; then {build}; fi
        node - <<'JS'
        const fs = require("fs"), path = require("path"), {{ execFileSync }} = require("child_process");
        const root = ["dist", "."].find((folder) => fs.existsSync(path.join(folder, "manifest.json")));
        const manifest = JSON.parse(fs.readFileSync(path.join(root, "manifest.json"), "utf8"));
        const fail = (text) => {{ console.log(text); process.exit(1); }};
        if (manifest.name !== "Team Links") fail(`name is ${{manifest.name}}`);
        if (manifest.manifest_version !== 3 || !manifest.permissions.includes("bookmarks")) fail("wrong version or permissions");
        const popup = path.join(root, manifest.action.default_popup);
        const page = fs.readFileSync(popup, "utf8");
        const scripts = [...page.matchAll(/<script[^>]*src="([^"]+)"/g)].map((match) => path.resolve(match[1].startsWith("/") ? root : path.dirname(popup), match[1].replace(/^[/]/, "")));
        if (scripts.length === 0) fail("the popup has no script");
        for (const script of scripts) execFileSync("node", ["--check", script]);
        if (!scripts.some((script) => fs.readFileSync(script, "utf8").includes("bookmarks"))) fail("no script reads bookmarks");
        const icons = [manifest.icons, manifest.action.default_icon].flatMap((value) => typeof value === "string" ? [value] : Object.values(value ?? {{}})).filter((icon) => !fs.existsSync(path.join(root, icon)));
        if (icons.length) fail(`missing ${{icons}}`);
JS
        """, app)


def check_invoice(app):
    invoice = json.dumps({
        "id": "42", "currency": "EUR", "lang": "en", "date": 1520852472, "due_date": 1521457272,
        "items": [{"title": "Growth plan", "price": 42, "tax": 20}],
        "customer": {"summary": "Ada Test", "address_line_1": "1 Main Street"},
        "company": {"summary": "Test Ltd", "address_line_1": "2 High Street"}})
    return docker("composer:2", """
        { apk add --no-cache $PHPIZE_DEPS libpng-dev openssl-dev && docker-php-ext-install gd ftp; } >/tmp/log 2>&1 || { tail -5 /tmp/log; exit 1; }
        composer install --no-interaction --quiet
        php artisan serve --port=8000 >/tmp/log 2>&1 & sleep 4
        curl -fsS http://127.0.0.1:8000/api/health | tee /dev/stderr | grep -q '"status" *: *"ok"'
        curl -sS -H 'content-type: application/json' -H 'accept: application/json' -d "$INVOICE" -o /tmp/out http://127.0.0.1:8000/api/invoice/generate
        head -c 5 /tmp/out | grep -q '%PDF-' || { head -c 1200 /tmp/out; tail -5 /tmp/log; exit 1; }""", app, "-e", f"INVOICE={invoice}")


def check_none(app):
    page = app / "index.html"
    text = page.read_text(errors="replace") if page.is_file() else ""
    return "<title>Recipe Scaler</title>" in text and "<script" in text and "textarea" in text, "read index.html"


def check_one(folder):
    name, work = folder.name, folder / "work"
    request = REQUESTS[name.split("+")[0]]
    row = json.loads((folder / "row.json").read_text())
    copies = [path.parent for path in work.rglob("ATTRIBUTION.md") if "node_modules" not in path.parts]
    marker = {"extension": "manifest.json", "none": "index.html"}.get(request["name"], "ATTRIBUTION.md")
    app = copies[0] if copies else next((path.parent for path in work.rglob(marker)), work)
    try:
        works, text = globals()[f"check_{request['name']}"](app)
    except (subprocess.SubprocessError, OSError) as error:
        works, text = False, str(error)
    kept = bool(copies and list(app.glob("LICEN*"))) if row.get("selected_app") else not copies
    result = {"name": name, "chose_expected_app": (row.get("selected_app") or None) == request["expect"],
              "license_and_attribution_right": kept, "works": works, **{key: row.get(key) for key in KEPT}}
    print(json.dumps(result), flush=True)
    if not works:
        print(re.sub(r"[^\x20-\x7e\n]", "?", text)[-1500:], flush=True)
    return result


def check(out, _):
    folders = sorted(path.parent for path in out.glob("*/row.json"))
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(check_one, folders))
    (out / "requests.json").write_text(json.dumps(rows, indent=1) + "\n")
    # Choosing another way than expected is a finding, not an error: only a result that does not work is.
    return not rows or not all(row["license_and_attribution_right"] and row["works"] for row in rows)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("run", "check"):
        sys.exit(__doc__)
    sys.exit({"run": run, "check": check}[sys.argv[1]](Path(sys.argv[2]).resolve(), sys.argv[3:]))
