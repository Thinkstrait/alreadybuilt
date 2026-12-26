# Handover

For anyone who joins the work on AlreadyBuilt. State of 26 December 2026. [How it works](HOW-IT-WORKS.md) explains the design, so this page only covers where things
stand and what to do next.

## The goal

Coding agents often write applications from scratch that already exist as open source. AlreadyBuilt gives them a catalog of working applications to start from.
The open question is whether that saves tokens without losing quality.

## Where it stands

| Part | State |
| --- | --- |
| Server and plugin | Released on npm as `alreadybuilt` 0.1.1. The catalog updates itself, the server does not |
| Catalog | 403 applications published, the goal is 1000. **Growth is paused** |
| Search | Too weak for the larger catalog. With 279 applications, 16 of 100 test requests written without knowing the catalog had a suitable one, and the search found it for half of them ([results](../retrieval/README.md)) |
| Benchmark | **No saving has been shown so far.** The pilot found none with small applications. It was a trial of the method and is not evidence either way. The main test has not started and is paused |

## What to do next

These need no Claude usage in our workflows, so they are good places to start:

1. **Publish 175 finished applications.** Their entries are on the branch `claude/project-thread-had41m`. It needs a pull request to `main` and green checks.
   The catalog is published by itself after the merge.
2. **Improve the search**, in `server/src/catalog.ts`. The weights and the threshold were tuned for 105 applications. D30 in the
   [decisions](DECISIONS.md) says what was already tried. The best time is after step 1, with 578 applications. Tune only on the development requests and never read single test requests.
3. **Bugs and [suggested applications](../pipeline/README.md#suggestions).**

These wait for the maintainer's go-ahead, because they use a lot of Claude tokens:

4. Write entries for 81 more accepted applications on the same branch, then collect further ones. The last run of "Describe applications" (51937241644) ended with
   a failure, so read its log first.
5. Run the search test again after step 1 and 2.
6. Try the benchmark with larger applications, where copying has more to save. The rules go into the [preregistration](../bench/PREREGISTRATION.md) before the first run.
   The main test only makes sense after that.

## Rules that are easy to break

- **Choose one side.** Whoever works on the catalog, pipeline, server or plugin must not see the private benchmark tasks and tests, and the other way round.
  Otherwise the benchmark is worth nothing. The first three steps above are all on the catalog side.
- **Everything here is public**, also workflow logs and artifacts. No benchmark tasks, raw run logs, secrets or personal information.
- **Ask before you start a workflow that calls Claude**: "Collect applications", "Describe applications", "Retrieval test", "Benchmark run" and "Measurement trial".
  Adding the label `approved` to a suggestion starts one too.
- **Code of collected repositories is untrusted.** It runs only in containers.
- **Never invent a number.** Unknown values stay `[PENDING]`.
- The project must not cost anything: no paid APIs or services.

## How to start

1. Read [How it works](HOW-IT-WORKS.md), [CLAUDE.md](../CLAUDE.md) and the parts of the [decisions](DECISIONS.md) that your work touches.
   Claude Code reads `CLAUDE.md` by itself.
2. Run the checks. The server needs Node.js 22.16 or later, or 24 or later.

   ```bash
   python3 -m unittest discover -s bench/tests
   pip install -r pipeline/requirements.txt
   python3 -m unittest discover -s pipeline/tests
   python3 -m unittest discover -s retrieval/tests
   python3 pipeline/validate.py
   cd server && npm ci && npm run build && npm run typecheck && npm test
   ```

3. Work on a branch and open a pull request to `main`. CI must be green. Write technical decisions with their reasons into `docs/DECISIONS.md`.

| Folder | What is in it |
| --- | --- |
| `server/`, `plugin/`, `plugins/` | The MCP server and the Claude Code plugin. `plugins/` is made by the build |
| `catalog/`, `schema/` | The entries, candidates and rejected repositories, and their format |
| `pipeline/` | Finds, checks and describes applications |
| `retrieval/` | The test of the search |
| `bench/`, `report/` | The benchmark's rules, harness and analysis |

Releases to npm need the package owner's approval (D29).
