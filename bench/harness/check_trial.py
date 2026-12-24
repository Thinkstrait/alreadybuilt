#!/usr/bin/env python3
"""Check that a real run of trial-prompt.md was measured correctly. Usage: check_trial.py RUN_DIR"""
import json
import sys
from pathlib import Path

run = Path(sys.argv[1])
row = json.loads((run / "row.json").read_text())
result = run / "work" / "result.txt"
checks = {
    "the run finished without an error": not row["is_error"] and not row["infra_error"],
    "all four token types have a value": all(row[k] > 0 for k in ("input", "output", "cache_read", "cache_write")),
    "an estimated price is reported": row["cost_usd"] > 0,
    "the MCP tool was called": row["tool_calls"].get("mcp__probe__ping", 0) > 0,
    "a subagent was started": any(row["tool_calls"].get(name) for name in ("Agent", "Task")),
    # The subagent runs on another model than the main agent, so its tokens can be told apart.
    "modelUsage includes the subagent": any("sonnet" in m and n > 0 for m, n in row["tokens_by_model"].items()),
    "usage leaves the subagent out": row["total_tokens"] > row["main_loop_tokens"] > 0,
    "the file was written": result.is_file() and result.read_text().strip() == "ok",
    "every output line was valid JSON": row["bad_lines"] == 0,
}
for name, ok in checks.items():
    print(f"{'ok  ' if ok else 'FAIL'} {name}")
sys.exit(not all(checks.values()))
