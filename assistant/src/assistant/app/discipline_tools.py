"""What `get_flags`, `get_discipline_rules` and `update_discipline_rules` answer (`A2-discipline`
AC-18 to AC-20, AC-37), from the store and only for the given trader."""

from __future__ import annotations

from datetime import UTC, date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from assistant.app.account_tools import (
    MAX_ENTRIES,
    NONE_CONNECTED,
    NOT_PROVIDED,
    UNCONVERTED,
    asked_days,
    converted,
    one_account,
    shown_time,
    zone_of,
)
from assistant.app.ports import Store, StoredFlag
from assistant.domain.accounts import ClosedTrade, Position
from assistant.domain.discipline import RULES, Rule, Setting

NO_VALUE = "none"  # of a rule without a threshold


class RulesError(Exception):
    """A change of the rules that is refused; `message` is its text, which the model gets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _value(value: Decimal | None) -> str:
    return NO_VALUE if value is None else f"{value:f}"


def _range(rule: Rule) -> str:
    return "on or off only" if rule.unit is None else f"{rule.low} to {rule.high}"


def rules(store: Store, trader_id: str) -> dict[str, Any]:
    """AC-18, AC-19."""
    settings = store.discipline_rules(trader_id)
    listed = []
    for rule in RULES.values():
        setting = settings.get(rule.id, Setting(on=True, threshold=None))
        threshold = rule.default if setting.threshold is None else setting.threshold
        listed.append(
            {
                "rule": rule.id,
                "checks": rule.checks,
                "severity": rule.severity,
                "on": setting.on,
                "threshold": _value(threshold),
                "unit": rule.unit or NO_VALUE,
                "default": _value(rule.default),
                "range": _range(rule),
            }
        )
    return {"rules": listed}


def _threshold(rule: Rule, number: float) -> Decimal:
    value = Decimal(str(number))
    if rule.low is None or rule.high is None:
        raise RulesError(f"{rule.id} takes only on, off or default: nothing was changed")
    fits = value.is_finite() and rule.low <= value <= rule.high
    if not fits or (rule.whole and value != int(value)):
        kind = "a whole number" if rule.whole else "a number"
        raise RulesError(
            f"{rule.id} takes {kind} from {_range(rule)} {rule.unit}: nothing was changed"
        )
    return Decimal(int(value)) if rule.whole else value


def update_rules(store: Store, trader_id: str, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """AC-20: every item is checked before any is stored. Returns the rules as stored."""
    if not changes:
        raise RulesError("give at least one rule to change")
    stored = store.discipline_rules(trader_id)
    changed: dict[str, Setting] = {}
    for change in changes:
        name, value = change["rule"], change["value"]
        rule = RULES.get(name)
        if rule is None:
            raise RulesError(
                f"there is no rule {name}, the rules are {', '.join(RULES)}: nothing was changed"
            )
        before = changed.get(name) or stored.get(name) or Setting(on=True, threshold=None)
        if value == "default":
            changed[name] = Setting(on=True, threshold=None)
        elif value in ("on", "off"):
            changed[name] = Setting(on=value == "on", threshold=before.threshold)
        else:
            changed[name] = Setting(on=True, threshold=_threshold(rule, value))
    store.set_discipline_rules(trader_id, changed)
    return rules(store, trader_id)


def _measured(value: Decimal | None) -> str:
    """At most two decimal places."""
    if value is None:
        return NO_VALUE
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        value = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{value:f}"


def _trade(record: ClosedTrade | Position, zone: ZoneInfo | None) -> dict[str, str]:
    closed = isinstance(record, ClosedTrade)
    shown = {
        "kind": "closed trade" if closed else "open position",
        "symbol": record.symbol or NOT_PROVIDED,
        "side": record.side or NOT_PROVIDED,
        "volume": NOT_PROVIDED if record.volume is None else f"{record.volume:f}",
        "opened": shown_time(converted(record.opened, zone)),
    }
    if isinstance(record, ClosedTrade):
        shown["closed"] = shown_time(converted(record.closed, zone))
    return shown


def _flag(flag: StoredFlag, zone: ZoneInfo | None) -> dict[str, Any]:
    shown = {
        "rule": flag.rule,
        "severity": flag.severity,
        "threshold": _value(flag.threshold),
        "measured": _measured(flag.measured),
        "unit": RULES[flag.rule].unit or NO_VALUE,
        "raised_at": shown_time(flag.raised_at),
        "on": _trade(flag.subject, zone),
        "earlier_trades_used": [_trade(record, zone) for record in flag.used],
    }
    if flag.day is not None:
        shown["day"] = flag.day.isoformat()
    return shown


def flags(
    store: Store,
    trader_id: str,
    account_id: str | None,
    first: str | None,
    last: str | None,
    today: date,
) -> dict[str, Any]:
    """AC-37: by the UTC day each flag was raised."""
    account = one_account(store, trader_id, account_id)
    if account is None:
        return NONE_CONNECTED
    first_day, last_day = asked_days(first, last, today)
    zone = zone_of(account)
    found = [
        f
        for f in store.flags(trader_id, account.id)
        if first_day <= f.raised_at.astimezone(UTC).date() <= last_day
    ]
    answer: dict[str, Any] = {
        "account_id": account.id,
        "name": account.name or NOT_PROVIDED,
        "from": first_day.isoformat(),
        "to": last_day.isoformat(),
        "days": "UTC days",
        "trade_times": "UTC" if zone else UNCONVERTED,
        "flags": [_flag(f, zone) for f in found[:MAX_ENTRIES]],
    }
    if len(found) > MAX_ENTRIES:
        answer["cut"] = (
            f"only the oldest {MAX_ENTRIES} of {len(found)} flags are listed; the last one "
            f"listed was raised at {shown_time(found[MAX_ENTRIES - 1].raised_at)}"
        )
    return answer
