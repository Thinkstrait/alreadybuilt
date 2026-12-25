// Checks a catalog as the servers of users will, before it is published. Needs Node.js 24.
//   node scripts/check-catalog.mjs catalog.db
import { checkCatalog } from "../src/updates.ts";

const { date, size } = checkCatalog(process.argv[2]);
console.log(`${size} applications, ${new Date(date * 1000).toISOString()}`);
