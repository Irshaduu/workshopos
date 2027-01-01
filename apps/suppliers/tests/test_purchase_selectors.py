"""What the pages of a stock shop read (apps/suppliers/selectors.py, docs/rules/stock.md): the
products New purchase starts from, the last bill that had each and what a row says of it, the
purchase history with its paid marks, and what a page remembers of a purchase it opened."""

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.days import short_day
from apps.core.periods import Period, chosen_period
from apps.inventory.models import Product, Unit
from apps.inventory.selectors import cost_went_up_of, costs_per_unit
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers import selectors
from apps.suppliers.models import Purchase
from apps.suppliers.selectors import (
    HISTORY_PAGE_SIZE,
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    LastBill,
    LinePrice,
    PaidMark,
    asked_with_purchase,
    brought_nothing_lately,
    has_usual_products,
    last_bills,
    money_of,
    money_up_to,
    products_bought,
    purchase_stamp,
    purchases_behind,
    purchases_of,
    usual_products,
)
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    PurchaseLineFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    ago,
    branch_of,
    change_answered,
    counted,
    save,
    save_answered,
    saved_lines,
)
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

D = Decimal


def asked_for(period, first=None, last=None):
    """The history as its page's address asks for it."""
    days = {"first": first, "last": last}
    offered = {"offered": SHOP_PERIODS, "first_period": SHOP_FIRST_PERIOD}
    return HistoryAsk(chosen_period(period, timezone.localdate(), **offered, **days))


ALL_TIME = asked_for(Period.ALL_TIME)


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def workshop(member):
    return member.workshop


@pytest.fixture
def branch(workshop):
    return branch_of(workshop)


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, stock=True, name="Malabar Lubes")


@pytest.fixture
def products(workshop):
    return [ProductFactory(workshop=workshop, name=name) for name in ("Bosch", "Castrol", "Mann")]


def bought(member, shop, *products, days=1, amount="1000", quantity="1"):
    lines = [a_line(product, quantity, amount) for product in products]
    return save(member, shop, a_bill(*lines, bill_date=ago(days)))


def history_of(shop, asked=ALL_TIME):
    """A shop's purchase history, as its page reads it."""
    branch = branch_of(shop.workshop)
    covered = money_of(shop.workshop, branch, shop).covered
    return purchases_of(shop.workshop, branch, shop, asked, covered)


# What New purchase lists by itself (STOCK-22).


def test_stock_22_the_products_bought_most_often_come_first_then_the_last_bought_then_by_name(
    member, workshop, branch, shop, products
):
    bosch, castrol, mann = products
    oil = ProductFactory(workshop=workshop, name="Aral")
    bought(member, shop, mann, days=40, amount="900")
    bought(member, shop, mann, days=30, amount="901")
    # By each bill's date, whichever was typed first.
    bought(member, shop, oil, days=9)
    bought(member, shop, castrol, bosch, days=20)

    assert usual_products(workshop, branch, shop) == [mann, oil, bosch, castrol]


def test_stock_22_only_what_this_shop_brought_in_the_last_12_months_is_listed(
    member, workshop, branch, shop, products
):
    last_year, this_year, elsewhere = products
    bought(member, shop, last_year, days=366, amount="900")
    assert not has_usual_products(workshop, branch, shop)
    assert brought_nothing_lately(workshop, branch, shop)

    bought(member, shop, this_year, days=365, amount="901")
    bought(member, ShopFactory(workshop=workshop, stock=True), elsewhere)

    assert usual_products(workshop, branch, shop) == [this_year]
    assert has_usual_products(workshop, branch, shop)
    assert not brought_nothing_lately(workshop, branch, shop)


def test_stock_5_a_turned_off_product_is_in_no_new_purchase(
    member, workshop, branch, shop, products
):
    bought(member, shop, *products)
    products[1].is_active = False
    products[1].save()

    assert usual_products(workshop, branch, shop) == [products[0], products[2]]

    # All of them off: none is listed, and still something was bought here.
    Product.objects.for_workshop(workshop).update(is_active=False)
    assert not has_usual_products(workshop, branch, shop)
    assert not brought_nothing_lately(workshop, branch, shop)


