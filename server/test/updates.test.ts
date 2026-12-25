import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, test } from "node:test";
import { pathToFileURL } from "node:url";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { CATALOG_SOURCE } from "../src/git.ts";
import { cacheDir, LiveCatalog } from "../src/updates.ts";
import { REPO, tempDir, trialDatabase } from "./helpers.ts";

const trial = trialDatabase();
const remote = join(tempDir(), "remote");
// Send requests for the published catalog to a local folder. helpers.ts already uses the first setting.
const REDIRECT = { GIT_CONFIG_COUNT: "2", GIT_CONFIG_KEY_1: `url.${pathToFileURL(remote).href}.insteadOf`, GIT_CONFIG_VALUE_1: CATALOG_SOURCE };
Object.assign(process.env, REDIRECT);

/** A copy of the trial catalog with this date, and with its first application renamed so that versions can be told apart. */
function database(date: number | undefined, name: string, sql = ""): string {
  const path = join(tempDir(), "catalog.db");
  copyFileSync(trial, path);
  const db = new DatabaseSync(path);
  if (date !== undefined) db.prepare("INSERT INTO meta VALUES ('date', ?)").run(String(date));
  db.prepare("UPDATE apps SET name = ?, search = 'name: ' || ? WHERE rowid = 1").run(name, name);
  db.exec(sql);
  db.close();
  return path;
}

function publish(path: string): void {
  const git = (...args: string[]) => execFileSync("git", ["-C", remote, "-c", "user.name=t", "-c", "user.email=t@example.com", ...args], { stdio: "pipe" });
  rmSync(remote, { recursive: true, force: true });
  mkdirSync(remote);
  git("init", "-q", "-b", "catalog-v1");
  copyFileSync(path, join(remote, "catalog.db"));
  git("add", "--force", "catalog.db");
  git("commit", "-q", "-m", "catalog");
}

/** The name in the catalog, and proof that searching works. */
const shown = (live: LiveCatalog) => live.current.search({ query: "short links" }).find(({ app }) => app.id === "adhocore--go-urlsh")?.app.name;
const forget = (dir: string) => rmSync(join(dir, "catalog-v1", "checked"), { force: true });

let dir = "";
beforeEach(() => { dir = tempDir(); });

test("takes a newer catalog while running, and starts with it next time without a connection", async () => {
  const shipped = database(100, "shipped");
  const live = new LiveCatalog(shipped, dir);
  publish(database(200, "newer"));
  await live.update();
  assert.equal(shown(live), "newer");
  rmSync(remote, { recursive: true });
  const next = new LiveCatalog(shipped, dir);
  assert.equal(shown(next), "newer");
  forget(dir);
  await assert.rejects(next.update());
  assert.equal(shown(next), "newer");
});

test("asks at most about once an hour, but uses what another server downloaded", async () => {
  const shipped = database(100, "shipped");
  const [one, two] = [new LiveCatalog(shipped, dir), new LiveCatalog(shipped, dir)];
  publish(database(200, "second"));
  await one.update();
  publish(database(300, "third"));
  await two.update();
  assert.equal(shown(two), "second");
  const anHourAgo = new Date(Date.now() - 3_600_000);
  utimesSync(join(dir, "catalog-v1", "checked"), anHourAgo, anHourAgo);
  one.current.close(); // Windows cannot delete a file that is open
  await two.update();
  assert.equal(shown(two), "third");
  assert.equal(readdirSync(join(dir, "catalog-v1")).filter((name) => name.endsWith(".db")).length, 1, "the old one is deleted");
});

test("never goes back to an older catalog, and does not download it twice", async () => {
  const live = new LiveCatalog(database(500, "shipped"), dir);
  publish(database(400, "older"));
  await live.update();
  assert.equal(shown(live), "shipped");
  forget(dir);
  const files = () => readdirSync(join(dir, "catalog-v1")).filter((name) => name.endsWith(".db"))
    .map((name) => [name, statSync(join(dir, "catalog-v1", name)).mtimeMs]);
  const before = files();
  await live.update();
  assert.equal(before.length, 1);
  assert.deepEqual(files(), before);
  assert.equal(shown(live), "shipped");
});

for (const [what, path] of [
  ["of another format", () => database(200, "bad", "UPDATE meta SET value = '2' WHERE key = 'format'")],
  ["without a date", () => database(undefined, "bad")],
  ["without applications", () => database(200, "bad", "DELETE FROM apps")],
  ["without a search index", () => database(200, "bad", "DROP TABLE apps_fts")],
  ["with an empty search index", () => database(200, "bad", "DELETE FROM apps_fts")],
  ["from the future", () => database(99_999_999_999, "bad")],
  ["with a source that is not on GitHub", () => database(200, "bad", "UPDATE apps SET source = 'ext::sh -c id' WHERE rowid = 2")],
  ["that is not a database", () => { const path = join(tempDir(), "x"); writeFileSync(path, "x".repeat(9999)); return path; }],
] as const) {
  test(`refuses a catalog ${what}`, async () => {
    const live = new LiveCatalog(database(100, "shipped"), dir);
    publish(path());
    await assert.rejects(live.update());
    assert.equal(shown(live), "shipped");
    assert.deepEqual(readdirSync(join(dir, "catalog-v1")), []);
  });
}

