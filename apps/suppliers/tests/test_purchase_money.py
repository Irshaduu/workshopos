"""The money of a purchase, with no page and no database (apps/suppliers/purchase_money.py): what
is read from a shop's bill, what is left to ask about, and what each line cost. Every figure is made
up.

The kinds of bill at the end are what real papers look like and what else a shop may print, each
made at random from a fixed seed: whatever the bill, what is owed is the paper's own total, and the
costs add up to it, to the paisa."""

import random
from decimal import ROUND_HALF_UP, Decimal

import pytest

from apps.core.money import rounded
from apps.suppliers.purchase_money import (
    WHY_LESS,
    WHY_MORE,
    BillFigures,
    WhyLeft,
    costs_of,
    explained_by,
    is_far_from,
    left_to_explain,
    price_per_unit,
    read_gst,
    usual_gst,
)

ZERO = Decimal("0")


def money(*typed):
    return [Decimal(one) for one in typed]


# The GST the page reads (STOCK-59).


@pytest.mark.parametrize(
    ("lines", "gst"),
    [
        ("10000", "1800.00"),
        # Twice 9%, each half rounded: 686.439 is 686.44.
        ("7627.10", "1372.88"),
        ("0.01", "0.00"),
        ("0.66", "0.12"),
        # Where the halves and 18% at once differ: 9.0027 twice is 18.00, never 18.01, and 0.0153
        # twice is 0.04, never 0.03.
        ("100.03", "18.00"),
        ("0.17", "0.04"),
        ("0", "0.00"),
    ],
)
def test_stock_59_the_gst_is_twice_9_percent_each_half_rounded(lines, gst):
    assert usual_gst(Decimal(lines)) == Decimal(gst)


@pytest.mark.parametrize(
    ("lines", "total", "gst"),
    [
        pytest.param("10000", "11800", "1800", id="under the products"),
        pytest.param("7627.10", "9000", "1372.88", id="rounded to the whole rupee"),
        pytest.param("7627.10", "8999.01", "1372.88", id="a paisa under a rupee away"),
        pytest.param("11800", "11800", "0", id="inside the amounts, or none"),
        pytest.param("11800.49", "11800", "0", id="inside, and rounded"),
        pytest.param("10000.99", "10000", "0", id="99 paise less"),
        pytest.param("0", "0", "0", id="free goods alone"),
    ],
)
def test_stock_59_a_usual_bill_is_read_with_no_question(lines, total, gst):
    assert read_gst(Decimal(lines), Decimal(total)) == Decimal(gst)


@pytest.mark.parametrize(
    ("lines", "total"),
    [
        pytest.param("10000", "10001", id="a rupee more than the lines"),
        pytest.param("10000", "9999", id="a rupee less"),
        pytest.param("10000", "11801", id="a rupee more than with the GST"),
        pytest.param("10000", "11799", id="a rupee less than with it"),
        pytest.param("10000", "10500", id="another rate, 5%"),
        pytest.param("10000", "1180", id="a slip of ten"),
        pytest.param("0", "500", id="a total for free goods alone"),
    ],
)
def test_stock_59_any_other_total_has_to_be_asked_about(lines, total):
    assert read_gst(Decimal(lines), Decimal(total)) is None


@pytest.mark.parametrize("paise", range(1, 1201))
def test_stock_59_on_a_bill_of_a_few_rupees_the_nearer_one_is_taken(paise):
    lines = Decimal(paise) / 100

    assert read_gst(lines, lines) == 0
    assert read_gst(lines, lines + usual_gst(lines)) == usual_gst(lines)


# What is left to ask about (STOCK-24, STOCK-49).


@pytest.mark.parametrize(
    ("lines", "gst", "total", "left"),
    [
        pytest.param("10000", "1800", "11300", "-500", id="less"),
        pytest.param("10000", "1800", "14160", "2360", id="more"),
        pytest.param("7627.10", "1372.88", "8500", "-500", id="from whole rupees, as shops round"),
        pytest.param("7627.10", "1372.88", "8500.50", "-499.48", id="a total with paise, as it is"),
        pytest.param("10000", "0", "10000.99", "0", id="under a rupee is the round-off"),
        pytest.param("10000", "0", "10001", "1", id="a rupee is not"),
        pytest.param("10000.50", "0", "10002", "1", id="half a rupee rounds up"),
    ],
)
def test_stock_24_what_is_left_is_counted_from_whole_rupees_when_the_total_is_one(
    lines, gst, total, left
):
    assert left_to_explain(*money(lines, gst, total)) == Decimal(left)


