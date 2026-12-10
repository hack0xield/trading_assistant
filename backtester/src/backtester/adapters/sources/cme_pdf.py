"""The text lines of a CME margin PDF (B1-mz-e50-core D-6). The text is untrusted data."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


def pdf_lines(path: Path | str) -> list[str]:
    """Every text line of every page, in page order."""
    lines: list[str] = []
    for page in PdfReader(path).pages:
        lines.extend((page.extract_text() or "").splitlines())
    return lines
