"""The collection pipeline: discover, filter, license, security, build and run.

    python3 pipeline/collect.py discover --count 50     search GitHub and pick candidates
    python3 pipeline/collect.py static                  download, measure, check license and security
    python3 pipeline/collect.py recipe --attempt 1      let a model write the commands (needs the Claude login)
    python3 pipeline/collect.py run --attempt 1         install, start and check
    python3 pipeline/collect.py waiting --attempt 1     print how many candidates wait for "run"
    python3 pipeline/collect.py reset --since recipe    forget all recipes and runs, for example after a change of the prompt
    python3 pipeline/collect.py finish                  write catalog/candidates and catalog/rejected.jsonl
    python3 pipeline/collect.py status                  show where every candidate is

Every stage writes one file per candidate, WORK/state/<id>/<stage>.json, and skips candidates that already have it. So any stage
can be stopped and started again, and can be split over machines with --shard 1/4.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copyable  # noqa: E402
import discover  # noqa: E402
import entries  # noqa: E402
import license_check  # noqa: E402
import llm  # noqa: E402
import recipe as recipes  # noqa: E402
import run_app  # noqa: E402
import security_check  # noqa: E402
from sandbox import SandboxError, docker  # noqa: E402
from source_size import measure, program_language  # noqa: E402
from validate import SOURCE_TOKENS  # noqa: E402

CANDIDATES_DIR = entries.ROOT / "catalog" / "candidates"
REJECTED_PATH = entries.ROOT / "catalog" / "rejected.jsonl"
RULES = Path(__file__).parent / "rules"
GITLEAKS = "zricethezav/gitleaks:v8.30.1"
SEMGREP = "semgrep/semgrep:1.189.0"
OSV = "ghcr.io/google/osv-scanner:v2.8.1"
EXPLOITED = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
SCANCODE = "alreadybuilt-scancode"
# Files with which a repository could switch off the scanners.
SCANNER_SETTINGS = {".semgrepignore", ".gitleaks.toml", ".gitleaksignore", "gitleaks.toml", "osv-scanner.toml"}
MAX_TROUBLE = 3
MAX_BUILD_SHARE = 0.15
ACCEPTED_SHARE = 0.4  # of the candidates, from the trial
# Public files say only that the security check failed. Details would point attackers to a weak spot.
QUIET = {"security_secret", "security_malware", "security_injection"}
STAGES = ("found", "static", *(f"{kind}-{number}" for number in range(1, recipes.MAX_ATTEMPTS + 1) for kind in ("recipe", "run")))


class NotNow(Exception):
    """Our side or the network failed. The candidate stays open and is tried again in the next round."""


class State:
    def __init__(self, work):
        self.root = Path(work) / "state"

    def ids(self):
        return sorted(path.name for path in self.root.iterdir() if (path / "found.json").is_file()) if self.root.is_dir() else []

    def get(self, key, stage):
        path = self.root / key / f"{stage}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def put(self, key, stage, data):
        """Write the whole file or nothing, so that a stop in the middle leaves no broken file."""
        folder = self.root / key
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8", "replace")  # pages can contain half characters
        with tempfile.NamedTemporaryFile("wb", dir=folder, suffix=".tmp", delete=False) as file:
            file.write(text)
        os.chmod(file.name, 0o644)
        os.replace(file.name, folder / f"{stage}.json")

    def trouble(self, key, stage, error):
        """Remember that our side failed. After MAX_TROUBLE times the candidate is rejected, so that it cannot stay open forever."""
        self.put(key, f"trouble-{stage}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}", {"error": f"{type(error).__name__}: {str(error)[:300]}"})

    def rejection(self, key):
        """(stage, code, detail) or None."""
        for stage in STAGES:
            data = self.get(key, stage)
            if data and data.get("rejected"):
                return stage, data["rejected"]["code"], data["rejected"]["detail"]
            failures = sorted((self.root / key).glob(f"trouble-{stage}-*.json"))
            if not data and len(failures) >= MAX_TROUBLE:
                error = json.loads(failures[-1].read_text(encoding="utf-8"))["error"]
                return stage, "check_failed", f"the check itself failed {len(failures)} times: {error[:200]}"
        return None

    def success(self, key):
        """(recipe, result) that worked, or None."""
        for number in range(1, recipes.MAX_ATTEMPTS + 1):
            result = self.get(key, f"run-{number}")
            if result and result.get("ok"):
                return self.get(key, f"recipe-{number}")["recipe"], result
        return None

    def attempts(self, key, before):
        found = []
        for number in range(1, before):
            written, result = self.get(key, f"recipe-{number}"), self.get(key, f"run-{number}")
            if written and result:
                found.append((written["recipe"], result))
        return found


def rejected(code, detail):
    return {"rejected": {"code": code, "detail": detail}}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def say(text):
    print(text, flush=True)


# --- discover -----------------------------------------------------------------------------------------------------------------

def fits_now(row):
    """True if a repository was rejected only for its size, and the limit has been raised above it since."""
    size = re.match(r"(\d+) tokens of source code", row.get("detail") or "")
    return row["code"] == "too_large" and bool(size) and int(size[1]) <= SOURCE_TOKENS[1]


def known_ids():
    """Repositories with a decision in the repository, so they are never processed twice."""
    ids = {path.stem for folder in (CANDIDATES_DIR, entries.ENTRIES_DIR) if folder.is_dir() for path in folder.glob("*--*")}
    if REJECTED_PATH.is_file():
        ids |= {row["id"] for line in REJECTED_PATH.read_text(encoding="utf-8").splitlines() if line and not fits_now(row := json.loads(line))}
    return ids


def stage_discover(state, work, count, categories, min_stars, token, search=None):
    done_path = state.root / "discover.json"  # written last, so an interrupted discovery starts again
    if done_path.is_file() or sum("picked_at" in state.get(key, "found") for key in state.ids()) >= count:
        say(f"{len(state.ids())} candidates are already picked, nothing to discover")
        return
    pool_path = Path(work) / "pool.json"
    if not pool_path.is_file():
        found = discover.discover(search or discover.Search(token), discover.queries(categories, min_stars), say)
        pool_path.parent.mkdir(parents=True, exist_ok=True)
        pool_path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    pool = json.loads(pool_path.read_text(encoding="utf-8"))
    done = known_ids()
    fresh = {key: item for key, item in pool.items() if key not in done}
    verdicts = {key: discover.prefilter(item, min_stars) for key, item in fresh.items()}
    good = {key: item for key, item in fresh.items() if not verdicts[key]}
    accepted = [json.loads(path.read_text(encoding="utf-8")) for path in CANDIDATES_DIR.glob("*.json")] if CANDIDATES_DIR.is_dir() else []
    built = sum(item["fields"]["verification"] == "build" for item in accepted)
    build_only = max(0, int(MAX_BUILD_SHARE * (len(accepted) + ACCEPTED_SHARE * count)) - built)
    picked = discover.select(good, count, [item["fields"]["main_language"] for item in accepted], [item["category"] for item in accepted], build_only)
    funnel = Counter(verdict[0] if verdict else "passed" for verdict in verdicts.values())
    say(f"{len(pool)} found, {len(pool) - len(fresh)} already decided, metadata filter: {dict(funnel)}, {len(picked)} picked")
    for key, verdict in verdicts.items():
        if verdict:
            state.put(key, "found", {**pool[key], **rejected(*verdict)})
    for key in picked:
        state.put(key, "found", {**pool[key], "picked_at": now()})
    state.root.mkdir(parents=True, exist_ok=True)
    done_path.write_text(json.dumps({"found": len(pool), "picked": len(picked), "at": now()}), encoding="utf-8")


# --- static -------------------------------------------------------------------------------------------------------------------

def git(*args, cwd=None, timeout=300):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-c", "core.symlinks=true", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, errors="replace", timeout=timeout)


def checkout(repo, target, commit=None):
    """A shallow copy of the default branch, or of one commit. Git runs no code from the repository."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    try:
        git("init", "-q", cwd=target)
        # The files must have exactly the bytes that are in git, because use_app copies those. So no line ending is converted.
        (target / ".git" / "info").mkdir(exist_ok=True)
        (target / ".git" / "info" / "attributes").write_text("* -text -eol -ident -filter -working-tree-encoding\n")
        result = git("fetch", "-q", "--depth", "1", f"https://github.com/{repo}", commit or "HEAD", cwd=target)
        if result.returncode:
            raise NotNow(f"cannot fetch {repo}: {result.stderr.strip()[-200:]}")
        result = git("checkout", "-q", "FETCH_HEAD", cwd=target)
    except subprocess.TimeoutExpired as error:
        raise NotNow(f"fetching {repo} took too long") from error
    if result.returncode:
        raise NotNow(f"cannot check out {repo}: {result.stderr.strip()[-200:]}")
    head, day = git("log", "-1", "--format=%H %cs", cwd=target).stdout.split()
    return head, day