def test_stock_27_what_new_purchase_starts_from_goes_by_each_bills_date(
    member, workshop, branch, shop, products
):
    """The goods of an old bill may stand on another day, right after a count. Then its bill is old
    all the same: it is not the last one, nor bought lately."""
    oil, filters, _mann = products
    for product in (oil, filters):
        counted(product, "20", days_ago=1)
    old = {"came": "after"}
    bill = a_bill(a_line(filters, "2", "1000"), bill_date=ago(400))
    save_answered(member, shop, bill, **old)
    assert not has_usual_products(workshop, branch, shop)

    save_answered(member, shop, a_bill(a_line(oil, "5", "5000"), bill_date=ago(5)), **old)
    save_answered(member, shop, a_bill(a_line(filters, "2", "1200"), bill_date=ago(4)), **old)
    save_answered(member, shop, a_bill(a_line(oil, "4", "4400"), bill_date=ago(40)), **old)

    last = last_bills(workshop, branch, [oil.pk, filters.pk])
    assert [last[one.pk].amount for one in (oil, filters)] == [D("5000"), D("1200")]
    # Oil came on two bills of these 12 months, and the filters on one.
    assert usual_products(workshop, branch, shop) == [oil, filters]


def test_stock_22_a_very_long_list_stops_at_its_most(
    member, workshop, branch, shop, products, monkeypatch
):
    monkeypatch.setattr(selectors, "USUAL_PRODUCTS_MOST", 2)
    bought(member, shop, *products)

    assert len(usual_products(workshop, branch, shop)) == 2


# The last bill that had a product (STOCK-23, STOCK-63).


def test_stock_23_the_last_price_is_that_of_the_last_bill_from_any_shop(
    member, workshop, branch, shop, products
):
    oil = products[0]
    other = ShopFactory(workshop=workshop, stock=True)
    save(member, shop, a_bill(a_line(oil, "5", "5000"), total="5900", bill_date=ago(9)))
    # Typed after it, from a bill of long before: not the last bill.
    save(member, other, a_bill(a_line(oil, "3", "2700"), total="3186", bill_date=ago(40)))
    assert last_bills(workshop, branch, [oil.pk])[oil.pk].price_for_one == D("1180.00")

    save(member, other, a_bill(a_line(oil, "3", "3100"), total="3658", bill_date=ago(2)))
    last = last_bills(workshop, branch, [oil.pk])[oil.pk]
    # With its share of the GST: the figure the product's own page says was paid (STOCK-13).
    assert (last.quantity, last.amount, last.cost) == (3, 3100, 3658)
    assert last.price_for_one == D("1219.33")

    # Of one day, the last one typed.
    save(member, shop, a_bill(a_line(oil, "4", "4400"), total="5192", bill_date=ago(2)))
    assert last_bills(workshop, branch, [oil.pk])[oil.pk].quantity == 4


def test_stock_63_a_shops_own_last_bill_is_the_one_its_amount_is_offered_from(
    member, workshop, branch, shop, products
):
    oil, filters, _mann = products
    other = ShopFactory(workshop=workshop, stock=True)
    save(member, shop, a_bill(a_line(oil, "32", "20603.39"), total="24312", bill_date=ago(9)))
    save(member, other, a_bill(a_line(oil, "3", "3100"), a_line(filters), bill_date=ago(2)))

    here = last_bills(workshop, branch, [oil.pk, filters.pk], shop=shop)

    # What the other shop brought says nothing of this one's bills.
    assert here == {oil.pk: LastBill(D("32"), D("20603.39"), D("24312"))}
    assert here[oil.pk].amount_for(D("32")) == D("20603.39")
    # Half up to the paisa: 10,301.695.
    assert here[oil.pk].amount_for(D("16")) == D("10301.70")


def test_stock_23_one_product_on_two_lines_of_a_bill_counts_together(
    member, workshop, branch, shop, products
):
    """A bill lists one oil in two can sizes, and some of it free. What else is on it is no part
    of that."""
    oil, filters, _mann = products
    lines = a_line(oil, "16", "10301.69"), a_line(oil, "8", "5150.85"), a_line(oil, "1", "0")
    bill = a_bill(*lines, a_line(filters, "2", "1000"), total="19414", bill_date=ago(3))
    save(member, shop, bill)

    found = last_bills(workshop, branch, [oil.pk, filters.pk], shop=shop)

    last = found[oil.pk]
    assert (last.quantity, last.amount, last.cost) == (24, D("15452.54"), 18234)
    assert found[filters.pk] == LastBill(2, 1000, 1180)
    assert last.price_for_one == D("759.75")
    assert last.amount_for(D("24")) == D("15452.54")


