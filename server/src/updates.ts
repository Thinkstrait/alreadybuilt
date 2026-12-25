// Keeps the catalog up to date without any action from the user. The newest one is a file on a branch of the public
// repository. Asking for it says nothing about the user or their searches, and it does not depend on when they search.
import { existsSync, readdirSync, rmSync, statSync } from "node:fs";
import { mkdir, mkdtemp, rename, rm, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { isAbsolute, join } from "node:path";
import { Catalog, FORMAT } from "./catalog.ts";
import { CATALOG_SOURCE, fetchCommit, latestCommit, listFiles, readFiles } from "./git.ts";

const INTERVAL_MS = 60 * 60 * 1000;
const FRESH_MS = 50 * 60 * 1000; // a little less, so that the hourly check is never just too early
const MAX_BYTES = 200 * 1024 * 1024;
const FILE = "catalog.db";
const BRANCH = `catalog-v${FORMAT}`;
const NAME = /^(\d+)-([0-9a-f]{40})\.db$/; // date and commit

const WORK = "download-";
const DAY_MS = 24 * 60 * 60 * 1000;

/** The folder for downloads. Some containers have no home folder. The server then works without updates. */
export function cacheDir(env = process.env, platform = process.platform): string | undefined {
  const set = platform === "win32" ? env.LOCALAPPDATA : platform === "darwin" ? undefined : env.XDG_CACHE_HOME;
  if (set && isAbsolute(set)) return join(set, "alreadybuilt");
  try {
    const home = homedir();
    const folder = platform === "win32" ? ["AppData", "Local"] : platform === "darwin" ? ["Library", "Caches"] : [".cache"];
    return isAbsolute(home) ? join(home, ...folder, "alreadybuilt") : undefined;
  } catch {
    return undefined;
  }
}

export class LiveCatalog {
  #current: Catalog;
  readonly #dir: string | undefined;

  /** `dir` holds downloaded catalogs. Without it, or if the catalog that came with the server is fixed, nothing is downloaded. */
  constructor(shipped: string, dir?: string) {
    this.#current = new Catalog(shipped);
    this.#dir = dir && this.#current.date !== undefined ? join(dir, BRANCH) : undefined;
    this.#useStored();
  }

  get current(): Catalog {
    return this.#current;
  }

  /** Look for a newer catalog now and every hour, until the signal. Never throws: the catalog at hand keeps working. */
  keepUpdated(signal: AbortSignal): void {
    if (!this.#dir || signal.aborted) return;
    const check = () => void this.update(signal).catch((error: Error) => {
      if (!signal.aborted) console.error(`alreadybuilt: no new catalog, the last one stays in use. ${error.message}`);
    });
    const timer = setInterval(check, INTERVAL_MS).unref();
    signal.addEventListener("abort", () => clearInterval(timer), { once: true });
    check();
  }

  /** Other servers on this machine share the files and the time of the last check. */
  async update(signal?: AbortSignal): Promise<void> {
    if (!this.#dir) return;
    const known = this.#useStored();
    const checked = join(this.#dir, "checked");
    const age = Date.now() - (statSync(checked, { throwIfNoEntry: false })?.mtimeMs ?? 0);
    if (Math.abs(age) < FRESH_MS) return;

    await mkdir(this.#dir, { recursive: true });
    for (const name of readdirSync(this.#dir).filter((entry) => entry.startsWith(WORK))) {
      const path = join(this.#dir, name); // left over from a server that was killed
      if (Date.now() - (statSync(path, { throwIfNoEntry: false })?.mtimeMs ?? Infinity) > DAY_MS) discard(path);
    }
    const gitDir = await mkdtemp(join(this.#dir, WORK));
    try {
      const commit = await latestCommit(gitDir, CATALOG_SOURCE, BRANCH, signal);
      if (commit !== known) {
        await this.#download(gitDir, commit, signal);
        this.#useStored();
      }
      await writeFile(checked, "");
    } finally {
      await rm(gitDir, { recursive: true, force: true, maxRetries: 5 }).catch(() => {});
    }
  }

  async #download(gitDir: string, commit: string, signal?: AbortSignal): Promise<void> {
    await fetchCommit(gitDir, CATALOG_SOURCE, commit, signal);
    const file = (await listFiles(gitDir, commit, signal)).find(({ path, mode }) => path === FILE && mode === "100644");
    if (!file || file.size > MAX_BYTES) throw new Error("The published catalog is missing or too large.");
    const part = join(gitDir, FILE);
    for await (const [, data] of readFiles(gitDir, [file], signal)) await writeFile(part, data);
    const { date } = checkCatalog(part);
    // Never written in place: another server may be reading the old file, and Windows would refuse to replace it.
    const path = join(this.#dir!, `${date}-${commit}.db`);
    await rename(part, path).catch((error) => {
      if (!existsSync(path)) throw error; // otherwise another server was faster
    });
    // The same catalog can be published twice. Only the last one tells that nothing has changed since.
    for (const other of stores(this.#dir!)) if (other.date === date && other.commit !== commit) discard(join(this.#dir!, other.name));
  }

  /** Switch to the newest stored catalog that works, if it is newer. Returns its commit. */
  #useStored(): string | undefined {
    if (!this.#dir) return undefined;
    const stored = stores(this.#dir);
    for (const [index, { name, date, commit }] of stored.entries()) {
      const path = join(this.#dir, name);
      if (date > this.#current.date!) {
        try {
          const next = new Catalog(path);
          this.#current.close();
          this.#current = next;
        } catch {
          discard(path); // damaged. The next check downloads it again
          continue;
        }
      }
      for (const old of stored.slice(index + 1)) discard(join(this.#dir, old.name));
      return commit;
    }
    return undefined;
  }
}

function discard(path: string): void {
  try {
    rmSync(path, { recursive: true, force: true });
  } catch {} // Windows keeps it while another server has it open
}

function stores(dir: string): { name: string; date: number; commit: string }[] {
  let names: string[] = [];
  try {
    names = readdirSync(dir);
  } catch {} // nothing was downloaded yet
  return names.flatMap((name) => {
    const [, date, commit] = name.match(NAME) ?? [];
    return date && commit ? [{ name, date: Number(date), commit }] : [];
  }).sort((a, b) => b.date - a.date);
}

/** Whether servers would accept this file as an update. The workflow that publishes it asks the same. */
export function checkCatalog(path: string): { date: number; size: number } {
  const catalog = new Catalog(path);
  try {
    if (catalog.date === undefined || catalog.size === 0) throw new Error("The published catalog has no date or no applications.");
    // With a date in the future, servers would refuse every later catalog.
    if (catalog.date * 1000 > Date.now() + DAY_MS) throw new Error("The published catalog has a date in the future.");
    if (!catalog.all().some(({ id, name }) => catalog.search({ query: name }).some(({ app }) => app.id === id))) {
      throw new Error("Search does not work in the published catalog.");
    }
    return { date: catalog.date, size: catalog.size };
  } finally {
    catalog.close();
  }
}