def scan(image, command, root, timeout, network="none", mounts=(), codes=(0,)):
    """Run a scanner on a read-only copy and return its JSON output."""
    try:
        result = docker("run", "--rm", "--network", network, "--memory", "6g", "--pids-limit", "1024", "--cap-drop", "ALL",
                        "--security-opt", "no-new-privileges", "-e", "HOME=/tmp", "-v", f"{root}:/repo:ro",
                        *(part for mount in mounts for part in ("-v", mount)), image, *command, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise NotNow(f"{image} took too long") from error
    if result.returncode not in codes or (result.returncode != 128 and not result.stdout.strip()):
        raise NotNow(f"{image} ended with {result.returncode}: {result.stderr.strip()[-300:]}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def scan_license(root):
    ignored = [part for pattern in ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.svg", "*.ico", "*.webp", "*.woff*", "*.ttf", "*.mp[34]", "*.lock",
                                    "*-lock.*", "go.sum", "*.map", "*/node_modules/*", "*.csv", "*.po", "*.snap")
               for part in ("--ignore", pattern)]
    command = ["sh", "-c", "scancode --license --classify -n 4 --quiet --timeout 60 --max-in-memory 0 --json /tmp/out.json \"$@\" /repo "
               ">&2; test -s /tmp/out.json && cat /tmp/out.json", "sh", *ignored]
    return scan(SCANCODE, command, root, 900)


def exploit_data(critical):
    """EPSS scores (first.org) and CISA's list of attacked vulnerabilities, for the critical ones that were found."""
    names = sorted({name for item in critical.values() for name in item})
    if not names:
        return {}, ()
    scores = {}
    try:
        for start in range(0, len(names), 50):
            url = "https://api.first.org/data/v1/epss?cve=" + ",".join(names[start:start + 50])
            with urllib.request.urlopen(url, timeout=60) as response:
                scores |= {row["cve"]: float(row["epss"]) for row in json.load(response)["data"]}
        with urllib.request.urlopen(EXPLOITED, timeout=60) as response:
            exploited = {row["cveID"] for row in json.load(response)["vulnerabilities"]}
    except (OSError, ValueError, KeyError) as error:
        raise NotNow(f"no data about exploits: {error}") from error
    return scores, exploited


def static_check(key, candidate, folder, today=None):
    """Everything that can be decided without running the application."""
    today = today or date.today()
    root = folder / "repo"
    commit, day = checkout(candidate["repo"], root, candidate.get("commit"))  # a suggestion is approved at one commit
    facts = {"commit": commit, "last_upstream_commit": day, "checked_at": today.isoformat()}
    if day < (today - timedelta(days=discover.MAX_AGE_DAYS)).isoformat():
        return {**facts, **rejected("stale", f"last commit on the default branch on {day}")}
    facts["size"] = measure(root)
    if not SOURCE_TOKENS[0] <= facts["size"]["tokens"] <= SOURCE_TOKENS[1]:
        code = "too_small" if facts["size"]["tokens"] < SOURCE_TOKENS[0] else "too_large"
        return {**facts, **rejected(code, f"{facts['size']['tokens']} tokens of source code")}
    if candidate["language"] in discover.NOT_PROGRAM_LANGUAGES:
        facts["language"] = program_language(root)
    if (root / ".gitmodules").is_file():
        return {**facts, **rejected("incomplete", "parts of the code are in git submodules")}
    shutil.rmtree(root / ".git")
    if found := copyable.problem(root):
        return {**facts, **rejected("cannot_copy", found)}
    if not license_check.legal_files(root):
        return {**facts, **rejected("license_missing", "no license file in the main folder")}

    for path in list(copyable.every_path(root)):
        if path.name.lower() in SCANNER_SETTINGS and not path.is_dir():
            path.unlink()
    (root / ".semgrepignore").write_text("# scan everything\n")
    with ThreadPoolExecutor(3) as pool:
        # The report never contains the secret itself.
        leaks = pool.submit(scan, GITLEAKS, ["dir", "/repo", "--redact", "--no-banner", "--log-level", "error", "--exit-code", "0", "--ignore-gitleaks-allow",
                                             "-f", "json", "-r", "-"], root, 300)
        vulnerable = pool.submit(scan, OSV, ["scan", "source", "--recursive", "--format", "json", "/repo"], root, 300, "bridge", (), (0, 1, 128))
        malware = pool.submit(scan, SEMGREP, ["semgrep", "scan", "--metrics", "off", "--disable-version-check", "--no-git-ignore", "--disable-nosem", "--json",
                                              "--timeout", "10", "--config", "/rules/suspicious.yml", "/repo"], root, 600, "none", (f"{RULES}:/rules:ro",))
        reports = [leaks.result(), vulnerable.result(), malware.result()]
    (root / ".semgrepignore").unlink()
    # A scanner that reports nothing at all did not work. That must never look like a clean result.
    if not isinstance(reports[0], list) or "results" not in reports[2]:
        raise NotNow("a scanner gave no report")
    problem, security = security_check.check(root, *reports, *exploit_data(security_check.vulnerabilities(reports[1])[0]))
    if problem and problem[0] in QUIET:
        say(f"{key}: the security check failed")
        return {**facts, **rejected("security", "did not pass the security check")}
    security.pop("paths", None)
    facts["security"] = security
    if problem:
        return {**facts, **rejected(*problem)}

    licenses = scan_license(root)
    if not licenses.get("files"):
        raise NotNow("the license scanner gave no report")
    problem, legal = license_check.check(root, licenses, candidate["license"])
    if problem:
        return {**facts, **rejected(*problem)}
    return {**facts, **legal, "digest": recipes.digest(root)}


def stage_static(state, work, keys):
    for key in keys:
        candidate = state.get(key, "found")
        if state.get(key, "static") or state.rejection(key):
            continue
        with tempfile.TemporaryDirectory(dir=work) as folder:
            os.chmod(folder, 0o755)
            try:
                result = static_check(key, candidate, Path(folder))
                state.put(key, "static", result)
            except Exception as error:  # one strange repository must not stop the others
                say(f"{key}: not now: {type(error).__name__} {str(error)[:500]}")
                state.trouble(key, "static", error)
                continue
        say(f"{key}: {result.get('rejected', {}).get('code', 'passed')} {result.get('rejected', {}).get('detail', '')}")


# --- recipe -------------------------------------------------------------------------------------------------------------------

def needs(state, key, stage, number):
    """True if this candidate is waiting for exactly this stage."""
    if state.rejection(key) or state.success(key) or state.get(key, f"{stage}-{number}") or not state.get(key, "static"):
        return False
    if stage == "run":
        return state.get(key, f"recipe-{number}") is not None
    return number == 1 or state.get(key, f"run-{number - 1}") is not None


def write_recipe(state, key, number, model):
    candidate, static = state.get(key, "found"), state.get(key, "static")
    attempts, categories, usage = state.attempts(key, number), entries.load_categories(), []
    for _ in range(2):  # a recipe that breaks a rule is corrected at once and does not cost an attempt
        written, tokens = recipes.write(static["digest"], candidate, attempts, categories, model)
        usage.append(tokens)
        found = recipes.problems(written) if written["is_application"] and written["runnable"] else recipes.reason_problems(written)
        if not found:
            break
        attempts = [*attempts, (written, {"step": "recipe", "detail": "; ".join(found)[:1500]})]
    if recipes.reason_problems(written):
        raise llm.NoAnswer("the repository was refused without a real reason")
    result = {"recipe": written, "usage": usage, "model": model, "prompt_version": recipes.PROMPT_VERSION}
    if not written["is_application"]:
        result |= rejected("not_an_application", written["reason"][:300])
    elif not written["runnable"]:
        result |= rejected("cannot_run_here", written["reason"][:300])
    return result


def stage_recipe(state, keys, number, model):
    waiting = [key for key in keys if needs(state, key, "recipe", number)]
    say(f"attempt {number}: {len(waiting)} recipes to write with {model}")
    stopped = []

    def work(key):
        if stopped:
            return
        try:
            result = write_recipe(state, key, number, model)
        except llm.LimitReached as error:
            stopped.append(str(error))
        except llm.NoAnswer as error:
            say(f"{key}: not now: {error}")
        else:
            state.put(key, f"recipe-{number}", result)
            say(f"{key}: {result.get('rejected', {}).get('code', 'recipe written')}")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(work, waiting))
    if stopped:
        say(f"stopped, start again later: {stopped[0]}")
    return not stopped


