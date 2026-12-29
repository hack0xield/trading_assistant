"""Push notifications (`A3-push`): a browser's subscription, the text a notification shows and
which subscriptions the service takes."""

from __future__ import annotations

import base64
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from assistant.domain.chats import Part

BODY_LIMIT = 140  # characters, the final `…` included (AC-14)
NO_TEXT = "You have a new message."

# The push services of Chrome, Firefox, Safari and Edge (AC-23)
_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.apple.com")
_PARENT_HOSTS = (".push.apple.com", ".notify.windows.com")
# No user, port, backslash, space or control character, so no two parsers read another host
_ENDPOINT = re.compile(r"https://([a-z0-9.-]+)/[!-\[\]-~]*")
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")


@dataclass(frozen=True)
class PushSubscription:
    """As the browser gave it; the keys are base64url. Its `repr` shows nothing, so no log line
    can (AC-22)."""

    endpoint: str = field(repr=False)
    p256dh: str = field(repr=False)
    auth: str = field(repr=False)


@dataclass(frozen=True)
class PushKeys:
    """The service's P-256 key pair in base64url: the private number and the uncompressed
    public point (D-2)."""

    private_key: str = field(repr=False)
    public_key: str


def to_base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def from_base64url(text: str) -> bytes:
    """With or without padding; `ValueError` for anything else."""
    if not _BASE64URL.fullmatch(text):
        raise ValueError("not base64url")
    bare = text.rstrip("=")
    return base64.urlsafe_b64decode(bare + "=" * (-len(bare) % 4))


def accepted(sub: PushSubscription) -> bool:
    """Whether the endpoint is a known push service's and the keys have the right form
    (AC-23)."""
    endpoint = _ENDPOINT.fullmatch(sub.endpoint)
    if endpoint is None:
        return False
    host = endpoint[1]
    if host not in _HOSTS and not host.endswith(_PARENT_HOSTS):
        return False
    try:
        point, auth = from_base64url(sub.p256dh), from_base64url(sub.auth)
    except ValueError:
        return False
    return len(point) == 65 and point[0] == 0x04 and len(auth) == 16


def notification(chat_title: str, parts: Sequence[Part]) -> dict[str, str]:
    """What the notification of a message shows (AC-14)."""
    text = "\n\n".join(part["text"] for part in parts if part["type"] == "text")
    body = " ".join(_without_markdown(text).split())
    if len(body) > BODY_LIMIT:
        body = body[: BODY_LIMIT - 1].rstrip() + "…"
    return {"title": chat_title, "body": body or NO_TEXT}


# Text that is not markdown is set aside as `\ue000<index>\ue001` while the marks around it go;
# `\ue002` stands for a link's target and `\ue003` for the edge of a table's cell, which keeps a
# cell that is only `#` or `-` from reading as a line's mark.
_KEPT = re.compile(
    r"\\(?P<escaped>[!-/:-@\[-`{-~])"
    r"|^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n(?P<block>.*?)(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?P<code>(?:(?!\n[ \t]*\n).)+?)(?<!`)(?P=ticks)(?!`)"
    r"|(?<=\])(?P<target>\([ \t]*+(?:<[^<>\n]*>|(?!<)(?:[^()\s]|\([^()\s]*\))*)"
    r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*\))"
    r"|<(?P<autolink>https?://[^\s<>]+)>"
    r"|(?P<url>https?://[^\s<>()\[\]*|]+)",
    re.MULTILINE | re.DOTALL,
)
# Its header, the line of dashes under it and its rows; a `|` anywhere else is plain text
_TABLE = re.compile(
    r"^(?P<head>(?=[^\n]*\|)[^\n]+)\n"
    r"[ \t]*\|?(?:[ \t]*:?-+:?[ \t]*\|)+(?:[ \t]*:?-+:?)?[ \t]*(?:\n|\Z)"
    r"(?P<rows>(?:[ \t]*[^\s][^\n]*(?:\n|\Z))*)",
    re.MULTILINE,
)
# A row that doesn't start as a list item or a heading, which the chat takes out of the table
_ROW = re.compile(r"^(?=.)(?![ \t]*(?:[-*+]|#{1,6})[ \t])", re.MULTILINE)


def _cells(rows: str) -> str:
    return _ROW.sub("\ue003", rows).replace("|", " \ue003 ")


_LINE_MARKS: tuple[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]], ...] = (
    (re.compile(r"^[ \t]*(?:>[ \t]?)+", re.MULTILINE), ""),  # a quote
    (re.compile(r"^[ \t]*([-*_])(?:[ \t]*\1){2,}[ \t]*$", re.MULTILINE), ""),  # a rule
    (re.compile(r"^[ \t]*={3,}[ \t]*$", re.MULTILINE), ""),  # a heading's underline
    (_TABLE, lambda table: _cells(f"{table['head']}\n{table['rows']}")),
    (re.compile(r"^[ \t]*[-*+][ \t]+(?:\[[ xX]\][ \t]+)?", re.MULTILINE), ""),  # a list item
    (re.compile(r"^[ \t]*#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$", re.MULTILINE), r"\1"),
)
_LINK = re.compile(r"!?\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\ue002")
# `[text][label]`, `[label][]` or `[label]`, and the `[label]: url "title"` line it needs
_REFERENCE = re.compile(r"!?\[(?P<text>[^\[\]]+)\](?:\[(?P<label>[^\[\]]*)\])?")
_DEFINITION = re.compile(
    r"^[ \t]*\[(?P<label>[^\[\]]+)\]:[ \t]*\S+"
    r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$",
    re.MULTILINE,
)
_EMPHASIS = (
    re.compile(r"(\*{1,3})(?=[^\s*])((?:(?!\n[ \t]*\n).)+?)(?<=\S)\1", re.DOTALL),
    re.compile(r"(?<!\w)(_{1,3})(?=[^\s_])((?:(?!\n[ \t]*\n).)+?)(?<=\S)\1(?!\w)", re.DOTALL),
    re.compile(r"(~~)(?=\S)((?:(?!\n[ \t]*\n).)+?)(?<=\S)\1", re.DOTALL),
)


def _without_markdown(text: str) -> str:
    """The text as the chat shows it, without its formatting. A list's numbers stay."""
    kept: list[str] = []

    def keep(found: re.Match[str]) -> str:
        if found["target"] is not None:
            return "\ue002"
        names = ("escaped", "block", "code", "autolink", "url")
        kept.append(next(found[name] for name in names if found[name] is not None))
        return f"\ue000{len(kept) - 1}\ue001"

    text = _KEPT.sub(keep, re.sub("[\ue000-\ue003]", "", text))
    for mark, shown in _LINE_MARKS:
        text = mark.sub(shown, text)
    count = 1
    while count:  # a link's text may hold an image
        text, count = _LINK.subn(r"\1", text)
    text = text.replace("\ue002", "")
    labels = {found["label"].casefold() for found in _DEFINITION.finditer(text)}
    text = _REFERENCE.sub(
        lambda link: (
            link["text"] if (link["label"] or link["text"]).casefold() in labels else link[0]
        ),
        _DEFINITION.sub("", text),
    )
    for emphasis in _EMPHASIS:
        count = 1
        while count:  # one may hold another
            text, count = emphasis.subn(r"\2", text)
    text = text.replace("\ue003", "")
    return re.sub("\ue000(\\d+)\ue001", lambda found: kept[int(found[1])], text)
