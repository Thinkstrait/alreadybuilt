# Contributing

## Suggest an app

**[Paste a GitHub link here](https://github.com/thinkstrait/alreadybuilt/issues/new?template=suggest-app.yml).** That is all. It can be your own project or any other
public one, because its license decides whether we may use it.

It should be a complete, working application with an MIT, Apache-2.0, BSD or ISC license, not a library or a template. The number of stars does not matter.

1. Size, license and security are checked automatically. The answer appears in your issue, usually within half an hour.
2. A maintainer decides whether it fits.
3. The application is built and started in an isolated container, and its catalog entry is written and checked. You do not have to write anything.

If you want your project removed from the catalog, see [REMOVAL.md](REMOVAL.md).

## Bugs and code

Bug reports are welcome as issues.

New here? The [handover](docs/HANDOVER.md) says where the project stands and what to do next.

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
