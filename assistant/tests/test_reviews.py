"""Checking a stored batch: its flags, kind and fact bundle (`A2-discipline` AC-5, AC-15,
AC-16, AC-21, AC-22, AC-26, AC-27), on the real store."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.ports import ReviewBatch
from assistant.app.reviews import check_batches
from assistant.domain.accounts import (
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
)
from assistant.domain.discipline import Setting

NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
UPDATED = datetime(2026, 3, 10, 11, 0, tzinfo=UTC)
BALANCE = Decimal("100000")

# 15 minutes apart from nothing: no stop loss is its only flag
BARE = ClosedTrade(
    "XAUUSD", "buy", Decimal("1"), datetime(2026, 3, 10, 8, 0), datetime(2026, 3, 10, 9, 0),
    Decimal("2650"), Decimal("2660"), Decimal("1000"), Decimal("-7"), Decimal("0"),
    stop_loss=Decimal("0"), take_profit=Decimal("2670"),
)  # fmt: skip
# net -493, risk |2650-2645| * |-500/(2645-2650)| = 500 USD = 0.5 %: breaks no rule
LOSS = ClosedTrade(
    "XAUUSD", "buy", Decimal("1"), datetime(2026, 3, 10, 6, 0), datetime(2026, 3, 10, 7, 0),
    Decimal("2650"), Decimal("2645"), Decimal("-500"), Decimal("7"), Decimal("0"),
    stop_loss=Decimal("2645"), take_profit=Decimal("2660"),
)  # fmt: skip
POSITION = Position(
    "GBPUSD", "sell", Decimal("0.20"), datetime(2026, 3, 10, 10, 0), Decimal("1.2700"),
    stop_loss=Decimal("0"), take_profit=Decimal("0"), swap=Decimal("0"), profit=Decimal("3"),
)  # fmt: skip


def clean_trade(n: int) -> ClosedTrade:
    """One a day, so no rule is broken: risk 10 USD, ratio 2; net result 5."""
    opened = datetime(2026, 2, 1, 8, 0) + timedelta(days=n)
    return ClosedTrade(
        "EURUSD", "buy", Decimal("0.10"), opened, opened + timedelta(hours=1),
        Decimal("1.0850"), Decimal("1.0855"), Decimal("5"), Decimal("0"), Decimal("0"),
        stop_loss=Decimal("1.0840"), take_profit=Decimal("1.0870"),
    )  # fmt: skip


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def account(account_id: str) -> SourceAccount:
    return SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")


def link(store: Store, account_id: str = "11", zone: str | None = None) -> None:
    store.link_account("ann", AccountRead(account(account_id), "USD", None, []), zone, NOW)


def poll(
    store: Store,
    trades: list[ClosedTrade],
    positions: tuple[Position, ...] = (),
    account_id: str = "11",
    updated: datetime = UPDATED,
) -> None:
    state = AccountState(updated, BALANCE, BALANCE, positions)
    read = AccountRead(account(account_id), "USD", state, list(trades))
    store.save_account_read(account_id, read, NOW)


def checked(store: Store) -> ReviewBatch:
    """Checks the pending batches and returns the newest."""
    check_batches(store, NOW)
    return store.review_batches("checked")[-1]


def bundle(batch: ReviewBatch) -> dict[str, Any]:
    assert batch.bundle is not None
    return batch.bundle


def rules_of(batch: ReviewBatch) -> list[str]:
    return [f["rule"] for f in bundle(batch)["flags"]]


def test_dc_ac5_the_bundle_names_the_rule_not_checked_and_the_missing_value(
    store: Store,
) -> None:
    link(store)
    poll(store, [replace(clean_trade(0), stop_loss=None)])

    batch = checked(store)

    assert rules_of(batch) == []
    assert ("no_stop_loss", "stop loss") in {
        (u["rule"], u["missing"]) for u in bundle(batch)["not_checked"]
    }


def test_dc_ac15_checking_a_batch_stores_its_flags(store: Store) -> None:
    link(store)
    poll(store, [BARE])

    batch = checked(store)

    [flag] = store.flags("ann", "11")
    assert (flag.rule, flag.severity, flag.subject, flag.raised_at) == (
        "no_stop_loss",
        "severe",
        BARE,
        NOW,
    )
    assert (batch.kind, batch.state) == ("severe", "checked")
    assert check_batches(store, NOW) == 0  # checked once


def test_dc_ac16_a_position_still_open_at_the_next_poll_gets_no_second_flag(
    store: Store,
) -> None:
    link(store)
    poll(store, [], (POSITION,))
    first = checked(store)
    poll(store, [BARE], (POSITION,), updated=UPDATED + timedelta(hours=4))

    second = checked(store)

    assert rules_of(first) == ["no_stop_loss"]
    assert rules_of(second) == ["no_stop_loss"]  # on BARE only
    assert [f.subject for f in store.flags("ann", "11")].count(BARE) == 1
    assert len(store.flags("ann", "11")) == 2


def test_dc_ac16_a_second_trade_with_the_same_match_key_gets_its_own_flag(
    store: Store,
) -> None:
    link(store)
    poll(store, [BARE])
    first = checked(store)
    # an equal partial close of the same order: symbol, side, volume, open time and open price
    # as BARE, closed later at another price; a distinct stored trade
    twin = replace(BARE, closed=datetime(2026, 3, 10, 9, 30), close_price=Decimal("2665"))
    poll(store, [BARE, twin], updated=UPDATED + timedelta(hours=4))

    second = checked(store)

    assert rules_of(first) == ["no_stop_loss"]
    assert (rules_of(second), second.kind) == (["no_stop_loss"], "severe")  # never "clean"
    assert [f.subject for f in store.flags("ann", "11")] == [BARE, twin]


def test_dc_ac23_a_closed_trade_after_its_flagged_position_is_no_clean_batch(
    store: Store,
) -> None:
    link(store)
    position = replace(POSITION, symbol="XAUUSD", side="buy", volume=Decimal("1"))
    position = replace(position, opened=BARE.opened, open_price=BARE.open_price)
    poll(store, [], (position,))
    first = checked(store)
    poll(store, [BARE], updated=UPDATED + timedelta(hours=4))  # the position, now closed

    second = checked(store)

    # spec 6.7: the closed trade gets its own no_stop_loss, so no "no rule was broken" notice
    assert rules_of(first) == ["no_stop_loss"]
    assert (rules_of(second), second.kind) == (["no_stop_loss"], "severe")


def test_dc_ac21_a_changed_rule_applies_to_later_batches_only(store: Store) -> None:
    link(store)
    poll(store, [BARE])
    checked(store)
    store.set_discipline_rules("ann", {"no_stop_loss": Setting(on=False, threshold=None)})
    later = replace(BARE, opened=datetime(2026, 3, 11, 8, 0), closed=datetime(2026, 3, 11, 9, 0))
    poll(store, [later], updated=UPDATED + timedelta(days=1))

    batch = checked(store)

    assert (rules_of(batch), batch.kind) == ([], "clean")
    assert [f.rule for f in store.flags("ann", "11")] == ["no_stop_loss"]


def test_dc_ac22_one_threshold_holds_for_every_account(store: Store) -> None:
    # LOSS risks 0.5 % of its balance, above a threshold of 0.4 %
    store.set_discipline_rules("ann", {"risk_per_trade": Setting(True, Decimal("0.4"))})
    for account_id in ("11", "22"):
        link(store, account_id)
        poll(store, [LOSS], account_id=account_id)

    check_batches(store, NOW)

    for account_id in ("11", "22"):
        [flag] = store.flags("ann", account_id)
        assert (flag.rule, flag.threshold) == ("risk_per_trade", Decimal("0.4"))


def test_dc_ac26_the_bundle_holds_the_batch_and_nothing_else(store: Store) -> None:
    link(store, zone="Etc/GMT-2")  # broker time is UTC+2
    poll(store, [BARE], (POSITION,))

    batch = checked(store)

    shown = {
        "symbol": "XAUUSD",
        "side": "buy",
        "volume": "1",
        "opened": "2026-03-10T06:00:00Z",
        "closed": "2026-03-10T07:00:00Z",
        "open_price": "2650",
        "close_price": "2660",
        "stop_loss": "none",
        "take_profit": "2670",
        "net_result": "993",  # 1000 - 7 + 0
    }
    position = {
        "symbol": "GBPUSD",
        "side": "sell",
        "volume": "0.20",
        "opened": "2026-03-10T08:00:00Z",
        "open_price": "1.2700",
        "stop_loss": "none",
        "take_profit": "none",
        "swap": "0",
        "profit": "3",
    }
    flag = {
        "rule": "no_stop_loss",
        "severity": "severe",
        "threshold": "none",
        "measured": "none",
        "unit": "none",
        "raised_at": "2026-03-10T12:00:00Z",
        "earlier_trades_used": [],
    }
    assert bundle(batch) == {
        "account": {
            "name": "Demo 11",
            "currency": "USD",
            "balance": "100000",
            "updated": "2026-03-10T11:00:00Z",
        },
        "times": "UTC",
        "trades": [shown],
        "positions": [position],
        "flags": [
            flag | {"on": {"kind": "closed trade"} | shown},
            flag | {"on": {"kind": "open position"} | position},
        ],
        "not_checked": [],
    }


def test_dc_ac27_over_twenty_trades_only_the_flagged_and_used_ones_are_in_full(
    store: Store,
) -> None:
    link(store)
    # 19 trades that break nothing, a loss, and a trade 10 minutes after it closed
    revenge = replace(
        clean_trade(0),
        opened=datetime(2026, 3, 10, 7, 10),
        closed=datetime(2026, 3, 10, 7, 30),
    )
    poll(store, [*(clean_trade(n) for n in range(19)), LOSS, revenge])

    batch = checked(store)

    assert rules_of(batch) == ["revenge_entry"]
    assert [t["opened"] for t in bundle(batch)["trades"]] == [
        "2026-03-10T06:00:00",
        "2026-03-10T07:10:00",
    ]
    # 19 trades of net result 5
    assert bundle(batch)["other_trades"] == {"count": 19, "net_result": "95"}


def test_dc_ac27_an_unflagged_twin_of_a_flagged_trade_is_counted_among_the_rest(
    store: Store,
) -> None:
    link(store)
    # BARE has no stop loss; its twin (same match key, closed later at another price, with a
    # stop loss) breaks no rule: risk |2650 − 2645| × |1000 ÷ (2665 − 2650)| ≈ 333 USD of
    # 98,014 ≈ 0.34 %, reward 20 ÷ risk 5 = ratio 4, two positions open at 08:00
    twin = replace(
        BARE,
        closed=datetime(2026, 3, 10, 9, 30),
        close_price=Decimal("2665"),
        stop_loss=Decimal("2645"),
    )
    poll(store, [*(clean_trade(n) for n in range(19)), BARE, twin])

    batch = checked(store)

    assert rules_of(batch) == ["no_stop_loss"]
    assert [t["closed"] for t in bundle(batch)["trades"]] == ["2026-03-10T09:00:00"]
    # 19 trades of net result 5, and the twin's 1000 − 7 = 993: 95 + 993 = 1088
    assert bundle(batch)["other_trades"] == {"count": 20, "net_result": "1088"}


def test_dc_ac11_a_later_pending_batch_does_not_make_an_older_one_pass_the_count(
    store: Store,
) -> None:
    link(store)
    # ten trades of 2026-03-09 in one poll, one opened before them all in the next, both
    # pending: the older batch holds 10 trades of the day (not above 10); the later one makes
    # 11, so its trade carries the day's one flag (spec 6.4)
    day = [
        replace(
            clean_trade(0),
            opened=datetime(2026, 3, 9, 8 + n),
            closed=datetime(2026, 3, 9, 8 + n, 30),
        )
        for n in range(10)
    ]
    early = replace(
        clean_trade(0), opened=datetime(2026, 3, 9, 7), closed=datetime(2026, 3, 9, 7, 30)
    )
    poll(store, day)
    poll(store, [*day, early], updated=UPDATED + timedelta(hours=4))

    check_batches(store, NOW)
    older, later = store.review_batches("checked")

    assert (rules_of(older), rules_of(later)) == ([], ["overtrading"])
    assert [f.subject for f in store.flags("ann", "11") if f.rule == "overtrading"] == [early]


def test_dc_ac11_a_position_first_seen_by_a_later_pending_batch_does_not_make_an_older_one_cross(
    store: Store,
) -> None:
    link(store)
    # ten trades of 2026-03-09 in one poll, then a poll whose state first shows a position
    # opened that day, both pending: the older batch holds 10 trades of the day (not above
    # 10), as the position has not arrived yet; the later one makes 11 with only a position,
    # so the day is due
    day = [
        replace(
            clean_trade(0),
            opened=datetime(2026, 3, 9, 8 + n),
            closed=datetime(2026, 3, 9, 8 + n, 30),
        )
        for n in range(10)
    ]
    seen = replace(POSITION, opened=datetime(2026, 3, 9, 18), stop_loss=Decimal("1.2710"))
    poll(store, day)
    poll(store, day, (seen,), updated=UPDATED + timedelta(hours=4))

    check_batches(store, NOW)
    older, later = store.review_batches("checked")

    assert "overtrading" not in rules_of(older) + rules_of(later)
    assert store.overtrading_due("ann", "11") == {date(2026, 3, 9)}


def twin(n: int = 4) -> tuple[Position, ...]:
    """`n` equal positions (same symbol, side, volume, open time and price), stop loss set."""
    return (replace(POSITION, stop_loss=Decimal("1.2710")),) * n


def test_dc_ac12_identical_open_positions_of_one_poll_are_each_flagged(store: Store) -> None:
    link(store)
    # four equal positions open at 10:00 in one state: each opens while 4 are open, above 3
    poll(store, [], twin(4))

    batch = checked(store)

    assert rules_of(batch) == ["open_positions"] * 4
    flags = store.flags("ann", "11")
    assert [(f.rule, f.measured) for f in flags] == [("open_positions", Decimal(4))] * 4
    assert [len(f.used) for f in flags] == [3] * 4


def test_dc_ac12_an_identical_position_seen_by_a_later_poll_is_newly_seen(store: Store) -> None:
    link(store)
    store.set_discipline_rules("ann", {"open_positions": Setting(True, Decimal("1"))})
    # threshold 1: one position open is not above it; the next state shows a second, equal
    # one: newly seen, it opens while 2 are open, above 1, and is the only one flagged
    poll(store, [], twin(1))
    assert rules_of(checked(store)) == []

    poll(store, [], twin(2), updated=UPDATED + timedelta(hours=4))

    assert rules_of(checked(store)) == ["open_positions"]
    assert len(store.review_batches("checked")) == 2
    [flag] = store.flags("ann", "11")
    assert (flag.rule, flag.measured) == ("open_positions", Decimal(2))


def carried_day(store: Store) -> tuple[list[ClosedTrade], Position]:
    """Ten trades of 2026-03-09 linked by `asst account add` (not above 10), then a poll that
    brings only a position opened at 18:00: 11, so the day's flag is due (spec 6.16)."""
    day = [
        replace(
            clean_trade(0),
            opened=datetime(2026, 3, 9, 8 + n),
            closed=datetime(2026, 3, 9, 8 + n, 30),
        )
        for n in range(10)
    ]
    store.link_account("ann", AccountRead(account("11"), "USD", None, list(day)), None, NOW)
    seen = Position(
        "GBPUSD", "buy", Decimal("0.10"), datetime(2026, 3, 9, 18, 0), Decimal("1.2700"),
        stop_loss=Decimal("1.2690"), take_profit=Decimal("1.2720"),
    )  # fmt: skip
    poll(store, day, (seen,))
    return day, seen


