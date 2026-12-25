"""`asst usage` (`A0-runtime` AC-30)."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.domain.usage import Purpose, Tokens, UsageEntry
from assistant.entrypoints.cli import main

HEADER = "trader purpose calls incomplete input output cache_read cache_write cost_usd".split()


def at(day: int, hour: int = 12, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute, second, tzinfo=UTC)


def entry(trader, purpose, started, tokens, cost, complete=True) -> UsageEntry:
    return UsageEntry(trader, purpose, "anthropic", "m", tokens,
                      None if cost is None else Decimal(cost), None, started, started,
                      complete)  # fmt: skip


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Store:
    path = tmp_path / "assistant.sqlite3"
    monkeypatch.setenv("ASSISTANT_DB", str(path))
    return Store.open(path)


def usage(capsys: pytest.CaptureFixture[str], first: str, last: str) -> list[list[str]]:
    assert main(["usage", "--from", first, "--to", last]) == 0
    return [line.split() for line in capsys.readouterr().out.splitlines()]


def test_rt_ac30_sums_each_trader_and_purpose_over_the_utc_days(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    for e in [
        entry("boris", Purpose.CHAT, at(2), Tokens(input=7), None, complete=False),
        entry("boris", Purpose.CHAT, at(2), Tokens(1, 2, 3, 4), "0.5"),
        entry("anna", Purpose.EVAL, at(3, 23, 59, 59), Tokens(5, 5, 5, 5), "0.00012"),
        entry("anna", Purpose.CHAT, at(2, 0), Tokens(10, 20, 30, 40), "0.25"),
        entry("anna", Purpose.CHAT, at(3), Tokens(1, 1, 1, 1), "0.125"),
        entry("anna", Purpose.CHAT, at(1, 23, 59, 59), Tokens(900, 900, 900, 900), "9"),
        entry("anna", Purpose.CHAT, at(4, 0), Tokens(900, 900, 900, 900), "9"),
    ]:
        store.add_usage(e)

    lines = usage(capsys, "2026-03-02", "2026-03-03")

    assert lines == [
        HEADER,
        ["anna", "chat", "2", "0", "11", "21", "31", "41", "0.3750"],
        ["anna", "eval", "1", "0", "5", "5", "5", "5", "0.0001"],
        ["boris", "chat", "2", "1", "8", "2", "3", "4", ">=0.5000"],
        ["total", "-", "5", "1", "24", "28", "39", "50", ">=0.8751"],
    ]


def test_rt_ac30_a_range_without_calls_prints_a_total_of_zero(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = usage(capsys, "2026-03-02", "2026-03-02")

    assert lines == [HEADER, ["total", "-", "0", "0", "0", "0", "0", "0", "0.0000"]]


def test_a_range_that_ends_before_it_starts_is_refused(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["usage", "--from", "2026-03-03", "--to", "2026-03-02"]) == 1

    assert "--to" in capsys.readouterr().err