def test_stock_23_a_last_bill_that_a_credit_paid_whole_is_passed_over(
    member, workshop, branch, shop, products
):
    """Its goods cost nothing, and the next right bill would look far from that."""
    oil, *_others = products
    save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(9)))
    save(member, shop, a_bill(a_line(oil), total="0", discount="11800", bill_date=ago(2)))

    assert last_bills(workshop, branch, [oil.pk])[oil.pk].price_for_one == D("1180.00")


def test_stock_23_free_goods_are_no_price(member, workshop, branch, shop, products):
    oil = products[0]
    bought(member, shop, oil, days=9, amount="900")
    bought(member, shop, oil, days=2, amount="0")

    assert last_bills(workshop, branch, [oil.pk]) == {oil.pk: LastBill(1, 900, 900)}
    assert last_bills(workshop, branch, [oil.pk], shop=shop) == {oil.pk: LastBill(1, 900, 900)}


def test_stock_23_a_purchase_that_is_changed_is_never_its_own_last_bill(
    member, workshop, branch, shop, products
):
    oil = products[0]
    bought(member, shop, oil, days=9, amount="900")
    newest = bought(member, shop, oil, days=2, amount="950")

    assert last_bills(workshop, branch, [oil.pk], but=newest) == {oil.pk: LastBill(1, 900, 900)}


def test_stock_23_a_bill_of_another_branch_is_not_read(workshop, branch, products):
    there = BranchFactory(workshop=workshop)
    PurchaseLineFactory(workshop=workshop, branch=there, movement__product=products[0])

    assert last_bills(workshop, branch, [products[0].pk]) == {}


# What a row says beside its two boxes (STOCK-23, STOCK-63).

#: 10 for 8,474.58 before GST, and 10,000 with it.
AT_1000 = LastBill(D("10"), D("8474.58"), D("10000"))
AT_900 = LastBill(D("10"), D("7627.12"), D("9000"))


def said(price=None, quantity="4", unit=Unit.LITRE, **more):
    """What a row of a product in this unit says, with this price for one, None for none."""
    price = None if price is None else D(price)
    quantity = None if quantity is None else D(quantity)
    return LinePrice(ProductFactory.build(unit=unit), quantity, price, **more)


@pytest.mark.parametrize(
    ("price", "last", "shown_last", "is_far", "more"),
    [
        pytest.param("1000", AT_1000, None, False, {}, id="the same: only its own price"),
        pytest.param("1019.99", AT_1000, None, False, {}, id="under 2% away"),
        pytest.param("1020", AT_1000, 1000, False, {}, id="from 2% both are said"),
        pytest.param("700", AT_1000, 1000, True, {}, id="from 30% it asks"),
        # Free goods are no slip, and neither is the first bill of a product.
        pytest.param("0", AT_1000, None, False, {"is_free": True}, id="free goods"),
        pytest.param("700", None, None, False, {}, id="nothing to compare with"),
        # 10,000 litres for 10: the two figures typed in each other's box.
        pytest.param("0.00", AT_1000, 1000, True, {}, id="a price that rounds to 0"),
        # Nothing worked out yet: the last price is there to be read beside the paper.
        pytest.param(None, AT_1000, 1000, False, {}, id="not both boxes typed"),
    ],
)
def test_stock_23_a_row_says_the_last_price_only_where_it_tells_something(
    price, last, shown_last, is_far, more
):
    row = said(price, last=last, **more)

    assert (row.shown_last, row.is_far) == (shown_last, is_far)


@pytest.mark.parametrize(
    ("price", "asks", "more"),
    [
        ("5300", True, {}),
        ("5300", False, {"unit": Unit.PIECE}),
        ("5300", False, {"unit": Unit.KILOGRAM}),
        ("5300", False, {"last": AT_1000}),
        ("0", False, {"is_free": True}),
        # So cheap that it rounds to 0: the number typed is the slip.
        ("0.00", True, {}),
        (None, False, {}),
    ],
)
def test_stock_23_the_first_bill_of_a_product_in_litres_asks_about_the_cans(price, asks, more):
    assert said(price, **more).asks_about_cans is asks


def test_stock_63_an_empty_amount_is_offered_what_this_shops_last_bill_makes():
    """The line under it speaks of the same bill, though another shop's came later."""
    row = said(quantity="4", last=AT_900, here=AT_1000, amount_is_empty=True)

    assert (row.offer, row.shown_last) == (D("3389.83"), 1000)


