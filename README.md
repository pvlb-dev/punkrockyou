# punkrockyou

A tiny **TARDITS** model that guesses passwords in the style of a leaked corpus,
and a browser tool that tells you how many of those guesses your password
survives. Both run client-side, on one page under 5 MB, with no server call: the
password never leaves the browser.

The model is a **RAT** (Recurrent Attention Transformer) at level 1 (complex),
around a quarter of a million parameters, trained on the CPU of the home server.
The guesses are a deterministic artifact of that model; the page runs the same
model to score your password and to generate sample guesses live.

- Architecture and evidence: [`docs/index.md`](docs/index.md) (filled as runs finish)
- Work log that this repo is reconstructed from: [`docs/log.md`](docs/log.md)
- The agent contract is [`AGENTS.md`](AGENTS.md); detail lives in `AGENTS.d/`,
  a separate private repo that is deliberately not part of this one.

## Run the page

```bash
python -m http.server 8000 -d web
# open http://127.0.0.1:8000
```

The first load fetches `web/static/model.bin` once; after that the ranking runs
offline in a Web Worker.

## Reproduce the model

```bash
uv sync
uv run python data/build.py            # download, filter, split (pinned sources)
uv run python train/train.py -c train/config.yaml
uv run python export/export_blob.py --checkpoint runs/rat-64x4/best.pt
```

The dataset release is generated from the same pipeline and published with the
source attribution in [`docs/dataset-card.md`](docs/dataset-card.md).

## Status

Kickoff is tracked in the Forgejo issue tracker under the milestone
"Can a 260k RAT on one CPU outguess a frequency list?".

## License

Apache-2.0 for the code; the derived password list keeps the terms of its
sources (see `docs/dataset-card.md`).
