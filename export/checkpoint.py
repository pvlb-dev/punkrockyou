"""Load a tardits RAT checkpoint and describe its tensors for the exporter."""

from __future__ import annotations

import torch

from tardits.models import build_model


def load_model(path: str, device: str = "cpu"):
    ckpt = torch.load(path, map_location=device, weights_only=False)
    cfg = ckpt["config"]
    model = build_model("rat", cfg)
    model.load_state_dict(ckpt["model_state_dict"])
    model.to(device).eval()
    return model, cfg


def tensor_specs(model) -> list[dict]:
    """Name, source key and layout of every tensor the browser needs."""
    cfg = model.config
    d = cfg.n_embd
    nh = cfg.n_head
    hs = d // nh
    specs: list[dict] = [
        {"name": "embed", "key": "token_embedding.weight", "kind": "complex", "rows": cfg.vocab_size},
    ]
    for i in range(cfg.n_layer):
        base = f"blocks.{i}"
        for proj, name in (
            ("q_proj", "q"),
            ("k_proj", "k"),
            ("v_proj", "v"),
            ("out_proj", "o"),
        ):
            specs.append(
                {"name": f"b{i}.{name}.w", "key": f"{base}.sa.{proj}.linear.weight",
                 "kind": "complex_matrix", "rows": d}
            )
            specs.append(
                {"name": f"b{i}.{name}.b", "key": f"{base}.sa.{proj}.linear.bias",
                 "kind": "complex_vector", "rows": d}
            )
        for w in ("w1", "w2", "w3"):
            specs.append(
                {"name": f"b{i}.{w}.w", "key": f"{base}.sail.{w}.linear.weight",
                 "kind": "complex_matrix", "rows": d}
            )
            specs.append(
                {"name": f"b{i}.{w}.b", "key": f"{base}.sail.{w}.linear.bias",
                 "kind": "complex_vector", "rows": d}
            )
        specs.append(
            {"name": f"b{i}.gamma", "key": f"{base}.sa.gamma", "kind": "gamma",
             "rows": nh * hs * hs}
        )
        specs.append(
            {"name": f"b{i}.ln1", "key": f"{base}.ln1.weight", "kind": "real"}
        )
        specs.append(
            {"name": f"b{i}.ln2", "key": f"{base}.ln2.weight", "kind": "real"}
        )
    specs.append({"name": "ln_f", "key": "ln_f.weight", "kind": "real"})
    specs.append(
        {"name": "lm_head", "key": "lm_head.lin.weight", "kind": "real_matrix",
         "rows": cfg.vocab_size}
    )
    return specs


def tensor_real_values(sd: dict, spec: dict):
    """Return a float32 numpy array in the browser's interleaved layout."""
    t = sd[spec["key"]].detach().cpu()
    kind = spec["kind"]
    if kind in ("complex", "complex_matrix", "complex_vector"):
        arr = torch.view_as_real(t).reshape(t.shape[0], -1)
        return arr.float().numpy()
    if kind == "gamma":
        return torch.view_as_real(t).reshape(-1).float().numpy()
    if kind == "real_matrix":
        return t.float().reshape(t.shape[0], -1).numpy()
    return t.float().reshape(-1).numpy()


def real_values_to_tensor(spec: dict, values, like):
    """Rebuild the original dtype/shape from the browser layout (for parity)."""
    kind = spec["kind"]
    if kind in ("gamma", "complex", "complex_matrix", "complex_vector"):
        vals = torch.from_numpy(values).float().reshape(*like.shape, 2)
        return torch.view_as_complex(vals.contiguous())
    return torch.from_numpy(values).float().reshape(like.shape)
