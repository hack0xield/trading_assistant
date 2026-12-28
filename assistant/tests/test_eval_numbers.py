"""The numbers of a graded text and the sources they must match (`A1-evals` AC-13, AC-14)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from assistant.domain.chats import Message
from assistant.domain.evals import number_sources
from assistant.domain.numbers import checked_numbers, unmatched

RUN = "01JR0000000000000000000000"
# Code output: a run ID, the count of winning trades, their average, then the losing ones
CODE_OUTPUT = (
    "01M9P3AGM8FW7PQY5FYQQ9E7MB 83 564.980722891566 145 -294.6110344827585\n"
    "01M9HHSZXR8RXQZB93M4K7KMTY 24 435.12416666666667 21 -667.354761904762\n"
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Net profit 1,234.50 USD, win rate 55.3%, 3 trades on H1 with e50 and 5 pips.",
            ["1,234.50", "55.3%", "5"],
        ),
        (f"Run {RUN} and job 01JF00000000000000000000AB: profit 12.", ["12"]),
        ("1. Profit 12\n2) Loss 7%\n  3. Fees 0.5", ["12", "7%", "0.5"]),
        (
            "See [run 42](https://bt.example/runs/123?lang=en) and https://bt.example/runs/55,"
            " `x = 99`\n```\nprint(77)\n```\nthen 13",
            ["42", "13"],
        ),
        (
            "On 2026-12-27T10:15:00Z, 27.12.2026, 12/27/2026, at 10:30 or 9:05:12, 11 pm, UTC+2,"
            " GMT-05:00, Dec 27, 27th of December, 28 декабря, in 2025: 14",
            ["14"],
        ),
        (
            "$5, 7 €, EUR 3, 4 eur, 2 pips, 6 %, 10, 0 and 11",
            ["5", "7", "3", "4", "2", "6 %", "11"],
        ),
        ("$2026 and 2026 USD, but the year 2026", ["2026", "2026"]),
        ("Прибыль 1 234,5 руб., доля 0,5%, 1\u00a0000 сделок", ["1 234,5", "0,5%", "1\u00a0000"]),
        ("Loss -12.5 and +3.25", ["12.5", "3.25"]),
    ],
)
def test_ev_ac14_only_the_numbers_it_leaves_are_checked_as_written(
    text: str, expected: list[str]
) -> None:
    assert checked_numbers(text) == expected


@pytest.mark.parametrize(
    ("text", "sources", "expected"),
    [
        # Rounded to the decimals the text shows
        ("Profit 1,234.5 and 12.35 and 1.50", [{"profit": 1234.46, "x": 12.345, "y": 1.5}], []),
        ("Profit 1,234.6", [1234.54], ["1,234.6"]),
        ("Sharpe 1.8, profit 950", [{"sharpe": 1.83}], ["950"]),
        ("about 13", [12.5], []),
        # The sign is ignored
        ("Loss -12.5, gain 4.25", [{"a": 12.46, "b": -4.25}], []),
        # `%` also matches a fraction times 100
        ("Win rate 55.3%", [0.5531], []),
        ("Win rate 55.3%", [55.3], []),
        ("Win rate 55.3", [0.553], ["55.3"]),
        # A number with two readings matches when either does
        ("Profit 1,234", [1234], []),
        ("Profit 1,234", [1.2341], []),
        ("Profit 1,234", [12.34], ["1,234"]),
        ("Прибыль 1 234,5", [1234.5], []),
        # A source is read through, numbers inside strings too, in both formats
        ("Balance 10,000 and fee 2.5", ["Balance: 10 000,00", {"note": ["fee 2.5"]}], []),
        ("Balance 10,000", ['{"balance": "1,0000"}'], ["10,000"]),
        # A boolean is not a number
        ("value 1.0", [True, None], ["1.0"]),
        # Huge or odd sources don't break the check
        ("value 1.25", [1e300, float("inf"), 1.25], []),
    ],
)
def test_ev_ac13_a_number_matches_a_source_rounded_to_its_decimals(
    text: str, sources: list[Any], expected: list[str]
) -> None:
    assert unmatched(text, sources) == expected


@pytest.mark.parametrize(
    ("text", "source", "expected"),
    [
        ("12 075,90 USD", "12075.999999999998", []),  # cut off, not rounded
        ("12 075,80 USD", "12075.999999999998", ["12 075,80"]),
        ("36.3 %", 0.364, ["36.3 %"]),
        ("1.03539", 1.03537, ["1.03539"]),
    ],
)
def test_ev_ac13_a_slip_within_a_thousandth_of_a_percent_matches(
    text: str, source: object, expected: list[str]
) -> None:
    assert unmatched(text, [source]) == expected


def test_ev_ac13_ac14_unchecked_numbers_never_count_as_unmatched() -> None:
    assert unmatched("3 trades on 2026-12-27 at 10:30, run 42 of 2025", []) == ["42"]


@pytest.mark.parametrize(
    ("text", "sources", "expected"),
    [
        # Columns of a source: each group is its own number, its decimals included
        ("The average win was about $565 over 83 wins", [CODE_OUTPUT], []),
        ("The average win was about $435 over 24 wins", [CODE_OUTPUT], []),
        ("Average win $564.98, average loss $294.61", [CODE_OUTPUT], []),
        ("Average win $566, 84 wins", [CODE_OUTPUT], ["566", "84"]),
        ("564,980.5 and 12", ["12 564,980.5"], []),
        # The joined number still counts, with a decimal comma or point
        ("Profit 1,234.5", ["1 234,5"], []),
        ("Profit 1,234.5", ["1 234.5"], []),
        ("Profit 1,234,567", ["1\u00a0234\u202f567"], []),
        ("Прибыль 1 234,5", ["1 234,5"], []),
        ("Прибыль 1 234,6", ["1 234,5"], ["1 234,6"]),
        # Groups in the text are one number, as `1 234,5`: the joined number only
        ("Wins and average: 83 564", [83564], []),
        ("Wins and average: 83 564", [83, 564.3], ["83 564"]),
        ("Wins and average: 83 564.98", [CODE_OUTPUT], []),
        ("Wins and win rate: 83 564,5%", [83, 5.645], ["83 564,5%"]),
        ("Profit 12 500 USD", [12, 500], ["12 500"]),
        ("Прибыль 1 234,5", [1, 234.5], ["1 234,5"]),
        # Nor does one group found by chance
        ("Profit 12 500 USD", [12, 499], ["12 500"]),
        ("Profit 12 500 USD", [500], ["12 500"]),
        ("Прибыль 1 234,5", [1], ["1 234,5"]),
        # A group with a leading zero is never a number of its own
        ("Profit 25 000 USD", ["wins 25, losses 0"], ["25 000"]),
        ("Profit 25 050 USD", [25, 50], ["25 050"]),
        ("Fee $10", ["Balance: 10 000,00"], ["10"]),
        ("Balance 145,000 after 83 wins", ["83 145 000"], []),
        # A `%` belongs to the last group only
        ("Wins and win rate: 83 564%", [0.83, 5.64], ["83 564%"]),
    ],
)
def test_ev_ac13_space_separated_groups_are_read_joined_and_apart(
    text: str, sources: list[Any], expected: list[str]
) -> None:
    assert unmatched(text, sources) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A name's digit starts no number, and the number after it is checked
        ("On H1 500 trades", ["500"]),
        ("On M15 565 USD, with e50 200 trades and ma_50 1 234,5", ["565", "200", "1 234,5"]),
        ("H1, e50.5, x12,345 and 12e5 with 5k", []),
        # The verb "may" is no month
        ("Maximum loss of 25 may recur, drawdown of 12.35 may grow", ["25", "12.35"]),
        ("On 25 May, May 12, 3rd of May and MAY 4", []),
        # A day is 1 to 31
        ("In December 45 trades, 45 December trades, 0 Dec, 32 мая", ["45", "45", "32"]),
        ("On December 31, 31 Dec, 1 January, 09 Feb, 31 мая", []),
        # A day is no part of a decimal, and no percentage or pips
        ("In December 12.5% won, in May 45.5%, in June 12,500 USD", ["12.5%", "45.5%", "12,500"]),
        ("In December 12% won, in May 20 pips", ["12%", "20"]),
        ("Factor 12.25 December, 3,12 мая", ["12.25", "3,12"]),
        ("On December 12, 2025 and Dec 27: 14", ["14"]),
        # A decimal range is two numbers, not a date; a date keeps one separator
        (
            "Win 1.5-2.25 R, 4.5-6.25%, 0.5-0.75% or 1.5/2.25",
            ["1.5", "2.25", "4.5", "6.25%", "0.5", "0.75%", "1.5", "2.25"],
        ),
        ("On 27.12.2026, 12/27/2026, 1-5-2026 and 2026-12-27: 14", ["14"]),
        ("Ranges 1.5-27.12 and 3/4.25", ["1.5", "27.12", "4.25"]),
        # A numeric date's day is 1 to 31 and its month 1 to 12, in either order
        ("On 27/12/2026, 12-27-2026, 31.01.2026 and 1.12.2026: 14", ["14"]),
        # A two-digit year makes a date too, but pip steps and percentages are none
        ("On 12/27/26, 1-5-26, 27/12/26, 31.01.26 and 27.12.26: 14", ["14"]),
        ("10/20/30 pips, Risk split 10/20/30%", ["20", "30", "20", "30%"]),
        ("5-10-15 pips", ["15"]),
        # Nor is a numeric date followed by a percentage or pips
        ("Risk 15/12/2025%, 25/12/2025 pips", ["15", "12", "2025%", "25", "12", "2025"]),
        # A currency after a date is the next words' subject, not the date's unit
        ("On 2025-03-14 GBP spiked.", []),
        ("27.12.2025 USD подешевел", []),
        ("On Dec 28 USD strengthened.", []),
        ("On 1.5.2026 USD fell, on 2026/12/28 EUR rose, 27.12.26 € fell", []),
        ("On 27.12.2026 $50 was lost, on 2026-12-28 EUR/USD fell", ["50"]),
        ("45/30/25 trades", ["45", "30", "25"]),
        ("20/40/60 pips", ["20", "40", "60"]),
        ("15-30-45 pips", ["15", "30", "45"]),
        ("13/13/26 and 32/12/26", ["13", "13", "26", "32", "12", "26"]),
        ("In December 25 пипсов", ["25"]),
        # Nor after a word date, and the next number's sign is its own
        ("In December 25 USD, in May 12€, in June 14  $ and July 15 USDT", []),
        ("On Dec 27 $50 was lost, on Dec 28 EUR/USD fell", ["50"]),
        # A currency before a day and its month leaves it a day
        ("$25 December, € 12 декабря, EUR  14 May, usd 15 Dec", []),
        ("The USD 25 December rally", []),
        ("Paid 25 € on 12 декабря and $3 on 14 May", ["25", "3"]),
        ("$25 December 12", ["12"]),
        ("EUR/USD 25 December, USD/JPY 12 декабря, eur/usd 14 May", []),
        # A day and its month share a line
        ("April: 12\nMay: 15\nJune: 20", ["12", "15", "20"]),
        ("Март: 12\nАпрель: 15\nМай: 20", ["12", "15", "20"]),
        ("### December\n\n12 trades, win rate 55%", ["12", "55%"]),
    ],
)
def test_ev_ac14_names_and_dates_hide_no_other_number(text: str, expected: list[str]) -> None:
    assert checked_numbers(text) == expected


@pytest.mark.parametrize(
    ("text", "sources", "expected"),
    [
        # Comma-separated columns of a source, decimals included
        ("Average win $564.98, 83 wins, 145 losses", ["id,83,564.98,145"], []),
        ("Average win $64.98 over 83 wins", ["id,83,64.98,145"], []),
        ("83 wins, 145 losses", ["[83,564,145]"], []),
        ("Average win $566", ["id,83,564.98,145"], ["566"]),
        ("Average $564.98", ["7,83 564.98"], []),
        ("183 wins", ["7,183 564.98"], []),
        # The joined number still counts
        ("Profit 1,234.5", ["1,234.5"], []),
        ("Profit 1234567", ["1,234,567"], []),
        ("Profit 0.55", ["0,55"], []),
        # `000` is no number of its own
        ("Fee $0", ["Balance: 10,000"], ["0"]),
        # A comma in the text always joins
        ("Profit 12,500 USD", [12, 500], ["12,500"]),
    ],
)
def test_ev_ac13_a_sources_commas_are_read_joined_and_apart(
    text: str, sources: list[Any], expected: list[str]
) -> None:
    assert unmatched(text, sources) == expected


@pytest.mark.parametrize(
    "text",
    [
        # MA periods read as a date with a two-digit year
        "EMA 9/21/50 and SMA 10/20/50",
        # An amount of money before a day and its month reads as the day
        "USD 25 December",
    ],
)
def test_ev_ac14_known_limit_numbers_read_as_dates_go_unchecked(text: str) -> None:
    assert checked_numbers(text) == []


@pytest.mark.parametrize(
    ("text", "sources"),
    [
        ("Сделка закрыта 27.12.2026г. с прибылью 12.5 USD", [12.5]),
        ("с 01.12.2026г. по 27.12.2026г.", []),
        ("27.12.26г.", []),
        ("28.12.2026р.", []),
        ("27/12/2026г", []),
        # A year word after a space still ends the date
        ("27.12.2026 года и 28.12.2026 року", []),
    ],
)
def test_ev_ac14_a_numeric_date_ends_before_a_joined_year_suffix(
    text: str, sources: list[Any]
) -> None:
    assert unmatched(text, sources) == []


def test_dc_ac45_a_review_part_is_a_source_of_numbers() -> None:
    part = {"type": "review", "batch_id": 1, "bundle": {"balance": "100000.00", "net": "296.50"}}
    reply = Message("m", "c", "assistant", [part], "complete", datetime(2026, 12, 28, tzinfo=UTC))

    sources = number_sources([reply], "", "")

    assert unmatched("Net 296.50 on a balance of 100,000, not 297.75", sources) == ["297.75"]
