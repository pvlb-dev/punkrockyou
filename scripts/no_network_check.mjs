#!/usr/bin/env node
/* Static privacy guard: the page may talk to exactly one same-origin file. */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const web = path.join(root, "web");
const js = ["index.html", "static/app.js", "static/worker.js", "static/engine.js"]
  .map((f) => fs.readFileSync(path.join(web, f), "utf8"))
  .join("\n");

const problems = [];
const forbidden = [
  [/XMLHttpRequest/, "XMLHttpRequest"],
  [/WebSocket/, "WebSocket"],
  [/sendBeacon/, "sendBeacon"],
  [/localStorage/, "localStorage"],
  [/sessionStorage/, "sessionStorage"],
  [/document\.cookie/, "document.cookie"],
  [/indexedDB/, "indexedDB"],
  [/https?:\/\//, "absolute URL"],
];
for (const [re, name] of forbidden) {
  if (re.test(js)) problems.push(`forbidden API: ${name}`);
}

const fetchCalls = [...js.matchAll(/fetch\(/g)].length;
if (fetchCalls !== 1) problems.push(`expected exactly one fetch, found ${fetchCalls}`);
const worker = fs.readFileSync(path.join(web, "static/worker.js"), "utf8");
if (!/new URL\("\.\/model\.bin", import\.meta\.url\)/.test(worker)) {
  problems.push("the single fetch is not the relative model.bin");
}

if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log("privacy guard ok: one same-origin fetch, no storage, no absolute URLs");
