// Checks a catalog as the servers of users will, before it is published. Needs Node.js 24.
//   node scripts/check-catalog.mjs catalog.db
import { checkCatalog } from "../src/updates.ts";

const { date, size } = checkCatalog(process.argv[2]);
// A date in the future would keep servers from ever taking a later catalog.
if (date * 1000 > Date.now() + 3_600_000) throw new Error("The date is in the future.");
console.log(`${size} applications, ${new Date(date * 1000).toISOString()}`);
