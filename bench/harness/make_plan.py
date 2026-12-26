#!/usr/bin/env python3
"""Make the list of runs of a benchmark plan, in random order with interleaved arms. Usage: make_plan.py SPEC.json OUT.json

SPEC: {"seed": 1, "settings": {"model", "effort", "run_cap", "timeout", "judges", "catalog_version",
                                "arm_text": optional {arm: sentence}},
       "labels": {task: label}, "bases": {task: {"source", "commit"}}, "sizes": optional {task: lines},
       "parts": [{"tasks": [...], "arms": ["A", "B"], "reps": 3, "model": optional}]}

catalog_version is the full hash of the commit of this repository whose plugin and catalog are used.

The runs of one task and repetition stay next to each other, with their arms in random order. So time, load and caching
affect the arms alike, and a plan that is stopped early still has balanced arms.
"""
import json
import random
import sys
from pathlib import Path


def make(spec):
    rng = random.Random(spec["seed"])
    blocks = []
    for part in spec["parts"]:
        for task in part["tasks"]:
            for rep in range(1, part["reps"] + 1):
                block = []
                for arm in part["arms"]:
                    run = {"task_id": task, "label": spec.get("labels", {}).get(task, ""), "arm": arm, "rep": rep}
                    if task in spec.get("sizes", {}):
                        run["size"] = spec["sizes"][task]
                    if "model" in part:
                        run["model"] = part["model"]
                    if arm == "C":
                        run["base"] = spec["bases"][task]
                    block.append(run)
                rng.shuffle(block)
                blocks.append(block)
    rng.shuffle(blocks)
    runs = [run for block in blocks for run in block]
    return {"seed": spec["seed"], "settings": spec["settings"],
            "runs": [{"run_id": f"r{i:03}", **run} for i, run in enumerate(runs)]}


if __name__ == "__main__":
    plan = make(json.loads(Path(sys.argv[1]).read_text()))
    Path(sys.argv[2]).write_text(json.dumps(plan, indent=1) + "\n")
    print(len(plan["runs"]), "runs")
