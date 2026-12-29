"""What a product is sold for, what is left on each one, and the mark Cost went up: their rules and
their services (apps/inventory/selectors.py and services.py, docs/rules/stock.md). What a product
costs: test_costs.py. The pages: test_price_pages.py."""

import random
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db.models import F
from django.http import Http404
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.core.tests.postgresql import refused_by_postgresql
from apps.inventory.models import MovementKind, Product, StockMovement, Unit
from apps.inventory.selectors import (
    COST_WENT_UP,
    Prices,
    Step,
    cost_went_up,
    cost_went_up_of,
    costs_went_up,
    right_after,
    start_of,
    stock_history_of,
    stock_list_for,
)
from apps.inventory.services import (
    PriceMoved,
    ProductTurnedOff,
    add_product,
    change_product,
    keep_selling_price,
    turn_off,
)
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory, first_branch

D = Decimal
FIRST_DAY = datetime(2026, 12, 1, tzinfo=UTC)


def moment(day, hour=0):
    return FIRST_DAY + timedelta(days=day - 1, hours=hour)


# What is left on each one (STOCK-51).


@pytest.mark.parametrize(
    ("price", "cost", "left", "percent"),
    [
        pytest.param("1500", "1000", "500", 50, id="the rule's own"),
        # 41.9% of the cost, where a margin would say 29.5%.
        pytest.param("1500", "1057.142857142857", "442.86", 42, id="a cost with more paise"),
        pytest.param("1000", "1000", "0", 0, id="sold at its cost"),
        pytest.param("900", "1000", "-100", 10, id="sold below its cost"),
        pytest.param("4737", "759.75", "3977.25", 523, id="the can's MRP typed for a litre"),
        pytest.param("1500", "0", "1500", None, id="free goods: nothing is a percent of 0"),
        pytest.param("1500", "0.004", "1500", None, id="less than half a paisa"),
        pytest.param("1500", None, None, None, id="a cost that is not known"),
        pytest.param(None, "1000", None, None, id="no selling price"),
        pytest.param(None, None, None, None, id="neither"),
    ],
)
def test_stock_51_what_is_left_on_each_one_in_rupees_and_as_a_percent_of_the_cost(
    price, cost, left, percent
):
    prices = Prices(price and D(price), cost and D(cost))

    assert (prices.left, prices.percent) == (left and D(left), percent)
    assert prices.is_loss is (left is not None and D(left) < 0)


def test_stock_51_the_three_figures_always_add_up_as_they_are_shown():
    """Half a paisa in the cost goes up, so it goes down in what is left, never up in both."""
    prices = Prices(D("10"), D("2.005"))

    assert (prices.shown_cost, prices.left) == (D("2.01"), D("7.99"))


# Cost went up (STOCK-52).

#: When the selling price of the made-up product was typed: the 10th, at noon.
TYPED_AT = moment(10, 12)


def bought(came_on, price, *, typed=None, quantity="10", hour=0):
    """Goods that came on this day at this price per unit, typed that evening unless a day is
    given."""
    quantity = D(quantity)
    return Step(
        uuid.uuid7(),
        MovementKind.CAME_IN,
        quantity,
        moment(came_on, hour),
        moment(typed or came_on, 18),
        quantity * D(price),
    )


def mark_of(*steps, price="1500", typed_at=TYPED_AT):
    """What the mark says, as figures: what one cost then, and on the last two purchases."""
    product = Product(selling_price=price and D(price), selling_price_typed_at=typed_at)
    mark = cost_went_up(product, steps)
    return mark and (mark.before, *mark.last_two)


BEFORE = bought(5, 1000)


