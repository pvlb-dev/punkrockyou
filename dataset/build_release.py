"""Assemble the public release: three single-column CSV files plus hashes.

    UV_CACHE_DIR=.uv-cache uv run python -m dataset.build_release

The release is the filtered data the model was trained on, with the same
splits. Passwords only: no usernames, e-mails, IPs or counts.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "data" / "build"
DIST = ROOT / "dataset" / "dist"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv(src: Path, dst: Path) -> int:
    n = 0
    with src.open("r", encoding="ascii") as fin, dst.open("w", encoding="ascii", newline="\n") as fout:
        fout.write("password\n")
        for line in fin:
            fout.write(line)
            n += 1
    return n


def main() -> None:
    manifest = json.loads((BUILD / "dataset.json").read_text())
    DIST.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split in ("train", "val", "test"):
        dst = DIST / f"passwords_{split}.csv"
        counts[split] = write_csv(BUILD / f"{split}.txt", dst)
        print(f"{dst.name}: {counts[split]:,} rows")
    shutil.copyfile(ROOT / "docs" / "dataset-card.md", DIST / "README.md")
    shutil.copyfile(ROOT / "dataset" / "dataset-metadata.template.json", DIST / "dataset-metadata.json")

    sums = []
    for path in sorted(DIST.glob("*")):
        if path.name == "SHA256SUMS":
            continue
        sums.append(f"{sha256(path)}  {path.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    (DIST / "release.json").write_text(
        json.dumps(
            {
                "counts": counts,
                "sources": manifest["sources"],
                "filter": manifest["filter"],
                "split": manifest["split"],
                "built_from_sha256": {
                    split: manifest["outputs"][split]["sha256"] for split in ("train", "val", "test")
                },
            },
            indent=2,
        )
        + "\n"
    )
    print(f"release in {DIST} ({sum(p.stat().st_size for p in DIST.glob('*')) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
