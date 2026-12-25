import pkgutil
from pathlib import Path

import pytest

import assistant


def test_package_holds_exactly_the_four_layers() -> None:
    modules = {module.name: module.ispkg for module in pkgutil.iter_modules(assistant.__path__)}

    assert modules == {"domain": True, "app": True, "adapters": True, "entrypoints": True}


@pytest.mark.slow
@pytest.mark.parametrize(
    ("importer", "imported"),
    [
        ("domain", "app"),
        ("domain", "adapters"),
        ("domain", "entrypoints"),
        ("app", "adapters"),
        ("app", "entrypoints"),
        ("adapters", "entrypoints"),
    ],
)
def test_an_outward_import_fails_lint_imports_and_is_named(
    project: Path, run_in, importer: str, imported: str
) -> None:
    (project / "src" / "assistant" / importer / "planted.py").write_text(
        f"import assistant.{imported}\n"
    )

    result = run_in(project, "lint-imports", "--no-cache")

    assert result.returncode != 0, result.stdout + result.stderr
    assert f"assistant.{importer}.planted -> assistant.{imported}" in result.stdout
