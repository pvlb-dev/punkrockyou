/* UI glue. The password goes straight into the worker and nowhere else. */

const form = document.getElementById("check");
const input = document.getElementById("password");
const button = document.getElementById("go");
const result = document.getElementById("result");
const status = document.getElementById("status");
const guessesEl = document.getElementById("guesses");
const guessButton = document.getElementById("generate");
const guessLength = document.getElementById("guess-length");

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
let nextId = 1;
const pending = new Map();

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
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)} thousand`;
  return String(n);
}

function humanTime(seconds) {
  if (!Number.isFinite(seconds)) return "beyond the model's horizon";
  if (seconds < 1) return "under a second";
  if (seconds < 90) return `${Math.round(seconds)} seconds`;
  if (seconds < 5400) return `${(seconds / 60).toFixed(0)} minutes`;
  if (seconds < 172800) return `${(seconds / 3600).toFixed(1)} hours`;
  if (seconds < 3.15e7) return `${(seconds / 86400).toFixed(0)} days`;
  return `${(seconds / 3.15e7).toFixed(1)} years`;
}

function verdict(rank) {
  if (rank === null) return ["survives", "not in the model's shipped top guesses"];
  if (rank <= 100) return ["very weak", "It is among the model's first 100 guesses."];
  if (rank <= 1000) return ["weak", "It is inside the model's first 1,000 guesses."];
  return ["common", `It is guess number ${rank}.`];
}

function valid(password) {
  if (password.length < 4 || password.length > 32) {
    return "The model is trained on 4 to 32 printable ASCII characters.";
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
    result.innerHTML = `<p>${problem}</p>`;
    return;
  }
  button.disabled = true;
  result.className = "result busy";
  result.innerHTML = `<p>Scoring ${password.length} characters against the model...</p>`;
  try {
    const data = await call({ type: "check", password });
    const [word, detail] = verdict(data.found ? data.rank : null);
    const rate = 1e9;
    const online = 1e4;
    const capacity = data.capacity;
    const foundLine = data.found
      ? `Your password is <strong>guess #${data.rank}</strong> of the model's top ${humanCount(capacity)} guesses for length ${data.passwordLength}.`
      : `Your password is <strong>not in the model's top ${humanCount(capacity)} guesses</strong> for length ${data.passwordLength}.`;
    result.className = "result " + (data.found ? "weak" : "strong");
    result.innerHTML = `
      <p class="headline">${word}</p>
      <p>${foundLine}</p>
      <p class="detail">${detail} Model surprise: <strong>${data.bitsPerChar.toFixed(2)} bits/char</strong>.</p>
      <div class="times">
        <div><span>offline, 10^9 guesses/s</span><strong>${
          data.found ? humanTime(data.rank / rate) : humanTime(capacity / rate) + "+"
        }</strong></div>
        <div><span>throttled online, 10^4 guesses/s</span><strong>${
          data.found ? humanTime(data.rank / online) : humanTime(capacity / online) + "+"
        }</strong></div>
      </div>
      <p class="privacy">This comparison ran inside your browser. The password was not sent anywhere.</p>`;
  } catch (error) {
    result.className = "result error";
    result.innerHTML = `<p>${error.message}</p>`;
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  runCheck();
});

guessButton.addEventListener("click", async () => {
  const length = Number(guessLength.value) || 8;
  guessesEl.textContent = "sampling...";
  try {
    const data = await call({ type: "guesses", length, count: 10, seed: Date.now() & 0xffff });
    guessesEl.textContent = data.guesses.join("  ");
  } catch (error) {
    guessesEl.textContent = error.message;
  }
});

status.textContent = "loading the model blob...";
