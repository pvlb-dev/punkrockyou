# punkrockyou

A tiny **TARDITS** model that guesses passwords in the style of a leaked corpus,
and a browser tool that tells you how many of those guesses your password
survives. Both run client-side, on one page under 5 MB, with no server call: the
password never leaves the browser.

The model is a **RAT** (Recurrent Attention Transformer) at level 1 (complex),
579k parameters, trained from scratch on the CPU of the home server. The page
runs the same model to score your password, and the ranked guesses are a
deterministic artifact shipped in the same blob.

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

## Results

TODO after the full run: recovery@100 / 1,000 / 10,000 on 10,000 held-out
RockYou passwords, compared with a length-conditioned frequency list, plus the
q4 bits/char delta. The numbers land in [`docs/findings/`](docs/findings/).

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
