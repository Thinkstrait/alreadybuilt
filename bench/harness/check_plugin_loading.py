#!/usr/bin/env python3
"""Check how --strict-mcp-config treats a plugin's MCP server. Needs Docker, but no Claude login.

The benchmark's arm B depends on this behaviour, so CI repeats it for the pinned Claude Code version.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
PLUGIN = HERE / "probe-plugin"
CONFIG = HERE / "probe-mcp.json"
CASES = {  # name: (arguments, MCP tools expected, plugin's skill expected)
    "no plugin": ([], [], False),
    "plugin, strict": (["--plugin", PLUGIN], [], True),
    "plugin, not strict": (["--plugin", PLUGIN, "--no-strict"], ["mcp__plugin_probe_probe__ping"], True),
    "plugin, strict, --mcp-config": (["--plugin", PLUGIN, "--mcp-config", CONFIG], ["mcp__probe__ping"], True),
}

failed = False
with tempfile.TemporaryDirectory() as tmp:
    for number, (name, (extra, tools, skill)) in enumerate(CASES.items()):
        cmd = [sys.executable, HERE / "measure.py", "init", "--out", f"{tmp}/{number}", "--timeout", "120", *extra]
        got = json.loads(subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout)
        ok = got["mcp_tools"] == tools and ("probe:probe-skill" in got["skills"]) == skill
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: tools={got['mcp_tools']} servers={got['mcp_servers']}")
sys.exit(failed)