# --- run --------------------------------------------------------------------------------------------------------------------

def run_recipe(state, work, key, number):
    candidate, static = state.get(key, "found"), state.get(key, "static")
    written = state.get(key, f"recipe-{number}")["recipe"]
    with tempfile.TemporaryDirectory(dir=work) as folder:
        os.chmod(folder, 0o755)
        root = Path(folder) / "repo"
        checkout(candidate["repo"], root, static["commit"])
        if found := recipes.problems(written, root):
            result = {"ok": False, "step": "recipe", "detail": "; ".join(found)[:1500], "log": ""}
        else:
            output = Path(work).resolve() / "screens" / key
            result = run_app.attempt(root, written, Path(folder) / "box", output)
    result["run_at"] = now()
    if not result["ok"] and number == recipes.MAX_ATTEMPTS:
        result |= rejected("does_not_run", f"{number} attempts, the last one failed at {result['step']}: {result['detail'][:200]}")
    return result


def stage_run(state, work, keys, number):
    for key in keys:
        if not needs(state, key, "run", number):
            continue
        try:
            result = run_recipe(state, work, key, number)
            state.put(key, f"run-{number}", result)
        except Exception as error:  # one strange application must not stop the others
            say(f"{key}: not now: {type(error).__name__} {str(error)[:1500]}")
            state.trouble(key, f"run-{number}", error)
            continue
        say(f"{key}: {'works' if result['ok'] else result['step'] + ': ' + result['detail'][:200]} ({result.get('seconds', 0)} s)")
        if not result["ok"]:
            say("".join(f"    {line[:300]}\n" for line in result["log"].strip().splitlines()[-8:]).rstrip())


