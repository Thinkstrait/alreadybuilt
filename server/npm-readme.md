# AlreadyBuilt

> Someone already built it. Start from there.

An MCP server for coding agents. When you ask your agent for a new application, it searches a catalog of complete, working, openly
licensed applications, copies the best match and builds only the difference. When nothing fits, it builds from scratch.

**This is an early experiment, and we'd love your ideas.** In our test with a large app, AlreadyBuilt saved both tokens and cost when the catalog had a very similar app to start from.
With a looser match it still cost less, but used more tokens. With smaller apps, or without a good match, it has not saved tokens so far.
Try it and [tell us what you find](https://github.com/thinkstrait/alreadybuilt/issues/new?template=share-results.yml). The figures are on the
[project page](https://github.com/Thinkstrait/alreadybuilt#does-it-save-tokens).

**Built an app with a coding agent? [Add it to the catalog](https://github.com/thinkstrait/alreadybuilt/issues/new?template=suggest-app.yml).** The more apps there are, the more likely the next person's idea finds a similar one.

## Install

You need [Node.js](https://nodejs.org) 22.16 or later, or 24 or later, and git. For Claude Code, run:

```bash
claude mcp add --scope user alreadybuilt -- npx -y --prefix=~/ --fetch-retries=0 --fetch-timeout=5000 alreadybuilt@latest
```

Or install the plugin, which has the same server and also tells Claude when to look:

```bash
claude plugin marketplace add Thinkstrait/alreadybuilt
claude plugin install alreadybuilt@alreadybuilt
```

For most other agents, add this to their MCP settings:

```json
{
  "mcpServers": {
    "alreadybuilt": {
      "command": "npx",
      "args": ["-y", "--prefix=~/", "--fetch-retries=0", "--fetch-timeout=5000", "alreadybuilt@latest"]
    }
  }
}
```

Then ask your agent for a new application, for example "Make me a link shortener that counts clicks. Look in AlreadyBuilt first."

There is nothing to update with these settings. Each start uses the newest version of the server, and the catalog updates itself while the server runs. Without
a connection it starts with the version and catalog you already have. The two `--fetch` settings make npm give up quickly in that case. Without them it
would try for more than a minute, and your agent would stop waiting. The very first start needs a connection.

The plugin starts one fixed version of the server instead, and gets a newer one with an update of the plugin. Its catalog updates itself as well.

Keep `--prefix=~/` too. Without it npx reads settings from the project you are in, and a hostile project could use them to run code.

## Tools

| Tool | What it does |
| --- | --- |
| `search_apps` | Short cards with a match score, or `no_good_match` |
| `get_app` | Features, what is not included, data model, size, known issues |
| `use_app` | Copies the application into a new or empty folder, writes `ATTRIBUTION.md`, and returns how to set it up |

## Privacy and safety

- The search runs on your machine. No query leaves it, and there is no telemetry. npm sees that the package is requested, and GitHub sees
  requests for a newer catalog and for the application you copy.
- `use_app` runs nothing. It checks that the copy is exactly the version in the catalog and that its license is there. It leaves out files that
  agents, editors, npx or git would load on their own.
- Like every server that starts with npx, it can be replaced by a program called `node` in the `node_modules` folder of the project you are in. So do not trust
  a stranger's project in your agent before you have looked at it.
- The applications were built, started, scanned and checked by an automated process. That lowers the risk of a stranger's code and does not remove it. Read what you run.

## Settings

| To | Do |
| --- | --- |
| Turn catalog updates off | Set the environment variable `ALREADYBUILT_UPDATE=off` |
| Use a catalog file of your own | Set `ALREADYBUILT_DB` to its path |
| Stay on one version of the server | Write that version instead of `latest`, such as `alreadybuilt@0.1.0` |

## License

Code: [Apache-2.0](https://github.com/Thinkstrait/alreadybuilt/blob/main/LICENSE). Catalog metadata:
[CC-BY-4.0](https://github.com/Thinkstrait/alreadybuilt/blob/main/catalog/LICENSE). Applications in the catalog keep their own licenses and belong to
their authors.

Created by Mithat Sinan Ergen. Copyright 2026 ThinkStrait Yazılım Hizmetleri Limited Şirketi.
