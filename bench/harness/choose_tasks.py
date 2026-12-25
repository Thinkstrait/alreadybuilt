#!/usr/bin/env python3
"""Choose the tasks of a test by their labels, with a fixed seed. Usage: choose_tasks.py LABELS.json SEED close=14 partial=12 trap=7 none=7

LABELS.json maps task ids to labels. If a label has too few tasks, all of them are taken and the missing places go to the
other labels in the order close, partial, none, trap. Prints the chosen tasks with their labels as JSON.
"""
import json
import random
import sys
from pathlib import Path

FILL = ("close", "partial", "none", "trap")


def choose(labels, seed, wanted):
    unknown = (set(labels.values()) | set(wanted)) - set(FILL)
    if unknown:
        raise ValueError(f"unknown labels: {sorted(unknown)}")
    rng = random.Random(seed)
    queues = {}
    for label in FILL:
        queues[label] = sorted(t for t, l in labels.items() if l == label)
        rng.shuffle(queues[label])
    chosen = [t for label in FILL for t in queues[label][:wanted.get(label, 0)]]
    rest = [t for label in FILL for t in queues[label][wanted.get(label, 0):]]
    chosen += rest[:sum(wanted.values()) - len(chosen)]
    return {t: labels[t] for t in sorted(chosen)}


if __name__ == "__main__":
    counts = {k: int(v) for k, v in (arg.split("=") for arg in sys.argv[3:])}
    print(json.dumps(choose(json.loads(Path(sys.argv[1]).read_text()), int(sys.argv[2]), counts), indent=1))
