import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { REPO } from "./helpers.ts";

const skill = (plugin: string, name: string) => readFileSync(join(REPO, plugin, "skills", name, "SKILL.md"), "utf8").replaceAll("\r\n", "\n");

test("the variant with the lighter reader differs from the plugin only in step 4", () => {
  const split = (text: string) => text.match(/^([\s\S]*?\n)(4\. [\s\S]*?\n)(5\. [\s\S]*)$/)!.slice(1);
  const [before, step, after] = split(skill("plugin", "new-app"));
  const [readerBefore, readerStep, readerAfter] = split(skill("plugin-reader", "new-app"));
  assert.equal(readerBefore, before);
  assert.equal(readerAfter, after);
  assert.ok(!step!.includes("read-app") && readerStep!.includes("read-app"));
});

test("the reader's skill and agent name the same model", () => {
  const model = (text: string) => text.match(/^model: (.+)$/m)?.[1];
  const agent = readFileSync(join(REPO, "plugin-reader", "agents", "app-reader.md"), "utf8");
  assert.ok(model(agent));
  assert.equal(model(skill("plugin-reader", "read-app")), model(agent));
});
