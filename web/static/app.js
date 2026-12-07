/* UI glue for the dumb-password meter. The password goes into the worker and
 * nowhere else: no URL, no storage, no DOM attribute. */

const form = document.getElementById("check");
const input = document.getElementById("password");
const button = document.getElementById("go");
const result = document.getElementById("result");
const status = document.getElementById("status");
const dumbList = document.getElementById("dumb-list");
const dumbCaption = document.getElementById("dumb-caption");
const dumbLength = document.getElementById("dumb-length");
const dumbGo = document.getElementById("dumb-go");
const dumbMore = document.getElementById("dumb-more");

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
let nextId = 1;
const pending = new Map();
let dumbOffset = 0;
let dumbCapacity = 0;
let dumbCurrent = [];

function call(message) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ ...message, id });
  });
}

worker.onmessage = (event) => {
  const data = event.data || {};
  if (data.type === "fatal") {
    status.textContent = `could not load the model: ${data.error}`;
    status.classList.add("error");
    return;
  }
  if (data.type === "ready") {
    const mb = (data.bytes / 1e6).toFixed(2);
    status.textContent = `model loaded: ${mb} MB, ${(data.params / 1000).toFixed(0)}k parameters, lengths 4 to 32`;
    status.classList.add("ready");
    loadDumb(8, 0);
    if (new URLSearchParams(location.search).has("demo")) {
      input.value = "123456";
      form.requestSubmit();
    }
    return;
  }
  const entry = pending.get(data.id);
  if (!entry) return;
  pending.delete(data.id);
  if (data.ok) entry.resolve(data);
  else entry.reject(new Error(data.error || "unknown error"));
};

worker.onerror = (event) => {
  status.textContent = `worker failed: ${event.message || "unknown"}`;
};

function humanCount(n) {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} billion`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)} million`;
  return Number(n).toLocaleString("en-US");
}

function humanTime(seconds) {
  if (!Number.isFinite(seconds)) return "longer than this model can say";
  if (seconds < 1) return "under a second";
  if (seconds < 90) return `${Math.round(seconds)} seconds`;
  if (seconds < 5400) return `${(seconds / 60).toFixed(0)} minutes`;
  if (seconds < 172800) return `${(seconds / 3600).toFixed(1)} hours`;
  if (seconds < 3.15e7) return `${(seconds / 86400).toFixed(0)} days`;
  return `${(seconds / 3.15e7).toFixed(1)} years`;
}

function ordinal(n) {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

function verdict(rank) {
  if (rank === null) return ["Not in the dumb list", "bad"];
  if (rank <= 10) return ["Hall of fame dumb", "worst"];
  if (rank <= 100) return ["Extremely dumb", "worst"];
  if (rank <= 1000) return ["Very dumb", "weak"];
  return ["Dumb", "weak"];
}

function valid(password) {
  if (password.length < 4 || password.length > 32) {
    return "The model covers 4 to 32 printable ASCII characters.";
  }
  for (const ch of password) {
    const code = ch.codePointAt(0);
    if (code < 33 || code > 126) return "Only printable ASCII (no spaces) is supported.";
  }
  return null;
}

async function runCheck() {
  const password = input.value;
  const problem = valid(password);
  if (problem) {
    result.className = "result error";
    result.textContent = problem;
    return;
  }
  button.disabled = true;
  result.className = "result busy";
  result.textContent = `Ranking ${password.length} characters against the dumb list...`;
  try {
    const data = await call({ type: "check", password });
    const [word, tone] = verdict(data.found ? data.rank : null);
    const capacity = humanCount(data.capacity);
    const foundLine = data.found
      ? `Your password is the <strong>${ordinal(data.rank)} dumbest</strong> length-${data.passwordLength} password the model knows, out of its top ${capacity}.`
      : `Your password is <strong>not in the top ${capacity}</strong> dumbest length-${data.passwordLength} passwords this model knows.`;
    const timeLine = data.found
      ? `A script walking the list at 10^9 guesses/s reaches it in ${humanTime(data.rank / 1e9)}.`
      : "The list stops there; that is not the same as safe. A real attacker also mangles names and appends digits.";
    result.className = `result ${tone}`;
    result.innerHTML = `
      <p class="headline">${word}</p>
      <p>${foundLine}</p>
      <p class="detail">Model surprise: <strong>${data.bitsPerChar.toFixed(2)} bits/char</strong>. ${timeLine}</p>
      <p class="privacy">This comparison ran inside your browser. The password was not sent anywhere.</p>`;
  } catch (error) {
    result.className = "result error";
    result.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function renderDumb(data) {
  dumbCurrent = data.guesses;
  dumbCapacity = data.capacity;
  dumbOffset = data.offset;
  dumbList.replaceChildren();
  data.guesses.forEach((guess, i) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    const pos = document.createElement("b");
    pos.textContent = `${data.offset + i + 1}.`;
    chip.append(pos, document.createTextNode(` ${guess}`));
    dumbList.append(chip);
  });
  const end = Math.min(data.offset + data.guesses.length, data.capacity);
  dumbCaption.textContent =
    `length ${data.length}: ${data.offset + 1} to ${end} of ${humanCount(data.capacity)} dumbest guesses`;
  dumbMore.hidden = data.capacity <= data.guesses.length;
}

async function loadDumb(length, offset) {
  dumbCaption.textContent = "asking the model...";
  try {
    const data = await call({ type: "dumb", length, offset, count: 12 });
    renderDumb(data);
  } catch (error) {
    dumbCaption.textContent = error.message;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  runCheck();
});

dumbGo.addEventListener("click", () => {
  loadDumb(Number(dumbLength.value) || 8, 0);
});

dumbMore.addEventListener("click", () => {
  const next = dumbOffset + 12;
  loadDumb(Number(dumbLength.value) || 8, next >= dumbCapacity ? 0 : next);
});

status.textContent = "loading the model blob...";
