"""The money of a purchase, with no page and no database (apps/suppliers/purchase_money.py): how a
shop's bill adds up, what is left to explain, and what each line cost. Every figure is made up.

The kinds of bill at the end are what real papers look like and what else a shop may print, each
made at random from a fixed seed: whatever the bill, what is owed is the paper's own total, and the
costs add up to it, to the paisa."""

import random
from decimal import ROUND_HALF_UP, Decimal

import pytest

from apps.core.money import BIGGEST_AMOUNT, rounded
from apps.suppliers.purchase_money import (
    LOW_GST,
    USUAL_GST,
    AddedUp,
    BillFigures,
    costs_of,
    figures_from,
    gst_of,
    is_above_the_bill,
    is_far_from,
    is_news,
    likely_reading,
    prices_for_one,
    read_total,
)

ZERO = Decimal("0")


def money(*typed):
    return [Decimal(one) for one in typed]


def read(lines, total, **boxes):
    """How the page reads a bill, as its GST and the rate; None when something is left."""
    boxes = {box: Decimal(amount) for box, amount in boxes.items()}
    way = read_total(Decimal(lines), Decimal(total), **boxes)
    return None if way is None else (way.gst, way.rate)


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
def test_stock_59_the_gst_is_twice_half_of_its_rate_each_half_rounded(lines, gst):
    assert gst_of(Decimal(lines), USUAL_GST) == Decimal(gst)


def test_stock_59_at_5_percent_each_half_is_rounded_too():
    # 2.5% of 100.20 is 2.505, so 2.51 twice, where 5% at once is 5.01.
    assert gst_of(Decimal("100.20"), LOW_GST) == Decimal("5.02")
    assert gst_of(Decimal("1200"), LOW_GST) == 60


@pytest.mark.parametrize(
    ("lines", "total", "gst", "rate"),
    [
        pytest.param("10000", "11800", "1800", 18, id="under the products"),
        pytest.param("7627.10", "9000", "1372.88", 18, id="rounded to the whole rupee"),
        pytest.param("7627.10", "8999.01", "1372.88", 18, id="a paisa under a rupee away"),
        pytest.param("1200", "1260", "60", 5, id="at 5%"),
        pytest.param("11800", "11800", "0", 0, id="inside the amounts, or none"),
        pytest.param("11800.49", "11800", "0", 0, id="inside, and rounded"),
        pytest.param("10000.99", "10000", "0", 0, id="99 paise less"),
        pytest.param("0", "0", "0", 0, id="free goods alone"),
    ],
)
def test_stock_59_a_usual_bill_is_read_with_no_question(lines, total, gst, rate):
    assert read(lines, total) == (Decimal(gst), rate)


@pytest.mark.parametrize(
    ("lines", "total"),
    [
        pytest.param("10000", "10001", id="a rupee more than the lines"),
        pytest.param("10000", "9999", id="a rupee less"),
        pytest.param("10000", "11801", id="a rupee more than with the GST"),
        pytest.param("10000", "11799", id="a rupee less than with it"),
        pytest.param("10000", "10501", id="a rupee more than at 5%"),
        pytest.param("10000", "12800", id="another rate, 28%"),
        pytest.param("10000", "1180", id="a slip of ten"),
        pytest.param("0", "500", id="a total for free goods alone"),
    ],
)
def test_stock_59_any_other_total_leaves_something_to_explain(lines, total):
    assert read(lines, total) is None


@pytest.mark.parametrize("paise", range(1, 1201))
def test_stock_59_on_a_bill_of_a_few_rupees_the_nearest_one_is_taken(paise):
    lines = Decimal(paise) / 100

    for rate in (USUAL_GST, LOW_GST):
        gst = gst_of(lines, rate)
        assert read(lines, lines + gst)[0] == gst
    assert read(lines, lines)[0] == 0


def test_stock_59_of_two_ways_as_near_as_each_other_the_usual_one_is_taken():
    """A total of 1.12 is 6 paise from both 1.18 and 1.06."""
    assert read("1", "1.12") == (Decimal("0.18"), 18)


