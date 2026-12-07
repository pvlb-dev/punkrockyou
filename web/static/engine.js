/* Pure-JS inference for the punkrockyou q4 RAT blob.
 *
 * Layout mirrors the PyTorch model exactly:
 *   - complex values are interleaved [re, im, re, im, ...]
 *   - a level-1 HyperLinear is a complex matrix [out, in] applied to x + bias
 *   - the fast-weight state is per block and per head, [head][hs][hs] complex
 *   - norms scale amplitudes and leave phases untouched
 *
 * No dependencies, no build step.
 */

function readHeader(buffer) {
  const view = new DataView(buffer);
  const magic = String.fromCharCode(...new Uint8Array(buffer, 0, 4));
  if (magic !== "PRKY") throw new Error("not a punkrockyou blob");
  const version = view.getUint32(4, true);
  if (version !== 1) throw new Error(`unsupported blob version ${version}`);
  const headerLen = view.getUint32(8, true);
  const json = new TextDecoder().decode(new Uint8Array(buffer, 12, headerLen));
  return { header: JSON.parse(json), payloadStart: 12 + headerLen };
}

export class RatEngine {
  constructor(buffer) {
    const { header, payloadStart } = readHeader(buffer);
    if (header.format !== "prky-1") throw new Error(`bad format ${header.format}`);
    this.buffer = buffer;
    this.payloadStart = payloadStart;
    this.config = header.config;
    this.vocab = header.vocab;
    this.d = this.config.n_embd;
    this.nh = this.config.n_head;
    this.layers = this.config.n_layer;
    this.hs = this.d / this.nh;
    this.V = this.config.vocab_size;
    this.chars = this.vocab.chars;
    this.charToId = new Map();
    for (let i = 0; i < this.chars.length; i++) this.charToId.set(this.chars[i], i + this.vocab.first_char_id);
    this.lenToken = new Map();
    for (const t of this.vocab.len_tokens) this.lenToken.set(t.length, t.id);
    this.rankScale = Math.pow(2 * this.hs, -0.5);

    this.tensors = {};
    for (const rec of header.tensors) this.tensors[rec.name] = this._loadTensor(rec);
    this.candidates = header.candidates;
    this.candIndex = new Map();
    for (const rec of header.candidates.lengths) this.candIndex.set(rec.L, rec);
    this.decoder = new TextDecoder("ascii");
  }

  static fromArrayBuffer(buffer) {
    return new RatEngine(buffer);
  }

  _loadTensor(rec) {
    const base = this.payloadStart + rec.offset;
    if (rec.dtype === "f32") {
      return new Float32Array(this.buffer, base, rec.nbytes / 4);
    }
    if (rec.dtype !== "q4") throw new Error(`unknown tensor dtype ${rec.dtype}`);
    const rows = rec.shape[0];
    const cols = rec.shape[1];
    const groups = Math.ceil(cols / rec.group);
    const packed = new Uint8Array(this.buffer, base, rec.nbytes);
    const scales = new Float32Array(this.buffer, this.payloadStart + rec.scales_offset, rec.scales_nbytes / 4);
    const out = new Float32Array(rows * cols);
    let p = 0;
    for (let r = 0; r < rows; r++) {
      const rowBase = r * cols;
      for (let g = 0; g < groups; g++) {
        const s = scales[r * groups + g];
        const start = g * rec.group;
        for (let k = 0; k < rec.group; k += 2) {
          const byte = packed[p++];
          const lo = byte & 0x0f;
          const hi = (byte >> 4) & 0x0f;
          const v0 = (lo > 7 ? lo - 16 : lo) * s;
          const v1 = (hi > 7 ? hi - 16 : hi) * s;
          if (start + k < cols) out[rowBase + start + k] = v0;
          if (start + k + 1 < cols) out[rowBase + start + k + 1] = v1;
        }
      }
    }
    return out;
  }

  linear(weight, bias, x, outN, inN) {
    const y = new Float32Array(outN * 2);
    for (let i = 0; i < outN; i++) {
      let re = 0;
      let im = 0;
      const row = i * inN * 2;
      for (let j = 0; j < inN; j++) {
        const wr = weight[row + 2 * j];
        const wi = weight[row + 2 * j + 1];
        const xr = x[2 * j];
        const xi = x[2 * j + 1];
        re += wr * xr - wi * xi;
        im += wr * xi + wi * xr;
      }
      y[2 * i] = re + (bias ? bias[2 * i] : 0);
      y[2 * i + 1] = im + (bias ? bias[2 * i + 1] : 0);
    }
    return y;
  }

