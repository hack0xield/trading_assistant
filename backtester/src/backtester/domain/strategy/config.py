"""The `bt run` config: one JSON object, checked strictly (B1-strategy-sdk AC-1–AC-4, AC-45, D-5).

One pydantic model per strategy type, built from the type, both checks configs and gives the
exported JSON Schema, so the two accept and refuse the same configs (AC-31; plan 1.5). Rules
JSON Schema cannot state are checked after it: a dataset listed twice, `period.from` after
`period.to`, a calendar-invalid date and the type's own parameter rules.
"""

# No `from __future__ import annotations`: `config_model` builds a class whose annotations name
# the strategy type's own models, so they must be evaluated where the class is built.

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)

from backtester.domain.execution.costs import AccountSettings, CostSettings
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.params import StrategyParams, whole
from backtester.domain.strategy.parts.sizing import Sizing

DATASET_REF = r"^[a-z][a-z0-9_]{0,39}(@[1-9][0-9]*)?$"
DAY = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
ONE_INSTRUMENT = "one instrument per run; multi-symbol runs come with B5.8"
STRICT = ConfigDict(extra="forbid", strict=True, frozen=True)
DatasetRefs = list[Annotated[str, Field(pattern=DATASET_REF)]]


def dataset_ref(ref: str) -> tuple[str, int | None]:
    """`<name>` or `<name>@<n>` as the name and the pinned version, if any."""
    name, _, number = ref.partition("@")
    return name, int(number) if number else None


class ConfigError(Exception):
    """The config fails its schema at `field` (AC-2)."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class UnknownType(Exception):
    """The config's `type` is not a known strategy type (B1-walking-skeleton AC-4)."""

    def __init__(self, type_id: str) -> None:
        super().__init__(f"unknown strategy type: {type_id}")
        self.type_id = type_id


def _no_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)


Whole = BeforeValidator(whole)


class Costs(BaseModel):
    model_config = STRICT

    # No default in the schema: every config states its spread (plan 1.8).
    spread_points: Annotated[
        Annotated[int, Field(ge=0), Whole] | Literal["bar"],
        Field(
            description=(
                'Spread in points, fixed (an integer of at least 0), or "bar" for the spread '
                "of each M1 bar"
            )
        ),
    ]
    min_spread_points: int = Field(
        0,
        ge=0,
        description='Floor of the spread in points; only with spread_points "bar"',
    )
    commission_per_lot: float = Field(
        0.0,
        ge=0,
        allow_inf_nan=False,
        description="Commission in USD per lot per side (entry and exit each pay it)",
    )
    slippage_points: int = Field(
        0,
        ge=0,
        description="Points a market, stop entry or stop loss fill moves against the account",
    )


class Account(BaseModel):
    model_config = STRICT

    balance: float = Field(
        100_000.0,
        gt=0,
        allow_inf_nan=False,
        description="Account balance in USD at the start of the run",
    )
    leverage: int = Field(100, ge=1, le=1000, description="Account leverage, from 1 to 1,000")
    mode: Literal["netting", "hedging"] = Field(
        "netting",
        description=(
            "netting: one position per run, a fill in its direction joins it and an opposite "
            "entry is rejected; hedging: every entry fill is its own position with its own "
            "stops, long and short together (a strategy type must support it)"
        ),
    )


VOLUME_TEXT = "Lots of every order, above 0"
PERCENT_TEXT = "Percent of the account balance a trade risks between its entry and its stop"
MONEY_TEXT = "USD a trade risks between its entry and its stop"
MODES = ("fixed", "percent", "money")
DAY_TEXT = "YYYY-MM-DD in broker server time"
TYPE_TEXT = "The strategy type's ID; it cannot be overridden"
INSTRUMENTS_TEXT = "The one symbol the run trades, by its broker name, such as EURUSD"
PARAMS_TEXT = "The strategy type's own parameters"
TIMEFRAMES_TEXT = "The bar timeframes the strategy reads, such as H1"
DATASETS_TEXT = (
    "Reference datasets the strategy reads, each <name> for the latest version or <name>@<n> for "
    "version n; best left at the type's default"
)


def _risk_schema(schema: dict[str, Any]) -> None:
    """One closed object per mode (plan 1.6): the schema names what each mode takes."""
    for key in ("properties", "type", "required", "additionalProperties"):
        schema.pop(key, None)

    def mode(name: str) -> dict[str, Any]:
        return {"const": name, "description": "How an order's volume is set"}

    number: dict[str, Any] = {"type": "number", "exclusiveMinimum": 0}
    schema["oneOf"] = [
        {
            "type": "object",
            "properties": {
                "mode": mode("fixed") | {"default": "fixed"},
                "volume": number | {"default": 1.0, "description": VOLUME_TEXT},
            },
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "mode": mode("percent"),
                "percent": number | {"maximum": 10, "description": PERCENT_TEXT},
            },
            "required": ["mode", "percent"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "mode": mode("money"),
                "money": number | {"maximum": 1_000_000, "description": MONEY_TEXT},
            },
            "required": ["mode", "money"],
            "additionalProperties": False,
        },
    ]


