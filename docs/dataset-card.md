# punkrockyou filtered password set

Published as a **public** Kaggle dataset:
[pavelburda/punkrockyou-filtered-passwords](https://www.kaggle.com/datasets/pavelburda/punkrockyou-filtered-passwords).

The code, the model and the full walkthrough live at
[git.pvlb.dev/ml-lab/punkrockyou](https://git.pvlb.dev/ml-lab/punkrockyou).

A filtered, deduplicated password list derived from **RockYou 2009**, split by a
hash of the password into train / validation / test. It is the exact corpus the
little RAT in this repository was trained on. Passwords only: no usernames,
e-mail addresses, IP addresses or counts.

This card is the release text. The Kaggle and HuggingFace copies use it
verbatim.

## Sources and attribution

| source | role | pinned at | SHA256 |
|---|---|---|---|
| [`danielmiessler/SecLists`](https://github.com/danielmiessler/SecLists) `Passwords/Leaked-Databases/rockyou-withcount.txt.tar.gz` | corpus | commit `c2920da8a685ea1a0c88ddbe0898a650b006ba5d` | `f006343ca69dbf6de1e71b93895e0571f115be0a0226bc9df4d83526e11bbe2b` |
| Same repo, `Passwords/Common-Credentials/Pwdb_top-1000000.txt` | external check only, **not** in this release | same commit | `e9a88f67aafe65496682dc374559ee714e978bee50314767494c3e37a18c9fc8` |

The underlying passwords are the RockYou 2009 breach data, packaged by
SecLists. SecLists is MIT licensed; that licence covers the packaging, not a
grant of rights over the leaked passwords. This release asserts **no new
licence** over the passwords and redistributes a filtered subset of already
public breach data for security research and defensive testing.

## Filters

- decoded as latin-1, then kept only if every character is printable ASCII
  (33 to 126); no spaces, no controls, no Unicode
- length 4 to 32 characters
- dropped lines containing `:` (dump separators), e-mail-shaped lines, IPv4
  addresses and 32/40/64 character hex digests (hash dumps)
- each remaining password appears once (the source is a unique frequency list)

Filter code: `data/filter.py`. Pipeline: `python -m data.build`.

## Splits

The split is a deterministic hash of the password itself:
`sha256(password)[:8] mod 100`.

| split | bucket | rows |
|---|---|---:|
| train | 0 to 89 | 1,000,000 (capped, most frequent first) |
| val | 90 to 94 | 10,000 (sampled by frequency from the bucket) |
| test | 95 to 99 | 10,000 (sampled by frequency from the bucket) |

The val and test sets are carved **before** the train cap and sampled from
their hash bucket **weighted by source frequency**, so they follow the
occurrence distribution of real passwords rather than the uniform-over-types
distribution (which would be dominated by rare strings and make any ranker
look useless). The train list is ordered by source frequency; the released
CSVs are not otherwise sorted.

Counts: 14,344,391 source lines, 14,222,035 kept, 122,356 dropped.
No password appears in more than one split.

## Files

| file | contents |
|---|---|
| `passwords_train.csv` | 1,000,000 rows, header `password` |
| `passwords_val.csv` | 10,000 rows, header `password` |
| `passwords_test.csv` | 10,000 rows, header `password` |
| `release.json` | counts, sources, filters, source split hashes |
| `SHA256SUMS` | hashes of the files above |

## Intended use and limits

- intended: training and evaluating password-guessing research, strength-meter
  evaluation, teaching
- not intended: authentication, access to any account, or any use against
  systems or people without permission
- the list is a 2009 snapshot of one leak; it is not a current picture of how
  people choose passwords
- the passwords are personal data from a breach; handle the release with that
  in mind, and do not join it to identifiers

## Reproduce

```bash
uv sync
uv run python -m data.build      # downloads, verifies hashes, filters, splits
uv run python -m dataset.build_release
```

The pipeline refuses to run if a pinned source hash changes.
