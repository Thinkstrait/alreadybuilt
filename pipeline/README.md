Collection pipeline: discover, filter, license, security, build and run, then describe and verify. See
[HOW-IT-WORKS.md](../docs/HOW-IT-WORKS.md) for an overview, and D19, D23 and D24 in [DECISIONS.md](../docs/DECISIONS.md) for the reasons.

| File | Stage |
| --- | --- |
| `collect.py` | The command line, the state and the results. Start here |
| `discover.py`, `search_terms.yml` | Search GitHub, filter by metadata, pick a varied set |
| `source_size.py` | The size rule and the `size` field |
| `license_check.py` | Decide from ScanCode's findings |
| `security_check.py`, `rules/` | Decide from gitleaks, osv-scanner and semgrep, and look for text that attacks an agent |
| `recipe.py`, `prompts/`, `llm.py` | A model without tools writes the commands. They are checked before use |
| `sandbox.py`, `images/`, `run_app.py` | Install, start and check in isolated containers |
| `describe.py`, `code_view.py`, `prompts/` | Write the cards, audit them with another model, check a sample. See below |
| `suggest.py` | Suggestions from the issue form. See below |
| `remove.py` | Removes a project whose owner asks for it, and keeps it out |
| `entries.py`, `validate.py` | Read, write and check catalog entries. Use `load` and `dump`, not a YAML library directly |

## Run it

The normal way is the workflow "Collect applications" on `main`. The inputs `count`, `categories` and `min_stars` choose what to
collect, `resume_run` continues an earlier run, and `save_to` names the `claude/...` branch that gets the results.
With `resume_run`, `redo` forgets results from a stage on, for all repositories or only for the ids in `redo_only`.

The same stages run on any machine with Docker and passwordless sudo (`python3 pipeline/collect.py --help`). Build the images
first: `alreadybuilt-scancode` and `alreadybuilt-check` from `images/`, and `alreadybuilt-bench:cc-2.1.358` from `bench/harness`.

Every stage writes one file per candidate and skips candidates that have it, so everything can be stopped and started again.

## Results

- `catalog/candidates/<id>.json`: an application that works. `fields` are finished entry fields, `notes` are facts that the card must
  mention, and `recipe`, `check` and `page_text` are the evidence.
- `catalog/rejected.jsonl`: every rejected repository with stage, code and reason. If the code is `security`, the file does not say
  more on purpose.

## Write and verify cards

Start the workflow "Describe applications" on `main`. `save_to` names the `claude/...` branch that gets the results, and `from_branch` the
branch whose candidates are used. If the plan limit stops a run, start it again with its id as `resume_run`: no answer is asked twice.

- **`write`** takes candidates without a card. One model writes the card, `validate.py` checks it, and another model judges every statement
  against the code. Statements that are not confirmed go back to the writer, at most twice. What is still not confirmed is then deleted. If the card
  is not valid without it, the application is rejected with the stage `describe`.
- **`method`**: `full` is the first method. `light` costs much less, because it shows less code, uses a cheaper writer and deletes up to three
  unconfirmed statements instead of having them corrected (D32).
- **`sample`** audits 30 random cards from scratch. It hides the cited files and adds statements that are false on purpose, to see whether the auditor notices them.
  The report is `catalog/audits/seed-<seed>.json`. `passed` needs at least 95% supported statements, both overall and for the features.

Results: `catalog/entries/<id>.yml` are published. `catalog/waiting/<id>.yml` are finished, but would break the limit of 15% for applications that were
only built, or the limit for a category (10, and 4% of a catalog with more than 250 applications). Every later run publishes those that fit by then. `catalog/card-log.jsonl` has the audits and tokens of each card.

## Suggestions

Anyone can suggest a repository with the issue form. The label of an issue says where it is:

| Label | Meaning | What a maintainer can do |
| --- | --- | --- |
| [`ready to approve`](https://github.com/thinkstrait/alreadybuilt/issues?q=is%3Aissue+is%3Aopen+label%3A%22ready+to+approve%22) | Size, license and security are fine | Add `approved`, or close the issue to decline |
| `approved` | Waits for its turn, at most 6 a day (`APPS_PER_DAY` in `suggest.py`). With `second account` it starts at once | |
| `adding` | Is built, started and described | |
| `added` | The entry is in the catalog, or in `catalog/waiting/` | |
| `not accepted` | A check failed. The issue says which one | |
| none of these | The check failed on our side, or there were too many suggestions that day | Add `check again` |

- `suggestion-check.yml` does the first checks. It has no secret and asks no model.
- `suggestion-add.yml` runs after the approval: recipe, start, card, audit, commit to `main`, publication. If it does not finish, the issue goes back to
  `ready to approve`, and a new approval tries again. If the plan limit stopped it after the application had started, that is run again too.
- If the issue already has the label `second account` when `approved` is added, that run uses the subscription in the secret `CLAUDE_CODE_OAUTH_TOKEN_2`, for example
  because the first one has reached its limit. It holds for everything that run picks up. In that run, issues with this label start without the daily
  limit and do not count for it. A run by the schedule or by hand always uses the first one.
- Only someone with the role admin or maintain can approve, and only the commit that was checked is used. If the title was changed after the check, the approval does not count.
- The labels must exist in the repository, because an issue form does not create them. `pick` and `answer` need the exact names in `suggest.py`.
- A project that was renamed on GitHub since it was added is not recognized as known.
- A project that `remove.py` took out cannot be suggested again. Other rejected projects can.

## Secret scan before a commit

Both workflows run `scan_staged.py` before they commit to the `save_to` branch, because CI scans every branch and one finding there makes the
checks of all pull requests fail. A card or candidate with a finding is not committed, and the run shows a warning with its file, rule and line. Read
that line in the artifact of the run. If it is harmless, add `path:rule:line` to `.gitleaksignore` on `main` and start the workflow again with `resume_run`.

## Tests

    pip install -r pipeline/requirements.txt
    python3 -m unittest discover -s pipeline/tests
    SANDBOX_TESTS=1 python3 -m unittest discover -s pipeline/tests -p 'test_sandbox.py'    # needs Docker
    SANDBOX_TESTS=1 python3 -m unittest discover -s pipeline/tests -p 'test_scan_staged.py'    # needs Docker
