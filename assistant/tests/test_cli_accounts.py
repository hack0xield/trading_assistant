"""`asst account list` and `asst account probe` (`A0-account-source` AC-2, AC-5 to AC-15)."""

import io
from argparse import Namespace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from assistant.adapters.store import Store
from assistant.app.accounts import AccountSourceError
from assistant.app.guard import check_guard
from assistant.domain.accounts import (
    AccountInfo,
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
    Transfer,
)
from assistant.domain.challenge import merge
from assistant.entrypoints import account_cli
from assistant.entrypoints.cli import main
from assistant.entrypoints.settings import Settings

ENV = {"MYFXBOOK_EMAIL": "admin@example.test", "MYFXBOOK_PASSWORD": "secret-password"}


class FakeSource:
    def __init__(self, accounts=(), info=None, positions=(), history=(), error=None) -> None:
        self._accounts = list(accounts)
        self._info = info or AccountInfo()
        self._positions = list(positions)
        self._history = list(history)
        self._error = error
        self.range: tuple[datetime, datetime] | None = None

    def _check(self) -> None:
        if self._error:
            raise self._error

    def accounts(self):
        self._check()
        return self._accounts

    def info(self, account_id):
        self._check()
        return self._info

    def positions(self, account_id):
        return self._positions

    def history(self, account_id, start, end):
        self.range = (start, end)
        return self._history


class Factory:
    """`make_source` for a test: hands out one fake and records the zone it was given."""

    def __init__(self, source: FakeSource | None = None) -> None:
        self.source = source or FakeSource()
        self.calls: list[ZoneInfo | None] = []

    def __call__(self, settings, zone):
        self.calls.append(zone)
        return self.source


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ASST_TIMEZONE", raising=False)
    monkeypatch.setenv("ASSISTANT_DB", str(tmp_path / "assistant.sqlite3"))
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def zones_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "account-time-zones.json"
    path.write_text('{"myfxbook": null}')
    monkeypatch.setattr(account_cli, "ZONES_FILE", path)
    return path


def run(capsys, factory: Factory, *argv: str) -> tuple[int, list[str], str]:
    code = main(["account", *argv], make_source=factory)
    captured = capsys.readouterr()
    return code, captured.out.splitlines(), captured.err


def test_acc_ac5_one_line_per_account(capsys: pytest.CaptureFixture[str]) -> None:
    accounts = [
        SourceAccount("11", "5001", "MetaQuotes-Demo", "First\x1b[2J one"),
        SourceAccount("12"),
    ]

    code, out, _ = run(capsys, Factory(FakeSource(accounts=accounts)), "list")

    assert code == 0
    assert out == [
        "id 11  login 5001  server MetaQuotes-Demo  name First[2J one  not connected",
        "id 12  login not provided  server not provided  name not provided  not connected",
    ]


def test_acc_ac6_no_account_is_said_with_myfxbook(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, Factory(), "list")

    assert (code, out) == (0, ["no account at Myfxbook for our login"])


def test_acc_ac7_ac8_ac9_ac12_the_probe_prints_the_account_positions_and_history(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, zones_file: Path
) -> None:
    monkeypatch.setenv("ASST_TIMEZONE", "Europe/Kyiv")
    source = FakeSource(
        info=AccountInfo("USD", 100, Decimal("1000"), Decimal("1005.456"),
                         datetime(2026, 1, 5, 10, 0, tzinfo=UTC)),
        positions=[
            Position("EURUSD", "buy", Decimal("0.10"), datetime(2026, 7, 1, 9, 0, tzinfo=UTC),
                     Decimal("1.08500"), Decimal("1.08000"), Decimal("1.09000"), Decimal("-0.5"),
                     Decimal("5")),
        ],
        history=[
            ClosedTrade("XAUUSD", "sell", Decimal("1"), datetime(2026, 1, 2, 8, 0),
                        datetime(2026, 1, 2, 9, 30), Decimal("2650.10"), Decimal("2640.00"),
                        Decimal("1010"), Decimal("-7"), Decimal("0")),
            Transfer("deposit", datetime(2026, 1, 1, 12, 0, tzinfo=UTC), Decimal("500")),
        ],
    )  # fmt: skip

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-31"
    )

    assert code == 0
    assert out == [
        "account 11 at Myfxbook",
        "currency: USD",
        "leverage: 1:100",
        "balance: 1000.00 USD",
        "equity: 1005.46 USD",
        "updated: 2026-01-05 12:00:00 +02:00",
        "open positions: 1",
        "  EURUSD buy  volume 0.10  opened 2026-07-01 12:00:00 +03:00  open price 1.08500  "
        "stop loss 1.08000  take profit 1.09000  swap -0.50 USD  profit 5.00 USD",
        "closed trades and transfers, 2026-01-01 to 2026-01-31 (not converted): 2",
        "  deposit  time 2026-01-01 14:00:00 +02:00  amount 500.00 USD",
        "  XAUUSD sell  volume 1  opened 2026-01-02 08:00:00 (not converted)  "
        "closed 2026-01-02 09:30:00 (not converted)  open price 2650.10  close price 2640.00  "
        "profit 1010.00 USD  commission -7.00 USD  swap 0.00 USD",
    ]


