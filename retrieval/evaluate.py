"""Retrieval quality test (section 8 of docs/SPEC.md). README.md in this folder has the definitions and the order of the steps.

    python3 retrieval/evaluate.py write                 write the requests, without seeing any application
    python3 retrieval/evaluate.py query  --split dev    turn requests into search_apps calls, as an agent with the skill would
    python3 retrieval/evaluate.py pick   --split dev    let a model name candidates from a list of the whole catalog
    python3 retrieval/evaluate.py pool   --split dev    join the candidates of all search methods
    python3 retrieval/evaluate.py judge  --split dev    grade the candidates, and a fifth of the requests with a second model
    python3 retrieval/evaluate.py score  --split dev    calculate the metrics

write, query, pick and judge ask Claude and need its login. Every answer is saved at once, so a stopped step continues.
"""
import argparse
import json
import random
import re
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import entries  # noqa: E402
import llm  # noqa: E402

PROMPTS = Path(__file__).resolve().parent / "prompts"
WRITER, AGENT, PICKER, JUDGE, SECOND = "claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-6", "claude-fable-5-2"
POOL_DEPTH = 20
SUITABLE = 2  # the lowest grade of a suitable application
SHOWN = 5
LIMITS = {"recall_at_5": 0.85, "first_result": 0.65, "no_match": 0.80, "average_tokens": 700}
PEOPLE = [
    "owner of a small shop", "school teacher", "university student with a course project", "freelancer with several clients",
    "volunteer who runs a non-profit association", "software developer who hosts tools at home", "person who makes games as a hobby",
    "office manager of a small medical practice", "system administrator in a mid-sized company", "person who makes videos and podcasts",
    "planner in a small factory with a warehouse", "researcher who works with data", "parent who organizes a household",
    "organizer of a sports club and local events", "founder who wants to try out a business idea",
]


class Store:
    """JSON files of one split. Each answer is written at once."""

    def __init__(self, data, split):
        self.folder, self.lock = Path(data) / split, threading.Lock()

    def read(self, name):
        path = self.folder / f"{name}.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def put(self, name, key, value):
        with self.lock:
            self.write(name, {**self.read(name), key: value})

    def write(self, name, content):
        self.folder.mkdir(parents=True, exist_ok=True)
        ordered = dict(sorted(content.items()))
        # Other threads read while this one writes, so the file is replaced in one step.
        new = self.folder / f"{name}.json.new"
        new.write_text(json.dumps(ordered, indent=1, ensure_ascii=False) + "\n")
        new.replace(self.folder / f"{name}.json")

    def count(self, step, used):
        with self.lock:
            usage = self.read("usage")
            for model, row in used.items():
                total = usage.setdefault(step, {}).setdefault(model, {})
                for key, value in row.items():
                    total[key] = round(total.get(key, 0) + value, 5)
            self.write("usage", usage)


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def list_schema(item):
    return object_schema(items={"type": "array", "items": item})


TEXT = {"type": "string"}


def ask(store, step, check, *args, **options):
    """The answer of the model after check() accepted it. A useless answer is asked again twice."""
    for attempt in range(3):
        try:
            answer, used = llm.ask(*args, **options)
            store.count(step, used)
            return check(answer)
        except (llm.NoAnswer, ValueError) as error:
            print(f"{step}: attempt {attempt + 1} failed: {error}", flush=True)
    raise llm.NoAnswer(f"{step}: no usable answer in three attempts")


def in_parallel(work, jobs, workers=4):
    """Run work(job) for all jobs. After the plan limit nothing new starts. Exits with 1 if something is missing."""
    stopped, failed = threading.Event(), []

    def run(job):
        if stopped.is_set():
            failed.append(job)
            return
        try:
            work(job)
        except llm.LimitReached as error:
            print(f"::warning::Stopped: {error}", flush=True)
            stopped.set()
            failed.append(job)
        except llm.NoAnswer as error:
            print(f"::warning::{error}", flush=True)
            failed.append(job)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(run, jobs))
    print(f"{len(jobs) - len(failed)} of {len(jobs)} done")
    if failed:
        raise SystemExit(1)


# The requests

