"""The fact bundle of a review batch and the texts of the review messages (`A2-discipline`
AC-23, AC-26–AC-28, AC-31).

A bundle is what the model gets of a batch: JSON values only, numbers as text. A time is UTC
with `Z` when the account's broker zone is known, broker time otherwise; the notices show it in
the trader's profile zone with its offset."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, tzinfo
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from assistant.domain.accounts import ClosedTrade, LinkedAccount, Position, source_time
from assistant.domain.discipline import (
    RULES,
    Flag,
    StoredPosition,
    StoredTrade,
    Subject,
    Unchecked,
    net_result,
)

# Of a checked batch (D-3, spec 6.10); a `warning` one is the guard's (`A2-challenge-guard`), a
# `brief` one a morning brief's (`A3-morning-brief`), a `news` one a news warning's
# (`A3-reminders`)
Kind = Literal["clean", "minor", "severe", "quiet", "warning", "brief", "news"]
# The standing chats of a trader (D-4, `A3-morning-brief` D-1)
ChatKind = Literal["reviews", "alerts", "brief"]

FULL_TRADES = 20  # more reviewed trades than this, and only some are given in full (AC-27)
NOT_PROVIDED = "not provided"
NONE = "none"
UNCONVERTED = "broker time, not converted to UTC"


def batch_kind(flags: Sequence[Flag], trades: int) -> Kind:
    """Of a batch with these new flags and this many reviewed closed trades (AC-23–AC-25)."""
    if any(f.severity == "severe" for f in flags):
        return "severe"
    if flags:
        return "minor"
    return "clean" if trades else "quiet"


def chat_kind(kind: Kind) -> ChatKind:
    if kind in ("brief", "news"):  # `A3-reminders` D-2
        return "brief"
    return "alerts" if kind in ("severe", "warning") else "reviews"


def _time(at: datetime | None) -> str:
    if at is None:
        return NOT_PROVIDED
    if at.tzinfo is None:
        return at.isoformat(timespec="seconds")
    return f"{at.astimezone(UTC).replace(tzinfo=None).isoformat(timespec='seconds')}Z"


def _broker(at: datetime | None, zone: ZoneInfo | None) -> str:
    return _time(at if at is None or at.tzinfo is not None else source_time(at, zone))


def _number(value: Decimal | None) -> str:
    return NOT_PROVIDED if value is None else f"{value:f}"


def _stop(value: Decimal | None) -> str:
    """A stop loss or take profit: 0 is none, `None` not provided; a closed trade's come as
    its open position last showed them (A2-closed-trade-values AC-6)."""
    return NONE if value == 0 else _number(value)


def _threshold(value: Decimal | None) -> str:
    return NONE if value is None else f"{value:f}"


def _measured(value: Decimal | None) -> str:
    """At most two decimal places, as `get_flags` shows it."""
    if value is None:
        return NONE
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        value = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{value:f}"


def _trade(trade: ClosedTrade, zone: ZoneInfo | None) -> dict[str, str]:
    return {
        "symbol": trade.symbol or NOT_PROVIDED,
        "side": trade.side or NOT_PROVIDED,
        "volume": _number(trade.volume),
        "opened": _broker(trade.opened, zone),
        "closed": _broker(trade.closed, zone),
        "open_price": _number(trade.open_price),
        "close_price": _number(trade.close_price),
        "stop_loss": _stop(trade.stop_loss),
        "take_profit": _stop(trade.take_profit),
        "net_result": _number(net_result(trade)),
    }


def _position(position: Position, zone: ZoneInfo | None) -> dict[str, str]:
    """The fields of `A2-accounts` AC-15."""
    return {
        "symbol": position.symbol or NOT_PROVIDED,
        "side": position.side or NOT_PROVIDED,
        "volume": _number(position.volume),
        "opened": _broker(position.opened, zone),
        "open_price": _number(position.open_price),
        "stop_loss": _stop(position.stop_loss),
        "take_profit": _stop(position.take_profit),
        "swap": _number(position.swap),
        "profit": _number(position.profit),
    }


def _subject(subject: Subject, zone: ZoneInfo | None) -> dict[str, str]:
    if isinstance(subject, StoredTrade):
        return {"kind": "closed trade", **_trade(subject.trade, zone)}
    return {"kind": "open position", **_position(subject.position, zone)}


def _flag(flag: Flag, zone: ZoneInfo | None, raised_at: datetime) -> dict[str, Any]:
    shown: dict[str, Any] = {
        "rule": flag.rule,
        "severity": flag.severity,
        "threshold": _threshold(flag.threshold),
        "measured": _measured(flag.measured),
        "unit": RULES[flag.rule].unit or NONE,
        "raised_at": _time(raised_at),
        "on": _subject(flag.subject, zone),
        "earlier_trades_used": [_subject(s, zone) for s in flag.used],
    }
    if flag.day is not None:
        shown["day"] = flag.day.isoformat()
    return shown


def _not_checked(entry: Unchecked, zone: ZoneInfo | None) -> dict[str, Any]:
    """The trade is named, not given in full."""
    full = _subject(entry.subject, zone)
    named = ("kind", "symbol", "side", "volume", "opened", "closed")
    return {
        "rule": entry.rule,
        "missing": entry.missing,
        "on": {name: full[name] for name in named if name in full},
    }


def _order(trade: StoredTrade) -> tuple[bool, datetime]:
    closed = trade.trade.closed
    return closed is None, datetime.min if closed is None else closed.replace(tzinfo=None)


def fact_bundle(
    account: LinkedAccount,
    balance: Decimal | None,
    updated: datetime | None,
    trades: Sequence[StoredTrade],
    positions: Sequence[StoredPosition],
    flags: Sequence[Flag],
    unchecked: Sequence[Unchecked],
    raised_at: datetime,
) -> dict[str, Any]:
    """AC-26, AC-27. `trades` and `positions` are the batch's reviewed ones, `flags` those
    stored for it, at `raised_at`, holding the very `StoredTrade` objects of `trades` and the
    history they came from."""
    zone = ZoneInfo(account.zone) if account.zone else None
    listed = sorted(trades, key=_order)
    rest: list[StoredTrade] = []
    if len(listed) > FULL_TRADES:
        # by the stored trade, not the match key of AC-11: two stored trades are two trades
        needed = {id(s) for f in flags for s in (f.subject, *f.used) if isinstance(s, StoredTrade)}
        rest = [t for t in listed if id(t) not in needed]
        listed = [t for t in listed if id(t) in needed]
    bundle: dict[str, Any] = {
        "account": {
            "name": account.name or NOT_PROVIDED,
            "currency": account.currency or NOT_PROVIDED,
            "balance": _number(balance),
            "updated": _time(updated),
        },
        "times": "UTC" if zone else UNCONVERTED,
        "trades": [_trade(t.trade, zone) for t in listed],
        "positions": [_position(p.position, zone) for p in positions],
        "flags": [_flag(f, zone, raised_at) for f in flags],
        "not_checked": [_not_checked(u, zone) for u in unchecked],
    }
    if rest:
        nets = [net_result(t.trade) for t in rest]
        total = None if None in nets else sum((n for n in nets if n is not None), Decimal(0))
        bundle["other_trades"] = {"count": len(rest), "net_result": _number(total)}
    return bundle


# The review messages, in the trader's profile language (spec 8.6)

TITLES: dict[str, dict[ChatKind, str]] = {
    "en": {"reviews": "Trade reviews", "alerts": "Discipline alerts", "brief": "Morning brief"},
    "ru": {
        "reviews": "Разбор сделок",
        "alerts": "Сигналы дисциплины",
        "brief": "Утренний брифинг",
    },
}

_TEXTS = {
    "en": {
        "clean": "Account {name}: {trades} new closed trade(s) reviewed, no rule was broken. "
        "Myfxbook's update time: {updated}.",
        "failed": "The review of account {name} could not be written. Rules broken:",
        "closed": "closed {time}",
        "opened": "open position, opened {time}",
        "measured": "measured {measured} {unit}, limit {threshold} {unit}",
        "broker": "broker time",
        "not_provided": NOT_PROVIDED,
    },
    "ru": {
        "clean": "Счёт {name}: проверено новых закрытых сделок: {trades}, ни одно правило не "
        "нарушено. Время обновления Myfxbook: {updated}.",
        "failed": "Не удалось написать разбор по счёту {name}. Нарушенные правила:",
        "closed": "закрыта {time}",
        "opened": "открытая позиция, открыта {time}",
        "measured": "значение {measured} {unit}, порог {threshold} {unit}",
        "broker": "время брокера",
        "not_provided": "не указано",
    },
}

_RULE_NAMES = {
    "en": {
        "no_stop_loss": "No stop loss",
        "risk_per_trade": "Risk per trade",
        "daily_loss": "Daily loss",
        "revenge_entry": "Revenge entry",
        "size_after_loss": "Size after a loss",
        "overtrading": "Overtrading",
        "open_positions": "Open positions",
        "risk_reward": "Risk to reward",
        "losses_in_row": "Losses in a row",
    },
    "ru": {
        "no_stop_loss": "Нет стоп-лосса",
        "risk_per_trade": "Риск на сделку",
        "daily_loss": "Дневной убыток",
        "revenge_entry": "Вход на отыгрыш",
        "size_after_loss": "Объём после убытка",
        "overtrading": "Слишком много сделок",
        "open_positions": "Открытые позиции",
        "risk_reward": "Соотношение риска и прибыли",
        "losses_in_row": "Убытки подряд",
    },
}

_UNITS_RU = {
    "minutes": "мин.",
    "trades": "сделок",
    "positions": "позиций",
    "times": "раз",
    "ratio": "(отношение)",
}


def reviewed_trades(bundle: dict[str, Any]) -> int:
    return len(bundle.get("trades", [])) + bundle.get("other_trades", {}).get("count", 0)


def plain(text: str) -> str:
    """Text from Myfxbook in a notice: nothing in it opens or ends a tag around the notice
    (spec 9.1)."""
    return text.replace("<", "\u2039").replace(">", "\u203a")


def given(text: str, language: str) -> str:
    """A bundle's text in a notice, "not provided" in the trader's language (AC-23, AC-31)."""
    return _TEXTS[language]["not_provided"] if text == NOT_PROVIDED else plain(text)


def local_time(shown: str, zone: tzinfo, language: str) -> str:
    """A bundle's time as a trader reads it: in their zone with its offset, or as broker
    time."""
    try:
        at = datetime.fromisoformat(shown)
    except ValueError:
        return given(shown, language)  # not provided
    if at.tzinfo is None:
        return f"{at:%Y-%m-%d %H:%M} ({_TEXTS[language]['broker']})"
    local = at.astimezone(zone)
    offset = local.isoformat()[-6:]
    return f"{local:%Y-%m-%d %H:%M} (UTC{offset})"


def clean_text(bundle: dict[str, Any], language: str, zone: tzinfo) -> str:
    """AC-23."""
    account = bundle["account"]
    return _TEXTS[language]["clean"].format(
        name=given(account["name"], language),
        trades=reviewed_trades(bundle),
        updated=local_time(account["updated"], zone, language),
    )


def failed_text(bundle: dict[str, Any], language: str, zone: tzinfo) -> str:
    """AC-31: each flag with its rule, the trade's symbol and close time, the measured value
    and the threshold; a rule without a threshold has neither."""
    texts = _TEXTS[language]
    lines = [texts["failed"].format(name=given(bundle["account"]["name"], language))]
    for flag in bundle.get("flags", []):
        rule, trade = flag["rule"], flag["on"]
        closed = "closed" in trade
        when = local_time(trade["closed" if closed else "opened"], zone, language)
        symbol = given(trade["symbol"], language)
        line = (
            f"- {_RULE_NAMES[language].get(rule, rule)} ({rule}): {symbol}, "
            f"{texts['closed' if closed else 'opened'].format(time=when)}"
        )
        if flag["threshold"] != NONE:
            unit = flag["unit"]
            if language == "ru":
                unit = _UNITS_RU.get(unit, unit)
            values = texts["measured"].format(
                measured=flag["measured"], threshold=flag["threshold"], unit=unit
            )
            line += f", {values}"
        lines.append(line)
    return "\n".join(lines)
