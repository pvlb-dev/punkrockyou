"""Structural checks on the committed browser blob (no torch needed)."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

BLOB = Path(__file__).resolve().parents[1] / "web" / "static" / "model.bin"
BUDGET = 5_000_000


def parse(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    assert data[:4] == b"PRKY"
    version, header_len = struct.unpack_from("<II", data, 4)
    assert version == 1
    header = json.loads(data[12 : 12 + header_len].decode())
    payload = 12 + header_len
    return header, data, payload


@pytest.fixture(scope="module")
def blob():
    if not BLOB.exists():
        pytest.skip("model.bin not exported yet")
    return parse(BLOB)


def test_magic_and_size(blob):
    _, data, _ = blob
    assert len(data) <= 4_500_000


def test_tensors_fit_payload(blob):
    header, data, payload = blob
    assert header["format"] == "prky-1"
    assert header["config"]["level"] == 1
    names = [t["name"] for t in header["tensors"]]
    assert len(names) == len(set(names))
    assert "embed" in names and "lm_head" in names
    for rec in header["tensors"]:
        start = payload + rec["offset"]
        assert start + rec["nbytes"] <= len(data), rec["name"]
        if rec["dtype"] == "q4":
            rows, cols = rec["shape"]
            padded = cols + rec["pad"]
            assert rec["nbytes"] == rows * padded // 2, rec["name"]
            groups = padded // rec["group"]
            scales = payload + rec["scales_offset"]
            assert rec["scales_nbytes"] == rows * groups * 4, rec["name"]
            assert scales + rec["scales_nbytes"] <= len(data)
        else:
            assert rec["dtype"] == "f32"


def test_candidates_are_well_formed(blob):
    header, data, payload = blob
    cand = header["candidates"]
    lengths = {rec["L"]: rec for rec in cand["lengths"]}
    assert set(lengths) == set(range(4, 33))
    for length, rec in lengths.items():
        assert rec["k"] > 0
        start = payload + cand["offset"] + rec["offset"]
        assert start + 4 + rec["k"] * length <= len(data)
        k = struct.unpack_from("<I", data, start)[0]
        assert k == rec["k"]
        raw = data[start + 4 : start + 4 + rec["k"] * length]
        assert all(33 <= b <= 126 for b in raw), f"length {length} has non-ASCII bytes"
        assert rec["logp_first"] >= rec["logp_last"], f"length {length} logp order"


def test_page_budget():
    if not BLOB.exists():
        pytest.skip("model.bin not exported yet")
    web = BLOB.parents[1]
    total = sum(
        (web / f).stat().st_size
        for f in ["index.html", "static/style.css", "static/app.js",
                  "static/worker.js", "static/engine.js", "static/model.bin"]
    )
    assert total <= BUDGET
