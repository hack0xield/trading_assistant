"""The Parquet price cache (B1-walking-skeleton AC-19, AC-21, D-7)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from backtester.adapters.storage import price_cache
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe

H1 = Timeframe.H1
T0 = datetime(2024, 12, 31, 22, tzinfo=UTC)


def bars(n: int = 3) -> list[Bar]:
    return [
        Bar(T0 + timedelta(hours=i), 1.1 + i / 1000, 1.2, 1.0, 1.15, 100 + i, 7) for i in range(n)
    ]


def test_round_trip(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    cache.write("metaquotes-demo", "EURUSD", H1, "2025", bars())
    assert cache.read("metaquotes-demo", "EURUSD", H1, "2025") == bars()
    path = tmp_path / "metaquotes-demo" / "EURUSD" / "H1" / "2025.parquet"
    assert path.is_file()
    assert list(path.parent.iterdir()) == [path]


def test_millisecond_times_survive(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    b = [Bar(T0 + timedelta(milliseconds=1), 1.0, 1.0, 1.0, 1.0, 0, 0)]
    cache.write("p", "S", H1, "2025", b)
    assert cache.read("p", "S", H1, "2025") == b


def test_missing_period_is_none(tmp_path: Path) -> None:
    cache = ParquetPriceCache(tmp_path)
    assert cache.read("metaquotes-demo", "EURUSD", H1, "2025") is None


def test_columns_and_types(tmp_path: Path) -> None:
    ParquetPriceCache(tmp_path).write("p", "EURUSD", H1, "2025", bars())
    schema = pq.read_schema(tmp_path / "p" / "EURUSD" / "H1" / "2025.parquet")
    assert schema.names == ["time", "open", "high", "low", "close", "tick_volume", "spread"]
    assert schema.field("time").type == pa.timestamp("ms", tz="UTC")
    assert schema.field("tick_volume").type == pa.int64()


def test_same_bars_give_byte_identical_files(tmp_path: Path) -> None:
    a, b = ParquetPriceCache(tmp_path / "a"), ParquetPriceCache(tmp_path / "b")
    a.write("p", "EURUSD", H1, "2025", bars(50))
    b.write("p", "EURUSD", H1, "2025", bars(50))
    rel = Path("p/EURUSD/H1/2025.parquet")
    assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes()


# AC-19


def test_refuses_an_empty_period(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ParquetPriceCache(tmp_path).write("p", "EURUSD", H1, "2025", [])
    assert not (tmp_path / "p" / "EURUSD" / "H1" / "2025.parquet").exists()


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
        ParquetPriceCache(tmp_path).write("p", "EURUSD", H1, "2025", bars())
    assert list((tmp_path / "p" / "EURUSD" / "H1").iterdir()) == []


def test_failed_rename_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = ParquetPriceCache(tmp_path)
    cache.write("p", "EURUSD", H1, "2025", bars(2))

    def fail(src: str, dst: str) -> None:
        raise OSError("no")

    monkeypatch.setattr(price_cache.os, "replace", fail)
    with pytest.raises(OSError):
        cache.write("p", "EURUSD", H1, "2025", bars(5))
    assert cache.read("p", "EURUSD", H1, "2025") == bars(2)
    assert len(list((tmp_path / "p" / "EURUSD" / "H1").iterdir())) == 1


@pytest.mark.parametrize("bad", ["..", "a/b", "", "EUR USD"])
def test_path_parts_are_checked(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        ParquetPriceCache(tmp_path).path("p", bad, H1, "2025")
