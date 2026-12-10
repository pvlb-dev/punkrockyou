<div align="center">

# punkrockyou

<sup><i>or: how to train a tiny weird model on a leak and ship it as one blob</i></sup>

**a 573k-parameter RAT that learned the world's dumbest passwords, in 59 minutes, on one CPU**

[Forgejo](https://git.pvlb.dev/ml-lab/punkrockyou) · [the demo](web/) · [findings](docs/findings/) · [walkthrough](docs/writeup.md) · [dataset](https://www.kaggle.com/datasets/pavelburda/punkrockyou-filtered-passwords)

![license](https://img.shields.io/badge/license-Apache--2.0-8b5cf6?style=flat-square)
![params](https://img.shields.io/badge/params-573k-f04e6e?style=flat-square)
![blob](https://img.shields.io/badge/blob-2.15%20MB-ffd166?style=flat-square)
![page](https://img.shields.io/badge/page-2.18%20MB-57d6a0?style=flat-square)
![cpu](https://img.shields.io/badge/CPU-59%20min-22d3ee?style=flat-square)
[![dataset](https://img.shields.io/badge/dataset-Kaggle-f97316?style=flat-square)](https://www.kaggle.com/datasets/pavelburda/punkrockyou-filtered-passwords)

<sub>GitHub mirror: <a href="https://github.com/pvlb-dev/punkrockyou">pvlb-dev/punkrockyou</a></sub>

</div>

<img src="docs/assets/hero.jpeg" alt="A cyberpunk rat in a hoodie typing on a keyboard, surrounded by neon password chips and code panels, with the word PUNKROCKYOU." width="100%">

**punkrockyou** is a complete worked example of a [TARDITS](https://git.pvlb.dev/ml-lab/tardits) RAT: a
character-level complex model trained from scratch on a leaked password corpus,
exported to q4, and shipped as a single blob that runs offline in a browser tab.
It is deliberately small and deliberately weird, and it shows the whole path:
from pinned public data to a page that ranks your password against the dumbest
guesses the model knows.

> **The honest one-liner:** a plausible bad-password generator and a
> "how dumb is your password" meter. It is **not** a safety oracle. It ranks
> `kevin` at #40 and misses `k3vin` and `k3v1n` completely.

<details>
<summary><b>Why this repo exists (and what "easy" means)</b></summary>

<br>

TARDITS is the model. This repo is what happens after you type `pip install
tardits`: one import, one config, and then the actual work, which is data and
evaluation. The model constructor is six lines:

```python
from tardits.models import ModelConfig, build_model

cfg = ModelConfig(level=1, block_size=40, vocab_size=124,
                  n_head=24, n_embd=96, n_layer=4, dropout=0.1)
model = build_model("rat", cfg)   # 573,024 params
```

Everything else is small, boring glue that you can copy:

| piece | what it is | file |
|---|---|---|
| data | download, verify, filter, split, manifest | `data/build.py`, `data/filter.py` |
| batching | one password per document, length prefix, masked loss | `train/data.py` |
| training | ~100-line CPU loop on the tardits model | `train/train.py` |
| export | q4 weights + per-length beam guesses + golden fixtures | `export/export_blob.py` |
| runtime | q4 reader + complex RAT step in typed arrays | `web/static/engine.js` |

The honest split of effort: the model is an afternoon. The data pipeline, the
evaluation protocol and the browser parity are the other 90%. That is the
lesson worth copying.

</details>

<details>
<summary><b>The pipeline in six steps</b></summary>

<br>

<img src="docs/assets/architecture.svg" alt="Six steps: pinned data, length tokens, TARDITS RAT, CPU training, q4 export, browser worker." width="100%">

### 1. Data: pin it, filter it, split it by hash

Two sources in `data/sources.json`: RockYou 2009 with frequencies (through
SecLists at a pinned commit) and a compiled PWDB list used only as an external
check. Downloads are SHA256-verified; a changed source stops the build.

The filter keeps printable ASCII, length 4-32, drops dump separators,
e-mail-shaped lines, IPv4-looking lines and hex digests. 14.3M source lines,
14.2M kept, 1M train documents, 10k validation and 10k test. The split is
`sha256(password)[:8] mod 100`, so no password type leaks across splits; val and
test are sampled by frequency inside their bucket, because a uniform sample of
unique passwords is dominated by count-1 strings and makes every ranker look
useless.

*Build: `python -m data.build` writes `data/build/{train,val,test}.txt` and `dataset.json`.*

### 2. Tokens: encode the length, not just the string

The vocabulary is 94 printable characters, 29 length tokens (`<L4>`…`<L32>`)
and a PAD: **124 tokens**. One document is one password, encoded as
`[<L8>] p a s s w o r d`, and the loss is masked to the characters only.

The length token is not decoration: the meter must rank only candidates of the
same length, otherwise it over-counts every shorter guess. One model, one
prefix, 29 lengths.

### 3. Model: the one import

A level-1 (complex) RAT: softmax attention replaced by a fixed-size fast-weight
memory with a learned complex decay, `S_t = S_{t-1} * gamma + v_t * conj(k_t)`.
Decode is O(1) per token and the state does not grow, which is also what makes
the export beam cheap: one model step per candidate prefix.

This repo's shape: 4 blocks, width 96, **24 heads of 4**, 573,024 real
parameters. `gamma` stays fp32 through export; everything linear is q4.

### 4. Train: one CPU, one hour

`ttrain` trains on a flat corpus (random windows over text). That is the wrong
tool here: a window can start inside a password and lose the length prefix.
So `train/train.py` is a document-level loop, and it groups batches by length so
a batch pads to its own length instead of 40. On the 64-wide shape that grouping
alone was a 4.8x speedup.

20,000 steps, batch 128, AdamW 3e-4 with 5% warmup and cosine, dropout 0.1,
`gamma_max=1.0`, 3 CPU threads. **6,769 s for the first 8-head run; 3,522 s for
the shipped 24-head run.**

### 5. Export: q4 plus the model's own guess list

Two artifacts in one file:

- **weights**: q4, symmetric per output row, groups of 32, fp32 scales; `gamma`
  and the RMSNorm weights stay fp32. Measured cost: **+0.0130 bits/char**.
- **guesses**: a length-conditioned beam search, width K per length (10,000 for
  lengths 6-16, 2,000 for 4-5 and 17-24, 500 for 25-32), listed best first and
  shipped as ASCII with a length per block.

One `model.bin`, 2,153,168 bytes, magic `PRKY`, a JSON header and the payload.
Together with `golden.json` (PyTorch NLL fixtures) it is the whole browser
contract.

### 6. Browser: exact math, no server

`web/static/engine.js` is the same forward pass in typed arrays: interleaved
complex values, complex matvec, the fast-weight update, RMSNorm, SAIL, LM head.
It dequantises the q4 blob to float32 once at load. The JS NLL matches PyTorch
to ~1e-3 on the fixtures (float32 accumulation), and the page fetches exactly
one same-origin file.

The page is **2.18 MB** total: no build step, no framework, no analytics, no
network calls after the blob loads.

</details>

<details>
<summary><b>The number</b></summary>

<br>

10,000 held-out RockYou passwords, disjoint from training by type, sampled by
frequency. Q4 weights (what ships), beam top 10,000 per length.

| list | @100 | @1,000 | @10,000 | median rank |
|---|---:|---:|---:|---:|
| model, unseen types | 0.3% | 1.6% | 7.2% | 3,265 |
| model, seen types | 6.5% | 18.9% | 39.5% | 1,118 |
| full-corpus frequency baseline | 0.5% | 3.6% | 15.1% | 3,036 |

The model generalizes to unseen passwords but **loses to a frequency list that
already contains the answers**, and ranks the types it saw far better than
unseen ones. That is the honest result, and it is the interesting one: a 573k
char-level RAT learns the shape of common passwords, not the ordering of a leak
it was not shown.

The baseline is the ideal-list reference (it contains every test password), so
read the gap as "the model is not a substitute for a sorted leak", not as a
clean head-to-head. Full table: [`docs/findings/2026-12-07-recovery.md`](docs/findings/2026-12-07-recovery.md).

</details>

<details>
<summary><b>The browser page: "how dumb is your password?"</b></summary>

<br>

<img src="docs/assets/page.png" alt="The punkrockyou page ranking 123456 at number 14 of 10,000 and showing its top guesses." width="100%">

The page ranks a password against the model's **dumbest guesses** for its
length and shows the generator that produced them. Tiers: Hall of fame dumb
(1-10), Extremely dumb (11-100), Very dumb (101-1,000), Dumb (1,001-10,000),
or "not in the dumb list".

- The **generator** reads the shipped top-K lists directly; for length 8 the
  first twelve are `princess`, `12345678`, `babygirl`, `iloveyou`, `password`,
  `superman`, `december`, `michelle`, `chocolat`, `angel123`, `jonathan`,
  `jennifer`.
- The **meter** scores the tested string live (its own NLL, `bits/char`) and
  looks up its position in the list.
- The **privacy line** is on the page and in the static guard: one same-origin
  fetch, no storage, no analytics, the password never leaves the tab.

"Not in the dumb list" is **not** a safety verdict. See the limits below.

</details>

<details>
<summary><b>Run it</b></summary>

<br>

The page:

```bash
python -m http.server 8000 -d web
# open http://127.0.0.1:8000            (add ?demo=1 for 123456)
```

The pipeline (Python 3.13, CPU; no GPU):

```bash
uv sync --extra train
uv run python -m data.build
uv run python -m train.train -c train/config.yaml
uv run python -m train.eval --checkpoint runs/rat-96x4-h24/best.pt --k 10000
uv run python -m export.export_blob --checkpoint runs/rat-96x4-h24/best.pt
```

Tests and guards:

```bash
uv run pytest -q                 # data, manifests, blob schema, q4 round-trip
node --test web/tests/engine.test.mjs   # PyTorch parity, rank edges, generator
node scripts/check_page_size.mjs        # <= 5,000,000 bytes
node scripts/no_network_check.mjs       # one fetch, no storage, no absolute URLs
```

Training the shipped model takes about an hour on the 4-core box. The dataset
build is reproducible from the pinned sources; a changed source hash stops it.

</details>

<details>
<summary><b>What we learned about TARDITS (the useful part for the next model)</b></summary>

<br>

1. **The model is the easy part.** `build_model("rat", cfg)` is one line. The
   time went into data hygiene, a document-level loop, a fair evaluation and
   browser parity. Budget accordingly.
2. **`ttrain` is a corpus trainer.** It slices random windows out of a flat
   text file, which cannot preserve a per-document length prefix. The custom
   loop is ~100 lines; the tardits model, checkpointing and `gamma` handling are
   reused as-is.
3. **Head count is a real knob at fixed width/depth.** 24 heads of size 4
   against 8 heads of size 12, same 96×4 shape: **0.012 bits/char better,
   1.9x faster to train, 1.8x faster in the beam**, because the recurrent state
   is 3x smaller per block (`24·4²` vs `8·12²`). The 24-head run is what ships.
4. **q4 is safe for the linears, not for `gamma`.** Keeping the complex decay
   and the norms fp32 costs almost nothing and the q4 delta is +0.0130 bpc.
5. **The fixed-size state makes the export cheap.** One beam step produces all
   next-character log-probabilities, so a 10k-wide search costs about a minute
   for all 29 lengths, not one step per candidate per character.
6. **Frequency is the whole ballgame.** A sampler capped at `min(count, 100)`
   flattened the top of the leak and ranked `123456` at #76. Recognizing that
   (and measuring it) was more valuable than another 10k training steps.

</details>

<details>
<summary><b>Honest limits</b></summary>

<br>

| check | result |
|---|---|
| `123456` | #14 of 10,000 at length 6 (2.12 bits/char) |
| `password` | #5 of 10,000 at length 8 |
| `kevin` | #40 of 2,000 at length 5 |
| `k3vin` | not in the top 2,000, and **not safe** |
| `Kevin123` | not in the top 10,000 |

- **No mangling.** Leetspeak and suffix rules are what a real attacker adds;
  this model has none.
- **One leak, char level, 573k parameters.** It reproduces the shape of common
  passwords, not current behaviour.
- **The rank is not a strength score.** "Not in the dumb list" means this model
  does not list the string, nothing stronger. The page says so.
- **The baseline wins the held-out test.** 7.2% versus 15.1% at 10k guesses.
  The demo is a demo; the finding is the finding.
- **The time line is illustrative.** A fixed guess rate is a scale, not a
  prediction.

</details>

<details>
<summary><b>Repo map</b></summary>

<br>

| path | what |
|---|---|
| `data/` | pinned sources, filter, split, manifest (`python -m data.build`) |
| `train/` | model config, document trainer, held-out evaluation |
| `export/` | q4 quantiser, beam search, blob writer |
| `web/` | the page, the blob, the JS engine and its tests |
| `docs/` | log, walkthrough, dataset card, findings, art brief |
| `dataset/` | release builder and metadata |
| `scripts/` | page-size and privacy guards |
| `reports/` | blob manifest (sizes, hashes, q4 delta) |
| `AGENTS.md` | the agent contract for this repo |

Start with [`docs/writeup.md`](docs/writeup.md) for the long story, or
[`docs/log.md`](docs/log.md) for the unfiltered one (including the dead ends:
the sampling cap, the readout bug, the fine-tune null).

</details>

<details>
<summary><b>Dataset, licence and provenance</b></summary>

<br>

- **Code:** Apache-2.0.
- **Weights:** trained on filtered RockYou 2009 as packaged by
  [SecLists](https://github.com/danielmiessler/SecLists) at commit
  `c2920da8…`. No new licence is asserted over the leaked passwords; the
  weights are a model of public breach data, for defensive research.
- **Dataset:** the filtered train/val/test is a public Kaggle release,
  [pavelburda/punkrockyou-filtered-passwords](https://www.kaggle.com/datasets/pavelburda/punkrockyou-filtered-passwords)
  (1M / 10k / 10k rows, password column only, source and filter card included;
  the dataset description links back to this project).
- **Siblings:** [TARDITS](https://git.pvlb.dev/ml-lab/tardits) (the RAT) and
  [WINK](https://git.pvlb.dev/ml-lab/wink) (the browser-demo precedent).

</details>

<details>
<summary><b>Make a video from this README</b></summary>

<br>

A 50-second storyboard that a text-to-video model can follow; each beat has one
visual and one line.

1. **Hook.** `docs/assets/hero.jpeg`. "This is 573,000 parameters, trained on one
   CPU for 59 minutes."
2. **The leak.** The dumb-list chips: `princess`, `12345678`, `babygirl`,
   `iloveyou`. "It learned the passwords people actually use, which is the
   problem."
3. **The pipeline.** `docs/assets/architecture.svg`, pan across the six boxes.
   "One import from tardits; the rest is data, training and a q4 export."
4. **The blob.** "2.15 megabytes. Weights and its own ranked guesses, in one
   file."
5. **The demo.** `docs/assets/page.png`. "Type 123456. Fourteenth dumbest
   length-6 password in the model's top 10,000."
6. **The limit.** Split screen `kevin` #40 vs `k3vin` not found. "This is a
   plausible generator and a bad safety checker. Not in the list is not safe."
7. **Close.** `docs/assets/social-card.png`. "punkrockyou. The repo is the
   walkthrough."

Keep the tone dry; the joke is the model, not the viewer.

</details>

## Outlook

- **Public on Forgejo and GitHub.** Both are live; translations are the next
  presentation step (English-only for now).
- A **mangling baseline** (leet, digit suffixes, keyboard walks) to make the
  meter a fairer toy, and maybe a hybrid ranker: model probability plus
  frequency, which is what a real guesser does.
- A **second corpus** for a cross-leak generalization number.
- The **video** above, once the README is the storyboard.

## Credits

Built by Deeps on `srvbtw` as a demo for [TARDITS](https://git.pvlb.dev/ml-lab/tardits).
Thanks to the TARDITS RAT, the WINK browser precedent, SecLists, and the
RockYou corpus that makes the whole thing possible and slightly uncomfortable.

Hero art generated with Gemini by the operator (2026-12-10), prompted from an
earlier SVG draft in this repo.

<p align="center"><sub>Code Apache-2.0. The passwords are public breach data; this is a defensive toy.</sub></p>
