"""A quantity's box and how a quantity shows (apps/core/quantity.py, SHOP-21, SHOP-24, STOCK-4)."""

from decimal import Decimal

import pytest

from apps.core.quantity import QuantityFormField, quantity_words

IN_NUMBERS = "Type the quantity in numbers, like 4 or 6.5."
TOO_LONG = "A quantity has at most 6 digits before the point and 2 after."


@pytest.mark.parametrize(
    ("typed", "quantity"),
    [
        ("4", "4"),
        ("6.5", "6.5"),
        (" 2 ", "2"),
        (".5", "0.5"),
        ("999999.99", "999999.99"),
        # As a shop's bill prints it (ADR-0047).
        ("16.000", "16"),
        ("10.500", "10.5"),
        ("0.250000", "0.25"),
        ("1,000", "1000"),
        ("1,600.000", "1600"),
        ("999,999.990", "999999.99"),
    ],
)
def test_shop_21_a_quantity_is_typed_whole_or_with_a_point_as_its_bill_prints_it(typed, quantity):
    assert QuantityFormField().clean(typed) == Decimal(quantity)


@pytest.mark.parametrize(
    ("typed", "words"),
    [
        pytest.param("", "Type a quantity.", id="empty"),
        pytest.param(None, "Type a quantity.", id="never sent"),
        pytest.param("0", "Type a quantity above zero.", id="zero"),
        pytest.param("-2", "Type a quantity above zero.", id="negative"),
        pytest.param("1,5", IN_NUMBERS, id="a comma: 1,5 would become 15"),
        pytest.param("2_95", IN_NUMBERS, id="an underscore: Python reads it as 295"),
        pytest.param("1e3", IN_NUMBERS, id="a power of ten"),
        pytest.param("\u0d67\u0d68", IN_NUMBERS, id="Malayalam digits"),
        pytest.param("4 nos", IN_NUMBERS, id="a word after it"),
        pytest.param("NaN", IN_NUMBERS, id="NaN"),
        pytest.param("0,500", IN_NUMBERS, id="half a kilo with a comma would become 500"),
        pytest.param("6.555", TOO_LONG, id="a third decimal"),
        pytest.param("16.005", TOO_LONG, id="a true third decimal is never rounded"),
        pytest.param("16.0050", TOO_LONG, id="nor one with a zero after it"),
        pytest.param("1000000", TOO_LONG, id="too many digits"),
    ],
)
def test_shop_21_anything_else_is_refused_in_plain_words(typed, words):
    with pytest.raises(Exception) as refused:
        QuantityFormField().clean(typed)

    assert refused.value.messages == [words]


def test_stock_9_a_count_may_be_zero_and_never_below_it():
    """An empty shelf is counted as 0."""
    counted = QuantityFormField(allow_zero=True)

    assert counted.clean("0") == 0
    with pytest.raises(Exception, match="A quantity cannot be below zero"):
        counted.clean("-1")


@pytest.mark.parametrize(
    ("saved", "shown"), [(1, "1"), (Decimal("4.00"), "4"), (Decimal("6.50"), "6.5"), ("6.", "6.")]
)
def test_shop_21_a_saved_quantity_shows_ready_to_type_over(saved, shown):
    assert QuantityFormField().prepare_value(saved) == shown


@pytest.mark.parametrize(
    ("quantity", "shown"),
    [
        ("4.00", "4"),
        ("6.50", "6.5"),
        ("0.25", "0.25"),
        ("10.00", "10"),
        ("1000.00", "1,000"),
        ("0.00", "0"),
        # A product's number below zero (STOCK-8).
        ("-2.00", "-2"),
        ("-1250.50", "-1,250.5"),
    ],
)
def test_shop_24_a_quantity_shows_as_people_write_it(quantity, shown):
    assert quantity_words(Decimal(quantity)) == shown