@pytest.mark.parametrize(
    "more",
    [
        pytest.param({"quantity": None}, id="no quantity yet, or one nobody can read"),
        pytest.param({"here": None}, id="this shop never brought it"),
        pytest.param({"amount_is_empty": False}, id="something is typed, even a word"),
    ],
)
def test_stock_63_nothing_is_offered_where_there_is_nothing_to_offer(more):
    row = said(**{"last": AT_900, "here": AT_1000, "amount_is_empty": True} | more)

    assert (row.offer, row.shown_last) == (None, 900)


# A stock shop's figures and its history (STOCK-15, STOCK-17, STOCK-60).


def test_stock_44_and_52_the_gst_counts_the_same_wherever_a_bill_has_it(
    member, workshop, branch, shop
):
    """One shop prints its amounts with the GST, and another adds it at the bottom: 10 litres for
    11,800 either way. So what one costs is the same, and none went up, until one really does."""
    oil = ProductFactory(workshop=workshop)

    def buy(days, amount, total):
        bill = a_bill(
            a_line(oil, "10", amount), total=total, bill_date=ago(days), number=f"B-{days}"
        )
        save(member, shop, bill)

    buy(30, "11800", "11800")
    Product.objects.filter(pk=oil.pk).update(
        selling_price=1500,
        selling_price_typed_by=member.user,
        selling_price_typed_at=timezone.now(),
    )
    oil.refresh_from_db()
    buy(20, "10000", "11800")
    buy(10, "10000", "11800")

    assert costs_per_unit(workshop, branch, [oil.pk]) == {oil.pk: 1180}
    assert cost_went_up_of(workshop, branch, oil) is None

    buy(5, "11000", "12980")
    buy(2, "11000", "12980")
    mark = cost_went_up_of(workshop, branch, oil)
    assert (mark.shown_before, mark.shown_last_two) == (1180, [1298])


def test_stock_15_each_shop_counts_its_products_once_whatever_is_turned_off_since(
    member, workshop, branch, shop, products
):
    other = ShopFactory(workshop=workshop, stock=True)
    bought(member, shop, products[0], products[1], days=9)
    bought(member, shop, products[0], days=2)
    bought(member, other, products[2])
    products[0].is_active = False
    products[0].save()

    assert products_bought(workshop, branch) == {shop.pk: 2, other.pk: 1}
    assert products_bought(workshop, branch, purchase__shop=shop) == {shop.pk: 2}


def test_stock_60_what_was_to_pay_at_the_end_of_a_day_has_that_day_in_it(
    member, workshop, branch, shop, products
):
    bought(member, shop, products[0], days=9, amount="900")
    bought(member, shop, products[0], days=3, amount="400")

    owed = [money_up_to(workshop, branch, shop, ago(days)).to_pay for days in (10, 9, 4, 3, 0)]

    assert owed == [0, 900, 900, 1300, 1300]
    assert money_up_to(workshop, branch, shop, ago(0)) == money_of(workshop, branch, shop)


def test_stock_17_the_history_is_by_the_bills_date_the_newest_first(member, shop, products):
    late = bought(member, shop, products[0], days=2)
    early = bought(member, shop, products[1], products[0], days=9)
    same_day = bought(member, shop, products[2], days=2, amount="7")

    history = history_of(shop)

    assert [row.purchase for row in history.rows] == [same_day, late, early]
    assert (history.count, history.rows[2].products) == (3, 2)
    assert [line.product for line in history.rows[2].lines] == [products[1], products[0]]


def test_shop_45_the_history_holds_only_the_purchases_of_its_period(member, shop, products):
    inside = bought(member, shop, products[0], days=1)
    bought(member, shop, products[0], days=800)

    history = history_of(shop, asked_for(Period.CUSTOM, ago(5), ago(0)))

    assert [row.purchase for row in history.rows] == [inside]


def test_stock_17_a_page_comes_back_to_the_page_of_the_history_that_holds_the_purchase(
    workshop, branch, shop
):
    older = PurchaseFactory(workshop=workshop, shop=shop, bill_date=ago(9))
    newer = PurchaseFactory.create_batch(HISTORY_PAGE_SIZE, workshop=workshop, shop=shop)

    assert asked_with_purchase(workshop, branch, shop, ALL_TIME, older).page == 2
    assert asked_with_purchase(workshop, branch, shop, ALL_TIME, newer[0]).page == 1
    assert len(history_of(shop).rows) == HISTORY_PAGE_SIZE


# The paid marks of its purchases (STOCK-62, SHOP-63 to SHOP-65).


def a_total(shop, total, days=0, **values):
    """A purchase of this total, whose bill is so many days old."""
    values |= {"total": D(total), "gst": D("0"), "bill_date": ago(days)}
    return PurchaseFactory(workshop=shop.workshop, shop=shop, **values)