class Risk(BaseModel):
    """How an order's volume is set (B1-shared-parts AC-13, AC-14, plan 1.6); only the keys of
    the `mode` are held and stored."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, json_schema_extra=_risk_schema
    )

    mode: Literal["fixed", "percent", "money"] = "fixed"
    volume: float | None = Field(None, gt=0, allow_inf_nan=False, description=VOLUME_TEXT)
    percent: float | None = Field(None, gt=0, le=10, allow_inf_nan=False, description=PERCENT_TEXT)
    money: float | None = Field(
        None, gt=0, le=1_000_000, allow_inf_nan=False, description=MONEY_TEXT
    )

    @model_validator(mode="before")
    @classmethod
    def _fixed_volume(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("mode", "fixed") == "fixed" and "volume" not in data:
            return data | {"volume": 1.0}
        return data

    @model_validator(mode="after")
    def _keys_of_the_mode(self) -> "Risk":
        given = self.model_fields_set  # a key sent as null counts as given
        wanted = self.mode if self.mode != "fixed" else "volume"
        for key in ("volume", "percent", "money"):
            if key != wanted and key in given:
                raise ValueError(f"{key} does not apply to mode {self.mode}")
        if wanted not in given or getattr(self, wanted) is None:
            raise ValueError(f"mode {self.mode} needs {wanted}")
        return self

    @model_serializer(mode="wrap")
    def _only_the_mode(self, handler: Any) -> dict[str, Any]:
        return {k: v for k, v in handler(self).items() if v is not None}

    def sizing(self) -> Sizing:
        return Sizing(self.mode, self.volume, self.percent, self.money)


class Period(BaseModel):
    # Broker days; each bound is overridden by `--from` and `--to` (AC-5).
    model_config = STRICT

    from_: str = Field(alias="from", pattern=DAY, description=f"First day, {DAY_TEXT}")
    to: str = Field(pattern=DAY, description=f"Last day, included, {DAY_TEXT}")

    @field_validator("from_", "to")
    @classmethod
    def _calendar_day(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"not a calendar day: {value}") from None
        return value

    @property
    def first(self) -> date:
        return date.fromisoformat(self.from_)

    @property
    def last(self) -> date:
        return date.fromisoformat(self.to)


def _names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _timeframe_rule(strategy: type[Strategy]) -> str:
    if strategy.required_timeframes:
        names = _names([str(tf) for tf in strategy.required_timeframes])
        return f"{strategy.type_id} needs timeframes {names}"
    lo, hi = strategy.timeframe_count
    if lo == hi:
        return f"{strategy.type_id} takes exactly {lo} timeframe{'' if lo == 1 else 's'}"
    return f"{strategy.type_id} takes {lo} to {hi} timeframes"


class RunConfig(BaseModel):
    """The fields every type's config has; `config_model` narrows `type`, `timeframes` and
    `params` to one strategy type."""

    model_config = STRICT

    type: str = Field(description=TYPE_TEXT)
    instruments: list[str] = Field(description=INSTRUMENTS_TEXT)
    # JSON gives a timeframe as a string; strict mode would want the enum itself.
    timeframes: list[Annotated[Timeframe, Field(strict=False)]] = Field(description=TIMEFRAMES_TEXT)
    costs: Costs = Field(description="Trading costs of the simulated fills")
    params: StrategyParams = Field(description=PARAMS_TEXT)
    risk: Risk = Field(default_factory=Risk, description="How each order's volume is set")
    account: Account = Field(default_factory=Account, description="The simulated account")
    period: Period = Field(  # type: ignore[assignment]
        None,
        json_schema_extra=_no_default,
        description="The days a backtest covers when the request gives none",
    )
    # Datasets the strategy reads, each `<name>` or `<name>@<n>` (B1-reference-data AC-21).
    datasets: DatasetRefs = Field(default_factory=list, description=DATASETS_TEXT)

    @property
    def symbol(self) -> str:
        """The run's one instrument (D-1)."""
        return self.instruments[0]

    @property
    def lowest(self) -> Timeframe:
        """The run's lowest timeframe."""
        return min(self.timeframes, key=lambda tf: tf.bar)

    def cost_settings(self) -> CostSettings:
        """The costs as the simulated broker takes them."""
        c = self.costs
        spread = None if c.spread_points == "bar" else c.spread_points
        return CostSettings(spread, c.min_spread_points, c.commission_per_lot, c.slippage_points)

    def sizing(self) -> Sizing:
        """How an order's volume is set (B1-shared-parts AC-13)."""
        return self.risk.sizing()

    def account_settings(self) -> AccountSettings:
        return AccountSettings(self.account.balance, self.account.leverage, self.account.mode)

    @field_validator("instruments")
    @classmethod
    def _one_instrument(cls, value: list[str]) -> list[str]:
        if len(value) != 1:
            raise ValueError(ONE_INSTRUMENT)
        return value


