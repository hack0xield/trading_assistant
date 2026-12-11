"""Position sizing: a fixed volume, or the volume that risks a percent of the balance or an
amount of money between the entry and the stop (B1-shared-parts AC-15, AC-16, AC-44, D-2)."""

from dataclasses import dataclass
from math import floor
from typing import Literal

VOLUME_DIGITS = 8  # as the broker rounds volumes (plan 1.4)

Mode = Literal["fixed", "percent", "money"]


@dataclass(frozen=True)
class VolumeRules:
    """The `instrument_specs` values that size an order, as of one time (AC-44)."""

    contract_size: float
    volume_min: float
    volume_step: float


@dataclass(frozen=True)
class Sizing:
    """The config's `risk`: only the amount of the `mode` is set."""

    mode: Mode = "fixed"
    volume: float | None = 1.0
    percent: float | None = None
    money: float | None = None


@dataclass(frozen=True)
class Size:
    """A volume, or no volume and the reason (AC-16)."""

    volume: float | None
    reason: str | None = None


def round_down(volume: float, step: float) -> float:
    """`volume` rounded down to a multiple of `step`, as `floor(v / step + 1e-9) × step`."""
    return round(floor(volume / step + 1e-9) * step, VOLUME_DIGITS)


def size(
    sizing: Sizing, rules: VolumeRules, balance: float, entry: float, stop: float | None
) -> Size:
    """The volume for an entry at `entry` with a stop at `stop` (AC-15, AC-16)."""
    if sizing.mode == "fixed":
        return Size(sizing.volume)
    if stop is None or stop == entry:
        return Size(None, "no stop distance")
    if sizing.mode == "money":
        risk = float(sizing.money or 0.0)
    else:
        risk = balance * float(sizing.percent or 0.0) / 100
    volume = round_down(risk / (abs(entry - stop) * rules.contract_size), rules.volume_step)
    if volume < rules.volume_min:
        return Size(None, "below min volume")
    return Size(volume)