@pytest.mark.parametrize(
    ("steps", "marked"),
    [
        pytest.param(
            [BEFORE, bought(15, 1200), bought(25, 1210)], (1000, 1200, 1210), id="went up"
        ),
        pytest.param([BEFORE, bought(15, 1200)], None, id="one dearer purchase marks nothing"),
        pytest.param([BEFORE, bought(15, 1300), bought(25, 1000)], None, id="oil in a hurry"),
        pytest.param([BEFORE, bought(15, 1000), bought(25, 1300)], None, id="only the last one"),
        pytest.param([BEFORE, bought(15, 800), bought(25, 900)], None, id="cheaper never marks"),
        pytest.param([BEFORE, bought(15, 1020), bought(25, 1200)], None, id="2% itself is not"),
        pytest.param(
            [BEFORE, bought(15, "1020.01"), bought(25, 1200)],
            (1000, D("1020.01"), 1200),
            id="a paisa over 2%",
        ),
        # Each a little dearer than the one before: they are compared with the price of that day.
        pytest.param(
            [BEFORE, bought(15, 1015), bought(20, 1030), bought(25, 1046)],
            (1000, 1030, 1046),
            id="a slow rise",
        ),
        pytest.param(
            [BEFORE, bought(15, 1300), bought(20, 1200), bought(25, 1200)],
            (1000, 1200, 1200),
            id="the last two of more",
        ),
        pytest.param(
            [bought(2, 700), BEFORE, bought(15, 1200), bought(25, 1200)],
            (1000, 1200, 1200),
            id="the last purchase before it, not the first",
        ),
        pytest.param([BEFORE], None, id="nothing bought since"),
        pytest.param([], None, id="nothing bought at all"),
    ],
)
def test_stock_52_a_cost_went_up_when_the_last_two_purchases_cost_more(steps, marked):
    assert mark_of(*steps) == marked
    # Whatever order the movements come in.
    assert mark_of(*reversed(steps)) == marked


def test_stock_52_before_and_after_go_by_when_a_purchase_was_typed():
    """A bill of the 8th that is typed on the 14th is news to the person who typed the price on the
    10th, though its goods came before."""
    late = bought(8, 1200, typed=14)

    assert mark_of(BEFORE, late, bought(15, 1200)) == (1000, 1200, 1200)
    assert mark_of(BEFORE, bought(8, 1200), bought(15, 1200), bought(25, 1200)) is None
    # Goods of the very day, typed that evening, after the price.
    assert mark_of(BEFORE, bought(10, 1200), bought(15, 1200)) == (1000, 1200, 1200)


def test_stock_52_which_purchase_is_the_last_goes_by_the_day_its_goods_came():
    """Two old bills typed late are older than the last one the person knew."""
    known = bought(9, 1000)

    assert mark_of(bought(3, 1200, typed=14), bought(4, 1200, typed=16), known) is None


def test_stock_52_with_no_purchase_before_it_the_first_after_it_is_what_they_are_compared_with():
    first, second, third = bought(12, 1000), bought(15, 1200), bought(25, 1200)

    assert mark_of(first, second) is None
    assert mark_of(first, second, third) == (1000, 1200, 1200)
    # The first one still, however many came since.
    assert mark_of(first, second, third, bought(28, 1210)) == (1000, 1200, 1210)


@pytest.mark.parametrize(
    ("first", "was_known"),
    [
        pytest.param(BEFORE, True, id="typed before the selling price"),
        pytest.param(bought(12, 1000), False, id="the first one after it"),
        pytest.param(bought(5, 1000, typed=12), False, id="an older one, typed after it"),
    ],
)
def test_stock_52_the_mark_knows_whether_its_old_price_was_there_to_read(first, was_known):
    """What nobody had typed yet is never said to be the cost as the selling price was typed."""
    product = Product(selling_price=D(1500), selling_price_typed_at=TYPED_AT)

    mark = cost_went_up(product, [first, bought(15, 1200), bought(25, 1200)])

    assert (mark.before, mark.was_known) == (1000, was_known)


def test_stock_52_typing_the_selling_price_again_takes_the_mark_away():
    steps = [BEFORE, bought(15, 1200), bought(25, 1200)]

    assert mark_of(*steps, typed_at=moment(26)) is None
    # Until it rises again, over the new price of that day.
    again = [*steps, bought(27, 1300), bought(28, 1300)]
    assert mark_of(*again, typed_at=moment(26)) == (1200, 1300, 1300)


def test_stock_52_what_was_bought_on_one_day_is_one_purchase():
    """One bill with two can sizes, or two bills of one day, is one purchase at their joint price:
    here 15 litres for 18,000."""
    cans = [bought(15, 1100, quantity="5"), bought(15, 1250)]

    assert mark_of(BEFORE, *cans) is None
    assert mark_of(BEFORE, *cans, bought(25, 1300)) == (1000, 1200, 1300)


def test_stock_52_a_count_between_two_bills_of_one_day_never_makes_them_two_purchases():
    """One stands at the start of its day, and one right after the count of that noon (STOCK-11).
    The day is India's: that start is still the 14th in London."""
    start = start_of(date(2026, 12, 15))
    early = bought(15, 1200)._replace(happened_at=start)
    late = bought(15, 1200)._replace(happened_at=right_after(start + timedelta(hours=12)))

    assert mark_of(BEFORE, early, late) is None
    assert mark_of(BEFORE, early, late, bought(16, 1300)) == (1000, 1200, 1300)


