"""The account value types and the probe rules (`A0-account-source` AC-8, AC-9, AC-12)."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from assistant.app.accounts import by_open_time, closed_on, day_range, default_days
from assistant.domain.accounts import (
    AccountInfo,
    ClosedTrade,
    Position,
    Transfer,
    clean,
    source_time,
)


def test_acc_ac8_positions_come_in_the_order_of_their_open_time() -> None:
    positions = [
        Position(symbol="none"),
        Position(symbol="late", opened=datetime(2026, 3, 3, tzinfo=UTC)),
        Position(symbol="early", opened=datetime(2026, 3, 2)),  # naive, as if UTC
    ]

    assert [p.symbol for p in by_open_time(positions)] == ["early", "late", "none"]


def test_acc_ac9_history_is_what_closed_on_the_utc_days_oldest_first() -> None:
    plus2 = timezone(timedelta(hours=2))
    last = Transfer(kind="deposit", at=datetime(2026, 3, 3, 23, 59, 59, tzinfo=UTC))
    first = ClosedTrade(symbol="first", closed=datetime(2026, 3, 2))  # naive, as if UTC
    middle = ClosedTrade(symbol="middle", closed=datetime(2026, 3, 4, 1, tzinfo=plus2))
    history = [
        last,
        ClosedTrade(symbol="before", closed=datetime(2026, 3, 2, 1, tzinfo=plus2)),
        Transfer(kind="withdrawal", at=datetime(2026, 3, 4, tzinfo=UTC)),
        ClosedTrade(symbol="no time"),
        middle,
        first,
    ]

    assert closed_on(history, date(2026, 3, 2), date(2026, 3, 3)) == [first, middle, last]


def test_acc_ac9_the_range_asked_of_the_source_covers_whole_utc_days() -> None:
    start, end = day_range(date(2026, 3, 2), date(2026, 3, 3))

    assert start == datetime(2026, 3, 2, tzinfo=UTC)
    assert end == datetime(2026, 3, 3, 23, 59, 59, 999999, tzinfo=UTC)


def test_acc_ac9_the_default_range_is_the_last_30_days() -> None:
    assert default_days(date(2026, 3, 30)) == (date(2026, 3, 1), date(2026, 3, 30))


def test_control_characters_are_removed_from_source_text() -> None:
    assert clean("a\x1b[31mb\r\nc\x00‮d é") == "a[31mbcd é"


def test_acc_ac12_a_source_time_is_converted_only_with_a_zone() -> None:
    naive = datetime(2026, 7, 1, 12, 0)

    converted = source_time(naive, ZoneInfo("Europe/Kyiv"))

    assert converted == datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    assert converted.utcoffset() == timedelta(0)
    assert source_time(naive, None) == naive
    assert source_time(naive, None).tzinfo is None


def test_a_field_the_source_does_not_give_is_none() -> None:
    assert Transfer().amount is None
    assert AccountInfo(balance=Decimal(0)).equity is None
