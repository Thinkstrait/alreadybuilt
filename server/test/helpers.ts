import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import type { App } from "../src/catalog.ts";

export const REPO = resolve(import.meta.dirname, "..", "..");

export function tempDir(): string {
  const dir = mkdtempSync(join(tmpdir(), "alreadybuilt-test-"));
  process.once("exit", () => { // after everything that a test opened is closed
    try {
      rmSync(dir, { recursive: true, force: true, maxRetries: 3 });
    } catch {} // a leftover in the temporary folder is no reason to fail
  });
  return dir;
}

/** A database with the trial cards. They are test data, not catalog entries. */
export function trialDatabase(): string {
  const out = join(tempDir(), "catalog.db");
  const examples = join(REPO, "schema", "examples");
  const venv = join(REPO, ".venv", "bin", "python");
  const python = process.env.PYTHON ?? (existsSync(venv) ? venv : "python3");
  execFileSync(python, [join(REPO, "pipeline", "build_db.py"), "--draft", "--out", out,
    ...readdirSync(examples).map((name) => join(examples, name))]);
  return out;
}

export interface FileSpec {
  mode?: string;
  content?: string;
}
type Tree = Map<string, Tree | FileSpec>;

const remotes = tempDir();
// Send requests for this made-up GitHub account to local folders.
Object.assign(process.env, {
  GIT_ALLOW_PROTOCOL: "file",
  GIT_CONFIG_COUNT: "1",
  GIT_CONFIG_KEY_0: `url.${pathToFileURL(remotes).href}/.insteadOf`,
  GIT_CONFIG_VALUE_0: "https://github.com/test-org/",
});

/** Make a repository with any paths, also ones that git would normally refuse to add, and an App that points to it. */
export function makeApp(name: string, files: Record<string, string | FileSpec>): App {
  const dir = join(remotes, name);
  const git = (args: string[], input: string | Buffer = "") => execFileSync("git", ["-C", dir, ...args], { input }).toString().trim();
  execFileSync("git", ["init", "-q", "--bare", dir]);
  const root: Tree = new Map();
  for (const [path, value] of Object.entries({ LICENSE: "MIT text\n", ...files })) {
    const parts = path.split("/");
    let tree = root;
    for (const part of parts.slice(0, -1)) {
      if (!tree.has(part)) tree.set(part, new Map());
      tree = tree.get(part) as Tree;
    }
    tree.set(parts.at(-1)!, typeof value === "string" ? { content: value } : value);
  }
  const write = (tree: Tree): string => {
    const items = [...tree].map(([part, value]) => {
      if (value instanceof Map) return { part, mode: "40000", oid: write(value), key: `${part}/` };
      const oid = value.mode === "160000" ? "1".repeat(40) : git(["hash-object", "-w", "--stdin"], value.content ?? "");
      return { part, mode: value.mode ?? "100644", oid, key: part };
    }).sort((a, b) => Buffer.compare(Buffer.from(a.key), Buffer.from(b.key)));
    const data = Buffer.concat(items.flatMap(({ mode, part, oid }) => [Buffer.from(`${mode} ${part}\0`), Buffer.from(oid, "hex")]));
    return git(["hash-object", "-t", "tree", "-w", "--stdin", "--literally"], data);
  };
  const commit = git(["-c", "user.name=t", "-c", "user.email=t@example.com", "commit-tree", write(root), "-m", "test"]);
  git(["update-ref", "refs/heads/main", commit]);
  const license = (root.get("LICENSE") as FileSpec).content!;
  return {
    rowid: 1, id: `test-org--${name}`, name, stack: ["python"], app_type: "web", tokens: 5000, search: "", decide: "", adapt: "",
    source: `https://github.com/test-org/${name}`, commit_hash: commit, license: "MIT",
    license_files: [{ path: "LICENSE", sha256: createHash("sha256").update(license).digest("hex") }], copyright: "Copyright (c) 2026 Test",
  };
}

/** A tiny repository whose tree objects refer to each other so often that they describe 10^8 files. */
export function makeBomb(name: string): App {
  const app = makeApp(name, {});
  const git = (args: string[], input: string | Buffer = "") =>
    execFileSync("git", ["-C", join(remotes, name), ...args], { input }).toString().trim();
  const tree = (names: string[], mode: string, oid: string) => git(["hash-object", "-t", "tree", "-w", "--stdin"],
    Buffer.concat(names.flatMap((entry) => [Buffer.from(`${mode} ${entry}\0`), Buffer.from(oid, "hex")])));
  let oid = tree(["f"], "100644", git(["hash-object", "-w", "--stdin"], "x"));
  for (let level = 0; level < 8; level++) oid = tree([..."0123456789"], "40000", oid);
  const commit = git(["-c", "user.name=t", "-c", "user.email=t@example.com", "commit-tree", oid, "-m", "bomb"]);
  git(["update-ref", "refs/heads/main", commit]);
  return { ...app, commit_hash: commit };
}
