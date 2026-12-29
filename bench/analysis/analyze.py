#!/usr/bin/env python3
"""Compute the results of a benchmark plan from the stored runs. Needs only Python. PREREGISTRATION.md explains the rules.

  analyze.py RESULTS_DIR PLAN.json [--pool LABELS.json] [--out result.json]

RESULTS_DIR is results/<plan> of the results branch, with one folder per run (row.json, raw.tar.gz).
LABELS.json maps every task of the test pool to its label and is used for the weights of the natural distribution.
"""
import argparse
import itertools
import json
import math
import random
import statistics
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
import measure  # noqa: E402

LABELS = ("close", "partial", "trap", "none")
GAIN_LABELS = ("close", "partial")  # Where AlreadyBuilt is expected to help. This is the confirmatory comparison.
UNFIT_LABELS = ("trap", "none")
STRONG_RATIO = 0.75
MAX_LOSS = 1.10  # For a strong result, the highest whole-run ratio on the tasks where nothing fits.
COMPLETE = 0.98
MAX_OVERHEAD = 0.05
QUALITY_MARGIN = 0.10
MIN_TASKS = 6  # With fewer pairs, a two-sided signed-rank test cannot reach p < 0.05.
SAMPLES = 10_000
SEED = 20261225
TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
# List prices in dollars per million tokens, in the order of USAGE_KEYS. load() compares them with the costs that Claude Code reports.
PRICES = {"claude-opus-5-6": (4, 20, 0.2, 8), "claude-haiku-5-5": (0.1, 0.5, 0.01, 0.125)}
# Each request with a longer prompt costs this many times as much, in every kind of token: {model: (tokens, factor)}.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, 5)}
WEB_SEARCH = 0.01
PLUGIN_PREFIX = "mcp__alreadybuilt__"


# --- Reading runs ---

def read_log(folder):
    """The events of a run, from the file itself or from its archive."""
    if (folder / "run.jsonl").exists():
        text = (folder / "run.jsonl").read_text()
    elif (folder / "raw.tar.gz").exists():
        with tarfile.open(folder / "raw.tar.gz") as tar:
            member = next((m for m in tar if m.isfile() and Path(m.name).name == "run.jsonl" and m.name.count("/") <= 1), None)
            text = tar.extractfile(member).read().decode(errors="replace") if member else ""
    else:
        text = ""
    events = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def requests(events, main_loop=True):
    """One entry per model request: tokens of the prompt, tokens written so far, and the tools it called.

    A request appears as several events with the same id and must be counted once. The output count in these events
    is from the start of the answer. So load() estimates the output from the number of characters."""
    found = {}
    for event in events:
        message = event.get("message")
        if event.get("type") != "assistant" or not isinstance(message, dict) or not message.get("usage"):
            continue
        if main_loop and event.get("parent_tool_use_id"):
            continue
        entry = found.setdefault(message.get("id"), {"usage": [0] * 4, "tools": [], "chars": 0, "model": message.get("model")})
        entry["usage"] = [max(old, message["usage"].get(k) or 0) for old, k in zip(entry["usage"], USAGE_KEYS)]
        for block in message.get("content") or []:
            if isinstance(block, dict):
                if block.get("type") == "tool_use":
                    entry["tools"].append((block.get("name", ""), json.dumps(block.get("input") or {})))
                    entry["chars"] += len(entry["tools"][-1][1])
                entry["chars"] += len(block.get("text") or block.get("thinking") or "")
    for entry in found.values():
        entry["prompt"] = entry["usage"][0] + entry["usage"][2] + entry["usage"][3]
    return list(found.values())


def is_catalog_call(name, args):
    return name.startswith(PLUGIN_PREFIX) or (name in ("Skill", "ToolSearch") and "alreadybuilt" in args)


def overhead(steps, standing, price=(1, 1, 1, 1)):
    """Tokens a run spent on AlreadyBuilt itself, as a lower and an upper bound.

    standing: how much larger the first prompt is with the plugin than without it. Every request sends it again.
    A step that only calls the catalog would not exist without it, so all its tokens count. What it adds to the
    conversation is sent again with every later request, except those that already count in full. A step that also does
    other work counts only in the upper bound.

    With a price the result is in millionths of a dollar. What is sent again is then a cache read, after one cache write."""
    _, _, read, write = price
    bounds = []
    for mixed in (False, True):
        total = standing * (write + read * (len(steps) - 1)) if steps else 0
        calls = [[is_catalog_call(*t) for t in step["tools"]] for step in steps]
        counted = [any(c) if mixed else bool(c) and all(c) for c in calls]
        for i, step in enumerate(steps):
            if not counted[i]:
                continue
            total += sum(u * p for u, p in zip(step["usage"], price)) - standing * read
            again = len(steps) - i - 1 - sum(counted[i + 1:])
            if again:
                first = read if counted[i + 1] else write
                total += max(0, steps[i + 1]["prompt"] - step["prompt"]) * (first + read * (again - 1))
        bounds.append(total)
    return bounds


