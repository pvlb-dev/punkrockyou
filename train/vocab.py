"""Vocabulary shared by data, training, export and the browser.

``PAD`` is 0, the 29 length tokens are 1..29, and the 94 printable ASCII
characters are 30..123. A document is the length token followed by the
password characters; padding is never scored.
"""

from __future__ import annotations

PAD_ID = 0
LEN_TOKENS = list(range(4, 33))
FIRST_LEN_ID = 1
CHARS = "".join(chr(c) for c in range(33, 127))
FIRST_CHAR_ID = FIRST_LEN_ID + len(LEN_TOKENS)

VOCAB = ["<pad>"] + [f"<L{n}>" for n in LEN_TOKENS] + list(CHARS)
VOCAB_SIZE = len(VOCAB)
CHAR_TO_ID = {ch: FIRST_CHAR_ID + i for i, ch in enumerate(CHARS)}
ID_TO_CHAR = {i: ch for ch, i in CHAR_TO_ID.items()}


def length_token_id(length: int) -> int:
    if not (LEN_TOKENS[0] <= length <= LEN_TOKENS[-1]):
        raise ValueError(f"length {length} outside 4..32")
    return FIRST_LEN_ID + (length - LEN_TOKENS[0])


def encode_password(password: str) -> list[int]:
    """``[<L>] + char ids``. Raises on anything the model cannot score."""
    if not (LEN_TOKENS[0] <= len(password) <= LEN_TOKENS[-1]):
        raise ValueError(f"length {len(password)} outside 4..32")
    ids = [length_token_id(len(password))]
    for ch in password:
        try:
            ids.append(CHAR_TO_ID[ch])
        except KeyError as exc:
            raise ValueError(f"character {ch!r} outside the vocab") from exc
    return ids


def decode_ids(ids: list[int]) -> str:
    return "".join(ID_TO_CHAR[i] for i in ids if i in ID_TO_CHAR)


def vocab_payload() -> dict:
    return {
        "pad": PAD_ID,
        "len_tokens": [{"length": n, "id": length_token_id(n)} for n in LEN_TOKENS],
        "chars": CHARS,
        "first_char_id": FIRST_CHAR_ID,
        "size": VOCAB_SIZE,
    }
