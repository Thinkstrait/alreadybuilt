# Decisions

Newest last. Each entry gives the decision, the reason and what was rejected.

## D1. Names (2026-12-24)

The package, repository and command name is `alreadybuilt`. It is free on npm and PyPI. On GitHub one unrelated
repository has the same name, with 0 stars, which does not conflict. Domain and trademark were not checked.

## D2. The code repository is public from day one (2026-12-24)

Approved by the project owner. This differs from the spec, which publishes everything after the release gates. The gates
in section 12.1 still apply to npm, the MCP Registry and any claim that the tool is ready to use.

## D3. Benchmark tasks stay private until the main test is done (2026-12-24)

Tasks, graders and raw results live in a separate private repository and move here after the main test. Arm D lets the
agent search GitHub, so public tasks and hidden tests could leak and spoil the result. The harness, preregistration and
analysis code stay public. Rejected: one public repository, and publishing only hashes from the start.

## D4. Arm B loads its MCP server with `--mcp-config` (2026-12-24)

Tested with Claude Code 2.1.358 in a clean container (`bench/harness/check_plugin_loading.py`, repeated in CI):

| Flags | Plugin's skill | Plugin's MCP server |
| --- | --- | --- |
| `--plugin-dir` and `--strict-mcp-config` | loaded | **blocked, with no error** |
| `--plugin-dir` | loaded | connected, tools are `mcp__plugin_<plugin>_<server>__<tool>` |
| `--plugin-dir`, `--strict-mcp-config` and `--mcp-config` | loaded | connected, tools are `mcp__<server>__<tool>` |

So arm B passes the server with `--mcp-config` as well, as section 9.5 foresaw. The tool names differ from those a real
user gets, so the skill must name tools without their prefix. Rejected: dropping `--strict-mcp-config`, because then
other MCP configuration could enter a run.

## D5. How usage is counted (2026-12-24)

Totals come from `modelUsage` in the last result message that has one. The
[documentation](https://code.claude.com/docs/en/agent-sdk/cost-tracking) confirms that `modelUsage` includes subagents and
`usage` does not. It adds two points that the spec does not have: one run can emit several result messages with *running*
totals, so they must not be added up, and a crash can zero the last one.

## D6. Claude Code is pinned to 2.1.358 and `--bare` is not used (2026-12-24)

The [documentation](https://code.claude.com/docs/en/headless.md) says `--bare` will become the default for `-p` in a future
release. That would hide the skill list from the agent, so an unpinned upgrade could silently change arm B. Bare mode
also ignores a subscription login.

## D7. Real Claude runs use GitHub Actions, started by hand (2026-12-24)

Cloud sessions keep model credentials away from commands
([documentation](https://code.claude.com/docs/en/cloud-environments.md)), so a nested `claude -p` cannot sign in there. We do
not work around that. The token is an Actions secret instead, which the
[Claude Code GitHub Actions documentation](https://code.claude.com/docs/en/github-actions.md) supports. In a public
repository, logs and artifacts are public too, so:

- workflows that use the secret start only by hand and only on `main`. Pull requests from forks never get it. It is a
  repository secret, so a changed workflow on any branch here could still read it. Only people and sessions with write
  access can do that, and they must not. An environment secret limited to `main` would enforce this;
- only the step that runs Claude gets the secret, never a step that installs or runs third-party code;
- raw logs are not printed or uploaded. **The main benchmark must run from the private repository**, because its tasks
  and logs would otherwise be public. Actions minutes there are limited, so WP8 must check the allowance first.

GitHub allows hosted runners only for work
[related to the repository's own software project](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features)
and not for a disproportionate load. Building and testing this catalog fits, but WP3 and WP8 should keep the load modest.

## D8. The collection pipeline should run in GitHub Actions (2026-12-24)

The cloud session refuses GitHub API calls about other repositories and blocks some hosts that the pipeline needs. See the
table in [STATE.md](STATE.md) for what each place can reach. Search works in both and already returns the license, stars, last
push, size, language, and the archived, fork and disabled flags, which covers most of the prefilter. WP3 confirms this
choice. Rejected: working around the session's limits.

## D9. Less disk than the spec asks for (2026-12-24)

The cloud session has 61 GB free and the spec asks for 100 GB. Work goes in small batches and images are removed after
each one.

## D10. Changes are merged without asking once the checks pass (2026-12-24)

Approved by the project owner for this repository and the private benchmark repository. Changes go through a pull request
to `main`.

## D11. npm comes after the project and its tests (2026-12-24)

The project owner decides about npm later. npm plans to end direct publishing with granular tokens in January 2027
([source](https://docs.npmjs.com/about-access-tokens/)), so the first release will probably need the owner's own two-factor
approval, and trusted publishing from GitHub Actions can follow. WP12 checks the rules again.

## D12. Continue, because no identical product was found (2026-12-24)

WP1 looked for tools that already do this. The details and links are in [RESEARCH.md](RESEARCH.md). The closest ones are:

- `mouseketool`, which is free and searches GitHub live, but has no prepared catalog;
- Congo, which has a library of app frontends, but charges for the source code;
- Butterbase templates, which agents can clone, but only as applications on Butterbase;
- shadcn.io, whose MCP tool finds community templates to clone, but for one interface technology and without checks on its page.

What remains different here is the combination: free, any technology, open source applications that were run beforehand, short
descriptions that also say what is missing, a pinned copy, and a published measurement of the effect. The scan cannot prove
that nothing identical exists, so we make no claim to be the first. Live search is free and common, so arm D (the agent searches
GitHub itself) matters as much as arm A for deciding whether the catalog is needed. Rejected: stopping, and building on
`mouseketool`, because its approach has no catalog, which is the part we want to test.

## D13. Two sources in the spec are read differently (2026-12-24)

RepoMaster's 95% saving comes from a benchmark that supplies a repository for each task, with no arm that builds from scratch, so it says nothing about building from scratch.
LEGO's better score came with a higher cost per task. Later texts must not cite either as evidence that reuse saves tokens.
Section 3.1 of the spec stays as written, and [RESEARCH.md](RESEARCH.md) has the corrected reading.
