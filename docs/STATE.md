# State

Last updated: 2026-12-25, after WP6. A new session should be able to continue from this file and
[SPEC.md](SPEC.md). [DECISIONS.md](DECISIONS.md) wins where it differs from the spec.

## Work packages

| WP | State |
| --- | --- |
| 0 | Done. One setting is left for the owner (see below) |
| 1 | Done. See [RESEARCH.md](RESEARCH.md), which ends with input for WP3, WP5, WP7, WP9, WP11 and WP12 |
| 2 | Done. Format, 79 categories, validator and 10 trial cards. See [schema/README.md](../schema/README.md) and D14 |
| 3 | Done. The trial with 50 candidates works end to end. See "Collection trial", [pipeline/README.md](../pipeline/README.md) and D19 |
| 5 | Done. Tests pass and the token targets are met (see below). See [server/README.md](../server/README.md), D15 to D18, D22 and D25 (automatic updates of the catalog) |
| 8 | Tasks, hidden checks and harness are ready. See "Notes from WP8" |
| 4 | Done. See "Cards (WP4)", [pipeline/README.md](../pipeline/README.md) and D23 |
| 6 | Done. 105 applications are published, above the minimums of section 6.8. See "Catalog (WP6)" and D24 |
| 7, 9-13 | Not started. WP7 can start now |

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

## Collection trial (WP3)

50 candidates on 2026-12-24, with Claude Code 2.1.358 and `claude-sonnet-5-6` for the recipes. The searches found 12,425 repositories, of which 3,082
were rejected by their metadata alone.

| Result | Candidates |
| --- | --- |
| Works, started and checked | 13 |
| Works, only built (6 mobile applications and 1 bot) | 7 |
| Rejected: more than 350,000 tokens of source code | 14 |
| Rejected: not an application | 7 |
| Rejected: no commit in the last 24 months | 4 |
| Rejected: security | 3 |
| Rejected: needs Windows | 2 |

- 13 of the 20 worked with the first recipe, 5 with the second and 2 with the third. Their recipes used 491,438 tokens, $1.74 at list price.
  The recipes of rejected candidates are not in that number.
