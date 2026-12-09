"""Steps of a multi-timeframe run, hand cases in `Europe/Athens` (B1-strategy-sdk AC-15, AC-17,
D-3; spec 6.1–6.3). 2025-01-15 is a Wednesday; server time is UTC+2 in winter."""

from datetime import UTC, datetime, timedelta

from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe

RULE = ServerTimeRule(zone="Europe/Athens")
H1, H4, D1 = Timeframe.H1, Timeframe.H4, Timeframe.D1
FAR = datetime(2030, 1, 1, tzinfo=UTC)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def m1(start: datetime, minutes: int, skip: range = range(0)) -> list[Bar]:
    times = [start + timedelta(minutes=i) for i in range(minutes) if i not in skip]
    return [Bar(t, 1.0, 1.0, 1.0, 1.0, 1, 1) for t in times]


def built(tfs: list[Timeframe], bars: list[Bar]) -> dict[Timeframe, list[ClosedBar]]:
    out = {}
    for tf in tfs:
        b = BarBuilder(tf, RULE)
        b.add(bars)
        out[tf] = b.closed()
    return out


# Two server days: 2025-01-14 00:00 to 2025-01-16 00:00 server = 01-13 22:00Z to 01-15 22:00Z.
DAYS = m1(utc(2025, 1, 13, 22), 48 * 60)


def test_h4_and_d1_closing_at_server_midnight_make_one_step_h4_first() -> None:
    _, out = steps(built([H4, D1], DAYS), FAR)
    every_4h = [utc(2025, 1, 14, 2) + timedelta(hours=4 * i) for i in range(12)]
    assert [s.time for s in out] == every_4h
    midnight = out[5]
    assert midnight.time == utc(2025, 1, 14, 22)  # 00:00 server on 2025-01-15
    assert [c.tf for c in midnight.closed] == [H4, D1]
    assert midnight.closed[0].bar.time_utc == utc(2025, 1, 14, 18)
    assert midnight.closed[1].bar.time_utc == utc(2025, 1, 13, 22)
    assert all(len(s.closed) == 1 for i, s in enumerate(out) if i not in (5, 11))


def test_timeframes_out_of_order_give_the_same_steps() -> None:
    # 6.2
    kept_a, a = steps(built([H4, D1], DAYS), FAR)
    kept_b, b = steps(built([D1, H4], DAYS), FAR)
    assert a == b
    assert list(kept_b) == [H4, D1] and kept_a == kept_b


def test_a_d1_close_inside_the_h1_break_is_a_d1_only_step() -> None:
    # 6.1: XAUUSD breaks 23:00–01:00 server: no M1 bar from 21:00Z to 23:00Z on 2025-01-14.
    bars = m1(utc(2025, 1, 13, 22), 48 * 60, skip=range(23 * 60, 25 * 60))
    _, out = steps(built([H1, D1], bars), FAR)
    at = {s.time: s for s in out}
    midnight = at[utc(2025, 1, 14, 22)]
    assert [c.tf for c in midnight.closed] == [D1]
    assert utc(2025, 1, 14, 21) in at  # the 22:00 server H1 closes at 23:00 server
    assert utc(2025, 1, 14, 23) not in at  # no 00:00 server H1 bar
    assert [c.tf for c in at[utc(2025, 1, 15, 0)].closed] == [H1]  # the 01:00 server H1


def test_a_bar_closing_after_now_is_dropped() -> None:
    # 6.3: now is 2025-01-15 10:30 server; the day's D1 and its 08:00 H4 are still forming.
    now = utc(2025, 1, 15, 8, 30)
    bars = [b for b in DAYS if b.time_utc < now]
    kept, out = steps(built([H4, D1], bars), now)
    assert [c.bar.time_utc for c in kept[D1]] == [utc(2025, 1, 13, 22)]
    assert kept[H4][-1].close_utc == utc(2025, 1, 15, 6)
    assert out[-1].time == utc(2025, 1, 15, 6)
    assert all(c.close_utc <= now for s in out for c in s.closed)


def test_a_bar_closing_exactly_at_now_is_kept() -> None:
    kept, _ = steps(built([D1], DAYS), utc(2025, 1, 15, 22))
    assert len(kept[D1]) == 2


def test_steps_are_in_time_order_and_cover_every_kept_bar() -> None:
    kept, out = steps(built([H1, H4, D1], DAYS), FAR)
    assert [s.time for s in out] == sorted({c.close_utc for v in kept.values() for c in v})
    assert sum(len(s.closed) for s in out) == sum(len(v) for v in kept.values())
    for s in out:
        assert [c.tf.bar for c in s.closed] == sorted(c.tf.bar for c in s.closed)
        assert all(c.close_utc == s.time for c in s.closed)
