"""The Parquet price cache (B1-walking-skeleton AC-19, AC-21, D-7; B1-market-data AC-6, AC-9,
AC-14, AC-15)."""

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from backtester.adapters.storage import price_cache
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.app.ports import StoredMonth
from backtester.domain.market.broker import Bar

T0 = datetime(2024, 12, 31, 22, tzinfo=UTC)
P, S = "metaquotes-demo", "EURUSD"


def bars(n: int = 3) -> list[Bar]:
    return [
        Bar(T0 + timedelta(minutes=i), 1.1 + i / 1000, 1.2, 1.0, 1.15, 100 + i, 7) for i in range(n)
    ]


def test_round_trip(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    cache.add(P, S, "2024-12", bars())
    assert cache.latest(P, S, "2024-12") == StoredMonth(1, bars())
    path = tmp_path / P / S / "M1" / "2024-12.parquet"
    assert path.is_file()
    assert list(path.parent.iterdir()) == [path]


def test_millisecond_times_survive(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    b = [Bar(T0 + timedelta(milliseconds=1), 1.0, 1.0, 1.0, 1.0, 0, 0)]
    cache.add("p", "S", "2024-12", b)
    assert cache.latest("p", "S", "2024-12") == StoredMonth(1, b)


def test_missing_month_is_none(tmp_path: Path) -> None:
    assert ParquetPriceCache(tmp_path).latest(P, S, "2025-01") is None


def test_columns_and_types(tmp_path: Path) -> None:
    ParquetPriceCache(tmp_path).add("p", S, "2024-12", bars())
    schema = pq.read_schema(tmp_path / "p" / S / "M1" / "2024-12.parquet")
    assert schema.names == ["time", "open", "high", "low", "close", "tick_volume", "spread"]
    assert schema.field("time").type == pa.timestamp("ms", tz="UTC")
    assert schema.field("tick_volume").type == pa.int64()


def test_same_bars_give_byte_identical_files(tmp_path: Path) -> None:
    a, b = ParquetPriceCache(tmp_path / "a"), ParquetPriceCache(tmp_path / "b")
    a.add("p", S, "2024-12", bars(50))
    b.add("p", S, "2024-12", bars(50))
    rel = Path("p/EURUSD/M1/2024-12.parquet")
    assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes()


# AC-21


@pytest.mark.parametrize("error", [OSError("disk full"), KeyboardInterrupt()])
def test_interrupted_write_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    real = pq.write_table

    def write_then_fail(table: pa.Table, where: str) -> None:
        real(table, where)
        raise error

    monkeypatch.setattr(price_cache.pq, "write_table", write_then_fail)
    with pytest.raises(type(error)):
        ParquetPriceCache(tmp_path).add("p", S, "2024-12", bars())
    assert list((tmp_path / "p" / S / "M1").iterdir()) == []


@pytest.mark.parametrize("bad", ["..", "a/b", "", "EUR USD"])
def test_path_parts_are_checked(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        ParquetPriceCache(tmp_path).month_path("p", bad, "2024-12", 1)
    with pytest.raises(ValueError):
        ParquetPriceCache(tmp_path).month_path("p", S, bad, 2)


# B2-data-view: listings (plan 2.2, AC-12)


def test_listings_take_the_latest_version_and_skip_other_names(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    cache.add("p", S, "2025-01", bars(2))
    cache.add("p", S, "2025-01", bars(5))
    cache.add("p", S, "2024-12", bars())
    cache.add("q", "XAUUSD", "2025-02", bars())
    m1 = tmp_path / "p" / S / "M1"
    for name in [".2025-03.ab12.tmp", "2025-04.parquet.tmp", "2025-13.parquet", "notes.txt"]:
        (m1 / name).write_bytes(b"x")
    (m1 / "2025-05.parquet").mkdir()
    (tmp_path / "p" / "GBPUSD" / "H1").mkdir(parents=True)  # no M1 folder: not a symbol
    (tmp_path / "loose.parquet").write_bytes(b"x")  # a file, not a profile folder
    assert cache.profiles() == ["p", "q"]
    assert cache.symbols("p") == [S]
    assert cache.months("p", S) == {"2024-12": 1, "2025-01": 2}
    assert cache.months("q", "XAUUSD") == {"2025-02": 1}
    table = cache.columns("p", S, "2025-01", 2)
    assert table.column_names == ["time", "open", "high", "low", "close"]
    assert table.num_rows == 5
    assert table.column("time").type == pa.timestamp("ms", tz="UTC")
    assert cache.columns("p", S, "2025-01", 1).num_rows == 2


def test_listings_of_an_empty_or_unknown_cache_are_empty(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path / "none")
    assert (cache.profiles(), cache.symbols("p"), cache.months("p", S)) == ([], [], {})


@pytest.mark.parametrize("bad", ["..", ".", "../outside", "a/b", "", "EUR USD"])
def test_listings_of_an_ill_formed_name_pattern_are_empty(tmp_path: Path, bad: str) -> None:
    ParquetPriceCache(tmp_path).add("outside", S, "2025-01", bars())  # `../outside` from the root
    cache = ParquetPriceCache(tmp_path / "cache")
    cache.add("p", S, "2025-01", bars())
    assert cache.symbols(bad) == []
    assert cache.months(bad, S) == {}
    assert cache.months("p", bad) == {}


# B1-market-data: versioned M1 months (plan 1.3)

M1_DIR = Path("p/EURUSD/M1")


def m1(n: int = 3) -> list[Bar]:
    return [Bar(T0 + timedelta(minutes=i), 1.1, 1.2, 1.0, 1.15, i, 7) for i in range(n)]


def test_first_version_is_v1_at_the_pre_version_name(tmp_path: Path) -> None:
    # AC-6, AC-9
    cache = ParquetPriceCache(tmp_path)
    assert cache.latest("p", "EURUSD", "2025-01") is None
    assert cache.add("p", "EURUSD", "2025-01", m1()) == 1
    assert sorted(p.name for p in (tmp_path / M1_DIR).iterdir()) == ["2025-01.parquet"]
    assert cache.latest("p", "EURUSD", "2025-01") == StoredMonth(1, m1())


def test_a_file_cached_before_versions_reads_as_v1_and_the_next_is_v2(tmp_path: Path) -> None:
    # AC-9: a file at the name every earlier run wrote, as the pre-spec cache wrote it.
    cache = ParquetPriceCache(tmp_path)
    (tmp_path / M1_DIR).mkdir(parents=True)
    pq.write_table(price_cache._table(m1(2)), tmp_path / M1_DIR / "2025-01.parquet")
    assert cache.latest("p", "EURUSD", "2025-01") == StoredMonth(1, m1(2))
    assert cache.add("p", "EURUSD", "2025-01", m1(5)) == 2
    assert cache.latest("p", "EURUSD", "2025-01") == StoredMonth(2, m1(5))
    names = sorted(p.name for p in (tmp_path / M1_DIR).iterdir())
    assert names == ["2025-01.parquet", "2025-01.v2.parquet"]


def test_versions_count_past_nine(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    for n in range(1, 12):
        assert cache.add("p", "EURUSD", "2025-01", m1(n)) == n
    assert cache.latest("p", "EURUSD", "2025-01") == StoredMonth(11, m1(11))
    assert cache.latest("p", "EURUSD", "2025-02") is None


def test_a_taken_name_is_never_overwritten(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # AC-14: a writer that saw no version links onto v1, is refused, and takes v2.
    cache = ParquetPriceCache(tmp_path)
    cache.add("p", "EURUSD", "2025-01", m1(2))
    v1 = tmp_path / M1_DIR / "2025-01.parquet"
    before = v1.read_bytes()
    monkeypatch.setattr(cache, "_latest_version", lambda *_: 0)
    assert cache.add("p", "EURUSD", "2025-01", m1(4)) == 2
    assert v1.read_bytes() == before
    assert [p.name for p in (tmp_path / M1_DIR).iterdir() if p.name.startswith(".")] == []


def test_two_writers_at_once_get_their_own_versions(tmp_path: Path) -> None:
    # AC-15: two caches on one root, each told the same latest version, store at once.
    barrier = threading.Barrier(2)

    class Racing(ParquetPriceCache):
        def _latest_version(self, *args: str) -> int:
            found = super()._latest_version(*args)
            barrier.wait(timeout=5)
            return found

    results: dict[int, int] = {}

    def store(n: int) -> None:
        results[n] = Racing(tmp_path).add("p", "EURUSD", "2025-01", m1(n))

    threads = [threading.Thread(target=store, args=(n,)) for n in (2, 3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results.values()) == [1, 2]
    cache = ParquetPriceCache(tmp_path)
    for n, version in results.items():
        assert pq.read_table(cache.month_path("p", "EURUSD", "2025-01", version)).num_rows == n


def test_an_interrupted_add_leaves_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # spec 7.3
    def fail(src: str, dst: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(price_cache.os, "link", fail)
    with pytest.raises(KeyboardInterrupt):
        ParquetPriceCache(tmp_path).add("p", "EURUSD", "2025-01", m1())
    assert list((tmp_path / M1_DIR).iterdir()) == []


def test_add_refuses_no_bars(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ParquetPriceCache(tmp_path).add("p", "EURUSD", "2025-01", [])


# B1-run-store AC-19


def test_version_reads_a_named_version(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    cache.add(P, S, "2024-12", bars(3))
    cache.add(P, S, "2024-12", bars(4))
    assert cache.version(P, S, "2024-12", 1) == StoredMonth(1, bars(3))
    assert cache.version(P, S, "2024-12", 2) == StoredMonth(2, bars(4))
    assert cache.latest(P, S, "2024-12") == StoredMonth(2, bars(4))


def test_version_of_a_missing_version_is_none(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    assert cache.version(P, S, "2024-12", 1) is None
    cache.add(P, S, "2024-12", bars())
    assert cache.version(P, S, "2024-12", 2) is None
    assert cache.version(P, S, "2024-12", 0) is None
