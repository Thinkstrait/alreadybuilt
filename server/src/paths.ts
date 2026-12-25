// Which paths of a downloaded project may be written. The repository is untrusted.
import { posix } from "node:path";

// Files that coding agents, editors and npx load or run on their own, at any depth.
const AGENT_NAMES = new Set([
  "claude.md", "claude.local.md", "agents.md", "agents.override.md", "agent.md", "gemini.md", "qwen.md", "warp.md", "crush.md",
  ".mcp.json", "mcp.json", "opencode.json", "opencode.jsonc", "crush.json", ".crush.json", ".aider.conf.yml",
  ".cursorrules", ".windsurfrules", ".clinerules", ".roorules", ".goosehints", ".rules",
  ".agent", ".agents", ".aiassistant", ".amazonq", ".augment", ".claude", ".claude-plugin", ".codex", ".continue", ".crush", ".cursor",
  ".factory", ".gemini", ".idx", ".junie", ".kilocode", ".kiro", ".openhands", ".opencode", ".qwen", ".roo", ".trae", ".vscode",
  ".windsurf", ".zed",
  // The server is started with npx, which starts programs from node_modules/.bin of the folder it runs in. Windows even looks for them in the folder itself.
  "node_modules", "npx.cmd", "npx.exe", "npx.bat", "npx.com", "node.cmd", "node.exe", "node.bat", "node.com",
]);
// Longer ones cannot be written on most systems, and would take long to check.
const MAX_PATH = 1024;
const MAX_NAME = 255;
const GITHUB_AGENT_NAMES = new Set([
  "copilot-instructions.md", "instructions", "prompts", "agents", "chatmodes", "skills", "hooks", "copilot",
]);

/**
 * One spelling for all names that some file system treats as the same. macOS and Windows ignore case, macOS ignores
 * invisible characters, and Windows ignores dots and spaces at the end.
 */
export function fold(name: string): string {
  const folded = name.normalize("NFKC").replace(/\p{Default_Ignorable_Code_Point}/gu, "")
    .toLowerCase().toUpperCase().toLowerCase().normalize("NFKC");
  let end = folded.length; // a regular expression would take quadratic time here
  while (end > 0 && (folded[end - 1] === "." || folded[end - 1] === " ")) end--;
  return folded.slice(0, end);
}

export function foldPath(path: string): string {
  return path.split("/").map(fold).join("/");
}

/** A path from the project as it may appear in a message: a stranger chose it, and an agent reads it. */
export function shown(path: string): string {
  const plain = path.replace(/[^\p{L}\p{N} ._/@+()[\]-]/gu, "?");
  return plain.length > 80 ? `${plain.slice(0, 80)}...` : plain;
}

/** The part of the path that belongs to an agent or editor, such as `.claude`, or undefined. */
export function agentPath(path: string, isLink = false): string | undefined {
  const parts = path.split("/");
  const names = parts.map(fold);
  const index = names.findIndex((name, i) =>
    AGENT_NAMES.has(name) || (GITHUB_AGENT_NAMES.has(name) && names[i - 1] === ".github"));
  if (index >= 0) return parts.slice(0, index + 1).join("/");
  // A link could give a folder with agent files under a harmless name the name .github.
  return isLink && names.at(-1) === ".github" ? path : undefined;
}

/** Whether a path from a git tree stays inside the project on every operating system and does not touch git's own data. */
export function isSafePath(path: string): boolean {
  return path.length <= MAX_PATH && path.split("/").every((part) => {
    if (part.length > MAX_NAME) return false;
    const name = fold(part);
    return name !== "" && name !== ".git" && !/^git~\d+$/.test(name) && !/[\\:\x00-\x1f\x7f]/.test(part)
      && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/.test(name);
  });
}

/** The path in the project that a symbolic link leads to. */
export function linkTarget(path: string, target: string): string {
  return posix.join(posix.dirname(path), target.replace(/\/$/, ""));
}

/**
 * Whether a symbolic link stays inside the project. `..` is only accepted at the start of the target: there it leaves real
 * folders, while after a name it could leave the folder that another link points to.
 */
export function isSafeLink(path: string, target: string): boolean {
  const clean = target.replace(/\/$/, "");
  if (clean === "" || posix.isAbsolute(clean) || posix.normalize(clean) !== clean) return false;
  const resolved = linkTarget(path, target);
  return resolved === "." || isSafePath(resolved);
}
