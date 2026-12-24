#!/usr/bin/env python3
"""Run five real requests through Claude Code with the plugin, then check that the results work. See section 7.4 of the spec.

    run_requests.py run OUT       needs a Claude login and Docker. The plugin must be built with the trial cards
    run_requests.py check OUT     builds and starts what was made, in containers without any login

Two steps, because the applications are code from strangers: Claude may only read and write files, and the code runs only
in the second step, where there is no secret. The prompts are not benchmark tasks.
"""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUESTS = json.loads((Path(__file__).parent / "requests.json").read_text())
FILE_TOOLS = "Read,Edit,Write,Glob,Grep,Skill,ToolSearch"
KEPT = ("searched", "selected_app", "total_tokens", "input", "output", "cache_read", "cache_write", "cost_usd", "turns",
        "tool_calls", "duration_s")
EXTRA = os.environ.get("E2E_DOCKER_ARGS", "").split()  # for a proxy


def ask(out, request):
    prompt = out / f"{request['name']}.md"
    prompt.write_text(request["prompt"])
    code = subprocess.run([sys.executable, ROOT / "bench/harness/measure.py", "run", "--prompt", prompt, "--out", out / request["name"],
                           "--plugin", ROOT / "plugin", "--no-strict", "--tools", FILE_TOOLS, "--effort", "medium",
                           "--run-cap", "4", "--timeout", "1200"], stdout=subprocess.DEVNULL).returncode
    print(f"{request['name']}: exit {code}", flush=True)
    return code != 0


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        return any(list(pool.map(lambda request: ask(out, request), REQUESTS)))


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
    ok, text = docker("node:20-bookworm", """
        npm install --no-audit --no-fund >/dev/null 2>&1; make build-dev >/dev/null 2>&1; make test 2>&1 | tail -5
        find . -name manifest.json -not -path './node_modules/*' | xargs grep -l 'Team Links'
        ! grep -rl '__MSG_' --include=manifest.json --exclude-dir=node_modules . || grep -rl 'Team Links' --include=messages.json --exclude-dir=node_modules .""", app)
    return ok, text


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


def check_one(out, request):
    name, folder = request["name"], out / request["name"]
    row = json.loads((folder / "row.json").read_text()) if (folder / "row.json").exists() else {}
    work = folder / "work"
    copies = [path.parent for path in work.rglob("ATTRIBUTION.md") if "node_modules" not in path.parts]
    app = copies[0] if copies else next((path.parent for path in work.rglob("index.html")), work)
    try:
        works, text = globals()[f"check_{name}"](app)
    except (subprocess.SubprocessError, OSError) as error:
        works, text = False, str(error)
    kept = bool(copies and list(app.glob("LICEN*"))) if request["expect"] else not copies
    result = {"name": name, "chose_expected_app": (row.get("selected_app") or None) == request["expect"],
              "license_and_attribution_right": kept, "works": works, **{key: row.get(key) for key in KEPT}}
    print(json.dumps(result), flush=True)
    if not works:
        print(re.sub(r"[^\x20-\x7e\n]", "?", text)[-1500:], flush=True)
    return result


def check(out):
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda request: check_one(out, request), REQUESTS))
    (out / "requests.json").write_text(json.dumps(rows, indent=1) + "\n")
    return not all(row["chose_expected_app"] and row["license_and_attribution_right"] and row["works"] for row in rows)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("run", "check"):
        sys.exit(__doc__)
    sys.exit({"run": run, "check": check}[sys.argv[1]](Path(sys.argv[2]).resolve()))
