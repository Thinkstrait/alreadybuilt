# Benchmark

Tasks, graders and raw results are in a private repository until the main test is done, so that they cannot leak to
an agent that searches GitHub. They then move here. See D3 in the [decisions](../docs/DECISIONS.md).

`harness/measure.py` runs one prompt through Claude Code in a clean container and records its token usage.

| File | Purpose |
| --- | --- |
| `harness/Dockerfile` | Clean environment with a pinned Claude Code version |
| `harness/measure.py` | `run` (needs `CLAUDE_CODE_OAUTH_TOKEN`), `init` (what Claude Code loads, no login), `parse` |
| `harness/make_plan.py` | Makes the list of runs of a plan, in random order with interleaved arms |
| `harness/choose_tasks.py` | Draws the tasks of a test by their labels, with a fixed seed |
| `harness/batch.py` | The steps of one run: prepare, agent, grade, judge, store. Prints nothing about tasks |
| `harness/fetch_private.sh` | Gets the private repository in a workflow without printing anything |
| `harness/Dockerfile.run`, `check_image.sh` | The machine for agents and their results, with all languages and databases |
| `harness/check_plugin_loading.py` | Checks how `--strict-mcp-config` treats a plugin. Runs in CI |
| `harness/trial-prompt.md`, `check_trial.py` | One small real run, started by hand in the "Measurement trial" workflow |
| `analysis/analyze.py` | Calculates the result from the stored runs, by the rules of the [preregistration](PREREGISTRATION.md) |
| `analysis/stages.py`, `reuse.py` | The same for one application in stages, and how much of the copied code is left |
| `harness/probe-plugin/`, `probe-mcp.json` | Test fixture. It is not the product's plugin |

## Running a plan

1. Put the plan in `plans/<name>.json` on `main` of the private repository (`make_plan.py` describes the input).
2. Start the "Benchmark run" workflow on `main` with the name of the plan and the number of runs. It takes the next runs that have no result.
   After the subscription limit is hit it starts nothing for 30 minutes.
3. Results are on the `results` branch of the private repository: `results/<plan>/<run>/row.json` has the measurements and scores, `raw.tar.gz`
   the full log, code and screenshots, and `infra-*.json` the attempts that did not count.

A plan can also build one application in stages (`"stages": true` in `make_plan.py`). A stage starts from the `code.tar.gz` of the stage before, so start the workflow once for each
stage, with as many runs as there are arms. `max_used` in the settings stops a run before it starts when too much of the subscription is used. The use is in `row.json` or `infra-*.json`.

With `account: second` the runs use another subscription, from the secret `CLAUDE_CODE_OAUTH_TOKEN_2`.
The workflow needs the secrets `CLAUDE_CODE_OAUTH_TOKEN` and `BENCH_REPO_TOKEN` (see D7 and D20 in the [decisions](../docs/DECISIONS.md)).
