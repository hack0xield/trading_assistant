"""Run IDs: ULIDs, 48-bit Unix ms then 80 random bits, Crockford base32 (`main-spec` D-9)."""

from __future__ import annotations

import os
import time

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid(ms: int, rand: bytes) -> str:
    """26 characters; IDs sort by time."""
    if not 0 <= ms < 1 << 48 or len(rand) != 10:
        raise ValueError("a ULID needs 0 <= ms < 2^48 and 10 random bytes")
    n = (ms << 80) | int.from_bytes(rand, "big")
    return "".join(ALPHABET[(n >> (5 * (25 - i))) & 31] for i in range(26))


def is_run_id(s: str) -> bool:
    """26 characters of the alphabet, upper case: the only IDs that may reach a path
    (B1-minimal-chart AC-17)."""
    return len(s) == 26 and all(c in ALPHABET for c in s)


def new_run_id() -> str:
    return ulid(time.time_ns() // 1_000_000, os.urandom(10))
