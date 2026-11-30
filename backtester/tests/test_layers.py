import pkgutil

import backtester


def test_package_holds_exactly_the_four_layers() -> None:
    modules = {module.name: module.ispkg for module in pkgutil.iter_modules(backtester.__path__)}

    assert modules == {"domain": True, "app": True, "adapters": True, "entrypoints": True}
