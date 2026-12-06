import json
from pathlib import Path

import pytest

from data.filter import filter_line, split_bucket
from data.build import split_counts
from train.vocab import (
    CHAR_TO_ID,
    LEN_TOKENS,
    VOCAB_SIZE,
    decode_ids,
    encode_password,
    length_token_id,
    vocab_payload,
)


@pytest.mark.parametrize(
    "line",
    [
        "password",
        "P@ssw0rd!",
        "123456",
        "abcd",
        "x" * 32,
        "~!@#$%^&*()_+",  # no colon, all printable
        b"latin1-ascii\n",
    ],
)
def test_filter_keeps_real_passwords(line):
    kept = filter_line(line)
    assert kept is not None
    assert 4 <= len(kept) <= 32


@pytest.mark.parametrize(
    "line",
    [
        "abc",  # too short
        "x" * 33,  # too long
        "pass word",  # space
        "pa:ss",  # dump separator
        "a@b",  # too short anyway, but the e-mail rule
        "user@example.com",
        "192.168.1.1",  # IPv4
        "5f4dcc3b5aa765d61d8327deb882cf99",  # md5
        "a" * 40,
        "b" * 64,
        "päss",  # non-ASCII
        "",
        "pässword1",
    ],
)
def test_filter_drops_non_passwords(line):
    assert filter_line(line) is None


def test_split_is_stable_and_in_range():
    for pw in ("password", "123456", "P@ssw0rd!", "qwertyuiop"):
        bucket = split_bucket(pw)
        assert 0 <= bucket < 100
        assert split_bucket(pw) == bucket


def test_split_counts_tiny_counts_file(tmp_path):
    counts = tmp_path / "counts.tsv"
    lines = []
    for i in range(400):
        pw = f"pw{i:04d}"
        lines.append(f"{1000 - i}\t{pw}")
    counts.write_text("\n".join(lines) + "\n", encoding="ascii")

    out = split_counts(
        counts,
        tmp_path,
        val_buckets=range(90, 95),
        test_buckets=range(95, 100),
        val_cap=20,
        test_cap=20,
        train_cap=100,
    )
    val = (tmp_path / "val.txt").read_text(encoding="ascii").split()
    test = (tmp_path / "test.txt").read_text(encoding="ascii").split()
    train = (tmp_path / "train.txt").read_text(encoding="ascii").split()
    assert out["val"] == len(val)
    assert out["test"] == len(test)
    assert out["train"] == len(train) == 100
    assert 0 < len(val) <= 20
    assert 0 < len(test) <= 20
    assert set(val).isdisjoint(test)
    assert set(train).isdisjoint(val)
    assert set(train).isdisjoint(test)
    freq = (tmp_path / "freq.tsv").read_text(encoding="ascii").splitlines()
    assert len(freq) == 100
    assert freq[0].split("\t")[0] == "1000"


def test_vocab_layout():
    assert VOCAB_SIZE == 1 + len(LEN_TOKENS) + 94
    assert len(CHAR_TO_ID) == 94
    ids = encode_password("password")
    assert ids[0] == length_token_id(8)
    assert decode_ids(ids[1:]) == "password"
    payload = vocab_payload()
    assert payload["pad"] == 0
    assert payload["len_tokens"][0]["id"] == 1
    assert payload["len_tokens"][-1]["id"] == 29


def test_vocab_rejects():
    with pytest.raises(ValueError):
        encode_password("abc")
    with pytest.raises(ValueError):
        encode_password("pässword")
