# State

Last updated: 2026-12-24, during WP5. A new session should be able to continue from this file and
[SPEC.md](SPEC.md). [DECISIONS.md](DECISIONS.md) wins where it differs from the spec.

## Work packages

| WP | State |
| --- | --- |
| 0 | Done. One setting is left for the owner (see below) |
| 1 | Done. See [RESEARCH.md](RESEARCH.md), which ends with input for WP3, WP5, WP7, WP9, WP11 and WP12 |
| 2 | Done. Format, 79 categories, validator and 10 trial cards. See [schema/README.md](../schema/README.md) and D14 |
| 5 | Done. Tests pass and the token targets are met (see below). See [server/README.md](../server/README.md), D15 to D18 and D22 |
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

## Real runs with the plugin (WP5)

[Run 51671577448](https://github.com/thinkstrait/alreadybuilt/actions/runs/51671577448) on 2026-12-24, on `b8c8aca`, with Claude Code 2.1.358, `claude-opus-5-6`, medium effort and the 10
trial cards. Each request ran once, so these numbers show that the plugin works. They do not show that it saves tokens.

| Request | What the agent did | Total tokens |
| --- | --- | --- |
| Typing game | Copied the expected application, result works | 247,249 |
| Timer | Copied the expected application, result works | 173,615 |
| Browser extension | Copied the expected application, result works | 181,654 |
| Invoices | Copied the expected application, result works | 175,952 |
| Nothing fits | Did not search, built it from scratch, result works | 33,153 |
| Timer, tools loaded at the start | As above | 148,697 |
| Invoices, tools loaded at the start | As above | 150,004 |

License and attribution were right in every copy. In the first run ([51667997697](https://github.com/thinkstrait/alreadybuilt/actions/runs/51667997697)) the extension request failed its check:
the agent read the matching card and then built the extension itself, and the check could only judge copies. Whether that extension
worked is unknown. The check now judges both ways and reports the choice separately.

Tokens of the texts, counted by the real model:

| Text | Tokens | Target |
| --- | --- | --- |
| `search_apps`, the five longest cards | 667 | 700 |
| `get_app`, the longest | 399 | 700 |
| `use_app`, the longest | 596 | 1,100 |
| Tool definitions, loaded at the start | 567 | 600 |
| Server with tool search (the default), per request | 128 | |
| Plugin with skill and tool search, per request | 248 | |

The first run missed two targets by 4 tokens each (`get_app` 704, tool definitions 604), so the texts were shortened. The validator's
estimate was 8 to 17% below the real count for `search_apps` and `use_app`.

After these runs, a second review led to changes in how `use_app` handles failures (D18). They do not change the measured texts, and the
runs were not repeated. A second client was tested with opencode and a scripted model, not with a real one.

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

WP0 used 89,634 tokens through `claude -p`. The requests of WP5 used 745,994 in the first run and 1,110,324 in the second. The small
calls that count the tokens of the texts are not included. Tokens used by the project's own sessions are not visible from
inside them, so they are not recorded.

## Notes from WP2 for the next packages

- **WP3:** the recipe fields (`setup`, `build`, `run`, `open` and so on) are written by the pipeline from what worked. The date
  of the last push on GitHub is not the date of the last commit on the default branch, so check the commit for the freshness
  rule. Measure `size` with `pipeline/source_size.py`.
- **WP3:** at least one trial project needs internet access at startup, and one needs a sound device. Both would fail in the
  containers of section 6.5.
- **WP4:** use `entries.writer_schema`, then `pipeline/validate.py`. The schema has not been sent to Claude yet.
- **WP3:** `use_app` cannot copy projects with file names that differ only in case, so reject them (D16). The files that it leaves out
  (D17) must not be needed to run the project, so remove them before the build test.
- **WP3, WP6:** a pinned commit can be broken upstream. The trial card `adhocore--go-urlsh` does not compile with Go 1.25 (its `pgconn`
  and `pgproto3` versions do not fit together), which was only seen when WP5 built it.
- **WP9:** loading the tools at the start used about 25,000 fewer tokens than tool search in both requests that were tried, but
  each ran only once. Compare the two before the preregistration (D22).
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
- The harness was tried in containers with a stand-in for Claude Code. No task has run with a real model yet. The measurement was repeated with a
  real one after the change to JSON input ([run 51685627025](https://github.com/thinkstrait/alreadybuilt/actions/runs/51685627025)): all checks
  passed, with 71,219 tokens in the trial and 18,849 in the run that was stopped.
- The image is `ghcr.io/thinkstrait/alreadybuilt-bench-env`, built in
  [run 51687093915](https://github.com/thinkstrait/alreadybuilt/actions/runs/51687093915). The summary of that run has its digest.
- **Waiting for the owner:** (1) the secret `BENCH_REPO_TOKEN`, without which no benchmark run can start; (2) merging the tasks in the private
  repository. GitHub does not start Actions there because of a failed payment or a spending limit, so the check of that pull request cannot run.
  `fetch_private.sh` reads that repository's `main`, so runs need the merge.

## Next steps

1. Start WP3 and continue WP8. WP8 works in the private benchmark repository and must not open `catalog/`, `pipeline/`,
   `server/` or `plugin/` here.
2. WP3 confirms that the pipeline runs in GitHub Actions (D8).
