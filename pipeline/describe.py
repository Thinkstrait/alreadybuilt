"""Write the catalog cards with a model and verify them with another one.

    python3 pipeline/describe.py fetch --limit 40       download the pinned commit of candidates that have no card yet
    python3 pipeline/describe.py write                  write, check and audit their cards (needs the Claude login)
    python3 pipeline/describe.py finish                 add the cards to the catalog and the failed ones to rejected.jsonl
    python3 pipeline/describe.py fetch-sample --count 30 --seed 1      pick finished cards by chance and download their code
    python3 pipeline/describe.py sample                 audit them from scratch, without the earlier results
    python3 pipeline/describe.py report --out FILE      write what the sample audit found

Every answer of a model is a file in WORK/cards/<id> or WORK/sample/<id>. A command that is started again uses the answers that are there.
"""
import argparse
import hashlib
import json
import random
import re
import secrets
import shutil
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import copyable  # noqa: E402
import entries  # noqa: E402
import llm  # noqa: E402
import translations  # noqa: E402
import validate  # noqa: E402
from code_view import CodeView  # noqa: E402
from sandbox import SERVICES  # noqa: E402

PROMPTS = Path(__file__).parent / "prompts"
PROMPT_VERSION = 6
VERIFIER = "claude-opus-5-6"
MARK = re.compile(r"-[0-9a-f]{12}\b")
MIN_NOTICED = 0.9  # of the false statements in a sample
MIN_SAMPLE = 30
RULE_FIXES = 5  # answers in a row that may break a rule of validate.py
LAST_WORD = "This is the last correction. Now follow the auditor, also where you disagree."
TIMEOUT = 1800
WORKERS = 8
BUILD_SHARE = 0.15  # of the catalog (6.5)
MIN_SUPPORTED = 0.95
LISTS = ("features", "not_included", "structure", "customize", "known_issues")
VERDICTS = ("supported", "partial", "unsupported", "cannot_tell")
WAITING = "waiting"
LOG = "card-log.jsonl"


@dataclass(frozen=True)
class Method:
    """How much a card may cost. The rules for what counts as confirmed are the same in all methods."""
    writer: str
    view: dict = field(default_factory=dict)  # limits of CodeView
    chooser: str | None = None  # picks the files of a large repository, None for the model that asks
    delete_first: int = 0  # up to this many unconfirmed statements are deleted at once instead of being corrected
    corrections: int = 2  # rounds after an audit
    looks: int = 2  # how often an auditor that cannot tell gets more code
    short_audits: bool = False  # the auditor sees no README, which is no proof anyway, and a repeated audit only a third of the code


METHODS = {"full": Method("claude-fable-5-2"),
           "light": Method("claude-sonnet-5-6", {"budget": 100_000, "listing": 20_000}, "claude-sonnet-5-6", 3, 3, 1, True)}
FULL = METHODS["full"]


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def one_line(text, limit):
    """Text of a model for public files and logs, without anything that GitHub would read as a command."""
    return " ".join(text.split()).replace("::", ": :").replace("##[", "# [")[:limit]