def plan():
    """Ten slots for each person: 45 of 150 are unusual, 20 Turkish, 30 require a technology, and 50 belong to the development set."""
    for seed in range(10_000):
        chance, slots = random.Random(seed), []
        for number, person in enumerate(PEOPLE):
            dev = {*chance.sample(range(7), 3 if number % 3 == 2 else 2), chance.randrange(7, 10)}
            turkish = set(chance.sample(range(10), 2)) if number % 3 else set()
            technology = set(chance.sample(range(10), 2))
            slots += [{"id": f"r{number * 10 + slot + 1:03}", "person": person, "kind": "unusual" if slot >= 7 else "ordinary",
                       "language": "Turkish" if slot in turkish else "English", "technology": slot in technology,
                       "split": "dev" if slot in dev else "test"} for slot in range(10)]
        dev = [slot for slot in slots if slot["split"] == "dev"]
        if sum(slot["language"] == "Turkish" for slot in dev) == 7 and sum(slot["technology"] for slot in dev) == 10:
            return slots
    raise AssertionError("no plan fits")


def write(data):
    stores = {split: Store(data, split) for split in ("dev", "test")}
    slots, system = plan(), (PROMPTS / "requests.md").read_text()
    for start in range(0, len(slots), 10):
        batch = slots[start:start + 10]
        done = {key: value for store in stores.values() for key, value in store.read("requests").items()}
        if all(slot["id"] in done for slot in batch):
            continue
        lines = [f"{number}. {slot['kind']}, {slot['language']}{', technology' if slot['technology'] else ''}" for number, slot in enumerate(batch, 1)]
        question = "\n".join([f"The person: {batch[0]['person']}", "", "Slots:", *lines, "", "Earlier purposes:",
                              *(f"- {value['purpose']}" for value in done.values())])

        def check(answer):
            if len(answer["items"]) != len(batch):
                raise ValueError("not one item for each slot")
            return answer["items"]

        items = ask(stores["dev"], "write", check, system, question, list_schema(object_schema(purpose=TEXT, request=TEXT)), WRITER, "medium")
        for slot, item in zip(batch, items):
            stores[slot["split"]].put("requests", slot["id"], {key: slot[key] for key in ("person", "kind", "language", "technology")} | item)
        print(f"{start + 10} requests written", flush=True)