# --- finish -----------------------------------------------------------------------------------------------------------------

def notes(static, written, result):
    """Facts that the card must mention, in plain words."""
    found = list(static["license_notes"])
    facts = result["facts"]
    if facts.get("server_errors"):
        found.append(f"Some requests of the first page fail without internet: {', '.join(facts['server_errors'][:3])}")
    if facts.get("blocked_hosts"):
        found.append(f"The page loads files from {', '.join(facts['blocked_hosts'][:4])}")
    if (test := result.get("test")) and not test["passed"]:
        found.append("The tests did not pass in the check without internet")
    if static["security"]["critical"]:
        found.append("Packages with a critical vulnerability: " + ", ".join(static["security"]["critical"][:4]))
    if static["security"]["install_scripts"]:
        found.append("Runs scripts during installation: " + "; ".join(static["security"]["install_scripts"][:3]))
    return found


def candidate_file(state, key):
    """What describe.py needs to write the card: the finished pipeline fields and the evidence for them."""
    found, static = state.get(key, "found"), state.get(key, "static")
    written, result = state.success(key)
    recipe_rounds = [state.get(key, f"recipe-{number}") for number in range(1, recipes.MAX_ATTEMPTS + 1)]
    kind = written["verify"]
    served = kind in ("web", "api")
    fields = {
        "schema_version": 1, "id": key, "backing_services": sorted(written["services"]), "size": static["size"],
        "requires": run_app.versions(written), "setup": written["setup"], "build": written["build"],
        "run": written["run"] if kind != "build" else None,
        "test": written["test"] if (result.get("test") or {}).get("passed") else None,
        "port": written["port"] if served else None, "open": written["open"] if served else None,
        "env_required": [item["name"] for item in written["env"]],
        "config_files": [{"path": item["path"], "purpose": item["purpose"]} for item in written["config_files"]],
        "source": f"https://github.com/{found['repo']}", "commit": static["commit"], "main_language": discover.language_id(static.get("language") or found["language"]),
        "license": static["license"], "license_files": static["license_files"], "copyright": static["copyright"], "stars": found["stars"],
        "last_upstream_commit": static["last_upstream_commit"], "verification": result["verification"], "verified_at": result["run_at"][:10],
        "security": {"secrets": 0, "critical_vulns": static["security"]["critical_vulns"], "scanned_at": static["checked_at"]},
    }
    usage = Counter()
    for item in recipe_rounds:
        rounds = (item or {}).get("usage", [])
        for answer in rounds if isinstance(rounds, list) else [rounds]:
            for row in answer.values():
                usage.update(row)
    return {"category": written["category"], "app_type": written["app_type"], "fields": fields, "notes": notes(static, written, result),
            "recipe": written, "check": {name: value for name, value in result["facts"].items() if name != "text"},
            "page_text": result["facts"].get("text", "")[:1000], "attempts": sum(item is not None for item in recipe_rounds),
            "usage": {name: round(value, 5) for name, value in usage.items()}}


