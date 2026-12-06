"""Document-level password data for the RAT.

Each sample is one password, encoded as ``[<L>] + chars``. The loss target is
the character sequence only: the length token is not scored and neither is
padding. Nothing crosses a document boundary, which is the whole reason this
repo does not use ``ttrain``'s flat text slicing.

Training batches are grouped by length, so a batch only pads to the longest
document it actually holds. On this CPU that is roughly a 3x speedup over
padding every batch to ``block_size``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from train.vocab import CHAR_TO_ID, PAD_ID, length_token_id

IGNORE_INDEX = -100


def encode_document(password: str, block_size: int) -> np.ndarray:
    ids = np.full(block_size, PAD_ID, dtype=np.int64)
    ids[0] = length_token_id(len(password))
    for i, ch in enumerate(password):
        ids[i + 1] = CHAR_TO_ID[ch]
    return ids


@dataclass
class Batch:
    x: np.ndarray  # int64 [B, T]
    y: np.ndarray  # int64 [B, T], IGNORE_INDEX where unscored


class PasswordDocs:
    """A weighted set of password documents (train) or a flat val/test set."""

    def __init__(
        self,
        path: Path,
        block_size: int,
        count_cap: int = 100,
        max_docs: int | None = None,
        weighted: bool = False,
    ):
        self.block_size = block_size
        self.path = path
        lengths: list[int] = []
        flat: list[int] = []
        weights: list[float] = []
        with path.open("r", encoding="ascii") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                if weighted:
                    count_s, password = line.split("\t", 1)
                    weight = min(float(count_s), float(count_cap))
                else:
                    password = line
                    weight = 1.0
                if max_docs is not None and len(lengths) >= max_docs:
                    break
                ids = encode_document(password, block_size)
                lengths.append(len(password) + 1)
                flat.append(int(ids[0]))
                flat.extend(int(v) for v in ids[1 : len(password) + 1])
                weights.append(weight)
        if not lengths:
            raise SystemExit(f"no documents in {path}")
        self.n = len(lengths)
        self.lengths = np.asarray(lengths, dtype=np.int64)
        self.offsets = np.concatenate(([0], np.cumsum(self.lengths))).astype(np.int64)
        self.flat = np.asarray(flat, dtype=np.uint8)
        self.weights = np.asarray(weights, dtype=np.float64)

        # Group by token length so a batch pads to its own length, not block_size.
        self.by_length: dict[int, np.ndarray] = {}
        self.cum_by_length: dict[int, np.ndarray] = {}
        self.total_by_length: dict[int, float] = {}
        self.lengths_sorted: list[int] = []
        for length in sorted(set(lengths)):
            idx = np.nonzero(self.lengths == length)[0]
            w = self.weights[idx]
            cum = np.cumsum(w)
            self.by_length[length] = idx
            self.cum_by_length[length] = cum
            self.total_by_length[length] = float(cum[-1])
            self.lengths_sorted.append(length)
        totals = np.asarray([self.total_by_length[l] for l in self.lengths_sorted])
        self.length_cum = np.cumsum(totals)
        self.length_total = float(self.length_cum[-1])

    def batch(self, indices: np.ndarray, length: int | None = None) -> Batch:
        b = len(indices)
        t = int(length) if length is not None else int(self.lengths[indices].max())
        x = np.full((b, t), PAD_ID, dtype=np.int64)
        y = np.full((b, t), IGNORE_INDEX, dtype=np.int64)
        for row, idx in enumerate(indices):
            start, end = int(self.offsets[idx]), int(self.offsets[idx + 1])
            doc = self.flat[start:end]
            x[row, : len(doc)] = doc
            y[row, : len(doc) - 1] = doc[1:]
        return Batch(x=x, y=y)

    def sample_batch(self, rng: np.random.Generator, n: int) -> Batch:
        """Weighted by count, grouped by length (see module docstring)."""
        pick = np.searchsorted(self.length_cum, rng.random() * self.length_total, side="right")
        length = self.lengths_sorted[min(pick, len(self.lengths_sorted) - 1)]
        cum = self.cum_by_length[length]
        idx = self.by_length[length]
        chosen = idx[np.searchsorted(cum, rng.random(n) * cum[-1], side="right")]
        chosen = np.clip(chosen, idx[0], idx[-1])
        return self.batch(chosen, length=length)

    def fixed_batches(self, n_batches: int, batch_size: int):
        """Deterministic validation batches, padded to block_size."""
        rng = np.random.default_rng(20261206)
        for _ in range(n_batches):
            yield self.batch(rng.integers(0, self.n, size=batch_size), length=self.block_size)