def closed_of(seen: Position) -> ClosedTrade:
    assert seen.opened is not None
    return ClosedTrade(
        seen.symbol, seen.side, seen.volume, seen.opened, seen.opened + timedelta(hours=1),
        seen.open_price, Decimal("1.2710"), Decimal("10"), Decimal("0"), Decimal("0"),
        stop_loss=seen.stop_loss, take_profit=seen.take_profit,
    )  # fmt: skip


def test_dc_ac11_a_poll_of_only_positions_passes_the_flag_to_the_next_closed_trade(
    store: Store,
) -> None:
    day, seen = carried_day(store)

    assert "overtrading" not in rules_of(checked(store))
    assert store.overtrading_due("ann", "11") == {date(2026, 3, 9)}

    # the next poll brings the position's own closed trade: it carries the flag, count 11
    own = closed_of(seen)
    poll(store, [*day, own], updated=UPDATED + timedelta(hours=4))

    assert rules_of(checked(store)) == ["overtrading"]
    (flag,) = [f for f in store.flags("ann", "11") if f.rule == "overtrading"]
    assert (flag.subject, flag.measured, flag.day) == (own, Decimal(11), date(2026, 3, 9))
    assert store.overtrading_due("ann", "11") == frozenset()


def test_dc_ac16_overtrading_is_raised_once_a_day_across_polls(store: Store) -> None:
    day, seen = carried_day(store)
    own = closed_of(seen)
    poll(store, [*day, own], updated=UPDATED + timedelta(hours=4))
    check_batches(store, NOW)
    # threshold raised to 11 since: one more trade takes the day from 11 to 12, above it
    # again, but the day already has its flag
    store.set_discipline_rules("ann", {"overtrading": Setting(True, Decimal("11"))})
    more = replace(
        clean_trade(0), opened=datetime(2026, 3, 9, 20), closed=datetime(2026, 3, 9, 20, 30)
    )
    poll(store, [*day, own, more], updated=UPDATED + timedelta(hours=8))

    assert rules_of(checked(store)) == []
    assert [f.subject for f in store.flags("ann", "11") if f.rule == "overtrading"] == [own]


def test_dc_ac23_a_russian_notice_says_not_provided_in_russian() -> None:
    from assistant.domain.reviews import clean_text, failed_text

    given = {
        "account": {"name": "not provided", "updated": "not provided"},
        "trades": [{}],
        "flags": [
            {
                "rule": "no_stop_loss",
                "threshold": "none",
                "on": {"symbol": "not provided", "closed": "not provided"},
            }
        ],
    }

    texts = clean_text(given, "ru", UTC) + failed_text(given, "ru", UTC)

    assert "not provided" not in texts
    assert "не указано" in texts
