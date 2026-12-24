Collection pipeline: discover, filter, license, security, build and run (WP3), then describe and verify (WP4). See section 6 of the
[specification](../docs/SPEC.md) and D15 in [DECISIONS.md](../docs/DECISIONS.md).

| File | Stage |
| --- | --- |
| `collect.py` | The command line, the state and the results. Start here |
| `discover.py`, `search_terms.yml` | Search GitHub, filter by metadata, pick a varied set (6.1, 6.2) |
| `source_size.py` | The size rule and the `size` field |
| `license_check.py` | Decide from ScanCode's findings (6.3) |
| `security_check.py`, `rules/` | Decide from gitleaks, osv-scanner and semgrep, and look for text that attacks an agent (6.4) |
| `recipe.py`, `prompts/`, `llm.py` | A model without tools writes the commands. They are checked before use (6.5) |
| `sandbox.py`, `images/`, `run_app.py` | Install, start and check in isolated containers (6.5) |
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

## Tests

    pip install -r pipeline/requirements.txt
    python3 -m unittest discover -s pipeline/tests
    SANDBOX_TESTS=1 python3 -m unittest discover -s pipeline/tests -p 'test_sandbox.py'    # needs Docker