def funnel(state):
    """How many candidates each stage kept and why the others left."""
    counts, reasons = Counter(), Counter()
    for key in state.ids():
        counts["found"] += 1
        decision = state.rejection(key)
        if decision:
            reasons[f"{decision[0].split('-')[0]}: {decision[1]}"] += 1
        elif state.success(key):
            counts[state.success(key)[1]["verification"]] += 1
        else:
            counts["open"] += 1
        if state.get(key, "found").get("picked_at"):
            counts["picked"] += 1
            for stage in ("static", "recipe-1", "run-1"):
                counts[f"reached {stage}"] += state.get(key, stage) is not None
    return dict(counts), dict(reasons.most_common())


def stage_finish(state, catalog=None):
    """Add the results to a catalog folder, which can be in a checkout of another branch."""
    candidates = Path(catalog) / "candidates" if catalog else CANDIDATES_DIR
    rejected_path = Path(catalog) / "rejected.jsonl" if catalog else REJECTED_PATH
    candidates.mkdir(parents=True, exist_ok=True)
    lines = {}
    if rejected_path.is_file():
        lines = {json.loads(line)["id"]: line for line in rejected_path.read_text(encoding="utf-8").splitlines() if line}
    for key in state.ids():
        if key in lines and json.loads(lines[key])["code"] == "removed":  # by remove.py, while this collection was running
            continue
        found = state.get(key, "found")
        if key in lines and json.loads(lines[key]).get("stage") == "describe" and json.loads(lines[key])["commit"] == (state.get(key, "static") or {}).get("commit"):
            continue  # its card was refused after an earlier part of this collection
        if decision := state.rejection(key):
            stage, code, detail = decision
            (candidates / f"{key}.json").unlink(missing_ok=True)  # from an earlier round
            static = state.get(key, "static") or {}
            lines[key] = json.dumps({"id": key, "stage": stage.split("-")[0], "code": code, "detail": detail, "commit": static.get("commit"),
                                     "category_hint": (found["categories"] or [None])[0], "language": found["language"],
                                     "stars": found["stars"], "decided_at": (static.get("checked_at") or date.today().isoformat())}, ensure_ascii=False)
        elif state.success(key):
            lines.pop(key, None)
            text = json.dumps(candidate_file(state, key), ensure_ascii=False, indent=1) + "\n"
            (candidates / f"{key}.json").write_text(text, encoding="utf-8")
    rejected_path.write_text("".join(lines[key] + "\n" for key in sorted(lines)), encoding="utf-8")


