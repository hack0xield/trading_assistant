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


# B1-strategy-sdk AC-15, D-13: a bar's close time is the start of its next period in server time


def closes(tf: Timeframe, bars: list[Bar], chunks: int = 1) -> list[tuple[datetime, datetime]]:
    builder = BarBuilder(tf, RULE)
    size = max(1, -(-len(bars) // chunks))
    for i in range(0, len(bars), size):
        builder.add(bars[i : i + size])
    closed = builder.closed()
    assert [c.bar for c in closed] == builder.bars()
    assert all(c.tf is tf for c in closed)
    return [(c.bar.time_utc, c.close_utc) for c in closed]


def test_m1_closes_a_minute_after_it_opens() -> None:
    assert closes(Timeframe.M1, m1(utc(2025, 1, 15, 8), 2)) == [
        (utc(2025, 1, 15, 8), utc(2025, 1, 15, 8, 1)),
        (utc(2025, 1, 15, 8, 1), utc(2025, 1, 15, 8, 2)),
    ]


def test_h1_and_h4_close_at_their_next_period_start() -> None:
    bars = m1(utc(2025, 1, 15, 8), 30)  # 10:00 server
    assert closes(Timeframe.H1, bars) == [(utc(2025, 1, 15, 8), utc(2025, 1, 15, 9))]
    # 08:00–12:00 server = 06:00–10:00 UTC.
    assert closes(Timeframe.H4, bars) == [(utc(2025, 1, 15, 6), utc(2025, 1, 15, 10))]


def test_d1_of_the_fall_back_day_closes_after_25_hours() -> None:
    # 2025-10-26: 04:00 EEST becomes 03:00 EET. 23:00 server on 2025-10-25 to 01:00 on 10-27.
    bars = m1(utc(2025, 10, 25, 20), 30 * 60)
    out = closes(Timeframe.D1, bars, chunks=4)
    assert out[1] == (utc(2025, 10, 25, 21), utc(2025, 10, 26, 22))
    assert out[0][1] == utc(2025, 10, 25, 21)
    assert out[2][0] == utc(2025, 10, 26, 22)


def test_h4_holding_the_repeated_hour_closes_at_04_server() -> None:
    bars = m1(utc(2025, 10, 25, 21), 6 * 60)  # 00:00 server on 2025-10-26
    # The 00:00 H4 holds 03:00 twice: 21:00Z to 02:00Z, five hours.
    assert closes(Timeframe.H4, bars)[0] == (utc(2025, 10, 25, 21), utc(2025, 10, 26, 2))


def test_d1_of_the_spring_forward_day_closes_after_23_hours() -> None:
    # 2025-03-30: 03:00 EET becomes 04:00 EEST.
    bars = m1(utc(2025, 3, 29, 22), 10) + m1(utc(2025, 3, 30, 20), 5)
    assert closes(Timeframe.D1, bars) == [(utc(2025, 3, 29, 22), utc(2025, 3, 30, 21))]


def test_the_second_repeated_m5_period_closes_after_its_own_last_m1_bar() -> None:
    # 03:00–03:59 server comes twice: 00:00–00:59Z (EEST), then 01:00–01:59Z (EET).
    out = closes(Timeframe.M5, m1(utc(2025, 10, 26, 0), 70))
    assert out[0] == (utc(2025, 10, 26, 0), utc(2025, 10, 26, 0, 5))
    assert out[12][1] == utc(2025, 10, 26, 1, 5)
    # The first 03:55 period ends when the clock goes back, at the second 03:00's start.
    assert out[11] == (utc(2025, 10, 26, 0, 55), utc(2025, 10, 26, 1))
    assert [c for _, c in out] == sorted(c for _, c in out)


def test_a_bar_never_closes_before_its_last_m1_bar_has_closed() -> None:
    # Ten hours around the fall-back, one M1 bar at a time, so each M1 bar's built bar is known.
    bars = m1(utc(2025, 10, 25, 21), 10 * 60, skip=set(range(200, 230)))
    for tf in Timeframe:
        builder = BarBuilder(tf, RULE)
        owner = []
        for b in bars:
            builder.add([b])
            owner.append(len(builder.bars()) - 1)
        built = builder.closed()
        for b, i in zip(bars, owner, strict=True):
            assert built[i].close_utc >= b.time_utc + timedelta(minutes=1), (tf, b)
        assert [c.close_utc for c in built] == sorted(c.close_utc for c in built), tf
