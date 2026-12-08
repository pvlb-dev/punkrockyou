# punkrockyou - findings and evidence

The question the milestone asks: **can a 573k RAT, trained on one CPU from
scratch, outguess a length-conditioned frequency list on real passwords?**

Latest numbers live in [`findings/`](findings/); the work log is
[`log.md`](log.md) and the walkthrough is [`writeup.md`](writeup.md).

## What exists

| piece | where | status |
|---|---|---|
| data pipeline (pinned RockYou + PWDB, filter, hash split) | `data/` | reproducible |
| length-token RAT, document training loop | `train/` | CPU run |
| q4 blob + per-length beam guesses | `export/` | one binary file |
| dumbness meter + generator | `web/` | no server call |
| held-out recovery vs frequency baseline | `train/eval.py` | see findings |
| dataset release | `dataset/` | published privately on Kaggle, public flip is operator's call |

## Findings

- [x] [recovery@100/1k/10k](findings/2026-12-07-recovery.md): 7.2% unseen at
  10k guesses vs 15.1% for the full-corpus frequency baseline; 39.5% on seen
  types. The gap is the finding.
- [x] q4 vs fp32: +0.0130 bits/char, blob 2.15 MB, page 2.18 MB.
- [x] per-length: the model concentrates on lengths 5-9 and fades by 13; the
  baseline keeps going where the model has nothing.
- [x] screen: 4L/d96 beats 5L/d64 by 0.019 bpc at 2.5k steps
  ([screens](experiments/2026-12-06-screens.md)).
- [x] full run: [`experiments/2026-12-06-training.md`](experiments/2026-12-06-training.md),
  then the [24-head swap](experiments/2026-12-07-heads-24.md) (0.012 bpc better,
  1.9x faster; now shipped).

## Honest limits

- Character-level 573k model, 1M training documents, one CPU; this is a demo,
  not an attack.
- The guesses are a beam-search artifact of this model; the page reports a rank
  inside the shipped list, never a fabricated global rank.
- The corpus is leaked data; the release keeps the source terms and adds no new
  licence over the passwords.