def test_acc_ac11_the_probe_shows_a_stop_loss_given_as_0_as_none(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    source = FakeSource(positions=[Position(stop_loss=Decimal(0), take_profit=Decimal(0))])

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-01"
    )

    line = next(x for x in out if x.startswith("  "))
    assert code == 0
    assert "stop loss none  take profit none" in line


def test_acc_ac11_a_field_the_source_does_not_give_is_not_provided(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    source = FakeSource(
        positions=[Position()],
        history=[Transfer(at=datetime(2026, 1, 1, tzinfo=UTC))],
    )

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-01"
    )

    n = "not provided"
    assert code == 0
    assert out[1:] == [
        f"currency: {n}",
        f"leverage: {n}",
        f"balance: {n}",
        f"equity: {n}",
        f"updated: {n}",
        "open positions: 1",
        f"  symbol {n} side {n}  volume {n}  opened {n}  open price {n}  stop loss {n}  "
        f"take profit {n}  swap {n}  profit {n}",
        "closed trades and transfers, 2026-01-01 to 2026-01-01 (not converted): 1",
        f"  transfer of kind {n}  time 2026-01-01 00:00:00 +00:00  amount {n}",
    ]


@pytest.mark.parametrize(
    ("first", "last", "days"),
    [
        (None, None, (date(2026, 3, 1), date(2026, 3, 30))),
        (date(2026, 3, 29), None, (date(2026, 3, 29), date(2026, 3, 30))),
        (None, date(2026, 2, 28), (date(2026, 1, 30), date(2026, 2, 28))),
    ],
)
def test_acc_ac9_a_missing_end_of_the_range_is_filled_in(
    zones_file: Path, first: date | None, last: date | None, days: tuple[date, date]
) -> None:
    factory = Factory()
    args = Namespace(action="probe", account_id="11", first_day=first, last_day=last)

    code = account_cli.run(args, Settings.from_env(), factory, date(2026, 3, 30), io.StringIO())

    start, end = factory.source.range
    assert (code, start.date(), end.date()) == (0, *days)


def test_acc_a_range_that_ends_before_it_starts_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory = Factory()

    code, out, err = run(
        capsys, factory, "probe", "11", "--from", "2026-03-03", "--to", "2026-03-02"
    )

    assert (code, out, factory.calls) == (1, [], [])
    assert "--to" in err


@pytest.mark.parametrize("argv", [["list"], ["probe", "11"]])
@pytest.mark.parametrize("name", ["MYFXBOOK_EMAIL", "MYFXBOOK_PASSWORD"])
@pytest.mark.parametrize("absent", [False, True])
def test_acc_ac2_an_empty_or_absent_credential_is_named_and_no_source_is_built(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    name: str,
    absent: bool,
) -> None:
    if absent:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, "")
    factory = Factory()

    code, out, err = run(capsys, factory, *argv)

    assert (code, out, factory.calls) == (1, [], [])
    assert name in err