  rmsnorm(x, weight, d) {
    let ms = 0;
    for (let i = 0; i < d; i++) {
      const re = x[2 * i];
      const im = x[2 * i + 1];
      ms += re * re + im * im;
    }
    ms /= d;
    const scale = 1 / Math.sqrt(ms + 1e-6);
    const y = new Float32Array(2 * d);
    for (let i = 0; i < d; i++) {
      y[2 * i] = x[2 * i] * scale * weight[i];
      y[2 * i + 1] = x[2 * i + 1] * scale * weight[i];
    }
    return y;
  }

  initStates() {
    const states = [];
    const size = this.nh * this.hs * this.hs * 2;
    for (let l = 0; l < this.layers; l++) states.push(new Float32Array(size));
    return states;
  }

  step(token, states) {
    const d = this.d;
    const nh = this.nh;
    const hs = this.hs;
    let x = this.tensors.embed.slice(token * 2 * d, (token + 1) * 2 * d);

    for (let l = 0; l < this.layers; l++) {
      const p = `b${l}.`;
      const q = this.linear(this.tensors[p + "q.w"], this.tensors[p + "q.b"], x, d, d);
      const k = this.linear(this.tensors[p + "k.w"], this.tensors[p + "k.b"], x, d, d);
      const v = this.linear(this.tensors[p + "v.w"], this.tensors[p + "v.b"], x, d, d);

      const state = states[l];
      const gamma = this.tensors[p + "gamma"];
      const attn = new Float32Array(2 * d);
      for (let h = 0; h < nh; h++) {
        const head = h * hs * hs * 2;
        for (let a = 0; a < hs; a++) {
          const vr = v[(h * hs + a) * 2];
          const vi = v[(h * hs + a) * 2 + 1];
          for (let c = 0; c < hs; c++) {
            const idx = head + (a * hs + c) * 2;
            const gr = gamma[idx];
            const gi = gamma[idx + 1];
            const kr = k[(h * hs + c) * 2];
            const ki = k[(h * hs + c) * 2 + 1];
            const kvr = vr * kr + vi * ki;
            const kvi = vi * kr - vr * ki;
            const sr = state[idx];
            const si = state[idx + 1];
            state[idx] = sr * gr - si * gi + kvr;
            state[idx + 1] = sr * gi + si * gr + kvi;
          }
        }
        for (let a = 0; a < hs; a++) {
          let re = 0;
          let im = 0;
          for (let c = 0; c < hs; c++) {
            const idx = head + (a * hs + c) * 2;
            // q_exp broadcasts over the value dimension, so the query index is c.
            const qr = q[(h * hs + c) * 2];
            const qi = q[(h * hs + c) * 2 + 1];
            const sr = state[idx];
            const si = state[idx + 1];
            re += sr * qr - si * qi;
            im += sr * qi + si * qr;
          }
          attn[(h * hs + a) * 2] = re * this.rankScale;
          attn[(h * hs + a) * 2 + 1] = im * this.rankScale;
        }
      }

      const projected = this.linear(this.tensors[p + "o.w"], this.tensors[p + "o.b"], attn, d, d);
      const n1 = this.rmsnorm(projected, this.tensors[p + "ln1"], d);
      const res1 = new Float32Array(2 * d);
      for (let i = 0; i < 2 * d; i++) res1[i] = x[i] + n1[i];

      const h1 = this.linear(this.tensors[p + "w1.w"], this.tensors[p + "w1.b"], res1, d, d);
      const h2 = this.linear(this.tensors[p + "w2.w"], this.tensors[p + "w2.b"], res1, d, d);
      const interfered = new Float32Array(2 * d);
      for (let i = 0; i < d; i++) {
        const ar = h1[2 * i];
        const ai = h1[2 * i + 1];
        const br = h2[2 * i];
        const bi = h2[2 * i + 1];
        interfered[2 * i] = ar * br - ai * bi;
        interfered[2 * i + 1] = ar * bi + ai * br;
      }
      const sail = this.linear(this.tensors[p + "w3.w"], this.tensors[p + "w3.b"], interfered, d, d);
      const n2 = this.rmsnorm(sail, this.tensors[p + "ln2"], d);
      const res2 = new Float32Array(2 * d);
      for (let i = 0; i < 2 * d; i++) res2[i] = res1[i] + n2[i];
      x = res2;
    }

    const finalX = this.rmsnorm(x, this.tensors.ln_f, d);
    const head = this.tensors.lm_head;
    const logits = new Float32Array(this.V);
    for (let i = 0; i < this.V; i++) {
      let s = 0;
      const row = i * 2 * d;
      for (let j = 0; j < 2 * d; j++) s += head[row + j] * finalX[j];
      logits[i] = s;
    }
    return logits;
  }