@pytest.mark.parametrize(
    ("total", "boxes", "gst", "rate"),
    [
        # Freight of 250 has GST on it by law: 10,250 x 18%.
        pytest.param("12095", {"charge": "250"}, "1845", 18, id="GST on the transport too"),
        pytest.param("12050", {"charge": "250"}, "1800", 18, id="transport with none on it"),
        pytest.param("10250", {"charge": "250"}, "0", 0, id="transport, and no GST at all"),
        pytest.param("10762.50", {"charge": "250"}, "512.50", 5, id="transport at 5%"),
        # A bill takes its own discount off first; a credit note comes off after the GST.
        pytest.param("10620", {"discount": "1000"}, "1620", 18, id="a discount before the GST"),
        pytest.param("10800", {"discount": "1000"}, "1800", 18, id="a credit after it"),
        pytest.param("9000", {"discount": "1000"}, "0", 0, id="a discount, and no GST"),
        pytest.param("9450", {"discount": "1000"}, "450", 5, id="a discount at 5%"),
        pytest.param(
            "10915", {"charge": "250", "discount": "1000"}, "1665", 18, id="both before the GST"
        ),
        pytest.param(
            "11095",
            {"charge": "250", "discount": "1000"},
            "1845",
            18,
            id="transport before it, a credit after it",
        ),
    ],
)
def test_stock_59_the_total_says_where_the_gst_stands_and_nobody_is_asked(total, boxes, gst, rate):
    assert read("10000", total, **boxes) == (Decimal(gst), rate)


def test_stock_59_a_discount_above_the_goods_has_no_gst_below_zero():
    assert read("1000", "0", discount="1180") == (180, 18)
    assert min(read("1000", "0", discount="1000")) >= 0


# What is left to explain (STOCK-24, STOCK-49).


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
    reading = AddedUp(Decimal(lines), ZERO, ZERO, Decimal(gst))

    assert reading.left_of(Decimal(total)) == Decimal(left)


def test_stock_24_what_a_person_typed_under_the_products_is_counted_in():
    reading = AddedUp(*money("10000", "250", "1000", "1665"))

    assert reading.explained == 10915
    assert reading.left_of(Decimal("13275")) == 2360


def test_stock_24_no_bill_comes_to_less_than_nothing():
    """10,620.70 is rounded by its shop to 10,621, and a credit of that much pays it whole. A car's
    parts of 2,360 on the same bill are then all that is left of its total."""
    reading = AddedUp(*money("9000.60", "0", "10621", "1620.10"))

    assert reading.explained == 0
    assert (reading.left_of(ZERO), reading.left_of(Decimal("2360"))) == (0, 2360)


@pytest.mark.parametrize(
    ("charge", "discount", "gst", "is_above"),
    [
        ("0", "11800", None, False),
        # The round-off of a bill that a credit pays whole.
        ("0", "11800.99", None, False),
        ("0", "11801", None, True),
        ("250", "12095", None, False),
        ("250", "12096", None, True),
        # With a GST that a person typed there is nothing to guess.
        ("0", "10001", "0", True),
        ("0", "12800", "2800", False),
    ],
)
def test_stock_24_a_discount_above_the_whole_bill_is_a_slip(charge, discount, gst, is_above):
    gst = None if gst is None else Decimal(gst)

    assert is_above_the_bill(*money("10000", charge, discount), gst) == is_above