class Steps:
    """Answers that are kept, so that nothing is asked twice."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def get(self, name):
        path = self.folder / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def put(self, name, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f"{name}.tmp"
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self.folder / f"{name}.json")

    def ask(self, name, prompt, question, schema, model, effort):
        system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
        # An old answer counts only for exactly the same question. The random marks differ every time.
        asked = digest(system, MARK.sub("-", question), schema, model, effort)
        if (kept := self.get(name)) is None or kept["asked"] != asked:
            for attempt in (1, 2):
                try:
                    answer, usage = llm.ask(system, question, schema, model, effort, TIMEOUT)
                    break
                except llm.NoAnswer:
                    if attempt == 2:
                        raise
            if not any(used.startswith(model) for used in usage):
                raise llm.NoAnswer(f"{', '.join(usage)} answered instead of {model}")
            kept = {"asked": asked, "answer": answer, "usage": usage}
            self.put(name, kept)
        return kept["answer"]

    def usage(self):
        total = {}
        for path in sorted(self.folder.glob("*.json")):
            for model, row in json.loads(path.read_text(encoding="utf-8")).get("usage", {}).items():
                total.setdefault(model, Counter()).update(row)
        return {model: {name: round(value, 5) for name, value in row.items()} for model, row in total.items()}


# --- questions ------------------------------------------------------------------------------------------------------------------

def block(name, mark, text):
    return f"<{name}-{mark}>\n{text}\n</{name}-{mark}>"


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


TEXT = {"type": "string"}
LOOK_AT = object_schema(files={"type": "array", "items": TEXT}, searches={"type": "array", "items": TEXT})


def overview(view, readme=True):
    """What the models see of the whole repository, with how complete each translation is. File names alone made them guess."""
    return "\n\n".join(filter(None, [view.overview(readme=readme), translations.table(view.texts)]))


def record(candidate):
    """What the pipeline knows from building and starting the application."""
    recipe = candidate["recipe"]
    facts = {"category chosen before the code was read": candidate["category"], "type chosen before the code was read": candidate["app_type"],
             "how it was checked": recipe["verify"], "notes": candidate["notes"], "result": candidate["check"], "text of the first page": candidate["page_text"],
             "servers next to it": recipe["services"], "variables in the test": recipe["env"], "files created for the test": recipe["config_files"],
             **{name: candidate["fields"][name] for name in ("requires", "setup", "build", "run", "test", "open", "verification", "main_language")}}
    return json.dumps(facts, ensure_ascii=False, indent=1)[:15_000]


def code_for(steps, name, view, task, model, first=(), mark=None, method=FULL, budget=None):
    """The code blocks of a question. For a large repository the model first says what it wants to read."""
    if view.complete and not budget:
        return view.read(view.source)[0], ""
    question = "\n\n".join([block("repository", mark, view.overview()), task, f"Limit: {budget or view.budget} characters in all files together."])
    wanted = steps.ask(f"{name}-choose", "choose", question, LOOK_AT, method.chooser or model, "low")
    return view.read([*first, *wanted["files"]], budget)[0], view.search(wanted["searches"])


def allowed_length(candidate):
    """How many characters the model may use in each group of fields, after what the pipeline writes there."""
    known = {**candidate["fields"], "known_issues": service_note(candidate)}
    result = {}
    for tier, limit in validate.MAX_TOKENS.items():
        rest = int(limit * entries.CHARS_PER_TOKEN) - len(entries.dump(entries.tier(known, tier)))
        result[tier] = (rest, [name for name in entries.fields(tier, "llm")])
    return result


def service_note(candidate):
    """The commands of a card come from a test container, so the card must say which server they expect."""
    services = candidate["fields"]["backing_services"]
    if not services:
        return []
    text = f"The commands were tested with {' and '.join(services)} at 127.0.0.1"
    if named := [name for name in services if SERVICES[name]["env"]]:
        users = "users app and root" if {"mysql", "mariadb"} & set(named) else "user app"
        text += f", {'' if len(named) == len(services) else ' and '.join(named) + ' with '}{users}, password app"
    return [text + ". Use your own values."]


def limits_text(candidate):
    lines = ["Length limits in characters, counting the field names, the file paths and all fields of a group together:"]
    for rest, names in allowed_length(candidate).values():
        lines.append(f"- {', '.join(names)}: {int(rest * 0.95)}")
    lines.append(f"stack must contain {usual_name(candidate['fields']['main_language'])}.")
    if None in (candidate["fields"]["port"], candidate["fields"]["open"]):
        lines.append("app_type must not be web or api, because the application was not checked through a port. Pick what describes it best among the others.")
    return "\n".join(lines)


def writer_schema():
    return object_schema(is_application={"type": "boolean"}, reason=TEXT, card=entries.writer_schema(entries.load_categories()))


def usual_name(technology):
    return validate.STACK_NAMES.get(technology, technology)


def finished(candidate, card, model, verifier):
    """The whole entry: the fields of the model and those of the pipeline."""
    fields = candidate["fields"]
    written = {name: card[name] for name in entries.fields(writer="llm")}
    written["stack"] = list(dict.fromkeys(map(usual_name, written["stack"])))
    written["known_issues"] = [*service_note(candidate), *written["known_issues"]]
    # The license file that is copied still has the whole line. The public catalog needs no address of a person.
    copyright_line = fields["copyright"] and validate.without_contact(fields["copyright"])
    return {**written, **fields, "main_language": usual_name(fields["main_language"]), "copyright": copyright_line, "generated_by": {"model": model, "prompt_version": PROMPT_VERSION, "verifier_model": verifier}}


def problems(entry, view, categories):
    found = validate.check_entry(entry, categories, repo=view.root)
    paths = [*(path for item in entry["features"] for path in item["evidence"]), *(item["path"] for item in entry["structure"]),
             *(item["where"] for item in entry["customize"])]
    return found + [f"{path} belongs to a coding agent or an editor and is not copied" for path in paths if copyable.is_agent_file(path)]


# --- claims ---------------------------------------------------------------------------------------------------------------------

def claims(card, evidence=True):
    """Every statement that a model wrote, as {place in the card: sentence}."""
    named, allowed = lambda items: ", ".join(items) or "none", entries.SCHEMA["properties"]
    found = {"name": f"Name of the application, and nothing else: {card['name']}",
             "keywords": f"Words that somebody could type who looks for such an application: {named(card['keywords'])}",
             "description": card["description"], "category": f"Of the categories in the list, the best one is {card['category']}",
             "app_type": f"Type of program: {card['app_type']} (possible: {', '.join(allowed['app_type']['enum'])})",
             "stack": f"Main technologies: {named(card['stack'])}", "good_for": f"Suits: {card['good_for']}", "not_for": f"Does not suit: {card['not_for']}",
             "data_model": f"Main stored entities: {named(card['data_model'])}",
             "auth": f"How users or clients sign in to it: {named(card['auth'])} (possible: {', '.join(allowed['auth']['items']['enum'])})",
             "external_services": f"Accounts at other companies that it needs in order to work: {named(card['external_services'])}",
             "ui_languages": f"Languages of the interface: {named(card['ui_languages'])}"}
    for index, item in enumerate(card["features"]):
        found[f"features[{index}]"] = item["text"] + (f" (files: {', '.join(item['evidence'])})" if evidence else "")
    for index, text in enumerate(card["not_included"]):
        found[f"not_included[{index}]"] = f"The code does not have: {text}"
    for index, item in enumerate(card["structure"]):
        found[f"structure[{index}]"] = f"{item['path']} is: {item['role']}"
    for index, item in enumerate(card["customize"]):
        found[f"customize[{index}]"] = f"To change \"{item['what']}\", edit {item['where']}"
    for index, text in enumerate(card["known_issues"]):
        found[f"known_issues[{index}]"] = f"Known issue: {text}"
    return found


def judge(steps, name, prompt, view, candidate, asked, model, effort, first=(), method=FULL, again=False):
    """{place: {"verdict", "reason"}} for every claim that was asked. again: a few claims after a correction."""
    mark = secrets.token_hex(6)
    ids = {f"c{number}": place for number, place in enumerate(asked, 1)}
    listed = block("claims", mark, "\n".join(f"{key}: {asked[place]}" for key, place in ids.items()))
    if "category" in asked:
        listed += "\n\nThe list of categories. Each one also covers applications that do only a part of its description:\n" + "\n".join(
            f"- {name}: {meaning}" for name, meaning in entries.load_categories().items())
    budget = view.budget // 3 if again and method.short_audits else None
    code, found = code_for(steps, name, view, listed + "\n\nThe task is to check these claims against the code.", model, first, mark, method, budget)
    verdicts, everything = {}, view.complete and not budget
    schema = object_schema(verdicts={"type": "array", "items": object_schema(id=TEXT, verdict={"type": "string", "enum": list(VERDICTS)}, reason=TEXT)},
                           look_at=LOOK_AT)
    for number in range(method.looks + 1):
        readme = not method.short_audits
        shown = overview(view, readme) if "ui_languages" in asked else view.overview(readme=readme)
        parts = [block("repository", mark, shown), block("code", mark, code)]
        parts += [block("searches", mark, found)] if found else []
        parts += [block("record", mark, record(candidate)), listed]
        parts += ["All source code is shown above." if everything else "Only a part of the code is shown. The searches covered all files."]
        parts += [f"Judge only these ids now: {', '.join(key for key, place in ids.items() if place not in verdicts)}."] if number else []
        answer = steps.ask(f"{name}-{number}", prompt, "\n\n".join(parts), schema, model, effort)
        given = {}
        for row in sorted(answer["verdicts"], key=lambda row: VERDICTS.index(row["verdict"])):  # of two verdicts for one claim, the worse one counts
            if row["id"] in ids:
                given[ids[row["id"]]] = {"verdict": row["verdict"], "reason": one_line(row["reason"], 400)}
        verdicts |= {place: row for place, row in given.items() if place not in verdicts and row["verdict"] != "cannot_tell"}
        missing = [place for place in asked if place not in verdicts]
        if not missing:
            break
        if more := view.read(answer["look_at"]["files"], view.budget // 2)[0]:
            code, everything = more, False
        found = view.search(answer["look_at"]["searches"])
    return {place: verdicts.get(place, {"verdict": "cannot_tell", "reason": "the auditor could not decide"}) for place in asked}


# --- one card -------------------------------------------------------------------------------------------------------------------

def describe(steps, candidate, view, writer, verifier, method=FULL):
    """{"card": entry} or {"rejected": ...}, with numbers for the report."""
    categories, schema, mark = entries.load_categories(), writer_schema(), secrets.token_hex(6)
    code, found = code_for(steps, "write", view, "The task is to write a catalog entry: what the application does, what it lacks, how it is built and where to change it.",
                           writer, mark=mark, method=method)
    material = [block("repository", mark, overview(view)), block("code", mark, code)]
    material += [block("searches", mark, found)] if found else []
    material += [block("record", mark, record(candidate)), limits_text(candidate)]
    approved, history, previous = {}, [], None

    def write(name, complaints, effort, files=()):
        nonlocal previous
        for number in range(RULE_FIXES):
            parts = list(material)
            if complaints:
                # A correction needs only the files that it is about, not the whole code again.
                parts = [block("repository", mark, overview(view)), block("code", mark, view.read(files, view.budget // 3)[0]), *material[-2:]]
                parts += ["Your last answer:\n" + json.dumps(previous, ensure_ascii=False),
                          "Correct only what is wrong with it and keep the rest word for word. Do not add new statements unless a list became too short:\n- "
                          + "\n- ".join(complaints)]
            answer = steps.ask(f"{name}-{number}", "card", "\n\n".join([*parts, "Write the entry."]), schema, writer, effort)
            if not answer["is_application"]:
                if len(answer["reason"].split()) >= collect.recipes.MIN_REASON_WORDS:
                    return None, collect.rejected("not_an_application", one_line(answer["reason"], 300))
                complaints, previous = ["reason must be a full sentence"], answer
                continue
            entry = finished(candidate, answer["card"], writer, verifier)
            complaints, previous = problems(entry, view, categories), answer
            if not complaints:
                return entry, None
        return None, collect.rejected("card_failed", f"{RULE_FIXES} answers broke a rule: {'; '.join(complaints)[:200]}")

    entry, refusal = write("write", [], "high")
    result = {"claims": 0, "first_round": {}, "rounds": 0}
    for number in range(method.corrections + 1):
        if refusal:
            return {**result, **refusal}
        # The note about servers is written by this program from facts, so it needs no audit.
        own = len(service_note(candidate))
        stated = claims({**entry, "known_issues": entry["known_issues"][own:]})
        asked = {place: text for place, text in stated.items() if text not in approved}
        if asked:
            cited = [path for item in entry["features"] for path in item["evidence"]] + [item["where"] for item in entry["customize"]]
            verdicts = judge(steps, f"audit-{number}", "audit", view, candidate, asked, verifier, "medium", cited, method, number > 0)
            approved |= {asked[place]: True for place, row in verdicts.items() if row["verdict"] == "supported"}
        else:
            verdicts = {}
        wrong = {place: row for place, row in verdicts.items() if row["verdict"] != "supported"}
        history.append(dict(Counter(row["verdict"] for row in verdicts.values())))
        result |= {"claims": len(stated), "first_round": history[0], "rounds": number}
        if not wrong:
            return {**result, "removed": 0, "card": entry}
        if len(wrong) <= method.delete_first and "card" in (shorter := without(entry, wrong, own, view, categories)):
            return {**result, "objections": objections(stated, wrong), **shorter}
        if number < method.corrections:
            complaints = [f"{place}: \"{stated[place]}\" is {row['verdict']}. {row['reason']}" for place, row in wrong.items()]
            about = " ".join(complaints)
            files = [key for key in view.source if key in about]
            entry, refusal = write(f"correct-{number + 1}", ["Rewrite or delete these statements, which an auditor did not confirm.", *complaints, LAST_WORD if number + 1 == method.corrections else
                                                             "If the code proves the auditor wrong, make the statement clearer instead."], "medium", files)
    return {**result, "objections": objections(stated, wrong), **without(entry, wrong, own, view, categories)}


def objections(stated, wrong):
    return [f"{place}: {one_line(stated[place], 200)} | {row['verdict']}: {row['reason'][:300]}" for place, row in wrong.items()]


def without(entry, wrong, own, view, categories):
    """Delete what is not confirmed. Deleting adds no new statement, so no further audit is needed."""
    entry = json.loads(json.dumps(entry))
    fixed = [place for place in wrong if "[" not in place]
    for name in LISTS:
        shift = own if name == "known_issues" else 0
        bad = {int(place[len(name) + 1:-1]) + shift for place in wrong if place.startswith(f"{name}[")}
        entry[name] = [item for index, item in enumerate(entry[name]) if index not in bad]
    left = problems(entry, view, categories) if not fixed else [f"{place} is not confirmed" for place in fixed]
    if left:
        return collect.rejected("card_failed", f"not confirmed after the corrections: {'; '.join(left)[:200]}")
    return {"removed": len(wrong), "card": entry}


# --- commands -------------------------------------------------------------------------------------------------------------------

def folders(catalog):
    return catalog / "candidates", catalog / "entries", catalog / WAITING


def load_candidate(catalog, key):
    return json.loads((catalog / "candidates" / f"{key}.json").read_text(encoding="utf-8"))


def fetch(work, candidate):
    """The pinned commit, without its history. Git runs no code from the repository."""
    target = work / "src" / candidate["fields"]["id"]
    if target.is_dir():
        return
    partial = work / "src" / f".{candidate['fields']['id']}.part"
    collect.checkout(candidate["fields"]["source"].removeprefix("https://github.com/"), partial, candidate["fields"]["commit"])
    shutil.rmtree(partial / ".git")
    partial.rename(target)


def fetch_all(work, catalog, keys):
    def one(key):
        try:
            fetch(work, load_candidate(catalog, key))
        except collect.NotNow as error:
            collect.say(f"{key}: not now: {error}")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, keys))


def in_parallel(keys, work_on):
    """Run work_on for every key. Returns False if the plan limit stopped it."""
    stopped = []

    def guarded(key):
        if stopped:
            return
        try:
            collect.say(f"{key}: {work_on(key)}")
        except llm.LimitReached as error:
            stopped.append(str(error))
        except Exception as error:  # one strange repository must not stop the others
            collect.say(f"{key}: not now: {type(error).__name__} {str(error)[:300]}")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(guarded, keys))
    if stopped:
        collect.say(f"stopped, start again later: {stopped[0]}")
    return not stopped


def fetched(work):
    return sorted(path.name for path in (work / "src").iterdir() if not path.name.startswith(".")) if (work / "src").is_dir() else []


def write_all(work, catalog, writer, verifier, method=FULL):
    def work_on(key):
        steps, candidate = Steps(work / "cards" / key), load_candidate(catalog, key)
        basis = digest(candidate, writer, verifier, PROMPT_VERSION, *([] if method == FULL else [repr(method)]))
        if (steps.get("result") or {}).get("basis") != basis:
            result = describe(steps, candidate, CodeView(work / "src" / key, **method.view), writer, verifier, method)
            steps.put("result", {**result, "basis": basis, "commit": candidate["fields"]["commit"], "decided_at": date.today().isoformat(), "tokens": steps.usage()})
        result = steps.get("result")
        for line in result.get("objections", []):
            collect.say(f"    {key} {line}")
        return f"{result['rejected']['code']}: {result['rejected']['detail']}" if "rejected" in result else (
            f"card with {result['claims']} claims, first audit {result['first_round']}, {result['rounds']} corrections, {result['removed']} removed")

    done = in_parallel(fetched(work), work_on)
    show_cost(work)
    return done


def show_cost(work):
    """Which kind of question the tokens went to, so that a method can be improved."""
    kinds = {}
    for path in (work / "cards").glob("*/*.json"):
        for model, row in json.loads(path.read_text(encoding="utf-8")).get("usage", {}).items():
            kinds.setdefault((path.stem, model), Counter()).update({"questions": 1, "input": row["input"], "output": row["output"], "usd": row["list_price_usd"]})
    for (kind, model), row in sorted(kinds.items(), key=lambda item: -item[1]["usd"]):
        collect.say(f"cost of {kind} with {model}: {row['questions']} questions, {row['input']} in, {row['output']} out, ${row['usd']:.2f}")


def publish(catalog):
    """Move waiting cards into the catalog as far as the shares allow: 15% only built, and validate.category_limit."""
    _, live, waiting = folders(catalog)
    read = lambda folder: [entries.load(path) for path in sorted(folder.glob("*.yml"))]
    published, held = read(live), read(waiting)
    kinds, used = Counter(entry["verification"] for entry in published), Counter(entry["category"] for entry in published)
    # Rejecting an application that ran can push the others above the share. Then the least known go back.
    for entry in sorted((entry for entry in published if entry["verification"] == "build"), key=lambda entry: entry["stars"]):
        if kinds["build"] <= BUILD_SHARE * kinds.total():
            break
        kinds["build"] -= 1
        used[entry["category"]] -= 1
        held.append(entry)
        (live / f"{entry['id']}.yml").replace(waiting / f"{entry['id']}.yml")
    # Applications that really ran come first, then those from the emptiest categories.
    while held:
        held.sort(key=lambda entry: (entry["verification"] == "build", used[entry["category"]], -entry["stars"], entry["id"]))
        chosen = next((entry for entry in held if used[entry["category"]] < validate.category_limit(kinds.total() + 1) and (
            entry["verification"] == "run" or kinds["build"] + 1 <= BUILD_SHARE * (kinds.total() + 1))), None)
        if chosen is None:
            break
        held.remove(chosen)
        kinds[chosen["verification"]] += 1
        used[chosen["category"]] += 1
        (waiting / f"{chosen['id']}.yml").replace(live / f"{chosen['id']}.yml")
    return kinds.total(), len(held)


def finish(work, catalog):
    candidates, live, waiting = folders(catalog)
    for folder in (live, waiting):
        folder.mkdir(parents=True, exist_ok=True)
    rejected_path, log_path = catalog / "rejected.jsonl", catalog / LOG
    read = lambda path: {json.loads(line)["id"]: line for line in path.read_text(encoding="utf-8").splitlines() if line} if path.is_file() else {}
    rejected, log = read(rejected_path), read(log_path)
    for folder in sorted((work / "cards").iterdir()) if (work / "cards").is_dir() else []:
        key, result = folder.name, Steps(folder).get("result")
        if not result or not (candidates / f"{key}.json").is_file():
            continue
        candidate = load_candidate(catalog, key)
        if candidate["fields"]["commit"] != result["commit"]:
            collect.say(f"{key}: the candidate has another commit now, its card is not used")
            continue
        log[key] = json.dumps({"id": key, **{name: value for name, value in result.items() if name not in ("card", "rejected", "basis")},
                               "result": "card" if "card" in result else result["rejected"]["code"]}, ensure_ascii=False)
        for place in (live, waiting):
            (place / f"{key}.yml").unlink(missing_ok=True)
        if "card" in result:
            (waiting / f"{key}.yml").write_text(entries.dump(result["card"]), encoding="utf-8")
        else:
            (candidates / f"{key}.json").unlink()
            rejected[key] = json.dumps({"id": key, "stage": "describe", **result["rejected"], "commit": result["commit"], "category_hint": candidate["category"],
                                        "language": candidate["fields"]["main_language"], "stars": candidate["fields"]["stars"],
                                        "decided_at": result["decided_at"]}, ensure_ascii=False)
    for path, lines in ((rejected_path, rejected), (log_path, log)):
        path.write_text("".join(lines[key] + "\n" for key in sorted(lines)), encoding="utf-8")
    collect.say("%d cards are in the catalog, %d wait for more applications that really ran or for a free category" % publish(catalog))


# --- sample audit ---------------------------------------------------------------------------------------------------------------

def pick_sample(catalog, count, seed):
    keys = sorted(path.stem for folder in folders(catalog)[1:] for path in folder.glob("*.yml"))
    return sorted(random.Random(seed).sample(keys, min(count, len(keys))))


def load_card(catalog, key):
    return entries.load(next(path for folder in folders(catalog)[1:] if (path := folder / f"{key}.yml").is_file()))


def with_decoys(card, others, chance):
    """(claims, places that are false on purpose). They show whether the auditor notices false statements at all."""
    own = {item["text"].lower() for item in card["features"]}
    asked, false = claims(card, evidence=False), {}
    foreign = [item["text"] for other in others if other["category"] != card["category"] and other["app_type"] != card["app_type"] for item in other["features"]
               if item["text"].lower() not in own]
    for number, text in enumerate(chance.sample(foreign, min(2, len(foreign)))):
        false[f"decoy[{number}]"] = text
    place = chance.choice([name for name in asked if name.startswith("features[")])
    false["decoy[missing]"] = f"The code does not have: {asked.pop(place)}"
    mixed = [*asked.items(), *false.items()]
    chance.shuffle(mixed)
    return dict(mixed), set(false)


def sample_all(work, catalog, model, seed):
    keys = json.loads((work / "sample.json").read_text(encoding="utf-8"))["ids"]
    cards = {key: load_card(catalog, key) for key in keys}

    def work_on(key):
        steps, candidate = Steps(work / "sample" / key), load_candidate(catalog, key)
        others = [card for other, card in cards.items() if other != key]
        asked, false = with_decoys(cards[key], others, random.Random(f"{seed} {key}"))
        basis = digest(asked, candidate, model)
        if (steps.get("result") or {}).get("basis") != basis:
            verdicts = judge(steps, "sample", "sample", CodeView(work / "src" / key), candidate, asked, model, "high")
            steps.put("result", {"basis": basis, "asked": asked, "false": sorted(false), "verdicts": verdicts, "tokens": steps.usage()})
        rows = steps.get("result")
        return dict(Counter(row["verdict"] for place, row in rows["verdicts"].items() if place not in rows["false"]))

    return in_parallel(keys, work_on)


def report(work, model, seed):
    """Numbers over all claims of the sample. A claim that is only partly right counts as not supported."""
    keys = json.loads((work / "sample.json").read_text(encoding="utf-8"))["ids"]
    kinds, decoys, objections, tokens, done = {}, Counter(), [], Counter(), []
    for key in keys:
        if not (result := Steps(work / "sample" / key).get("result")):
            continue
        done.append(key)
        for row in result["tokens"].values():
            tokens.update(row)
        for place, row in result["verdicts"].items():
            if place in result["false"]:
                decoys["noticed" if row["verdict"] in ("partial", "unsupported") else "missed"] += 1
                continue
            kinds.setdefault(place.split("[")[0], Counter())[row["verdict"]] += 1
            if row["verdict"] != "supported":
                objections.append({"id": key, "place": place, "claim": result["asked"][place], **row})
    total = sum(kinds.values(), Counter())
    noticed, by_chance = decoys["noticed"] / max(1, decoys.total()), json.loads((work / "sample.json").read_text(encoding="utf-8"))["by_chance"]
    share = lambda counts: round(counts["supported"] / counts.total(), 4) if counts.total() else None
    return {"date": date.today().isoformat(), "model": model, "seed": seed, "picked_by_chance": by_chance, "cards": done, "open": sorted(set(keys) - set(done)), "claims": total.total(),
            "verdicts": dict(total), "supported_share": share(total), "features_supported_share": share(kinds.get("features", Counter())),
            "passed": by_chance and len(done) == len(keys) >= MIN_SAMPLE and noticed >= MIN_NOTICED and share(total) >= MIN_SUPPORTED and share(kinds["features"]) >= MIN_SUPPORTED,
            "by_field": {name: dict(counts) for name, counts in sorted(kinds.items())}, "false_claims_added": dict(decoys),
            "tokens": {name: round(value, 5) for name, value in tokens.items()}, "objections": objections}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("fetch", "write", "finish", "fetch-sample", "sample", "report"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--catalog", type=Path, default=entries.ROOT / "catalog")
    parser.add_argument("--only", default="", help="only these ids, separated by commas. For fetch, also if they have a card")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--method", choices=METHODS, default="light")
    parser.add_argument("--writer", default="", help="another writer than the one of the method")
    parser.add_argument("--verifier", default=VERIFIER)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    method = METHODS[args.method]
    writer = args.writer or method.writer
    if writer == args.verifier:
        parser.error("the verifier must be a different model")
    args.work.mkdir(parents=True, exist_ok=True)
    only = [key for key in args.only.replace(" ", "").split(",") if key]
    if args.command == "fetch":
        candidates, live, waiting = folders(args.catalog)
        have = {path.stem for folder in (live, waiting) for path in folder.glob("*.yml")}
        keys = only or [path.stem for path in sorted(candidates.glob("*.json")) if path.stem not in have][:args.limit]
        fetch_all(args.work, args.catalog, keys)
    elif args.command == "write":
        return 0 if write_all(args.work, args.catalog, writer, args.verifier, method) else 1
    elif args.command == "finish":
        finish(args.work, args.catalog)
    elif args.command == "fetch-sample":
        keys = only or pick_sample(args.catalog, args.count, args.seed)
        (args.work / "sample.json").write_text(json.dumps({"ids": keys, "by_chance": not only}), encoding="utf-8")
        fetch_all(args.work, args.catalog, keys)
    elif args.command == "sample":
        return 0 if sample_all(args.work, args.catalog, args.verifier, args.seed) else 1
    else:
        text = json.dumps(report(args.work, args.verifier, args.seed), ensure_ascii=False, indent=1)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text + "\n", encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
