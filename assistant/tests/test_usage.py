"""The price of a model call (A0-runtime AC-28)."""

import json
from decimal import Decimal
from pathlib import Path

from assistant.domain.usage import Tokens, cost, parse_models

PRICES = Path(__file__).parents[1] / "config" / "prices.json"


def test_rt_ac28_cost_is_each_token_count_times_its_price_per_million() -> None:
    price = parse_models(json.loads(PRICES.read_text()))["claude-sonnet-5-6"].price

    spent = cost(Tokens(input=1_000, output=500, cache_read=10_000, cache_write=2_000), price)

    # 1000 * 2 + 500 * 10 + 10000 * 0.10 + 2000 * 2.50 = 13000 USD per million
    assert spent == Decimal("0.013")


def test_rt_ac28_a_count_that_was_not_reported_adds_nothing() -> None:
    row = {
        "name": "M",
        "efforts": [],
        "input": 2,
        "output": 10,
        "cache_read": 0.1,
        "cache_write": 2.5,
    }
    price = parse_models({"m": row})["m"].price

    assert cost(Tokens(input=3, cache_read=1), price) == Decimal("0.0000061")
