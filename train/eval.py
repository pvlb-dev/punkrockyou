"""Held-out recovery evaluation: how many real passwords the model ranks early.

    UV_CACHE_DIR=.uv-cache uv run python -m train.eval \
        --checkpoint runs/rat-64x4/best.pt --k 10000

For every held-out length, the model's beam search produces its top-K guesses;
a test password's rank is its position in that list. The test set is disjoint
from training by type, so the model's number is generalization. The baseline is
the full-corpus frequency list, including the test passwords themselves: it is
the ideal-list reference an attacker would have, not an equal-data competitor.
Both facts are stated in the report.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections import defaultdict
from pathlib import Path

import torch
import torch.nn.functional as F

from export.beam import beam_candidates
from export.checkpoint import load_model
from train.vocab import encode_password

ROOT = Path(__file__).resolve().parents[1]


def read_passwords(path: Path) -> dict[int, list[str]]:
    by_len: dict[int, list[str]] = defaultdict(list)
    with path.open("r", encoding="ascii") as f:
        for line in f:
            pw = line.rstrip("\n")
            if pw:
                by_len[len(pw)].append(pw)
    return by_len


def read_frequency(path: Path, k: int) -> dict[int, list[str]]:
    """Top-k passwords per length from a frequency table, most frequent first.

    The full corpus (``counts.tsv``) is 14M rows; keep one bounded heap per
    length so the baseline does not need the table in memory.
    """
    import heapq

    heaps: dict[int, list[tuple[int, str]]] = defaultdict(list)
    with path.open("r", encoding="ascii") as f:
        for line in f:
            count_s, pw = line.rstrip("\n").split("\t", 1)
            length = len(pw)
            heap = heaps[length]
            item = (int(count_s), pw)
            if len(heap) < k:
                heapq.heappush(heap, item)
            elif item[0] > heap[0][0]:
                heapq.heapreplace(heap, item)
    return {
        length: [pw for _, pw in sorted(heap, key=lambda item: (-item[0], item[1]))]
        for length, heap in heaps.items()
    }


def sample_train(path: Path, n: int, seed: int = 20261208) -> dict[int, list[str]]:
    """Frequency-weighted sample of *seen* train passwords, for context."""
    import numpy as np

    rows = []
    with path.open("r", encoding="ascii") as f:
        for line in f:
            count_s, pw = line.rstrip("\n").split("\t", 1)
            rows.append((int(count_s), pw))
    weights = np.asarray([row[0] for row in rows], dtype=np.float64)
    rng = np.random.default_rng(seed)
    take = min(n, len(rows))
    chosen = rng.choice(len(rows), size=take, replace=False, p=weights / weights.sum())
    by_len: dict[int, list[str]] = defaultdict(list)
    for idx in chosen:
        pw = rows[idx][1]
        by_len[len(pw)].append(pw)
    return by_len


def recovery(ranks: dict[str, int | None], k: int) -> float:
    if not ranks:
        return 0.0
    hit = sum(1 for r in ranks.values() if r is not None and r <= k)
    return hit / len(ranks)


def median_rank(ranks: dict[str, int | None]) -> float | None:
    found = [r for r in ranks.values() if r is not None]
    return float(statistics.median(found)) if found else None


@torch.no_grad()
def bits_per_char(model, by_len: dict[int, list[str]], batch_size: int = 256) -> float:
    total_nll, total_chars = 0.0, 0
    for length, passwords in sorted(by_len.items()):
        for start in range(0, len(passwords), batch_size):
            chunk = passwords[start : start + batch_size]
            x = torch.tensor([encode_password(pw) for pw in chunk], dtype=torch.long)
            logits, _ = model(x)
            logp = F.log_softmax(logits.float(), dim=-1)
            for row, ids in enumerate(x.tolist()):
                for pos in range(1, len(ids)):
                    total_nll -= float(logp[row, pos - 1, ids[pos]])
                    total_chars += 1
    return total_nll / max(total_chars, 1) / math.log(2.0)


def evaluate_model(model, sets: dict[str, dict[int, list[str]]], k: int) -> dict[str, dict[str, int | None]]:
    """One beam pass per length; rank every supplied set against it."""
    ranks = {name: {} for name in sets}
    lengths = sorted({L for by_len in sets.values() for L in by_len})
    for length in lengths:
        t0 = time.time()
        candidates, _ = beam_candidates(model, length, k)
        lookup = {pw: i + 1 for i, pw in enumerate(candidates)}
        for name, by_len in sets.items():
            for pw in by_len.get(length, []):
                ranks[name][pw] = lookup.get(pw)
        hits = " ".join(
            f"{name} {sum(1 for pw in by_len.get(length, []) if ranks[name][pw] is not None)}"
            f"/{len(by_len.get(length, []))}"
            for name, by_len in sets.items()
        )
        print(f"  L={length:>2} in top {k}: {hits}  {time.time() - t0:5.1f}s", flush=True)
    return ranks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=ROOT / "runs" / "rat-64x4" / "best.pt")
    parser.add_argument("--test", type=Path, default=ROOT / "data" / "build" / "test.txt")
    parser.add_argument("--freq", type=Path, default=ROOT / "data" / "build" / "counts.tsv")
    parser.add_argument("--k", type=int, default=10_000)
    parser.add_argument("--control", type=Path, default=None, help="random checkpoint for a null check")
    parser.add_argument("--seen-sample", type=int, default=2000)
    parser.add_argument("--precision", choices=["q4", "fp32"], default="q4",
                        help="q4 = the dequantised weights the page ships")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "findings")
    parser.add_argument("--tag", type=str, default="2026-12-06")
    args = parser.parse_args()

    test_by_len = read_passwords(args.test)
    n = sum(len(v) for v in test_by_len.values())
    print(f"test passwords: {n:,} over lengths {min(test_by_len)}..{max(test_by_len)}")

    t0 = time.time()
    freq = read_frequency(args.freq, args.k)
    baseline: dict[str, int | None] = {}
    for length, passwords in test_by_len.items():
        top = freq.get(length, [])[: args.k]
        lookup = {pw: i + 1 for i, pw in enumerate(top)}
        for pw in passwords:
            baseline[pw] = lookup.get(pw)
    print(f"baseline ranks in {time.time() - t0:.1f}s")

    model, cfg = load_model(str(args.checkpoint))
    print(f"model: {cfg.n_layer}L d={cfg.n_embd} h={cfg.n_head}")
    if args.precision == "q4":
        from export.export_blob import build_entries, dequantized_model

        model = dequantized_model(model, build_entries(model))
        print("evaluating the q4 weights (what the page ships)")
    seen_by_len = (
        sample_train(ROOT / "data" / "build" / "freq.tsv", args.seen_sample)
        if args.seen_sample
        else {}
    )
    t0 = time.time()
    all_ranks = evaluate_model(model, {"test": test_by_len, "seen": seen_by_len}, args.k)
    ranks = all_ranks["test"]
    seen_ranks = all_ranks["seen"]
    model_seconds = time.time() - t0

    bpc = bits_per_char(model, test_by_len)
    control = None
    if args.control and args.control.exists():
        random_model, _ = load_model(str(args.control))
        control_ranks = evaluate_model(random_model, {"test": test_by_len}, args.k)["test"]
        control = {str(k): recovery(control_ranks, k) for k in (100, 1000, 10_000)}

    summary = {
        "checkpoint": str(args.checkpoint),
        "params": sum(p.numel() * (2 if p.is_complex() else 1) for p in model.parameters()),
        "k": args.k,
        "precision": args.precision,
        "test_passwords": n,
        "model": {str(k): recovery(ranks, k) for k in (100, 1000, 10_000)},
        "model_seen": {str(k): recovery(seen_ranks, k) for k in (100, 1000, 10_000)},
        "baseline": {str(k): recovery(baseline, k) for k in (100, 1000, 10_000)},
        "median_rank_model": median_rank(ranks),
        "median_rank_baseline": median_rank(baseline),
        "bits_per_char": bpc,
        "control_random": control,
        "beam_seconds": round(model_seconds, 1),
        "per_length": {},
    }
    for length in sorted(test_by_len):
        pw = test_by_len[length]
        seen = seen_by_len.get(length, [])
        summary["per_length"][str(length)] = {
            "n": len(pw),
            "model_hits": sum(1 for p in pw if ranks[p] is not None),
            "baseline_hits": sum(1 for p in pw if baseline[p] is not None),
            "seen_hits": sum(1 for p in seen if seen_ranks[p] is not None),
            "seen_n": len(seen),
        }

    args.out.mkdir(parents=True, exist_ok=True)
    json_path = args.out / f"{args.tag}-recovery.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n")

    def pct(value: float) -> str:
        return f"{100 * value:.1f}%"

    lines = [
        f"# Recovery on held-out passwords, {args.tag}",
        "",
        f"Model: `{args.checkpoint}` ({summary['params']:,} params, "
        f"{cfg.n_layer} layers, d={cfg.n_embd}, {cfg.n_head} heads, "
        f"**{args.precision}** weights). "
        f"Test: {n:,} held-out RockYou passwords, beam top {args.k:,} per length.",
        "",
        "| list | recovery@100 | recovery@1,000 | recovery@10,000 | median rank |",
        "|---|---:|---:|---:|---:|",
        f"| model, unseen types (beam, length-conditioned) | {pct(summary['model']['100'])} | "
        f"{pct(summary['model']['1000'])} | {pct(summary['model']['10000'])} | "
        f"{summary['median_rank_model']} |",
        f"| model, seen types (same beams) | {pct(summary['model_seen']['100'])} | "
        f"{pct(summary['model_seen']['1000'])} | {pct(summary['model_seen']['10000'])} | "
        f"{median_rank(seen_ranks)} |",
        f"| frequency baseline, same length | {pct(summary['baseline']['100'])} | "
        f"{pct(summary['baseline']['1000'])} | {pct(summary['baseline']['10000'])} | "
        f"{summary['median_rank_baseline']} |",
        "",
        f"Model bits/char on the test set: **{bpc:.3f}**. "
        f"Beam search took {model_seconds:.0f}s on the CPU.",
        "",
    ]
    if control:
        lines.append(
            "Control (random weights, same pipeline): "
            + ", ".join(f"@{k} {pct(v)}" for k, v in control.items())
            + ". Near zero is what a working pipeline should show."
        )
        lines.append("")
    lines += [
        "| length | test n | model in top K | baseline in top K | seen n | model seen in top K |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for length, row in summary["per_length"].items():
        lines.append(
            f"| {length} | {row['n']} | {row['model_hits']} | {row['baseline_hits']} | "
            f"{row['seen_n']} | {row['seen_hits']} |"
        )
    lines += [
        "",
        "The model was trained on the disjoint train split; the baseline is the "
        "full-corpus frequency list and therefore already contains the held-out "
        "passwords. Read the baseline as the ideal-list reference, not as an "
        "equal-data competitor. Neither list gives a password an invented rank.",
        "",
        "The beam width equals K, so the model list is its top-K under beam search. "
        "A password that scores above the last shipped candidate but is absent from "
        "the beam is reported as not found.",
    ]
    md_path = args.out / f"{args.tag}-recovery.md"
    md_path.write_text("\n".join(lines) + "\n")
    print(f"wrote {md_path} and {json_path}")


if __name__ == "__main__":
    main()
