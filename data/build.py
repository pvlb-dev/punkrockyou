"""Build the filtered password corpus from the pinned public sources.

    UV_CACHE_DIR=.uv-cache uv run python -m data.build

Downloads are verified against ``data/sources.json``; a mismatch stops the
build. The heavy lifting is done with ``sort``/``uniq`` so the 14M-line RockYou
list never has to fit in the Python heap.

Outputs (gitignored):

    data/build/train.txt        passwords, most frequent first (capped)
    data/build/freq.tsv         count<TAB>password for the train set
    data/build/val.txt          10k held-out
    data/build/test.txt         10k held-out
    data/build/dataset.json     sources, filters, counts, split rule, hashes
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import tarfile
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np

from data.filter import filter_line, split_bucket
from train.vocab import vocab_payload

ROOT = Path(__file__).resolve().parents[1]
SORT_MEM = "512M"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(source: dict, raw_dir: Path) -> Path:
    dest = raw_dir / f"{source['name']}.download"
    if not dest.exists():
        print(f"download {source['url']}")
        urllib.request.urlretrieve(source["url"], dest)
    got = sha256_file(dest)
    if got != source["sha256"]:
        dest.unlink()
        raise SystemExit(
            f"sha256 mismatch for {source['name']}: got {got}, "
            f"want {source['sha256']} (source changed, refusing to train)"
        )
    return dest


def extract(archive: Path, member: str, dest: Path) -> Path:
    if dest.exists():
        return dest
    with tarfile.open(archive, "r:gz") as tar:
        fh = tar.extractfile(member)
        if fh is None:
            raise SystemExit(f"{member} missing from {archive.name}")
        with dest.open("wb") as out:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                out.write(chunk)
    return dest


def stream_filter(src: Path, dst: Path, withcount: bool) -> Counter:
    """Filter one source; write ``password`` or ``count<TAB>password`` lines."""
    stats: Counter = Counter()
    with src.open("rb") as fin, dst.open("w", encoding="ascii", newline="\n") as fout:
        for raw in fin:
            stats["lines"] += 1
            text = raw.decode("latin-1").rstrip("\r\n").lstrip()
            if withcount:
                count_s, _, candidate = text.partition(" ")
                if not count_s.isdigit():
                    stats["dropped"] += 1
                    continue
                count = int(count_s)
            else:
                count, candidate = 1, text
            kept = filter_line(candidate)
            if kept is None:
                stats["dropped"] += 1
                continue
            if withcount:
                fout.write(f"{count}\t{kept}\n")
            else:
                fout.write(kept + "\n")
            stats["kept"] += 1
    return stats


def shell(cmd: str, tmp_dir: Path) -> None:
    env = dict(os.environ, LC_ALL="C", TMPDIR=str(tmp_dir))
    subprocess.run(["bash", "-euo", "pipefail", "-c", cmd], check=True, env=env)


def split_counts(
    counts: Path,
    tmp_dir: Path,
    val_buckets: range,
    test_buckets: range,
    val_cap: int,
    test_cap: int,
    train_cap: int,
) -> dict[str, int]:
    """Split types by hash, then sample val/test by frequency inside the bucket.

    A password is in exactly one split by construction. Sampling the buckets by
    frequency (instead of by hash order) makes val/test follow the occurrence
    distribution of real passwords rather than the uniform-over-types one.
    """
    pools = {
        "train": tmp_dir / "train_pool.tsv",
        "val": tmp_dir / "val_pool.tsv",
        "test": tmp_dir / "test_pool.tsv",
    }
    handles = {k: p.open("w", encoding="ascii", newline="\n") for k, p in pools.items()}
    lengths: Counter = Counter()
    try:
        with counts.open("r", encoding="ascii") as fin:
            for line in fin:
                count_s, password = line.rstrip("\n").split("\t", 1)
                bucket = split_bucket(password)
                if bucket in test_buckets:
                    kind = "test"
                elif bucket in val_buckets:
                    kind = "val"
                else:
                    kind = "train"
                lengths[len(password)] += 1
                digest = hashlib.sha256(password.encode("ascii")).hexdigest()[:16]
                handles[kind].write(f"{digest}\t{count_s}\t{password}\n")
    finally:
        for fh in handles.values():
            fh.close()

    out = {}
    for kind in ("val", "test"):
        cap = val_cap if kind == "val" else test_cap
        dest = tmp_dir / f"{kind}.txt"
        rows = []
        with pools[kind].open(encoding="ascii") as fin:
            for line in fin:
                digest, count_s, password = line.rstrip("\n").split("\t")
                rows.append((digest, int(count_s), password))
        weights = np.asarray([row[1] for row in rows], dtype=np.float64)
        rng = np.random.default_rng(20261206 + (0 if kind == "val" else 1))
        take = min(cap, len(rows))
        chosen = rng.choice(len(rows), size=take, replace=False, p=weights / weights.sum())
        selected = sorted(rows[i] for i in chosen)
        with dest.open("w", encoding="ascii", newline="\n") as fout:
            for _, _, password in selected:
                fout.write(password + "\n")
        out[kind] = sum(1 for _ in dest.open(encoding="ascii"))
        pools[kind] = dest

    train_dest = tmp_dir / "train.txt"
    freq_dest = tmp_dir / "freq.tsv"
    ordered = tmp_dir / "train_sorted.tsv"
    q = shlex.quote
    shell(
        f"sort -t$'\\t' -k2,2nr -k1,1 -o {q(str(ordered))} {q(str(pools['train']))}",
        tmp_dir,
    )
    shell(
        f"head -n {train_cap} {q(str(ordered))} "
        f"| awk -F'\\t' -v t={q(str(train_dest))} -v f={q(str(freq_dest))} "
        f"'{{print $3 > t; print $2\"\\t\"$3 > f}}'",
        tmp_dir,
    )
    out["train"] = sum(1 for _ in train_dest.open(encoding="ascii"))
    out["freq"] = sum(1 for _ in freq_dest.open(encoding="ascii"))
    out["length_histogram"] = {str(k): v for k, v in sorted(lengths.items())}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=ROOT / "data" / "sources.json")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "build")
    parser.add_argument("--train-cap", type=int, default=1_000_000)
    parser.add_argument("--val-cap", type=int, default=10_000)
    parser.add_argument("--test-cap", type=int, default=10_000)
    args = parser.parse_args()

    spec = json.loads(args.sources.read_text())
    raw = ROOT / "data" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)

    verified = []
    for source in spec["sources"]:
        archive = fetch(source, raw)
        verified.append(
            {
                "name": source["name"],
                "role": source["role"],
                "origin": source["origin"],
                "url": source["url"],
                "sha256": source["sha256"],
            }
        )
        if source.get("archive"):
            source["_path"] = str(extract(archive, source["archive"], raw / "rockyou.txt"))
        else:
            source["_path"] = str(archive)

    rockyou = next(s for s in spec["sources"] if s["name"] == "rockyou")
    counts_path = args.out / "counts.tsv"
    stats = stream_filter(
        Path(rockyou["_path"]), counts_path, withcount=bool(rockyou.get("withcount"))
    )
    unique = sum(1 for _ in counts_path.open(encoding="ascii"))
    splits = split_counts(
        counts_path,
        args.out,
        val_buckets=range(90, 95),
        test_buckets=range(95, 100),
        val_cap=args.val_cap,
        test_cap=args.test_cap,
        train_cap=args.train_cap,
    )

    for name in ("train", "val", "test", "freq"):
        src = args.out / f"{name}.txt" if name != "freq" else args.out / "freq.tsv"
        print(f"{name}: {sum(1 for _ in src.open(encoding='ascii')):,} lines")

    manifest = {
        "sources": verified,
        "filter": {
            "min_len": 4,
            "max_len": 32,
            "ascii": [33, 126],
            "drop": ["colon separator", "email-shaped", "ipv4", "md5/sha1/sha256 hex"],
        },
        "split": {
            "rule": "sha256(password)[:8] mod 100; train 0..89, val 90..94, test 95..99; val/test sampled by frequency inside the bucket",
            "train": [0, 90],
            "val": [90, 95],
            "test": [95, 100],
            "caps": {
                "train": args.train_cap,
                "val": args.val_cap,
                "test": args.test_cap,
            },
        },
        "counts": {
            "source_lines": stats["lines"],
            "kept_lines": stats["kept"],
            "dropped_lines": stats["dropped"],
            "unique": unique,
            **splits,
        },
        "vocab": vocab_payload(),
        "outputs": {
            name: {
                "sha256": sha256_file(args.out / f"{name}.txt"),
                "lines": sum(1 for _ in (args.out / f"{name}.txt").open(encoding="ascii")),
            }
            for name in ("train", "val", "test")
        },
    }
    (args.out / "dataset.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"wrote {args.out / 'dataset.json'}")


if __name__ == "__main__":
    main()
