# Work log - punkrockyou

Chronological. Commands, decisions and dead ends. The writeup and the blog post
are reconstructed from this file, so it records what actually happened, not the
tidied version.

## 2026-12-06

### Reading the kickoff

- `ml-lab/punkrockyou#1` read in full: 6 scope items, 3 deliverables, a dataset
  release, and a boundary that the website is a different project.
- The repo was still the seed: placeholder `AGENTS.md`, tracked `AGENTS.d/`,
  template README, `ci.yml` whose only step is `exit 1`.
- Found the pieces: `ml-lab/tardits` (RAT, v0.3.0 on PyPI), `ml-lab/wink` (the
  5 MB browser-toy precedent), `agentic/tardits` (private notes).
- Confirmed "the ThinkCentre" is `srvbtw`, this box: the ops migration note says
  `the ThinkCentre M900 Tiny (srvbtw, Arch)`. CPU only, 4 cores, no GPU. No
  rented compute, so training happens here.
- No exporter and no length conditioning in `tardits`. `ttrain` slices random
  flat text windows, which would throw away a per-password length prefix.
- Measured a pure-JS RAT step (single thread): 3,486 steps/s at d=48/L4,
  985 steps/s at d=64/L6. Scoring one password is milliseconds; a live top-10k
  search would be 10 to 30 seconds and hundreds of MB of frontier state.

### Setup

- Branch `feat/password-rat`.
- Filled the `AGENTS.md` table (project, purpose, repo, origin, knowledge repo,
  package `none`).
- Created private `agentic/punkrockyou` with `README.md`, `GIT.md`,
  `workflow.md`, `architecture.md`, `gotchas.md`, `input/`. The `fortea`
  bootstrap has no org argument, so this needed `POST /api/v1/orgs/agentic/repos`
  (filed `dsh-plugins/dsh-fortea#92`).
- `git rm -r --cached AGENTS.d`, `.gitignore` takes over. Cloned the knowledge
  repo into `AGENTS.d/`.
- Labels: house bootstrap plus `area/data|train|export|web|eval|docs`.
- Milestone #33 "Can a 260k RAT on one CPU outguess a frequency list?", kickoff
  #1 attached to it, sub-issues #2 to #8.

### Data

- Pinned `danielmiessler/SecLists` at `c2920da8a685ea1a0c88ddbe0898a650b006ba5d`:
  `rockyou.txt.tar.gz` (53,291,283 bytes, 14,344,391 lines) and
  `Pwdb_top-1000000.txt` (external check only, not trained on).
- Filter: printable ASCII 33-126, length 4-32, drop `:` dump separators,
  e-mail-shaped lines, IPv4 lines and 32/40/64 hex digests. Dedupe and count
  with on-disk `sort`/`uniq`; the 14M-line list never fits in the Python heap.
- First filter version dropped every line containing `@`, which threw away
  real passwords like `P@ssw0rd`. Changed to an e-mail-shaped regex.
- First build died with exit 141: `sort | head` under `pipefail` returns SIGPIPE.
  Fixed by sorting to a file first, then `head | cut`.
- Split rule: `sha256(password)[:8] mod 100`, train 0-89, val 90-94, test 95-99.
  Val/test are taken before the 1M train cap, so the held-out set is not biased
  to rare passwords. Train keeps counts (capped at 100 for sampling) so the
  model learns leaked-corpus frequency, not just shape.

### Correction: the source needs frequencies

- The first build used `rockyou.txt`, which is a *unique* list: 14,344,391
  lines, 14,222,035 unique, no duplicates. Every count was 1, so the "top 1M"
  was effectively a hash sample and `123456` was not even in it.
- Switched to `rockyou-withcount.txt.tar.gz` (SHA256 `f006343c...`) from the
  same SecLists commit. `stream_filter` now parses `count password`, and the
  split/train ordering uses the counts. Top of the train list is now
  `123456` (290,729), `12345` (79,076), `123456789` (76,789).