def test_acc_ac12_the_probe_converts_by_the_myfxbook_zone_of_the_file(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.write_text('{"myfxbook": "Europe/Kyiv"}')
    factory = Factory()

    code, _, _ = run(capsys, factory, "probe", "11")

    assert (code, factory.calls) == (0, [ZoneInfo("Europe/Kyiv")])


def test_acc_ac12_the_list_needs_no_zone_file(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.unlink()
    factory = Factory()

    code, _, _ = run(capsys, factory, "list")

    assert (code, factory.calls) == (0, [None])


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (AccountSourceError("refused", "Wrong\x07 password"),
         ["Myfxbook refused our credentials", "Wrong password"]),  # AC-13
        (AccountSourceError("unknown_account", "no such account"),
         ["Myfxbook does not hold account 11", "no such account"]),  # AC-14
        (AccountSourceError("unavailable", "no answer in 30 s"),
         ["Myfxbook is unavailable", "no answer in 30 s"]),  # AC-15
    ],
)  # fmt: skip
def test_acc_ac13_ac14_ac15_a_source_error_exits_1_with_its_message(
    capsys: pytest.CaptureFixture[str],
    zones_file: Path,
    error: AccountSourceError,
    words: list[str],
) -> None:
    code, out, err = run(capsys, Factory(FakeSource(error=error)), "probe", "11")

    assert (code, out) == (1, [])
    for word in words:
        assert word in err


@pytest.mark.parametrize(
    ("content", "wrong"),
    [
        (None, "cannot be read"),
        ("{", "not valid JSON"),
        ("{}", "no value for myfxbook"),
        ('{"myfxbook": "Mars/Base"}', "Mars/Base"),
        ('{"myfxbook": 2}', "myfxbook"),
    ],
)
def test_acc_a_zone_file_the_probe_cannot_use_is_refused_by_name(
    capsys: pytest.CaptureFixture[str], zones_file: Path, content: str | None, wrong: str
) -> None:
    if content is None:
        zones_file.unlink()
    else:
        zones_file.write_text(content)
    factory = Factory()

    code, out, err = run(capsys, factory, "probe", "11")

    assert (code, out, factory.calls) == (1, [], [])
    assert str(zones_file) in err and wrong in err


def test_acc_the_shipped_zone_file_loads() -> None:
    zone = account_cli.load_zone(account_cli.ZONES_FILE)

    assert zone is None or isinstance(zone, ZoneInfo)


def test_acc_ac9_the_heading_says_utc_while_the_file_holds_a_zone(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.write_text('{"myfxbook": "Europe/Kyiv"}')
    source = FakeSource(history=[Transfer("deposit", datetime(2026, 1, 1, tzinfo=UTC))])

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-01"
    )

    assert code == 0
    assert "closed trades and transfers, 2026-01-01 to 2026-01-01 (UTC): 1" in out


