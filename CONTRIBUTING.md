# Contributing

The project is in early development. Submitting applications to the catalog is not open yet. The planned flow is in
section 12.3 of the [specification](docs/SPEC.md). Bug reports about the code are welcome as issues.

Contributions of code are accepted under [Apache-2.0](LICENSE).

Run the checks before a pull request:

```bash
python3 -m unittest discover -s bench/tests
pip install -r pipeline/requirements.txt
python3 -m unittest discover -s pipeline/tests
python3 pipeline/validate.py
docker build -t alreadybuilt-bench:cc-2.1.358 bench/harness
python3 bench/harness/check_plugin_loading.py
```
