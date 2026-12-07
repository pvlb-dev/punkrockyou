# punkrockyou web toy - dumb password meter + generator

One page, one binary blob, no server call. The page runs a level-1 TARDITS RAT
in a Web Worker, ranks a password against the model's dumbest guesses, and
generates those guesses on demand.

## Run

```bash
python -m http.server 8000 -d web
# open http://127.0.0.1:8000
```

`file://` will not work: the worker fetches `static/model.bin` from the same
origin. The first load fetches the blob once; after that the page is offline.

## Files

| file | role |
|---|---|
| `index.html` | the page, CSP, and copy (privacy statement included) |
| `static/engine.js` | q4 blob reader + the complex RAT step + NLL + sampler + candidate access |
| `static/worker.js` | loads the one blob, answers `check`, `dumb` and `sample` |
| `static/app.js` | form, rank lookup result, time estimates, demo mode |
| `static/style.css` | dark, responsive, no external assets |
| `static/model.bin` | q4 weights + ranked guesses, exported by `export/export_blob.py` |
| `static/golden.json` | PyTorch NLL fixtures for the parity test |

## Tests

```bash
node --test web/tests/          # golden NLL parity, rank edges, sampler vocab
node scripts/check_page_size.mjs
node scripts/no_network_check.mjs
```

The "dumb password generator" reads the shipped candidate list directly
(`engine.dumbest(length, count, offset)`): those are the model's most probable
guesses at that length, ranked. The meter uses the same list plus a live NLL
score of the tested password.

`?demo=1` prefills a public demo password (`123456`) and runs it. It exists for
screenshots and does not touch a real password.

## It is not a safety rating

"Not in the dumb list" means this model does not list the string. The model has
no mangling rules: it ranks `kevin` at #40 but never lists `k3vin` or `k3v1n`,
which any rule-based attacker would try. The page says that out loud.

## Privacy

The input goes from the form straight into the worker. It is not written to a
URL, storage, a DOM attribute or a log. There is exactly one fetch
(`static/model.bin`, same origin) and no other network API; the static guard in
`scripts/no_network_check.mjs` enforces that.
