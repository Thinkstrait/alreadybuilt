// Makes the file that goes to npm: release/alreadybuilt-<version>.tgz. Run scripts/build.mjs first. Publishes nothing.
// package.json stays private, so that `npm publish` in this folder is refused. Only the copy made here can be published.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { execSync } from "node:child_process";
import { join, resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const release = join(root, "release");
const folder = join(release, "package");
rmSync(release, { recursive: true, force: true });
mkdirSync(folder, { recursive: true });
cpSync(join(root, "dist"), join(folder, "dist"), { recursive: true });
cpSync(join(root, "npm-readme.md"), join(folder, "README.md"));
// Nothing in the package is built or run at installation, so it needs neither of these.
const { private: _, scripts, devDependencies, ...manifest } = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
writeFileSync(join(folder, "package.json"), `${JSON.stringify(manifest, null, 2)}\n`);
execSync("npm pack --pack-destination ..", { cwd: folder, stdio: "inherit" }); // through a shell, because npm is a script on Windows
