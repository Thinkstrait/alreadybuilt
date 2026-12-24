#!/usr/bin/env python3
"""Measure how many tokens the plugin adds, with real requests to the model. Needs a Claude login and Docker.

    measure_tokens.py responses.json OUT.json

Each number is a difference between two minimal Claude Code runs, one with and one without the text or the plugin. Only
the size of the input counts, so the answer is a single word.
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "alreadybuilt-bench:cc-2.1.358"
MODEL = "claude-opus-5-6"
ASK = "Reply with the single word ok."
CHARS_PER_TOKEN = 2.7  # the estimate in pipeline/entries.py


def input_tokens(prompt, *flags, env=()):
    cmd = ["docker", "run", "--rm", "-i", "-e", "CLAUDE_CODE_OAUTH_TOKEN", *[part for item in env for part in ("-e", item)],
           "-v", f"{ROOT / 'plugin'}:/opt/plugin:ro", IMAGE, "claude", "-p", "--model", MODEL, "--effort", "low",
           "--output-format", "json", "--no-session-persistence", *flags]
    done = subprocess.run(cmd, input=prompt, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=300)
    result = json.loads(done.stdout) if done.returncode == 0 else {}
    if result.get("is_error", True) or result.get("num_turns") != 1:
        raise SystemExit(f"a measurement failed, exit {done.returncode}, turns {result.get('num_turns')}")
    usage = result["usage"]
    return sum(usage[key] for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def main():
    responses, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
    texts = {"search_apps, five longest cards": responses["search_apps"]}
    for tool in ("get_app", "use_app"):
        name, text = max(responses[tool].items(), key=lambda item: len(item[1]))
        texts[f"{tool}, longest ({name})"] = text
        texts[f"{tool}, all {len(responses[tool])} together"] = "\n".join(responses[tool].values())
    bare = ("--system-prompt", "You are a test.", "--tools", "", "--strict-mcp-config")
    server = json.dumps({"mcpServers": {"alreadybuilt": {"command": "node", "args": ["/opt/plugin/server/alreadybuilt.mjs"]}}})
    # Turning tool search off also loads built-in tools that are otherwise held back, so it needs its own base.
    off = ("ENABLE_TOOL_SEARCH=false",)
    jobs = {
        "bare": (ASK, *bare), "normal": (ASK, "--strict-mcp-config"),
        "found": (ASK, "--strict-mcp-config", "--mcp-config", server), "plugin": (ASK, "--plugin-dir", "/opt/plugin"),
        **{name: (f"{ASK}\n{text}", *bare) for name, text in texts.items()},
    }
    with ThreadPoolExecutor(4) as pool:
        running = {name: pool.submit(input_tokens, *job) for name, job in jobs.items()}
        running["upfront base"] = pool.submit(input_tokens, ASK, "--strict-mcp-config", env=off)
        running["upfront"] = pool.submit(input_tokens, ASK, "--strict-mcp-config", "--mcp-config", server, env=off)
        got = {name: job.result() for name, job in running.items()}
    rows = [{"what": name, "tokens": got[name] - got["bare"], "characters": len(text), "estimate": round(len(text) / CHARS_PER_TOKEN)}
            for name, text in texts.items()]
    rows += [
        {"what": "server, tools found through tool search (default)", "tokens": got["found"] - got["normal"]},
        {"what": "plugin with skill, tools found through tool search (default)", "tokens": got["plugin"] - got["normal"]},
        {"what": "server, tools loaded at the start", "tokens": got["upfront"] - got["upfront base"]},
        {"what": "for comparison: one request to Claude Code alone", "tokens": got["normal"]},
    ]
    out.write_text(json.dumps({"model": MODEL, "rows": rows}, indent=1) + "\n")
    print(out.read_text())


if __name__ == "__main__":
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is set. Unset it: usage must come from the subscription.")
    main()