def test_stock_52_of_one_day_what_was_typed_before_the_price_and_after_it_are_two():
    """One bill of the 8th was there as the price was typed on the 10th, and another of that day
    came in on the 14th. So the person knew the first one's price, and not the other's."""
    known, late = bought(8, 1200), bought(8, 1200, typed=14)

    assert mark_of(BEFORE, known, late, bought(25, 1200)) is None

    cheap, dear = bought(8, 1000), bought(8, 1400, typed=14)
    assert mark_of(cheap, dear) is None
    assert mark_of(cheap, dear, bought(25, 1410)) == (1000, 1400, 1410)


def test_stock_52_free_goods_are_no_price():
    """Neither alone, as the purchase to compare with, nor beside the same goods with a price."""
    free = bought(7, 0)

    assert mark_of(BEFORE, free, bought(15, 1200), bought(25, 1200)) == (1000, 1200, 1200)
    assert mark_of(free, bought(15, 1200), bought(25, 1200)) is None
    assert mark_of(BEFORE, bought(5, 0), bought(15, 1015), bought(25, 1015)) is None


def test_stock_52_a_product_with_no_selling_price_is_never_marked():
    steps = [BEFORE, bought(15, 1200), bought(25, 1200)]

    assert mark_of(*steps, price=None, typed_at=None) is None


def test_stock_52_uses_and_counts_have_no_part_in_it():
    used = Step(uuid.uuid7(), MovementKind.USED, D(5), moment(16), moment(16), None)
    counted = Step(uuid.uuid7(), MovementKind.COUNTED, D(0), moment(26), moment(26), None)

    steps = [BEFORE, bought(15, 1200), used, bought(25, 1200), counted]
    assert mark_of(*steps) == (1000, 1200, 1200)


def test_stock_52_the_words_have_one_figure_for_two_that_look_the_same():
    product = Product(selling_price=D(1500), selling_price_typed_at=TYPED_AT)

    def shown(second, third):
        mark = cost_went_up(product, [BEFORE, bought(15, second), bought(25, third)])
        return mark.shown_last_two, mark.now, mark.seen

    assert shown("1200", "1200.001") == ([1200], 1200, "1500.00 1000.00 1200.00 1200.00")
    assert shown("1180", "1200") == ([1180, 1200], 1200, "1500.00 1000.00 1180.00 1200.00")


@pytest.mark.parametrize(
    ("before", "now", "percent"),
    [
        pytest.param("1120", "1200", 7, id="the rule's own: 80 is 7% of 1,120"),
        pytest.param("960", "1000", 4, id="another"),
        pytest.param("200", "209", 5, id="half goes up: 4.5"),
        pytest.param("1000", "2500", 150, id="more than twice"),
        # The two are shown as 0.01 and 0.02, so that is what the percent agrees with.
        pytest.param("0.014", "0.015", 100, id="from the figures as they are shown"),
        pytest.param("0.004", "3", None, id="an old one that shows as 0: no percent of nothing"),
    ],
)
def test_stock_53_how_much_more_is_a_percent_of_the_old_figure_as_shown(before, now, percent):
    product = Product(selling_price=D(1500), selling_price_typed_at=TYPED_AT)
    steps = [
        Step(uuid.uuid7(), MovementKind.CAME_IN, D(1), moment(day), moment(day, 18), D(price))
        for day, price in ((5, before), (15, now), (25, now))
    ]

    assert cost_went_up(product, steps).percent == percent


# On the shelf of one branch, for the Stock list and a product's page.


@pytest.fixture
def workshop(db):
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return first_branch(StockMovement(workshop=workshop))


@pytest.fixture
def by(db):
    return UserFactory()


def days_ago(days):
    return timezone.now() - timedelta(days=days)


def a_product(workshop, name="5W-30 Castrol Edge", *, then=1000, now=None, **more):
    """A product bought at `then` before its selling price was typed, 30 days ago, and twice since
    at `now`."""
    values = {"selling_price": D(1500), "selling_price_typed_at": days_ago(30)} | more
    product = ProductFactory(workshop=workshop, name=name, **values)
    came_in(product, 40, then)
    if now is not None:
        came_in(product, 20, now)
        came_in(product, 10, now)
    return product


def came_in(product, ago, price, quantity="10", **more):
    return StockMovementFactory(
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        cost=D(quantity) * price,
        happened_at=days_ago(ago),
        **more,
    )


