#!/usr/bin/env python3
"""Compare the arms of a plan that builds one application in stages. PREREGISTRATION.md explains the measures.

  stages.py RESULTS_DIR PLAN.json [--out result.json]

RESULTS_DIR is results/<plan> of the results branch, with one folder per run (row.json, raw.tar.gz).
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from analyze import infra_attempts, load

METRICS = ("total_tokens", "cost_usd")
LATE = 5  # The rule for an even larger project looks at the stages from this one on.


def compare(runs, base="A"):
    """Sums and ratios for each repetition. Only stages that all arms have finished are compared."""
    found = {}
    for rep in sorted({r["rep"] for r in runs}):
        table = defaultdict(dict)
        for run in runs:
            if run["rep"] == rep:
                table[run["stage"]][run["arm"]] = run
        arms = {arm for stage in table.values() for arm in stage}
        whole = sorted(s for s, row in table.items() if row.keys() == arms)
        result = found[rep] = {"stages": whole, "arms": {arm: [facts(table[s][arm]) for s in whole] for arm in sorted(arms)}, "ratios": {}}
        for arm in sorted(arms - {base}):
            for metric in METRICS:
                def ratio(stages):
                    below = sum(table[s][base][metric] for s in stages)
                    return sum(table[s][arm][metric] for s in stages) / below if below else None
                sums = [ratio(whole[:i + 1]) for i in range(len(whole))]
                # The first stage from which on the sum stays below that of the other arm.
                lower = next((s for i, s in enumerate(whole) if all(x is not None and x < 1 for x in sums[i:])), None)
                result["ratios"].setdefault(f"{arm}/{base}", {})[metric] = {
                    "project": ratio(whole), "by_stage": [ratio([s]) for s in whole], "up_to_stage": sums, "pays_off_from_stage": lower,
                    "after_the_first": ratio([s for s in whole if s > 1]), "late": ratio([s for s in whole if s >= LATE])}
    return found


def facts(run):
    keep = ("stage", *METRICS, "tokens_by_model", "requests", "duration_s", "tests_passed", "tests_total", "critical_ok", "success", "used_app",
            "selected_app", "timed_out", "is_error", "earlier")
    return {k: run[k] for k in keep if k in run}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results")
    parser.add_argument("plan")
    parser.add_argument("--out")
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text())
    runs = load(args.results)[0]
    result = {"planned_runs": len(plan["runs"]), "finished_runs": len(runs), "infra_attempts": infra_attempts(args.results, plan), "repetitions": compare(runs)}
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
