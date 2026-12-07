"""q4 quantisation for the browser blob.

Symmetric, per-output-row groups of 32 along the flattened row: one float32
scale per group, values in [-8, 7], two 4-bit codes per byte (even index in the
low nibble). The gamma decay and the norms are not quantised: they are tiny and
the recurrence's stability depends on them.
"""

from __future__ import annotations

import numpy as np

GROUP = 32


def quantize_matrix(weights: np.ndarray, group: int = GROUP) -> tuple[np.ndarray, np.ndarray, int]:
    """Return (packed uint8 codes, float32 scales, padded columns)."""
    w = np.asarray(weights, dtype=np.float32)
    rows, cols = w.shape
    pad = (-cols) % group
    if pad:
        w = np.pad(w, ((0, 0), (0, pad)))
    groups = w.shape[1] // group
    wg = w.reshape(rows, groups, group)
    scale = np.max(np.abs(wg), axis=2) / 7.0
    scale = np.maximum(scale, 1e-8).astype(np.float32)
    q = np.clip(np.round(wg / scale[..., None]), -8, 7).astype(np.int8)
    codes = (q.reshape(rows, -1).astype(np.uint8)) & 0x0F
    packed = codes[:, 0::2] | (codes[:, 1::2] << 4)
    return np.ascontiguousarray(packed), scale, pad


def dequantize_matrix(
    packed: np.ndarray,
    scales: np.ndarray,
    rows: int,
    cols: int,
    pad: int,
    group: int = GROUP,
) -> np.ndarray:
    packed = np.asarray(packed).reshape(-1)
    scales = np.asarray(scales).reshape(-1)
    cols_p = cols + pad
    groups = cols_p // group
    out = np.empty((rows, cols_p), dtype=np.float32)
    p = 0
    for r in range(rows):
        for g in range(groups):
            s = float(scales[r * groups + g])
            pair = packed[p : p + group // 2]
            p += group // 2
            codes = np.empty(group, dtype=np.int16)
            codes[0::2] = pair & 0x0F
            codes[1::2] = (pair >> 4) & 0x0F
            codes = np.where(codes > 7, codes - 16, codes).astype(np.float32)
            out[r, g * group : (g + 1) * group] = codes * s
    return out[:, :cols]


def q4_bytes(rows: int, cols: int, group: int = GROUP) -> int:
    padded = cols + (-cols) % group
    return rows * padded // 2
