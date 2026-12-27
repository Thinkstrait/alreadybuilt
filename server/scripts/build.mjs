// Bundles the server into one file and puts it, with the catalog, into dist/ and into the Claude Code plugin.
//   node scripts/build.mjs [catalog.db]      without a file, the database is built from catalog/entries
import { execFileSync } from "node:child_process";
import { cpSync, copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

// The version on npm that the published plugin starts. Raise it only after npm has the new version, or new users could not start the server (D34).
const PUBLISHED = "0.1.1";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const repo = resolve(root, "..");
const dist = join(root, "dist");
const plugin = join(repo, "plugin", "server");
const database = process.argv[2] && resolve(process.argv[2]);

rmSync(dist, { recursive: true, force: true });
mkdirSync(dist);
const { metafile } = await build({
  absWorkingDir: root,
  entryPoints: ["src/index.ts"],
  outfile: "dist/alreadybuilt.mjs",
  bundle: true,
  platform: "node",
  format: "esm",
  target: "node22.16",
  banner: { js: 'import { createRequire as __createRequire } from "node:module"; const require = __createRequire(import.meta.url);' },
  metafile: true,
  logLevel: "warning",
});

// The licenses of bundled packages ask for their text to be kept.
const packages = new Set(Object.keys(metafile.inputs)
  .map((path) => path.match(/^(.*node_modules\/(?:@[^/]+\/)?[^/]+)\//)?.[1]).filter(Boolean));
const notices = [...packages].sort().map((path) => {
  const folder = join(root, path);
  const { name, version, license } = JSON.parse(readFileSync(join(folder, "package.json"), "utf8"));
  const file = readdirSync(folder).find((entry) => /^licen[cs]e/i.test(entry));
  if (!file) throw new Error(`${name} has no license file`);
  return `${name} ${version} (${license})\n\n${readFileSync(join(folder, file), "utf8").trim()}\n`;
});
writeFileSync(join(dist, "THIRD_PARTY_LICENSES.txt"), notices.join(`\n${"-".repeat(80)}\n\n`));
for (const file of ["LICENSE", "NOTICE"]) copyFileSync(join(repo, file), join(dist, file));

if (database) copyFileSync(database, join(dist, "catalog.db"));
else {
  const python = process.env.PYTHON ?? (existsSync(join(repo, ".venv/bin/python")) ? join(repo, ".venv/bin/python") : "python3");
  execFileSync(python, [join(repo, "pipeline/build_db.py"), "--out", join(dist, "catalog.db")], { stdio: "inherit" });
}
rmSync(plugin, { recursive: true, force: true });
cpSync(dist, plugin, { recursive: true });

// The variant with a cheaper model for reading (D35) has its own skills. Server, catalog and manifest are the same files.
const reader = join(repo, "plugin-reader");
rmSync(join(reader, "server"), { recursive: true, force: true });
cpSync(dist, join(reader, "server"), { recursive: true });
cpSync(join(repo, "plugin", ".claude-plugin"), join(reader, ".claude-plugin"), { recursive: true });

// The plugin that people install from this repository, for Claude Code and Cursor. It has the same skill, but gets its server from npm.
// Its README.md and assets/ are written by hand, the rest is made here. All of it is in git, so commit it after a change.
const published = join(repo, "plugins", "alreadybuilt");
const { packages: [npm] } = JSON.parse(readFileSync(join(root, "server.json"), "utf8"));
const { mcpServers: _, ...manifest } = JSON.parse(readFileSync(join(repo, "plugin", ".claude-plugin", "plugin.json"), "utf8"));
const shared = {
  ...manifest,
  displayName: "AlreadyBuilt",
  version: PUBLISHED,
  keywords: ["templates", "boilerplate", "open-source", "scaffolding", "mcp"],
};
const mcpServers = {
  alreadybuilt: { command: "npx", args: [...npm.runtimeArguments.map((item) => item.value), `${npm.identifier}@${PUBLISHED}`] },
};
const manifests = {
  ".claude-plugin": { ...shared, mcpServers },
  ".cursor-plugin": { ...shared, author: { name: manifest.author.name }, logo: "assets/logo.svg", mcpServers },
};
rmSync(join(published, "skills"), { recursive: true, force: true });
cpSync(join(repo, "plugin", "skills"), join(published, "skills"), { recursive: true });
copyFileSync(join(repo, "LICENSE"), join(published, "LICENSE"));
for (const [folder, content] of Object.entries(manifests)) {
  mkdirSync(join(published, folder), { recursive: true });
  writeFileSync(join(published, folder, "plugin.json"), `${JSON.stringify(content, null, 2)}\n`);
}
console.log(`Built ${dist}, ${plugin} and ${reader}`);