def config_model(strategy: type[Strategy]) -> type[RunConfig]:
    """The config model of one strategy type (AC-1, AC-4; plan 1.5)."""
    lo, hi = strategy.timeframe_count
    rule = _timeframe_rule(strategy)
    required = strategy.required_timeframes
    if required:
        lo = hi = len(required)
    count: dict[str, Any] = {"minItems": max(lo, 1), "maxItems": hi, "uniqueItems": True}
    if required:
        count["items"] = {"enum": [str(tf) for tf in required]}
    one = {"minItems": 1, "maxItems": 1}

    class Config(RunConfig):
        type: Annotated[
            Literal[strategy.type_id],  # type: ignore[valid-type]
            Field(description=TYPE_TEXT),
        ]
        instruments: Annotated[
            list[str], Field(json_schema_extra=one, description=INSTRUMENTS_TEXT)
        ]
        timeframes: Annotated[
            list[Annotated[Timeframe, Field(strict=False)]],
            Field(json_schema_extra=count, description=f"{TIMEFRAMES_TEXT}; {rule}"),
        ]
        params: Annotated[strategy.Params, Field(description=PARAMS_TEXT)]  # type: ignore[name-defined]
        # The type's default datasets: the schema shows them and a config that leaves the key
        # out reads them (fixes-2026-12-13 AC-22, AC-23, D-7).
        datasets: DatasetRefs = Field(
            default=list(strategy.default_datasets), description=DATASETS_TEXT
        )

        @field_validator("timeframes")
        @classmethod
        def _timeframes(cls, value: list[Timeframe]) -> list[Timeframe]:
            if required and (len(value) != len(required) or set(value) != set(required)):
                raise ValueError(rule)
            if not value:
                raise ValueError("at least one timeframe is needed")
            for i, tf in enumerate(value):
                if tf in value[:i]:
                    raise ValueError(f"{tf} is listed twice")
            if not lo <= len(value) <= hi:
                raise ValueError(rule)
            return value

    Config.__name__ = Config.__qualname__ = f"{strategy.__name__}Config"
    return Config


@dataclass(frozen=True)
class ParsedConfig:
    """A valid config, its type's parameters with defaults filled in, and the type."""

    config: RunConfig
    params: StrategyParams
    strategy: type[Strategy]


