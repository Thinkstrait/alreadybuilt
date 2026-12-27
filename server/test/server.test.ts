// Talks to the built server over stdio, as a client would. Run `npm run build` first.
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:net";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import pkg from "../package.json" with { type: "json" };
import { REPO, tempDir, trialDatabase } from "./helpers.ts";

const CHARS_PER_TOKEN = 2.7; // the estimate in pipeline/entries.py.
const client = new Client({ name: "test", version: "1" });
const call = async (name: string, args: Record<string, unknown>) => {
  const result = await client.callTool({ name, arguments: args });
  const [block] = result.content as { type: string; text: string }[];
  return { text: block!.text, error: Boolean(result.isError) };
};

before(async () => {
  await client.connect(new StdioClientTransport({
    command: process.execPath, args: [join(REPO, "server", "dist", "alreadybuilt.mjs")],
    env: { ...process.env, ALREADYBUILT_DB: trialDatabase() } as Record<string, string>, stderr: "ignore",
  }));
});
after(() => client.close());

test("offers three tools with short definitions", async () => {
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map((tool) => tool.name), ["search_apps", "get_app", "use_app"]);
  const seen = tools.map(({ name, description, inputSchema }) => ({ name, description, inputSchema }));
  assert.ok(JSON.stringify(seen).length / CHARS_PER_TOKEN < 600);
});

test("search and details stay below their token targets", async () => {
  const wide = await call("search_apps", { query: "browser bookmarks" });
  assert.match(wide.text, /match: \d\.\d\d\nid: rpkamp--chrome-minimal-bookmarks-tree/);
  assert.ok(wide.text.length / CHARS_PER_TOKEN < 700);
  const details = await call("get_app", { id: "pytition--pytition" });
  assert.match(details.text, /not_included: [\s\S]*license: BSD-3-Clause/);
  assert.ok(details.text.length / CHARS_PER_TOKEN < 700);
});

test("wrong input gives an error the agent can read", async () => {
  for (const [name, args] of [["get_app", { id: "nope" }], ["use_app", { id: "nope", target_dir: "/x" }],
    ["use_app", { id: "pytition--pytition", target_dir: "x" }], ["search_apps", {}], ["search_apps", { query: "x", limit: 99 }]] as const) {
    const { error, text } = await call(name, args);
    assert.ok(error && text.length > 10, `${name} ${JSON.stringify(args)}: ${text}`);
  }
});

test("without a connection, search works and use_app explains the problem", async () => {
  // The helpers only allow local repositories, so GitHub cannot be reached here.
  assert.equal((await call("search_apps", { query: "petition" })).error, false);
  const dir = join(tempDir(), "app");
  const { error, text } = await call("use_app", { id: "pytition--pytition", target_dir: dir });
  assert.ok(error);
  assert.match(text, /needs an internet connection, searching does not/);
  assert.equal(existsSync(dir), false);
});

test("a stopped server cancels the running copy, cleans up and ends", { skip: process.platform === "win32", timeout: 20_000 }, async () => {
  const silent = createServer(() => {}); // accepts connections and never answers, so the download stays open
  await new Promise<void>((done) => silent.listen(0, "127.0.0.1", done));
  const { port } = silent.address() as { port: number };
  const transport = new StdioClientTransport({
    command: process.execPath, args: [join(REPO, "server", "dist", "alreadybuilt.mjs")], stderr: "ignore",
    env: { ...process.env, ALREADYBUILT_DB: trialDatabase(), GIT_ALLOW_PROTOCOL: "https", GIT_CONFIG_COUNT: "1",
      GIT_CONFIG_KEY_0: `url.https://127.0.0.1:${port}/.insteadOf`, GIT_CONFIG_VALUE_0: "https://github.com/" } as Record<string, string>,
  });
  const other = new Client({ name: "test", version: "1" });
  await other.connect(transport);
  const parent = tempDir();
  const pid = transport.pid!;
  const pending = other.callTool({ name: "use_app", arguments: { id: "pytition--pytition", target_dir: join(parent, "app") } }).catch(() => {});
  while (!existsSync(join(parent, "app"))) await new Promise((done) => setTimeout(done, 5));
  const closed = new Promise<void>((done) => { other.onclose = done; });
  process.kill(pid, "SIGTERM");
  await closed;
  await pending;
  silent.close();
  assert.deepEqual(readdirSync(parent), []);
});

test("package, plugin and MCP Registry entry have the same version, and the plugin contains the built server", () => {
  const plugin = JSON.parse(readFileSync(join(REPO, "plugin", ".claude-plugin", "plugin.json"), "utf8"));
  assert.equal(plugin.version, pkg.version);
  // Users get this copy, so it must be the one that the build makes.
  const published = join(REPO, "plugins", "alreadybuilt");
  const manifest = JSON.parse(readFileSync(join(published, ".claude-plugin", "plugin.json"), "utf8"));
  // A fixed version, which is the one before this between a release and the change of the plugin (D34).
  assert.match(manifest.version, /^\d+\.\d+\.\d+$/);
  assert.equal(manifest.mcpServers.alreadybuilt.args.at(-1), `alreadybuilt@${manifest.version}`);
  const cursor = JSON.parse(readFileSync(join(published, ".cursor-plugin", "plugin.json"), "utf8"));
  assert.deepEqual([cursor.name, cursor.version, cursor.mcpServers], [manifest.name, manifest.version, manifest.mcpServers]);
  assert.ok(existsSync(join(published, cursor.logo)));
  for (const file of [["skills", "new-app", "SKILL.md"], ["agents", "step-builder.md"]]) {
    assert.equal(readFileSync(join(published, ...file), "utf8"), readFileSync(join(REPO, "plugin", ...file), "utf8"));
  }
  // The comparison without a catalog must build its steps in exactly the same way.
  const agent = join("agents", "step-builder.md");
  assert.equal(readFileSync(join(REPO, "plugin-reader", agent), "utf8"), readFileSync(join(REPO, "plugin", agent), "utf8"));
  const registry = JSON.parse(readFileSync(join(REPO, "server", "server.json"), "utf8"));
  assert.deepEqual([registry.version, registry.packages[0].version], [pkg.version, pkg.version]);
  const { args } = JSON.parse(readFileSync(join(REPO, "server", "npm-readme.md"), "utf8").match(/^ *"args": .*$/m)![0].replace(/^/, "{") + "}");
  assert.deepEqual(registry.packages[0].runtimeArguments.map((item: { value: string }) => item.value), args.slice(0, -1));
  assert.deepEqual([registry.name, registry.packages[0].identifier], [pkg.mcpName, pkg.name]);
  for (const name of ["alreadybuilt.mjs", "catalog.db", "LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.txt"]) {
    assert.ok(existsSync(join(REPO, "plugin", "server", name)), name);
  }
});
