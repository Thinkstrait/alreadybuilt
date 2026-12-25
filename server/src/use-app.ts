// Copies the pinned commit of an application into a folder. Runs none of its code.
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { chmod, lstat, mkdir, mkdtemp, readdir, realpath, rename, rm, rmdir, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, resolve, sep } from "node:path";
import type { App } from "./catalog.ts";
import { UseAppError } from "./errors.ts";
import { fetchCommit, listFiles, readFiles, type TreeFile } from "./git.ts";
import { agentPath, fold, foldPath, isSafeLink, isSafePath, linkTarget, shown } from "./paths.ts";

const ATTRIBUTION = "ATTRIBUTION.md";
const MAX_FILES = 20_000;
const MAX_BYTES = 200 * 1024 * 1024;
const MAX_LINK_BYTES = 4096;
const STAGING = ".alreadybuilt-";
// A new project often has these before its first file: from `git init`, and from allowing a tool in Claude Code.
const ALLOWED_IN_TARGET = new Set([".git", ".claude"]);

export interface Copied {
  dir: string;
  files: number;
  /** Files that were left out because agents, editors or git would load them on their own. */
  skipped: string[];
  /** Content that the repository only refers to, such as submodules. */
  missing: string[];
}

/** Make sure the folder exists and is empty. Returns the topmost folder that had to be created, if any. */
async function prepareTarget(dir: string): Promise<string | undefined> {
  const stat = await lstat(dir).catch((error: NodeJS.ErrnoException) => {
    if (error.code === "ENOENT") return undefined;
    throw new UseAppError(`Cannot use ${dir}: ${error.code}.`);
  });
  if (!stat) {
    // mkdir also reports the first folder it made, but on Windows in another spelling than ours.
    let topmost = dir;
    while (!existsSync(dirname(topmost))) topmost = dirname(topmost);
    await mkdir(dir, { recursive: true }).catch((error: NodeJS.ErrnoException) => {
      throw new UseAppError(`Cannot create ${dir}: ${error.code}.`);
    });
    return topmost;
  }
  if (!stat.isDirectory()) throw new UseAppError(`${dir} is not a folder. Choose a new or empty folder.`);
  const found = (await readdir(dir)).filter((name) => !ALLOWED_IN_TARGET.has(name));
  if (found.length > 0 && found.every((name) => name.startsWith(STAGING))) {
    throw new UseAppError(`${dir} has ${found[0]}, left over from a copy that was interrupted or is still running. If none is running, delete it and try again.`);
  }
  if (found.length > 0) {
    throw new UseAppError(`${dir} is not empty (it has ${found.slice(0, 3).map(shown).join(", ")}). Nothing was changed. Choose a new or empty folder.`);
  }
  return undefined;
}

async function removeCreated(dir: string, topmost: string): Promise<void> {
  for (let current = dir; ; current = dirname(current)) {
    await rmdir(current).catch(() => {}); // stays if someone else put something in it
    if (current === topmost || current === dirname(current)) return;
  }
}

