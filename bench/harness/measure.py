#!/usr/bin/env python3
"""Run one prompt through Claude Code in a clean container and record its usage.

Usage:
  measure.py run --prompt task.md --out DIR --model MODEL [--plugin DIR] [--mcp-config FILE]
  measure.py init --out DIR [--plugin DIR] [--mcp-config FILE]   (no login needed)
  measure.py parse run.jsonl

Numbers come from `modelUsage`, which includes subagents. Per-message usage is never summed.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

TOKEN_FIELDS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
IMAGE = "alreadybuilt-bench:cc-2.1.358"
TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"
# Failures that say nothing about the arm. These runs are repeated and counted in infra_retry.
INFRA_ERRORS = {
    "authentication_failed", "oauth_org_not_allowed", "account_on_hold", "billing_error",
    "rate_limit", "overloaded", "server_error", "model_not_found",
}


def read_events(lines):
    """Return the JSON events and the number of lines that were not JSON objects."""
    events, bad = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            bad += 1
    return events, bad


def parse(lines):
    events, bad = read_events(lines)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    results = [e for e in events if e.get("type") == "result"]
    # Totals are running totals, so take the last result. A crash can zero it, so prefer nonzero.
    totals = next((r for r in reversed(results) if r.get("modelUsage")), results[-1] if results else {})
    last = results[-1] if results else {}
    usage = totals.get("modelUsage") or {}

    def add(field):
        return sum(m.get(field) or 0 for m in usage.values())

    calls, api_error = [], None
    for event in events:
        if event.get("type") != "assistant":
            continue
        # Only the last message decides: an earlier error may have been recovered from.
        api_error = event.get("error")
        content = event.get("message", {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                calls.append((block.get("name", ""), block.get("input") or {}))
    used = [args.get("id", "") for name, args in calls if name.endswith("__use_app")]

    row = {
        "cc_version": init.get("claude_code_version", ""),
        "model": init.get("model", ""),
        "models_used": sorted(usage),
        "tokens_by_model": {name: sum(m.get(f) or 0 for f in TOKEN_FIELDS) for name, m in sorted(usage.items())},
        "input": add("inputTokens"),
        "output": add("outputTokens"),
        "cache_read": add("cacheReadInputTokens"),
        "cache_write": add("cacheCreationInputTokens"),
        "cost_usd": totals.get("total_cost_usd") or 0,
        "turns": sum(r.get("num_turns") or 0 for r in results),
        "tool_calls": dict(sorted(Counter(name for name, _ in calls).items())),
        "searched": any(name.endswith("__search_apps") for name, _ in calls),
        "used_app": bool(used),
        "selected_app": used[-1] if used else "",
        "terminal_reason": last.get("terminal_reason", ""),
        "is_error": bool(last.get("is_error", True)),
        "api_error": api_error or "",
        "main_loop_tokens": sum(
            (r.get("usage") or {}).get(k) or 0 for r in results
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
        "infra_error": not results or api_error in INFRA_ERRORS,
        "result_messages": len(results),
        "bad_lines": bad,
    }
    row["total_tokens"] = row["input"] + row["output"] + row["cache_read"] + row["cache_write"]
    return row


def loaded(lines):
    """What Claude Code says it loaded at startup."""
    events, _ = read_events(lines)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init is None:
        raise SystemExit("no init event in the output")
    return {
        "cc_version": init.get("claude_code_version"),
        "plugins": [p["name"] for p in init.get("plugins", []) if p.get("path") != "builtin"],
        "plugin_errors": init.get("plugin_errors", []),
        "mcp_servers": init.get("mcp_servers", []),
        "mcp_server_errors": init.get("mcp_server_errors", []),
        "mcp_tools": [t for t in init.get("tools", []) if t.startswith("mcp__")],
        "skills": init.get("skills", []),
    }


def command(args, name, workdir):
    """Build the docker command. Secrets are passed by variable name, never by value."""
    cmd = ["docker", "run", "--rm", "-i", "--name", name, "--memory", "6g", "--cpus", "2",
           "--pids-limit", "1024", "--security-opt", "no-new-privileges",
           "-v", f"{workdir}:/home/node/work"]
    if not args.no_token:
        cmd += ["-e", TOKEN_VAR]
    if os.environ.get("HTTPS_PROXY"):  # The proxy listens on the host's loopback address.
        ca = os.environ.get("NODE_EXTRA_CA_CERTS") or os.environ.get("SSL_CERT_FILE")
        cmd += ["--network", "host", "-e", "HTTPS_PROXY", "-e", "NO_PROXY"]
        if ca:
            cmd += ["-v", f"{ca}:/etc/bench-ca.crt:ro"]
            for var in ("NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "GIT_SSL_CAINFO"):
                cmd += ["-e", f"{var}=/etc/bench-ca.crt"]
    if args.plugin:
        cmd += ["-v", f"{Path(args.plugin).resolve()}:/opt/plugin:ro"]
    if args.mcp_config:
        cmd += ["-v", f"{Path(args.mcp_config).resolve()}:/opt/mcp.json:ro"]
    cmd += [args.image, "claude", "-p", "--model", args.model, "--effort", args.effort,
            "--output-format", "stream-json", "--verbose",
            "--permission-mode", "bypassPermissions", "--no-session-persistence",
            "--max-budget-usd", str(args.run_cap)]
    if not args.no_strict:
        cmd.append("--strict-mcp-config")
    if args.mcp_config:
        cmd += ["--mcp-config", "/opt/mcp.json"]
    if args.plugin:
        cmd += ["--plugin-dir", "/opt/plugin"]
    if args.tools is not None:
        cmd += ["--tools", args.tools]
    return cmd


def execute(args, prompt):
    out = Path(args.out).resolve()
    work = out / "work"
    work.mkdir(parents=True)  # Fails if it exists: every run starts from an empty folder.
    work.chmod(0o777)
    name = f"bench-{uuid.uuid4().hex[:12]}"
    start, timed_out = time.monotonic(), False
    proc = subprocess.Popen(command(args, name, work), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, errors="replace")
    try:
        stdout, stderr = proc.communicate(prompt, timeout=args.timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        # SIGINT ends the turn, so Claude Code can still report its totals. SIGKILL would lose them.
        subprocess.run(["docker", "kill", "--signal", "INT", name], capture_output=True)
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            stdout, stderr = proc.communicate()
    # The agent can read its own token, so remove it from anything that is kept.
    token = os.environ.get(TOKEN_VAR)
    if token:
        stdout, stderr = stdout.replace(token, "[REDACTED]"), stderr.replace(token, "[REDACTED]")
    (out / "run.jsonl").write_text(stdout)
    (out / "stderr.txt").write_text(stderr)
    return stdout.splitlines(), proc.returncode, timed_out, round(time.monotonic() - start, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "init"):
        p = sub.add_parser(action)
        p.add_argument("--out", required=True)
        p.add_argument("--model", default="claude-opus-5-6")
        p.add_argument("--effort", default="high")
        p.add_argument("--plugin")
        p.add_argument("--mcp-config")
        p.add_argument("--no-strict", action="store_true", help="leave out --strict-mcp-config")
        p.add_argument("--tools", help="allow only these built-in tools, such as Read,Edit. MCP tools are not affected")
        p.add_argument("--image", default=IMAGE)
        p.add_argument("--run-cap", type=float, default=5.0)
        p.add_argument("--timeout", type=int, default=3600)
        if action == "run":
            p.add_argument("--prompt", required=True)
    sub.add_parser("parse").add_argument("file")
    args = parser.parse_args()

    if args.action == "parse":
        print(json.dumps(parse(Path(args.file).read_text().splitlines()), indent=1))
        return 0
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is set. Unset it: usage must come from the subscription.")
    args.no_token = args.action == "init"
    if args.action == "init":
        lines, *_ = execute(args, "hi")
        print(json.dumps(loaded(lines), indent=1))
        return 0
    if not os.environ.get(TOKEN_VAR):
        raise SystemExit(f"{TOKEN_VAR} is not set, so a real run is not possible.")
    lines, code, timed_out, seconds = execute(args, Path(args.prompt).read_text())
    row = {**parse(lines), "duration_s": seconds, "exit_code": code, "timed_out": timed_out}
    if timed_out:  # The time limit is a failed run, not an infrastructure error.
        # If the run had to be killed there are no totals, so its token count is not reliable.
        row.update(terminal_reason="time_limit", is_error=True, infra_error=False,
                   tokens_complete=row["total_tokens"] > 0)
    (Path(args.out) / "row.json").write_text(json.dumps(row, indent=1) + "\n")
    print(json.dumps(row, indent=1))
    return 1 if row["is_error"] else 0


if __name__ == "__main__":
    sys.exit(main())
