# Catalog format

One application is one file, `catalog/entries/<id>.yml`. [entry.schema.json](entry.schema.json) defines the fields and
describes each one. It follows section 5 of the [specification](../docs/SPEC.md), with the changes in D12 of
[DECISIONS.md](../docs/DECISIONS.md).

Two extra keys in the schema matter to the code that uses it:

| Key | Values |
| --- | --- |
| `x-tier` | When an agent gets the field: `search`, `decide` or `adapt`. `trust` is provenance |
| `x-writer` | Who may write it: `llm` or `pipeline`. The language model must never be asked for a `pipeline` field |

`entries.fields(tier=..., writer=...)` in `pipeline/entries.py` lists them, and `entries.writer_schema(...)` makes the schema
for the language model. Setup and run commands are `pipeline` fields: they must be the ones that really worked, not what
the writer of the card thinks.

## Checking

```bash
pip install -r pipeline/requirements.txt
python3 pipeline/validate.py                                   # the whole catalog
python3 -I pipeline/validate.py --repo CHECKOUT entry.yml      # also compare with the pinned commit
python3 pipeline/validate.py --draft entry.yml                 # before the application was built and audited
```

Beyond the schema, the validator checks:

- the token limit of each tier (120, 600 and 1,000). Tokens are estimated as characters divided by 2.7. The real count
  needs the API, so WP5 has to measure the real responses;
- that the text has no marketing words, markup, links, invisible characters or obvious instructions to the reader, and looks
  like English. These are simple patterns, and the audit in WP4 still has to read the text;
- that commands do not use `curl`, `wget`, `sudo` and similar. This catches mistakes. It does not make a command safe, so
  commands still run only in containers;
- the category, the id, the dates, one spelling for each technology, and that keywords do not repeat the stack;
- between entries: no source twice, at most 10 per category;
- with `--repo`: every path exists, license and NOTICE files in the main folder are listed with the right hash, the
  copyright line is in one of them, and `size` equals the measured size.

It cannot tell whether a feature really works or whether something in `not_included` exists after all. That is the job of
the independent audit in WP4.

Entries use a small part of YAML that Python and JavaScript read the same way. Write them with `entries.dump`, or run the
validator with `--format`.

## Trial cards

[examples/](examples) has cards for 10 real repositories in 10 languages. They were written in WP2 to test the format and
are **not catalog entries**: nobody built, ran, scanned or audited these applications, so the four fields for that are
missing and the files only pass with `--draft`. `jagrosh/GiveawayBot` would also fail the rule about recent commits.
