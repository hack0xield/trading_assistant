"""The Web Push sender (A3-push AC-19, AC-21, spec 7.2)."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from assistant.adapters import webpush
from assistant.adapters.webpush import WebPushSender, encrypt, new_push_keys, vapid_header
from assistant.app.ports import PushFailed
from assistant.domain.push import PushKeys, PushSubscription, from_base64url

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/secret-id"
# The example of RFC 8291, section 5 and Appendix A
RFC_SUB = PushSubscription(
    ENDPOINT,
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
    "BTBZMqHH6r4Tts7J_aSIgg",
)
RFC_SERVER_KEY = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
RFC_SALT = "DGv6ra1nlYgDCS1FRnbzlw"
RFC_PLAINTEXT = b"When I grow up, I want to be a watermelon"
RFC_BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmY"
    "WAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexS"
    "gSxsj_Qulcy4a-fN"
)


def private_key(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(from_base64url(text)), ec.SECP256R1())


def claims(header: str, keys: PushKeys) -> dict:
    """The token's claims, once its signature is checked with the key the header names."""
    scheme, _, rest = header.partition(" ")
    fields = dict(field.split("=", 1) for field in rest.split(", "))
    assert scheme == "vapid"
    assert fields["k"] == keys.public_key
    signed, _, signature = fields["t"].rpartition(".")
    raw = from_base64url(signature)
    assert len(raw) == 64
    public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), from_base64url(fields["k"])
    )
    der = encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:]))
    public.verify(der, signed.encode(), ec.ECDSA(hashes.SHA256()))
    head, _, body = signed.partition(".")
    assert json.loads(from_base64url(head)) == {"typ": "JWT", "alg": "ES256"}
    return json.loads(from_base64url(body))


def send(handler: Callable, sub: PushSubscription = RFC_SUB) -> int:
    sender = WebPushSender(new_push_keys(), None, lambda: NOW, httpx.MockTransport(handler))
    return asyncio.run(sender.send(sub, b"hello"))


def test_the_rfc_example_is_encrypted_byte_for_byte() -> None:
    body = encrypt(
        RFC_PLAINTEXT,
        RFC_SUB,
        salt=from_base64url(RFC_SALT),
        server_key=private_key(RFC_SERVER_KEY),
    )

    assert body == from_base64url(RFC_BODY)


def test_each_push_has_its_own_salt_and_server_key() -> None:
    one, other = encrypt(b"x", RFC_SUB), encrypt(b"x", RFC_SUB)

    assert one[:16] != other[:16]
    assert one[21:86] != other[21:86]


def test_a_new_key_pair_belongs_together() -> None:
    keys = new_push_keys()
    public = private_key(keys.private_key).public_key().public_numbers()

    assert from_base64url(keys.public_key) == (
        b"\x04" + public.x.to_bytes(32) + public.y.to_bytes(32)
    )
    assert new_push_keys() != keys


@pytest.mark.parametrize(
    ("subject", "named"), [(None, {}), ("https://chat.example", {"sub": "https://chat.example"})]
)
def test_the_token_is_signed_for_the_push_service_for_an_hour(
    subject: str | None, named: dict
) -> None:
    keys = new_push_keys()

    assert claims(vapid_header(ENDPOINT, keys, subject, NOW), keys) == {
        "aud": "https://fcm.googleapis.com",
        "exp": int(NOW.timestamp()) + 3600,
        **named,
    }


def test_pu_ac19_a_push_is_kept_24_hours_and_sent_encrypted() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201)

    keys = new_push_keys()
    sender = WebPushSender(keys, None, lambda: NOW, httpx.MockTransport(answer))

    assert asyncio.run(sender.send(RFC_SUB, b"hello")) == 201
    [request] = seen
    assert (request.method, str(request.url)) == ("POST", ENDPOINT)
    assert request.headers["TTL"] == "86400"
    assert request.headers["Content-Encoding"] == "aes128gcm"
    assert claims(request.headers["Authorization"], keys)["aud"] == "https://fcm.googleapis.com"
    # The header, then the text, its end mark and the 16-byte tag
    assert len(request.content) == 86 + len(b"hello") + 1 + 16
    assert b"hello" not in request.content


@pytest.mark.parametrize("status", [302, 410, 500])
def test_an_error_or_a_redirect_is_returned_as_its_status(status: int) -> None:
    calls = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, headers={"Location": "https://example.com/"})

    assert send(answer) == status
    assert len(calls) == 1


def test_pu_ac21_no_answer_in_time_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    assert webpush.TIMEOUT_S == 10
    monkeypatch.setattr(webpush, "TIMEOUT_S", 0.01)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError

    with pytest.raises(PushFailed) as failed:
        send(hang)
    assert failed.value.reason == "no answer within 0.01 s"


def test_pu_ac21_a_failed_connection_is_named_without_the_endpoint() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    with pytest.raises(PushFailed) as failed:
        send(refuse)
    assert failed.value.reason == "the connection failed: ConnectError"


def test_pu_ac21_keys_that_are_no_point_of_the_curve_fail_the_push() -> None:
    bad = PushSubscription(ENDPOINT, "BA" + "A" * 85, RFC_SUB.auth)

    with pytest.raises(PushFailed) as failed:
        send(lambda request: httpx.Response(201), bad)
    assert failed.value.reason == "the subscription's keys are not valid"
