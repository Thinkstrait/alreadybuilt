# AlreadyBuilt plugin for Claude Code

When you ask for a new application, Claude first looks in a catalog of complete open source applications. If one fits, it copies
that project with its license and builds only the difference. If none fits, it builds from scratch.

The plugin has an MCP server that runs on your machine and a short skill that says when to look. It needs Node.js 22.16 or later and git.
It cannot be installed from a marketplace yet. To build and try it, see [server/README.md](../server/README.md).