- **Resuming works.** [Run 51679543547](https://github.com/thinkstrait/alreadybuilt/actions/runs/51679543547) was cancelled while applications were
  starting. [Run 51680848206](https://github.com/thinkstrait/alreadybuilt/actions/runs/51680848206) continued it: it repeated no finished check and no recipe.
- One application was first refused with the word "placeholder" as the reason. Such answers are now asked again, and it works
  ([run 51685156186](https://github.com/thinkstrait/alreadybuilt/actions/runs/51685156186)).
- "Works" means that the program started and its first page, output or window was checked. Nobody has used the applications.

## Cards (WP4)

50 applications on 2026-12-24 and 2026-12-25. `claude-fable-5-2` wrote the cards and `claude-opus-5-6` audited them.

| Result | Applications |
| --- | --- |
| Card published | 47 |
| Not a complete application | 1 |
| Card not confirmed after two corrections | 2 |

The first audit confirmed 96% of the statements (1,900 of 1,978). 14 cards needed no correction, 29 needed one and 2 needed two. These numbers include the two cards
that failed, but not the two cards that were written last with version 4 of the prompts.

**The acceptance criterion of at least 95% is met**, by two separate checks of finished cards:

| Check | Cards | Statements supported | Features supported |
| --- | --- | --- | --- |
| Sample audit by `claude-opus-5-6` without the earlier results ([report](../catalog/audits/seed-1.json)) | 30, picked by chance | 1,246 of 1,248 (99.8%) | 186 of 186 |
| Two agents that searched the code themselves | 10 of these 30, picked by chance | 394 of 403 (97.8%) | 66 of 69 (95.7%) |

- The sample audit noticed all 90 false statements that were mixed in. Its share is still too kind: it is the same model as the auditor, and it
  missed what the agents found, such as "weekly" instead of "daily". **Use the lower numbers in the report.** All of these checks are by language models.
- Afterwards the statements that were not confirmed were corrected, and the prompts were changed (version 4). Two cards were
  written with that version ([run 51734848692](https://github.com/thinkstrait/alreadybuilt/actions/runs/51734848692)): `craftcms--server-check` and
  `sopaco--litho-book`, which had been rejected because GitHub named the wrong language. The first audit confirmed 77 of their 80 statements, and
  all were confirmed after one and two corrections. They are not part of the sample audit.
- A card costs about 240,000 tokens, or $1.75 at list price, including those that were rejected.

## Catalog (WP6)

| | Target | Minimum | Now |
| --- | --- | --- | --- |
| Applications | 200 | 100 | 105 |
| Categories | 40 | 30 | 60 |
| Most in one category | 10 | 10 | 6 |
| Main languages | 10 | 8 | 23 |
| Application types | 6 | 5 | 9 |
| Only built, not started | | at most 15% | 8 (7.6%) |

No main language has more than 12% of the applications. 35 more accepted applications wait in `catalog/candidates/` without a card. The catalog grows to 200 after the main
benchmark (section 13.3).

**Collecting.** 460 more candidates in three batches, with a selection that was improved after the first one:

| Batch | Candidates | Started | Only built | Accepted |
| --- | --- | --- | --- | --- |
| Trial (WP3) | 50 | 13 | 7 | 40% |
| [1](https://github.com/thinkstrait/alreadybuilt/actions/runs/51693110269) | 150 | 30 | 0 | 20% |
| [2](https://github.com/thinkstrait/alreadybuilt/actions/runs/51729123614) | 200 | 48 | 7 | 28% |
| [3](https://github.com/thinkstrait/alreadybuilt/actions/runs/51740008723) | 110 | 37 | 1 | 35% |

Why candidates of the three batches were rejected (one was left open, and three of batch 2 were tried again in batch 3):

| Stage | Reached | Rejected there | Most common reasons |
| --- | --- | --- | --- |
| Size, license and security | 459 | 234 (51%) | Too much source code 132, security 50, too small 15, no recent commit 14 |
| Recipe | 225 | 91 (40%) | Not an application 68, cannot run in the sandbox 23 |
| Build and start | 134 | 11 (8%) | Did not start in three attempts |

The recipes of the 140 candidates used 2,925,630 tokens ($8.83 at list price). Those of rejected candidates are not included.

**Cards.** 58 new cards, none rejected in the end. Before any correction the audit confirmed 96% of the statements (2,454 of 2,549). 11 cards needed no correction, 44 one and
3 two. They used 15,808,807 tokens ($111.03 at list price), about 273,000 or $1.91 for each card. All of this came from the plan, nothing was billed.

**Sample audit** ([run](https://github.com/thinkstrait/alreadybuilt/actions/runs/51767702688), [report](../catalog/audits/seed-2.json)): 30 of the 104 cards that existed then, picked by chance. 1,276 of 1,280 statements were
supported (99.7%), and so were all 179 features. The auditor noticed all 90 false statements that were mixed in. As in WP4 this share is probably too kind, because the auditor is the same model that checked
the cards before, and no separate agents checked the new cards. Two of the four objections were real errors in `sopaco--litho-book`, which are corrected. The other two are about the sentence on the test
database that the program adds itself. The audit used 2,336,129 tokens ($11.45 at list price). The report comes from the log of the run, because the secret scan held it back
for two catalog names that end in "api".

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
calls that count the tokens of the texts are not included. The recipes of the final WP3
trial used 491,438 for the 20 accepted applications. Earlier trials and rejected candidates are not included. Tokens used by the
project's own sessions are not visible from inside them, so they are not recorded.

The cards of WP4 used 11,664,124 tokens ($84.11 at list price) and the sample audit 2,394,444 ($11.53). The two cards of version 4 used 312,635 ($2.25)
on top of that. The first test with three cards, a repeat of five rejected ones and the independent check by agents are not included.

## Notes from WP4 for the next packages

- Start "Describe applications" on `main` with `from_branch` and `save_to`. 28 cards together with the project's other work used up the plan's 5-hour
  limit, so 20 to 25 cards for each run fit better. A run that was stopped continues with its id as `resume_run`.
- Run the task `sample` with a new `seed` for every 100 cards (section 6.7).
- **WP7:** if the search misses applications, the rule for `keywords` in `pipeline/prompts/card.md` is the first place to look.
- **WP12:** test again that Claude Code adds no files to a question when its version changes (D23).

## Notes from WP2 for the next packages

- A pinned commit can be broken upstream. The trial card `adhocore--go-urlsh` does not compile with Go 1.25 (its `pgconn`
  and `pgproto3` versions do not fit together), which was only seen when WP5 built it.
- **WP9:** build the plugin with a catalog from `build_db.py --fixed`. Otherwise the server updates it during the benchmark (D25).
- **WP11, WP12:** a workflow that changes entries with `GITHUB_TOKEN` does not start `publish-catalog.yml`, so it must start it
  itself. Only the catalog updates itself, not the server (D25).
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

## Notes from WP3 for the next packages

- **WP4:** the input is `catalog/candidates/*.json`. `fields` are the card fields that the pipeline fills. `notes`, `recipe`, `check` and
  `page_text` are there for the writer. `page_text` comes from the repository, so treat it as data. Screenshots are only in the `screens-*`
  artifacts of the runs, which GitHub deletes after a while. `pipeline/llm.py` calls Claude with a JSON schema and can be used again.
- **WP4:** recipes were written for the test container. A database is at 127.0.0.1 with the password `app` there, and
  `tushar-2223--hotel-management-system` needs a `socat` helper. The card must say what a developer has to set up instead.
- **Growing the catalog:** start "Collect applications" on `main` with `save_to` and `pool_run` 51688386242, whose search results are kept until 24 March 2027.
  Without it the search takes about 25 minutes. Merge each batch before the next one starts, because the selection reads `main`. `resume_run` continues a run, and
  `redo` with `redo_only` repeats single repositories.
- Repositories in `catalog/rejected.jsonl` are not picked again. Delete a line to give a repository another chance.
- `use_app` refuses very long names and leaves out links to agent settings (D18). The pipeline follows the same rules, and none of the 20
  accepted applications is affected.

## Next steps

1. WP7 tests and tunes the search with the 105 cards.
2. Growing the catalog to 200 waits until the main benchmark is done.
