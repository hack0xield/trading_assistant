"""The admin guide to data sources and its samples (B0-data-sources AC-10, AC-16)."""

import re
from pathlib import Path

BACKTESTER = Path(__file__).resolve().parent.parent
GUIDE = BACKTESTER.parent / "docs" / "guides" / "data-sources.md"
SAMPLES = BACKTESTER / "tests" / "data" / "sources"
MAX_SAMPLE = 200 * 1024  # AC-16 [P]

SECTIONS = [
    "1. Price history",
    "2. Ticks",
    "3. Trading calendar",
    "4. CME maintenance margins",
    "5. Futures contract calendar",
    "6. Instrument specs",
]


def test_guide_has_the_six_sections_in_order() -> None:
    headings = re.findall(r"^## (.+)$", GUIDE.read_text(), flags=re.MULTILINE)
    assert headings == SECTIONS


def test_every_sample_is_small_and_named_in_the_guide() -> None:
    text = GUIDE.read_text()
    files = [p for p in SAMPLES.rglob("*") if p.is_file()] if SAMPLES.is_dir() else []
    for p in files:
        assert p.stat().st_size <= MAX_SAMPLE, p
        assert f"tests/data/sources/{p.relative_to(SAMPLES).as_posix()}" in text, p


def test_every_sample_the_guide_names_exists() -> None:
    named = re.findall(r"tests/data/sources/[\w./-]*[\w]", GUIDE.read_text())
    for path in named:
        assert (BACKTESTER / path).is_file(), path
