# Decisions

Technical choices, newest last. Each entry gives the decision, the reason and what was rejected. Numbers never change. A missing number
was not a technical decision.

## D1. Names (2026-12-24)

The package, repository and command name is `alreadybuilt`. It is free on npm and PyPI. On GitHub one unrelated
repository has the same name, with 0 stars, which does not conflict. Domain and trademark were not checked.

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

So condition B of the [benchmark](HOW-IT-WORKS.md#how-the-effect-is-measured) ("arm B") passes the server with `--mcp-config` as well. The tool names differ from those a real
user gets, so the skill must name tools without their prefix. Rejected: dropping `--strict-mcp-config`, because then
other MCP configuration could enter a run.

## D5. How usage is counted (2026-12-24)

Totals come from `modelUsage` in the last result message that has one. The
[documentation](https://code.claude.com/docs/en/agent-sdk/cost-tracking) confirms that `modelUsage` includes subagents and
`usage` does not. Two more points matter: one run can emit several result messages with *running*
totals, so they must not be added up, and a crash can zero the last one.

Added on 2026-12-29: with `-p`, Claude Code stops subagents and commands that still run 10 minutes after the last turn. The last result then
comes before their work ends and leaves out part of the tokens. One run was cut off like this. The harness now sets
`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, so only the time limit of the run counts. If requests still follow the last result, the run gets
`cut_off`, and the analysis counts its tokens from the log.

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

- workflows that use the secret start only by hand and only on `main`. Pull requests from forks never get it;
- only the step that runs Claude gets the secret, never a step that installs or runs third-party code;
- raw logs are not printed or uploaded. The main benchmark needs more than this, see D20.

GitHub allows hosted runners only for work
[related to the repository's own software project](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features)
and not for a disproportionate load. Building and testing this catalog fits, and the load is kept modest.

## D12. Continue, because no identical product was found (2026-12-24)

We looked for tools that already do this. The details and links are in [RESEARCH.md](RESEARCH.md). The closest ones are:

- `mouseketool`, which is free and searches GitHub live, but has no prepared catalog;
- Congo, which has a library of app frontends, but charges for the source code;
- Butterbase templates, which agents can clone, but only as applications on Butterbase;
- shadcn.io, whose MCP tool finds community templates to clone, but for one interface technology and without checks on its page.

What remains different here is the combination: free, any technology, open source applications that were run beforehand, short
descriptions that also say what is missing, a pinned copy, and a published measurement of the effect. The scan cannot prove
that nothing identical exists, so we make no claim to be the first. Live search is free and common, so arm D (the agent searches
GitHub itself) matters as much as arm A for deciding whether the catalog is needed. Rejected: stopping, and building on
`mouseketool`, because its approach has no catalog, which is the part we want to test.

## D13. Two sources are not evidence for our claim (2026-12-24)

RepoMaster's 95% saving comes from a benchmark that supplies a repository for each task, with no arm that builds from scratch, so it says nothing about building from scratch.
LEGO's better score came with a higher cost per task. Neither may be cited as evidence that reuse saves tokens.
[RESEARCH.md](RESEARCH.md) has the details.

## D14. Changes to the catalog format after trying it on 10 real projects (2026-12-24)

The first draft of the format was tried on 10 repositories in 10 languages (`schema/examples/`). These gaps were found and fixed:

| Change | Reason |
| --- | --- |
| New `backing_services` | Three of the 10 need a server next to the application, such as PostgreSQL. `external_services` means accounts at other companies |
| New `requires` | Most need a certain toolchain, such as PHP 8.5, before `setup` can work |
| New `build`. `run`, `build`, `test` and `port` can be `null` | An extension or a phone app is built, not started. Some projects have no tests |
| New `config_files` | A Java bot reads a file that the user must write, not environment variables |
| New `main_language` | The language quota needs one language per entry |
| `license_file` became `license_files`, with hashes | `use_app` must notice a changed license. Some projects have several license files or a NOTICE file |
| New `open` | A port is not enough: one of the 10 answers only below `/breaklock/`, one needs a key, one has a single `POST` route |
| Setup and run fields are written by the pipeline | They must be the commands that worked in the container, not a guess by the writer of the card |
| `copyright` can be `null` | The Apache-2.0 text names no holder if nobody filled in its template |
| `auth` is a list and has `api-key` | Three of the 10 use a shared token, and one of them also uses OAuth |
| `data_model` can be empty | Some applications store nothing |
| `known_issues` also lists restrictions and is in the decide tier | An agent should know about a proprietary library before it copies the project |
| `schema_version` is not in the search tier | It costs tokens and tells an agent nothing |

Other choices:

- **Tokens are estimated as characters / 2.7.** Claude's documentation gives about
  [3.5 characters per token for older models](https://platform.claude.com/docs/en/about-claude/glossary) and
  [about 30% more tokens since Opus 4.7](https://platform.claude.com/docs/en/build-with-claude/token-counting). A real count
  needs the API. The limits are enforced as errors, so the writer must shorten a card that is too long.
- **`size` counts source code only**, including tests and without dependencies, generated files, data and translations. The
  5,000 to 300,000 token rule uses the same count. Two popular candidates were far above it.
- **A category is chosen by purpose.** `browser-extension`, `cli-utility`, `developer-tool`, `discord-telegram-bot` and
  `game` are for what fits nothing else, because `app_type` already says what kind of program it is.
- **Dates and commits are quoted** and other YAML features are refused, because Python and JavaScript read them differently.
- **If a project offers a choice of licenses**, `license` holds the accepted one that applies here.
- An independent agent checked the work before it was accepted. It compared all cards with the code: 65 of 67 features were
  supported and 2 partly. It also found wrong facts in several cards. All of these were corrected.

Rejected: an `other` category (it would hide gaps in the list), and keeping the trial cards in the catalog (nobody built or
audited those applications).

## D15. Search uses the SQLite in Node.js, and the server is one file (2026-12-24)

- `pipeline/build_db.py` turns valid entries into `catalog.db` with SQLite FTS5. The server only reads it, so it needs no YAML
  parser and sends exactly the text whose length the validator checked.
- The server uses the SQLite that is part of Node.js, so nothing native has to be installed. Its full-text search exists since
  Node.js 22.16 and 24.0. This was found by testing in containers: 22.14 and 22.15 do not have it. Older versions get a clear message.
- The build bundles everything into one JavaScript file, with the licenses of the bundled packages. The plugin has its own copy
  and starts it with `node`, so it works without npm. The built files are not in git. How users get them is still open,
  because a plugin installed straight from this repository would have no server.
- The match score is the share of the query that an application covers, with rare words counting more. BM25 has no fixed scale, so
  it cannot say that nothing fits. It only decides between equal scores. D30 has the threshold.

Rejected: `better-sqlite3` (native code to install), a search index in plain JavaScript (FTS5 is the simpler start), and `npx` in the
plugin for now (needs npm).

## D16. `use_app` reads the project from git without a checkout (2026-12-24)

It fetches the pinned commit and writes the files itself. Git checks the hash of everything it receives, so the content is the
pinned one, and no hook, filter or attribute of the project can run. `git` must be installed. Rejected: the archive from GitHub, whose
content cannot be checked against the commit.

It stops, and removes what it wrote, if a license file differs, a path or link leaves the project, two names differ only in case, or
the project has over 20,000 files or 200 MB. The pipeline rejects projects with names that differ only in case, because they cannot
be copied. A target folder may contain `.git` and `.claude`, which a new project often has before its first file. Any other content
is refused.

## D17. Files that agents, editors or git load on their own are left out (2026-12-24)

Following the advice in [RESEARCH.md](RESEARCH.md): `CLAUDE.md`, `AGENTS.md`, `.claude`, `.cursor`, `.mcp.json`, `.vscode` and similar are not
copied. The answer and `ATTRIBUTION.md` list them. The same goes for a file `HEAD` that would make git take a copied folder for a
repository, because git then runs commands from its settings. The list of names cannot be complete: new agents bring new
names. Rejected: copying them under another name, because they are written for the original project anyway.

## D18. Findings of the independent review of the server (2026-12-24)

A separate agent tried to break the server and found 11 problems. All were changed in code, and those that can be tested here have a test. The
serious ones were: links created in an unlucky order could place a file outside the target folder, a copied folder could act as a git
repository, a tiny repository could use up all memory, and names of files could bring instructions into the answer. Another security review
is still needed before a release.

Another agent then attacked the fixes and found that two were not complete: a write that failed halfway, for example on a full disk,
left `use_app` hanging, and one very long file name could block the server. It also found four smaller problems. All six are fixed and
have a test. Because of this, a path is limited to 1,024 characters and a name to 255, links that lead to agent settings are left out,
and paths in error messages are marked as data.

## D19. How the collection pipeline works (2026-12-24)

It runs in GitHub Actions. [pipeline/README.md](../pipeline/README.md) describes the parts.

| Choice | Reason |
| --- | --- |
| Applications run with normal commands in a toolchain image, not with their own Dockerfile | The card must give commands that a developer can use, and one kind of container is easier to isolate |
| Installing allows only package sources, through a proxy. GitHub counts as one | Many packages load a prebuilt file from GitHub. Nothing secret is in the container |
| An application starts without any network, and with exactly the files that `use_app` copies | The check must cover what a user really gets (D16, D17) |
| A model without tools writes all recipes, Sonnet 5.6 by default. The same answer says if the repository is an application | The model needs the same text for both, so a separate small model would cost more, not less |
| Bots, mobile applications and others that cannot start here are only built | Their share is limited to 15% |
| GPL text in lock files does not count | Lock files describe dependencies, which the project does not contain |
| Semgrep uses our own few rules for malware instead of the public rule sets | The public sets look for ordinary bugs, and [their license](https://semgrep.dev/legal/rules-license) allows only internal use |

**A critical vulnerability alone does not reject.** What counts is whether it is likely to be exploited. A project is rejected if a critical one in a package
that it uses at runtime is on CISA's list of attacked vulnerabilities, or has an EPSS score of at least 10%, or has no CVE number. Packages that
are malware always reject. Other critical ones are counted in the card and named in the notes for its writer.

**Public files say only `security` when a secret, malware or an attack on agents was found.** Naming the finding would point attackers to it.
The report can give this group only as one number.

**A failure on our side is not a rejection.** If GitHub, a scanner or the sandbox fails, the candidate stays open for the next run. A scanner
that gives no report counts as failed, never as clean.

After three failures in the same stage it is rejected as `check_failed`, so nothing stays open forever.

**Programs that can start must start.** In the first trial, 9 of 17 applications were only compiled. So terminal programs now start in a
terminal, and compiling alone is accepted only for mobile applications, bots, desktop and `other` programs.

**An independent agent reviewed the pipeline** and found 15 problems and no way out of the isolation. The serious ones were: a
repository could switch off the scanners with its own settings files, an application could block the machine that checks it or make the host follow its
links, and licenses that we do not know were accepted. All were fixed, and most have a test. Three limits stay: files that a scanner cannot
read in time are skipped, the disk limit does not cover the Android and Flutter images, and a page that hides its own errors can still pass.

**A refusal by the model needs a reason of at least five words.** In the trial it refused a working application with the word "placeholder".
Without a real reason the candidate stays open.

Rejected: storing the state in a database.

## D20. Benchmark runs use this repository's Actions, with tasks and results kept in the private one (2026-12-24)

A private repository of a free organization has [$12 of Actions use a month](https://docs.github.com/en/billing/concepts/product-billing/github-actions),
which is 2,000 minutes on a standard Linux runner. 420 runs of up to 60 minutes, plus grading, do not fit. Standard runners are free
in public repositories. So the workflow is here, and each job fetches its task from the private repository and stores the result there:

- `batch.py` writes all output to a file that goes to the private repository. The public log shows only a run's number and "ok" or "failed".
  There are no artifacts. What stays visible is when a run started and how long it took;
- a new secret, `BENCH_REPO_TOKEN`, opens only the private repository. Only the steps that fetch and store get it. The agent's container
  sees nothing but the prompt and an empty folder;
- this testing belongs to this repository's own software project. At most a few jobs run at once, to keep the load modest.

This replaces the last rule of D7. Rejected: paying for minutes, a self-hosted runner (it must stay on for weeks), and cloud
sessions (they cannot sign in for `claude -p`, D7).

## D21. The rules around a benchmark run (2026-12-24)

- **Same machine for everyone.** Agent and result use one image with the common languages and databases (`Dockerfile.run`), because the tasks
  allow every technology. It is built once and then used by digest.
- **Same delivery rules in every arm.** They are part of the prompt: `run.sh`, and a folder for the data that is empty for a new application. The
  data folder is there because without it, data left over from the agent's own trials would decide the checks.
- **Technology.** If the user asked for a technology, a critical check looks for it in the delivered files.
- **Questions.** If the agent stops without a `run.sh`, it gets the same fixed answer, at most twice. The tool for asking the user is
  turned off in all arms, because nobody can answer it. Answering needs JSON input, with which Claude Code 2.1.358 starts before the MCP servers
  have connected. `MCP_CONNECTION_NONBLOCKING=0` makes it wait, as it does with text input. CI checks this.
- **Arms C and D** differ from A by one sentence at the end of the prompt (`ARM_TEXT` in `batch.py`), and C by the project in the folder.
  All arms have the same internet access. D gets no GitHub account, so its search has the limits of an anonymous user.
- **Stopped runs.** A run that ends with an error, at the time limit or at the safety limit counts as failed, even if its application passes.
- **Judges** see the request, code and screenshots, but no license or attribution files and no line in a text file that names this project.

## D22. Tools are loaded through tool search, as Claude Code does by default (2026-12-24)

Claude Code then sends 128 tokens for the server in each request instead of 567, and most sessions do not create an application. When
one does, the agent needs one more step to load the tools. In two requests that ran once each, loading them at the start
used about 25,000 fewer tokens in total. That is too little evidence to make every other session pay. Both can be compared before the main benchmark. Rejected
for now: `alwaysLoad` in the plugin.

## D23. How the cards are written and verified (2026-12-24)

`pipeline/describe.py` does this. [pipeline/README.md](../pipeline/README.md) describes the steps.

| Choice | Reason |
| --- | --- |
| Fable 5.2 writes, Opus 5.6 audits | The strongest model writes, and the auditor must be a different one |
| Neither model has tools. A small repository is shown completely, for a larger one the model first names files and search words | A model that reads files itself could be talked into reading the login token, and logs here are public |
| Every statement of the card is audited, not only features and `not_included` | An agent trusts the rest as well |
| A statement that is only partly right counts as wrong | It is the stricter reading of "supported" |
| After two corrections, statements that are still not confirmed are deleted | Deleting adds no new statement. The application is rejected only if the card is not valid without them |
| The writer can still reject something that is not a complete application | It is the first model that sees the code |
| The program itself adds which database the commands expect | The commands come from a test container, and this must not be forgotten |
| Finished cards that would break a share stay in `catalog/waiting/` | They can be published later without writing them again |
| The sample audit adds false statements | A high share means little if the auditor approves everything |

**No screenshots.** The card uses the text of the first page instead, because the pictures are deleted with the
artifacts of the run. Rejected: an agent with file tools as the writer, and one question for each statement, which would send the same code about 40 times.

**After the first three cards** a correction gets only the files that it is about, and nothing is written to the prompt cache, because every question is asked
once. One card with two corrections had cost $11.80 at list price. Email addresses are removed from the copyright line of a card. The license file
in the copied project keeps them.

**After the sample audit** (results in [HOW-IT-WORKS.md](HOW-IT-WORKS.md)) an independent agent reviewed the program and found one serious and several smaller problems:

- Claude Code adds a file to a question if the text contains its path after an `@`, even without tools. A repository could make it read files in the
  container. The agent could not reach the token this way. The setting `CLAUDE_CODE_DISABLE_ATTACHMENTS` stops it, which was tested with version 2.1.358.
  **Test it again when that version changes.**
- A kept answer now counts only for exactly the same question, so a resumed run cannot use an old audit for a new statement.
- `name` and `keywords` are audited too. The first 45 cards were written before that. Their names and keywords were only read through.
- The auditor is no longer told that it sees all code if a file was cut or could not be read.
- A sample passes only if it was picked by chance, has at least 30 cards, and its auditor noticed 90% of the false statements.

The independent check of ten cards did not confirm nine statements. Eight were corrected. The category of `seanwong17--building-sunlight-simulator`
stayed, because no other one fits better. The corrections were made by an agent and not by the card writer.

## D24. How the catalog was filled (2026-12-25)

| Choice | Reason |
| --- | --- |
| Small repositories, common languages and descriptions with words such as "app" or "self-hosted" are picked first | A quarter of the first 150 candidates were libraries, plugins or skills, and many others were too large. These signs reject nothing |
| Mobile applications and bots are picked only as far as they fit in the 15% | They can only be built in the sandbox |
| Publishing stops a little above 100 | The benchmark needs a fixed catalog. Growing to 200 comes after it |
| Cards were written first for categories and languages with few entries, and last for tools that are only for agents or programmers | The catalog should be varied, and a user who wants an application rarely wants an MCP server |
| If GitHub names a template or style language as the main one, the language with the most source code counts | GitHub called PHP projects Blade or Hack |
| 20 stars stayed the minimum | No category had to fall back to 5 stars |

**The selection is a bias.** The catalog has more small projects than GitHub as a whole, and none that needs Windows, special hardware or a private account to start. The report
must say so. Rejected: a higher limit for source code and lowering the number of checks to accept more candidates.

## D25. The catalog updates itself from a branch of this repository (2026-12-25)

Users should always have the newest catalog without doing anything, and hosting must cost nothing. The YAML files stay the
source. When they change on `main`, `publish-catalog.yml` builds `catalog.db`, checks it with the code of the server, and puts it on the
branch `catalog-v1`, which has only this one commit. The server asks for it at the start and every hour.

- **With git**, which `use_app` needs anyway. It works with the proxy settings people already have, checks the content by its hash, and
  asking if something changed costs almost nothing.
- **Independent of searches.** The time of a request says when a server runs, and nothing about what someone does with it.
- **Never backwards.** The server only takes a catalog with a later date than its own, and only if format, integrity and
  sources are right. Otherwise the last good one stays.
- **A catalog without a date is fixed.** `build_db.py --fixed` makes one for the benchmark, and trial cards never have one. So the
  runs do not depend on a setting inside the container.
- The requests always go to github.com, even if someone lets git use a mirror or SSH for GitHub. Otherwise a check in the background could
  ask for a key. Whoever reaches GitHub only through a mirror keeps the catalog that came with the server.
- A new table format gets a new branch. Older servers keep `catalog-v1`, so it must be built as long as they are in use.

The trust is the same as for the server itself: whoever can write to this repository can change both. `use_app` still checks the commit and
license of every application.

Only the catalog updates itself. D29 says how new versions of the server reach users. Rejected: a hosted database (costs, and
queries would leave the machine), files of a GitHub release (replacing one is not atomic), `fetch` in Node.js (ignores proxies in
Node.js 22 by default), and signatures (the key would be in the same repository's secrets).

An independent agent found 8 problems before the merge. The serious one was that the server did not start without a home folder. All were
fixed or, for mirrors, written down here.

## D26. CI runs once for each change, and on macOS once a week (2026-12-25, changed 2026-12-29)

GitHub often has no free macOS machine. After about 15 minutes it cancels the job without running it, and the whole run counts as failed.
At first the server was tested on macOS on every push to `main` and in pull requests that could affect it. That marked commits as failed that had no
fault, and a warning that is usually false gets ignored. So macOS is now tested every Sunday, and whenever the workflow "CI" is started by hand. Do that before a
release and after a change that depends on the system, such as paths or starting processes.

The price is that a fault that only macOS shows can stay unnoticed on `main` for up to a week, or longer if the weekly job finds no machine either. Linux and
Windows still run every time.

A longer time limit for the macOS job would not help. It counts only from the moment a machine is found.

CI also ran twice for each pull request, for the push and for the request. Now it runs on pull requests and on pushes to `main`. This gives the
same coverage for everything that reaches `main`, because the run of a pull request tests it merged into `main`. The secret scan also runs on every push to any other branch
(`secret-scan.yml`), because all branches are public.

## D27. Copyright and credit (2026-12-25)

ThinkStrait Yazılım Hizmetleri Limited Şirketi holds the copyright, and Mithat Sinan Ergen is named as the creator. Both are in `NOTICE`, because
`LICENSE` stays the unchanged Apache-2.0 text, which tools recognize, and Apache-2.0 asks everyone who passes the code on to keep a `NOTICE`
file. The build puts it next to the license in the package and the plugin.

## D28. The rules for the result are fixed before the pilot (2026-12-25)

They are in [`bench/PREREGISTRATION.md`](../bench/PREREGISTRATION.md), with the code that applies them. These points were open or differ from the
first plan:

- **Overhead is measured from the logs.** Comparing whole runs would need about 40 repetitions to see 5%, because identical runs differ
  a lot. The first real run shows the size of the problem: the steps that only called AlreadyBuilt were 11% of the tokens of a small
  task, but 3% of the list price, because nearly all of it was read from the cache.
- **A difference needs both the interval and the test.** In a simulation without an effect, a bootstrap over 6 tasks alone was wrong in 15% of cases.
- **Success near 100% is not certainty.** The interval for quality has a minimum width that depends on the number of tasks.
- **Labels with too few tasks are filled up from others**, so that the test keeps 40 tasks. The share of requests that fit is reported as a result.
- **Harm where nothing fits** can prevent a strong result, even if the tool's own steps are cheap.
- **Killed runs** count with the tokens in their log. An agent that dies while working, or an application that breaks the grader twice, has failed
  and is not run again, because that would hide it.
- **At least 36 tasks**, because with fewer the interval for quality can never be narrow enough.
- The pilot takes development tasks from all labels where possible. Otherwise it might not contain a single copied application.

An independent agent checked the document against the code with made-up data and found 12 problems. All were fixed before the first run of the pilot.

Rejected: a higher limit for the overhead (it would be chosen after seeing a number), and new tasks that fit the catalog better (they would no
longer be independent of it).

## D29. Users start the server with npx, and a release needs the owner's approval on npm (2026-12-25)

**How new versions reach users** (open since D25): `npx -y --prefix=~/ --fetch-retries=0 --fetch-timeout=5000 alreadybuilt@latest`. npx asks npm for the
newest version at every start, which takes about half a second. Measured with npm 10.9.9, 11.21.3 and 12.2.3:

| Situation | With the two `--fetch` settings | Without them |
| --- | --- | --- |
| No connection, or npm cannot be found | Starts the last version after about 0.5 s | About 70 s (no connection) |
| The network never answers | Starts the last version after about 5.5 s | Not measured |
| Slow download, 20 kB/s | Works, 12 s for the first start | Not measured |
| npm answers with an error, such as 503 | Does not start | Not measured |

Claude Code waits 30 seconds for a server, so without the settings it would be missing whenever there is no connection.
`e2e/npx-install.mjs` tests the command from the README on Linux, macOS and Windows, with Claude Code.

**An independent agent reviewed the server and the release again.** It found one serious problem. npx reads `.npmrc` and `package.json` of the project
the agent works in, and puts its `node_modules/.bin` first on the PATH, so a project copied with `use_app` could run its code at the next start.
Now `--prefix=~/` makes npx ignore those files, `use_app` leaves out `node_modules` and programs named like npx and node, and git is never taken from `node_modules/.bin`. None
of the 105 applications has such files. What remains is a program called `node` in a stranger's project that the user opens and trusts. That affects every server
started with npx, and the README says so. `use_app` also refuses to copy into settings folders of agents. Smaller findings were fixed as well.

**There are two copies of the plugin.** People install `plugins/alreadybuilt` directly from this repository (`.claude-plugin/marketplace.json`). It starts the server
with npx. `plugin/` contains the server itself, because the benchmark needs a fixed catalog that no download can change. The build makes the first
from the second, and CI fails if it was not updated. Rejected: a link between the folders, because git on Windows often writes links as text files.

**Releases** are made by `release.yml`, started by hand on `main`. It can only stage a version. The owner approves it on npmjs.com with
two-factor authentication, so nobody can release with a stolen token or by writing to this repository alone. The first version used a token
that could only stage. Since then npm trusts the workflow and its environment `npm` directly, and no token is stored.
`server/package.json` stays private, and only the copy made by `scripts/pack.mjs` can be published. That avoids an accidental `npm publish`.

The MCP Registry gets a version after npm has it. It pins that version, so clients that install from there update when they choose to.

## D30. The search is tuned on 85 development requests (2026-12-25)

[retrieval/README.md](../retrieval/README.md) describes the test. Two things changed:

- **Kinds of programs are ignored in a query**, such as "command line" or "browser extension". The filter `app_type` is for that. Before, a
  request for a password manager in the terminal found three other terminal programs first.
- **The threshold is 0.5 instead of 0.4.** At 0.45 more unrelated applications are shown, and at 0.52 suitable ones begin to disappear.

Of the development requests written from categories, 9 of 11 now have a suitable first result instead of 8. Among the free ones, the search says
no in 44 of 49 cases without a suitable application instead of 40, and among those by category in 11 of 24 instead of 8. The weight of the fields made almost no difference between 0.4 and 0.8, so it stays at 0.6.

**The search cannot know which functions are missing.** Most results that are still wrong have the right topic but fewer than half of the requested functions, such as a
flashcard site without spaced repetition. A query of a few words does not contain these functions. The agent sees them in `get_app` and decides there.

Rejected: a list of word forms such as tracker and tracking (no better result), a lower weight for words such as "manager" (one unrelated result less in one set, one more in
the other), new keywords for the cards and semantic search. The first search misses two suitable applications, and one of them is found with the
second query that the skill allows. Two cases are too few to justify writing 105 cards again. Semantic search needs a model on every user's machine, and finding more with the right topic would not help to say no.

**The test missed two of its thresholds, and the search stays as it is.** [The results](../retrieval/README.md) show why: the second query finds the 6 missed
applications of the set by category, though none of the 5 in the free set, and most wrong answers are at least related. Tuning cannot fix the second problem, and a catalog with more suitable applications matters more than the search.
Only the sums of the test requests were looked at, so the same requests can test a later version.

## D31. Anyone can suggest an application, and a maintainer approves it with a label (2026-12-25)

The form has one field, a GitHub link. [pipeline/README.md](../pipeline/README.md#suggestions) describes the steps.

| Choice | Reason |
| --- | --- |
| Anyone can suggest any public repository | Its license decides whether it may be used, not who suggests it |
| Checks before the approval use no model, so the application is not started yet | Starting it needs commands that a model writes. Strangers must not be able to use up the Claude plan |
| No minimum of stars, and the rules about names and descriptions only give a remark | They are guesses for a search with thousands of results. Here a person decides |
| The approval is for one commit | Otherwise the code could be exchanged between the check and the approval |
| The label counts only if an admin or maintainer set it after the last check, and if the title was not changed since | Whoever opens an issue can change its text and could show the maintainer another project |
| At most 6 approved applications a day (3 until 31 December 2026) | The Claude plan is shared with other work. What is above the limit starts by itself on a later day |
| At most 5 suggestions a day for each person and 30 in total are checked | So that nobody can keep the machines busy |
| Results are committed directly to `main` | The approval is the decision. The workflow runs the validator and the secret scan itself, because its push starts no CI |

This extends D7: besides a start by hand, the approval of a maintainer or the daily run that continues approved suggestions can now start a workflow with the
Claude token. The rest of D7 stays as it is. The address is the only thing that is taken from an issue, and no text of an issue reaches a model.

Since 2026-12-29 the label `second account` lets a run use another Claude subscription, as the benchmark workflow already can. It is a label because the approval starts the
run at once, so there is no moment to choose an input.

Since 2026-12-31 an issue with that label starts without the daily limit and does not count for it, if the approval of an issue with the label started the run. The
limit protects the shared plan, and this run does not use it. Only a maintainer's approval starts anything, so strangers still cannot use up a plan. All other checks
are the same. A run by the schedule or by hand uses the shared plan, so the limit holds there for every issue.

An independent agent attacked the design before the merge. It found no way to the token, to write access or around the approval, and seven smaller problems. Six were
fixed, such as an application that prints a fake key and so stops the results of the others. The seventh is a limit: a project that was renamed on GitHub is not
recognized as one that is already in the catalog.

Rejected: publishing without an approval (strangers choose the code), a pull request for each application (a second approval for the same decision), and a list outside
GitHub (another service).

## D32. Growing the catalog to 1000 applications (2026-12-25)

A card cost about 257,000 tokens on average, $1.82 at list price, most of it for sending the same code again. The rules for what counts as confirmed stay the same, but
a second method, `light`, spends less:

| | `full` | `light` |
| --- | --- | --- |
| Writer | Fable 5.2 | Sonnet 5.6 |
| Auditor | Opus 5.6 | Opus 5.6 |
| Code in one question | 200,000 characters | 100,000 |
| Who chooses files of a larger repository | The model that asks | Sonnet 5.6 |
| Statements that the first audit does not confirm | Corrected and audited again | Up to three are deleted at once, as long as the card stays valid. More are corrected |

**Trial.** 20 applications that already had a card, picked by chance from those of the two sample audits, got a second one with `light`. These cards were not published.

| | `full` | `light` |
| --- | --- | --- |
| Tokens for each card | 271,000 | 213,000 |
| List price for each card | $1.94 | $0.80 |
| Statements confirmed by the first audit | 843 of 878 (96%) | 862 of 905 (95%) |
| Statements confirmed by a sample audit of the finished cards | 99.8% and 99.7% in the two earlier samples of 30 | 864 of 868 (99.5%), and all 131 features |
| Statements deleted | 0 | 18 |

The sample audit noticed all 60 false statements that were mixed in. As before, its share is probably too kind, because it is the model that audited the cards.
Of the 85 development requests of the retrieval test, 2 got a slightly different answer, and the measured score of the requests by category stayed the same. So `light` is the default now.

Most of the remaining tokens went to audits that were repeated with all code. So afterwards `light` was changed again: a repeated audit gets a third of the code, the auditor gets no
README and looks for more code only once. What it still cannot confirm is corrected or deleted as before. A sample audit of 30 of the then 233 cards, old and new ones, confirmed
1,280 of 1,284 statements (99.7%) and noticed all 90 false ones ([report](../catalog/audits/seed-3.json)).
The next one, 30 of 390 cards, confirmed 1,286 of 1,292 (99.5%) and noticed all 90 false ones ([report](../catalog/audits/seed-4.json)).
What a sample audit does not confirm is corrected in the card.

`light` allows three corrections instead of two, and a card may break a formal rule five times. Before, about one in ten applications was lost although it worked, mostly because a single field
such as the languages of the interface was not confirmed.

Other changes for a larger catalog:

- **The limit for a category grows with the catalog**, to 4% of it. With 10 for each of 79 categories, 1000 applications would not fit.
- **Applications with up to 800,000 tokens of source code are accepted**, before 300,000. The size rule rejected more candidates than any other check after the download, and the
  [retrieval test](../retrieval/README.md) gave a weak hint that larger applications fit more often. An agent does not read a project completely in order to change it. Repositories that
  were rejected only for a size below the new limit are tried again. D36 raised the limit again.
- **Categories that small organizations need are picked three times as often** as others, and terminal programs later than others, because that is where the retrieval
  test found the gap between requests and catalog. The list is `WANTED` in `discover.py`. It comes from that public test and not from the benchmark.

Rejected: cards without an audit, and an auditor that is the same model as the writer.

## D33. A long project is measured as one application in stages (2026-12-27)

A benchmark of applications that are built in one go cannot show what AlreadyBuilt does in a project that goes on. So a plan can now build one application in stages.

| Decision | Reason |
| --- | --- |
| Each stage is a new session in the folder of the stage before | Real projects are continued in new sessions. One long session would mostly measure its own growing conversation |
| Only code and Git history are handed over, not installed packages | `run.sh` installs them, and the result stays small enough to store |
| The code is packed before the checks run | They start the application, which can leave files that no agent has written |
| A stage starts from what the one before left, even if checks fail | Repairing or repeating it would hide the costs of a bad start |
| All earlier checks run again after each stage | A cheap stage that breaks older functions is no gain |
| A tiny request first asks how much of the subscription is used, and nothing starts above the limit of the plan | A run that stops halfway costs tokens and gives no result |

Rejected: one very large request. The checks could only say at the end that something went wrong, and nobody works like that.

## D34. The published plugin starts a fixed version and is ready for two marketplaces (2026-12-27)

The [checks of Anthropic's plugin directory](https://claude.com/docs/plugins/pre-submission-checklist) block a plugin that starts a package with `@latest`, or that has no README in
its own folder. Cursor asks for a manifest of its own and a README. So `plugins/alreadybuilt` changed, and `plugin/`, which the benchmark uses, did not.

| Decision | Reason |
| --- | --- |
| The plugin starts `alreadybuilt@<version>`, no longer `@latest` as in D29 | Required by the directory. Reviewed code also cannot change without a new version of the plugin. The catalog still updates itself |
| The version is `PUBLISHED` in `server/scripts/build.mjs`, and is raised after a release and not with it | The marketplaces follow `main`. A version that npm does not have yet would not start for new users |
| The version of the plugin is the version of the server that it starts | Users get an update only if the number of the plugin changes |
| One folder with two manifests, `.claude-plugin` and `.cursor-plugin` | The skill and the server are the same for both |
| The server is still not part of the plugin | It is one bundled file with a database. The directory holds binary files and files above 256 KiB for a reviewer |

A package from npm is held for a reviewer of the directory even with a fixed version. That is accepted. The command for users without the plugin stays at `@latest`.

## D35. A variant of the plugin in which a cheaper model reads the copied application (2026-12-26)

Reading a copied project is work that a cheaper model may do as well. Whether that lowers the cost without losing quality is **not known yet**: `[PENDING]`.
So it is a second plugin folder, [`plugin-reader/`](../plugin-reader/README.md), and `plugin/` stays exactly as it was, so that both can be compared.

| Choice | Reason |
| --- | --- |
| Only step 4 of the skill `new-app` differs, and a test checks that. The build copies the same server, catalog and manifest into both | A difference in the result must come from the reader |
| A skill with `context: fork` and `background: false` starts the reader | Claude Code then always waits for the summary. An agent that is started directly runs in the background by default, and the main model could read the project itself meanwhile |
| Claude Haiku 5.5 with medium effort, set by its full name | It is the cheapest current model, and a new version cannot change a comparison unnoticed |
| The reader has only `Read`, `Grep` and `Glob` | It reads a stranger's code, so it must not be able to run, change or send anything |
| The summary says what was not checked, and the main model still opens the files that it changes | A gap in the summary becomes a repair later. Claude Code also requires reading a file before editing it |

`server/e2e/check_reader.mjs` tests this with Claude Code 2.1.358 and a simulated model: who reads, with which tools and effort, and that the main model gets the
summary but not the code. It cannot show how good the summaries of a real model are.

Two things matter for a measurement. Usage must be counted for each model, because fewer tokens of the main model can mean more in total. And the main
model decides whether it calls the reader, so a run counts as a test of it only if `modelUsage` lists the cheaper model.

Rejected: reading inside the MCP server (it never calls a model and needs no account), a switch in the environment (the skill is a fixed text and cannot depend on it), and
giving the variant to users before it has been measured.

## D36. Applications with up to 1,200,000 tokens of source code are accepted (2026-12-29)

The limit was 800,000 (D32). A complete application of about 1.08 million tokens was too large for it. The old number was a choice and was
never tested, and neither is the new one: whether an agent still gains from a copy this large is not known. Lowering the limit again
also means removing the larger applications that were added until then, because `validate.py` checks the whole catalog against it.

The other steps were checked for the same size:

| Step | Result |
| --- | --- |
| Scanners | On 1.19 million tokens of Python code from one public package, on 4 processors, Gitleaks took 1 s, Semgrep 3 s and ScanCode 39 s. Their limits are 300, 600 and 900 s. OSV-Scanner was not timed |
| Writing and auditing a card | Works as before. A question holds at most 200,000 characters of code, so already above about 74,000 tokens the model picks files and searches in all of them |
| Copying with `use_app` | Its limits are 20,000 files and 200 MB, and do not depend on tokens |
| Size of the repository on GitHub | Stays at 400,000 KB. It includes the history and pictures, so a project can still be rejected for it |
| Installing and starting | Not tested at this size. The limits for time, memory and disk are unchanged |

154 repositories in `rejected.jsonl` were rejected only for a size between the two limits. They can be picked again the next time somebody starts a collection. Nothing starts by itself.

Rejected: an exception for single applications (the rule would no longer say what is in the catalog), and no limit at all (412 rejected repositories are still above the new one).

## D37. A program counts how complete each translation is (2026-12-31)

6 of the 13 cards that failed the audit failed only because of `ui_languages`. The writer and the auditor saw the names of the translation files, but
rarely their content, so both guessed. The refused card of one application left out Japanese, where 81% of the texts are translated. It also named Korean, Latvian and
Bengali, where 1% to 8% are translated, and the auditor did not object to those.

`pipeline/translations.py` now compares every translation file with the English one. The result, how many texts are there and how many differ, is part of what
both models see. The writer names a language if more than half of its texts are translated. The prompt of the auditor and the rules for
what counts as confirmed did not change, so a card with a wrong list is still refused.

The program reads JSON, YAML, PO, XLIFF, PHP, JavaScript, TypeScript, Python and simple `name = text` files with plain patterns. It does not know which languages the
application offers, and it does not find texts in other formats. Then the models have to look at the code, as before.

The 6 applications were removed from `rejected.jsonl`, because a card that failed is not written again for the same commit.

Rejected: deleting the field when it is not confirmed (the card would lose a fact that people choose by), and telling the auditor to accept incomplete lists.

## D38. A run for approved suggestions uses up to four machines (2026-12-31)

The scans and the installing and starting of the applications went one by one. In a run of 65 minutes they took about 53. `suggestion-add.yml` now splits both steps
over up to four machines, in the same way as `collect.yml`. A new first job chooses the applications once, so that all machines have the same list and no application is
checked twice or forgotten. If a machine fails, only its applications stay open.

The checks, the number of attempts and the audit are the same. Still only one run works at a time, because two runs would write to the same catalog.
Writing the start instructions and the cards was already done for several applications at once.

Rejected: more machines (the number of jobs at the same time is limited for the whole organization, and new suggestions need machines as well), and several runs at the same time.

## D39. "Crown Copyright" in a license file names the holder (2027-01-01)

Software of the British government usually has a plain MIT license with a line such as `Copyright (c) 2022 Crown Copyright (Department for Education)`.
ScanCode reads the two words "Crown Copyright" as a proprietary license, so `license_check.py` refused these applications with
`LICENSE is MIT AND LicenseRef-scancode-proprietary-license`, although the license is MIT.

The check now leaves out this one match, and only if it is at most two words long and the whole line says nothing more than the holder, a year and the department.
Everything else in the file must still be an accepted license. A line such as "Crown Copyright. All rights reserved." is still refused, and so is any other
license in the same file.

Rejected: ignoring short matches in all license files, because "strictly confidential" in a license file does mean something.