def test_acc_ac8_the_probe_prints_positions_in_open_time_order(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    source = FakeSource(
        positions=[
            Position("GBPUSD", opened=datetime(2026, 1, 3, tzinfo=UTC)),
            Position("EURUSD", opened=datetime(2026, 1, 1, tzinfo=UTC)),
            Position("USDJPY", opened=datetime(2026, 1, 2, tzinfo=UTC)),
        ]
    )

    code, out, _ = run(capsys, Factory(source), "probe", "11")

    shown = [line.split()[0] for line in out if line.startswith("  ")]
    assert (code, shown) == (0, ["EURUSD", "USDJPY", "GBPUSD"])


def test_acc_ac12_an_unknown_display_zone_shows_utc(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, zones_file: Path
) -> None:
    monkeypatch.setenv("ASST_TIMEZONE", "Mars/Base")
    source = FakeSource(info=AccountInfo(updated=datetime(2026, 1, 5, 10, 0, tzinfo=UTC)))

    code, out, _ = run(capsys, Factory(source), "probe", "11")

    assert code == 0
    assert "updated: 2026-01-05 10:00:00 +00:00" in out


CAP_LINE = "older entries in the range may be missing: Myfxbook returns only its last 50 entries"


@pytest.mark.parametrize(("entries", "shown"), [(50, True), (49, False)])
def test_acc_ac23_a_history_at_myfxbooks_cap_of_50_is_said(
    capsys: pytest.CaptureFixture[str], zones_file: Path, entries: int, shown: bool
) -> None:
    history = [
        Transfer("deposit", datetime(2026, 1, 1, 0, n, tzinfo=UTC), Decimal("1"))
        for n in range(entries)
    ]

    code, out, _ = run(
        capsys, Factory(FakeSource(history=history)), "probe", "11",
        "--from", "2026-01-01", "--to", "2026-01-01",
    )  # fmt: skip

    assert code == 0
    assert out.count(CAP_LINE) == shown
    if shown:
        assert out[-1] == CAP_LINE


def test_acc_ac23_the_cap_line_shows_when_the_range_keeps_fewer_than_50(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    history = [
        Transfer("deposit", datetime(2025, 6, 1, 0, n, tzinfo=UTC), Decimal("1")) for n in range(49)
    ] + [Transfer("deposit", datetime(2026, 1, 1, tzinfo=UTC), Decimal("1"))]

    code, out, _ = run(
        capsys, Factory(FakeSource(history=history)), "probe", "11",
        "--from", "2026-01-01", "--to", "2026-01-01",
    )  # fmt: skip

    assert code == 0
    assert "closed trades and transfers, 2026-01-01 to 2026-01-01 (not converted): 1" in out
    assert out[-1] == CAP_LINE


# `asst account add`, `set-zone`, `remove` and the links in `list` (`A2-accounts`)

NOW = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
HELD = SourceAccount("11", "5001", "MetaQuotes", "Demo")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    return store


def source(accounts=(HELD,), **kwargs) -> FakeSource:
    info = AccountInfo("USD", None, Decimal("1000"), Decimal("1005.4"), NOW)
    kwargs.setdefault("info", info)
    kwargs.setdefault(
        "history",
        [
            Transfer("deposit", datetime(2026, 1, 1, 12, 0), Decimal("1000")),
            ClosedTrade("XAUUSD", "sell", closed=datetime(2026, 1, 2, 9, 30)),
        ],
    )
    return FakeSource(accounts=accounts, **kwargs)


def test_aac_ac1_add_links_reads_once_and_prints_the_account(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, store: Store
) -> None:
    monkeypatch.setenv("ASST_TIMEZONE", "Europe/Kyiv")
    factory = Factory(source(positions=[Position("EURUSD")]))

    code, out, _ = run(capsys, factory, "add", "ann", "11", "--zone", "Europe/Athens")

    assert code == 0
    assert out == [
        "connected account 11 to trader ann",
        "name Demo  login 5001  broker MetaQuotes",
        "balance: 1000.00 USD",
        "equity: 1005.40 USD",
        "updated: 2026-01-05 12:00:00 +02:00",
        "history entries stored: 2",
    ]
    assert factory.calls == [None]  # broker times are kept as Myfxbook gives them (D-4)
    linked = store.linked_account("11")
    assert (linked.trader_id, linked.zone, linked.capped) == ("ann", "Europe/Athens", False)
    assert store.latest_account_state("ann", "11").positions == (Position("EURUSD"),)
    assert store.account_history("ann", "11")[0].at == datetime(2026, 1, 1, 12, 0)


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["carl", "11"], "carl"),
        (["ann", "99"], "99"),
        (["ann", "11", "--zone", "Mars/Base"], "Mars/Base"),
        (["ann", "11", "--zone", "localtime"], "localtime"),
    ],
)
def test_aac_ac2_add_names_the_problem_and_links_nothing(
    capsys: pytest.CaptureFixture[str], store: Store, argv: list[str], named: str
) -> None:
    code, out, err = run(capsys, Factory(source()), "add", *argv)

    assert (code, out) == (1, [])
    assert named in err
    assert store.linked_accounts() == []


