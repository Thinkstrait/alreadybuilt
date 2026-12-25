"""One question to Claude without tools, answered in a fixed JSON structure.

Uses `claude -p` with the subscription login in a clean container (D6, D7 in docs/DECISIONS.md). The token reaches only that container,
and no repository code ever runs next to it. Text from repositories is in the question, so the model gets no tools at all.
"""
import json
import os
import subprocess

IMAGE = "alreadybuilt-bench:cc-2.1.358"


class LimitReached(Exception):
    """The plan limit is used up or the login does not work. Nothing else can be asked now."""


class NoAnswer(Exception):
    """This question got no usable answer."""


def usage(result):
    """Tokens by model, from the only field that is complete (D5)."""
    return {model: {"input": row["inputTokens"], "output": row["outputTokens"], "cache_read": row["cacheReadInputTokens"],
                    "cache_write": row["cacheCreationInputTokens"], "list_price_usd": round(row["costUSD"], 5)}
            for model, row in (result.get("modelUsage") or {}).items()}


def command(system, schema, model, effort):
    # Every question is asked once. Writing it to the cache would cost twice the price of reading it and is never used.
    # Without DISABLE_ATTACHMENTS, a text such as @/etc/passwd in a repository makes Claude Code add that file to the question.
    return ["docker", "run", "--rm", "-i", "--memory", "2g", "--pids-limit", "256", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "-e", "CLAUDE_CODE_OAUTH_TOKEN",
            "-e", "DISABLE_PROMPT_CACHING=1", "-e", "CLAUDE_CODE_DISABLE_ATTACHMENTS=1", IMAGE,
            "claude", "-p", "--model", model, "--effort", effort, "--system-prompt", system, "--tools", "",
            "--strict-mcp-config", "--safe-mode", "--no-session-persistence", "--output-format", "json",
            "--json-schema", json.dumps(schema)]


def read(stdout):
    """(answer, usage) from the output of claude -p."""
    try:
        result = json.loads(stdout)
    except ValueError as error:
        raise NoAnswer("the output is not JSON") from error
    if isinstance(result, list):
        result = next((item for item in reversed(result) if item.get("type") == "result"), {})
    if result.get("is_error"):
        text = str(result.get("result", ""))[:200]
        status = result.get("api_error_status")
        if status in (401, 403, 429) or status not in (400, 413) and any(word in text.lower() for word in ("limit", "login", "log in", "authenticat")):
            raise LimitReached(text)
        raise NoAnswer(text or str(result.get("subtype")))
    if not isinstance(result.get("structured_output"), dict):
        raise NoAnswer("no structured output")
    return result["structured_output"], usage(result)


def ask(system, question, schema, model, effort="low", timeout=600):
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise LimitReached("ANTHROPIC_API_KEY is set, which would bill the API instead of the subscription")
    try:
        done = subprocess.run(command(system, schema, model, effort), input=question, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise NoAnswer("no answer in time") from error
    if not done.stdout.strip():
        raise NoAnswer(f"claude ended with {done.returncode}: {done.stderr.strip()[-300:]}")
    return read(done.stdout)
