# MCP server

Searches the catalog and copies one application into a folder. Runs on the user's machine over stdio. Search needs no network,
no query leaves the machine, and there is no telemetry. The catalog updates itself, see below. The reasons for its design are in D15 to D18, D22 and D25 of the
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

## Updates of the catalog

The server comes with a catalog. When it starts, and then every hour, it asks GitHub with git for a newer one on the branch `catalog-v1`
and switches to it without a restart. All servers on a machine share the download and ask about once an hour together. GitHub sees
the request like any other download. It has nothing about searches, and does not depend on when you search. Without a connection,
the last good catalog stays in use.

| To | Do |
| --- | --- |
| Turn updates off | Set `ALREADYBUILT_UPDATE=off`. The server then uses the catalog it came with |
| Use a certain file | Set `ALREADYBUILT_DB` to its path. It is never updated |
| Build a server whose catalog never changes, as the benchmark needs | `python3 pipeline/build_db.py --fixed --out fixed.db`, then `npm run build -- fixed.db` in `server` |

Downloads are in `~/.cache/alreadybuilt`, `~/Library/Caches/alreadybuilt` on macOS and `%LOCALAPPDATA%\alreadybuilt` on Windows.

## Working on it

```bash
python3 -m venv .venv && .venv/bin/pip install -r pipeline/requirements.txt       # in the main folder
.venv/bin/python pipeline/build_db.py --draft --out /tmp/trial.db schema/examples/*.yml
cd server && npm ci
npm run build -- /tmp/trial.db     # without a file: the real catalog
npm run typecheck && npm test
claude --plugin-dir ../plugin      # try it
```

The build writes `dist/` (the package) and `plugin/server/` (a copy for the plugin), and completes [`plugin-reader/`](../plugin-reader/README.md), a
variant for tests. None of these is in git. It also updates `plugins/alreadybuilt`, the plugin that people
install in Claude Code and Cursor. That one is in git, and CI fails if it is not up to date. Only its `README.md` and `assets/` are written by hand.

| File | Purpose |
| --- | --- |
| `src/catalog.ts` | Reads `catalog.db` and ranks. `THRESHOLD`, field weights and stop words are tuned with the [retrieval test](../retrieval/README.md) |
| `src/use-app.ts`, `git.ts`, `paths.ts` | Download, checks and copy. Treats the repository as hostile |
| `src/updates.ts` | Looks for a newer catalog, checks it and switches to it |
| `src/server.ts` | The three tools and their texts |
| `npm-readme.md`, `server.json` | The page on npm, and the entry in the MCP Registry |
| `scripts/pack.mjs` | Makes the file for npm in `release/`. Publishes nothing |
| `e2e/npx-install.mjs`, `clean-install.sh`, `inspector.sh`, `second-client.mjs`, `check_plugin.py` | Run in CI without a login |
| `e2e/check_reader.mjs` | Runs `plugin-reader/` with Claude Code and a simulated model. In CI, without a login |
| `e2e/measure_tokens.py`, `run_requests.py` | Need a Claude login: start "Measurement trial" by hand on `main` with `plugin` |

## Release

1. Set the new version in `package.json`, `package-lock.json`, `server.json` (twice) and `plugin/.claude-plugin/plugin.json`, run the build, and merge it.
2. Start [Release to npm](../.github/workflows/release.yml) on `main` with the step `stage`. The step `test` does the same without sending anything.
3. The owner approves the version on npmjs.com under "Staged Packages".
4. Start the workflow again with the step `registry`, which lists the version in the MCP Registry.
5. Set `PUBLISHED` in `scripts/build.mjs` to the new version, run the build, and merge it. Not earlier: the plugin starts exactly this version,
   and new users could not start it before npm has it (D34).