@pytest.mark.parametrize(
    ("total", "has_gst", "boxes", "gst"),
    [
        pytest.param(None, True, {}, "1800", id="this shop's bills have it"),
        pytest.param(None, False, {}, "0", id="they do not"),
        pytest.param(None, None, {}, "1800", id="a shop's first bill counts with it"),
        # The total leaves something to explain, so it does not say the GST by itself.
        pytest.param("12050", True, {}, "1800", id="with transport"),
        pytest.param("12050", False, {}, "0", id="with transport and no GST"),
        pytest.param("12050", None, {}, "1800", id="a first bill that says more"),
        pytest.param("9500", None, {}, "0", id="a first bill that says less"),
        pytest.param("10100", None, {"charge": "250"}, "0", id="and less than its charge too"),
        pytest.param(None, True, {"discount": "1000"}, "1620", id="a discount and no total yet"),
        # 250 of transport is typed, and parts for a car of 2,360 are left.
        pytest.param("14455", True, {"charge": "250"}, "1845", id="the nearest way, for more"),
        pytest.param("11000", True, {"charge": "250"}, "1800", id="with transport, for less"),
        pytest.param("13160", True, {"discount": "1000"}, "1800", id="with a credit, for more"),
        pytest.param("9000", True, {"discount": "1000"}, "1620", id="the nearest way, for less"),
        pytest.param("9300", None, {"discount": "1000"}, "1620", id="a first bill above its rest"),
        # Without a GST that bill would come to less than nothing.
        pytest.param("0", False, {"discount": "10500"}, "1800", id="a discount above the goods"),
    ],
)
def test_stock_23_until_the_total_says_it_the_gst_is_the_likely_one(total, has_gst, boxes, gst):
    boxes = {box: Decimal(amount) for box, amount in boxes.items()}
    total = None if total is None else Decimal(total)

    reading = likely_reading(Decimal("10000"), total, has_gst, **boxes)

    assert reading.gst == Decimal(gst)


def test_stock_25_the_figures_a_purchase_keeps_owe_what_the_paper_says_less_a_cars_parts():
    reading = AddedUp(*money("10000", "250", "1000", "1665"), rate=USUAL_GST)

    figures = figures_from(reading, Decimal("13275"), Decimal("2360"))

    # 2,360 is owed in Spare shops, and the paper's own total stays with the purchase.
    assert figures == BillFigures(*money("10915", "1665", "250", "1000", "2360"))
    assert figures.bill_total == Decimal("13275")


def test_stock_49_the_round_off_is_worked_out_with_a_minus_when_it_takes_off():
    lines = Decimal("7627.10")

    assert BillFigures(*money("9000", "1372.88")).round_off(lines) == Decimal("0.02")
    assert BillFigures(Decimal("7627")).round_off(lines) == Decimal("-0.10")
    # Its charge and its discount are figures of the bill, and no part of it.
    both = BillFigures(*money("8245", "1238.20", "250", "870.50"))
    assert both.round_off(lines) == Decimal("0.20")


# What each line cost (STOCK-25, STOCK-33, STOCK-44).


def test_stock_44_each_line_takes_its_share_of_what_is_owed_by_its_amount():
    assert costs_of(money("7500", "2500"), Decimal("11800")) == money("8850", "2950")


def test_stock_25_the_paise_left_over_go_to_the_largest_line_and_a_free_one_takes_none():
    # A third of 310 is 103.33, so one paisa is left over.
    assert costs_of(money("100", "100", "0", "100"), Decimal("310")) == money(
        "103.34", "103.33", "0", "103.33"
    )
    # One too many, where each share rounds up: 320 over three lines is 106.67 each.
    assert costs_of(money("100", "100", "100"), Decimal("320")) == money(
        "106.66", "106.67", "106.67"
    )


def test_stock_33_what_a_bill_takes_off_makes_its_goods_cheaper():
    """With 1,180 taken off a bill of 11,800, its goods cost 10,620, whatever it was for."""
    amounts = money("6000", "4000")

    assert costs_of(amounts, Decimal("11800")) == money("7080", "4720")
    assert costs_of(amounts, Decimal("10620")) == money("6372", "4248")
    # A credit that takes all of the bill leaves goods that cost nothing.
    assert costs_of(amounts, ZERO) == money("0", "0")


def test_stock_44_the_costs_hold_the_round_off():
    assert sum(costs_of(money("5000.10", "2627"), Decimal("9000"))) == 9000


def test_stock_25_free_goods_alone_cost_nothing():
    assert costs_of(money("0", "0"), ZERO) == money("0", "0")


def test_stock_25_no_cost_goes_below_zero_even_where_every_line_is_a_paisa():
    costs = costs_of(money(*["0.01"] * 100), Decimal("0.51"))

    assert min(costs) >= 0
    assert sum(costs) == Decimal("0.51")


