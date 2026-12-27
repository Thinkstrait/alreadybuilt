# AlreadyBuilt

Ask a coding agent for a new application, and it usually writes everything from scratch, although good ones are already open source. With this
plugin, your agent first looks in a catalog of complete, openly licensed applications. If one fits, it copies that project with its license and builds only what is
missing. If none fits, it builds from scratch.

This is an early version. The catalog covers only a small part of what people ask for, so "nothing fits" is a common answer.

## Try it

You need [Node.js](https://nodejs.org) 22.16 or later, or 24 or later, and git. There is no account and no API key. In Claude Code, install the plugin with:

```
/plugin install alreadybuilt --marketplace Thinkstrait/alreadybuilt
```

Then ask for something new in an empty folder:

- "Make me a habit tracker for the terminal with streaks."
- "I need a self-hosted link shortener that counts clicks."
- "Build a shared inbox for our support team that turns emails into tickets."

If your agent does not look by itself, add "Look in AlreadyBuilt first."

## What is inside

| Part | What it does |
| --- | --- |
| Skill `new-app` | Tells the agent when to look in the catalog, and when to build from scratch instead |
| Tool `search_apps` | Finds the best matches, or answers `no_good_match`. Only reads |
| Tool `get_app` | Shows features, what is missing, size and known issues of one application. Only reads |
| Tool `use_app` | Copies one application into a new or empty folder, with its license and an attribution file. Runs nothing |

## What it runs and downloads

- **The server** runs on your machine. npx downloads it from npm as the package [`alreadybuilt`](https://www.npmjs.com/package/alreadybuilt), in one fixed version. Its
  [source code](https://github.com/Thinkstrait/alreadybuilt/tree/main/server) is public.
- **The catalog** comes with the server. While the server runs, it looks for a newer catalog on GitHub about once an hour. Set the environment variable `ALREADYBUILT_UPDATE=off` to
  turn that off.
- **An application** is downloaded from GitHub only when the agent copies it. It is always the exact version that was checked for the catalog.

Your searches stay on your machine, and there is no telemetry. See the [privacy page](https://github.com/Thinkstrait/alreadybuilt/blob/main/PRIVACY.md).

## Before you run a copied application

It is code from someone else. Every application was scanned and built in an isolated container, and most were also started. That lowers the risk and does not remove it, so
read what you run. Files that would give your agent instructions, such as `CLAUDE.md`, are left out of the copy.

## If something does not work

| Problem | What to do |
| --- | --- |
| The tools are missing | Check that `node --version` shows 22.16 or later, or 24 or later. The first start needs a connection to npm |
| Every tool is there twice | You also added the server by hand. Remove that one, for example with `claude mcp remove alreadybuilt` |
| `use_app` refuses to copy | The folder must be new or empty, and git must be installed |

For anything else, open an [issue](https://github.com/Thinkstrait/alreadybuilt/issues).
[Report a vulnerability](https://github.com/Thinkstrait/alreadybuilt/blob/main/SECURITY.md) privately.

## License

[Apache-2.0](LICENSE). Applications in the catalog keep their own licenses and belong to their authors.
