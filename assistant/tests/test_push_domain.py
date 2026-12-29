"""The text of a notification and the subscriptions the service takes (A3-push AC-14, AC-23)."""

import pytest

from assistant.domain.push import (
    PushKeys,
    PushSubscription,
    accepted,
    notification,
    to_base64url,
)

POINT = to_base64url(b"\x04" + bytes(64))
AUTH = to_base64url(bytes(16))
FCM = "https://fcm.googleapis.com/fcm/send/abc:DEF_-1"


def body(*texts: str) -> str:
    return notification("Chat", [{"type": "text", "text": t} for t in texts])["body"]


def test_pu_ac14_the_title_is_the_chats_and_the_body_the_messages_text() -> None:
    parts = [
        {"type": "thinking", "text": "hidden"},
        {"type": "text", "text": "First."},
        {"type": "text", "text": "Second."},
    ]

    assert notification("News *warnings*", parts) == {
        "title": "News *warnings*",
        "body": "First. Second.",
    }


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("## Morning brief ##\n\n**EURUSD**  is\n_flat_", "Morning brief EURUSD is flat"),
        ("***both*** and **bold *inner* text** ~~old~~", "both and bold inner text old"),
        ("- one\n* two\n  + [x] three\n1. four", "one two three 1. four"),
        ("> quoted\n> > twice\n\n---\n\nend", "quoted twice end"),
        ("Title\n=====\ntext", "Title text"),
        ("| Pair | Loss |\n|:---|---:|\n| `EURUSD` | -2.5% |", "Pair Loss EURUSD -2.5%"),
        ("Pair | Loss\n--- | ---\nEURUSD | -2.5%\n\na | b", "Pair Loss EURUSD -2.5% a | b"),
        ("> Pair | Loss\n> :-- | --:\n> GBPUSD | 1%", "Pair Loss GBPUSD 1%"),
        ("| # | Pair |\n|---|---|\n| - | A |\n| + | B |\n| * | c* |", "# Pair - A + B * c*"),
        ("#|Pair\n-|-\n-|5\n+|6\n\n- end", "# Pair - 5 + 6 end"),
        ("a | b\n--|--\n- | 5", "a b 5"),  # the chat ends the table and starts a list
        (
            "See [the **run**][1], [News][].\n\n[1]: https://x.io/a_b\n[news]: /n 'All'",
            "See the run, News.",
        ),
        ('![chart][c] [c]\n\n[c]: <https://x.io/c.png> "C"', "chart c"),
        ('[run **7**](/runs/a_b_c "t") ![chart](x.png)', "run 7 chart"),
        ("[a](/x 'T') [b](/y (T)) [[1]](https://x.io)", "a b [1]"),
        ("[a](</x y>) [b]( /x ) [c](/x (T) ) [d](</x (1)> 'T')", "a b c d"),
        ("[![chart](x.png)](/runs/7) [c [d] e](/y)", "chart c [d] e"),
        ("[a](https://x.io/w_(z)) <https://x.io/a_b_c>", "a https://x.io/a_b_c"),
        ("See **https://x.io/_a_**", "See https://x.io/_a_"),
        ('```json\n{"a": "*b*"}\n```\nuse `max_*_*` now', '{"a": "*b*"} use max_*_* now'),
        (r"\*not bold\* and 1\. x", "*not bold* and 1. x"),
    ],
)
def test_pu_ac14_markdown_is_removed(text: str, shown: str) -> None:
    assert body(text) == shown


@pytest.mark.parametrize(
    "text",
    [
        "-2.5% on stop_loss_pips, 2 * 3 * 4 > 5 [x]",
        "NFP in ~30 min, #1 risk: ±0.5 | USD",
        "a ** b, _ c, `open",
        "|dP| > 2 |x|",
        "|x|",
        "Look at [a][1] and [b]",
        "Keep risk [per trade](<1%) today.",
    ],
)
def test_pu_ac14_text_that_only_looks_like_markdown_stays(text: str) -> None:
    assert body(text) == text


def test_pu_ac14_a_long_body_is_cut_to_140_characters() -> None:
    assert body("é" * 140) == "é" * 140
    assert body("é" * 141) == "é" * 139 + "…"
    assert body("a" * 138 + " bcd") == "a" * 138 + "…"
    assert body("**" + "a" * 140 + "**") == "a" * 140


@pytest.mark.parametrize("parts", [[], [{"type": "text", "text": " \n"}]])
def test_pu_ac14_a_message_without_text_says_there_is_a_new_one(parts: list) -> None:
    assert notification("Chat", parts) == {"title": "Chat", "body": "You have a new message."}


@pytest.mark.parametrize(
    "endpoint",
    [
        FCM,
        "https://updates.push.services.mozilla.com/wpush/v2/gAAA",
        "https://web.push.apple.com/QGk",
        "https://push.apple.com/QGk",
        "https://wns2-par02p.notify.windows.com/w/?token=BQ%2b",
    ],
)
def test_pu_ac23_the_browsers_push_services_are_accepted(endpoint: str) -> None:
    assert accepted(PushSubscription(endpoint, POINT, AUTH))


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://example.com/x",
        "https://fcm.googleapis.com.example.com/x",
        "https://evilpush.apple.com/x",
        "https://notify.windows.com/x",
        "https://a.fcm.googleapis.com/x",
        "https://fcm.googleapis.com@example.com/x",
        "https://example.com\\@fcm.googleapis.com/x",
        "https://example.com/.push.apple.com/x",
        "https://example.com?.push.apple.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://fcm.googleapis.com/x\n",
        "",
    ],
)
def test_pu_ac23_any_other_endpoint_is_refused(endpoint: str) -> None:
    assert not accepted(PushSubscription(endpoint, POINT, AUTH))


@pytest.mark.parametrize(
    ("p256dh", "auth"),
    [
        (to_base64url(b"\x04" + bytes(63)), AUTH),
        (to_base64url(b"\x02" + bytes(64)), AUTH),
        (POINT, to_base64url(bytes(15))),
        (POINT, "A"),
        (POINT + "!", AUTH),
        ("", ""),
        ("ключ", AUTH),
    ],
)
def test_pu_ac23_keys_of_the_wrong_form_are_refused(p256dh: str, auth: str) -> None:
    assert not accepted(PushSubscription(FCM, p256dh, auth))


def test_pu_ac23_padded_keys_are_accepted() -> None:
    assert accepted(PushSubscription(FCM, POINT + "=", AUTH + "=="))


def test_a_printed_subscription_or_key_pair_shows_no_secret() -> None:
    shown = repr(PushSubscription(FCM, POINT, AUTH)) + repr(PushKeys("private", "public"))

    assert not any(secret in shown for secret in (FCM, POINT, AUTH, "private'"))