/** Decide what to write, before anything is written. */
function plan(all: TreeFile[]) {
  if (all.length > MAX_FILES) throw new UseAppError("Stopped: the project has more files than this tool allows.");
  const files: TreeFile[] = [], links: TreeFile[] = [], missing: string[] = [];
  const skipped = new Set<string>();
  const names = new Set<string>(), folders = new Set<string>();
  for (const { path } of all) {
    if (!isSafePath(path)) throw new UseAppError("Stopped: the project has an unsafe path.", path);
    const name = foldPath(path);
    // Such a file could replace another one, or a link could take the place of a folder that is written to.
    if (names.has(name)) throw new UseAppError("Stopped: the project has two files that some systems treat as one.", path);
    names.add(name);
    for (let end = name.lastIndexOf("/"); end > 0; end = name.lastIndexOf("/", end - 1)) {
      const folder = name.slice(0, end);
      if (folders.has(folder)) break; // and so are the folders above it
      folders.add(folder);
    }
  }
  for (const name of names) {
    if (folders.has(name)) throw new UseAppError("Stopped: the project has a file and a folder with the same name.", name);
  }
  // Git treats any folder with these as a repository and runs commands from its settings, for example on `git status`.
  const isGitHead = (name: string) => {
    const folder = name.slice(0, name.lastIndexOf("/") + 1);
    return name === `${folder}head` && [names, folders].some((set) => set.has(`${folder}objects`) || set.has(`${folder}commondir`));
  };
  for (const file of all) {
    const isLink = file.mode === "120000";
    const agent = agentPath(file.path, isLink) ?? (isGitHead(foldPath(file.path)) ? file.path : undefined);
    if (agent) skipped.add(agent);
    else if (file.type !== "blob") missing.push(file.path); // a submodule
    else if (isLink) links.push(file);
    else files.push(file);
  }
  if (files.reduce((sum, file) => sum + file.size, 0) > MAX_BYTES) throw new UseAppError("Stopped: the project is larger than this tool allows.");
  const long = links.find((link) => link.size > MAX_LINK_BYTES);
  if (long) throw new UseAppError("Stopped: the project has a symbolic link that is not valid.", long.path);
  return { files, links, missing, skipped: [...skipped] };
}

async function checkLicense(gitDir: string, app: App, all: TreeFile[], signal?: AbortSignal): Promise<void> {
  const wanted = app.license_files.map(({ path }) => all.find((file) => file.path === path && file.mode.startsWith("100")));
  const missing = app.license_files.find((_, index) => !wanted[index]);
  if (missing) throw new UseAppError(`Stopped: the license file ${missing.path} is missing from the project.`);
  let index = 0;
  for await (const [file, data] of readFiles(gitDir, wanted as TreeFile[], signal)) {
    if (createHash("sha256").update(data).digest("hex") !== app.license_files[index++]!.sha256) {
      throw new UseAppError(`Stopped: the license file ${file.path} is not the one that was checked for the catalog.`);
    }
  }
}

function attribution(app: App, skipped: string[], original: string | undefined): string {
  const lines = [
    "# Attribution",
    "",
    `This project started as a copy of [${app.name}](${app.source}) and has probably been changed since.`,
    "",
    `- Source: ${app.source}`,
    `- Commit: ${app.commit_hash}`,
    `- License: ${app.license}, see ${app.license_files.map((file) => file.path).join(", ")}`,
    ...(app.copyright ? [`- Copyright notice: ${app.copyright}`] : []),
    `- Copied with AlreadyBuilt on ${new Date().toISOString().slice(0, 10)}`,
    ...(skipped.length ? [`- Left out, because coding agents, editors or git load them on their own: ${skipped.slice(0, 20).map(shown).join(", ")}${skipped.length > 20 ? " and more" : ""}`] : []),
    "",
    "Keep the license files when you share the project: the license asks for it. Keep this file too, so that others know",
    "where the project comes from.",
    "",
  ];
  if (original !== undefined) lines.push("---", "", `The original ${ATTRIBUTION} of the project:`, "", original);
  return lines.join("\n");
}

