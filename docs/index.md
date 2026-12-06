# punkrockyou - findings and evidence

The question the milestone asks: **can a ~270k RAT, trained on one CPU from
scratch, outguess a length-conditioned frequency list on real passwords?**

Latest numbers live in [`findings/`](findings/); the work log is
[`log.md`](log.md) and the walkthrough is [`writeup.md`](writeup.md).

## What exists

| piece | where | status |
|---|---|---|
| data pipeline (pinned RockYou + PWDB, filter, hash split) | `data/` | reproducible |
| length-token RAT, document training loop | `train/` | CPU run |
| q4 blob + per-length beam guesses | `export/` | one binary file |
| offline strength meter | `web/` | no server call |
| held-out recovery vs frequency baseline | `train/eval.py` | see findings |
| dataset release | `dataset/` | pending operator |

## Findings

- [ ] recovery@100/1k/10k, model vs frequency baseline (filled after the run)
- [ ] q4 vs fp32 bits/char delta
- [ ] per-length behaviour and where the model is weak

## Honest limits

- Character-level 270k model, 1M training documents, one CPU; this is a demo,
  not an attack.
- The guesses are a beam-search artifact of this model; the page reports a rank
  inside the shipped list, never a fabricated global rank.
- The corpus is leaked data; the release keeps the source terms and adds no new
  licence over the passwords.
