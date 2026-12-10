"""`bt data convert cme-margins` and the `cme_margins` definition (B1-mz-e50-core AC-35–AC-39)."""

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pypdf import PdfWriter

from backtester.domain.refdata.cme_margins import margin_rows
from backtester.domain.refdata.definition import parse_definition
from backtester.entrypoints import cli

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "tests/data/sources/cme-margins-gc.pdf"
NOW = datetime(2026, 12, 10, 9, 30, tzinfo=UTC)


def bt(capsys, *argv: str, stdin: bytes = b"") -> tuple[int, str, str]:
    code = cli.main(["data", *argv], now=lambda: NOW, stdin=io.BytesIO(stdin))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def blank_pdf(path: Path) -> str:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with path.open("wb") as f:
        writer.write(f)
    return str(path)


def test_the_definition() -> None:  # AC-35
    d = parse_definition(
        json.loads((ROOT / "datasets/cme_margins.json").read_text()), "cme_margins.json"
    )
    assert (d.name, d.kind, d.scope, d.key) == (
        "cme_margins",
        "effective_dated",
        "global",
        ("product",),
    )
    assert d.columns["product"].values == ("EC", "BP", "GC")
    assert d.columns["product"].type == "text"
    assert d.columns["valid_from"].type == "time"
    assert d.columns["margin"].type == "number"


def test_valid_from_is_17_chicago_in_summer_and_winter() -> None:  # AC-36
    rows = margin_rows(
        [
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9300 GC-01",
            "2021-01-15 EURO FX FUTURES CME 2500 EC-01",
        ]
    )
    assert rows == [
        {"product": "EC", "valid_from": "2021-01-15T23:00:00Z", "margin": 2500},
        {"product": "GC", "valid_from": "2020-09-30T22:00:00Z", "margin": 9300},
    ]


def test_rows_are_sorted_by_product_then_valid_from() -> None:  # AC-36
    rows = margin_rows(
        [
            "2021-03-01 COMEX 100 GOLD FUTURES CMX 9500 GC-01",
            "2021-01-15 EURO FX FUTURES CME 2500 EC-01",
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9300 GC-01",
            "2020-12-01 EURO FX FUTURES CME 2400 EC-01",
            "2021-02-01 COMEX 100 GOLD FUTURES CMX 9400 GC-01",
            "2020-10-01 BRITISH POUND FUTURES CME 2000 BP-01",
        ]
    )
    assert [(r["product"], r["valid_from"][:10]) for r in rows] == [
        ("BP", "2020-10-01"),
        ("EC", "2020-12-01"),
        ("EC", "2021-01-15"),
        ("GC", "2020-09-30"),
        ("GC", "2021-02-01"),
        ("GC", "2021-03-01"),
    ]


def test_other_lines_are_skipped_and_duplicates_collapse() -> None:
    rows = margin_rows(
        [
            "Business Date Description Exchange Margin Roll Product Code",
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9400 GC-02",
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9300 GC-01",
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9300 GC-01",
            "2020-09-30 COMEX 100 GOLD FUTURES CMX 9300 GC-01 extra",
            "2020-09-30 SOMETHING CMX 1 ES-01",
            "2020-13-45 COMEX 100 GOLD FUTURES CMX 9300 GC-01",
        ]
    )
    assert rows == [{"product": "GC", "valid_from": "2020-09-30T22:00:00Z", "margin": 9300}]


def test_conflicting_duplicates_stay() -> None:
    rows = margin_rows(["2020-09-30 A CMX 1 GC-01", "2020-09-30 A CMX 2 GC-01"])
    assert [r["margin"] for r in rows] == [1, 2]


def test_the_sample_pdf(capsys) -> None:  # AC-37
    code, out, err = bt(capsys, "convert", "cme-margins", str(SAMPLE))
    assert (code, err) == (0, "")
    lines = out.splitlines()
    assert lines[0] == "product,valid_from,margin"
    assert "GC,2020-09-30T22:00:00Z,9300" in lines
    gc = [line.split(",")[1] for line in lines[1:] if line.startswith("GC,")]
    assert gc == sorted(gc)
    products = [line.split(",")[0] for line in lines[1:]]
    assert products == sorted(products)


def test_a_pdf_without_rows_prints_no_csv(tmp_path: Path, capsys) -> None:  # AC-38
    blank = blank_pdf(tmp_path / "blank.pdf")
    code, out, err = bt(capsys, "convert", "cme-margins", str(SAMPLE), blank)
    assert (code, out) == (1, "")
    assert err == f"{blank}: no CME margin rows found\n"


def test_the_csv_imports_as_a_new_version(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:  # AC-39
    monkeypatch.setenv("BT_DEFINITIONS_DIR", str(ROOT / "datasets"))
    monkeypatch.setenv("BT_DATASETS_DIR", str(tmp_path / "datasets"))
    monkeypatch.setenv("BT_DB_PATH", str(tmp_path / "db.sqlite3"))
    _, csv, _ = bt(capsys, "convert", "cme-margins", str(SAMPLE))
    code, out, err = bt(capsys, "import", "cme_margins", "-", stdin=csv.encode())
    assert (code, err) == (0, "")
    assert out.startswith("imported cme_margins v1: ")
    assert (tmp_path / "datasets/cme_margins/global/v1").is_dir()
