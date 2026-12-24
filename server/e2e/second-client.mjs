// Uses the built server from opencode, a coding agent that is not Claude Code. Needs no account: a script answers in place
// of the language model, so this tests the connection and the tools, not how a model behaves.
//   node e2e/second-client.mjs catalog.db      downloads opencode with npx and one trial project from GitHub
import { execFile } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { promisify } from "node:util";

const OPENCODE = "opencode-ai@1.19.6";
const work = mkdtempSync(join(tmpdir(), "alreadybuilt-opencode-"));
const target = join(work, "app");
const steps = [
  ["search_apps", { query: "link shortener with click counter" }, /id: adhocore--go-urlsh/],
  ["get_app", { id: "adhocore--go-urlsh" }, /not_included:/],
  ["use_app", { id: "adhocore--go-urlsh", target_dir: target }, /Copied \d+ files/],
];
const results = [];

const model = createServer(async (request, response) => {
  let body = "";
  for await (const chunk of request) body += chunk;
  const { messages = [], tools = [], stream } = JSON.parse(body || "{}");
  const answers = messages.filter((message) => message.role === "tool").map((message) => JSON.stringify(message.content));
  let delta = { role: "assistant", content: "Done." };
  if (tools.length > 0) { // requests without tools only ask for a title
    results.splice(0, results.length, ...answers);
    const step = steps[answers.length];
    const tool = step && tools.find((item) => item.function.name.endsWith(step[0]));
    if (step && !tool) console.error(`opencode did not offer ${step[0]}`);
    if (tool) {
      delta = { role: "assistant", content: null, tool_calls: [{
        index: 0, id: `call_${answers.length}`, type: "function", function: { name: tool.function.name, arguments: JSON.stringify(step[1]) } }] };
    }
  }
  const finish_reason = delta.tool_calls ? "tool_calls" : "stop";
  const base = { id: "x", created: 0, model: "scripted", usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 } };
  if (!stream) {
    response.setHeader("content-type", "application/json");
    response.end(JSON.stringify({ ...base, object: "chat.completion", choices: [{ index: 0, message: delta, finish_reason }] }));
    return;
  }
  response.setHeader("content-type", "text/event-stream");
  for (const choice of [{ index: 0, delta, finish_reason: null }, { index: 0, delta: {}, finish_reason }]) {
    response.write(`data: ${JSON.stringify({ ...base, object: "chat.completion.chunk", choices: [choice] })}\n\n`);
  }
  response.end("data: [DONE]\n\n");
});
await new Promise((done) => model.listen(0, "127.0.0.1", done));

writeFileSync(join(work, "opencode.json"), JSON.stringify({
  $schema: "https://opencode.ai/config.json",
  model: "scripted/scripted",
  permission: { "*": "allow" },
  share: "disabled",
  autoupdate: false,
  provider: { scripted: {
    npm: "@ai-sdk/openai-compatible", name: "Scripted",
    options: { baseURL: `http://127.0.0.1:${model.address().port}/v1`, apiKey: "none" }, models: { scripted: { name: "Scripted", tool_call: true } },
  } },
  mcp: { alreadybuilt: {
    type: "local", command: [process.execPath, resolve(import.meta.dirname, "../dist/alreadybuilt.mjs")],
    environment: { ALREADYBUILT_DB: resolve(process.argv[2]) }, enabled: true,
  } },
}));
const run = promisify(execFile)("npx", ["--yes", OPENCODE, "run", "Make me a link shortener"], {
  cwd: work, timeout: 240_000, env: { ...process.env, HOME: work, XDG_CONFIG_HOME: join(work, ".config"), XDG_DATA_HOME: join(work, ".data") },
});
run.child.stdin.end(); // opencode waits for it
const { stderr } = await run.catch((error) => error);
model.closeAllConnections();
model.close();

let failed = false;
steps.forEach(([name, , expected], index) => {
  const ok = expected.test(results[index] ?? "");
  failed ||= !ok;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}`);
});
const copied = ["LICENSE", "main.go", "ATTRIBUTION.md"].every((name) => existsSync(join(target, name)))
  && readFileSync(join(target, "ATTRIBUTION.md"), "utf8").includes("adhocore/go-urlsh");
console.log(`${copied ? "ok  " : "FAIL"} the project was copied`);
if (failed || !copied) console.error(String(stderr).slice(-3000), results);
process.exit(failed || !copied ? 1 : 0);
