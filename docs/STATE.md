# State

Last updated: 2026-12-24, at the end of WP0. A new session should be able to continue from this file and
[SPEC.md](SPEC.md). [DECISIONS.md](DECISIONS.md) wins where it differs from the spec.

## Work packages

| WP | State |
| --- | --- |
| 0 | Done except for one real measurement run (see below) |
| 1-13 | Not started. WP1, WP2 and WP8 can start now, in parallel |

## Open

**One real measurement run.** The token was added as an Actions secret on 2026-12-24, and the run had not been made when
this was written. To finish:

1. Start the "Measurement trial" workflow on `main`. It makes two small runs: one checks all recorded
   fields, the other checks that a run stopped at the time limit still reports its tokens.
2. If it passes, write its numbers here and mark WP0 as done. If it fails, fix `bench/harness/measure.py` first.

Until then these are **not verified with a real run**: the values in `modelUsage`, that they include subagents (only the
documentation says so), a real tool call through the plugin's server, and whether the subscription login works in a
container. WP8 and WP9 must not rely on them.

## Verified in WP0

| Check | Result |
| --- | --- |
| npm and PyPI | `alreadybuilt` is free on both. `alreadybuilt-mcp` is free on npm |
| GitHub | One unrelated repository with this name, 0 stars |
| Plugin loading | Skill and MCP server load. `--strict-mcp-config` blocks the plugin's server without an error, so arm B also needs `--mcp-config` (D4) |
| Subscription rule | `claude -p` still draws on the plan limits when signed in with a plan ([source](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), read on 2026-12-24) |
| `ANTHROPIC_API_KEY` | Not set. The harness refuses to run if it is |
| Paid extra usage | Off, according to the project owner's settings page |
| `NPM_TOKEN` | Not set. Needed in WP12 |
| Claude Code | 2.1.358, pinned (D6) |

## What each place can do

| | Cloud session | GitHub Actions, standard runner |
| --- | --- | --- |
| Machine | 4 cores, 15 GB memory, 61 GB free disk | 4 cores, 15 GB memory, 85 GB free disk |
| Docker | 29.10.2, start it with `dockerd` | 28.0.4 |
| Docker Hub | yes | yes |
| Images from `ghcr.io` | **no**, the layer host is blocked | not checked |
| npm, PyPI, Go | yes | yes |
| Rust (crates.io) | **not confirmed**, `crates.io` answers 403 | yes (`index.crates.io`) |
| RubyGems, Maven, Packagist, NuGet, Hex, pub.dev | yes | not checked |
| Debian and Alpine packages | **no** | yes |
| `api.osv.dev`, `semgrep.dev` | **no** | yes |
| GitHub search | yes, 30 requests a minute | yes, 30 a minute |
| GitHub API for other repositories | **no** (403) | yes, limit shown as 5,000 requests an hour |
| Claude login for `claude -p` | **no**, by design (D7) | needs the secret |

Repeat the runner column with the "Environment check" workflow.

## Tokens used

WP0 made no `claude -p` calls that reached a model. Tokens used by the project's own sessions are not visible from
inside them, so they are not recorded.

## Next steps

1. Run the measurement trial.
2. Start WP1, WP2 and WP8. WP8 works in the private benchmark repository and must not open `catalog/`, `pipeline/`,
   `server/` or `plugin/` here.
3. WP3 confirms that the pipeline runs in GitHub Actions (D8).
