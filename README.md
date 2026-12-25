# AlreadyBuilt

> Someone already built it. Start from there.

A free, shared catalog of complete, working, openly licensed applications for coding agents. When someone asks an agent
for a new application, the agent searches the catalog, copies the best match and builds only the difference. When
nothing fits, it builds from scratch.

**Status: early development.** The catalog has 105 applications in 60 categories, and the MCP server and the Claude Code plugin work.
There is no packaged release yet, so you have to [build it yourself](server/README.md#working-on-it) to try it.

**Does it save tokens? We do not know yet.** The main benchmark has not run. Its [rules](bench/PREREGISTRATION.md) are fixed in advance, and the result will be
published here, including a negative one.

- [How it works](docs/HOW-IT-WORKS.md): the catalog, the server and how the effect is measured
- [Research](docs/RESEARCH.md): similar tools and what studies say
- [Limitations](docs/LIMITATIONS.md)
- [Decisions](docs/DECISIONS.md): technical choices and their reasons
- [Contributing](CONTRIBUTING.md), [security](SECURITY.md) and [removing your project](REMOVAL.md)

## About

Created by Mithat Sinan Ergen. Copyright 2026 ThinkStrait Yazılım Hizmetleri Limited Şirketi.

## License

Code: [Apache-2.0](LICENSE), see also [NOTICE](NOTICE). Catalog metadata: [CC-BY-4.0](catalog/LICENSE). Applications listed in the catalog keep
their own licenses and belong to their authors.
