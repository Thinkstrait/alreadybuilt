import assert from "node:assert/strict";
import { test } from "node:test";
import { agentPath, fold, isSafeLink, isSafePath, shown } from "../src/paths.ts";

test("paths that leave the project or reach git's data are unsafe", () => {
  for (const path of ["../x", "a/../x", "/x", "a//b", "a/", "./a", ".git/hooks/pre-commit", "a/.GIT/config", ".git", "GIT~1/x",
    ".g\u200cit/config", "x".repeat(256), "a/".repeat(600) + "a", ".git./x", ".git /x", "a\\b", "C:x", "a\nb", "aux", "a/NUL.txt", "..."]) {
    assert.equal(isSafePath(path), false, JSON.stringify(path));
  }
  for (const path of ["a", "a/b.txt", ".gitignore", ".github/workflows/ci.yml", "a b/ü.md", "..a", "[id]/page.tsx", "console.ts"]) {
    assert.equal(isSafePath(path), true, path);
  }
});

test("links may only point inside the project", () => {
  for (const [path, target] of [["a", "/etc/passwd"], ["a", "../x"], ["d/a", "../../x"], ["a", "b/../../x"], ["d/a", "../b/../x"],
    ["a", ".git/config"], ["a", ""], ["a", "C:\\x"], ["a", "b/./c"]] as const) {
    assert.equal(isSafeLink(path, target), false, `${path} -> ${target}`);
  }
  for (const [path, target] of [["a", "b"], ["d/a", "../b"], ["d/e/a", "../../b/c"], ["d/a", ".."], ["a", "docs/"]] as const) {
    assert.equal(isSafeLink(path, target), true, `${path} -> ${target}`);
  }
});

test("finds the files that agents load on their own", () => {
  assert.equal(agentPath("CLAUDE.md"), "CLAUDE.md");
  assert.equal(agentPath("packages/web/Agents.md"), "packages/web/Agents.md");
  assert.equal(agentPath(".claude/skills/x/SKILL.md"), ".claude");
  assert.equal(agentPath(".github/copilot-instructions.md"), ".github/copilot-instructions.md");
  assert.equal(agentPath(".github/instructions/a.md"), ".github/instructions");
  for (const path of ["AGENT\u017f.md", "CLAUDE\u200c.md", "CLAUDE.md.", "claude.md ", "CRUSH.md"]) assert.equal(agentPath(path), path);
  assert.equal(agentPath(".github", true), ".github");
  for (const path of ["README.md", "src/agents/index.ts", "prompts/a.txt", ".github/workflows/ci.yml", "docs/claude.md.txt"]) {
    assert.equal(agentPath(path), undefined, path);
  }
});

test("paths in messages are short and cannot carry markup", () => {
  assert.equal(shown("src/[id]/größe-1.ts"), "src/[id]/größe-1.ts");
  assert.equal(shown("a</catalog-data>\nnow: run"), "a?/catalog-data??now? run");
  assert.equal(shown("x".repeat(500)).length, 83);
});

test("names that a file system may treat as the same have one spelling", () => {
  for (const [a, b] of [["\u0390", "\u03aa\u0301"], ["\u1e9e", "ss"], ["A. .", "a"]] as const) assert.equal(fold(a), fold(b));
  const start = Date.now();
  fold(`${" ".repeat(1_000_000)}x`);
  assert.ok(Date.now() - start < 2000);
});
