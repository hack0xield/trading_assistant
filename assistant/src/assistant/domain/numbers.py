"""The numbers of a text that the number check grades, and whether each matches a number of
its sources (`A1-evals` AC-13, AC-14). Texts and sources are untrusted: they are only read
(spec 9.1)."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

_GAP = "\x00"  # what an unchecked span becomes: no digit, letter or space, so it joins nothing
# A slip in rounding a large figure is no made-up number: this share of the source still matches
_TOLERANCE = Decimal("0.00001")
_SPACES = " \t\u00a0\u202f"  # the Russian format's thousands separators among them

_CODE_BLOCK = re.compile(r"```.*?(?:```|\Z)", re.S)
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\n]*\)")  # its text stays, its address goes
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]`]+", re.I)
_ULID = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b", re.I)  # run and job IDs
_LIST_NUMBER = re.compile(r"^([ \t>]*)\d{1,3}[.)](?=[ \t])", re.M)

_CURRENCY_SIGNS = "$€£¥₽₴"
_CODES = r"(?:USDT|USD|EUR|GBP|JPY|CHF|AUD|CAD|NZD|RUB|UAH)"

_EN_MONTH = (  # "may" in small letters is the verb
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|(?-i:May|MAY)|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
)
_RU_MONTH = (
    r"(?:(?:январ|феврал|апрел|июн|июл|сентябр|октябр|ноябр|декабр)[ьяе]"
    r"|(?:март|август)[ае]?|ма[йяе])\b"
)
_DAY = r"\b(?<!\d[.,])(?:0?[1-9]|[12]\d|3[01])"
# A date's own unit; a currency after a date is the next words' (`On Dec 28 USD rose`)
_UNIT_NEXT = rf"[{_SPACES}]*(?:%|pips?\b|пипс)"
_DAY_END = rf"\b(?![.,]\d|{_UNIT_NEXT})"  # else it is a decimal, or has a unit
_ON_LINE = rf"[{_SPACES}]+"  # a day and its month share a line
_NUMERIC_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_NUMERIC_MONTH = r"(?:0?[1-9]|1[0-2])"
# `\b` sees no end in `2026г.`: a Cyrillic letter is a word character too
_YEAR_END = rf"(?:\b|(?=[гр]\b))(?![.,]\d|{_UNIT_NEXT})"
_DATES = re.compile(
    "|".join(
        (
            r"(?:UTC|GMT)\s?[+\-−]\s?\d{1,2}(?::?\d{2})?",  # UTC offsets
            r"[+\-−]\d{2}:\d{2}\b",
            rf"\b\d{{4}}-\d{{2}}-\d{{2}}(?!{_UNIT_NEXT})"
            r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?Z?)?",
            rf"\b\d{{4}}/\d{{1,2}}/\d{{1,2}}\b(?!{_UNIT_NEXT})",
            # One separator throughout, and no decimal's end: `1.5-2.25` is a range. Day and
            # month in either order, a full or 2-digit year: `27.12.2026`, `12/27/26`
            r"\b(?<!\d[.,])"
            rf"(?=(?:{_NUMERIC_DAY}[./-]{_NUMERIC_MONTH}|{_NUMERIC_MONTH}[./-]{_NUMERIC_DAY})[./-])"
            rf"\d{{1,2}}(?P<sep>[./-])\d{{1,2}}(?P=sep)(?:\d{{4}}|\d{{2}}){_YEAR_END}",
            r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?[ap]\.?m\b\.?)?",  # times
            r"\b\d{1,2}\s?[ap]\.?m\b\.?",
            rf"{_DAY}(?:st|nd|rd|th)?{_ON_LINE}(?:of{_ON_LINE})?{_EN_MONTH}",
            rf"{_DAY}{_ON_LINE}{_RU_MONTH}",
            rf"\b{_EN_MONTH}\.?{_ON_LINE}{_DAY}(?:st|nd|rd|th)?{_DAY_END}",
        )
    ),
    re.I,
)

_NAME_DIGITS = re.compile(r"([^\W\d])\d+(?:[.,]\d+)*")  # of `H1`, `e50`, `ma_50`

_GROUP = r"[ \u00a0\u202f]\d{3}"
# Where a source's groups may be read apart: not before a leading zero (`000` is no number)
_SEPARATOR = re.compile(r"[ \u00a0\u202f](?!0\d)")
_ANY_SEPARATOR = re.compile(r"[ \u00a0\u202f,](?!0\d)")
_NUMBER = re.compile(
    rf"(?P<en_dec>\d{{1,3}}(?:,\d{{3}})+\.\d+)"
    rf"|(?P<ru_dec>\d{{1,3}}(?:{_GROUP})+[.,]\d+)"
    rf"|(?P<ru_int>\d{{1,3}}(?:{_GROUP})+(?!\d))"
    r"|(?P<en_int>\d{1,3}(?:,\d{3}){2,}(?!\d))"
    r"|(?P<both>\d{1,3},\d{3}(?!\d))"
    r"|(?P<comma>\d+,\d+)"
    r"|(?P<dot>\d+\.\d+)"
    r"|(?P<int>\d+)"
)

_CODE_BEFORE = re.compile(rf"(?<!/)\b{_CODES}$", re.I)  # `EUR/USD` is a pair, no money
_UNIT_AFTER = re.compile(rf"(?:{_CODES}|pips?|пипс[а-яё]*)\b", re.I)


type _Readings = tuple[tuple[Decimal, int], ...]  # each value with the decimals the text shows


@dataclass(frozen=True)
class _Number:
    written: str
    readings: _Readings
    percent: bool
    kind: str
    unit: bool  # `%`, a currency sign or code, or `pips` next to it


def plain_text(text: str) -> str:
    """The text without code blocks, inline code and link addresses; a link's own text
    stays."""
    text = _CODE_BLOCK.sub(_GAP, text)
    text = _INLINE_CODE.sub(_GAP, text)
    text = _MD_LINK.sub(lambda m: m.group(1) + _GAP, text)
    return _URL.sub(_GAP, text)


def checked_numbers(text: str) -> list[str]:
    """The numbers of the text the number check grades (AC-14), as written, `%` included."""
    return [n.written for n in _checked(text)]


def unmatched(text: str, sources: Sequence[Any]) -> list[str]:
    """The checked numbers of the text that match no number of the sources (AC-13), rounded
    as the text shows it or within 0.001 % of it. A source
    is a text or a JSON value, read through: its numbers, and the numbers inside its
    strings. A source's space-separated digit groups (`83 564.98`) and commas
    (`83,564.98,145`) are one number or several: it gives both. The text's always join, as
    `1 234,5` is one number."""
    values = {v for source in sources for v in _source_values(source)}
    rounded: dict[tuple[int, bool], set[Decimal]] = {}

    def matches(value: Decimal, places: int, percent: bool) -> bool:
        key = (places, percent)
        if key not in rounded:
            rounded[key] = {r for v in values for r in _rounded(v * 100 if percent else v, places)}
        if value in rounded[key]:
            return True
        scaled = (v * 100 if percent else v for v in values)
        return any(abs(value - v) <= v * _TOLERANCE for v in scaled)

    def any_matches(readings: _Readings, percent: bool) -> bool:
        return any(
            matches(value, places, False) or (percent and matches(value, places, True))
            for value, places in readings
        )

    return [n.written for n in _checked(text) if not any_matches(n.readings, n.percent)]


def _checked(text: str) -> Iterator[_Number]:
    text = plain_text(text)
    text = _ULID.sub(_GAP, text)
    text = _LIST_NUMBER.sub(lambda m: m.group(1) + _GAP, text)
    text = _DATES.sub(_GAP, text)
    text = _NAME_DIGITS.sub(lambda m: m.group(1) + _GAP, text)  # so none joins the next number
    for found in _numbers(text):
        if found.kind == "int" and not found.unit:
            value = int(found.written)
            if value <= 10 or (len(found.written) == 4 and 1900 <= value <= 2100):
                continue  # a small whole number, or a year
        yield found


def _money_before(before: str) -> bool:
    """Whether a currency sign or code ends the text, spaces and a sign after it aside."""
    before = before.rstrip(_SPACES).rstrip("+-−").rstrip(_SPACES)
    return before[-1:] in tuple(_CURRENCY_SIGNS) or _CODE_BEFORE.search(before) is not None


def _numbers(text: str) -> Iterator[_Number]:
    for m in _NUMBER.finditer(text):
        start, end = m.span()
        if _joined(text[start - 1 : start]) or _joined(text[end : end + 1]):
            continue  # `H1`, `e50`, `5k`
        kind = m.lastgroup or "int"
        written = m.group()
        after = text[end:].lstrip(_SPACES)
        percent = after.startswith("%")
        if percent:
            end = len(text) - len(after) + 1
        unit = (
            percent
            or _money_before(text[:start])
            or after[:1] in tuple(_CURRENCY_SIGNS)
            or _UNIT_AFTER.match(after) is not None
        )
        yield _Number(text[start:end], _readings(kind, written), percent, kind, unit)


def _joined(char: str) -> bool:
    return char.isalpha() or char == "_" or char.isdigit()


def _readings(kind: str, s: str) -> _Readings:
    digits = s.translate({ord(c): None for c in _SPACES})
    match kind:
        case "en_dec":
            return (_reading(digits.replace(",", "")),)
        case "ru_dec" | "comma":
            return (_reading(digits.replace(",", ".")),)
        case "ru_int" | "en_int":
            return (_reading(digits.replace(",", "")),)
        case "both":
            return (_reading(digits.replace(",", "")), _reading(digits.replace(",", ".")))
        case _:
            return (_reading(digits),)


def _reading(s: str) -> tuple[Decimal, int]:
    _, _, decimals = s.partition(".")
    return Decimal(s), len(decimals)


def _source_values(value: Any) -> Iterator[Decimal]:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int):
        yield abs(Decimal(value))
    elif isinstance(value, float):
        if math.isfinite(value):
            yield abs(Decimal(repr(value)))
    elif isinstance(value, str):
        # As written, then apart at spaces, then at commas too: they may separate columns
        for text in (value, _SEPARATOR.sub(_GAP, value), _ANY_SEPARATOR.sub(_GAP, value)):
            for m in _NUMBER.finditer(text):
                for reading, _ in _readings(m.lastgroup or "int", m.group()):
                    yield reading
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _source_values(key)
            yield from _source_values(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _source_values(item)


def _rounded(value: Decimal, places: int) -> Iterator[Decimal]:
    """Half up and half even, so either way of rounding a tie matches."""
    step = Decimal(1).scaleb(-places)
    for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN):
        try:
            yield value.quantize(step, rounding=mode)
        except InvalidOperation:  # more digits than the context holds
            return
