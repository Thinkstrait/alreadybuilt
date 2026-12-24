# Benchmark

Tasks, graders and raw results are in a private repository until the main test is done, so that they cannot leak to
an agent that searches GitHub. They then move here. See D3 in the [decisions](../docs/DECISIONS.md).

`harness/measure.py` runs one prompt through Claude Code in a clean container and records its token usage.

| File | Purpose |
| --- | --- |
| `harness/Dockerfile` | Clean environment with a pinned Claude Code version |
| `harness/measure.py` | `run` (needs `CLAUDE_CODE_OAUTH_TOKEN`), `init` (what Claude Code loads, no login), `parse` |
| `harness/check_plugin_loading.py` | Checks how `--strict-mcp-config` treats a plugin. Runs in CI |
| `harness/trial-prompt.md`, `check_trial.py` | One small real run, started by hand in the "Measurement trial" workflow |
| `harness/probe-plugin/`, `probe-mcp.json` | Test fixture. It is not the product's plugin |
