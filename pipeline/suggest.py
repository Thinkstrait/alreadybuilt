"""Suggestions from the issue form: check them, and add those that a maintainer approved.

    suggest.py look       read the new issue and the data of GitHub about the repository. Prints go=true if the scans should run
    suggest.py assess     turn the result of "collect.py static" into an answer
    suggest.py answer     write the answer into the issue                                              (needs issues: write)
    suggest.py pick       choose approved issues within the daily limit, prints picked=[...]            (needs issues: write)
    suggest.py prepare    make candidates of them, at exactly the commit that was checked
    suggest.py ids        print the ids that need a card
    suggest.py outcome    compare the catalog with what was picked
    suggest.py report     write the outcome into the issues                                            (needs issues: write)

Everything in an issue is written by strangers. Only the address of the repository is taken from it, nothing reaches a model, and
nothing is put into a shell command. The commands that may write to issues use only the standard library and never see a repository.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

APPS_PER_DAY = 6  # that may use the Claude plan. Approved ones above it wait for the next day
SECOND = "second account"  # label of a maintainer: use the other Claude plan, which has no daily limit here
CHECKS_PER_PERSON, CHECKS_PER_DAY = 5, 30
SUGGESTION, PASSED, APPROVED, ADDING, ADDED, REFUSED, AGAIN = (
    "suggestion", "ready to approve", "approved", "adding", "added", "not accepted", "check again")
STATES = (PASSED, APPROVED, ADDING, ADDED, REFUSED, AGAIN)
MAY_APPROVE = ("admin", "maintain")
BOT = "github-actions[bot]"
MAX_PAGES = 10
START = "<!-- alreadybuilt-start -->"
START_SECOND = "<!-- alreadybuilt-start-second -->"  # does not count for the daily limit
CHECKED = re.compile(r"<!-- alreadybuilt-check (\{[^<>]*\}) -->")
REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}"
LINK = re.compile(rf"(?<![\w.-])(?:www\.)?github\.com/({REPO})", re.I)

REASONS = {
    "license_not_accepted": "Its license is not one of MIT, Apache-2.0, BSD or ISC, or GitHub does not recognize it.",
    "license_missing": "There is no license file in the main folder.",
    "license_mismatch": "The license files do not clearly say MIT, Apache-2.0, BSD or ISC.",
    "license_restriction": "The project adds a restriction to its license.",
    "license_subfolder": "A part of the project has another license.",
    "license_restricted_files": "Some files have another license.",
    "status": "The repository is archived, disabled or a fork.",
    "stale": "Nothing was changed in the last two years.",
    "too_small": "There is too little source code for a complete application.",
    "too_large": "The project is too large for an agent to work with.",
    "platform": "It needs a system that we cannot test on.",
    "incomplete": "Parts of the code are in other repositories.",
    "cannot_copy": "The files cannot be copied to every system.",
    "security": "It did not pass the security check. For safety, we do not publish details.",
    "security_vulnerable": "It uses packages with critical vulnerabilities that are likely to be attacked.",
    "not_an_application": "It does not seem to be a complete application.",
    "cannot_run_here": "It cannot run in our test environment.",
    "does_not_run": "It did not start in our test environment.",
    "card_failed": "We could not write a description that passed our own checks.",
    "gone": "The repository was deleted or renamed after the check.",
    "removed": "It was removed from the catalog before and is not added again.",
}


class Failed(Exception):
    """GitHub did not answer as expected."""


# --- GitHub -------------------------------------------------------------------------------------------------------------------

def api(path, method="GET", data=None):
    """The answer of GitHub, or None if there is nothing at this address."""
    request = urllib.request.Request("https://api.github.com/" + path, method=method, data=None if data is None else json.dumps(data).encode(), headers={
        "Accept": "application/vnd.github+json", "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "catalog-pipeline"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read()
    except urllib.error.HTTPError as error:
        if error.code in (404, 410, 451):
            return None
        raise Failed(f"{method} {path.split('?')[0]}: HTTP {error.code}") from error
    except OSError as error:
        raise Failed(f"{method} {path.split('?')[0]}: {error}") from error
    return json.loads(text) if text else {}


def here(path, *args):
    return api(f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}", *args)


def pages(path, most=MAX_PAGES, **query):
    """All items of a list. A list that never ends is an error, so that nobody can hide something behind many comments."""
    found = []
    for page in range(1, most + 1):
        items = here(f"{path}?{urllib.parse.urlencode({**query, 'per_page': 100, 'page': page})}") or []
        found += items
        if len(items) < 100:
            return found
    raise Failed(f"{path} has too many items")


def since(hours=24):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def by_bot(item):
    return ((item.get("user") or item.get("actor")) or {}).get("login") == BOT


def checks(number):
    """(time, result) of every check of an issue, oldest first. Only comments of the workflow count."""
    return [(item["created_at"], json.loads(match.group(1))) for item in pages(f"issues/{number}/comments") if by_bot(item) and (match := CHECKED.match(item["body"] or ""))]


def comment(number, text):
    if here(f"issues/{number}/comments", "POST", {"body": text}) is None:
        raise Failed(f"cannot comment on issue {number}")


def set_state(number, label):
    """Replace the label that says where the suggestion is."""
    names = [item["name"] for item in here(f"issues/{number}/labels?per_page=100") or []]
    here(f"issues/{number}/labels", "PUT", {"labels": sorted({name for name in names if name not in STATES} | {SUGGESTION, label} - {None})})


# --- text ---------------------------------------------------------------------------------------------------------------------

def quoted(text, limit=200):
    """Foreign text as code, so that it cannot contain links, mentions, pictures or our own markers."""
    text = " ".join(re.sub(r"[`<>|\\]|[^\S ]|[^\w\s!-~]", " ", str(text)).split())[:limit].strip()
    return f"`{text}`" if text else "none"


def reason(problem):
    text = REASONS.get(problem["code"], "It did not pass a check.")
    return text if problem["code"] in ("security", "removed") or not problem.get("detail") else f"{text}\n\nDetails: {quoted(problem['detail'], 300)}"


def requested(body):
    """The one repository that an issue names, or None."""
    text = (body or "").strip()
    found = {name.rstrip(".").removesuffix(".git") for name in LINK.findall(text)}
    if not found and re.fullmatch(REPO, last := (text.splitlines() or [""])[-1].strip()):
        found = {last}
    if len({name.lower() for name in found}) != 1:
        return None
    name = found.pop()
    return name if re.fullmatch(REPO, name) and name.split("/")[1].strip(".") else None


# --- check --------------------------------------------------------------------------------------------------------------------

def vet(data):
    """(candidate, problem, remark) from the data of GitHub about a repository."""
    import discover
    import entries
    found = discover.summary(data)
    key, terms = discover.repo_id(found["repo"]), entries.load(discover.TERMS_PATH)
    found["categories"] = [category for category, topics in terms.items() if set(topics) & set(found["topics"])]
    verdict = discover.prefilter(found, min_stars=0)
    # The rules about names and descriptions are guesses that save work when thousands are searched. Here a person decides.
    guess = verdict and verdict[0] == "not_an_application" and found["language"] and found["language"] not in discover.NOT_APP_LANGUAGES
    remark = verdict[1] if guess else None
    problem = {"code": verdict[0], "detail": verdict[1]} if verdict and not guess else None
    catalog = entries.ROOT / "catalog"
    rejected = catalog / "rejected.jsonl"
    if rejected.is_file() and any(row["id"] == key and row["code"] == "removed" for row in map(json.loads, filter(None, rejected.read_text(encoding="utf-8").splitlines()))):
        problem = {"code": "removed", "detail": ""}
    return key, found, problem, remark


def in_catalog(key):
    import entries
    return any((entries.ROOT / "catalog" / folder / f"{key}.yml").is_file() for folder in ("entries", "waiting"))


def similar(categories):
    """What the catalog already has in the same categories."""
    import entries
    cards = [entries.load(path) for path in sorted(entries.ENTRIES_DIR.glob("*.yml"))]
    return [card["name"] for card in cards if card["category"] in categories]


def look(event):
    issue = event["issue"]
    if event["action"] == "opened" and issue["author_association"] not in ("OWNER", "MEMBER", "COLLABORATOR"):
        recent = [item for item in here(f"issues?labels={SUGGESTION}&state=all&sort=created&direction=desc&per_page=100") or [] if item["created_at"] >= since()]
        if len(recent) > CHECKS_PER_DAY or sum(item["user"]["login"] == issue["user"]["login"] for item in recent) > CHECKS_PER_PERSON:
            return {"status": "later"}, None, None
    name = requested(issue["body"])
    data = api(f"repos/{name}") if name else None
    if not data or data.get("private"):
        return {"status": "invalid"}, None, None
    key, found, problem, remark = vet(data)
    answer = {"repo": found["repo"]}
    if in_catalog(key):
        return {**answer, "status": "known", "id": key}, None, None
    for other in here(f"issues?labels={SUGGESTION}&state=open&per_page=100") or []:
        # Anybody can give their issue this title, so the check in it decides.
        if other["number"] != issue["number"] and other["title"].lower() == found["repo"].lower() and any(
                (checked["repo"] or "").lower() == found["repo"].lower() for _, checked in checks(other["number"])):
            return {**answer, "status": "twice", "other": other["number"]}, None, None
    if problem:
        return {**answer, "status": "refused", "problem": problem}, None, None
    return {**answer, "status": "failed", "remark": remark}, key, found


def assess(answer, state, key):
    if decision := state.rejection(key):
        if decision[1] != "check_failed":
            return {**answer, "status": "refused", "problem": {"code": decision[1], "detail": decision[2]}}
    if decision or not (static := state.get(key, "static")):
        return answer  # still "failed"
    found = state.get(key, "found")
    return {**answer, "status": "passed", "commit": static["commit"], "about": found["description"], "language": static.get("language") or found["language"],
            "stars": found["stars"], "tokens": static["size"]["tokens"], "license": static["license"], "changed": static["last_upstream_commit"],
            "critical": static["security"]["critical_vulns"], "scripts": len(static["security"]["install_scripts"]), "similar": similar(found["categories"])}


def answer_text(answer):
    """(text, label, reason for closing the issue or None)."""
    repo, status = answer.get("repo"), answer["status"]
    marker = "<!-- alreadybuilt-check %s -->\n" % json.dumps({"status": status, "repo": repo, "commit": answer.get("commit")})
    if status == "passed":
        rows = [("About", quoted(answer["about"])), ("Main language", quoted(answer["language"])), ("Size", f"about {answer['tokens']:,} tokens of source code"),
                ("License", quoted(answer["license"])), ("Stars", answer["stars"]), ("Last change", answer["changed"]),
                ("Security", "no secrets, malware or attacks on agents found" + (f", {answer['critical']} known critical vulnerabilities in packages, none of them likely to be attacked" if answer["critical"] else "")
                 + (f", {answer['scripts']} scripts run during installation" if answer["scripts"] else "")),
                ("Similar in the catalog", f"{len(answer['similar'])}: {quoted(', '.join(answer['similar'][:6]))}" if answer["similar"] else "nothing found by topic")]
        if answer["remark"]:
            rows.append(("Look at this", f"maybe not a complete application: {quoted(answer['remark'])}"))
        table = "\n".join(f"| {name} | {value} |" for name, value in rows)
        return (f"{marker}**[{repo}](https://github.com/{repo}) passed the automatic checks.** Thank you! A maintainer now decides whether it is added.\n\n"
                f"| | |\n| --- | --- |\n{table}\n\nChecked at commit `{answer['commit'][:12]}`. It has not been started yet, that happens after the approval.\n\n"
                f"**For maintainers:** add the label `{APPROVED}` to build it, describe it and publish it, or close the issue to decline."), PASSED, None
    if status == "refused":
        return (f"{marker}Thank you for the suggestion! We cannot add [{repo}](https://github.com/{repo}):\n\n{reason(answer['problem'])}\n\n"
                "If this changes, please suggest it again."), REFUSED, "not_planned"
    if status == "known":
        return f"{marker}Good news: [{repo}](https://github.com/{repo}) is already in the catalog or finished and waiting for a free place. Thank you!", None, "not_planned"
    if status == "twice":
        return f"{marker}Somebody already suggested [{repo}](https://github.com/{repo}) in #{int(answer['other'])}. Thank you!", None, "not_planned"
    if status == "invalid":
        return (f"{marker}We could not find a public GitHub project here. Please suggest it again with exactly one link, such as "
                "`https://github.com/owner/project`."), None, "not_planned"
    if status == "later":
        return f"{marker}Thank you! We received many suggestions today, so this one was not checked yet. A maintainer can start the check with the label `{AGAIN}`.", None, None
    return f"{marker}The check failed on our side, not because of the project. A maintainer can start it again with the label `{AGAIN}`.", None, None


def post_answer(number, answer):
    text, label, closed = answer_text(answer)
    if answer.get("repo"):  # makes the list of issues readable
        here(f"issues/{number}", "PATCH", {"title": answer["repo"]})
    comment(number, text)
    set_state(number, label)
    here(f"issues/{number}", "PATCH", {"state": "closed", "state_reason": closed} if closed else {"state": "open"})


# --- approval -----------------------------------------------------------------------------------------------------------------

def approval(issue):
    """({"repo", "commit"}, None) if a maintainer approved exactly what was checked, or (None, why not)."""
    number, events = issue["number"], pages(f"issues/{issue['number']}/events")
    labelled = [item for item in events if item["event"] == "labeled" and item["label"]["name"] == APPROVED]
    if not labelled:
        return None, "nobody set the label"
    role = here(f"collaborators/{urllib.parse.quote(labelled[-1]['actor']['login'])}/permission") if labelled[-1]["actor"] else None
    if (role or {}).get("role_name") not in MAY_APPROVE:
        return None, "only a maintainer can approve"
    done = checks(number)
    if not done or done[-1][1]["status"] != "passed":
        return None, "the last check did not pass"
    at, checked = done[-1]
    # Whoever opened the issue can change its text. Then the maintainer may have seen another project than the one that was checked.
    if at > labelled[-1]["created_at"]:
        return None, "it was checked again after the approval"
    if any(item["event"] == "renamed" and item["created_at"] >= at and not by_bot(item) for item in events) or issue["title"] != checked["repo"]:
        return None, "the title was changed after the check"
    if not re.fullmatch(REPO, checked["repo"]) or not re.fullmatch(r"[0-9a-f]{40}", checked["commit"]):
        return None, "the check is not readable"
    return {"repo": checked["repo"], "commit": checked["commit"]}, None


def pick(event_number=None, second_plan=False):
    """second_plan: the issue had the label SECOND when it was approved. The workflow decides by the same event which plan the run uses."""
    waiting = sorted((item for item in pages("issues", labels=f"{SUGGESTION},{APPROVED}", state="open") if "pull_request" not in item), key=lambda item: item["number"])
    if not waiting:
        return []
    yesterday = since()
    used = sum(by_bot(item) and (item["body"] or "").startswith(START) and item["created_at"] >= yesterday for item in pages("issues/comments", 100, since=yesterday))
    picked = []
    for issue in waiting:
        number = issue["number"]
        free = second_plan and SECOND in {label["name"] for label in issue["labels"]}
        try:
            approved, refusal = approval(issue)
            if refusal:
                comment(number, f"This was not started: {refusal}. The label `{AGAIN}` starts a new check, and after that it can be approved.")
                set_state(number, None)
            elif not free and used >= APPS_PER_DAY:
                if number == event_number:
                    comment(number, f"Approved. Today's limit of {APPS_PER_DAY} applications is reached, so this one starts automatically on one of the next days.")
            else:
                # The comment counts for the limit, so it must be there before anything is used.
                used += not free
                comment(number, f"{START_SECOND if free else START}\nApproved. We now build and start [{approved['repo']}](https://github.com/{approved['repo']}) in an isolated container and write its "
                                "catalog entry. This can take a few hours.")
                set_state(number, ADDING)
                picked.append({"issue": number, **approved})
        except Failed as error:  # one issue must not stop the others. It keeps its label and is tried again with the next run
            print(f"issue {number}: not now: {error}", file=sys.stderr)
    return picked


def prepare(picked, state):
    for item in picked:
        data = api(f"repos/{item['repo']}")
        if not data or data["full_name"].lower() != item["repo"].lower():
            state.put(repo_key(item), "gone", {})
            continue
        key, found, problem, _ = vet(data)
        if in_catalog(key) or has_candidate(key, item["commit"]):
            continue
        state.put(key, "found", {**found, "commit": item["commit"], "picked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **({"rejected": problem} if problem else {})})


def repo_key(item):
    return item["repo"].replace("/", "--").lower()


def has_candidate(key, commit, catalog=None):
    path = Path(catalog or Path(__file__).resolve().parents[1] / "catalog") / "candidates" / f"{key}.json"
    return path.is_file() and json.loads(path.read_text(encoding="utf-8"))["fields"]["commit"] == commit


def outcome(picked, state, work, catalog):
    """What happened to every picked application, according to the catalog that is about to be pushed."""
    results = []
    for item in picked:
        key, result = repo_key(item), {"status": "open"}
        cards = work / "cards" / key / "result.json"
        written = json.loads(cards.read_text(encoding="utf-8")) if cards.is_file() else {}
        decision = state.rejection(key)
        for folder, status in (("entries", "added"), ("waiting", "waiting")):
            if (Path(catalog) / folder / f"{key}.yml").is_file():  # also if it came from another suggestion
                result = {"status": status}
        if result["status"] == "open" and decision and decision[1] != "check_failed":
            result = {"status": "refused", "problem": {"code": decision[1], "detail": decision[2]}}
        elif result["status"] == "open" and state.get(key, "gone") is not None:
            result = {"status": "refused", "problem": {"code": "gone"}}
        elif result["status"] == "open" and "rejected" in written:
            result = {"status": "refused", "problem": written["rejected"]}
        results.append({"issue": item["issue"], **result})
    return results


def report(picked, results):
    """Returns False if an issue could not be updated."""
    complete = True
    by_issue, run = {item["issue"]: item for item in results}, f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    for item in picked:
        number, repo, result = item["issue"], item["repo"], by_issue.get(item["issue"], {"status": "open"})
        card, label, closed = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/blob/main/catalog/%s/{repo_key(item)}.yml", ADDED, "completed"
        if result["status"] == "added":
            text = f"**{repo} is in the catalog.** Here is [its entry]({card % 'entries'}). Everyone who uses AlreadyBuilt gets it within about an hour. Thank you!"
        elif result["status"] == "waiting":
            text = (f"{repo} works and [its entry]({card % 'waiting'}) is finished. It is published as soon as there is a free place: we limit how many applications "
                    "a category has, and how many could only be built and not started. Thank you!")
        elif result["status"] == "refused":
            text, label, closed = f"We tried {repo}, but cannot add it:\n\n{reason(result['problem'])}\n\nIf this changes, please suggest it again. Thank you!", REFUSED, "not_planned"
        else:
            text, label, closed = f"This was not finished, for example because of a limit or an error on our side ([run]({run})). **For maintainers:** add `{APPROVED}` again to try once more.", PASSED, None
        try:
            comment(number, text)
            set_state(number, label)
            if closed:
                here(f"issues/{number}", "PATCH", {"state": "closed", "state_reason": closed})
        except Failed as error:
            print(f"::error::Issue {number} was not updated: {error}")
            complete = False
    return complete


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("look", "assess", "answer", "pick", "prepare", "ids", "outcome", "report"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--catalog", type=Path)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    answer_path, results_path = args.work / "suggestion.json", args.work / "results.json"
    read = lambda path, default: json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default
    write = lambda path, data: path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    event = read(Path(os.environ.get("GITHUB_EVENT_PATH") or "-"), {})
    picked = json.loads(os.environ.get("PICKED") or "[]")

    if args.command == "answer":
        post_answer(event["issue"]["number"], read(answer_path, {"status": "failed"}))
    elif args.command == "pick":
        issue = event.get("issue") or {}
        print("picked=" + json.dumps(pick(issue.get("number"), SECOND in {label["name"] for label in issue.get("labels") or []})))
    elif args.command == "report":
        return 0 if report(picked, read(results_path, [])) else 1
    else:
        import collect
        state = collect.State(args.work)
        if args.command == "look":
            answer, key, found = look(event)
            write(answer_path, {**answer, "id": key})
            if key:
                state.put(key, "found", {**found, "picked_at": collect.now()})
            print(f"go={'true' if key else 'false'}")
        elif args.command == "assess":
            answer = read(answer_path, None)
            write(answer_path, assess(answer, state, answer["id"]))
        elif args.command == "prepare":
            prepare(picked, state)
        elif args.command == "ids":
            print("ids=" + ",".join(key for item in picked if has_candidate(key := repo_key(item), item["commit"], args.catalog)
                                    and not any((args.catalog / folder / f"{key}.yml").is_file() for folder in ("entries", "waiting"))))
        else:
            write(results_path, outcome(picked, state, args.work, args.catalog))
    return 0


if __name__ == "__main__":
    sys.exit(main())