def show(state):
    for key in state.ids():
        if state.get(key, "found").get("picked_at"):
            decision, success = state.rejection(key), state.success(key)
            last = [stage for stage in STAGES if state.get(key, stage)][-1]
            say(f"{key}: " + (f"rejected at {decision[0]}, {decision[1]}: {decision[2]}" if decision
                              else f"works, {success[1]['verification']}" if success else f"open after {last}"))
    counts, reasons = funnel(state)
    say(json.dumps({"counts": counts, "reasons": reasons}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("discover", "static", "recipe", "run", "waiting", "reset", "finish", "status"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--categories", default="", help="only these, separated by commas")
    parser.add_argument("--min-stars", type=int, default=discover.MIN_STARS)
    parser.add_argument("--attempt", type=int, choices=range(1, recipes.MAX_ATTEMPTS + 1), default=1)
    parser.add_argument("--model", default=recipes.MODEL)
    parser.add_argument("--shard", default="1/1", help="which part of the candidates, such as 2/4")
    parser.add_argument("--since", choices=("static", "recipe"), default="recipe", help="for reset: the first stage to forget")
    parser.add_argument("--catalog", type=Path, help="for finish: another catalog folder")
    parser.add_argument("--only", default="", help="only these ids, separated by commas")
    args = parser.parse_args()

    args.work.mkdir(parents=True, exist_ok=True)
    state = State(args.work)
    if args.stage == "discover":
        categories = [name for name in re.split(r"[,\s]+", args.categories) if name]
        stage_discover(state, args.work, args.count, categories, args.min_stars, os.environ.get("GITHUB_TOKEN"))
        return 0
    part, parts = map(int, args.shard.split("/"))
    only = set(filter(None, args.only.split(",")))
    keys = [key for key in state.ids() if state.get(key, "found").get("picked_at") and (not only or key in only)]
    if args.stage == "reset":
        for key in keys:
            for path in (state.root / key).glob("*.json"):
                if path.name != "found.json" and (args.since == "static" or path.name != "static.json"):
                    path.unlink()
        return 0
    if args.stage == "waiting":
        print(sum(needs(state, key, "run", args.attempt) for key in keys))
        return 0
    if args.stage == "static":
        keys = [key for key in keys if not state.get(key, "static")]
    elif args.stage in ("recipe", "run"):
        keys = [key for key in keys if needs(state, key, args.stage, args.attempt)]
    keys = keys[part - 1::parts]  # all machines start from the same state, so the parts do not overlap
    if args.stage == "static":
        stage_static(state, args.work, keys)
    elif args.stage == "recipe":
        stage_recipe(state, keys, args.attempt, args.model)
    elif args.stage == "run":
        stage_run(state, args.work, keys, args.attempt)
    elif args.stage == "finish":
        stage_finish(state, args.catalog)
        show(state)
    else:
        show(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
