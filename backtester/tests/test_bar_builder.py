"""Bars built from M1 in server time, hand cases in `Europe/Athens` (B1-market-data AC-2–AC-4).

Server time is UTC+2 in winter and UTC+3 in summer; 2025-01-15 is a Wednesday.
"""

from datetime import UTC, datetime, timedelta

from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.timeframe import Timeframe

RULE = ServerTimeRule(zone="Europe/Athens")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def m1(start: datetime, n: int, skip: set[int] = frozenset()) -> list[Bar]:
    """`n` flat M1 bars from the UTC time `start`, but the minute offsets in `skip`."""
    times = [start + timedelta(minutes=i) for i in range(n) if i not in skip]
    return [Bar(t, 1.0, 1.0, 1.0, 1.0, 1, 1) for t in times]


def build(tf: Timeframe, bars: list[Bar], chunks: int = 1) -> list[Bar]:
    builder = BarBuilder(tf, RULE)
    size = max(1, -(-len(bars) // chunks))
    for i in range(0, len(bars), size):
        builder.add(bars[i : i + size])
    return builder.bars()


# AC-4


def test_winter_d1_opens_at_22_utc() -> None:
    out = build(Timeframe.D1, m1(utc(2025, 1, 14, 21), 3 * 60))  # 23:00 Tue to 02:00 Wed server
    assert [b.time_utc for b in out] == [utc(2025, 1, 13, 22), utc(2025, 1, 14, 22)]


def test_summer_d1_opens_at_21_utc() -> None:
    out = build(Timeframe.D1, m1(utc(2025, 7, 15, 20), 3 * 60))  # 23:00 Tue to 02:00 Wed server
    assert [b.time_utc for b in out] == [utc(2025, 7, 14, 21), utc(2025, 7, 15, 21)]


def test_d1_follows_the_dst_change() -> None:
    # Friday before and Monday after the change of 2025-03-30 (a Sunday).
    bars = m1(utc(2025, 3, 28, 10), 5) + m1(utc(2025, 3, 31, 10), 5)
    out = build(Timeframe.D1, bars)
    assert [b.time_utc for b in out] == [utc(2025, 3, 27, 22), utc(2025, 3, 30, 21)]


# AC-2


def test_winter_h4_opens_at_server_multiples_of_4() -> None:
    out = build(Timeframe.H4, m1(utc(2025, 1, 14, 22), 12 * 60), chunks=5)
    opens = [utc(2025, 1, 14, 22), utc(2025, 1, 15, 2), utc(2025, 1, 15, 6)]
    assert [b.time_utc for b in out] == opens
    assert [b.tick_volume for b in out] == [240, 240, 240]


def test_m5_to_h1_open_at_multiples_of_their_length() -> None:
    bars = m1(utc(2025, 1, 15, 8), 60)
    assert len(build(Timeframe.M5, bars)) == 12
    assert len(build(Timeframe.M15, bars)) == 4
    m30 = [b.time_utc for b in build(Timeframe.M30, bars)]
    assert m30 == [utc(2025, 1, 15, 8), utc(2025, 1, 15, 8, 30)]
    assert [b.time_utc for b in build(Timeframe.H1, bars)] == [utc(2025, 1, 15, 8)]


def test_five_m1_bars_give_the_known_ohlc_volume_and_spread() -> None:
    t = utc(2025, 1, 15, 8)
    bars = [
        Bar(t, 1.10, 1.12, 1.09, 1.11, 10, 5),
        Bar(t + timedelta(minutes=1), 1.11, 1.15, 1.10, 1.14, 20, 3),
        Bar(t + timedelta(minutes=2), 1.14, 1.14, 1.05, 1.06, 30, 7),
        Bar(t + timedelta(minutes=3), 1.06, 1.08, 1.06, 1.07, 40, 4),
        Bar(t + timedelta(minutes=4), 1.07, 1.09, 1.07, 1.08, 50, 6),
    ]
    assert build(Timeframe.M5, bars, chunks=3) == [Bar(t, 1.10, 1.15, 1.05, 1.08, 150, 3)]


def test_m1_passes_through() -> None:
    bars = m1(utc(2025, 1, 15, 8), 10, skip={3})
    assert build(Timeframe.M1, bars, chunks=2) == bars


# AC-3


def test_an_hour_with_no_m1_bar_gives_no_h1_bar() -> None:
    bars = m1(utc(2025, 1, 15, 8), 3 * 60, skip=set(range(60, 120)))
    out = build(Timeframe.H1, bars)
    assert [b.time_utc for b in out] == [utc(2025, 1, 15, 8), utc(2025, 1, 15, 10)]


def test_no_m1_bars_no_bars() -> None:
    assert build(Timeframe.D1, []) == []