def test_stock_52_the_list_and_the_page_say_the_same_for_any_history(workshop, branch, by):
    """One rule, read in two ways: many products in one query, and one from its own movements. 80
    made-up products, from a fixed seed."""
    dice = random.Random(52)  # noqa: S311, made-up rows from a fixed seed, never a secret
    category = CategoryFactory(workshop=workshop)
    made = []
    for number in range(80):
        priced = {
            "selling_price": 1500,
            "selling_price_typed_by": by,
            "selling_price_typed_at": days_ago(dice.randrange(1, 60)),
        }
        product = ProductFactory(
            workshop=workshop,
            category=category,
            name=f"Made up {number}",
            **(priced if number % 8 else {}),
        )
        made.append(product)
        bought = []
        for _ in range(dice.randrange(9)):
            ago, quantity = dice.randrange(60), dice.randrange(1, 30)
            # Dearer and dearer on the whole, with free goods now and then.
            price = dice.choice([0, *[1000 + (60 - ago) * dice.randrange(12)] * 9])
            bought.append(
                StockMovement(
                    workshop=workshop,
                    branch=branch,
                    product=product,
                    kind=MovementKind.CAME_IN,
                    quantity=quantity,
                    cost=quantity * price,
                    happened_at=days_ago(ago),
                    typed_at=days_ago(dice.randrange(ago + 1)),
                    typed_by=by,
                )
            )
        StockMovement.objects.bulk_create(bought)

    listed = costs_went_up(workshop, branch, made)

    on_its_page = {
        product.pk: mark
        for product in made
        if (mark := stock_history_of(workshop, branch, by, product).shelf.went_up)
    }
    assert listed == on_its_page
    assert 5 < len(listed) < 60


def test_stock_52_the_list_reads_every_product_in_one_query(
    workshop, branch, django_assert_num_queries
):
    dearer, stayed = a_product(workshop, now=1200), a_product(workshop, "0W-20 Mobil 1", now=1010)

    with django_assert_num_queries(1):
        marks = costs_went_up(workshop, branch, [dearer, stayed])

    assert [(key, mark.now) for key, mark in marks.items()] == [(dearer.pk, 1200)]
    assert cost_went_up_of(workshop, branch, stayed) is None


def test_stock_52_another_branchs_purchases_mark_nothing_here(workshop, branch):
    oil = a_product(workshop)
    there = BranchFactory(workshop=workshop)
    for ago in (20, 10):
        came_in(oil, ago, 1200, branch=there)
    came_in(oil, 40, 1000, branch=there)

    assert cost_went_up_of(workshop, branch, oil) is None
    assert cost_went_up_of(workshop, there, oil).now == 1200


def test_stock_53_cost_went_up_is_a_chip_with_the_biggest_rise_first(workshop, branch):
    """It is there only while a product is in it, as Below zero is, and only for a role that sees
    prices."""
    a_product(workshop, "A little", now=1100)
    a_product(workshop, "A lot", now=2000)
    a_product(workshop, "Stayed", now=1000)

    listed = stock_list_for(workshop, branch, show=COST_WENT_UP, with_prices=True)

    assert [row.product.name for row in listed.rows] == ["A lot", "A little"]
    assert [(chip.name, chip.count, chip.query, chip.waits) for chip in listed.chips] == [
        ("All", 3, "", False),
        ("Low stock", 0, "?show=low", False),
        ("Cost went up", 2, "?show=cost-went-up", True),
    ]
    assert [chip.name for chip in listed.chips if chip.lit] == ["Cost went up"]
    # On the whole list each says so too.
    everything = stock_list_for(workshop, branch, with_prices=True)
    marked = [row.product.name for shelf in everything.shelves for row in shelf.rows if row.went_up]
    assert sorted(marked) == ["A little", "A lot"]


def test_stock_53_a_role_that_sees_no_price_gets_no_chip_and_no_mark(workshop, branch):
    a_product(workshop, now=1200)

    listed = stock_list_for(workshop, branch, show=COST_WENT_UP)

    assert [chip.name for chip in listed.chips] == ["All", "Low stock"]
    assert listed.show == ""
    assert [row.went_up for shelf in listed.shelves for row in shelf.rows] == [None]


def test_stock_5_a_turned_off_product_is_in_no_chip_and_has_no_mark(workshop, branch, by):
    oil = a_product(workshop, now=1200)
    StockMovementFactory(workshop=workshop, product=oil, used=True, quantity=D(30))
    turn_off(workshop, oil.pk)
    oil.refresh_from_db()

    listed = stock_list_for(workshop, branch, with_prices=True)

    assert "Cost went up" not in [chip.name for chip in listed.chips]
    assert stock_history_of(workshop, branch, by, oil).shelf.went_up is None


# Typing the selling price (STOCK-50, STOCK-54).


