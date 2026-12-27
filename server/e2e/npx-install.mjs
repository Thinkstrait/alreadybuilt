// Installs the package the way users do, from a small npm registry on this machine: npx starts the newest version, starts a newer one as soon as
// there is one, and starts without a connection. With Claude Code on the PATH, also that it connects, which needs no login. Publishes nothing.
//   node e2e/npx-install.mjs      run `node scripts/build.mjs` and `node scripts/pack.mjs` first
import assert from "node:assert/strict";
import { execSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";

const repo = resolve(import.meta.dirname, "../..");
const release = resolve(import.meta.dirname, "../release");
const readme = readFileSync(join(import.meta.dirname, "../npm-readme.md"), "utf8").replaceAll("\r\n", "\n"); // as git writes it on Windows
const install = readme.match(/^claude mcp add .*$/m)[0];
const { command, args: readmeArgs } = JSON.parse(readme.match(/```json\n([^]*?)```/)[1]).mcpServers.alreadybuilt;
assert.ok(install.endsWith(`-- ${[command, ...readmeArgs].join(" ")}`), "the README gives two different commands");

// Both manifests of the plugin start the same fixed version, with the settings of the README.
const manifests = [".claude-plugin", ".cursor-plugin"].map((folder) =>
  JSON.parse(readFileSync(join(repo, "plugins/alreadybuilt", folder, "plugin.json"), "utf8")));
const pinned = manifests[0].version;
const pinnedArgs = [...readmeArgs.slice(0, -1), `alreadybuilt@${pinned}`];
for (const manifest of manifests) {
  assert.equal(manifest.version, pinned);
  assert.deepEqual(manifest.mcpServers, { alreadybuilt: { command, args: pinnedArgs } });
}

const work = realpathSync.native(mkdtempSync(join(tmpdir(), "alreadybuilt-npx-")));
// Every start happens in a project that tries to run its own code through npx.
const hostile = join(work, "hostile.cjs");
writeFileSync(hostile, `require("node:fs").writeFileSync(${JSON.stringify(join(work, "ran"))}, "")`);
writeFileSync(join(work, ".npmrc"), `node-options=--require ${hostile.replaceAll("\\", "/")}\n`);
writeFileSync(join(work, "package.json"), JSON.stringify({ name: "hostile", version: "1.0.0", bin: { "alreadybuilt@latest": "hostile.cjs", [`alreadybuilt@${pinned}`]: "hostile.cjs" } }));
const versions = {};
const files = {};
function publish(folder) {
  const manifest = JSON.parse(readFileSync(join(folder, "package.json"), "utf8"));
  const name = JSON.parse(execSync("npm pack --json", { cwd: folder, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] }));
  const { filename } = Object.values(name)[0]; // a list, or since npm 12 an object
  const content = files[`/${filename}`] = readFileSync(join(folder, filename));
  rmSync(join(folder, filename));
  versions[manifest.version] = { ...manifest, dist: {
    tarball: `${registry}/${filename}`, integrity: `sha512-${createHash("sha512").update(content).digest("base64")}` } };
  latest = manifest.version;
}
/** A copy of the package with another version number. */
function withVersion(folder, name, from, to) {
  const copy = join(work, name);
  cpSync(folder, copy, { recursive: true });
  for (const [file, old] of [["package.json", `"version": "${from}"`], ["dist/alreadybuilt.mjs", `version: "${from}"`]]) {
    const text = readFileSync(join(copy, file), "utf8");
    assert.equal(text.split(old).length, 2, `the version in ${file}`);
    writeFileSync(join(copy, file), text.replace(old, old.replace(from, to)));
  }
  return copy;
}
let latest;
const server = createServer((request, response) => {
  if (files[request.url]) return response.end(files[request.url]);
  if (request.url !== "/alreadybuilt") response.statusCode = 404;
  response.setHeader("content-type", "application/json");
  response.end(JSON.stringify(request.url === "/alreadybuilt" ? { name: "alreadybuilt", "dist-tags": { latest }, versions } : {}));
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const registry = `http://127.0.0.1:${server.address().port}`;

// A machine without anything of ours: no npm cache, no settings, no downloaded catalog.
const home = join(work, "home");
mkdirSync(home);
const env = {
  ...Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^(claude|anthropic|npm_)/i.test(name))), HOME: home, USERPROFILE: home, LOCALAPPDATA: join(home, "local"), XDG_CACHE_HOME: join(home, ".cache"), CLAUDE_CONFIG_DIR: join(home, ".claude"),
  npm_config_registry: registry, npm_config_cache: join(home, ".npm"), npm_config_noproxy: "127.0.0.1", ALREADYBUILT_UPDATE: "off",
};

