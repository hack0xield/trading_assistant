"""`bt tiers` (B1-run-store AC-36–AC-39, AC-55)."""

# ruff: noqa: F811
import pytest
from test_bt_run import NOW, Paths, offline  # noqa: F401

from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.index import DEFAULT_TIER_N, IndexRow, tier
from backtester.entrypoints import cli


def bt(*argv: str) -> int:
    return cli.main(list(argv), now=lambda: NOW)


def add(index: SqliteRunIndex, n: int, type: str, name: str, sha: str) -> None:
    index.add(
        IndexRow(f"{n:026d}", "2026-12-07T10:00:00Z", type, name, "EURUSD", "M1", "2025-01-02",
                 "2025-01-20", "admin", sha * 64, 1, 1.0)
    )  # fmt: skip


def config(p: Paths, type: str, name: str) -> None:
    folder = p.root / "strategies" / type
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text("{}")


@pytest.fixture
def here(offline: Paths, monkeypatch: pytest.MonkeyPatch) -> Paths:
    monkeypatch.chdir(offline.root)
    monkeypatch.delenv("BT_TIER_N", raising=False)
    return offline


@pytest.mark.parametrize(
    ("count", "n", "expected"),
    [
        (0, 10, "untested"),
        (1, 10, "rare"),
        (10, 10, "rare"),
        (11, 10, "popular"),
        (2, 1, "popular"),
    ],
)
def test_ac37_tier_thresholds(count: int, n: int, expected: str) -> None:
    assert tier(count, n) == expected


def test_default_n_is_10() -> None:
    assert DEFAULT_TIER_N == 10


def test_ac36_configs_and_indexed_names_sorted_with_counts(
    here: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    config(here, "sample_ma_cross", "eurusd_h1")
    config(here, "sample_ma_cross", "gbpusd_h1")
    config(here, "alpha", "x")
    index = SqliteRunIndex(here.db)
    # Two runs with the same hash count once (AC-37); an empty name shows as `-` (AC-55).
    add(index, 1, "sample_ma_cross", "eurusd_h1", "a")
    add(index, 2, "sample_ma_cross", "eurusd_h1", "a")
    add(index, 3, "sample_ma_cross", "eurusd_h1", "b")
    add(index, 4, "sample_ma_cross", "", "c")
    add(index, 5, "zeta", "gone", "d")
    index.close()
    assert bt("tiers") == 0
    c = capsys.readouterr()
    assert c.err == ""
    assert c.out.splitlines() == [
        "alpha/x  runs 0  untested  not validated",
        "sample_ma_cross/-  runs 1  rare  validated",
        "sample_ma_cross/eurusd_h1  runs 2  rare  validated",
        "sample_ma_cross/gbpusd_h1  runs 0  untested  not validated",
        "zeta/gone  runs 1  rare  validated",
    ]


def test_no_configs_and_no_index_lists_nothing(
    here: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt("tiers") == 0
    assert capsys.readouterr().out == ""


def test_ac38_bt_tier_n_sets_the_threshold(
    here: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    index = SqliteRunIndex(here.db)
    for n, sha in enumerate("abc"):
        add(index, n, "t", "s", sha)
    index.close()
    bt("tiers")
    assert capsys.readouterr().out == "t/s  runs 3  rare  validated\n"
    monkeypatch.setenv("BT_TIER_N", "2")
    bt("tiers")
    assert capsys.readouterr().out == "t/s  runs 3  popular  validated\n"
    monkeypatch.setenv("BT_TIER_N", "3")
    bt("tiers")
    assert capsys.readouterr().out == "t/s  runs 3  rare  validated\n"


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "abc", "01", " 5", "5 ", "+5", "5\n"])
def test_ac39_a_bad_bt_tier_n_exits_2(
    here: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    config(here, "t", "s")
    monkeypatch.setenv("BT_TIER_N", value)
    assert bt("tiers") == 2
    c = capsys.readouterr()
    assert (c.out, c.err) == ("", "BT_TIER_N must be a positive integer\n")