test("replaces a stored catalog that was damaged", async () => {
  const shipped = database(100, "shipped");
  publish(database(200, "newer"));
  const before = new LiveCatalog(shipped, dir);
  await before.update();
  before.current.close();
  const folder = join(dir, "catalog-v1");
  const stored = join(folder, readdirSync(folder).find((name) => name.endsWith(".db"))!);
  writeFileSync(stored, readFileSync(stored).subarray(0, 9000));
  const live = new LiveCatalog(shipped, dir);
  assert.equal(shown(live), "shipped");
  forget(dir);
  await live.update();
  assert.equal(shown(live), "newer");
});

test("downloads a catalog that was published twice only once more", async () => {
  const live = new LiveCatalog(database(100, "shipped"), dir);
  const folder = join(dir, "catalog-v1");
  const path = database(200, "newer");
  publish(path);
  await live.update();
  live.current.close(); // Windows cannot delete a file that is open
  const again = new LiveCatalog(database(200, "shipped"), dir);
  execFileSync("git", ["-C", remote, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "again"]);
  forget(dir);
  await again.update();
  const commit = execFileSync("git", ["-C", remote, "rev-parse", "HEAD"]).toString().trim();
  assert.deepEqual(readdirSync(folder).sort(), [`200-${commit}.db`, "checked"]);
});

test("removes what a killed server left behind", async () => {
  const folder = join(dir, "catalog-v1");
  const twoDaysAgo = new Date(Date.now() - 2 * 86_400_000);
  for (const name of ["download-old", "download-new"]) mkdirSync(join(folder, name), { recursive: true });
  utimesSync(join(folder, "download-old"), twoDaysAgo, twoDaysAgo);
  publish(database(200, "newer"));
  await new LiveCatalog(database(100, "shipped"), dir).update();
  assert.deepEqual(readdirSync(folder).filter((name) => name.startsWith("download-")), ["download-new"]);
});

test("works without a home folder", { skip: process.platform === "win32" }, () => {
  const { HOME } = process.env;
  try {
    process.env.HOME = "";
    assert.equal(cacheDir({}, "linux"), undefined);
    assert.equal(cacheDir({ XDG_CACHE_HOME: "/cache" }, "linux"), "/cache/alreadybuilt");
  } finally {
    process.env.HOME = HOME;
  }
});

test("a fixed catalog is never replaced", async () => {
  publish(database(200, "newer"));
  for (const live of [new LiveCatalog(database(undefined, "fixed"), dir), new LiveCatalog(database(100, "fixed"))]) {
    await live.update();
    assert.equal(shown(live), "fixed");
  }
  assert.deepEqual(readdirSync(dir), []);
});

/** The built server with its own catalog and an empty home folder, as after an installation. */
function installed(settings: Record<string, string> = {}) {
  const folder = tempDir();
  copyFileSync(join(REPO, "server", "dist", "alreadybuilt.mjs"), join(folder, "alreadybuilt.mjs"));
  copyFileSync(database(100, "shipped"), join(folder, "catalog.db"));
  const { ALREADYBUILT_DB: _, ...env } = process.env;
  return {
    command: process.execPath, args: [join(folder, "alreadybuilt.mjs")],
    env: { ...env, HOME: dir, XDG_CACHE_HOME: dir, LOCALAPPDATA: dir, ...settings } as Record<string, string>,
  };
}

test("the server updates itself, unless this is turned off", { timeout: 30_000 }, async () => {
  publish(database(200, "newer"));
  const cache = process.platform === "darwin" ? join(dir, "Library", "Caches") : dir;
  const updated = () => existsSync(join(cache, "alreadybuilt", "catalog-v1", "checked"));
  for (const [update, expected] of [["off", "shipped"], ["", "newer"]] as const) {
    const client = new Client({ name: "test", version: "1" });
    await client.connect(new StdioClientTransport({ ...installed({ ALREADYBUILT_UPDATE: update }), stderr: "ignore" }));
    try {
      if (update === "off") await new Promise((done) => setTimeout(done, 1000));
      else while (!updated()) await new Promise((done) => setTimeout(done, 20));
      const { content } = await client.callTool({ name: "search_apps", arguments: { query: "short links" } });
      assert.match(JSON.stringify(content), new RegExp(`name: ${expected}`));
      assert.equal(updated(), expected === "newer");
    } finally {
      await client.close(); // or the test run never ends
    }
  }
});

test("a check that hangs does not keep the server alive", { timeout: 20_000 }, async () => {
  // Accepts connections and never answers. On Windows, stopping git resets the connection.
  const silent = createServer((socket) => socket.on("error", () => {}));
  await new Promise<void>((done) => silent.listen(0, "127.0.0.1", done));
  const { port } = silent.address() as { port: number };
  const connected = new Promise((done) => silent.once("connection", done));
  const { command, args, env } = installed({ GIT_ALLOW_PROTOCOL: "https", GIT_CONFIG_KEY_1: `url.https://127.0.0.1:${port}/x.insteadOf` });
  const child = spawn(command, args, { env, stdio: ["pipe", "ignore", "ignore"] });
  const exited = new Promise((done) => child.once("exit", done));
  try {
    await connected;
    const start = Date.now();
    child.stdin.end();
    assert.equal(await exited, 0);
    assert.ok(Date.now() - start < 5000);
  } finally {
    child.kill("SIGKILL");
    silent.close();
  }
});