def category_plan(database):
    """One slot for each application: its category and kind of program, nothing else about it. A third is for development."""
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    rows = db.execute("SELECT category, app_type FROM apps JOIN apps_fts ON apps.rowid = apps_fts.rowid ORDER BY id").fetchall()
    db.close()
    chance = random.Random(8)
    chance.shuffle(rows)
    dev = set(chance.sample(range(len(rows)), len(rows) // 3))
    return [{"id": f"c{number + 1:03}", "category": category, "app_type": app_type, "split": "dev" if number in dev else "test"}
            for number, (category, app_type) in enumerate(rows)]


def write_by_category(data, database):
    stores = {split: Store(data, split) for split in ("dev", "test")}
    slots, system = category_plan(database), (PROMPTS / "category-requests.md").read_text()
    for start in range(0, len(slots), 10):
        batch = slots[start:start + 10]
        done = {key: value for store in stores.values() for key, value in store.read("requests").items() if value["kind"] == "category"}
        if all(slot["id"] in done for slot in batch):
            continue
        lines = [f"{number}. {slot['category']} (kind of program: {slot['app_type']})" for number, slot in enumerate(batch, 1)]
        question = "\n".join(["Slots:", *lines, "", "Earlier purposes:", *(f"- {value['purpose']}" for value in done.values())])

        def check(answer):
            if len(answer["items"]) != len(batch):
                raise ValueError("not one item for each slot")
            return answer["items"]

        items = ask(stores["dev"], "write", check, system, question, list_schema(object_schema(purpose=TEXT, request=TEXT)), WRITER, "medium")
        for slot, item in zip(batch, items):
            stores[slot["split"]].put("requests", slot["id"], {"kind": "category", "category": slot["category"], "app_type": slot["app_type"],
                                                               "language": "English", "technology": False} | item)
        print(f"{start + len(batch)} requests by category written", flush=True)


# Search calls and candidates

def write_queries(store, tools):
    skill = (ROOT / "plugin/skills/new-app/SKILL.md").read_text()
    system = (PROMPTS / "query.md").read_text().replace("{skill}", skill.strip()).replace("{tools}", Path(tools).read_text().strip())
    types = next(tool for tool in json.loads(Path(tools).read_text()) if tool["name"] == "search_apps")["inputSchema"]["properties"]["app_type"]["enum"]
    schema = object_schema(query=TEXT, stack={"type": "array", "items": TEXT}, app_type={"enum": [*types, None]}, retry_query=TEXT)
    requests, done = store.read("requests"), store.read("queries")

    def work(key):
        store.put("queries", key, ask(store, "query", dict, system, requests[key]["request"], schema, AGENT, "low"))

    in_parallel(work, [key for key in requests if key not in done])


def cards(database):
    """What the judge sees of each application: all that an agent can read before it copies one."""
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    rows = db.execute("SELECT id, search, decide FROM apps ORDER BY id").fetchall()
    db.close()
    return {key: f"{search.strip()}\n{re.sub(r'^id: .*\n', '', decide).strip()}" for key, search, decide in rows}


def pick(store, database):
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    rows = db.execute("SELECT apps.id, category, description, keywords FROM apps JOIN apps_fts ON apps.rowid = apps_fts.rowid ORDER BY id").fetchall()
    db.close()
    known, listing = {row[0] for row in rows}, "\n".join(" | ".join(row) for row in rows)
    requests, done = store.read("requests"), store.read("picks")
    missing = [key for key in requests if key not in done]
    schema = list_schema(object_schema(request=TEXT, ids={"type": "array", "items": TEXT}))

    def work(keys):
        def check(answer):
            found = {item["request"]: [key for key in item["ids"] if key in known][:POOL_DEPTH] for item in answer["items"]}
            if set(found) != set(keys):
                raise ValueError("not one item for each request")
            return found

        question = f"<applications>\n{listing}\n</applications>\n\n" + "\n\n".join(f"Request {key}: {requests[key]['request']}" for key in keys)
        for key, ids in ask(store, "pick", check, (PROMPTS / "pick.md").read_text(), question, schema, PICKER, "low").items():
            store.put("picks", key, " ".join(ids))

    in_parallel(work, [missing[start:start + 10] for start in range(0, len(missing), 10)])


def bm25(db, text):
    """Plain full-text search for any of the words, without weights, stop words or a threshold."""
    words = sorted(set(re.findall(r"[^\W_]+", text.lower())))
    if not words:
        return []
    found = db.execute("SELECT id FROM apps JOIN apps_fts ON apps.rowid = apps_fts.rowid WHERE apps_fts MATCH ? ORDER BY bm25(apps_fts), id LIMIT ?",
                       [" OR ".join(f'"{word}"' for word in words), POOL_DEPTH])
    return [row[0] for row in found]


def pool(store, database, found):
    """found: results of the real server code, from server/e2e/retrieval.mjs. Earlier candidates stay, so the pool only grows."""
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    requests, queries, picks, before = (store.read(name) for name in ("requests", "queries", "picks", "pool"))
    found, result = json.loads(Path(found).read_text()), {}
    for key, request in requests.items():
        methods = {"server": [item["id"] for call in ("deep", "retry_deep") for item in found[key][call]], "picks": picks[key].split(),
                   "query": bm25(db, queries[key]["query"]), "request": bm25(db, request["request"])}
        result[key] = sorted({*before.get(key, "").split(), *(app for apps in methods.values() for app in apps)})
    db.close()
    # One text for each request: in a list, the secret scan takes the line after a name that ends in "api" for a key.
    store.write("pool", {key: " ".join(apps) for key, apps in result.items()})
    print(f"{sum(map(len, result.values()))} candidates for {len(result)} requests")


def judge(store, database):
    texts, requests, candidates = cards(database), store.read("requests"), {key: apps.split() for key, apps in store.read("pool").items()}
    system = (PROMPTS / "judge.md").read_text()
    schema = list_schema(object_schema(id=TEXT, reason=TEXT, grade={"type": "integer", "enum": [0, 1, 2, 3]}))
    ordered = sorted(requests)
    again = {key for keys in in_sets(requests).values() for key in random.Random(8).sample(sorted(keys), len(keys) // 5)}

    def work(job):
        name, model, key = job
        done = store.read(name).get(key, {})
        ids = [app for app in candidates[key] if app not in done]
        random.Random(f"{name} {key}").shuffle(ids)

        def check(answer):
            grades = {item["id"]: item["grade"] for item in answer["items"]}
            if set(grades) != set(ids):
                raise ValueError("not one grade for each candidate")
            return {item["id"]: {"grade": item["grade"], "reason": item["reason"]} for item in answer["items"]}

        question = f"<request>\n{requests[key]['request']}\n</request>\n\n" + "\n\n".join(f"<card>\n{texts[app]}\n</card>" for app in ids)
        store.put(name, key, {**done, **ask(store, name, check, system, question, schema, model, "medium")})

    jobs = [("grades", JUDGE, key) for key in ordered] + [("second", SECOND, key) for key in ordered if key in again]
    in_parallel(work, [job for job in jobs if set(candidates[job[2]]) - set(store.read(job[0]).get(job[2], {}))])


# Metrics

def share(values):
    return sum(values) / len(values) if values else None


def interval(values, rounds=2000):
    """95% bootstrap interval of a mean over requests."""
    if not values:
        return None
    chance = random.Random(1)
    means = sorted(share(chance.choices(values, k=len(values))) for _ in range(rounds))
    return [round(means[int(rounds * 0.025)], 3), round(means[int(rounds * 0.975)], 3)]


def metrics(found, grades):
    """found: {request: {"shown": [ids], "characters": n}}. grades: {request: {app: grade}}. README.md defines the metrics."""
    rows = {}
    for key, result in found.items():
        shown = result["shown"][:SHOWN]
        if missing := [app for app in shown if app not in grades[key]]:
            raise ValueError(f"{key} has results without a grade: {', '.join(missing)}. Run pool and judge again")
        rows[key] = {"exists": any(grade >= SUITABLE for grade in grades[key].values()), "shown": shown,
                     "good": [grades[key][app] >= SUITABLE for app in shown]}
    fits, none = [row for row in rows.values() if row["exists"]], [row for row in rows.values() if not row["exists"]]
    values = {
        "recall_at_5": [float(any(row["good"])) for row in fits],
        "first_result": [float(row["good"][:1] == [True]) for row in fits],
        "no_match": [float(not row["shown"]) for row in none],
        "average_tokens": [result["characters"] / entries.CHARS_PER_TOKEN for result in found.values()],
        "first_result_when_shown": [float(row["good"][0]) for row in rows.values() if row["shown"]],
        "right_decision": [float(any(row["good"]) if row["exists"] else not row["shown"]) for row in rows.values()],
    }
    report = {name: {"value": None if not items else round(share(items), 3), "interval": interval(items), "requests": len(items)} for name, items in values.items()}
    for name, limit in LIMITS.items():
        value = report[name]["value"]
        report[name] |= {"limit": limit, "passed": value is not None and (value <= limit if name == "average_tokens" else value >= limit)}
    return report, rows


def agreement(first, second):
    """How far two judges agree on the candidates that both graded."""
    pairs = [(first[key][app], grade) for key, apps in second.items() for app, grade in apps.items() if app in first.get(key, {})]
    if not pairs:
        return None
    size = len(pairs)
    observed = sum((a - b) ** 2 for a, b in pairs) / size
    expected = sum((a - b) ** 2 for a, _ in pairs for _, b in pairs) / size ** 2
    suitable = [(a >= SUITABLE, b >= SUITABLE) for a, b in pairs]
    both, either = sum(a and b for a, b in suitable), sum(a or b for a, b in suitable)
    exists = [(any(first[key][app] >= SUITABLE for app in apps), any(grade >= SUITABLE for grade in apps.values())) for key, apps in second.items()]
    return {"requests": len(second), "candidates": size, "same_grade": round(share([a == b for a, b in pairs]), 3),
            "at_most_one_apart": round(share([abs(a - b) <= 1 for a, b in pairs]), 3),
            "same_side_of_suitable": round(share([a == b for a, b in suitable]), 3),
            "suitable_for_both_of_suitable_for_one": round(both / either, 3) if either else None,
            "same_answer_whether_one_exists": round(share([a == b for a, b in exists]), 3),
            "weighted_kappa": round(1 - observed / expected, 3) if expected else None}


def only_grades(judged):
    return {key: {app: item["grade"] for app, item in apps.items()} for key, apps in judged.items()}


def in_sets(requests):
    """The two sets answer different questions, so their numbers are never pooled."""
    return {"free": [key for key, item in requests.items() if item["kind"] != "category"],
            "by category": [key for key, item in requests.items() if item["kind"] == "category"]}


def score(store, found, out, details):
    found, grades, requests = json.loads(Path(found).read_text()), only_grades(store.read("grades")), store.read("requests")
    second, result, wrong = only_grades(store.read("second")), {}, {}
    first = {key: {"shown": [item["id"] for item in row["first"]], "characters": row["characters"]} for key, row in found.items()}
    # The skill allows one more search with other words after no_good_match.
    retried = {key: row if row["shown"] else {"shown": [item["id"] for item in found[key]["retry"]],
                                              "characters": row["characters"] + found[key]["retry_characters"]} for key, row in first.items()}

    def part(results, keys):
        report, _ = metrics({key: results[key] for key in keys}, grades)
        return {name: {"value": row["value"], "requests": row["requests"]} for name, row in report.items()}

    for name, keys in in_sets(requests).items():
        if not keys:
            continue
        report, rows = metrics({key: first[key] for key in keys}, grades)
        best = [max(grades[key].values(), default=0) for key in keys]
        result[name] = {"requests": len(keys), "best_grade": {str(grade): best.count(grade) for grade in range(4)}, "metrics": report,
                        "with_one_retry": part(retried, keys),
                        "judges": agreement(grades, {key: second[key] for key in keys if key in second})}
        if name == "free":
            result[name]["groups"] = {group: part(first, [key for key in keys if test(requests[key])]) for group, test in {
                "ordinary": lambda item: item["kind"] == "ordinary", "unusual": lambda item: item["kind"] == "unusual",
                "Turkish": lambda item: item["language"] == "Turkish", "technology required": lambda item: item["technology"]}.items()}
        wrong |= {key: row for key, row in rows.items() if not (any(row["good"][:1]) if row["exists"] else not row["shown"])}
    text = json.dumps(result, indent=1)
    print(text)
    if out:
        Path(out).write_text(text + "\n")
    if details:
        queries = store.read("queries")
        for key, row in wrong.items():
            best = sorted(((grade, app) for app, grade in grades[key].items() if grade >= SUITABLE), reverse=True)[:4]
            shown = [(app, round(item["score"], 2), grades[key][app]) for app, item in zip(row["shown"], found[key]["first"])]
            print(f"\n{key} {requests[key]['purpose']}\n  call: {json.dumps(queries[key], ensure_ascii=False)}\n  suitable: {best}\n  shown: {shown}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["write", "query", "pick", "pool", "judge", "score"])
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parent / "data")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--db", default="catalog.db")
    parser.add_argument("--tools", default="tools.json")
    parser.add_argument("--found", default="found.json")
    parser.add_argument("--out")
    parser.add_argument("--details", action="store_true", help="score: list the requests that went wrong. Never use it on the test set")
    args = parser.parse_args()
    if args.details and args.split == "test":
        parser.error("looking at single requests of the test set would make it a development set")
    store = Store(args.data, args.split)
    try:
        match args.step:
            case "write":
                write(args.data)
                write_by_category(args.data, args.db)
            case "query": write_queries(store, args.tools)
            case "pick": pick(store, args.db)
            case "pool": pool(store, args.db, args.found)
            case "judge": judge(store, args.db)
            case "score": score(store, args.found, args.out, args.details)
    except (llm.LimitReached, llm.NoAnswer) as error:
        raise SystemExit(f"Stopped: {error}") from error


if __name__ == "__main__":
    main()
