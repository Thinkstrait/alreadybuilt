// The few git commands that copying a project needs. No checkout is made, so no hook, filter or attribute can run.
import { spawn } from "node:child_process";
import { delimiter, isAbsolute } from "node:path";
import { UseAppError } from "./errors.ts";

export interface TreeFile {
  mode: string;
  type: string;
  oid: string;
  size: number;
  path: string;
}

const FETCH_TIMEOUT_MS = 180_000;
const ASK_TIMEOUT_MS = 30_000;
const READ_TIMEOUT_MS = 120_000;
const MAX_LIST_BYTES = 8 * 1024 * 1024; // a few small tree objects can describe millions of files
const SETTINGS = ["protocol.allow=never", "protocol.https.allow=always", "protocol.ssh.allow=always", "core.hooksPath=/dev/null",
  "http.lowSpeedLimit=1000", "http.lowSpeedTime=60", "fetch.recurseSubmodules=false", "gc.auto=0", "maintenance.auto=false"].flatMap((setting) => ["-c", setting]);
/** Where new catalogs are published. */
export const CATALOG_SOURCE = "https://github.com/thinkstrait/alreadybuilt.git";
// Some people let git use SSH for all of GitHub. The search for a new catalog must not ask for their key, so this longer rule wins.
const OWN = CATALOG_SOURCE.slice(0, CATALOG_SOURCE.lastIndexOf("/") + 1);
SETTINGS.push("-c", `url.${OWN}.insteadOf=${OWN}`);
const windows = process.platform === "win32";

export function limited(milliseconds: number, cancel?: AbortSignal): AbortSignal {
  return AbortSignal.any([AbortSignal.timeout(milliseconds), ...(cancel ? [cancel] : [])]);
}

/** Start git. `ended` settles when it and its helpers have ended. Git starts others for downloads, so all are stopped together. */
function start(gitDir: string, args: string[], signal: AbortSignal) {
  signal.throwIfAborted();
  const env: NodeJS.ProcessEnv = { ...process.env, GIT_TERMINAL_PROMPT: "0", GIT_ASKPASS: "", GIT_DEFAULT_HASH: "sha1", GIT_NO_LAZY_FETCH: "1", LC_ALL: "C" };
  for (const name of ["GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_COMMON_DIR"]) {
    delete env[name]; // set when a client was itself started by git
  }
  // npx puts node_modules/.bin of the user's project first. A program there that is called git must not run.
  for (const name of Object.keys(env).filter((key) => key.toUpperCase() === "PATH")) {
    env[name] = env[name]!.split(delimiter).filter((folder) => isAbsolute(folder) && !/node_modules[\\/]+\.bin[\\/]*$/i.test(folder)).join(delimiter);
  }
  const child = spawn("git", [`--git-dir=${gitDir}`, ...SETTINGS, ...args], {
    env, stdio: ["pipe", "pipe", "pipe"], windowsHide: true,
    cwd: gitDir, // Windows looks for git.exe in this folder first, so it must not be the user's project
    detached: !windows, // makes a process group
  });
  let closed = false;
  const stop = () => {
    if (child.pid === undefined || closed) return;
    // Output that nobody reads, or that a helper of git keeps open, would delay the end forever.
    child.stdout.destroy();
    child.stderr.destroy();
    if (windows) spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" }).on("error", () => child.kill());
    else {
      try {
        process.kill(-child.pid, "SIGKILL");
      } catch {
        child.kill("SIGKILL");
      }
    }
  };
  signal.addEventListener("abort", stop, { once: true });
  child.stdin.on("error", () => {}); // git ended before it read everything. Its exit code tells why
  const ended = new Promise<number | null>((resolve, reject) => child.on("error", reject).on("close", resolve))
    .finally(() => {
      closed = true;
      signal.removeEventListener("abort", stop);
    });
  ended.catch(() => {});
  return { child, stop, ended };
}

async function run(gitDir: string, args: string[], signal: AbortSignal, maxBytes = MAX_LIST_BYTES): Promise<Buffer> {
  const { child, stop, ended } = start(gitDir, args, signal);
  child.stdin.end();
  const out: Buffer[] = [];
  let bytes = 0, errors = "";
  child.stdout.on("data", (chunk: Buffer) => {
    bytes += chunk.length;
    if (bytes > maxBytes) stop();
    else out.push(chunk);
  });
  child.stderr.on("data", (chunk) => { errors = (errors + chunk).slice(0, 10_000); });
  const code = await ended;
  signal.throwIfAborted();
  if (bytes > maxBytes) throw new UseAppError("Stopped: the project has more files than this tool allows.");
  if (code !== 0) throw new Error(errors.trim() || `git ${args[0]} ended with ${code}`);
  return Buffer.concat(out);
}

