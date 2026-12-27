# AlreadyBuilt plugin for Claude Code

When you ask for a new application, Claude first looks in a catalog of complete open source applications. If one fits, it copies
that project with its license and builds only the difference. If none fits, it builds from scratch.

The plugin has an MCP server that runs on your machine and a short skill that says when to look. It needs Node.js 22.16 or later and git.

```bash
claude plugin marketplace add Thinkstrait/alreadybuilt
claude plugin install alreadybuilt@alreadybuilt
```

Do not add the server with `claude mcp add` as well, because Claude would then have every tool twice.

This folder has the source of the plugin with a built-in server, for development and the benchmark. `npm run build` in [server](../server/README.md) makes
`plugins/alreadybuilt` from it, which is the one that gets installed in Claude Code and Cursor and starts the server from npm.
