// The parts of the retrieval test that need the code of the server. See retrieval/README.md.
//   node e2e/retrieval.mjs tools catalog.db out.json                  the tool definitions that an agent sees
//   node e2e/retrieval.mjs search catalog.db queries.json out.json    the results for each query
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { Catalog } from "../src/catalog.ts";
import { searchText } from "../src/server.ts";

const [task, database, ...files] = process.argv.slice(2);
if (task === "tools") {
  const { Client } = await import("@modelcontextprotocol/client");
  const { StdioClientTransport } = await import("@modelcontextprotocol/client/stdio");
  const client = new Client({ name: "retrieval", version: "1" });
  await client.connect(new StdioClientTransport({
    command: process.execPath, args: [resolve(import.meta.dirname, "../src/index.ts")],
    env: { ...process.env, ALREADYBUILT_DB: resolve(database), ALREADYBUILT_UPDATE: "off" },
  }));
  const { tools } = await client.listTools();
  await client.close();
  writeFileSync(files[0], JSON.stringify(tools.map(({ name, description, inputSchema }) => ({ name, description, inputSchema })), null, 1));
} else {
  const catalog = new Catalog(database);
  const ids = (options) => catalog.search(options).map(({ app, score }) => ({ id: app.id, score }));
  const found = {};
  for (const [key, { query, retry_query, stack, app_type }] of Object.entries(JSON.parse(readFileSync(files[0], "utf8")))) {
    const filters = { stack, app_type: app_type ?? undefined };
    const first = { query, ...filters }, retry = { query: retry_query, ...filters };
    found[key] = {
      first: ids(first), characters: searchText(catalog, first).length, retry: ids(retry), retry_characters: searchText(catalog, retry).length,
      // Without filters and deeper, only to collect candidates for the judge.
      deep: ids({ query, limit: 20 }), retry_deep: ids({ query: retry_query, limit: 20 }),
    };
  }
  catalog.close();
  writeFileSync(files[1], JSON.stringify(found, null, 1));
}