def paid(shop, amount, **values):
    return ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=D(amount), **values)


def marks(shop, asked=ALL_TIME):
    """Each purchase's mark as its page reads it, the newest first: its total, its mark, and what is
    left of one paid in part."""
    return [(row.purchase.total, row.mark, row.left) for row in history_of(shop, asked).rows]


def test_shop_63_payments_and_discounts_cover_the_oldest_purchases_first(shop):
    a_total(shop, "0", days=20)
    a_total(shop, "61832", days=15)
    a_total(shop, "26196", days=9)
    a_total(shop, "8000", days=4)
    a_total(shop, "34008", days=1)
    paid(shop, "62000")
    ShopDiscountFactory(workshop=shop.workshop, shop=shop, amount=D("332"))

    assert marks(shop) == [
        (D("34008"), PaidMark.NOT_PAID, None),
        (D("8000"), PaidMark.NOT_PAID, None),
        # 62,332 covers the 61,832, and 500 of this one.
        (D("26196"), PaidMark.PART_PAID, D("25696")),
        (D("61832"), PaidMark.PAID, None),
        # A bill of free goods alone is owed nothing, whatever is paid.
        (D("0"), PaidMark.FREE, None),
    ]


def test_stock_62_a_bill_typed_late_is_covered_by_its_own_date(shop):
    now = timezone.now()
    a_total(shop, "700", days=2, typed_at=now - timedelta(days=2))
    # Typed today, from a bill before the other one.
    a_total(shop, "900", days=6, typed_at=now)
    paid(shop, "900")

    assert marks(shop) == [
        (D("700"), PaidMark.NOT_PAID, None),
        (D("900"), PaidMark.PAID, None),
    ]


def test_shop_63_of_one_day_the_purchase_typed_first_is_covered_first(shop):
    now = timezone.now()
    a_total(shop, "200", typed_at=now)
    a_total(shop, "100", typed_at=now - timedelta(minutes=5))
    paid(shop, "150")

    assert marks(shop) == [
        (D("200"), PaidMark.PART_PAID, D("150")),
        (D("100"), PaidMark.PAID, None),
    ]


def test_stock_62_a_mark_reads_what_is_owed_never_what_the_bill_says(shop):
    """Its paper says 14,160, with 2,360 of parts for a car, which are owed in Spare shops."""
    a_total(shop, "11800", bill_total=D("14160"))
    paid(shop, "11800")

    assert marks(shop) == [(D("11800"), PaidMark.PAID, None)]


def test_shop_65_an_advance_leaves_every_purchase_paid(shop):
    a_total(shop, "100", days=2)
    paid(shop, "5000")
    a_total(shop, "300")

    assert [mark for _total, mark, _left in marks(shop)] == ["paid", "paid"]


def test_shop_45_the_marks_of_a_period_still_count_all_that_came_before_it(shop):
    a_total(shop, "1000", days=30)
    a_total(shop, "400", days=1)
    paid(shop, "1100")

    week = asked_for(Period.CUSTOM, ago(5), ago(0))

    assert marks(shop, week) == [(D("400"), PaidMark.PART_PAID, D("300"))]


@pytest.mark.parametrize("seed", range(12))
def test_shop_63_the_marks_agree_with_a_plain_sum_down_the_purchases(workshop, shop, seed):
    chance = random.Random(seed)  # noqa: S311 (a test's made-up rows, not a secret)
    for where in (shop, ShopFactory(workshop=workshop, stock=True)):
        for _ in range(chance.randint(4, 12)):
            total = chance.choice(["0", "0.05", "899.99", "11800", "26196.50"])
            a_total(where, total, days=chance.randint(0, 4))
        for _ in range(chance.randint(0, 5)):
            paid(where, chance.choice(["0.01", "5000", "11800", "30000.75"]))
    # Another branch's are its own.
    a_total(shop, "7000", days=30, branch=BranchFactory(workshop=workshop))

    left_to_give = money_of(workshop, branch_of(workshop), shop).covered
    expected = []
    for row in reversed(history_of(shop).rows):
        total = row.purchase.total
        given = min(total, left_to_give)
        left_to_give -= given
        if not total:
            expected.append((total, "free", None))
        elif given == total:
            expected.append((total, "paid", None))
        elif given:
            expected.append((total, "part_paid", total - given))
        else:
            expected.append((total, "not_paid", None))

    assert marks(shop) == expected[::-1]


