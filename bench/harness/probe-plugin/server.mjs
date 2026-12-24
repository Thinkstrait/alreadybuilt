// Smallest stdio MCP server that can prove a plugin's server connects. Test fixture only.
import { createInterface } from "node:readline";

const send = (id, body) =>
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, ...body }) + "\n");

createInterface({ input: process.stdin }).on("line", (line) => {
  const { id, method, params } = JSON.parse(line);
  if (id === undefined) return; // notification
  if (method === "initialize") {
    send(id, {
      result: {
        protocolVersion: params.protocolVersion,
        capabilities: { tools: {} },
        serverInfo: { name: "probe", version: "0.0.1" },
      },
    });
  } else if (method === "tools/list") {
    send(id, {
      result: {
        tools: [{ name: "ping", description: "Returns pong.", inputSchema: { type: "object", properties: {} } }],
      },
    });
  } else if (method === "tools/call") {
    send(id, { result: { content: [{ type: "text", text: "pong" }] } });
  } else if (method === "ping") {
    send(id, { result: {} });
  } else {
    send(id, { error: { code: -32601, message: "Method not found" } });
  }
});
