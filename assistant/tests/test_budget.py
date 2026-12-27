"""The monthly budget's arithmetic and what the store holds for it (`A1-runtime-limits`)."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.app.traders import read_budget, usage_report
from assistant.domain.budget import Budget, month_start, parse_usd, resets_at, usd
from assistant.domain.usage import Purpose, Tokens, UsageEntry
from assistant.entrypoints.settings import Settings, SettingsError

NOW = datetime(2026, 12, 15, 10, 30, tzinfo=UTC)
DECEMBER = datetime(2026, 12, 1, tzinfo=UTC)
JANUARY = datetime(2027, 1, 1, tzinfo=UTC)
TICK = timedelta(microseconds=1)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def entry(
    started_at: datetime,
    cost: str | None,
    *,
    trader: str = "anna",
    purpose: Purpose = Purpose.CHAT,
    complete: bool = True,
) -> UsageEntry:
    return UsageEntry(
        trader_id=trader,
        purpose=purpose,
        provider="anthropic",
        model="m",
        tokens=Tokens(),
        cost_usd=None if cost is None else Decimal(cost),
        request_id=None,
        started_at=started_at,
        ended_at=started_at + timedelta(hours=1),
        complete=complete,
    )


@pytest.mark.parametrize(
    ("now", "start", "reset"),
    [
        (NOW, DECEMBER, JANUARY),
        (JANUARY, JANUARY, datetime(2027, 2, 1, tzinfo=UTC)),
        # 01:00 on 1 January at UTC+2 is still December in UTC
        (datetime(2027, 1, 1, 1, tzinfo=timezone(timedelta(hours=2))), DECEMBER, JANUARY),
    ],
)
def test_the_month_is_the_utc_calendar_month(now, start, reset) -> None:
    assert (month_start(now), resets_at(now)) == (start, reset)


@pytest.mark.parametrize("text", ["0", "200", "0.5", "161.20"])
def test_rl_ac6_an_amount_is_a_number_from_0_with_at_most_two_decimals(text: str) -> None:
    assert parse_usd(text) == Decimal(text)


@pytest.mark.parametrize("text", ["", "-1", "1.234", "1e3", "nan", "inf", "1,5", ".5", "5.", " 5"])
def test_rl_ac6_any_other_amount_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        parse_usd(text)


def test_money_is_shown_with_two_decimals_half_up() -> None:
    assert [usd(Decimal(d)) for d in ["0", "0.005", "161.2", "2.344999"]] == [
        "0.00",
        "0.01",
        "161.20",
        "2.34",
    ]


@pytest.mark.parametrize(
    ("spend", "budget", "used_up", "near"),
    [
        ("159.99", "200", False, False),
        ("160", "200", False, True),
        ("199.99", "200", False, True),
        ("200", "200", True, False),
        ("0", "0", True, False),
    ],
)
def test_a_budget_is_near_from_80_percent_and_used_up_from_100(
    spend: str, budget: str, used_up: bool, near: bool
) -> None:
    state = Budget(Decimal(spend), Decimal(budget), JANUARY)

    assert (state.used_up, state.near) == (used_up, near)


def test_rl_ac8_spend_counts_every_purpose_by_the_utc_month_of_the_start(store: Store) -> None:
    for e in [
        entry(DECEMBER - TICK, "100"),  # November, though it ends in December
        entry(DECEMBER, "1.0001"),
        entry(NOW, "2", purpose=Purpose.ALERT),
        entry(NOW, "4", purpose=Purpose.BRIEF),
        entry(NOW, "8", purpose=Purpose.EVAL),
        entry(NOW, "16", complete=False),
        entry(NOW, None),  # no reported cost adds nothing
        entry(JANUARY - TICK, "32"),  # ends in January
        entry(JANUARY, "64"),
        entry(NOW, "128", trader="boris"),
    ]:
        store.add_usage(e)

    spend = read_budget(store, "anna", Decimal("200"), NOW).spend

    assert spend == Decimal("63.0001")
    lines, _ = usage_report(store, DECEMBER.date(), (JANUARY - TICK).date())
    assert spend == sum(total.cost_usd for trader, _, total in lines if trader == "anna")


def test_an_own_budget_replaces_the_default_until_removed(store: Store) -> None:
    def budget(trader: str) -> Decimal:
        return read_budget(store, trader, Decimal("200"), NOW).budget

    store.set_budget("anna", Decimal("10.50"), NOW)
    store.set_budget("anna", Decimal("0"), NOW)

    assert (store.budget("anna"), budget("anna"), budget("boris")) == (0, 0, 200)

    store.set_budget("anna", None, NOW)

    assert (store.budget("anna"), budget("anna")) == (None, 200)


def test_a_budget_notice_is_added_once_a_month_per_trader(store: Store) -> None:
    assert store.add_budget_notice("anna", "2026-12")
    assert not store.add_budget_notice("anna", "2026-12")
    assert store.add_budget_notice("anna", "2027-01")
    assert store.add_budget_notice("boris", "2026-12")


def test_rl_ac7_the_default_budget_is_read_from_the_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRADER_MONTHLY_BUDGET_USD", "200")

    assert Settings.from_env().budget_default() == Decimal("200")


@pytest.mark.parametrize("value", ["", "-1", "much"])
def test_rl_ac7_a_missing_or_bad_default_budget_names_the_setting(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("TRADER_MONTHLY_BUDGET_USD", value)

    with pytest.raises(SettingsError, match="TRADER_MONTHLY_BUDGET_USD"):
        Settings.from_env().budget_default()
