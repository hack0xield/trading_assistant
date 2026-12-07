"""What a run needs to know about a symbol: price digits, contract size, profit currency (D-4)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    symbol: str
    digits: int
    contract_size: float
    currency_profit: str

    @property
    def point(self) -> float:
        """The smallest price step, 10^-digits (AC-24)."""
        return 10.0**-self.digits