def usage_limits(events):
    """First and last reported use of the subscription windows, as a share from 0 to 1."""
    seen = defaultdict(list)
    for event in events:
        windows = (event.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        for name, window in windows.items():
            if isinstance(window.get("utilization"), (int, float)):
                seen[name].append((event.get("written_at", ""), window.get("resetsAt"), window["utilization"]))
    return dict(seen)


def request_cost(step, model=None, long_prompt=True):
    """List price of one request in dollars, or None if the price of its model is not known."""
    model = step["model"] or model
    if model not in PRICES:
        return None
    limit, factor = LONG_PROMPT.get(model, (math.inf, 1))
    cost = sum(u * p for u, p in zip(step["usage"], PRICES[model])) / 1e6
    return cost * factor if long_prompt and step["prompt"] > limit else cost


def long_prompt_extra(events, steps):
    """What Claude Code's total leaves out if it prices long prompts like short ones. Zero if it does not."""
    usage = next((e["modelUsage"] for e in reversed(events) if e.get("type") == "result" and e.get("modelUsage")), {})
    extra = 0
    for model in usage.keys() & LONG_PROMPT.keys():
        u, price = usage[model], PRICES[model]
        writes = u.get("cacheCreationInputTokens") or 0
        hour = u.get("cacheCreationEphemeral1hInputTokens") or 0
        short = ((u.get("inputTokens") or 0) * price[0] + (u.get("outputTokens") or 0) * price[1] + (u.get("cacheReadInputTokens") or 0) * price[2]
                 + (writes - hour) * price[3] + hour * 2 * price[0]) / 1e6 + (u.get("webSearchRequests") or 0) * WEB_SEARCH
        if math.isclose(short, u.get("costUSD") or 0, rel_tol=0.01):
            extra += sum(request_cost(s) - request_cost(s, long_prompt=False) for s in steps if s["model"] == model)
    return extra


def load(results):
    runs, limits = [], defaultdict(list)
    folders = [(json.loads(f.read_text()), f) for f in sorted(Path(results).glob("*/row.json"))]
    logs = {f: read_log(f.parent) for _, f in folders}
    # Output tokens for each character in the log, from the runs with totals.
    whole = [(r["output"], sum(s["chars"] for s in requests(logs[f], main_loop=False))) for r, f in folders
             if r["total_tokens"] and not measure.cut_off(logs[f])]
    per_char = sum(o for o, _ in whole) / sum(c for _, c in whole) if sum(c for _, c in whole) else 0.3

    def steps_of(events, main_loop=True):
        steps = requests(events, main_loop)
        for step in steps:
            step["usage"][1] = max(step["usage"][1], round(step["chars"] * per_char))
        return steps

    for row, file in folders:
        events = logs[file]
        row["steps"] = steps_of(events)
        row["price_differs"] = False
        row["first_prompt"] = row["steps"][0]["prompt"] if row["steps"] else None
        row["tokens_complete"] = row["total_tokens"] > 0 and not measure.cut_off(events)
        if not row["tokens_complete"]:  # Killed, crashed or cut off, so without full totals. The log still has every request.
            every = steps_of(events, main_loop=False)
            used = [sum(s["usage"][k] for s in every) for k in range(4)]
            row.update(zip(TOKEN_KEYS, used), total_tokens=sum(used), cost_usd=None)
            costs = [request_cost(s, row["model"]) for s in every]
            if None not in costs:
                row["cost_usd"] = sum(costs)
        elif row["model"] in PRICES and row.get("models_used") == [row["model"]]:
            cost = sum(row[k] * p for k, p in zip(TOKEN_KEYS, PRICES[row["model"]])) / 1e6
            row["price_differs"] = not math.isclose(cost, row["cost_usd"], rel_tol=0.01)
        else:
            row["long_prompt_usd"] = long_prompt_extra(events, steps_of(events, main_loop=False))
            row["cost_usd"] += row["long_prompt_usd"]
        judged = file.parent / "judge.json"
        row["judge_tokens"] = sum(j["total_tokens"] for j in json.loads(judged.read_text())) if judged.exists() else 0
        for name, values in usage_limits(events).items():
            limits[name] += values
        runs.append(row)
    for row in runs:
        if row["cost_usd"] is None:
            same = [r for r in runs if r["cost_usd"] and r["arm"] == row["arm"] and r["model"] == row["model"]]
            price = sum(r["cost_usd"] for r in same) / sum(r["total_tokens"] for r in same) if same else 0
            row["cost_usd"] = price * row["total_tokens"]
    return runs, limits


def infra_attempts(results, plan):
    """Attempts that did not count, for each arm and kind of failure."""
    arms = {r["run_id"]: r["arm"] for r in plan["runs"]}
    found = Counter()
    for file in Path(results).glob("*/infra-*.json"):
        found[f"{arms.get(file.parent.name, '?')}: {json.loads(file.read_text()).get('api_error')}"] += 1
    return dict(found)


# --- Statistics ---

def quantile(ordered, q):
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def bootstrap(groups, statistic, samples=SAMPLES):
    """95% interval of statistic(groups), drawing tasks with replacement inside each group."""
    rng = random.Random(SEED)
    values = sorted(statistic([rng.choices(g, k=len(g)) for g in groups]) for _ in range(samples))
    return [quantile(values, 0.025), quantile(values, 0.975)]


def signed_rank(differences):
    """Exact two-sided p-value of the Wilcoxon signed-rank test. Zeros are left out, ties share their mean rank."""
    values = sorted((d for d in differences if d), key=abs)
    if not values:
        return 1.0
    ranks, i = [], 0  # Doubled, so that mean ranks stay whole numbers.
    while i < len(values):
        j = i
        while j < len(values) and math.isclose(abs(values[j]), abs(values[i]), rel_tol=1e-12):
            j += 1
        ranks += [i + 1 + j] * (j - i)
        i = j
    counts = Counter({0: 1})
    for rank in ranks:
        new = Counter(counts)
        for total, ways in counts.items():
            new[total + rank] += ways
        counts = new
    observed = sum(r for r, v in zip(ranks, values) if v > 0)
    extreme = min(observed, sum(ranks) - observed)
    return min(1.0, 2 * sum(w for t, w in counts.items() if t <= extreme) / 2 ** len(ranks))


def by_task(runs, arm, value):
    """The mean over the repetitions of each task."""
    values = defaultdict(list)
    for run in runs:
        if run["arm"] == arm:
            values[run["task_id"]].append(value(run))
    return {task: statistics.fmean(v) for task, v in values.items()}


def ratio(runs, metric, arm, base="A"):
    """Geometric mean of arm/base over tasks, with interval and p-value."""
    x, y = by_task(runs, arm, lambda r: r[metric]), by_task(runs, base, lambda r: r[metric])
    logs = {t: math.log(x[t] / y[t]) for t in sorted(x.keys() & y.keys()) if x[t] > 0 and y[t] > 0}
    if not logs:
        return None
    values = list(logs.values())
    result = {"tasks": len(values), "ratio": math.exp(statistics.fmean(values)), "p": signed_rank(values),
              "by_task": {t: math.exp(v) for t, v in logs.items()}, "interval": None}
    if len(values) > 1:
        result["interval"] = [math.exp(v) for v in bootstrap([values], lambda g: statistics.fmean(g[0]))]
    return result


def ranks(values):
    return [sum(o < v for o in values) + (sum(o == v for o in values) + 1) / 2 for v in values]


def size_trend(result, sizes):
    """Whether arm/base changes with the size of a task, from the result of ratio(). Exact, so only for a few tasks."""
    tasks = sorted((t for t in result["by_task"] if t in sizes), key=lambda t: sizes[t]) if result else []
    if len(tasks) < 4 or len(tasks) > 8:
        return None
    logs = [math.log(result["by_task"][t]) for t in tasks]
    x, y = ranks([sizes[t] for t in tasks]), ranks(logs)
    if len(set(x)) < 2 or len(set(y)) < 2:
        return None
    observed = statistics.correlation(x, y)
    all_orders = [statistics.correlation(x, order) for order in itertools.permutations(y)]
    half = len(tasks) // 2
    return {"smaller": math.exp(statistics.fmean(logs[:half])), "larger": math.exp(statistics.fmean(logs[-half:])),
            "rank_correlation": observed, "p": statistics.fmean(abs(r) >= abs(observed) - 1e-9 for r in all_orders)}


def weighted_ratio(runs, metric, pool, arm="B", base="A"):
    """Like ratio(), with each label weighted by its share of the whole task pool."""
    result = ratio(runs, metric, arm, base)
    if not result:
        return None
    labels = {r["task_id"]: r["label"] for r in runs}
    share = Counter(pool.values())
    groups = {l: [math.log(v) for t, v in result["by_task"].items() if labels[t] == l] for l in LABELS}
    used = [l for l in LABELS if groups[l] and share[l]]
    if not used:
        return None
    weights = [share[l] / sum(share[u] for u in used) for l in used]

    def mean(drawn):
        return sum(w * statistics.fmean(g) for w, g in zip(weights, drawn))
    data = [groups[l] for l in used]
    return {"ratio": math.exp(mean(data)), "interval": [math.exp(v) for v in bootstrap(data, mean)],
            "weights": dict(zip(used, weights)), "labels_without_tasks": [l for l in LABELS if share[l] and l not in used]}


def quality(runs, arm="B", base="A"):
    """Difference in success rate, arm minus base."""
    x, y = by_task(runs, arm, lambda r: r["success"]), by_task(runs, base, lambda r: r["success"])
    differences = [x[t] - y[t] for t in sorted(x.keys() & y.keys())]
    if not differences:
        return None
    n = len(differences)
    low, high = bootstrap([differences], lambda g: statistics.fmean(g[0])) if n > 1 else (-1.0, 1.0)
    # If nearly every run succeeds, the bootstrap interval collapses to a point. n tasks without a loss still
    # allow a loss in this share of all tasks.
    unseen = 1 - 0.025 ** (1 / n)
    low = min(low, -unseen)
    p = signed_rank(differences)
    verdict = "did not drop" if low > -QUALITY_MARGIN else "dropped" if high < 0 and p < 0.05 else "inconclusive"
    return {"tasks": n, "difference": statistics.fmean(differences), "interval": [low, high], "p": p, "verdict": verdict}


def direct_overhead(runs):
    """What a run spent on AlreadyBuilt itself, as a share of what the same task takes without it (H3)."""
    first, spent = {}, by_task(runs, "A", lambda r: r["total_tokens"])
    for task in {r["task_id"] for r in runs}:
        prompts = [r["first_prompt"] for r in runs if r["task_id"] == task and r["arm"] == "A" and r["first_prompt"]]
        if prompts:
            first[task] = statistics.fmean(prompts)
    plugin = [r for r in runs if r["arm"] == "B" and r["steps"] and spent.get(r["task_id"]) and r["task_id"] in first]
    if not plugin:
        return None

    def shares(metric, price, unit):
        base, found = by_task(runs, "A", lambda r: r[metric]), defaultdict(list)
        for run in plugin:
            standing = max(0, run["first_prompt"] - first[run["task_id"]])
            found[run["task_id"]].append([v * unit / base[run["task_id"]] for v in overhead(run["steps"], standing, price)])
        bounds = {}
        for k, name in enumerate(("lower", "upper")):
            values = [math.log(max(1e-6, statistics.fmean(s[k] for s in v))) for v in found.values()]
            interval = [math.exp(x) for x in bootstrap([values], lambda g: statistics.fmean(g[0]))] if len(values) > 1 else None
            bounds[name] = {"mean": math.exp(statistics.fmean(values)), "interval": interval,
                            "p": signed_rank([v - math.log(MAX_OVERHEAD) for v in values])}
        return bounds

    tasks = len({r["task_id"] for r in plugin})
    result = {"tasks": tasks, "total_tokens": shares("total_tokens", (1, 1, 1, 1), 1)}
    price = PRICES.get(plugin[0]["model"])
    result["cost_usd"] = shares("cost_usd", price, 1e-6) if price else None
    low, high = (result["total_tokens"][k] for k in ("lower", "upper"))
    result["verdict"] = "inconclusive"
    if tasks >= MIN_TASKS:
        if high["interval"][1] <= MAX_OVERHEAD and high["p"] < 0.05:
            result["verdict"] = "at most 5%"
        elif low["interval"][0] > MAX_OVERHEAD and low["p"] < 0.05:
            result["verdict"] = "more than 5%"
    return result


# --- Decisions ---

def direction(result):
    if not result or result["tasks"] < MIN_TASKS or not result["interval"]:
        return "unknown"
    low, high = result["interval"]
    if result["p"] >= 0.05:  # The bootstrap alone finds effects too easily with few tasks.
        return "unknown"
    return "lower" if high < 1 else "higher" if low > 1 else "unknown"


def verdict(parts):
    """The table in PREREGISTRATION.md, from top to bottom."""
    both = [direction(parts["total"]), direction(parts["cost"])]
    unfit = [direction(parts["unfit_total"]), direction(parts["unfit_cost"])]
    close = [direction(parts["close_total"]), direction(parts["close_cost"])]
    if parts["quality_all"] and parts["quality_all"]["verdict"] == "dropped" or "higher" in both and "lower" not in both:
        return "negative"
    if both == ["lower", "lower"]:
        strong = (parts["total"]["ratio"] <= STRONG_RATIO and parts["cost"]["ratio"] <= STRONG_RATIO
                  and parts["quality_all"]["verdict"] == "did not drop"
                  and parts["overhead"] and parts["overhead"]["verdict"] == "at most 5%"
                  and all(p and p["ratio"] <= MAX_LOSS for p in (parts["unfit_total"], parts["unfit_cost"])) and "higher" not in unfit
                  and direction(parts["d_total"]) == "lower" and direction(parts["d_cost"]) == "lower")
        return "strong" if strong else "limited"
    if close == ["lower", "lower"]:
        return "limited"
    if "lower" in both:
        return "mixed"
    return "negative" if "higher" in unfit else "inconclusive"


def behaviour(run):
    if run["used_app"]:
        return "copied an application"
    return "searched, built from scratch" if run["searched"] else "did not search"


def describe(runs):
    if not runs:
        return {"runs": 0}
    tokens = [r["total_tokens"] for r in runs]
    good = sum(r["success"] for r in runs)
    scores = [s for r in runs for s in r.get("judge", []) if s is not None]
    return {
        "runs": len(runs), "tasks": len({r["task_id"] for r in runs}), "successful": good,
        "median_tokens": statistics.median(tokens), "mean_tokens": statistics.fmean(tokens),
        "median_cost_usd": statistics.median(r["cost_usd"] for r in runs),
        "mean_by_type": {k: statistics.fmean(r[k] for r in runs) for k in TOKEN_KEYS},
        "median_duration_s": statistics.median(r["duration_s"] for r in runs),
        "median_turns": statistics.median(r["turns"] for r in runs),
        "tokens_per_successful_application": sum(tokens) / good if good else None,
        "judge_mean": statistics.fmean(scores) if scores else None,
        "stopped": sum(bool(r["timed_out"] or r["is_error"]) for r in runs),
        "tokens_from_log": sum(not r["tokens_complete"] for r in runs),
        "grader_failed": sum(bool(r.get("grader_failed")) for r in runs),
        "infra_retries": sum(r["infra_retry"] for r in runs),
    }


def repetition_spread(runs):
    """Pooled geometric standard deviation of the tokens between repetitions of the same task and arm."""
    groups = defaultdict(list)
    for r in runs:
        if r["total_tokens"]:
            groups[r["task_id"], r["arm"]].append(math.log(r["total_tokens"]))
    groups = [g for g in groups.values() if len(g) > 1]
    degrees = sum(len(g) - 1 for g in groups)
    return math.exp(math.sqrt(sum(statistics.variance(g) * (len(g) - 1) for g in groups) / degrees)) if degrees else None


def limit_use(limits):
    """How much of the subscription windows was used between the first and the last report. Other work is included."""
    result = {}
    for name, values in limits.items():
        used, previous = 0, None
        for _, reset, value in sorted(values, key=lambda v: v[0]):
            if previous is None:
                pass
            elif reset != previous[0]:
                used += value
            else:
                used += max(0, value - previous[1])
            previous = (reset, max(value, previous[1]) if previous and reset == previous[0] else value)
        result[name] = used
    return result


def analyze(runs, limits, plan, pool=None, infra=None):
    model = plan["settings"]["model"]
    planned = [{"model": model, **r} for r in plan["runs"]]
    main = [r for r in runs if r["model"] == model]
    ab = [r for r in main if r["arm"] in "AB"]
    gain = [r for r in main if r["label"] in GAIN_LABELS]
    unfit = [r for r in main if r["label"] in UNFIT_LABELS]
    label = {l: [r for r in main if r["label"] == l] for l in LABELS}
    parts = {
        "total": ratio(gain, "total_tokens", "B"), "cost": ratio(gain, "cost_usd", "B"), "quality": quality(gain),
        "quality_all": quality(ab), "unfit_total": ratio(unfit, "total_tokens", "B"), "unfit_cost": ratio(unfit, "cost_usd", "B"),
        "close_total": ratio(label["close"], "total_tokens", "B"), "close_cost": ratio(label["close"], "cost_usd", "B"),
        "overhead": direct_overhead(label["none"]),
        "d_total": ratio(gain, "total_tokens", "B", "D"), "d_cost": ratio(gain, "cost_usd", "B", "D"),
    }
    successful = [r for r in ab if r["success"]]
    result = {
        "planned_runs": len(planned), "finished_runs": len(runs),
        "missing_runs": sorted({r["run_id"] for r in planned} - {r["run_id"] for r in runs}),
        "verdict": verdict(parts) if len(runs) >= COMPLETE * len(planned) else "incomplete", "confirmatory": parts,
        "price_differs": [r["run_id"] for r in runs if r["price_differs"]],
        "all_tasks": {m: ratio(ab, m, "B") for m in ("total_tokens", "cost_usd", "output", "duration_s")},
        "by_label": {l: {"total_tokens": ratio(rs, "total_tokens", "B"), "cost_usd": ratio(rs, "cost_usd", "B"),
                         "quality": quality(rs)} for l, rs in label.items() if rs},
        "overhead_all_tasks": direct_overhead([r for r in ab if not r["used_app"]]),
        "successful_runs_only": {m: ratio(successful, m, "B") for m in ("total_tokens", "cost_usd")},
        "other_arms": {f"{x}/{y}": {m: ratio(gain, m, x, y) for m in ("total_tokens", "cost_usd")}
                       for x, y in (("C", "A"), ("D", "A"), ("B", "C"), ("E", "A"), ("E", "B"))},
        "by_arm": {arm: describe([r for r in main if r["arm"] == arm]) for arm in "ABCDE" if any(r["arm"] == arm for r in main)},
        "plugin_runs_by_behaviour": {}, "other_models": {},
        "repetition_spread": repetition_spread(main) if main else None,
        "long_prompt_usd": {r["run_id"]: r["long_prompt_usd"] for r in runs if r.get("long_prompt_usd")},
        "agent_tokens": sum(r["total_tokens"] for r in runs), "judge_tokens": sum(r["judge_tokens"] for r in runs),
        "limit_used": limit_use(limits), "infra_attempts": infra or {},
    }
    sizes = {r["task_id"]: r["size"] for r in plan["runs"] if "size" in r}
    if sizes:
        result["by_size"] = {f"{x}/A": {m: size_trend(ratio(gain, m, x), sizes) for m in ("total_tokens", "cost_usd")} for x in "BE"}
    a_mean = by_task(main, "A", lambda r: r["total_tokens"])
    for name in ("copied an application", "searched, built from scratch", "did not search"):
        group = [r for r in main if r["arm"] == "B" and behaviour(r) == name]
        ratios = [math.log(r["total_tokens"] / a_mean[r["task_id"]]) for r in group if a_mean.get(r["task_id"])]
        result["plugin_runs_by_behaviour"][name] = {
            **describe(group), "ratio_to_same_tasks_without_plugin": math.exp(statistics.fmean(ratios)) if ratios else None}
    for other in sorted({r["model"] for r in runs} - {model}):
        rows = [r for r in runs if r["model"] == other]
        result["other_models"][other] = {"total_tokens": ratio(rows, "total_tokens", "B"),
                                         "cost_usd": ratio(rows, "cost_usd", "B"), "quality": quality(rows)}
    if pool:
        result["natural_distribution"] = {"pool": dict(Counter(pool.values())),
                                          **{m: weighted_ratio(ab, m, pool) for m in ("total_tokens", "cost_usd")}}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results")
    parser.add_argument("plan")
    parser.add_argument("--pool")
    parser.add_argument("--out")
    args = parser.parse_args()
    runs, limits = load(args.results)
    pool = json.loads(Path(args.pool).read_text()) if args.pool else None
    plan = json.loads(Path(args.plan).read_text())
    text = json.dumps(analyze(runs, limits, plan, pool, infra_attempts(args.results, plan)), indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
