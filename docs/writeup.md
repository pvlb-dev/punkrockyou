# Build a password guesser in a browser tab with TARDITS

![punkrockyou, the dumb-password meter](assets/page.png)

![The six-step pipeline](assets/architecture.svg)

This is the long version of what the repository does: how a 573k-parameter
RAT (Recurrent Attention Transformer) from [TARDITS](https://git.pvlb.dev/ml-lab/tardits)
was trained from scratch on a leaked password corpus with one CPU, exported to
q4, and shipped as a single blob that ranks passwords offline in the browser.

It is also the walkthrough the kickoff asked for: the same steps, in order,
from an empty repo to `web/static/model.bin`. The work log with the dead ends
is [`log.md`](log.md).

## 1. What TARDITS gives you

`pip install tardits` (v0.3.0) gives the model, not the task:

```python
from tardits.models import ModelConfig, build_model

cfg = ModelConfig(level=1, block_size=40, vocab_size=124,
                  n_head=8, n_embd=64, n_layer=4, dropout=0.1)
model = build_model("rat", cfg)
```

RAT replaces softmax attention with a complex fast-weight memory:

```text
S_t   = S_{t-1} * gamma + v_t * conj(k_t)      # fixed-size state
out_t = (S_t * q_t) * scale                    # O(1) decode
```

`gamma` is a learned complex decay: its magnitude is the memory horizon and its
phase rotates associations. For a password of ten characters that is more than
enough context, and the fixed state is what makes per-prefix beam search cheap
at export time.

## 2. Why a custom training loop

`ttrain` is a corpus trainer: it slices random windows out of one flat text
file. That is wrong for this task, because each password is a document with a
length prefix in front. A random window can start in the middle of a password
and lose the prefix, so the model would never learn that the prefix means
anything.

The loop in `train/train.py` builds batches from documents instead:

```text
[<L8>] p a s s w o r d <pad> <pad> ...   input
       p a s s w o r d  -100  -100 ...   targets (masked)
```

Only the password characters contribute to the loss. Batches are grouped by
length, so a batch pads to its own length instead of the maximum. On the 64x4 shape
that was a 4.8x speedup: 0.76 s/step down to 0.157 s/step.

The model still comes from `tardits`; `model.save_checkpoint` writes the
`{model_state_dict, config}` dict the exporter reads back.

## 3. Data

Two pinned sources in `data/sources.json`:

- `rockyou-withcount.txt.tar.gz` from SecLists at commit
  `c2920da8...`: the RockYou 2009 leak with frequencies. That file is a unique
  frequency list, which is what the first version of this pipeline got wrong:
  the plain `rockyou.txt` has no counts, so every sampled password weighed the
  same and the model could not learn that `123456` is the first guess.
- `Pwdb_top-1000000.txt`: an external check only, never trained on.

Filter (`data/filter.py`): printable ASCII 33 to 126, length 4 to 32, drop
colon separators, e-mail-shaped lines, IPv4 addresses and hex digest dumps.
14.3M source lines, 14.2M kept, 122k dropped.

Split: `sha256(password)[:8] mod 100`, train 0-89, val 90-94, test 95-99.
Val and test are carved before the train cap, so the held-out set is not
biased toward rare passwords. Train keeps the 1M most frequent unique
passwords, sampled with weight `min(count, 100)`.

## 4. The model

Level 1 (complex), 573,024 real parameters: 4 blocks, width 96, 24 heads of
size 4, dropout 0.1, block 40. The vocabulary is 94 printable characters, 29
length tokens (`<L4>` to `<L32>`) and a PAD. `gamma` is projected onto the unit
ball after every step (`gamma_max=1.0`), otherwise the recurrence can become a
gain.

The screen compared 4L/d96 against 5L/d64 at 2,500 steps: 4.2781 vs 4.2974 val
bpc. The larger shape costs 1.75x per step and was worth it for the headline
run. A second screen then held width and depth fixed and changed 8 heads of 12
to 24 heads of 4: 3.9350 against 3.9436 on the weighted val at 2.5k, at 0.174
against 0.34 s/step. The full 20k head-to-head ended 3.7882 against 3.8031 bpc,
in 3,522 s against 6,769 s, so 24 heads is what ships. The state is three
times smaller per block, which is where the speed comes from.

Trained on `srvbtw` (the ThinkCentre M900), CPU only, 3 threads, AdamW at
3e-4 with 5% warmup and a cosine decay. No rented compute.

## 5. Export: one blob

`export/export_blob.py` produces the only file the page fetches:

- q4 linear weights: symmetric, per-output-row, groups of 32, one fp32 scale
  per group, two 4-bit codes per byte.
- `gamma` and the RMSNorm weights stay fp32; they are tiny and the recurrence
  depends on their precision.
- the top guesses per length from a length-conditioned beam search, stored as
  ASCII with a length per block.
- golden NLL fixtures computed from the dequantised PyTorch model, so the
  browser engine is tested against the real thing.

The q4/gamma split is not a guess: TARDITS and llama.cpp measurements both
show that quantising the decay is what breaks RAT at q4.

## 6. The browser engine

`web/static/engine.js` is the same math, in typed arrays:

- complex values interleaved `[re, im]`,
- a level-1 linear is a complex matrix times a vector plus a complex bias,
- the fast-weight state is per block, per head, `head_size` squared,
- RMSNorm scales amplitudes and leaves phases alone,
- SAIL is `w3(w1(x) * w2(x))` with a complex elementwise product.

It is not "close enough": the first version had the query index wrong in the
readout (it used the value index instead of the key index), and the golden test
caught a 2 nat difference. After the fix the JS NLL matches PyTorch to 5e-6 on
every fixture.

## 7. Ranking

For each length the exporter runs a beam search with width K, starting from the
length token. One beam step produces all next-character log-probabilities, so
the search costs one model step per candidate, not one per character. The page
then reads the tested password's position in that list.

K is 10,000 for lengths 6 to 16, 2,000 for 4 to 5 and 17 to 24, and 500 for 25
to 32, which keeps the blob at 2.15 MB. The page still runs the model:
it computes the password's exact NLL and can sample new guesses live.

A password that scores above the last shipped candidate but is absent from the
list is reported as not found, never given a fabricated rank.

## 8. Results

Trained on 1M frequency-ordered documents, 20k steps, 59 min on the CPU.
Best val bits/char 3.788 on the frequency-weighted validation (fp32); 3.794
on the held-out test (q4 weights, what the page ships).

On 10,000 held-out RockYou passwords, disjoint from training by type and
sampled by frequency, with a beam of 10,000 per length:

| list | @100 | @1,000 | @10,000 | median rank |
|---|---:|---:|---:|---:|
| model, unseen types | 0.3% | 1.6% | 7.2% | 3,265 |
| model, seen types (same beams) | 6.5% | 18.9% | 39.5% | 1,118 |
| full-corpus frequency baseline | 0.5% | 3.6% | 15.1% | 3,036 |

The model does not beat the frequency list on unseen passwords. The baseline
is the ideal case (it already contains every test password), but even making
that allowance, the gap is the result: a 573k char-level RAT learns the shape
of common passwords well enough to put 7% of unseen types in its top 10k, and
ranks the types it saw far better, but it does not reconstruct the frequency
ordering of a leak it has not seen.

An attempted fix is worth recording as a null: a 6k-step warm-start
fine-tune with raw counts (`count_cap=1e9`) on the 8-head base moved seen-type
recovery from 38.6% to 40.6% at 10k but left unseen at 6.8% and raised
bits/char to 3.890. That fine-tune was not shipped; it is a documented dead
end, not a hidden retry.

Per length, the model is useful on lengths 5 to 9 and fades by 13. The
baseline keeps recovering where the model has nothing, which is exactly where
its long tail lives.

Byte budget: q4 blob 2.15 MB, page 2.18 MB, q4 delta +0.0130 bits/char.

## 8b. Framing: a dumbness meter, not a safety meter

The first page called the rank a strength score. It is not one. The model lists
`kevin` at #40 of 2,000 at length 5 and never lists `k3vin` or `k3v1n`, because
leetspeak is a rule, not a character transition. A real attacker tries those
first. So the shipped page is framed as **how dumb is your password**, and
"not in the dumb list" comes with the sentence that it means nothing stronger
than "this model does not list it".

The same choice made the second half of the page obvious: if the model's
top-K lists are the dumbest guesses, show them. The generator panel reads the
shipped lists directly (`engine.dumbest`) instead of sampling, so the numbers
and the strings agree, and the same blob serves both halves.

## 8c. What the page does with this

The page does not interpolate a global rank. It scores the password with the
same q4 model, looks its position up in the shipped list for its length, and
says "not in the top K" when it is absent. For most human passwords of
length 6 to 9 the answer is a real rank; for long random strings it is
">K", which is the truthful statement about this model.

## 9. The dataset release

The filtered train/val/test is published with the source hashes, filters and
licence notes in [`dataset-card.md`](dataset-card.md). No usernames, mails,
IPs or counts; the release adds no licence over the leaked passwords.

## 10. What did not work

- `rockyou.txt` without counts: no frequency signal, the "top 1M" was a hash
  sample and the baseline was meaningless.
- Padding every batch to `block_size`: 4.8x slower than length-grouped batches.
- The first readout: see above.
- Headless Chromium in the workspace sandbox needs `HOME` redirected and an
  explicit `--user-data-dir`; without that the crashpad handler aborts.

## 11. Rebuild it

```bash
uv sync --extra train
uv run python -m data.build
uv run python -m train.train -c train/config.yaml
uv run python -m train.eval --checkpoint runs/rat-64x4/best.pt --k 10000
uv run python -m export.export_blob --checkpoint runs/rat-64x4/best.pt
python -m http.server 8000 -d web
```
