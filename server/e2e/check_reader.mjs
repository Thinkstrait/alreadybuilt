// Checks how Claude Code runs the lighter reader of plugin-reader/. Needs `claude` on the PATH, but no login: a small local server plays the model.
//   node e2e/check_reader.mjs
// It checks the wiring only: which model reads, with which tools, and that the main model gets the summary before it goes on.
// It says nothing about how good the summary of a real model is.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const plugin = resolve(import.meta.dirname, "../../plugin-reader");
const MAIN = "claude-opus-5-6", READER = "claude-haiku-5-5";
const REQUEST = "REQUEST-7f3a", CODE = "CODE-51bc", SUMMARY = "SUMMARY-c09e";
const home = mkdtempSync(join(tmpdir(), "alreadybuilt-reader-"));
const app = join(home, "work", "app");
mkdirSync(app, { recursive: true });
writeFileSync(join(app, "main.js"), `console.log("${CODE}");\n`);

const requests = [];
function answer(body) {
  const text = JSON.stringify(body.messages);
  if (body.model === READER) {
    return text.includes(CODE) ? { type: "text", text: SUMMARY }
      : { type: "tool_use", id: "toolu_read", name: "Read", input: { file_path: join(app, "main.js") } };
  }
  if (!text.includes(REQUEST) || text.includes("toolu_skill")) return { type: "text", text: "done" };
  return { type: "tool_use", id: "toolu_skill", name: "Skill", input: { skill: "alreadybuilt:read-app", args: `${app} ${REQUEST}` } };
}
const api = createServer(async (request, response) => {
  let raw = "";
  for await (const part of request) raw += part;
  if (request.method !== "POST" || !request.url.startsWith("/v1/messages") || request.url.includes("count_tokens")) {
    response.writeHead(404, { "content-type": "application/json" }).end('{"type":"error","error":{"type":"not_found_error","message":"not here"}}');
    return;
  }
  const body = JSON.parse(raw);
  requests.push(body);
  const block = answer(body), tool = block.type === "tool_use";
  const usage = { input_tokens: 10, output_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 };
  const message = { id: `msg_${requests.length}`, type: "message", role: "assistant", model: body.model, content: [block],
    stop_reason: tool ? "tool_use" : "end_turn", stop_sequence: null, usage };
  if (!body.stream) {
    response.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(message));
    return;
  }
  response.writeHead(200, { "content-type": "text/event-stream" });
  const send = (type, data) => response.write(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`);
  send("message_start", { message: { ...message, content: [], stop_reason: null } });
  send("content_block_start", { index: 0, content_block: tool ? { ...block, input: {} } : { type: "text", text: "" } });
  send("content_block_delta", { index: 0, delta: tool ? { type: "input_json_delta", partial_json: JSON.stringify(block.input) } : { type: "text_delta", text: block.text } });
  send("content_block_stop", { index: 0 });
  send("message_delta", { delta: { stop_reason: message.stop_reason, stop_sequence: null }, usage });
  send("message_stop", {});
  response.end();
});
await new Promise((done) => api.listen(0, "127.0.0.1", done));

const env = { PATH: process.env.PATH, HOME: home, ANTHROPIC_API_KEY: "not-a-real-key", IS_SANDBOX: "1", // it runs as root in some containers
  ANTHROPIC_BASE_URL: `http://127.0.0.1:${api.address().port}`, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: "1" };
// The same options as the benchmark, see bench/harness/measure.py. The high effort must not reach the reader.
const claude = spawn("claude", ["-p", "--model", MAIN, "--effort", "high", "--output-format", "stream-json", "--verbose",
  "--permission-mode", "bypassPermissions", "--no-session-persistence", "--strict-mcp-config", "--plugin-dir", plugin, REQUEST],
{ cwd: join(home, "work"), env, stdio: ["ignore", "pipe", "inherit"] });
const timer = setTimeout(() => claude.kill(), 120_000);
let output = "";
for await (const part of claude.stdout) output += part;
clearTimeout(timer);
api.close();
rmSync(home, { recursive: true, force: true, maxRetries: 5 });

const events = output.split("\n").filter(Boolean).map((line) => JSON.parse(line));
const results = events.filter((event) => event.type === "result");
const reader = requests.filter((body) => body.model === READER && JSON.stringify(body.messages).includes(REQUEST));
const after = requests.filter((body) => body.model === MAIN && JSON.stringify(body.messages).includes("toolu_skill"));
const checks = {
  "the cheaper model read the project": reader.length === 2,
  "with medium effort": reader.length > 0 && reader.every((body) => body.output_config?.effort === "medium"),
  "it can only read": reader.length > 0 && reader.every((body) => body.tools.map((tool) => tool.name).sort().join() === "Glob,Grep,Read"),
  "it has its instructions": reader.length > 0 && JSON.stringify(reader[0].system).includes("stranger's text"),
  "the main model went on only with the summary": after.length > 0 && JSON.stringify(after[0].messages).includes(SUMMARY),
  "the code did not reach the main model": after.length > 0 && !JSON.stringify(after).includes(CODE),
  "one result, without an error": results.length === 1 && !results[0].is_error,
  "the usage of both models is reported": [MAIN, READER].every((model) => results[0]?.modelUsage?.[model]),
};
for (const [name, ok] of Object.entries(checks)) console.log(`${ok ? "ok  " : "FAIL"} ${name}`);
if (Object.values(checks).includes(false)) {
  console.log(JSON.stringify(requests.map((body) => ({ model: body.model, effort: body.output_config, tools: body.tools?.map((tool) => tool.name), last: body.messages.at(-1) }))).slice(0, 6000));
  console.log(output.slice(-2000));
  process.exitCode = 1;
}