- The split hashes did not change for val/test (`sha256(password)` only), so
  the old held-out sets are still valid; only train changed.

### Training

- First smoke run padded every batch to `block_size=40`: 0.76 s/step, a
  20k-step run would have taken 4.2 hours.
- Grouped training batches by length and padded to the batch's own length:
  0.157 s/step, 4.8x faster, same sampling distribution (length chosen in
  proportion to its total weight, then documents by count inside the length).
- Screened 96x4 and 64x5 against 64x4 before the full run.

### Browser

- The JS engine first disagreed with PyTorch by up to 2 nats per password.
  The readout used `q[value_index]` where the broadcast needs
  `q[key_index]`; after the fix the NLL matches to 5e-6 on every golden case.
- Headless Chromium aborts in this sandbox unless `HOME` is redirected to a
  writable directory and `--user-data-dir` is explicit. The crashpad handler
  is the part that fails.
- The worker now loads the blob eagerly on startup; waiting for the first
  message meant the page sat on "loading the model blob" until a submit.
- Screenshot of the page (random weights, no candidates yet) is fine; the
  blob's real candidates and params come from the trained checkpoint.

### Evaluation set correction

- First recovery smoke (screen checkpoint, K=200) returned 0% for the model
  *and* for the frequency baseline. The test set was a hash-uniform sample of
  10k unique passwords out of 14.2M, so almost every item was a count-1 string.
  That measures "uniform over types", not how people actually pick passwords.
- Fixed the sample: val/test are still carved by hash *before* the train cap,
  but the 10k are now drawn from the bucket weighted by source frequency. A
  ranker is then judged on the occurrence distribution it is supposed to model.
  Dataset card updated; this is a methodology fix, not a cosmetic one.
- The running training job had already loaded the old val file; its best-by-val
  selection uses that. The recovery evaluation uses the new test set.

### Evaluation design, final

- The test set stays disjoint from train by type (hash bucket 95-99), sampled
  by frequency inside the bucket. The model's number is therefore
  generalization to unseen passwords.
- The baseline is the **full-corpus** frequency list (all 14.2M types,
  including the test passwords). It is an ideal-list reference, not an
  equal-data competitor, and the report says so. A train-only baseline would
  recover 0% by construction and measure nothing.
- A 2k frequency-weighted sample of *seen* train types is ranked against the
  same beams, to show the gap between ranking what the model saw and
  generalizing to what it did not.
- At K=100 on the 2.5k screen checkpoint: seen 2.7%, unseen 0.2%, baseline
  0.5%. This is a hard test; the final number is the one that matters.

### Training progress

- 20k steps, 96x4, ~0.46 s/step under load: step 2000 at 927 s, val bpc
  4.2702 (screen at 2.5k: 4.2781). First checkpoint saved at step 1000.
- The running job loaded the pre-weighting val file at startup; the recovery
  evaluation uses the new frequency-weighted test set.

### Full run and the cap mistake

- 20k steps finished in 6,769 s (1 h 53 min), best val bpc 4.2267 at step
  19,000 on the uniform val file. The last 6k steps moved it by 0.001.
- First real export: blob 2.18 MB, q4 delta +0.0146 bpc. Node parity 7/7,
  pytest 30 passed, page 2.2 MB.
- Then the rank check: `123456` came out as guess 76 of 10,000 at length 6,
  and the held-out evaluation had the model behind the frequency baseline
  (0.2% vs 0.5% at K=100, 1.5% vs 3.6% at K=1,000). The cause was our own
  sampler cap, not the model: `min(count, 100)` gave every type with count >=
  100 the same weight, so the top of the distribution was flattened.
- Fix: warm-start from the 20k checkpoint and fine-tune with raw counts
  (`count_cap: 1e9`) at 1e-4 for 6k steps. This is honest to document: the
  first artifact was measured, the flaw was ours, and the correction is a
  separate run.

### Held-out result and the fine-tune null