def test_stock_44_no_cost_is_above_what_is_owed_so_the_biggest_bill_fits_its_column():
    """Amounts of 9,00,00,00,000 with their GST came to more than a money column holds."""
    costs = costs_of(money("9000000000", "0.01"), BIGGEST_AMOUNT)

    assert max(costs) <= BIGGEST_AMOUNT
    assert sum(costs) == BIGGEST_AMOUNT


# The price for one beside an amount (STOCK-23).


@pytest.mark.parametrize(
    ("quantities", "amounts", "total", "prices"),
    [
        # Made-up bills of the kinds the real papers are: the paper's own price with GST comes out.
        pytest.param(["16"], ["11186.44"], "13200", ["825"], id="oil in a carton"),
        pytest.param(["10", "3"], ["8983.05", "661.02"], "11380", ["1060", "260"], id="two kinds"),
        pytest.param(["10"], ["10600"], "10600", ["1060"], id="amounts with GST already"),
        pytest.param(["10"], ["1200"], "1260", ["126"], id="another rate"),
        # Its share of the round-off too: 1,000 and 180 of GST, asked as 1,180.40.
        pytest.param(["1"], ["1000"], "1180.40", ["1180.40"], id="a round-off"),
        pytest.param(["3"], ["100"], "118", ["39.33"], id="rounded to the paisa"),
        pytest.param(["4", "1"], ["4000", "0"], "4720", ["1180", "0"], id="one is free"),
        # 1,180 is taken off for an offer: 1,062 a litre, where it was 1,180.
        pytest.param(["10"], ["10000"], "10620", ["1062"], id="with a credit taken off"),
    ],
)
def test_stock_23_the_price_for_one_is_the_lines_cost_over_how_many_came(
    quantities, amounts, total, prices
):
    found = prices_for_one(money(*quantities), money(*amounts), Decimal(total))

    assert found == money(*prices)


@pytest.mark.parametrize(
    ("price", "last", "news", "far"),
    [
        pytest.param("825", "825", False, False, id="the same"),
        pytest.param("0", "0", False, False, id="both so cheap that they round to 0"),
        pytest.param("759.86", "759.75", False, False, id="the paper rounds its rate"),
        pytest.param("841.49", "825", False, False, id="a little under 2% more"),
        pytest.param("841.50", "825", True, False, id="2% more"),
        pytest.param("808.50", "825", True, False, id="2% less"),
        pytest.param("1072.49", "825", True, False, id="a little under 30% more"),
        pytest.param("1072.50", "825", True, True, id="30% more"),
        pytest.param("577.50", "825", True, True, id="30% less"),
        pytest.param("82.50", "825", True, True, id="the price of one typed as the amount of 10"),
        pytest.param("3300", "825", True, True, id="4 cans typed for 16 litres"),
    ],
)
def test_stock_23_the_last_price_is_said_from_2_percent_and_asked_about_from_30(
    price, last, news, far
):
    assert is_news(*money(price, last)) is news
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


def tens(rng, low, high):
    """A round sum, as transport and a discount are."""
    return Decimal(rng.randint(low, high) * 10)


def under_the_products(rng):
    amounts = some(rng, rng.randint(1, 6))
    gst = gst_of(sum(amounts), USUAL_GST)
    return amounts, shop_rounds(rng, sum(amounts) + gst), {}, gst


def inside_or_none(rng):
    amounts = some(rng, rng.randint(1, 6))
    return amounts, shop_rounds(rng, sum(amounts)), {}, ZERO


def rounded_line_by_line(rng):
    amounts = some(rng, rng.randint(1, 6))
    gst = sum(rounded(amount * Decimal("0.18")) for amount in amounts)
    return amounts, rng.choice([whole, rounded])(sum(amounts) + gst), {}, gst


def with_a_free_product(rng):
    amounts = [*some(rng, rng.randint(1, 3)), ZERO]
    rng.shuffle(amounts)
    gst = gst_of(sum(amounts), USUAL_GST)
    return amounts, shop_rounds(rng, sum(amounts) + gst), {}, gst