def test_stock_24_each_answer_keeps_what_it_says_and_owes_what_is_owed():
    lines, gst = money("10000", "1800")

    assert explained_by(lines, gst, Decimal("12000"), WhyLeft.CHARGE) == BillFigures(
        *money("12000", "1800"), other_charge=Decimal("200")
    )
    assert explained_by(lines, gst, Decimal("11300"), WhyLeft.DISCOUNT) == BillFigures(
        *money("11300", "1800"), discount=Decimal("500")
    )
    # Parts for a car of 2,360 are owed in Spare shops, and 500 of goods given back come off the
    # purchase they came with: here the products and their GST are owed, no more and no less.
    # The paper's own total stays with them, so the two can always be compared.
    for total, why, car_parts, given_back in (
        ("14160", WhyLeft.CAR, 2360, 0),
        ("11300", WhyLeft.BACK, 0, 500),
    ):
        figures = explained_by(lines, gst, Decimal(total), why)
        elsewhere = Decimal(total) - 11800
        assert figures == BillFigures(*money("11800", "1800"), elsewhere=elsewhere)
        assert figures.bill_total == Decimal(total)
        assert (figures.car_parts, figures.given_back) == (car_parts, given_back)


def test_stock_24_a_bill_that_says_more_and_one_that_says_less_get_their_own_answers():
    assert set(WHY_MORE) | set(WHY_LESS) == set(WhyLeft)
    assert set(WHY_MORE) & set(WHY_LESS) == {WhyLeft.WRONG}


def test_stock_49_the_round_off_is_worked_out_with_a_minus_when_it_takes_off():
    lines = Decimal("7627.10")

    assert BillFigures(*money("9000", "1372.88")).round_off(lines) == Decimal("0.02")
    assert BillFigures(Decimal("7627")).round_off(lines) == Decimal("-0.10")


# What each line cost (STOCK-25, STOCK-33, STOCK-44).


def test_stock_25_each_line_takes_its_share_by_its_amount():
    figures = BillFigures(total=Decimal("11800"), gst=Decimal("1800"))

    assert costs_of(money("7500", "2500"), figures) == money("8850", "2950")


def test_stock_25_the_paise_left_over_go_to_the_largest_line_and_a_free_one_takes_none():
    # A third of 10 each is 3.33, so one paisa is left over.
    figures = BillFigures(total=Decimal("310"), other_charge=Decimal("10"))

    assert costs_of(money("100", "100", "0", "100"), figures) == money(
        "103.34", "103.33", "0", "103.33"
    )
    # One too many, where each share rounds up: 20 over three lines is 6.67 each.
    figures = BillFigures(total=Decimal("320"), other_charge=Decimal("20"))
    assert costs_of(money("100", "100", "100"), figures) == money("106.66", "106.67", "106.67")


def test_stock_33_a_discount_on_the_bill_changes_no_cost():
    amounts = money("6000", "4000")
    plain = BillFigures(total=Decimal("11800"), gst=Decimal("1800"))
    let_off = BillFigures(*money("11300", "1800"), discount=Decimal("500"))

    assert costs_of(amounts, let_off) == costs_of(amounts, plain) == money("7080", "4720")


def test_stock_44_the_costs_hold_the_round_off():
    figures = BillFigures(*money("9000", "1372.88"))

    assert sum(costs_of(money("5000.10", "2627"), figures)) == 9000


def test_stock_25_free_goods_alone_cost_nothing():
    assert costs_of(money("0", "0"), BillFigures(total=ZERO)) == money("0", "0")


def test_stock_25_no_cost_goes_below_zero_even_where_every_line_is_a_paisa():
    amounts = money(*["0.01"] * 100)
    figures = BillFigures(total=Decimal("0.51"))

    costs = costs_of(amounts, figures)

    assert min(costs) >= 0
    assert sum(costs) == Decimal("0.51")


# The price per unit beside an amount (STOCK-23).


def test_stock_23_the_price_per_unit_is_the_amount_over_the_quantity():
    assert price_per_unit(*money("12400", "20")) == 620
    assert price_per_unit(*money("100", "3")) == Decimal("33.33")
    assert price_per_unit(*money("0", "3")) == 0


@pytest.mark.parametrize(
    ("price", "last", "far"),
    [
        pytest.param("71", "710", True, id="a slip of ten"),
        # A rate of 600 typed as the amount of 2 makes exactly half.
        pytest.param("300", "600", True, id="exactly half"),
        pytest.param("300.02", "600", False, id="a little over half"),
        pytest.param("1200", "600", True, id="exactly double"),
        pytest.param("1199.98", "600", False, id="a little under double"),
        pytest.param("620", "600", False, id="a usual rise"),
        pytest.param("33.34", "66.67", True, id="a rounded rate as the amount of 2"),
    ],
)
def test_stock_23_a_price_far_from_the_last_one_is_marked(price, last, far):
    assert is_far_from(*money(price, last)) is far


# Every kind of bill, at random from a fixed seed.

MADE_OF_EACH = 400


def whole(amount):
    return amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def some(rng, count, low=5_000, high=3_000_000):
    return [Decimal(rng.randint(low, high)) / 100 for _ in range(count)]


def shop_rounds(rng, amount):
    """As shops round: mostly to the whole rupee, sometimes to the paisa, sometimes always down."""
    return rng.choice([whole, whole, whole, rounded, lambda exact: Decimal(int(exact))])(amount)


def under_the_products(rng):
    amounts = some(rng, rng.randint(1, 6))
    return amounts, shop_rounds(rng, sum(amounts) + usual_gst(sum(amounts))), {}


