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
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

TOKEN_FIELDS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
IMAGE = "alreadybuilt-bench:cc-2.1.358"
TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"
# Sent when the agent stops without having delivered anything, usually because it asked a question.
FIXED_ANSWER = "Use your best judgment and continue."
MAX_ANSWERS = 2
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
        "cut_off": cut_off(events),
        "infra_error": not results or api_error in INFRA_ERRORS,
        "result_messages": len(results),
        "bad_lines": bad,
        "requests": len({e["message"].get("id") for e in events if e.get("type") == "assistant" and isinstance(e.get("message"), dict)
                         and e["message"].get("usage")}),
        "result_text": last.get("result") or "",
    }
    row["total_tokens"] = row["input"] + row["output"] + row["cache_read"] + row["cache_write"]
    return row


def cut_off(events):
    """True if subagents still worked after the last result. Its totals then leave out that work."""
    last = max((i for i, e in enumerate(events) if e.get("type") == "result"), default=len(events))
    return any(e.get("type") == "assistant" for e in events[last + 1:])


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
           "-v", f"{workdir}:/home/node/work",
           # With JSON input the first turn would otherwise start before the MCP servers have connected.
           "-e", "MCP_CONNECTION_NONBLOCKING=0",
           # Otherwise Claude Code stops subagents and commands that still run 10 minutes after the last turn. --timeout is the limit.
           "-e", "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0"]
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
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            # Nobody can answer this tool here. Without it the agent asks in its text, which gets the fixed answer.
            "--disallowedTools", "AskUserQuestion",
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


def talk(proc, prompt, unfinished, lines):
    """Send the prompt, collect the output, and send the fixed answer while nothing has been delivered."""
    def send(text):
        proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
        proc.stdin.flush()

    answers = 0
    try:
        send(prompt)
    except BrokenPipeError:  # The container ended at once. Its output says why.
        pass
    for line in proc.stdout:
        lines.append(line)
        event = (read_events([line])[0] or [{}])[0]
        if event.get("type") != "result" or proc.stdin.closed:
            continue
        try:
            if answers < MAX_ANSWERS and not event.get("is_error") and unfinished():
                answers += 1
                send(FIXED_ANSWER)
            else:
                proc.stdin.close()
        except BrokenPipeError:
            pass


def execute(args, prompt):
    out = Path(args.out).resolve()
    work = out / "work"
    if getattr(args, "start", None):
        shutil.copytree(args.start, work, symlinks=True)
        subprocess.run(["chmod", "-R", "a+rwX", str(work)], check=True)
    else:
        work.mkdir(parents=True)  # Fails if it exists: every run starts from an empty folder.
    work.chmod(0o777)
    if getattr(args, "start", None):  # Git refuses a repository that belongs to somebody else.
        subprocess.run(["docker", "run", "--rm", "-u", "0", "--network", "none", "-v", f"{work}:/w", args.image,
                        "chown", "-R", "node:node", "/w"], capture_output=True)
    name = f"bench-{uuid.uuid4().hex[:12]}"
    start, timed_out, lines = time.monotonic(), False, []
    before = time.time()

    def unfinished():
        if getattr(args, "expect_change", False):  # The files of the start keep their old times.
            return not any(f.lstat().st_mtime >= before for f in work.rglob("*") if f.is_file() and not f.is_symlink())
        return bool(getattr(args, "expect_file", None)) and not (work / args.expect_file).exists()

    with tempfile.TemporaryFile("w+", errors="replace") as errors:
        proc = subprocess.Popen(command(args, name, work), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=errors, text=True, errors="replace")
        reader = threading.Thread(target=talk, args=(proc, prompt, unfinished, lines), daemon=True)
        reader.start()
        reader.join(args.timeout)
        if reader.is_alive():
            timed_out = True
            # SIGINT ends the turn, so Claude Code can still report its totals. SIGKILL would lose them.
            subprocess.run(["docker", "kill", "--signal", "INT", name], capture_output=True)
            reader.join(30)
            if reader.is_alive():
                subprocess.run(["docker", "kill", name], capture_output=True)
                reader.join()
        proc.wait()
        errors.seek(0)
        stderr = errors.read()
    # The container's user owns the files. Give everyone access, so that this user can read, clean and grade them.
    subprocess.run(["docker", "run", "--rm", "-u", "0", "--network", "none", "-v", f"{work}:/w", args.image,
                    "chmod", "-R", "a+rwX", "/w"], capture_output=True)
    stdout = "".join(lines)
    # The agent can read its own token, so remove it from anything that is kept.
    token = os.environ.get(TOKEN_VAR)
    if token:
        stdout, stderr = stdout.replace(token, "[REDACTED]"), stderr.replace(token, "[REDACTED]")
        found = subprocess.run(["grep", "-rlF", "-f", "-", str(work)], input=token, capture_output=True, text=True)
        for file in found.stdout.splitlines():
            Path(file).unlink()
    (out / "run.jsonl").write_text(stdout)
    (out / "stderr.txt").write_text(stderr)
    return stdout.splitlines(), proc.returncode, timed_out, round(time.monotonic() - start, 1)


def run_and_record(args, prompt):
    """One real run. Writes row.json and returns it."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is set. Unset it: usage must come from the subscription.")
    if not os.environ.get(TOKEN_VAR):
        raise SystemExit(f"{TOKEN_VAR} is not set, so a real run is not possible.")
    lines, code, timed_out, seconds = execute(args, prompt)
    row = {**parse(lines), "duration_s": seconds, "exit_code": code, "timed_out": timed_out}
    if timed_out:  # The time limit is a failed run, not an infrastructure error.
        # If the run had to be killed there are no totals, so its token count is not reliable.
        row.update(terminal_reason="time_limit", is_error=True, infra_error=False)
    elif row["infra_error"] and not row["api_error"] and row["requests"]:
        # The agent had started to work and then died, for example without memory. That can be the arm's fault, so it counts.
        row.update(terminal_reason="crashed", infra_error=False)
    row["tokens_complete"] = row["total_tokens"] > 0 and not row["cut_off"]
    (Path(args.out) / "row.json").write_text(json.dumps(row, indent=1) + "\n")
    return row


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
        p.add_argument("--start", help="folder whose content the run starts from")
        p.add_argument("--expect-file", help="send the fixed answer while the agent stops without this file")
        if action == "run":
            p.add_argument("--prompt", required=True)
    sub.add_parser("parse").add_argument("file")
    args = parser.parse_args()

    if args.action == "parse":
        print(json.dumps(parse(Path(args.file).read_text().splitlines()), indent=1))
        return 0
    args.no_token = args.action == "init"
    if args.action == "init":
        lines, *_ = execute(args, "hi")
        print(json.dumps(loaded(lines), indent=1))
        return 0
    row = run_and_record(args, Path(args.prompt).read_text())
    print(json.dumps({k: v for k, v in row.items() if k != "result_text"}, indent=1))
    return 1 if row["is_error"] else 0


if __name__ == "__main__":
    sys.exit(main())
