"""Sends a push notification to a browser's push service (`A3-push` D-1): Web Push (RFC 8030)
with the payload encrypted for the browser (RFC 8291, RFC 8188) and the service identified by
its key pair (VAPID, RFC 8292)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import cached_property
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from assistant.app.ports import PushFailed
from assistant.domain.push import PushKeys, PushSubscription, from_base64url, to_base64url

TTL_S = 24 * 60 * 60  # how long the push service keeps an undelivered push (AC-19)
TIMEOUT_S = 10  # for the whole request (AC-21)
TOKEN_LIFE = timedelta(hours=1)
RECORD_SIZE = 4096

# `httpx` logs each request's URL, here a subscription's endpoint, at INFO (AC-22).
logging.getLogger("httpx").setLevel(logging.WARNING)


def new_push_keys() -> PushKeys:
    key = ec.generate_private_key(ec.SECP256R1())
    number = key.private_numbers().private_value.to_bytes(32)
    return PushKeys(to_base64url(number), to_base64url(_point(key.public_key())))


def encrypt(
    payload: bytes,
    sub: PushSubscription,
    *,
    salt: bytes | None = None,
    server_key: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """The `aes128gcm` body, one record; `ValueError` when the subscription's keys are not
    valid. `salt` and `server_key` are new for each push, and given only in tests."""
    salt = os.urandom(16) if salt is None else salt
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    browser_point = from_base64url(sub.p256dh)
    browser_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), browser_point)
    server_point = _point(server_key.public_key())

    # RFC 8291 3.3 and 3.4, then RFC 8188 2.2 and 2.3
    shared = server_key.exchange(ec.ECDH(), browser_key)
    info = b"WebPush: info\0" + browser_point + server_point
    secret = _hkdf(from_base64url(sub.auth), shared, info, 32)
    key = _hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)

    header = salt + RECORD_SIZE.to_bytes(4) + len(server_point).to_bytes(1) + server_point
    # 0x02 ends the last record
    return header + AESGCM(key).encrypt(nonce, payload + b"\x02", None)


def vapid_header(endpoint: str, keys: PushKeys, subject: str | None, now: datetime) -> str:
    """The `Authorization` value; its token is good for the endpoint's push service only."""
    url = urlsplit(endpoint)
    claims: dict[str, str | int] = {
        "aud": f"{url.scheme}://{url.netloc}",
        "exp": int((now + TOKEN_LIFE).timestamp()),
    }
    if subject is not None:
        claims["sub"] = subject
    signed = f"{_json({'typ': 'JWT', 'alg': 'ES256'})}.{_json(claims)}"
    number = int.from_bytes(from_base64url(keys.private_key))
    signature = ec.derive_private_key(number, ec.SECP256R1()).sign(
        signed.encode(), ec.ECDSA(hashes.SHA256())
    )
    r, s = decode_dss_signature(signature)
    token = f"{signed}.{to_base64url(r.to_bytes(32) + s.to_bytes(32))}"
    return f"vapid t={token}, k={keys.public_key}"


class WebPushSender:
    """Satisfies `PushSender`. `subject` is the contact a push service sees, if any."""

    def __init__(
        self,
        keys: PushKeys,
        subject: str | None,
        now: Callable[[], datetime],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._keys = keys
        self._subject = subject
        self._now = now
        self._transport = transport

    @cached_property
    def _http(self) -> httpx.AsyncClient:
        # Made at the first push: loading the root certificates takes about 20 ms
        return httpx.AsyncClient(transport=self._transport, timeout=TIMEOUT_S)

    async def send(self, sub: PushSubscription, payload: bytes) -> int:
        try:
            body = encrypt(payload, sub)
        except ValueError:
            raise PushFailed("the subscription's keys are not valid") from None
        headers = {
            "TTL": str(TTL_S),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "Authorization": vapid_header(sub.endpoint, self._keys, self._subject, self._now()),
        }
        # No `httpx` exception's text: it may hold the endpoint
        try:
            async with (
                asyncio.timeout(TIMEOUT_S),  # `httpx` limits each step, not the whole
                self._http.stream("POST", sub.endpoint, content=body, headers=headers) as response,
            ):
                return response.status_code
        except (TimeoutError, httpx.TimeoutException):
            raise PushFailed(f"no answer within {TIMEOUT_S} s") from None
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise PushFailed(f"the connection failed: {type(e).__name__}") from None


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def _json(value: dict[str, str | int]) -> str:
    return to_base64url(json.dumps(value, separators=(",", ":")).encode())
