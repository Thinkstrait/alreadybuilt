# State

Last updated: 2026-12-24, during WP5. A new session should be able to continue from this file and
[SPEC.md](SPEC.md). [DECISIONS.md](DECISIONS.md) wins where it differs from the spec.

## Work packages

| WP | State |
| --- | --- |
| 0 | Done. One setting is left for the owner (see below) |
| 1 | Done. See [RESEARCH.md](RESEARCH.md), which ends with input for WP3, WP5, WP7, WP9, WP11 and WP12 |
| 2 | Done. Format, 79 categories, validator and 10 trial cards. See [schema/README.md](../schema/README.md) and D14 |
| 5 | Built and reviewed. Runs with a real model and the token measurement follow. See [server/README.md](../server/README.md) and D15 to D18 |
| 8 | Tasks, hidden checks and harness are ready. See "Notes from WP8" |
| 3, 4, 6, 7, 9-13 | Not started. WP3 can start now |

## Open

**The default branch is still `claude/project-thread-pzulcf`.** It should be `main`, and only the owner can change it in the
repository settings. Until then, start workflows with `ref=main` and open pull requests against `main` explicitly.

**The benchmark is probably too small to confirm H3** (at most 5% overhead when nothing matches). WP9 must replan this before the
preregistration. The calculation is in [RESEARCH.md](RESEARCH.md).

## Real measurement run

[Run 51657513706](https://github.com/thinkstrait/alreadybuilt/actions/runs/51657513706) on 2026-12-24, on `main`, with the
subscription login, Claude Code 2.1.358, `claude-opus-5-6` and low effort. All checks passed. These numbers show that the
measurement works. They say nothing about AlreadyBuilt itself.

| | Trial | Stopped at a 45-second limit |
| --- | --- | --- |
| Input / output | 8 / 443 | 2 / 106 |
| Cache read / write | 50,568 / 19,768 | 14,516 / 4,223 |
| Total tokens | 70,787 | 18,847 |
| Estimated list price | $0.109 | $0.039 |

- `modelUsage` includes subagents and `usage` does not: the Sonnet subagent's 12,385 tokens are only in `modelUsage`.
- The plugin's MCP server was called for real with the flags from D4. The agent called `ToolSearch` as well, so Claude Code
  may load MCP tool definitions only when needed. WP5 should check this before it measures the cost of tool definitions.
- A run that is interrupted at the time limit still reports its tokens.

## Verified in WP0

| Check | Result |
| --- | --- |
| npm and PyPI | `alreadybuilt` is free on both. `alreadybuilt-mcp` is free on npm |
| GitHub | One unrelated repository with this name, 0 stars |
| Plugin loading | Skill and MCP server load. `--strict-mcp-config` blocks the plugin's server without an error, so arm B also needs `--mcp-config` (D4) |
| Subscription rule | `claude -p` still draws on the plan limits when signed in with a plan ([source](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), read on 2026-12-24) |
| `ANTHROPIC_API_KEY` | Not set. The harness refuses to run if it is |
| Paid extra usage | Off, according to the project owner's settings page |
| `NPM_TOKEN` | Not set and not expected (D11) |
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
| Claude login for `claude -p` | **no**, by design (D7) | yes, with the Actions secret |

Repeat the runner column with the "Environment check" workflow.

## Tokens used

WP0 used 89,634 tokens through `claude -p`, all in the run above. Tokens used by the project's own sessions are not visible from
inside them, so they are not recorded.

## Notes from WP2 for the next packages

- **WP3:** the recipe fields (`setup`, `build`, `run`, `open` and so on) are written by the pipeline from what worked. The date
  of the last push on GitHub is not the date of the last commit on the default branch, so check the commit for the freshness
  rule. Measure `size` with `pipeline/source_size.py`.
- **WP3:** at least one trial project needs internet access at startup, and one needs a sound device. Both would fail in the
  containers of section 6.5.
- **WP4:** use `entries.writer_schema`, then `pipeline/validate.py`. The schema has not been sent to Claude yet.
- **WP5:** token limits are checked with an estimate. One trial card is at the limit of 120 for search, so measure real responses.
- **WP3:** `use_app` cannot copy projects with file names that differ only in case, so reject them (D16). The files that it leaves out
  (D17) must not be needed to run the project, so remove them before the build test.
- **WP3, WP6:** a pinned commit can be broken upstream. The trial card `adhocore--go-urlsh` does not compile with Go 1.25 (its `pgconn`
  and `pgproto3` versions do not fit together), which was only seen when WP5 built it.
- **WP7:** `THRESHOLD`, the field weights and the stop words in `server/src/catalog.ts` are guesses. Word forms such as tracker and tracking
  do not match yet.
- A cloud session can clone public GitHub repositories with `git`, although it cannot use the GitHub API for them.

## Notes from WP8

- 75 tasks (15 development, 60 test pool) with hidden checks are in the private repository. Every check passes on a correct sample, fails on at
  least one broken version, and passes nothing on an empty application. Tasks, checks and reviews came from different agents, none of
  which could see the catalog.
- 12 applications built by agents that saw only the prompt passed all their checks. The checks are therefore fair, but success may be close
  to 100% in every arm, which makes a difference in quality hard to see. The pilot will show it.
- **WP9:** arm B needs `plugin` and `mcp_config` paths in the plan settings, and a step that builds the plugin in `bench-run.yml` if it is not
  ready to use from a checkout. Label the test pool only after the catalog is frozen. Set `BENCH_IMAGE` to a digest at the freeze.
- **Waiting for the owner:** the secret `BENCH_REPO_TOKEN`. Without it no benchmark run can start.

## Next steps

1. Start WP3 and continue WP8. WP8 works in the private benchmark repository and must not open `catalog/`, `pipeline/`,
   `server/` or `plugin/` here.
2. WP3 confirms that the pipeline runs in GitHub Actions (D8).
