"""Length-conditioned beam search: the model's top guesses per length.

The beam width equals the requested candidate count, so the produced list is
the model's top-K under beam search. One length at a time keeps the recurrent
state (width x layers x heads x head_size^2) inside a few hundred MB.
"""

from __future__ import annotations

import math

import torch

from train.vocab import CHAR_TO_ID, CHARS, FIRST_CHAR_ID, ID_TO_CHAR, length_token_id


@torch.no_grad()
def beam_candidates(
    model,
    length: int,
    k: int,
    device: torch.device | str = "cpu",
) -> tuple[list[str], list[float]]:
    """Return up to ``k`` passwords of exactly ``length``, best first."""
    model.eval()
    device = torch.device(device)
    vocab = model.config.vocab_size
    first_allowed = FIRST_CHAR_ID
    last_allowed = FIRST_CHAR_ID + len(CHARS)  # exclusive

    states = model.init_states(1, device)
    logits, states = model.step(
        torch.tensor([[length_token_id(length)]], dtype=torch.long, device=device),
        states,
        0,
    )
    logits = logits[:, -1, :]
    prefixes: list[list[int]] = [[length_token_id(length)]]
    logps = torch.zeros(1, device=device)

    for pos in range(1, length + 1):
        lp = torch.log_softmax(logits.float(), dim=-1)
        lp[:, :first_allowed] = -math.inf
        lp[:, last_allowed:] = -math.inf
        scores = logps[:, None] + lp
        flat = scores.reshape(-1)
        kk = min(k, flat.numel())
        topv, topi = torch.topk(flat, kk)
        parents = (topi // vocab).tolist()
        tokens = (topi % vocab).tolist()
        prefixes = [prefixes[p] + [t] for p, t in zip(parents, tokens)]
        logps = topv
        if pos == length:
            break
        sel = torch.tensor(parents, dtype=torch.long, device=device)
        sel_states = [s.index_select(0, sel) for s in states]
        logits, states = model.step(
            torch.tensor(tokens, dtype=torch.long, device=device).unsqueeze(1),
            sel_states,
            pos,
        )
        logits = logits[:, -1, :]

    passwords = [
        "".join(ID_TO_CHAR[t] for t in prefix[1:]) for prefix in prefixes
    ]
    return passwords, logps.tolist()


def beam_many(model, lengths: range, k_for, device: torch.device | str = "cpu"):
    """Yield ``(length, passwords, logps)`` one length at a time."""
    for length in lengths:
        passwords, logps = beam_candidates(model, length, k_for(length), device=device)
        yield length, passwords, logps
