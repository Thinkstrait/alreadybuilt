#!/usr/bin/env python3
"""Check that the pinned Claude Code accepts the plugin and loads its server and skill. Needs Docker, but no Claude login."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
subprocess.run(["docker", "run", "--rm", "-v", f"{ROOT / 'plugin'}:/opt/plugin:ro", "alreadybuilt-bench:cc-2.1.358",
                "claude", "plugin", "validate", "/opt/plugin"], check=True)
with tempfile.TemporaryDirectory() as tmp:
    got = json.loads(subprocess.run([sys.executable, ROOT / "bench/harness/measure.py", "init", "--plugin", ROOT / "plugin", "--no-strict",
                                     "--out", f"{tmp}/run", "--timeout", "120"], check=True, stdout=subprocess.PIPE).stdout)
prefix = "mcp__plugin_alreadybuilt_alreadybuilt__"
ok = sorted(got["mcp_tools"]) == [prefix + name for name in ("get_app", "search_apps", "use_app")] and "alreadybuilt:new-app" in got["skills"]
print("ok   the plugin's tools and skill load" if ok else f"FAIL {got}")
sys.exit(not ok)
