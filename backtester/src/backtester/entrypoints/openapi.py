"""Prints the REST API's OpenAPI schema, the source of `web/src/api/schema.ts`
(B1-minimal-chart plan 2.5): `python -m backtester.entrypoints.openapi > web/openapi.json`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCHEMA_VERSION = "dev"  # not the commit, so the file changes only when the API does


def schema_text() -> str:
    from backtester.entrypoints.api import create_app

    brokers = Path(__file__).resolve().parents[3] / "brokers"
    app = create_app(version=SCHEMA_VERSION, brokers_dir=brokers if brokers.is_dir() else None)
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    sys.stdout.write(schema_text())