def test_aac_ac2_a_failed_read_links_nothing(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    failing = source()

    def history(account_id, start, end):
        raise AccountSourceError("unavailable", "no answer in 30 s")

    failing.history = history

    code, out, err = run(capsys, Factory(failing), "add", "ann", "11")

    assert (code, out) == (1, [])
    assert "Myfxbook is unavailable: no answer in 30 s" in err
    assert store.linked_accounts() == []


@pytest.mark.parametrize(
    ("trader", "code", "said"),
    [
        ("ann", 0, "account 11 is already connected to trader ann"),  # AC-3
        ("bob", 1, "account 11 is connected to trader ann"),  # AC-6
    ],
)
def test_aac_ac3_ac6_a_linked_account_is_not_linked_again(
    capsys: pytest.CaptureFixture[str], store: Store, trader: str, code: int, said: str
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11")
    before = store.linked_account("11")
    factory = Factory(source())

    got, out, err = run(capsys, factory, "add", trader, "11", "--zone", "Europe/Athens")

    assert got == code
    assert said in (out[0] if code == 0 else err)
    assert factory.calls == []
    assert store.linked_accounts() == [before]


@pytest.mark.parametrize("name", ["MYFXBOOK_EMAIL", "MYFXBOOK_PASSWORD"])
def test_aac_ac8_only_add_needs_the_credentials(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    store: Store,
    name: str,
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11")
    monkeypatch.delenv(name)
    factory = Factory(source())

    code, out, err = run(capsys, factory, "add", "ann", "12")

    assert (code, out, factory.calls) == (1, [], [])
    assert name in err
    assert run(capsys, factory, "set-zone", "11", "Europe/Athens")[0] == 0
    assert run(capsys, factory, "remove", "11")[0] == 0
    assert factory.calls == []


def test_aac_ac4_set_zone_sets_and_clears_the_zone(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11")

    code, out, _ = run(capsys, Factory(), "set-zone", "11", "Europe/Athens")
    assert (code, out) == (0, ["account 11: broker zone Europe/Athens"])
    assert store.linked_account("11").zone == "Europe/Athens"

    code, out, _ = run(capsys, Factory(), "set-zone", "11", "none")
    assert (code, out) == (0, ["account 11: broker zone none"])
    assert store.linked_account("11").zone is None


@pytest.mark.parametrize(
    ("argv", "named"), [(["99", "Europe/Athens"], "99"), (["11", "Mars/Base"], "Mars/Base")]
)
def test_aac_ac34_set_zone_names_the_problem_and_changes_nothing(
    capsys: pytest.CaptureFixture[str], store: Store, argv: list[str], named: str
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11", "--zone", "Europe/Kyiv")

    code, out, err = run(capsys, Factory(), "set-zone", *argv)

    assert (code, out) == (1, [])
    assert named in err
    assert store.linked_account("11").zone == "Europe/Kyiv"


def test_aac_ac5_remove_deletes_the_link_and_the_data_and_counts_them(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    run(capsys, Factory(source(positions=[Position("EURUSD")])), "add", "ann", "11")

    code, out, _ = run(capsys, Factory(), "remove", "11")

    assert code == 0
    assert out == [
        "removed account 11: deleted 1 states, 1 positions, 1 closed trades, 1 transfers"
    ]
    assert store.linked_accounts() == []
    assert store.account_history("ann", "11") == []


def test_cg_ac32_remove_also_deletes_the_challenge_rules_and_warnings(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    run(capsys, Factory(source(positions=[Position("EURUSD")])), "add", "ann", "11")
    rules = merge(None, {"starting_balance": 1000, "max_drawdown_pct": 10})
    store.set_challenge_rules("ann", "11", rules, NOW)
    # 900 of a floor of 900: the max limit is used up
    state = AccountState(NOW.replace(hour=13), Decimal("1000"), Decimal("900"), ())
    store.save_account_read("11", AccountRead(HELD, "USD", state, []), NOW)
    assert check_guard(store, NOW) == 1
    assert store.challenge_warnings("ann", "11")

    code, out, _ = run(capsys, Factory(), "remove", "11")

    assert code == 0
    assert out == [
        "removed account 11: deleted 2 states, 1 positions, 1 closed trades, 1 transfers"
    ]
    assert store.challenge_rules("ann", "11") is None
    assert store.challenge_warnings("ann", "11") == []


def test_aac_ac35_removing_an_account_that_is_not_connected_names_it(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11")

    code, out, err = run(capsys, Factory(), "remove", "99")

    assert (code, out) == (1, [])
    assert "99" in err
    assert len(store.linked_accounts()) == 1


def test_aac_ac7_the_list_shows_the_links_and_what_myfxbook_no_longer_holds(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    other = SourceAccount("12", "5002", "MetaQuotes", "Two")
    run(capsys, Factory(source()), "add", "ann", "11")
    run(capsys, Factory(source(accounts=[other])), "add", "bob", "12")
    third = SourceAccount("13")

    code, out, _ = run(capsys, Factory(source(accounts=[HELD, third])), "list")

    assert code == 0
    assert out == [
        "id 11  login 5001  server MetaQuotes  name Demo  trader ann",
        "id 13  login not provided  server not provided  name not provided  not connected",
        "id 12  login 5002  server MetaQuotes  name Two  trader bob  Myfxbook no longer holds it",
    ]


def test_acc_ac6_aac_ac7_an_empty_myfxbook_list_is_said_beside_the_links(
    capsys: pytest.CaptureFixture[str], store: Store
) -> None:
    run(capsys, Factory(source()), "add", "ann", "11")

    code, out, _ = run(capsys, Factory(source(accounts=[])), "list")

    assert code == 0
    assert out == [
        "no account at Myfxbook for our login",
        "id 11  login 5001  server MetaQuotes  name Demo  trader ann  Myfxbook no longer holds it",
    ]