function explain(error: unknown, source: string, signal: AbortSignal): UseAppError {
  const { code, message } = error as NodeJS.ErrnoException;
  if (code === "ENOENT") return new UseAppError("git is not installed or not on the PATH. use_app needs it to download the project.");
  if (signal.aborted) return new UseAppError(`Downloading ${source} took too long or was cancelled.`);
  if (/not our ref|couldn't find remote ref|repository .*not found|could not read username|terminal prompts disabled/i.test(message)) {
    return new UseAppError(`${source} no longer offers the pinned commit. It may have been deleted or made private.`);
  }
  const detail = message.split("\n").find((line) => /^(fatal|error):/.test(line)) ?? message.split("\n")[0] ?? "";
  return new UseAppError(`Could not download from ${source}. Downloading needs an internet connection, searching does not. `
    + `Git said: ${detail.replace(/\/\/[^/@\s]*@/g, "//").slice(0, 300)}`);
}

/** Download one commit. Git computes the hash of everything it receives, so the content cannot differ from the pinned one. */
export async function fetchCommit(gitDir: string, source: string, commit: string, cancel?: AbortSignal): Promise<void> {
  const signal = limited(FETCH_TIMEOUT_MS, cancel);
  try {
    await run(gitDir, ["init", "--quiet", "--bare", "--template=", gitDir], signal);
    await run(gitDir, ["fetch", "--quiet", "--depth=1", "--no-tags", source, commit], signal);
    if ((await run(gitDir, ["cat-file", "-t", commit], signal)).toString().trim() !== "commit") throw new Error("fatal: not a commit");
  } catch (error) {
    throw explain(error, source, signal);
  }
}

/** The commit that a branch points to now, without downloading anything. */
export async function latestCommit(gitDir: string, source: string, branch: string, cancel?: AbortSignal): Promise<string> {
  const signal = limited(ASK_TIMEOUT_MS, cancel);
  try {
    // The repository is public. Without this, a missing one could open a sign-in window.
    const out = await run(gitDir, ["-c", "credential.helper=", "ls-remote", source, `refs/heads/${branch}`], signal);
    const commit = out.toString().match(/^([0-9a-f]{40})\t/)?.[1];
    if (!commit) throw new Error(`fatal: there is no branch ${branch}`);
    return commit;
  } catch (error) {
    throw explain(error, source, signal);
  }
}

export async function listFiles(gitDir: string, commit: string, cancel?: AbortSignal): Promise<TreeFile[]> {
  const out = await run(gitDir, ["ls-tree", "-r", "-z", "--long", "--full-tree", commit], limited(READ_TIMEOUT_MS, cancel));
  return out.toString("utf8").split("\0").filter(Boolean).map((line) => {
    const tab = line.indexOf("\t");
    const [mode = "", type = "", oid = "", size = ""] = line.slice(0, tab).split(/ +/);
    return { mode, type, oid, size: Number(size) || 0, path: line.slice(tab + 1) };
  });
}

/** The content of each file, in order, one at a time. */
export async function* readFiles(gitDir: string, files: TreeFile[], cancel?: AbortSignal): AsyncGenerator<[TreeFile, Buffer]> {
  if (files.length === 0) return;
  const signal = limited(READ_TIMEOUT_MS, cancel);
  const { child, stop, ended } = start(gitDir, ["cat-file", "--batch"], signal);
  child.stderr.resume();
  child.stdin.end(files.map((file) => `${file.oid}\n`).join(""));
  const chunks = child.stdout[Symbol.asyncIterator]();
  let buffer: Buffer = Buffer.alloc(0);

  async function more(): Promise<void> {
    const { value, done } = await chunks.next().finally(() => signal.throwIfAborted());
    if (done) throw new Error("git cat-file ended early");
    buffer = Buffer.concat([buffer, value]);
  }

  try {
    for (const file of files) {
      let end: number;
      while ((end = buffer.indexOf(10)) < 0) await more();
      const [oid, type, size] = buffer.subarray(0, end).toString().split(" ");
      if (oid !== file.oid || type !== "blob" || Number(size) !== file.size) throw new Error("git returned the wrong object");
      buffer = buffer.subarray(end + 1);
      const parts: Buffer[] = [];
      let missing = file.size + 1; // the content and a line break
      while (missing > 0) {
        if (buffer.length === 0) await more();
        const part = buffer.subarray(0, missing);
        parts.push(part);
        missing -= part.length;
        buffer = buffer.subarray(part.length);
      }
      yield [file, Buffer.concat(parts).subarray(0, file.size)];
    }
  } finally {
    stop();
    await ended.catch(() => {});
  }
}