export async function useApp(app: App, targetDir: string, signal?: AbortSignal): Promise<Copied> {
  if (!isAbsolute(targetDir)) throw new UseAppError("target_dir must be an absolute path.");
  const dir = resolve(targetDir);
  let existing = dir;
  while (!existsSync(existing) && existing !== dirname(existing)) existing = dirname(existing);
  const real = await realpath(existing).catch(() => existing); // the path may go through a link
  if ([dir, real].some((path) => path.split(sep).some((part) => fold(part) === ".git"))) {
    throw new UseAppError("target_dir must not be inside a .git folder.");
  }
  // Files of the project would become settings there. Claude Code keeps whole working copies in .claude/worktrees.
  if ([dir, real].some((path) => {
    const parts = path.split(sep);
    const inside = parts.slice(parts.findIndex((part, index) => part === "worktrees" && parts[index - 1] === ".claude") + 1);
    return agentPath(inside.join("/")) !== undefined || inside.some((part) => fold(part) === ".ssh");
  })) {
    throw new UseAppError("target_dir must not be inside a folder with settings of an agent, an editor or SSH. Choose another folder.");
  }
  const gitDir = await mkdtemp(join(tmpdir(), "alreadybuilt-")).catch((error: NodeJS.ErrnoException) => {
    throw new UseAppError(`Cannot create a temporary folder in ${tmpdir()}: ${error.code}.`);
  });
  // Everything is written here first, so a failure never leaves half a project. It is inside the target because its
  // parent may be read-only or on another disk.
  let staging: string | undefined, created: string | undefined;
  const moved: string[] = [];
  try {
    created = await prepareTarget(dir);
    await fetchCommit(gitDir, app.source, app.commit_hash, signal);
    const all = await listFiles(gitDir, app.commit_hash, signal);
    const { files, links, missing, skipped } = plan(all);
    await checkLicense(gitDir, app, all, signal);

    const targets: [string, string][] = [];
    for await (const [file, data] of readFiles(gitDir, links, signal)) {
      const target = data.toString("utf8");
      if (!isSafeLink(file.path, target)) {
        throw new UseAppError("Stopped: a symbolic link points outside the project.", file.path);
      }
      if (fold(file.path) === fold(ATTRIBUTION)) missing.push(file.path); // replaced by our own file
      else if (agentPath(linkTarget(file.path, target))) skipped.push(file.path); // could lead to the user's own agent settings
      else targets.push([file.path, target]);
    }

    staging = await mkdtemp(join(dir, STAGING));
    let original: string | undefined;
    for await (const [file, data] of readFiles(gitDir, files, signal)) {
      if (fold(file.path) === fold(ATTRIBUTION)) {
        original = data.toString("utf8");
        continue;
      }
      if (data.length < 1024 && data.toString("latin1").startsWith("version https://git-lfs.github.com/spec/")) missing.push(file.path);
      const path = join(staging, file.path);
      await mkdir(dirname(path), { recursive: true });
      await writeFile(path, data, { flag: "wx" });
      if (file.mode === "100755") await chmod(path, 0o755);
    }
    await writeFile(join(staging, ATTRIBUTION), attribution(app, skipped, original), { flag: "wx" });
    // All folders exist before the first link does, so nothing is ever written through a link.
    for (const [path] of targets) await mkdir(dirname(join(staging, path)), { recursive: true });
    for (const [path, target] of targets) {
      await symlink(target, join(staging, path)).catch((error: NodeJS.ErrnoException) => {
        if (error.code !== "EPERM") throw error;
        return writeFile(join(staging!, path), target, { flag: "wx" }); // Windows without the right to make links, as git does
      });
    }

    const entries = await readdir(staging);
    const unexpected = (await readdir(dir)).filter((name) => !ALLOWED_IN_TARGET.has(name) && join(dir, name) !== staging);
    if (unexpected.length > 0) throw new UseAppError(`${dir} changed during the download. Nothing was copied.`);
    for (const name of entries) {
      await rename(join(staging, name), join(dir, name));
      moved.push(name);
    }
    await rmdir(staging);
    return { dir, files: files.length + targets.length, skipped, missing };
  } catch (error) {
    for (const name of moved) await rm(join(dir, name), { recursive: true, force: true });
    if (staging) await rm(staging, { recursive: true, force: true });
    if (created) await removeCreated(dir, created);
    if (error instanceof UseAppError) throw error;
    const { code, name, message } = error as NodeJS.ErrnoException;
    if (signal?.aborted) throw new UseAppError("Cancelled. Nothing was copied.");
    if (name === "TimeoutError") throw new UseAppError("Stopped: reading the project took too long. Nothing was copied.");
    throw new UseAppError(`Copying failed: ${code ?? shown(message)}. Nothing was copied.`);
  } finally {
    // The copy is complete or undone by now, so a file that is still locked is no reason to report a failure.
    await rm(gitDir, { recursive: true, force: true, maxRetries: 5 }).catch(() => {});
  }
}
