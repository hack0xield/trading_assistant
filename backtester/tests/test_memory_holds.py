"""The SQLite memory holds (B4-jobs AC-17–AC-19)."""

import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backtester.adapters.storage.memory_holds import SqliteMemoryBudget

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def now(self) -> datetime:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


def budget(path: Path, clock: Clock, sleep=None, renew_every: float = 10.0) -> SqliteMemoryBudget:
    return SqliteMemoryBudget(path, clock.now, sleep or clock.sleep, renew_every)


def test_acquire_alone_holds_without_waiting(tmp_path: Path) -> None:
    clock, lines = Clock(), []
    b = budget(tmp_path / "c.sqlite", clock)
    b.acquire("a", 1000, 2000, lines.append)
    assert lines == []
    assert [(h.hold_id, h.estimate_mib, h.state) for h in b.holds()] == [("a", 1000, "held")]
    b.release("a")
    assert b.holds() == []


def test_second_waits_until_the_first_releases(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite"
    clock, lines = Clock(), []
    first = budget(path, clock)
    first.acquire("a", 1500, 2000, lines.append)
    polls = []

    def sleep(seconds: float) -> None:
        polls.append(seconds)
        clock.sleep(seconds)
        if len(polls) == 3:
            first.release("a")

    second = budget(path, clock, sleep)
    second.acquire("b", 1000, 2000, lines.append)
    assert polls == [1.0, 1.0, 1.0]
    assert lines == [
        "waiting for memory: this run needs about 1000 MiB; 1500 of 2000 MiB held by 1 other runs"
    ]  # once
    assert [(h.hold_id, h.state) for h in second.holds()] == [("b", "held")]
    second.release("b")


def test_lapsed_renewal_stops_counting_after_60_s(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite"
    clock, lines = Clock(), []
    dead = budget(path, clock, renew_every=10_000.0)  # its renewer never fires
    dead.acquire("dead", 1900, 2000, lines.append)
    polls = []

    def sleep(seconds: float) -> None:
        polls.append(clock.now())
        clock.sleep(seconds)

    other = budget(path, clock, sleep, renew_every=10_000.0)
    other.acquire("b", 500, 2000, lines.append)
    assert len(polls) == 60  # waits through 59 s, admitted at 60 s
    assert clock.now() == T0 + timedelta(seconds=60)
    assert len(lines) == 1


def test_renewer_updates_the_row(tmp_path: Path) -> None:
    clock = Clock()
    b = budget(tmp_path / "c.sqlite", clock, renew_every=0.01)
    b.acquire("a", 100, 2000, lambda _: None)
    clock.t = T0 + timedelta(seconds=30)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if b.holds()[0].renewed_utc == clock.t:
            break
        time.sleep(0.01)
    assert b.holds()[0].renewed_utc == clock.t
    b.release("a")


def test_interrupted_wait_drops_the_row(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite"
    clock = Clock()
    budget(path, clock).acquire("a", 1500, 2000, lambda _: None)

    def sleep(_: float) -> None:
        raise KeyboardInterrupt

    waiter = budget(path, clock, sleep)
    with pytest.raises(KeyboardInterrupt):
        waiter.acquire("b", 1000, 2000, lambda _: None)
    assert [h.hold_id for h in waiter.holds()] == ["a"]


@pytest.mark.slow
def test_waiters_start_in_arrival_order(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite"
    clock = Clock()
    holder = budget(path, clock)
    holder.acquire("a", 2000, 2000, lambda _: None)
    order: list[str] = []
    gate = threading.Lock()

    def waiter(hold_id: str, delay: float) -> None:
        time.sleep(delay)
        b = SqliteMemoryBudget(path, lambda: datetime.now(UTC), lambda s: time.sleep(s / 100))
        b.acquire(hold_id, 1500, 2000, lambda _: None)
        with gate:
            order.append(hold_id)
        time.sleep(0.05)
        b.release(hold_id)

    threads = [threading.Thread(target=waiter, args=(h, d)) for h, d in (("w1", 0), ("w2", 0.3))]
    for t in threads:
        t.start()
    time.sleep(0.6)
    holder.release("a")
    for t in threads:
        t.join(timeout=20)
    assert order == ["w1", "w2"]
