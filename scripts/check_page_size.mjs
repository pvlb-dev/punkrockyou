#!/usr/bin/env node
/* The page has a hard size budget: one HTML file, four JS/CSS files, one blob. */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const web = path.join(root, "web");
const files = [
  "index.html",
  "static/style.css",
  "static/app.js",
  "static/worker.js",
  "static/engine.js",
  "static/model.bin",
];
const budget = 5_000_000;
let total = 0;
for (const file of files) {
  const p = path.join(web, file);
  if (!fs.existsSync(p)) {
    console.error(`missing ${file}`);
    process.exit(1);
  }
  const size = fs.statSync(p).size;
  total += size;
  console.log(`${file.padEnd(22)} ${size.toLocaleString()} bytes`);
}
console.log(`${"total".padEnd(22)} ${total.toLocaleString()} bytes (budget ${budget.toLocaleString()})`);
if (total > budget) {
  console.error("page over budget");
  process.exit(1);
}
