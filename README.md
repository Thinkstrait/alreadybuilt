<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="AlreadyBuilt. Someone already built it. Start from there.">
</picture>

Ask a coding agent for a habit tracker, and it writes one from scratch, although good ones are already open source.
**AlreadyBuilt gives your agent a catalog of complete, working applications.** It copies the one that fits and builds only what is missing.

Free and open source. Works with Claude Code and other agents that support MCP. Know an app that belongs here? [**Suggest it**](https://github.com/thinkstrait/alreadybuilt/issues/new?template=suggest-app.yml).

[![AlreadyBuilt MCP server](https://mcprush.com/badge/alreadybuilt-mcp/card.svg)](https://mcprush.com/to/alreadybuilt-mcp?ref=badge)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/flow-dark.svg">
  <img src="docs/images/flow-light.svg" width="100%" alt="You ask for a new app. The agent searches the catalog. If one fits, it copies a pinned version and builds only what is missing. If nothing fits, it builds from scratch.">
</picture>

> [!NOTE]
> **This is an early experiment, and we'd love your ideas.** In our test with a large app, AlreadyBuilt saved both tokens and cost when the catalog had a very similar app to start from.
> With a looser match it still cost less, but used more tokens. With smaller apps, or without a good match, it has not saved tokens so far.
> Try it and tell us what you find.
>
> **Built an app with a coding agent? [Add it to the catalog](#suggest-an-app).** The more apps there are, the more likely the next person's idea finds a similar one.
>
> [**Share a result or an idea**](https://github.com/thinkstrait/alreadybuilt/issues/new?template=share-results.yml) · [What we know so far](#does-it-save-tokens)

## Try it

You need [Node.js](https://nodejs.org) 22.16 or later, or 24 or later, and git. For Claude Code:

```bash
claude mcp add --scope user alreadybuilt -- npx -y --prefix=~/ --fetch-retries=0 --fetch-timeout=5000 alreadybuilt@latest
```

<details>
<summary>As a Claude Code plugin</summary>

The plugin has the same server and also tells Claude when to look, so you do not have to mention AlreadyBuilt. Use it instead of the command above, not together with it.

```bash
claude plugin marketplace add Thinkstrait/alreadybuilt
claude plugin install alreadybuilt@alreadybuilt
```

</details>

<details>
<summary>Other agents</summary>

Most of them accept this in their MCP settings:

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

</details>

Then ask for something new:

> Make me a habit tracker for the terminal with streaks. Look in AlreadyBuilt first.

There is no account and no API key, and the catalog updates itself.

## What your agent sees

These are real answers of the server, shortened. First, the agent searches:

```yaml
# search_apps("terminal habit tracker with streaks")
match: 1.00
id: kb019--sprout
name: Sprout
description: Terminal habit tracker for individuals, with goals, streaks and
  a yearly heatmap, stored in a local file.
stack: [rust, ratatui, sqlite]
```

Then it checks what the application can do, and what it cannot:

```yaml
# get_app("kb019--sprout")
features:
  - Current and best streak calculation per habit
  - Yearly activity heatmap with five intensity levels
not_included:
  - Reminders or scheduled alerts
  - Data export or import
license: MIT
```

If it fits, the agent copies it and learns how to run it and where to change it:

```yaml
# use_app("kb019--sprout", "habits")
# Copied 109 files. Nothing was installed or run.
setup: [cargo fetch --locked]
build: cargo build --locked
customize:
  - {what: Theme colors, where: src/palette.rs}
  - {what: Table schema and streak rules, where: src/model/habit.rs}
```

If nothing fits, the answer is one line, and the agent builds from scratch:

```yaml
# search_apps("beehive inspection log for beekeepers")
no_good_match: none of the [...] applications fits this query.
```

## Why not let the agent search GitHub?

It can, and GitHub has far more projects. The difference is the work that is already done:

| | Agent searches GitHub | AlreadyBuilt |
| --- | --- | --- |
| **Choice** | Millions of repositories | A small, checked selection |
| **Does it run?** | Unknown until you try | All were built, and most were also started and checked |
| **What is missing?** | The agent has to read the code | Listed for each application |
| **License** | The agent has to check it | Checked, permissive only, and credit is added for you |
| **Safety** | Unknown code | Scanned, and fixed to one version |

Which way is better in practice is an open question. Our benchmark compares both.

## What is in the catalog

Web, mobile, desktop and terminal applications, APIs, browser extensions, bots and games, in many programming languages. For example:

| Application | What it is | Built with |
| --- | --- | --- |
| [SkyOffice](https://github.com/kevinshen56714/SkyOffice) | Virtual office with avatars and video chat | TypeScript, React, Phaser |
| [Chhoto URL](https://github.com/SinTan1729/chhoto-url) | Self-hosted link shortener | Rust, SQLite |
| [Ocular](https://github.com/simonwep/ocular) | Yearly budget planner for households | Vue, Go |
| [Helpdesk](https://github.com/royalpriest/helpdesk) | Shared inbox that turns email into tickets | Ruby on Rails |
| [Laravel Udemy Clone](https://github.com/manjurulhoque/laravel-udemy-clone) | Marketplace for video courses | PHP, Laravel |
| [Web Activity Time Tracker](https://github.com/Stigmatoz/web-activity-time-tracker) | Browser extension that tracks time per website | TypeScript, Vue |
| [Expenso](https://github.com/darkvortex144/Expenso) | Offline expense tracker for Android | Kotlin |

They belong to their authors and keep their own licenses. All entries are in [catalog/entries](catalog/entries).
AI models write the descriptions and check them against the code. [How it works](docs/HOW-IT-WORKS.md) explains the steps and how reliable they are.

### Suggest an app

**Built something with a coding agent? Please share it.** AlreadyBuilt helps most when the catalog has an app close to the new idea, so every app that you add gives someone else
a better start. An app that you made for yourself may be just what another person asks for next.

**[Suggest an app](https://github.com/thinkstrait/alreadybuilt/issues/new?template=suggest-app.yml)** with its public GitHub link. That is all it takes. It can also be someone else's project, and it does not need any stars.

It needs an MIT, Apache-2.0, BSD or ISC license. Automatic checks run first, then a maintainer decides. [More details](CONTRIBUTING.md#suggest-an-app)

## Does it save tokens?

**Yes, in our test with a large app and a very similar app in the catalog.** With a looser match it still cost less, but used more tokens. Compared with building from scratch:

| Requirements changed | Tokens | Cost |
| --- | --- | --- |
| About 10% | 71% fewer | 60% lower |
| About 30% | 51% more | 24% lower |

- **Small tests:** each row is one build each way, so a difference can be chance. Cost is at list price.
- **Best case:** we built the app that the agent started from ourselves and added it to the catalog for this test. You will rarely find a match that close.
- **Why cost can fall while tokens rise:** tokens that the model reads again from its cache are much cheaper.
- **Where it did not save tokens:** in our tests with smaller apps, even with a close match, and in a large app without a close match (3% more tokens).

A larger benchmark is planned. Its [rules](bench/PREREGISTRATION.md) were written in advance, and the result will be published here, also if it is negative.

**You can help.** Try it on your own project, with another agent or model, or in a way that we did not think of. Then [tell us what you find](https://github.com/thinkstrait/alreadybuilt/issues/new?template=share-results.yml),
whether it saved tokens or not.

The catalog is also still small. In a test on 25 December 2026 with 50 requests that were written without knowing the catalog, 15 of them unusual on purpose, only one had a suitable
application. The other [limitations](docs/LIMITATIONS.md) are written down too.

## Privacy and safety

- The search runs on your machine. Your requests are not sent to us, and there is no telemetry. [Privacy](PRIVACY.md)
- Copying runs nothing. Files that would give your agent instructions, such as `CLAUDE.md`, are left out.
- The checks lower the risk of a stranger's code but do not remove it. Read what you run.

## Learn more

- [How it works](docs/HOW-IT-WORKS.md): the catalog, the server and the benchmark
- [Research](docs/RESEARCH.md): similar tools, and what studies say about reuse
- [Decisions](docs/DECISIONS.md): technical choices and their reasons
- [Server settings and development](server/README.md)
- [Contributing](CONTRIBUTING.md), [security](SECURITY.md) and [removing your project](REMOVAL.md)

## Credits and license

Created by Mithat Sinan Ergen at ThinkStrait. Copyright 2026 ThinkStrait Yazılım Hizmetleri Limited Şirketi.

The code is under [Apache-2.0](LICENSE) (see also [NOTICE](NOTICE)), and the catalog's descriptions are under [CC-BY-4.0](catalog/LICENSE).
