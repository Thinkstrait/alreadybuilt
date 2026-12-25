#!/usr/bin/env node
import { fileURLToPath } from "node:url";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import { createServer } from "./server.ts";
import { cacheDir, LiveCatalog } from "./updates.ts";

// SQLite in Node.js has had full-text search since 22.16 and 24.0.
const [major = 0, minor = 0] = process.versions.node.split(".").map(Number);
if (major < 22 || (major === 22 && minor < 16) || major === 23) {
  console.error(`alreadybuilt: needs Node.js 22.16 or later, or 24 or later. This is ${process.versions.node}.`);
  process.exit(1);
}

// The build puts catalog.db next to the server. Newer ones are downloaded, unless one of these two variables is set.
const path = process.env.ALREADYBUILT_DB || fileURLToPath(new URL("catalog.db", import.meta.url));
try {
  const fixed = Boolean(process.env.ALREADYBUILT_DB) || process.env.ALREADYBUILT_UPDATE === "off";
  const catalog = new LiveCatalog(path, fixed ? undefined : cacheDir());
  const connection = serveStdio(() => createServer(() => catalog.current), { onerror: (error) => console.error(`alreadybuilt: ${error.message}`) });
  // Closing cancels a running copy, which then removes what it wrote. The process ends when that is done.
  const ended = new AbortController();
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"] as const) {
    process.once(signal, () => {
      ended.abort();
      void connection.close();
    });
  }
  for (const event of ["end", "close"]) process.stdin.once(event, () => ended.abort());
  catalog.keepUpdated(ended.signal);
} catch (error) {
  console.error(`alreadybuilt: cannot open the catalog ${path}: ${(error as Error).message}`);
  process.exitCode = 1;
}
