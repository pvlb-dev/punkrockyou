"""Train the password RAT with a document-level, length-conditioned loop.

    UV_CACHE_DIR=.uv-cache uv run python -m train.train -c train/config.yaml
    UV_CACHE_DIR=.uv-cache uv run python -m train.train -c train/config.yaml --smoke 300

The model comes from ``tardits``; only the data loop, the masked loss and the
best-checkpoint policy are local. CPU only: 3 torch threads by default.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
import yaml

from tardits.models import ModelConfig, build_model

from train.data import IGNORE_INDEX, PasswordDocs
from train.vocab import VOCAB_SIZE

ROOT = Path(__file__).resolve().parents[1]


def real_params(model) -> int:
    return sum(p.numel() * (2 if p.is_complex() else 1) for p in model.parameters())


def cap_gamma(model: torch.nn.Module, cap: float) -> None:
    """Project |gamma| onto the unit ball so the recurrence cannot become a gain."""
    if cap <= 0:
        return
    with torch.no_grad():
        for module in model.modules():
            gamma = getattr(module, "gamma", None)
            if not isinstance(gamma, torch.nn.Parameter):
                continue
            norm = torch.linalg.vector_norm(gamma, dim=-1, keepdim=True)
            scale = torch.clamp(norm, max=cap) / norm.clamp(min=1e-8)
            gamma.mul_(scale)


@torch.no_grad()
def evaluate(model, docs: PasswordDocs, n_batches: int, batch_size: int) -> float:
    """Validation bits per character over a fixed set of batches."""
    model.eval()
    total_nll = 0.0
    total_tokens = 0
    for batch in docs.fixed_batches(n_batches, batch_size):
        x = torch.from_numpy(batch.x)
        y = torch.from_numpy(batch.y)
        logits, _ = model(x)
        nll = F.cross_entropy(
            logits.reshape(-1, logits.shape[-1]),
            y.reshape(-1),
            ignore_index=IGNORE_INDEX,
            reduction="sum",
        )
        total_nll += float(nll)
        total_tokens += int((y.reshape(-1) != IGNORE_INDEX).sum())
    model.train()
    return total_nll / max(total_tokens, 1) / math.log(2.0)


def lr_at(step: int, total: int, base: float, warmup_frac: float) -> float:
    warmup = max(1, int(total * warmup_frac))
    if step < warmup:
        return base * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    return base * 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-c", "--config", type=Path, default=ROOT / "train" / "config.yaml")
    parser.add_argument("--smoke", type=int, default=0, help="override max_iters for a timing run")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--init", type=Path, default=None, help="warm-start from a checkpoint")
    args = parser.parse_args()

    cfg = yaml.safe_load(args.config.read_text())
    model_cfg = dict(cfg["model"])
    arch = model_cfg.pop("arch", "rat")
    trainer_cfg = dict(cfg["trainer"])
    data_cfg = dict(cfg["data"])

    seed = int(cfg.get("seed", 1337))
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    torch.set_num_threads(int(cfg.get("threads", 3)))

    out_dir = Path(args.out or trainer_cfg["checkpoint_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    modelconf = ModelConfig(vocab_size=VOCAB_SIZE, **model_cfg)
    model = build_model(arch, modelconf)
    if args.init:
        init = torch.load(args.init, map_location="cpu", weights_only=False)
        model.load_state_dict(init["model_state_dict"])
        print(f"initialised from {args.init}")
    print(f"model: {type(model).__name__} {real_params(model):,} params")

    block = int(modelconf.block_size)
    train_docs = PasswordDocs(
        ROOT / data_cfg["train"],
        block_size=block,
        count_cap=int(data_cfg.get("count_cap", 100)),
        max_docs=int(data_cfg.get("max_docs", 1_000_000)),
        weighted=True,
    )
    val_docs = PasswordDocs(ROOT / data_cfg["val"], block_size=block)
    print(f"docs: {train_docs.n:,} train, {val_docs.n:,} val")

    max_iters = int(args.smoke or trainer_cfg["max_iters"])
    batch_size = int(trainer_cfg["batch_size"])
    eval_interval = int(trainer_cfg["eval_interval"])
    eval_batches = int(trainer_cfg.get("eval_batches", 32))
    base_lr = float(trainer_cfg["learning_rate"])
    gamma_max = float(trainer_cfg.get("gamma_max", 1.0))
    grad_clip = float(trainer_cfg.get("grad_clip", 1.0))
    warmup_frac = float(trainer_cfg.get("warmup_frac", 0.05))

    optimizer = torch.optim.AdamW(
        model.parameters(), lr=base_lr, weight_decay=float(trainer_cfg["weight_decay"])
    )

    best_bpc = float("inf")
    history = []
    step = 0
    t0 = time.time()
    model.train()
    while step < max_iters:
        lr = lr_at(step, max_iters, base_lr, warmup_frac)
        for group in optimizer.param_groups:
            group["lr"] = lr

        batch = train_docs.sample_batch(rng, batch_size)
        x = torch.from_numpy(batch.x)
        y = torch.from_numpy(batch.y)
        logits, _ = model(x)
        loss = F.cross_entropy(
            logits.reshape(-1, logits.shape[-1]),
            y.reshape(-1),
            ignore_index=IGNORE_INDEX,
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        if grad_clip > 0:
            torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
        optimizer.step()
        cap_gamma(model, gamma_max)
        step += 1

        if step % 50 == 0:
            elapsed = time.time() - t0
            print(
                f"step {step:>6}/{max_iters}  loss {loss.item():.4f}  "
                f"lr {lr:.2e}  {elapsed / step:.3f}s/step",
                flush=True,
            )

        if step % eval_interval == 0 or step == max_iters:
            val_bpc = evaluate(model, val_docs, eval_batches, batch_size)
            record = {
                "step": step,
                "loss": loss.item(),
                "val_bpc": val_bpc,
                "lr": lr,
                "seconds": round(time.time() - t0, 1),
            }
            history.append(record)
            print(f"eval {record}", flush=True)
            if val_bpc < best_bpc:
                best_bpc = val_bpc
                model.save_checkpoint(str(out_dir / "best.pt"))
                (out_dir / "best.json").write_text(json.dumps(record, indent=2) + "\n")
            model.train()

    model.save_checkpoint(str(out_dir / "last.pt"))
    metrics = {
        "model": {**model_cfg, "arch": arch, "vocab_size": VOCAB_SIZE},
        "trainer": trainer_cfg,
        "data": data_cfg,
        "seed": seed,
        "params": real_params(model),
        "max_iters": max_iters,
        "best_val_bpc": best_bpc,
        "wall_seconds": round(time.time() - t0, 1),
        "history": history,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(f"done: best val bpc {best_bpc:.4f} in {metrics['wall_seconds']}s -> {out_dir}")


if __name__ == "__main__":
    main()
