"""The password filter: one place, so tests and the build cannot disagree.

A line survives only if it looks like a password and nothing else:

- decodes as latin-1, and every character is printable ASCII (33-126)
- is between ``MIN_LEN`` and ``MAX_LEN`` characters
- contains no ``:`` (dump separator) and is not an e-mail address
- is not an IPv4 address
- is not a 32/40/64 character MD5/SHA1/SHA256 hex digest

Lines that are usernames cannot be told apart from passwords in a password
list, which is exactly why the sources are password-only to begin with.
"""

from __future__ import annotations

import re

MIN_LEN = 4
MAX_LEN = 32
PRINTABLE = frozenset(chr(c) for c in range(33, 127))

HEX_DIGEST = re.compile(r"\A(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")
IPV4 = re.compile(r"\A\d{1,3}(?:\.\d{1,3}){3}\Z")
EMAIL = re.compile(r"\A[^@\s]+@[^@\s]+\.[^@\s]+\Z")


def filter_line(line: str | bytes) -> str | None:
    """Return the cleaned password, or ``None`` if the line is not kept."""
    if isinstance(line, bytes):
        line = line.decode("latin-1")
    line = line.rstrip("\r\n")

    if not (MIN_LEN <= len(line) <= MAX_LEN):
        return None
    if not all(ch in PRINTABLE for ch in line):
        return None
    if ":" in line or EMAIL.match(line):
        return None
    if IPV4.match(line) or HEX_DIGEST.match(line):
        return None
    return line


def split_bucket(password: str, buckets: int = 100) -> int:
    """Stable split bucket from the password alone, so splits cannot leak."""
    import hashlib

    digest = hashlib.sha256(password.encode("ascii")).hexdigest()
    return int(digest[:8], 16) % buckets