- 20k model, evaluated on the q4 weights: unseen types 0.2% @100, 1.5% @1k,
  7.2% @10k (median 3,373); seen types 6.5% / 18.1% / 38.6% (median 1,181);
  full-corpus frequency baseline 0.5% / 3.6% / 15.1% (median 3,036).
  Test bits/char 3.804.
- So the model loses the held-out test to a list that already contains the
  answers, and wins on the types it saw. The gap is the finding, not a bug.
- The raw-count fine-tune was tried anyway and ran the full 6k steps (2,227 s):
  best val bpc 3.8974 at step 500, never better after that, against 3.844 for
  the base model on the same weighted val. Step 500 gave seen 40.6% at 10k,
  unseen 6.8%, bits/char 3.890. Strictly worse for the held-out metric, so the
  20k model ships and the fine-tune is reported as a null.
- q4 export: blob 2.18 MB, fp32 3.803 vs q4 3.818 on val, delta +0.0146.
  Node parity 7/7, pytest 30 passed, page 2.20 MB of 5 MB.

### 24 heads vs 8 heads

- The operator asked for a comparison run with 24 heads instead of 8 at the
  same width/depth. Screen at 2.5k steps on the same weighted val:
  8h 3.9436 (0.34 s/step), 24h 3.9350 (0.174 s/step).
- Full 20k run: 573,024 params, best val bpc 3.7911, 3,522 s (the 8h run:
  579,168, 3.8031 on the same file, 6,769 s). 24 heads wins by 0.012 bpc and
  is 1.92x faster: the state is 3x smaller per block.
- Held-out (q4, K=10k): unseen 0.3% / 1.6% / 7.2% (8h: 0.2 / 1.5 / 7.2), seen
  6.5% / 18.9% / 39.5% (8h: 6.5 / 18.1 / 38.6), test bpc 3.794 (8h: 3.804),
  beam 124 s (8h: 227 s).
- Strict but small improvement. The shipped blob stays the 8-head model until
  the operator says to swap; the config and report are committed.

### 2026-12-07 - swap to 24 heads

- Master asked to swap the shipped model to the 24-head shape. Exported
  `runs/rat-96x4-h24/best.pt`: blob 2,153,168 bytes, 573,024 params, q4 delta
  +0.0130, page 2,179,989 bytes.
- New finding `docs/findings/2026-12-07-recovery.md`: unseen 0.3% / 1.6% / 7.2%
  (median 3,265), seen 6.5% / 18.9% / 39.5% (median 1,118), test bpc 3.794,
  beam 126 s.
- Page ranks now: `123456` #14, `password` #5, `iloveyou` #4. Screenshot at
  `docs/assets/page.png`.
- Tests: pytest 30 passed, Node 7/7, page 2.18 MB, privacy guard clean.

### 2026-12-10 - public and a hero

- The repo is public on Forgejo (`private: false`). The GitHub mirror is not up
  yet (404 for the expected URL); TARDITS is the pattern when it is.
- The operator generated a hero with Gemini from the README's vector draft:
  2688x1512 source, committed as a 1600x900 / 318 KB `docs/assets/hero.jpeg`.
  The placeholder `hero.png` / `hero.svg` are retired; `docs/art-brief.md` now
  records the delivered hero and keeps the social card as the poster variant.
- README hero source, alt text, credit line and the outlook (public done, mirror
  next) updated.

### 2026-12-10 - dataset public, mirror live

- The Kaggle dataset is public now: version 2, updated description with a
  short "what it is" and the link to https://git.pvlb.dev/ml-lab/punkrockyou.
  The CLI's `datasets version` does not change visibility, so the settings were
  updated through the Kaggle client's `dataset_metadata_update` (same auth,
  `isPrivate: false`). Anonymous dataset page and API now return 200.
- The GitHub push mirror is live (https://github.com/pvlb-dev/punkrockyou), so
  the README header now carries the mirror line; the dataset badge and the top
  navigation point at the public dataset again.