class _Typed(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    type: str


def _first_error(e: ValidationError) -> ConfigError:
    """An unknown key first, if any (spec 6.9), else pydantic's first error (plan 1.6)."""
    errors = e.errors()
    error = next((x for x in errors if x["type"] == "extra_forbidden"), errors[0])
    # A union adds a tag such as `literal['bar']` to the location. An unknown key is the last
    # part of its own location and is kept, whatever it contains.
    loc = error["loc"]
    last = len(loc) - 1 if error["type"] == "extra_forbidden" else -1
    path = ".".join(
        str(p) for i, p in enumerate(loc) if i == last or not (isinstance(p, str) and "[" in p)
    )
    message = str(error["msg"]).removeprefix("Value error, ")
    return ConfigError(path or "(root)", message)


# The Costs a live-mode config is checked with: no live order reads them (B3-live-runner D-4).
NEUTRAL_COSTS = {"spread_points": 0}


def parse_config(
    data: object, types: Mapping[str, type[Strategy]], *, live: bool = False
) -> ParsedConfig:
    """The config validated against its type's model; defaults filled in. With `live`, the
    config's `costs`, whatever they hold, are replaced by neutral ones and not checked
    (B3-live-launcher D-8); `data` is not changed."""
    if live and isinstance(data, dict):
        data = {k: v for k, v in data.items() if k != "costs"} | {"costs": NEUTRAL_COSTS}
    try:
        type_id = _Typed.model_validate(data).type
    except ValidationError as e:
        raise _first_error(e) from None
    strategy = types.get(type_id)
    if strategy is None:
        raise UnknownType(type_id)
    try:
        config = config_model(strategy).model_validate(data)
    except ValidationError as e:
        raise _first_error(e) from None
    seen: set[str] = set()
    for ref in config.datasets:
        name, _ = dataset_ref(ref)
        if name in seen:
            raise ConfigError("datasets", f"{name} is listed twice")  # B1-reference-data AC-50
        seen.add(name)
    if config.costs.min_spread_points > 0 and config.costs.spread_points != "bar":
        raise ConfigError("costs.min_spread_points", 'applies only when spread_points is "bar"')
    if config.period is not None and config.period.first > config.period.last:
        raise ConfigError("period", "from is after to")
    if config.account.mode == "hedging" and not strategy.supports_hedging:
        raise ConfigError("account.mode", f"{strategy.type_id} does not support hedging")  # AC-3
    if config.risk.mode != "fixed" and not strategy.sizes_by_risk:
        raise ConfigError("risk", f"{strategy.type_id} sizes by fixed volume only")  # AC-18
    problem = strategy.config_problem(
        config.instruments,
        [dataset_ref(ref)[0] for ref in config.datasets],
        risk_mode=config.risk.mode,
        account_mode=config.account.mode,
        params=config.params,
    )
    if problem is not None:
        raise ConfigError(*problem)
    return ParsedConfig(config, config.params, strategy)


def config_dict(config: RunConfig, *, live: bool = False) -> dict:
    """The validated config with defaults filled in, as stored in `record.json`; with `live`,
    without `costs` (B3-live-launcher D-8)."""
    left_out = {"period"} if config.period is None else set()
    if live:
        left_out.add("costs")
    data = config.model_dump(mode="json", by_alias=True, exclude=left_out)
    if config.account.mode == "netting":
        # A netting record stays byte-equal to one stored before the mode existed (plan 1.3, D-6).
        del data["account"]["mode"]
    return data


# The Costs a rerun or a save of a live run takes in place of the ones its record leaves out:
# each M1 bar's spread, the other fields at their defaults (B3-live-launcher D-9).
BAR_COSTS = {
    "spread_points": "bar",
    "min_spread_points": 0,
    "commission_per_lot": 0.0,
    "slippage_points": 0,
}


def rerun_config(record: dict) -> dict:
    """The config a rerun of `record` starts from: its `config`, with `costs` set to `BAR_COSTS`
    when the run is of mode `live` and the config has no `costs` key (B3-live-launcher AC-52,
    AC-57). Raises `KeyError` when the record has no `config`; `record` is not changed."""
    config = record["config"]
    if record.get("mode") == "live" and isinstance(config, dict) and "costs" not in config:
        return config | {"costs": dict(BAR_COSTS)}
    return config


def merge_overrides(base: dict, overrides: dict) -> dict:
    """`overrides` over `base` as a JSON merge patch (RFC 7386): objects merge key by key, a
    `null` deletes its key, every other value replaces whole (B4-api AC-17, B4-launcher D-6).
    Neither argument is changed."""
    merged = dict(base)
    for key, value in overrides.items():
        if value is None:
            merged.pop(key, None)
        elif isinstance(value, dict):
            old = merged.get(key)
            merged[key] = merge_overrides(old if isinstance(old, dict) else {}, value)
        else:
            merged[key] = value
    return merged


CONFIG_NAME = r"^[a-z0-9][a-z0-9_]*$"


def config_file_problem(
    rel_path: str, data: object, types: Mapping[str, type[Strategy]], *, live: bool = False
) -> str | None:
    """Why a file under `strategies/` is not a valid config, naming it; None when it is
    (AC-7). `rel_path` is relative to the project, `/`-separated; `data` its parsed JSON;
    `live` as `parse_config` takes it."""
    parts = rel_path.split("/")
    name = parts[-1].removesuffix(".json")
    placed = (
        len(parts) == 3
        and parts[0] == "strategies"
        and parts[2].endswith(".json")
        and re.match(CONFIG_NAME, name) is not None
    )
    if not placed:
        return f"{rel_path}: not at strategies/<type>/<name>.json with <name> {CONFIG_NAME}"
    try:
        parsed = parse_config(data, types, live=live)
    except ConfigError as e:
        return f"{rel_path}: {e.field}: {e.message}"
    except UnknownType as e:
        return f"{rel_path}: {e}"
    if parsed.strategy.type_id != parts[1]:
        return f"{rel_path}: type {parsed.strategy.type_id} is not its folder {parts[1]}"
    return None


JSON_SCHEMA = "https://json-schema.org/draft/2020-12/schema"


@cache
def _config_schema(strategy: type[Strategy]) -> dict:
    return {"$schema": JSON_SCHEMA} | config_model(strategy).model_json_schema()


def config_schema(strategy: type[Strategy]) -> dict:
    """The JSON Schema (draft 2020-12) of the type's whole config, from the model that checks
    `bt run` configs (AC-29–AC-31, D-7). Built once per type; each caller gets its own copy."""
    return deepcopy(_config_schema(strategy))
