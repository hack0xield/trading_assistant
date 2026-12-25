"""Passwords as salted scrypt hashes (spec 7.1). The caller passes the random salt in. A hash
names its own cost, so the cost can rise without breaking the stored ones."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

SALT_BYTES = 16


@dataclass(frozen=True)
class Scrypt:
    """The defaults are one of OWASP's scrypt settings (16 MiB of memory per hash)."""

    n: int = 2**14
    r: int = 8
    p: int = 5

    def hash(self, password: str, salt: bytes) -> str:
        key = _key(password, salt, self.n, self.r, self.p)
        return f"scrypt${self.n}${self.r}${self.p}${salt.hex()}${key.hex()}"

    def verify(self, password: str, hashed: str | None) -> bool:
        """Without a hash it is False after the same work, so that the time a login takes does
        not tell whether the trader exists (AC-6). A hash in another form is False too."""
        if hashed is None:
            _key(password, bytes(SALT_BYTES), self.n, self.r, self.p)
            return False
        try:
            name, n, r, p, salt, key = hashed.split("$")
            if name != "scrypt":
                return False
            given = _key(password, bytes.fromhex(salt), int(n), int(r), int(p))
            return hmac.compare_digest(given, bytes.fromhex(key))
        except (ValueError, TypeError, OverflowError):  # malformed, or a cost scrypt refuses
            return False


def _key(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    raw = password.encode("utf-8", "surrogatepass")
    return hashlib.scrypt(raw, salt=salt, n=n, r=r, p=p)
