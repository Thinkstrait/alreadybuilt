Collection pipeline: discover, filter, license, security, run, describe, verify. Built in WP3 and WP4. See section 6 of the [specification](../docs/SPEC.md).

Ready since WP2:

- `entries.py` reads and writes entries. Use its `load` and `dump`, not a YAML library directly.
- `validate.py` checks entries. `source_size.py` measures the `size` field.

Install `requirements.txt` first. Run the tests with `python3 -m unittest discover -s pipeline/tests`.
