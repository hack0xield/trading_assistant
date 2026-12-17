"""What a run was edited from: the base config's resolved values, the keys it set and its
period, kept in the record (run-origin-2026-12-13 AC-1–AC-3, D-1), and a run's rename (D-3)."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping

from pydantic import BaseModel
from pydantic_core import PydanticUndefined, to_jsonable_python

from backtester.domain.runs.record import record_sha256, sha256_json
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    ConfigError,
    UnknownType,
    config_dict,
    config_model,
    parse_config,
)


def leaf_paths(data: dict, prefix: str = "") -> list[str]:
    """Sorted dotted paths of the leaves of `data`: any value but an object, and an empty
    object; a list is one leaf."""
    found: list[str] = []
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict) and value:
            found.extend(leaf_paths(value, f"{path}."))
        else:
            found.append(path)
    return sorted(found)


def _origin(kind: str, name: str, config: dict | None, set_: list[str], period: dict | None):
    return {
        "kind": kind,
        "name": name,
        "found": config is not None,
        "config": config,
        "set": set_,
        "period": period,
    }


def config_origin(name: str, data: object, types: Mapping[str, type[Strategy]]) -> dict:
    """The origin of a run started from the config file `name` holding `data`. Raises
    `ConfigError` or `UnknownType` as `parse_config` does."""
    parsed = parse_config(data, types)
    period = parsed.config.period
    own = None if period is None else {"from": period.from_, "to": period.to}
    assert isinstance(data, dict)
    return _origin("config", name, config_dict(parsed.config), leaf_paths(data), own)


def _defaults(model: type[BaseModel]) -> dict:
    out: dict = {}
    for key, field in model.model_fields.items():
        alias = field.alias or key
        annotation = field.annotation
        if field.default is not PydanticUndefined:
            if field.default is None and key == "period":
                continue
            out[alias] = to_jsonable_python(field.default, by_alias=True)
        elif field.default_factory is not None:
            value = field.default_factory()  # type: ignore[call-arg]
            out[alias] = to_jsonable_python(value, by_alias=True)
        elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
            out[alias] = _defaults(annotation)
    return out


def type_defaults(strategy: type[Strategy]) -> dict:
    """`type` plus every value the type's schema gives a default, nested as in a config."""
    defaults = _defaults(config_model(strategy))
    # A netting config is stored without `account.mode`, so the defaults leave it out too
    # (B1-independent-positions plan 1.3).
    defaults["account"].pop("mode", None)
    return {"type": strategy.type_id} | defaults


def defaults_origin(strategy: type[Strategy]) -> dict:
    return _origin("defaults", strategy.type_id, type_defaults(strategy), [], None)


def missing_origin(name: str) -> dict:
    """The base config of `name` was not found (AC-3)."""
    return {
        "kind": "config",
        "name": name,
        "found": False,
        "config": None,
        "set": [],
        "period": None,
    }


def replay_origin(run_id: str, replayed_config: dict) -> dict:
    """The origin of a replay of the run `run_id`: its base is that run's recorded config, every
    leaf of it set (run-origin-2026-12-13 AC-2's note, B3-drift-check AC-22)."""
    period = replayed_config.get("period")
    own = None if not isinstance(period, dict) else {"from": period["from"], "to": period["to"]}
    config = copy.deepcopy(replayed_config)
    return _origin("replay", run_id, config, leaf_paths(config), own)


def rerun_origin(
    parent: dict,
    read: Callable[[str], object | None],
    types: Mapping[str, type[Strategy]],
) -> dict:
    """The origin of a rerun of the run `parent` (its record): the config its `strategy.name`
    gives as `read` finds it now; the type's defaults for an empty name; when the config is
    gone or invalid, the parent's origin if it is a found config of that name, else a
    missing one (AC-2, AC-3)."""
    strategy = parent.get("strategy") or {}
    name = strategy.get("name") or ""
    if not name:
        return defaults_origin(types[strategy["type"]])
    data = read(name)
    if data is not None:
        try:
            return config_origin(name, data, types)
        except (ConfigError, UnknownType):
            pass
    before = parent.get("origin")
    if (
        isinstance(before, dict)
        and before.get("kind") == "config"
        and before.get("name") == name
        and before.get("found")
    ):
        return before
    return missing_origin(name)


def renamed_record(record: dict, name: str) -> dict:
    """A copy of `record` under the config `name`: `strategy.name`, `config.period` (the run's
    period), `config_sha256` and `record_sha256` change, nothing else (AC-14, D-3)."""
    out = copy.deepcopy(record)
    out["strategy"]["name"] = name
    out["config"]["period"] = {"from": record["period"]["from"], "to": record["period"]["to"]}
    out["config_sha256"] = sha256_json(out["config"])
    out["record_sha256"] = record_sha256(out)
    return out
