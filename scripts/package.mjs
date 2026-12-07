/**
 * Packages the module for installation from Foundry's "Install Module" page.
 *
 *   npm run package
 *
 * Builds the packs, then writes dist/module.zip (module.json + packs at the
 * zip root, as Foundry expects) and dist/module.json (the manifest). Attach
 * BOTH files to a GitHub release tagged v<version>; module.json's "manifest"
 * and "download" URLs point at those release assets.
 */

import { execFileSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const moduleDir = path.join(root, "module");
const dist = path.join(root, "dist");

execFileSync("node", [path.join(root, "scripts", "build-packs.mjs")], { stdio: "inherit" });

const manifest = JSON.parse(readFileSync(path.join(moduleDir, "module.json"), "utf8"));
const tag = `v${manifest.version}`;
if (!manifest.download?.includes(`/releases/download/${tag}/module.zip`)) {
  console.error(`module.json "download" must point at .../releases/download/${tag}/module.zip`);
  process.exit(1);
}
for (const pack of manifest.packs) {
  if (!existsSync(path.join(moduleDir, pack.path))) {
    console.error(`missing compiled pack: ${pack.path}`);
    process.exit(1);
  }
}

rmSync(dist, { recursive: true, force: true });
mkdirSync(dist);
const zip = path.join(dist, "module.zip");
if (process.platform === "win32") {
  execFileSync("powershell", ["-NoProfile", "-Command",
    `Compress-Archive -Path '${moduleDir}\\*' -DestinationPath '${zip}'`], { stdio: "inherit" });
} else {
  execFileSync("zip", ["-qr", zip, ".", "-x", "*.DS_Store"], { cwd: moduleDir, stdio: "inherit" });
}
cpSync(path.join(moduleDir, "module.json"), path.join(dist, "module.json"));
console.log(`packaged ${tag}: ${zip}`);
