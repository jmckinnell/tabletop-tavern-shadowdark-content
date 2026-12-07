/**
 * Compiles the JSON library in data/ into LevelDB compendium packs under
 * module/packs/, using the official Foundry CLI.
 *
 *   npm run build            - compile all packs
 *   npm run deploy           - compile, then copy module/ into your Foundry
 *                              Data/modules folder (set FOUNDRY_DATA_PATH)
 *
 * Every pack listed in module/module.json must exist, so empty data
 * folders still produce an (empty) pack.
 */

import { compilePack } from "@foundryvtt/foundryvtt-cli";
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const PACKS = [
  "classes",
  "ancestries",
  "backgrounds",
  "spells",
  "monsters",
  "gear",
  "magic-items",
  "properties",
  "deities",
];

/**
 * Embedded documents (an actor's items) are stored under their own keys in a
 * pack, "!actors.items!<actorId>.<itemId>". The JSON library only needs the
 * top-level _key, so fill the embedded ones in here.
 */
function addEmbeddedKeys(doc) {
  if (doc._key?.startsWith("!actors!") && Array.isArray(doc.items)) {
    for (const item of doc.items) {
      item._key ??= `!actors.items!${doc._id}.${item._id}`;
    }
  }
}

for (const pack of PACKS) {
  const src = path.join(root, "data", pack);
  const dest = path.join(root, "module", "packs", pack);
  if (!existsSync(src)) mkdirSync(src, { recursive: true });
  rmSync(dest, { recursive: true, force: true });
  const count = readdirSync(src).filter((f) => f.endsWith(".json")).length;
  console.log(`compiling ${pack} (${count} documents)`);
  await compilePack(src, dest, { log: false, recursive: true, transformEntry: addEmbeddedKeys });
}
console.log("done.");

if (process.argv.includes("--deploy")) {
  const dataPath = process.env.FOUNDRY_DATA_PATH;
  if (!dataPath) {
    console.error(
      "Set FOUNDRY_DATA_PATH to your Foundry user data folder, e.g.\n" +
        "  set FOUNDRY_DATA_PATH=C:\\Users\\you\\AppData\\Local\\FoundryVTT\\Data"
    );
    process.exit(1);
  }
  const target = path.join(dataPath, "modules", "shadowdark-custom-content");
  rmSync(target, { recursive: true, force: true });
  cpSync(path.join(root, "module"), target, { recursive: true });
  console.log(`deployed to ${target}`);
}
