"""Export the trained RAT to one binary blob for the browser.

    UV_CACHE_DIR=.uv-cache uv run python -m export.export_blob \
        --checkpoint runs/rat-64x4/best.pt

The blob holds q4 linear weights (fp32 gamma and norms), the length token and
character vocabulary, and the model's top-K guesses per length. It is the only
file the page fetches.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from export.beam import beam_many
from export.checkpoint import (
    load_model,
    real_values_to_tensor,
    tensor_real_values,
    tensor_specs,
)
from export.quantize import GROUP, dequantize_matrix, quantize_matrix
from tardits.models import build_model
from train.data import IGNORE_INDEX, PasswordDocs
from train.vocab import FIRST_CHAR_ID, VOCAB_SIZE, encode_password, vocab_payload

ROOT = Path(__file__).resolve().parents[1]
MAGIC = b"PRKY"
VERSION = 1


def k_for(length: int) -> int:
    if 6 <= length <= 16:
        return 10_000
    if length in (4, 5) or 17 <= length <= 24:
        return 2_000
    return 500


def align(buf: bytearray, n: int = 8) -> None:
    pad = (-len(buf)) % n
    if pad:
        buf += b"\x00" * pad


def build_entries(model):
    sd = model.state_dict()
    entries = []
    for spec in tensor_specs(model):
        values = tensor_real_values(sd, spec)
        entry = {"spec": spec, "shape": list(values.shape), "values": values}
        if spec["kind"] in ("complex_matrix", "real_matrix"):
            packed, scales, pad = quantize_matrix(values)
            entry.update(
                dtype="q4",
                data=packed.tobytes(),
                scales=scales.tobytes(),
                pad=pad,
                group=GROUP,
            )
        else:
            entry.update(dtype="f32", data=np.ascontiguousarray(values, np.float32).tobytes())
        entries.append(entry)
    return entries


def dequantized_values(entry) -> np.ndarray:
    if entry["dtype"] == "f32":
        return np.frombuffer(entry["data"], dtype=np.float32).copy()
    rows, cols = entry["shape"]
    scales = np.frombuffer(entry["scales"], dtype=np.float32)
    return dequantize_matrix(
        np.frombuffer(entry["data"], dtype=np.uint8),
        scales,
        rows=rows,
        cols=cols,
        pad=entry["pad"],
        group=entry["group"],
    )


def dequantized_model(model, entries):
    sd = model.state_dict()
    new_sd = {}
    for entry in entries:
        values = dequantized_values(entry)
        key = entry["spec"]["key"]
        new_sd[key] = real_values_to_tensor(entry["spec"], values, sd[key])
    clone = build_model("rat", model.config)
    clone.load_state_dict(new_sd)
    clone.eval()
    return clone


@torch.no_grad()
def nll_of(model, password: str) -> tuple[float, list[int], list[int], list[float]]:
    tokens = encode_password(password)
    x = torch.tensor([tokens], dtype=torch.long)
    logits, _ = model(x)
    logp = F.log_softmax(logits.float(), dim=-1)
    nll = 0.0
    argmax = []
    top5: list[float] = []
    for pos in range(len(password)):
        target = tokens[pos + 1]
        nll -= float(logp[0, pos, target])
        argmax.append(int(logits[0, pos].argmax()))
    if len(tokens) > 1:
        row = logp[0, 0]
        vals, idx = torch.topk(row, 5)
        top5 = [[int(i), float(v)] for i, v in zip(idx.tolist(), vals.tolist())]
    return nll, tokens, argmax, top5


@torch.no_grad()
def val_bpc(model, docs: PasswordDocs, batches: int = 32, batch_size: int = 64) -> float:
    total_nll, total_tokens = 0.0, 0
    for batch in docs.fixed_batches(batches, batch_size):
        logits, _ = model(torch.from_numpy(batch.x))
        y = torch.from_numpy(batch.y)
        total_nll += float(
            F.cross_entropy(
                logits.reshape(-1, logits.shape[-1]),
                y.reshape(-1),
                ignore_index=IGNORE_INDEX,
                reduction="sum",
            )
        )
        total_tokens += int((y.reshape(-1) != IGNORE_INDEX).sum())
    return total_nll / max(total_tokens, 1) / np.log(2.0)


def write_blob(path: Path, model, entries, candidates, length_table, logp_table) -> dict:
    tensor_body = bytearray()
    tensor_header = []
    for entry in entries:
        align(tensor_body)
        offset = len(tensor_body)
        tensor_body += entry["data"]
        rec = {
            "name": entry["spec"]["name"],
            "kind": entry["spec"]["kind"],
            "dtype": entry["dtype"],
            "shape": entry["shape"],
            "offset": offset,
            "nbytes": len(entry["data"]),
        }
        if entry["dtype"] == "q4":
            align(tensor_body)
            rec.update(
                group=entry["group"],
                pad=entry["pad"],
                scales_offset=len(tensor_body),
                scales_nbytes=len(entry["scales"]),
            )
            tensor_body += entry["scales"]
        tensor_header.append(rec)

    candidate_body = bytearray()
    for length, passwords in length_table.items():
        k = len(passwords)
        align(candidate_body, 4)
        logps = logp_table[length]
        offsets = {
            "L": length,
            "k": k,
            "offset": len(candidate_body),
            "bytes": k * length,
            "logp_first": logps[0],
            "logp_last": logps[-1],
        }
        candidate_body += struct.pack("<I", k)
        raw = b"".join(p.encode("ascii") for p in passwords)
        assert len(raw) == k * length, f"length {length}: bad candidate block"
        candidate_body += raw
        candidates.append(offsets)

    align(tensor_body, 4)
    payload = bytes(tensor_body) + bytes(candidate_body)
    header = {
        "format": "prky-1",
        "config": {
            "level": model.config.level,
            "n_embd": model.config.n_embd,
            "n_head": model.config.n_head,
            "n_layer": model.config.n_layer,
            "block_size": model.config.block_size,
            "vocab_size": model.config.vocab_size,
            "pad_id": 0,
            "first_char_id": FIRST_CHAR_ID,
            "params": sum(p.numel() * (2 if p.is_complex() else 1) for p in model.parameters()),
        },
        "vocab": vocab_payload(),
        "tensors": tensor_header,
        "candidates": {"offset": len(tensor_body), "lengths": candidates},
    }
    header_bytes = json.dumps(header, separators=(",", ":")).encode()
    padded = header_bytes + b" " * ((-len(header_bytes)) % 8)
    blob = MAGIC + struct.pack("<II", VERSION, len(padded)) + padded + payload
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return header


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=ROOT / "runs" / "rat-64x4" / "best.pt")
    parser.add_argument("--out", type=Path, default=ROOT / "web" / "static" / "model.bin")
    parser.add_argument("--golden", type=Path, default=ROOT / "web" / "static" / "golden.json")
    parser.add_argument("--manifest", type=Path, default=ROOT / "reports" / "blob-manifest.json")
    parser.add_argument("--val", type=Path, default=ROOT / "data" / "build" / "val.txt")
    parser.add_argument("--no-candidates", action="store_true")
    parser.add_argument("--lengths", type=str, default="", help="comma list, smoke runs only")
    parser.add_argument("--k", type=int, default=0, help="override K for every length")
    args = parser.parse_args()

    model, cfg = load_model(str(args.checkpoint))
    print(f"model: {cfg.n_layer}L d={cfg.n_embd} h={cfg.n_head} level={cfg.level}")

    t0 = time.time()
    entries = build_entries(model)
    model_q4 = dequantized_model(model, entries)
    print(f"quantised {len(entries)} tensors in {time.time() - t0:.1f}s")

    lengths = range(4, 33)
    if args.lengths:
        lengths = [int(x) for x in args.lengths.split(",")]
    table: dict[int, list[str]] = {}
    logp_table: dict[int, list[float]] = {}
    cand_index: list[dict] = []
    if not args.no_candidates:
        t1 = time.time()
        for length, passwords, logps in beam_many(
            model_q4, lengths, lambda L: args.k or k_for(L)
        ):
            table[length] = passwords
            logp_table[length] = logps
            print(
                f"beam L={length:>2} k={len(passwords):>5} "
                f"logp[{logps[0]:.1f}..{logps[-1]:.1f}]",
                flush=True,
            )
        print(f"candidates in {time.time() - t1:.1f}s")
    header = write_blob(args.out, model, entries, cand_index, table, logp_table)
    size = args.out.stat().st_size
    print(f"blob {args.out} {size / 1e6:.2f} MB ({size:,} bytes)")
    if size > 4_500_000:
        raise SystemExit(f"blob is too big: {size} bytes (budget 4.5 MB)")

    fixtures = [
        "123456",
        "password",
        "P@ssw0rd!",
        "letmein",
        "sunshine",
        "qwerty123",
        "iloveyou",
        "dragon",
        "correcthorse",
        "Trustno1!",
    ]
    golden = {"format": "prky-golden-1", "cases": []}
    for password in fixtures:
        nll_q4, tokens, argmax_q4, top5 = nll_of(model_q4, password)
        nll_f32, _, argmax_f32, _ = nll_of(model, password)
        golden["cases"].append(
            {
                "password": password,
                "tokens": tokens,
                "nll_q4": nll_q4,
                "nll_f32": nll_f32,
                "argmax": argmax_q4,
                "argmax_f32": argmax_f32,
                "top5_first": top5,
            }
        )
    golden["top"] = {str(L): passwords[0] for L, passwords in table.items() if passwords}
    args.golden.parent.mkdir(parents=True, exist_ok=True)
    args.golden.write_text(json.dumps(golden, indent=1) + "\n")

    val_docs = PasswordDocs(args.val, block_size=cfg.block_size)
    bpc_f32 = val_bpc(model, val_docs)
    bpc_q4 = val_bpc(model_q4, val_docs)
    manifest = {
        "blob": {
            "path": str(args.out),
            "bytes": size,
            "sha256": hashlib.sha256(args.out.read_bytes()).hexdigest(),
        },
        "checkpoint": str(args.checkpoint),
        "params": sum(p.numel() * (2 if p.is_complex() else 1) for p in model.parameters()),
        "tensors": header["tensors"],
        "candidates": header["candidates"]["lengths"],
        "val_bpc_f32": bpc_f32,
        "val_bpc_q4": bpc_q4,
        "val_bpc_delta": bpc_q4 - bpc_f32,
        "golden": str(args.golden),
    }
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"val bpc f32 {bpc_f32:.4f} / q4 {bpc_q4:.4f} (delta {bpc_q4 - bpc_f32:+.4f})")
    print(f"manifest {args.manifest}")


if __name__ == "__main__":
    main()