def typed_price(product):
    product.refresh_from_db()
    return product.selling_price, product.selling_price_typed_by, product.selling_price_typed_at


def add(workshop, by, **values):
    right = {
        "category": "Engine oil",
        "name": "5W-30 Castrol Edge",
        "unit": Unit.LITRE,
        "usually_kept": D("20"),
    }
    return add_product(workshop, uuid.uuid7(), by, **(right | values))


def test_stock_50_a_new_product_keeps_who_typed_its_price_and_when(workshop, by):
    before = timezone.now()

    oil = add(workshop, by, selling_price=D("1184.25"))

    price, who, when = typed_price(oil)
    assert (price, who) == (D("1184.25"), by)
    assert before <= when <= timezone.now()


def test_stock_50_a_selling_price_may_stay_empty(workshop, by):
    assert typed_price(add(workshop, by)) == (None, None, None)


def test_stock_50_only_a_changed_price_says_who_changed_it(workshop, by):
    oil = add(workshop, UserFactory(), selling_price=D("1500"))
    first = typed_price(oil)

    change_product(workshop, oil.pk, by, changes={"name": "5W-30 Castrol"})
    assert typed_price(oil) == first

    change_product(workshop, oil.pk, by, changes={"selling_price": D("1600")})
    price, who, when = typed_price(oil)
    assert (price, who) == (1600, by)
    assert when > first[2]

    change_product(workshop, oil.pk, by, changes={"selling_price": None})
    assert typed_price(oil) == (None, None, None)


def test_stock_50_a_price_of_0_is_refused_in_words(workshop, by):
    with pytest.raises(ValidationError) as refused:
        add(workshop, by, selling_price=D(0))

    assert refused.value.message_dict["selling_price"][0].startswith("Type an amount above zero")
    assert not Product.objects.for_workshop(workshop).exists()


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        # As an expression, because the column itself refuses a plain 0 first.
        pytest.param({"selling_price": F("selling_price") * 0}, "price_above_zero", id="0"),
        pytest.param({"selling_price": None}, "price_whole", id="who and when with no price"),
        pytest.param({"selling_price_typed_by": None}, "price_whole", id="nobody typed it"),
        pytest.param({"selling_price_typed_at": None}, "price_whole", id="at no moment"),
    ],
)
def test_stock_50_postgresql_holds_a_price_with_who_and_when(workshop, values, constraint):
    oil = ProductFactory(workshop=workshop, selling_price=1500)

    refused_by_postgresql(
        lambda: Product.objects.filter(pk=oil.pk).update(**values), f"selling_{constraint}"
    )


# Keep (STOCK-52).


def test_stock_52_keep_types_the_same_price_again_and_the_mark_goes(workshop, branch, by):
    oil = a_product(workshop, now=1200)
    mark = cost_went_up_of(workshop, branch, oil)

    kept = keep_selling_price(workshop, branch, oil.pk, by, seen=mark.seen)

    price, who, when = typed_price(oil)
    assert (kept, price, who) == (oil, 1500, by)
    assert timezone.now() - when < timedelta(minutes=1)
    assert cost_went_up_of(workshop, branch, oil) is None
    # A double tap has nothing left to do, and says who kept it first.
    keep_selling_price(workshop, branch, oil.pk, UserFactory(), seen=mark.seen)
    assert typed_price(oil) == (price, who, when)


@pytest.mark.parametrize("meanwhile", ["one more purchase", "another selling price", "junk"])
def test_stock_52_keep_is_about_the_figures_the_person_saw(workshop, branch, by, meanwhile):
    oil = a_product(workshop, now=1200)
    seen = cost_went_up_of(workshop, branch, oil).seen
    if meanwhile == "one more purchase":
        came_in(oil, 5, 1400)
    elif meanwhile == "another selling price":
        Product.objects.filter(pk=oil.pk).update(selling_price=1400)
    else:
        seen = "1500"
    first = typed_price(oil)

    with pytest.raises(PriceMoved):
        keep_selling_price(workshop, branch, oil.pk, by, seen=seen)

    assert typed_price(oil) == first


def test_stock_5_a_turned_off_products_price_is_not_kept(workshop, branch, by):
    oil = ProductFactory(workshop=workshop, selling_price=1500, is_active=False)

    with pytest.raises(ProductTurnedOff):
        keep_selling_price(workshop, branch, oil.pk, by, seen="")


def test_a_price_of_another_workshop_is_never_kept(workshop, branch, by):
    with pytest.raises(Http404):
        keep_selling_price(workshop, branch, ProductFactory().pk, by, seen="")
