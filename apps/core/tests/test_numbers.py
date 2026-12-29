"""How a typed number is read, the same in every box (apps/core/numbers.py, ADR-0047). What each
box does with it: test_money.py, test_quantity.py and the job card's own tests."""

import time
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError

from apps.core.numbers import typed_number

BOX = SimpleNamespace(error_messages={"invalid": "Type it in numbers."})


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("20,603.39", "20603.39"),
        ("1,47,500", "147500"),
        ("147,500", "147500"),
        ("12,34,567.89", "1234567.89"),
        ("1,234,567", "1234567"),
        ("9,99,99,99,999.99", "9999999999.99"),
        ("1,000", "1000"),
        ("1,000.", "1000."),
        ("-1,000", "-1000"),
        ("20603.39", "20603.39"),
        (".50", ".50"),
        ("007", "007"),
    ],
)
def test_a_comma_is_taken_where_a_bill_prints_one(typed, read):
    assert typed_number(typed, BOX) == read


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param("2,95", id="two digits after it may mean 2.95"),
        pytest.param("1,5", id="one digit after it"),
        pytest.param("0,500", id="half a kilo, with a comma for its point"),
        pytest.param("00,500", id="and with one more 0"),
        pytest.param("1,47,50", id="a digit is missing at the end"),
        pytest.param("20,6033", id="one too many at the end"),
        pytest.param("1,4,750", id="one digit between two commas"),
        pytest.param("1,23,456,789", id="grouped at two and then at three"),
        pytest.param("123,45,678", id="three digits before groups of two"),
        pytest.param("20.603,39", id="the point and the comma changed places"),
        pytest.param("1.2,300", id="a comma after the point"),
        pytest.param("1,,000", id="two commas together"),
        pytest.param(",500", id="nothing before it"),
        pytest.param("1,000,", id="nothing after it"),
        pytest.param("1 000", id="a space in its place"),
        pytest.param("", id="nothing at all"),
    ],
)
def test_a_comma_anywhere_else_is_refused_and_never_guessed(typed):
    with pytest.raises(ValidationError) as refused:
        typed_number(typed, BOX)

    assert refused.value.messages == ["Type it in numbers."]


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param("1" * 400_000 + "x", id="digits"),
        pytest.param("1" + ",111" * 100_000 + "x", id="groups of three"),
        pytest.param("1" + ",11" * 130_000 + "x", id="groups of two"),
    ],
)
def test_a_very_long_line_is_refused_at_once(typed):
    # An older pattern took about 10 seconds on 40,000 digits, so one person could freeze a worker.
    started = time.perf_counter()

    with pytest.raises(ValidationError):
        typed_number(typed, BOX)

    assert time.perf_counter() - started < 1
