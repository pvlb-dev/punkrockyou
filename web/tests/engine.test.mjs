import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

import { RatEngine } from "../static/engine.js";

const blob = fs.readFileSync(new URL("../static/model.bin", import.meta.url));
const golden = JSON.parse(fs.readFileSync(new URL("../static/golden.json", import.meta.url)));
const engine = RatEngine.fromArrayBuffer(
  blob.buffer.slice(blob.byteOffset, blob.byteOffset + blob.byteLength),
);

test("blob loads with the expected shape", () => {
  assert.equal(engine.config.level, 1);
  assert.equal(engine.d % engine.nh, 0);
  assert.ok(engine.layers >= 1);
  assert.ok(engine.V > 94);
  assert.ok(engine.config.params > 200_000);
  assert.ok(blob.byteLength <= 4_500_000, `blob is ${blob.byteLength} bytes`);
});

test("golden NLL parity with the dequantised PyTorch model", () => {
  for (const item of golden.cases) {
    const score = engine.score(item.password);
    const delta = Math.abs(score.nll - item.nll_q4);
    assert.ok(
      delta < 2e-3,
      `${item.password}: js ${score.nll} vs py ${item.nll_q4} (delta ${delta})`,
    );
    assert.ok(score.bitsPerChar > 0);
  }
});

test("golden argmax matches the reference", () => {
  for (const item of golden.cases.slice(0, 4)) {
    const ids = engine.encode(item.password);
    const states = engine.initStates();
    const logits = engine.step(ids[0], states);
    let best = 0;
    for (let i = 1; i < logits.length; i++) if (logits[i] > logits[best]) best = i;
    assert.equal(best, item.argmax[0], `${item.password}: first-step argmax`);
  }
});

test("every shipped top candidate ranks first", () => {
  const top = golden.top || {};
  assert.ok(Object.keys(top).length > 0, "golden.top is missing");
  for (const [length, password] of Object.entries(top)) {
    const result = engine.rank(password);
    assert.equal(result.found, true, `length ${length}: ${password}`);
    assert.equal(result.rank, 1, `length ${length}: ${password}`);
    assert.ok(result.k > 0);
  }
});

test("the dumb list is readable and starts at rank 1", () => {
  const top = golden.top["8"];
  const list = engine.dumbest(8, 3);
  assert.equal(list.length, 3);
  assert.equal(list[0], top);
  for (const entry of list) assert.equal(entry.length, 8);
  assert.equal(engine.candidateAt(8, 0), top);
  assert.equal(engine.candidateAt(8, -1), null);
  assert.equal(engine.candidateAt(8, engine.candidateCount(8)), null);
  assert.equal(engine.candidateCount(8), 10000);
});

test("unknown passwords are reported as not found, never given a fake rank", () => {
  const result = engine.rank("zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz");
  assert.equal(result.found, false);
  assert.equal(result.rank, null);
  assert.ok(result.k >= 0);
});

test("lengths outside 4..32 and non-ASCII are rejected", () => {
  assert.throws(() => engine.score("abc"));
  assert.throws(() => engine.score("x".repeat(33)));
  assert.throws(() => engine.score("pässword"));
});

test("sampling stays inside the character vocabulary", () => {
  const guesses = engine.generate(8, 4, 42);
  assert.equal(guesses.length, 4);
  for (const guess of guesses) {
    assert.equal(guess.length, 8);
    for (const ch of guess) {
      assert.ok(engine.charToId.has(ch), `character ${ch} outside vocab`);
    }
  }
});