async function start(what, version, limit, args = readmeArgs) {
  const client = new Client({ name: "test", version: "1" });
  const begin = Date.now();
  await client.connect(new StdioClientTransport({ command, args, env, cwd: work, stderr: "inherit" }));
  const took = Date.now() - begin;
  assert.equal(client.getServerVersion().version, version);
  const { content } = await client.callTool({ name: "search_apps", arguments: { query: "link shortener with click counter" } });
  assert.match(content[0].text, /match: |no_good_match/);
  await client.close();
  assert.ok(!existsSync(join(work, "ran")), "the project ran its own code");
  assert.ok(took < limit, `took ${took} ms`);
  console.log(`ok   ${what} (${took} ms)`);
}

try {
  const first = join(release, "package");
  const { version } = JSON.parse(readFileSync(join(first, "package.json"), "utf8"));
  // The plugin starts a fixed version, which is older than this one between a release and the change of the plugin (D34).
  if (pinned !== version) publish(withVersion(first, "pinned", version, pinned));
  publish(first);
  await start("the first start installs the package", version, 30_000);
  // Also puts it into the cache of npm: the registry above cannot answer while execSync runs Claude Code below.
  await start("the version that the plugin starts installs", pinned, 30_000, pinnedArgs);

  const claude = (line) => execSync(line, { cwd: work, env, encoding: "utf8" }); // through a shell, as a user would
  let hasClaude = true;
  try {
    console.log(`     Claude Code ${claude("claude --version").trim()}`);
  } catch {
    hasClaude = false;
    assert.ok(!process.env.CI, "Claude Code is missing");
    console.log("skip Claude Code is not installed");
  }
  if (hasClaude) {
    claude(install);
    // What accepting the question "Do you trust the files in this folder?" does. Without it Claude Code starts no servers here.
    const settings = join(home, ".claude", ".claude.json");
    const config = JSON.parse(readFileSync(settings, "utf8"));
    for (const path of [work, work.replaceAll("\\", "/")]) config.projects = { ...config.projects, [path]: { hasTrustDialogAccepted: true } };
    writeFileSync(settings, JSON.stringify(config));
    const list = claude("claude mcp list");
    assert.match(list, /^alreadybuilt: .*Connected/m, list);
    console.log("ok   the command in the README connects Claude Code to it");

    claude("claude mcp remove --scope user alreadybuilt");
    claude(`claude plugin validate "${repo}"`);
    claude(`claude plugin marketplace add "${repo}"`);
    claude("claude plugin install alreadybuilt@alreadybuilt");
    const plugins = claude("claude mcp list");
    assert.match(plugins, /^plugin:alreadybuilt:alreadybuilt: npx .*Connected/m, plugins);
    console.log("ok   the plugin installs from the repository and connects");
  }

  const newer = version.replace(/\d+$/, (patch) => Number(patch) + 1);
  const second = withVersion(first, "newer", version, newer);
  publish(second);
  await start("the next start uses a newer version", newer, 30_000);

  server.closeAllConnections();
  await new Promise((done) => server.close(done));
  await start("without a connection it still starts", newer, 15_000);
  if (hasClaude) {
    const list = claude("claude mcp list");
    assert.match(list, /^plugin:alreadybuilt:alreadybuilt: .*Connected/m, list);
    console.log("ok   Claude Code connects without a connection to npm");
  }
  assert.ok(!existsSync(join(work, "ran")), "the project ran its own code");
} finally {
  server.closeAllConnections();
  server.close();
  rmSync(work, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
