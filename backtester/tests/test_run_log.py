"""The run log rows (B2-run-panels AC-9–AC-14)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.runs.log import (
    LEVELS,
    SOURCES,
    LogRow,
    back_row,
    failed_row,
    gap_length,
    lost_row,
    order_row,
    requote_row,
    run_log,
    run_row,
    trade_row,
    warning_source,
)

START = datetime(2025, 1, 6, tzinfo=UTC)


def day_start(d: date) -> datetime:
    # A broker day starting at 22:00 UTC the evening before (UTC+2 server time).
    return datetime(d.year, d.month, d.day, tzinfo=UTC) - timedelta(hours=2)


def trade(exit_time: datetime, ambiguous: bool = False) -> Trade:
    return Trade(1, START, 1.1, exit_time, 1.1, 1.0, 0.0, 0.0, "sl", ambiguous=ambiguous)


def quality(**kw) -> dict:
    base = {"gaps": [], "outliers": [], "missing_sessions": []}
    return base | kw


def gap(start: str, end: str, minutes: int) -> dict:
    return {"start_utc": start, "end_utc": end, "minutes": minutes}


def row(t: datetime, level: str, source: str, message: str, trade: int | None = None) -> LogRow:
    return LogRow(t, level, source, message, trade, None, None)


def test_levels_and_sources() -> None:
    assert LEVELS == ("info", "warning", "error")
    assert SOURCES == ("price_data", "reference_data", "costs", "execution", "run")


@pytest.mark.parametrize(
    ("minutes", "text"),
    [(30, "30 m"), (46, "46 m"), (59, "59 m"), (60, "1 h 00 m"), (125, "2 h 05 m"),
     (1_565, "26 h 05 m")],
)  # fmt: skip
def test_gap_length(minutes: int, text: str) -> None:
    # AC-10: 125 minutes = 2 h 5 m; 1,565 = 26 h 5 m, hours count on past a day
    assert gap_length(minutes) == text


@pytest.mark.parametrize(
    ("line", "source"),
    [
        # AC-14: each warning line the code prints today
        ("warning: dataset cme_margins v3 missing", "reference_data"),  # app/backtest.py
        ("warning: dataset cme_margins v3 changed", "reference_data"),
        (
            "warning: dataset trading_calendar v2 covers 2025-01-01 00:00 – 2025-03-01 00:00, "
            "not the whole run period",
            "reference_data",
        ),  # app/datasets.py coverage_notes
        ("warning: EURUSD 2025-01 v1 missing", "price_data"),  # app/market_data.py
        ("warning: EURUSD 2025-01 v2 changed", "price_data"),
        ("warning: short history accepted: running from 2025-01-06", "price_data"),
        (
            "warning: 12 of 1440 M1 bars have spread 0; set costs.min_spread_points",
            "costs",
        ),
        (
            "warning: this run may need about 900 MiB for 2000000 M1 bars; RUN_MEMORY_MIB on "
            "this target is 600 MiB, so it may run out of memory",
            "run",
        ),  # domain/runs/memory.py
        ("warning: engine version 1, now 2", "run"),  # domain/runs/record.py
        ("warning: strategy type version none, now 3", "run"),
        ("warning: fill model version 1, now 2", "run"),
        ("warning: app_version 0.1.0, now 0.2.0", "run"),
        ("warning: something new", "run"),
    ],
)
def test_warning_source(line: str, source: str) -> None:
    text = line.removeprefix("warning: ")
    assert warning_source(text) == source
    rows = run_log([line], None, [], "EURUSD", START, day_start)
    assert rows == [row(START, "warning", source, text)]


def test_gap_rows() -> None:
    q = quality(
        gaps=[
            gap("2025-01-07T10:00:00Z", "2025-01-07T12:05:00Z", 125),
            gap("2025-01-08T03:00:00Z", "2025-01-08T03:46:00Z", 46),
        ]
    )
    assert run_log([], q, [], "EURUSD", START, day_start) == [
        row(
            datetime(2025, 1, 7, 10, tzinfo=UTC),
            "warning",
            "price_data",
            "No EURUSD M1 bars for 2 h 05 m on an open day.",
        ),
        row(
            datetime(2025, 1, 8, 3, tzinfo=UTC),
            "warning",
            "price_data",
            "No EURUSD M1 bars for 46 m on an open day.",
        ),
    ]


def test_outlier_rows() -> None:
    q = quality(
        outliers=[
            {"time_utc": "2025-01-07T10:00:00Z", "reason": "invalid"},
            {"time_utc": "2025-01-07T11:00:00Z", "reason": "range"},
        ]
    )
    assert run_log([], q, [], "XAUUSD", START, day_start) == [
        row(
            datetime(2025, 1, 7, 10, tzinfo=UTC),
            "warning",
            "price_data",
            "Outlier XAUUSD M1 bar: invalid prices.",
        ),
        row(
            datetime(2025, 1, 7, 11, tzinfo=UTC),
            "warning",
            "price_data",
            "Outlier XAUUSD M1 bar: range over 25 times the day's median.",
        ),
    ]


def test_closed_weekday_rows_start_at_the_broker_day() -> None:
    q = quality(missing_sessions=["2025-01-08"])
    assert run_log([], q, [], "EURUSD", START, day_start) == [
        row(
            datetime(2025, 1, 7, 22, tzinfo=UTC),
            "info",
            "price_data",
            "No session: the trading calendar marks this weekday closed.",
        )
    ]


def test_ambiguous_trade_rows() -> None:
    exit_ = datetime(2025, 1, 9, 15, tzinfo=UTC)
    trades = [trade(START), trade(exit_, ambiguous=True), trade(START)]
    assert run_log([], None, trades, "EURUSD", START, day_start) == [
        row(
            exit_,
            "warning",
            "execution",
            "Stop loss and take profit were both inside one M1 bar; the worse outcome counts.",
            trade=2,
        )
    ]


def test_rows_are_sorted_by_time_and_ties_keep_creation_order() -> None:
    # AC-9: a warning line, a gap and an ambiguous trade all at the period start
    q = quality(
        gaps=[
            gap("2025-01-07T00:00:00Z", "2025-01-07T01:00:00Z", 60),
            gap("2025-01-06T00:00:00Z", "2025-01-06T01:00:00Z", 60),
        ],
        outliers=[{"time_utc": "2025-01-06T00:00:00Z", "reason": "invalid"}],
        missing_sessions=["2025-01-08"],
    )
    trades = [trade(START, ambiguous=True)]
    rows = run_log(["warning: b", "warning: a"], q, trades, "EURUSD", START, day_start)
    assert [(r.time_utc, r.message) for r in rows] == [
        (START, "b"),
        (START, "a"),
        (START, "No EURUSD M1 bars for 1 h 00 m on an open day."),
        (START, "Outlier EURUSD M1 bar: invalid prices."),
        (START, "Stop loss and take profit were both inside one M1 bar; the worse outcome counts."),
        (
            datetime(2025, 1, 7, tzinfo=UTC),
            "No EURUSD M1 bars for 1 h 00 m on an open day.",
        ),
        (
            datetime(2025, 1, 7, 22, tzinfo=UTC),
            "No session: the trading calendar marks this weekday closed.",
        ),
    ]


def test_a_clean_run_has_no_rows() -> None:
    assert run_log([], quality(), [trade(START)], "EURUSD", START, day_start) == []


def test_rows_are_frozen() -> None:
    r = row(START, "info", "run", "x")
    with pytest.raises(AttributeError):
        r.level = "error"  # type: ignore[misc]


# B3-live-events AC-5–AC-11: the rows of a live or signal run


def test_events_ac_5_order_rows_name_the_event_type_side_volume_price_and_reason() -> None:
    t = START + timedelta(minutes=3)
    placed = OrderEvent(4, t, "placed", "limit", "buy", 0.2, 1.095, 1.09, 1.11)
    filled = OrderEvent(4, t, "filled", "limit", "buy", 0.2, 1.095, fill_price=1.0951)
    refused = OrderEvent(5, t, "rejected", "market", "sell", 0.1, reason="MT5 10019: No money")
    hit = OrderEvent(None, t, "filled", "position", "sell", 0.2, fill_price=1.09,
                     reason="stop_loss")  # fmt: skip
    assert [order_row(e) for e in (placed, filled, refused, hit)] == [
        LogRow(t, "info", "execution", "Order placed: limit buy 0.2 lots at 1.095.", None, 4, None),
        LogRow(t, "info", "execution", "Order filled: limit buy 0.2 lots at 1.0951.", None, 4,
               None),
        LogRow(t, "warning", "execution",
               "Order rejected: market sell 0.1 lots; reason: MT5 10019: No money.", None, 5, None),
        LogRow(t, "info", "execution", "Position filled: sell 0.2 lots at 1.09; reason: stop_loss.",
               None, None, None),
    ]  # fmt: skip


def test_events_ac_6_a_trade_row_names_its_exit_reason_and_net_pnl() -> None:

    exit_ = START + timedelta(hours=1)
    t = Trade(1, START, 1.1, exit_, 1.0995, 0.1, -5.0, -8.12, "stop_loss", commission=-0.6,
              swap=-2.52)  # fmt: skip
    assert trade_row(3, t) == LogRow(
        exit_, "info", "execution", "Trade 3 closed by stop_loss: net P&L -8.12 USD.", 3, None,
        None,
    )  # fmt: skip


def test_events_ac_7_a_requote_row_names_the_code_comment_and_try() -> None:

    assert requote_row(START, 2, 10020, "Prices changed", 3) == LogRow(
        START, "warning", "execution", "MT5 requoted try 3: 10020 Prices changed.", None, 2, None
    )


def test_events_ac_8_run_rows_say_start_resume_or_stop() -> None:

    a, b = START + timedelta(minutes=4), START + timedelta(minutes=9)
    assert [run_row(START, k).message for k in ("started", "stopped")] == [
        "Run started.",
        "Run stopped.",
    ]
    resumed = run_row(START, "resumed", (a, b))
    assert resumed == LogRow(
        START, "info", "run",
        "Run resumed after a restart of the live service; the steps from 2025-01-06 00:04 UTC "
        "to 2025-01-06 00:09 UTC got no order.", None, None, None,
    )  # fmt: skip
    assert run_row(START, "resumed").message.endswith("; every step got its orders.")


def test_events_ac_9_a_failed_row_is_an_error_with_the_run_error() -> None:

    assert failed_row(START, "boom") == LogRow(
        START, "error", "run", "Run failed: boom", None, None, None
    )


def test_events_ac_10_and_11_outage_rows() -> None:
    assert lost_row(START, "MT5 bridge unavailable") == LogRow(
        START, "warning", "run", "MT5 has not answered for 60 s or more: MT5 bridge unavailable",
        None, None, None,
    )  # fmt: skip
    assert back_row(START, 125).message == "MT5 answers again after 2 h 05 m."
    assert back_row(START, 1).message == "MT5 answers again after 1 m."
