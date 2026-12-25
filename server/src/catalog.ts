// Read-only access to catalog.db, which pipeline/build_db.py writes.
import type { DatabaseSync } from "node:sqlite";

/** The tables that this server can read. Each format has its own branch with updates, see updates.ts. */
export const FORMAT = "1";

export interface App {
  rowid: number;
  id: string;
  name: string;
  stack: string[];
  app_type: string;
  tokens: number;
  search: string;
  decide: string;
  adapt: string;
  source: string;
  commit_hash: string;
  license: string;
  license_files: { path: string; sha256: string }[];
  copyright: string | null;
}

export interface Match {
  app: App;
  score: number;
}

export interface SearchOptions {
  query: string;
  stack?: string[] | undefined;
  app_type?: string | undefined;
  limit?: number | undefined;
}

const SOURCE = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/;
const COMMIT = /^[0-9a-f]{40}$/;
// Tuned on the development requests of the retrieval test (retrieval/README.md, D30).
export const THRESHOLD = 0.5;
const FIELD_GROUPS = [
  { columns: "name category keywords description", weight: 1 },
  { columns: "features stack", weight: 0.6 },
];
// Words that every request for an application contains, so they say nothing about which one. The last line names kinds of
// programs: without it, every terminal program matches "command line password manager". The filter app_type is for that.
const STOP_WORDS = new Set(
  `a an and are as at be by can create for from have i in is it like make me my new of on or our simple small so some that
  the their them they this to us use user users want we where which who will with you your
  app application apps applications build need online platform program site software system tool web website
  api bot browser cli command console desktop extension game line mobile terminal`.split(/\s+/),
);

export function queryTerms(query: string): string[] {
  const words = query.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  return [...new Set(words)].filter((word) => !STOP_WORDS.has(word)).slice(0, 30);
}

export class Catalog {
  readonly #db: DatabaseSync;
  readonly #apps = new Map<number, App>();
  readonly #stackNames = new Map<string, string>();

  /** When it was made, in seconds. A catalog without a date is fixed: tests and the benchmark need one that never changes. */
  readonly date: number | undefined;

  constructor(path: string) {
    // Loaded here and not with an import, so that index.ts can first tell users of an old Node.js what is wrong.
    this.#db = new (process.getBuiltinModule("node:sqlite").DatabaseSync)(path, { readOnly: true });
    try {
      this.date = this.#read(path);
    } catch (error) {
      this.#db.close();
      throw error;
    }
  }

  #read(path: string): number | undefined {
    const meta = new Map(this.#db.prepare("SELECT key, value FROM meta").all().map(({ key, value }) => [key, value]));
    const format = meta.get("format");
    if (format !== FORMAT) throw new Error(`${path} has format ${format}, this server reads ${FORMAT}`);
    const damage = this.#db.prepare("PRAGMA quick_check(1)").get()?.quick_check;
    if (damage !== "ok") throw new Error(`${path} is damaged: ${damage}`);
    for (const row of this.#db.prepare("SELECT * FROM apps").all()) {
      const app = { ...row, stack: JSON.parse(String(row.stack)), license_files: JSON.parse(String(row.license_files)) };
      if (!SOURCE.test(String(row.source)) || !COMMIT.test(String(row.commit_hash)) || app.license_files.length === 0) {
        throw new Error(`${path} has an entry that is not valid: ${row.id}`);
      }
      this.#apps.set(Number(row.rowid), app as unknown as App);
    }
    const indexed = this.#db.prepare("SELECT count(*) AS count FROM apps_fts").get()?.count;
    if (indexed !== this.size) throw new Error(`${path} has ${this.size} applications, but search knows ${indexed}`);
    for (const row of this.#db.prepare("SELECT alias, name FROM stack_names").all()) {
      this.#stackNames.set(String(row.alias), String(row.name));
    }
    const date = meta.get("date");
    if (date !== undefined && !/^\d{1,12}$/.test(String(date))) throw new Error(`${path} has a date that is not valid`);
    return date === undefined ? undefined : Number(date);
  }

  close(): void {
    this.#db.close();
  }

  get size(): number {
    return this.#apps.size;
  }

  all(): App[] {
    return [...this.#apps.values()];
  }

  get(id: string): App | undefined {
    return this.#apps.values().find((app) => app.id === id);
  }

  /**
   * Applications at or above the threshold, best first.
   *
   * The score is the share of the query that an application covers, with rare words counting more. BM25 alone has no fixed
   * scale, so it cannot say that nothing fits. It only orders applications with the same score.
   */
  search({ query, stack = [], app_type, limit = 5 }: SearchOptions): Match[] {
    const terms = queryTerms(query);
    if (terms.length === 0) return [];
    const scores = new Map<number, number>();
    let total = 0;
    for (const term of terms) {
      const best = new Map<number, number>();
      for (const { columns, weight } of FIELD_GROUPS) {
        for (const rowid of this.#rows(`{${columns}} : "${term}"`)) {
          best.set(rowid, Math.max(best.get(rowid) ?? 0, weight));
        }
      }
      const rarity = Math.log(1 + (this.size - best.size + 0.5) / (best.size + 0.5));
      total += rarity;
      for (const [rowid, weight] of best) scores.set(rowid, (scores.get(rowid) ?? 0) + rarity * weight);
    }
    const order = this.#rows(terms.map((term) => `"${term}"`).join(" OR "));
    const wanted = stack.map((name) => this.#stackNamesFor(name));
    return order
      .map((rowid) => ({ app: this.#apps.get(rowid)!, score: (scores.get(rowid) ?? 0) / total }))
      .filter(({ app, score }) =>
        score >= THRESHOLD && (!app_type || app.app_type === app_type) && wanted.every((names) => names.some((name) => app.stack.includes(name))))
      .sort((a, b) => b.score - a.score) // stable, so BM25 decides between equal scores
      .slice(0, limit);
  }

  /** Ways the catalog may write a technology. It has no spaces: ruby-on-rails, tailwindcss. */
  #stackNamesFor(name: string): string[] {
    const lower = name.trim().toLowerCase();
    return [lower, lower.replace(/\s+/g, "-"), lower.replace(/\s+/g, "")].map((form) => this.#stackNames.get(form) ?? form);
  }

  #rows(match: string): number[] {
    return this.#db.prepare("SELECT rowid FROM apps_fts WHERE apps_fts MATCH ? ORDER BY bm25(apps_fts), rowid")
      .all(match).map((row) => Number(row.rowid));
  }
}
