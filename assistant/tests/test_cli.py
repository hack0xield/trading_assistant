"""`asst version` (A0-skeleton AC-31)."""

from pathlib import Path

import pytest
from fakes import ScriptedModel
from fastapi.testclient import TestClient

from assistant.entrypoints.api import create_app
from assistant.entrypoints.cli import main


@pytest.mark.parametrize(("env", "version"), [("abc1234", "abc1234"), (None, "dev"), ("", "dev")])
def test_version_prints_what_health_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    env: str | None,
    version: str,
) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    if env is not None:
        monkeypatch.setenv("APP_VERSION", env)
    app = create_app(
        db_path=tmp_path / "db.sqlite3",
        backtester_url="http://127.0.0.1:1",
        model=ScriptedModel(),
    )
    reported = TestClient(app).get("/api/version").json()["version"]
    capsys.readouterr()

    assert main(["version"]) == 0

    assert capsys.readouterr().out == f"{version}\n"
    assert reported == version
