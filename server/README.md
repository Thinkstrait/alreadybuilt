# MCP server

Searches the catalog and copies one application into a folder. Runs on the user's machine over stdio. Search needs no network,
no query leaves the machine, and there is no telemetry. See section 7 of the [specification](../docs/SPEC.md), and D15 to D18 and D22 in the
[decisions](../docs/DECISIONS.md).

Needs Node.js 22.16 or later, or 24 or later, and git for `use_app`.

| Tool | What it does |
| --- | --- |
| `search_apps` | Short cards with a match score, or `no_good_match` |
| `get_app` | Features, what is not included, data model, size, known issues |
| `use_app` | Copies the pinned commit into a new or empty folder, writes `ATTRIBUTION.md`, and returns how to set it up |

`use_app` runs nothing. It stops if the commit or a license file is not the expected one, if a path or link leaves the project,
or if the folder has files. It leaves out files that coding agents, editors or git would load on their own, such as `CLAUDE.md`, `.mcp.json`
and `.vscode`, and lists them in its answer. The copied code is still a stranger's code. The catalog's checks lower the
risk and do not remove it.

## Working on it

```bash
python3 -m venv .venv && .venv/bin/pip install -r pipeline/requirements.txt       # in the main folder
.venv/bin/python pipeline/build_db.py --draft --out /tmp/trial.db schema/examples/*.yml
cd server && npm ci
npm run build -- /tmp/trial.db     # without a file: the real catalog, which is empty until WP6
npm run typecheck && npm test
claude --plugin-dir ../plugin      # try it
```

The build writes `dist/` (the package) and `plugin/server/` (a copy for the plugin). Neither is in git.

| File | Purpose |
| --- | --- |
| `src/catalog.ts` | Reads `catalog.db` and ranks. `THRESHOLD`, field weights and stop words are first guesses for WP7 to tune |
| `src/use-app.ts`, `git.ts`, `paths.ts` | Download, checks and copy. Treats the repository as hostile |
| `src/server.ts` | The three tools and their texts |
| `e2e/clean-install.sh`, `inspector.sh`, `second-client.mjs`, `check_plugin.py` | Run in CI without a login |
| `e2e/measure_tokens.py`, `run_requests.py` | Need a Claude login: start "Measurement trial" by hand on `main` with `plugin` |

`ALREADYBUILT_DB` makes the server read another database.
