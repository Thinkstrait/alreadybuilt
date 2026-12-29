# Variant with a lighter reader

A trial variant of the [plugin](../plugin/README.md), not the one that people install. After `use_app`, a cheaper model (Claude Haiku 5.5) reads the
copied project and gives the main model a short summary. Everything else is the same. In a first test on larger applications it helped only a little and did not save tokens
compared with building from scratch.
The reasons for its design are in [D35](../docs/DECISIONS.md).

| File | Purpose |
| --- | --- |
| `skills/new-app/SKILL.md` | The skill of the plugin. Only step 4 differs, and a test checks that |
| `skills/read-app/SKILL.md` | Starts the reader and waits for its summary. The model is set here |
| `agents/app-reader.md` | The reader's instructions. It can only read and search files |

`npm run build` in [server](../server/README.md) adds the server, the catalog and the manifest. Then choose a variant by its folder:

```bash
claude --plugin-dir plugin           # as released
claude --plugin-dir plugin-reader    # with the lighter reader
```