# The shop on a product's page (STOCK-13, STOCK-34).


def test_stock_34_the_shop_behind_goods_is_named_for_those_who_may_see_the_shops(
    member, workshop, branch, shop, products
):
    purchase = bought(member, shop, products[0])
    key = saved_lines(purchase)[0].movement_id
    floor = MembershipFactory(workshop=workshop, role=Role.FLOOR)

    (source,) = purchases_behind(workshop, branch, member.user, [key]).values()

    assert (source.words, str(purchase.pk) in source.address) == ("Malabar Lubes", True)
    assert purchases_behind(workshop, branch, floor.user, [key]) == {}


def test_stock_13_goods_that_stand_on_another_day_say_the_date_of_their_bill(
    member, workshop, branch, shop, products
):
    """They came after a count, so their row stands on its day, and the paper is of another one."""
    counted(products[0], "20", days_ago=2)
    bill = a_bill(a_line(products[0]), a_line(products[1]), bill_date=ago(5))
    late = save_answered(member, shop, bill, came="after")
    keys = [line.movement_id for line in saved_lines(late)]

    said = purchases_behind(workshop, branch, member.user, keys)

    day = short_day(ago(5))
    assert [said[key].words for key in keys] == [f"Malabar Lubes, bill of {day}", "Malabar Lubes"]


def test_stock_13_goods_that_were_there_before_their_bill_say_its_date_too(
    member, workshop, branch, shop, products
):
    """The date was put right to a day after the count that has them."""
    early = bought(member, shop, products[0], days=9)
    counted(products[0], "20", days_ago=5)
    later = a_bill(total="0", bill_date=ago(3))
    change_answered(member, early, ["bill_date"], later, came="before")
    (line,) = saved_lines(early)

    said = purchases_behind(workshop, branch, member.user, [line.movement_id])

    day = short_day(ago(3))
    assert timezone.localdate(line.movement.happened_at) == ago(9)
    assert said[line.movement_id].words == f"Malabar Lubes, bill of {day}"


def test_stock_13_a_bill_saved_under_a_wrong_year_shows_it(
    member, workshop, branch, shop, products
):
    """In January last year's year is typed. Without it the bill looks like yesterday's."""
    counted(products[0], "20", days_ago=1)
    slip = date(ago(0).year - 1, 1, 4)
    late = save_answered(member, shop, a_bill(a_line(products[0]), bill_date=slip), came="after")
    (line,) = saved_lines(late)

    said = purchases_behind(workshop, branch, member.user, [line.movement_id])

    assert said[line.movement_id].words == f"Malabar Lubes, bill of 4 Jan {slip.year}"


# What a page remembers of the purchase it opened (STOCK-29).


def test_stock_29_the_stamp_changes_with_the_money_the_goods_and_their_place_and_nothing_else(
    member, shop, products
):
    purchase = save(member, shop, a_bill(a_line(products[0]), a_line(products[1]), total="23600"))

    def stamp():
        fresh = Purchase.objects.get(pk=purchase.pk)
        return purchase_stamp(fresh, saved_lines(fresh))

    stamps = [stamp()]
    for box, value in (
        ("bill_number", "4521"),
        ("bill_date", ago(1)),
        ("bill_total", D("23602")),
        ("total", D("23601")),
        ("gst", D("3601")),
        ("other_charge", D("5")),
        ("discount", D("5")),
    ):
        Purchase.objects.filter(pk=purchase.pk).update(**{box: value})
        stamps.append(stamp())
    line = saved_lines(purchase)[0]
    type(line).objects.filter(pk=line.pk).update(amount=D("9999"))
    stamps.append(stamp())
    movement = type(line.movement).objects.filter(pk=line.movement_id)
    movement.update(quantity=D("9"))
    stamps.append(stamp())
    # Someone else said that they came after a count (STOCK-64).
    movement.update(happened_at=timezone.now())
    stamps.append(stamp())
    line.delete()
    stamps.append(stamp())

    assert stamps[0] == stamps[1]
    assert len(set(stamps)) == len(stamps) - 1
    # The same for two reads of one purchase, whenever they are made, and for a figure as it was
    # typed, 5, and as it was saved, 5.00.
    assert stamp() == stamps[-1]
    typed = Purchase.objects.get(pk=purchase.pk)
    typed.discount = D("5")
    assert purchase_stamp(typed, saved_lines(typed)) == stamp()
    assert timezone.now() - purchase.typed_at < timedelta(hours=1)