def inside_or_none(rng):
    amounts = some(rng, rng.randint(1, 6))
    return amounts, shop_rounds(rng, sum(amounts)), {}


def rounded_line_by_line(rng):
    amounts = some(rng, rng.randint(1, 6))
    gst = sum(rounded(amount * Decimal("0.18")) for amount in amounts)
    return amounts, rng.choice([whole, rounded])(sum(amounts) + gst), {}


def with_a_free_product(rng):
    amounts = [*some(rng, rng.randint(1, 3)), ZERO]
    rng.shuffle(amounts)
    return amounts, shop_rounds(rng, sum(amounts) + usual_gst(sum(amounts))), {}


def of_crores(rng):
    amounts = some(rng, rng.randint(1, 3), low=10**9, high=10**11)
    return amounts, shop_rounds(rng, sum(amounts) + usual_gst(sum(amounts))), {}


def with_transport(rng):
    amounts = some(rng, rng.randint(1, 4))
    gst, charge = usual_gst(sum(amounts)), Decimal(rng.randint(5, 80) * 10)
    total = shop_rounds(rng, sum(amounts) + gst + charge)
    return amounts, total, {"gst": gst, "why": WhyLeft.CHARGE, "named": charge}


def with_a_credit(rng):
    amounts = some(rng, rng.randint(1, 4), low=100_000)
    gst, credit = usual_gst(sum(amounts)), Decimal(rng.randint(5, 90) * 10)
    total = shop_rounds(rng, sum(amounts) + gst) - credit
    return amounts, total, {"gst": gst, "why": WhyLeft.DISCOUNT, "named": credit}


def with_a_part_for_a_car(rng):
    amounts, part = some(rng, rng.randint(1, 3)), some(rng, 1)[0]
    total = shop_rounds(rng, sum(amounts) + part + usual_gst(sum(amounts) + part))
    named = part + usual_gst(part)
    return amounts, total, {"gst": usual_gst(sum(amounts)), "why": WhyLeft.CAR, "named": named}


def with_goods_given_back(rng):
    amounts, back = some(rng, rng.randint(1, 3), low=400_000), some(rng, 1, high=300_000)[0]
    gst, named = usual_gst(sum(amounts)), back + usual_gst(back)
    total = shop_rounds(rng, sum(amounts) + gst - named)
    return amounts, total, {"gst": gst, "why": WhyLeft.BACK, "named": named}


def at_another_rate(rng):
    amounts = some(rng, rng.randint(1, 4))
    gst = 2 * rounded(sum(amounts) * Decimal("0.025"))
    return amounts, shop_rounds(rng, sum(amounts) + gst), {"gst": gst, "why": None}


USUAL = [under_the_products, inside_or_none, rounded_line_by_line, with_a_free_product, of_crores]
ASKED = [
    with_transport,
    with_a_credit,
    with_a_part_for_a_car,
    with_goods_given_back,
    at_another_rate,
]


def check(amounts, figures):
    """What holds for every purchase: the round-off under a rupee, nothing below zero, and the costs
    adding up to the total, with the discount on top."""
    costs = costs_of(amounts, figures)
    assert abs(figures.round_off(sum(amounts))) < 1
    assert min(figures.total, figures.gst, figures.other_charge, figures.discount, *costs) >= 0
    assert sum(costs) == figures.total + figures.discount
    assert all(cost == 0 for cost, amount in zip(costs, amounts, strict=True) if amount == 0)


@pytest.mark.parametrize("bill", USUAL, ids=lambda bill: bill.__name__)
def test_a_usual_bill_never_asks_and_owes_the_papers_total(bill):
    rng = random.Random(11)  # noqa: S311 (made-up bills, not a secret)

    for _ in range(MADE_OF_EACH):
        amounts, total, _more = bill(rng)
        gst = read_gst(sum(amounts), total)

        assert gst is not None, (amounts, total)
        check(amounts, BillFigures(total, gst))


@pytest.mark.parametrize("bill", ASKED, ids=lambda bill: bill.__name__)
def test_any_other_bill_asks_and_with_its_answer_the_paper_is_owed_whole(bill):
    rng = random.Random(11)  # noqa: S311 (made-up bills, not a secret)

    for _ in range(MADE_OF_EACH):
        amounts, total, more = bill(rng)
        lines = sum(amounts)
        assert read_gst(lines, total) is None, (amounts, total)
        left = left_to_explain(lines, more["gst"], total)
        if more["why"] is None:
            # Another rate, typed in the question's box, leaves nothing to answer.
            assert left == 0
            check(amounts, BillFigures(total, more["gst"]))
            continue
        figures = explained_by(lines, more["gst"], total, more["why"])

        check(amounts, figures)
        assert more["why"] in (WHY_MORE if left > 0 else WHY_LESS)
        # What is owed here and elsewhere together is the paper's total, and the amount named is the
        # paper's own, but for the paise of its rounding.
        elsewhere = left if more["why"] in (WhyLeft.CAR, WhyLeft.BACK) else ZERO
        assert (figures.elsewhere, figures.bill_total) == (elsewhere, total)
        assert abs(abs(left) - more["named"]) < Decimal("1.53")
