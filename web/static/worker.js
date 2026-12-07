/* Off-main-thread inference. Loads the single blob and answers the UI. */

import { RatEngine } from "./engine.js";

let enginePromise = null;

function loadEngine() {
  if (!enginePromise) {
    enginePromise = (async () => {
      const url = new URL("./model.bin", import.meta.url);
      const response = await fetch(url);
      if (!response.ok) throw new Error(`could not load the model (${response.status})`);
      const buffer = await response.arrayBuffer();
      const engine = RatEngine.fromArrayBuffer(buffer);
      self.postMessage({
        type: "ready",
        bytes: buffer.byteLength,
        config: engine.config,
        params: engine.config.params || 0,
        lengths: engine.vocab.len_tokens.map((t) => t.length),
      });
      return engine;
    })();
  }
  return enginePromise;
}

// Warm the model immediately so the page is ready before the first keystroke.
loadEngine().catch((error) => {
  self.postMessage({ type: "fatal", ok: false, error: String((error && error.message) || error) });
});

self.onmessage = async (event) => {
  const { id, type, password, length, count, seed } = event.data || {};
  try {
    const engine = await loadEngine();
    if (type === "check") {
      const score = engine.score(password);
      const rank = engine.rank(password);
      self.postMessage({
        id,
        type: "result",
        ok: true,
        passwordLength: password.length,
        nll: score.nll,
        bitsPerChar: score.bitsPerChar,
        rank: rank.found ? rank.rank : null,
        capacity: rank.k,
        found: rank.found,
      });
    } else if (type === "dumb") {
      const offset = Math.max(0, Number(event.data.offset) || 0);
      const n = Math.min(50, Math.max(1, Number(event.data.count) || 12));
      const guesses = engine.dumbest(length, n, offset);
      self.postMessage({
        id,
        type: "dumb",
        ok: true,
        length,
        offset,
        guesses,
        capacity: engine.candidateCount(length),
      });
    } else if (type === "sample") {
      const guesses = engine.generate(length, count || 8, seed || 1);
      self.postMessage({ id, type: "sample", ok: true, guesses, length });
    } else if (type === "warm") {
      self.postMessage({ id, type: "warm", ok: true });
    }
  } catch (error) {
    self.postMessage({ id, type: "error", ok: false, error: String((error && error.message) || error) });
  }
};