  encode(password) {
    if (typeof password !== "string" || password.length < 4 || password.length > 32) {
      throw new Error("length must be between 4 and 32 characters");
    }
    const lenId = this.lenToken.get(password.length);
    const ids = [lenId];
    for (const ch of password) {
      const id = this.charToId.get(ch);
      if (id === undefined) throw new Error(`unsupported character ${JSON.stringify(ch)}`);
      ids.push(id);
    }
    return ids;
  }

  static logSoftmax(logits) {
    let max = -Infinity;
    for (const v of logits) if (v > max) max = v;
    let sum = 0;
    for (const v of logits) sum += Math.exp(v - max);
    const logZ = max + Math.log(sum);
    const out = new Float32Array(logits.length);
    for (let i = 0; i < logits.length; i++) out[i] = logits[i] - logZ;
    return out;
  }

  score(password) {
    const ids = this.encode(password);
    const states = this.initStates();
    let logits = this.step(ids[0], states);
    let nll = 0;
    const perChar = [];
    for (let i = 1; i < ids.length; i++) {
      const lp = RatEngine.logSoftmax(logits);
      const v = -lp[ids[i]];
      nll += v;
      perChar.push(v);
      logits = this.step(ids[i], states);
    }
    return {
      nll,
      bitsPerChar: nll / Math.log(2) / password.length,
      perChar,
      logits,
    };
  }

  candidateCount(length) {
    const rec = this.candIndex.get(length);
    return rec ? rec.k : 0;
  }

  candidateAt(length, index) {
    const rec = this.candIndex.get(length);
    if (!rec || index < 0 || index >= rec.k) return null;
    const base = this.payloadStart + this.candidates.offset + rec.offset + 4;
    const start = base + index * length;
    return this.decoder.decode(new Uint8Array(this.buffer, start, length));
  }

  dumbest(length, count = 12, offset = 0) {
    const rec = this.candIndex.get(length);
    const k = rec ? rec.k : 0;
    const out = [];
    for (let i = offset; i < Math.min(offset + count, k); i++) out.push(this.candidateAt(length, i));
    return out;
  }

  rank(password) {
    const rec = this.candIndex.get(password.length);
    if (!rec) return { found: false, rank: null, k: 0 };
    const base = this.payloadStart + this.candidates.offset + rec.offset + 4;
    const bytes = new Uint8Array(this.buffer, base, rec.k * password.length);
    const target = password.split("").map((c) => c.charCodeAt(0));
    for (let i = 0; i < rec.k; i++) {
      let match = true;
      const off = i * password.length;
      for (let j = 0; j < password.length; j++) {
        if (bytes[off + j] !== target[j]) {
          match = false;
          break;
        }
      }
      if (match) return { found: true, rank: i + 1, k: rec.k };
    }
    return { found: false, rank: null, k: rec.k };
  }

  generate(length, count = 8, seed = 1) {
    if (!this.lenToken.has(length)) throw new Error("unsupported length");
    const rand = mulberry32(seed);
    const first = this.vocab.first_char_id;
    const last = first + this.chars.length;
    const guesses = [];
    for (let n = 0; n < count; n++) {
      const states = this.initStates();
      let logits = this.step(this.lenToken.get(length), states);
      const chars = [];
      for (let pos = 0; pos < length; pos++) {
        const lp = RatEngine.logSoftmax(logits);
        for (let i = 0; i < lp.length; i++) if (i < first || i >= last) lp[i] = -Infinity;
        const id = sample(lp, rand);
        chars.push(this.chars[id - first]);
        logits = this.step(id, states);
      }
      guesses.push(chars.join(""));
    }
    return guesses;
  }
}

function mulberry32(a) {
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function sample(logProbs, rand) {
  let sum = 0;
  for (const v of logProbs) sum += Math.exp(v);
  let r = rand() * sum;
  for (let i = 0; i < logProbs.length; i++) {
    r -= Math.exp(logProbs[i]);
    if (r <= 0) return i;
  }
  return logProbs.length - 1;
}