def of_crores(rng):
    amounts = some(rng, rng.randint(1, 3), low=10**9, high=10**11)
    gst = gst_of(sum(amounts), USUAL_GST)
    return amounts, shop_rounds(rng, sum(amounts) + gst), {}, gst


def at_5_percent(rng):
    amounts = some(rng, rng.randint(1, 4))
    gst = gst_of(sum(amounts), LOW_GST)
    return amounts, shop_rounds(rng, sum(amounts) + gst), {}, gst


def with_transport(rng):
    """With its GST on the transport too, as the law has it, or not."""
    amounts, charge = some(rng, rng.randint(1, 4)), tens(rng, 5, 80)
    gst = gst_of(sum(amounts) + (charge if rng.random() < 0.7 else ZERO), USUAL_GST)
    total = shop_rounds(rng, sum(amounts) + charge + gst)
    return amounts, total, {"charge": charge}, gst


def with_a_discount(rng):
    """Taken off before the GST, as a bill's own discount is, or after it, as a credit note is."""
    amounts, discount = some(rng, rng.randint(1, 4), low=100_000), tens(rng, 5, 90)
    gst = gst_of(sum(amounts) - (discount if rng.random() < 0.5 else ZERO), USUAL_GST)
    total = shop_rounds(rng, sum(amounts) - discount + gst)
    return amounts, total, {"discount": discount}, gst


def with_both(rng):
    amounts = some(rng, rng.randint(1, 4), low=100_000)
    charge, discount = tens(rng, 5, 80), tens(rng, 5, 90)
    gst = gst_of(sum(amounts) + charge - discount, USUAL_GST)
    total = shop_rounds(rng, sum(amounts) + charge - discount + gst)
    return amounts, total, {"charge": charge, "discount": discount}, gst


def with_a_discount_and_no_gst(rng):
    amounts, discount = some(rng, rng.randint(1, 4), low=100_000), tens(rng, 5, 90)
    return amounts, shop_rounds(rng, sum(amounts) - discount), {"discount": discount}, ZERO


BILLS = [
    under_the_products,
    inside_or_none,
    rounded_line_by_line,
    with_a_free_product,
    of_crores,
    at_5_percent,
    with_transport,
    with_a_discount,
    with_both,
    with_a_discount_and_no_gst,
]


@pytest.mark.parametrize("bill", BILLS, ids=lambda bill: bill.__name__)
def test_stock_59_a_bill_typed_as_it_is_printed_adds_up_and_owes_the_papers_total(bill):
    rng = random.Random(11)  # noqa: S311 (made-up bills, not a secret)

    for _ in range(MADE_OF_EACH):
        amounts, total, boxes, gst = bill(rng)
        reading = read_total(sum(amounts), total, **boxes)

        assert reading is not None, (amounts, total, boxes)
        # The paper's own GST, but for the paise that shops round in their own ways.
        assert abs(reading.gst - gst) < 1, (amounts, total, boxes)
        figures = figures_from(reading, total)
        costs = costs_of(amounts, figures.total)
        assert abs(figures.round_off(sum(amounts))) < 1
        assert min(figures.gst, *costs) >= 0
        assert max(costs) <= sum(costs) == total
        free = [cost for cost, amount in zip(costs, amounts, strict=True) if amount == 0]
        assert not any(free)


def test_stock_24_parts_for_a_car_are_all_that_is_left_with_their_own_gst():
    """What is owed here and in Spare shops together is the paper's total."""
    rng = random.Random(11)  # noqa: S311 (made-up bills, not a secret)

    for _ in range(MADE_OF_EACH):
        amounts, part = some(rng, rng.randint(1, 3)), some(rng, 1)[0]
        gst = gst_of(sum(amounts) + part, USUAL_GST)
        total = shop_rounds(rng, sum(amounts) + part + gst)
        assert read_total(sum(amounts), total) is None

        left = likely_reading(sum(amounts), total, has_gst=True).left_of(total)

        named = part + gst_of(part, USUAL_GST)
        assert abs(left - named) < Decimal("1.53")
