"""q4 round-trip bounds (no torch; the blob format depends on this)."""

import numpy as np

from export.quantize import GROUP, dequantize_matrix, quantize_matrix, q4_bytes


def test_round_trip_error_is_bounded_by_the_group_scale():
    rng = np.random.default_rng(7)
    for rows, cols in ((4, 64), (3, 128), (2, 100)):
        w = rng.normal(0, 0.5, size=(rows, cols)).astype(np.float32)
        packed, scales, pad = quantize_matrix(w)
        out = dequantize_matrix(packed, scales, rows=rows, cols=cols, pad=pad)
        padded = cols + pad
        groups = padded // GROUP
        expected_scale = np.max(np.abs(w.reshape(rows, padded) if pad == 0 else np.pad(w, ((0, 0), (0, pad)))) .reshape(rows, groups, GROUP), axis=2) / 7.0
        # Symmetric rounding: worst case half a step, plus the 1e-8 scale floor.
        assert np.allclose(scales, expected_scale, atol=1e-7)
        assert np.max(np.abs(out - w)) <= np.max(scales) / 2 + 1e-6
        assert packed.size == q4_bytes(rows, cols)


def test_zeros_survive():
    w = np.zeros((2, 40), dtype=np.float32)
    packed, scales, pad = quantize_matrix(w)
    out = dequantize_matrix(packed, scales, rows=2, cols=40, pad=pad)
    assert np.all(out == 0)
