# punkrockyou

A tiny **TARDITS** model that guesses passwords in the style of a leaked corpus,
and a browser page that ranks your password against its dumbest guesses and
generates them on demand. Both run client-side, on one page under 5 MB, with no
server call: the password never leaves the browser.

The model is a **RAT** (Recurrent Attention Transformer) at level 1 (complex),
573k parameters, trained from scratch on the CPU of the home server with **24
heads of size 4**, the shape that beat 8 heads of size 12 at 1.9x less compute.
The page runs the same model to score your password, and the ranked guesses are
a deterministic artifact shipped in the same blob.

The framing is a **dumbness meter**, not a safety rating. The model misses
leetspeak (`k3vin`, `k3v1n`) and any mangling rule; "not in the dumb list" only
means this model does not list it. The page says so, and the findings show the
gap.

- Findings and evidence: [`docs/index.md`](docs/index.md)
- The work log this repo was reconstructed from: [`docs/log.md`](docs/log.md)
- The walkthrough / blog draft: [`docs/writeup.md`](docs/writeup.md)
- Dataset card: [`docs/dataset-card.md`](docs/dataset-card.md)
- The agent contract is [`AGENTS.md`](AGENTS.md); detail lives in `AGENTS.d/`,
  a separate private repo that is deliberately not part of this one.

## Run the page

```bash
python -m http.server 8000 -d web
# open http://127.0.0.1:8000
```

The first load fetches `web/static/model.bin` once; after that the ranking runs
offline in a Web Worker.

![The dumb meter ranking a demo password](docs/assets/page.png)

## Results

On 10,000 held-out RockYou passwords (disjoint types, sampled by frequency),
beam top 10,000 per length:

| list | @100 | @1,000 | @10,000 | median rank |
|---|---:|---:|---:|---:|
| model, unseen types | 0.3% | 1.6% | 7.2% | 3,265 |
| model, seen types | 6.5% | 18.9% | 39.5% | 1,118 |
| full-corpus frequency baseline | 0.5% | 3.6% | 15.1% | 3,036 |

The model generalizes to unseen types but loses to a frequency list that
already contains the answers; it ranks the passwords it saw much better than
unseen ones. That is the honest reading, and the full table is in
[`docs/findings/2026-12-07-recovery.md`](docs/findings/2026-12-07-recovery.md).
Model bits/char on the test: **3.794** (q4; fp32 is 3.788, delta +0.0130).
Blob 2.15 MB, whole page 2.18 MB.

## Dataset

The filtered train/val/test is published privately as
[pavelburda/punkrockyou-filtered-passwords](https://www.kaggle.com/datasets/pavelburda/punkrockyou-filtered-passwords)
(1M / 10k / 10k rows, password column only, sources and filters in the card).
Making it public is an operator decision.

## Reproduce

```bash
uv sync --extra train
uv run python -m data.build                 # pinned sources, filters, splits
uv run python -m train.train -c train/config.yaml
uv run python -m train.eval --checkpoint runs/rat-96x4/best.pt --k 10000
uv run python -m export.export_blob --checkpoint runs/rat-96x4/best.pt
node --test web/tests/                      # engine parity and rank edges
```

Data builds are checked against `data/sources.json`; a changed source hash
stops the pipeline.

## Layout

| path | contents |
|---|---|
| `data/` | pinned sources, filter, split, manifest |
| `train/` | model config, document trainer, held-out evaluation |
| `export/` | q4 quantiser, beam search, blob writer |
| `web/` | the self-contained page, the blob, engine tests |
| `docs/` | log, walkthrough, dataset card, findings |
| `dataset/` | release builder and metadata template |
| `scripts/` | page-size and privacy guards |

## License

Apache-2.0 for the code; the derived password list keeps the terms of its
sources (see [`docs/dataset-card.md`](docs/dataset-card.md)).
