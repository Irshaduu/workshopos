"""What the pages of a stock shop read (apps/suppliers/selectors.py, docs/rules/stock.md): the
products New purchase starts from with their last prices, the purchase history, and what a page
remembers of a purchase it opened."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.periods import Period, chosen_period
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers import selectors
from apps.suppliers.models import Purchase
from apps.suppliers.selectors import (
    HISTORY_PAGE_SIZE,
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    LinePrice,
    asked_with_purchase,
    last_prices,
    money_of,
    money_up_to,
    products_bought,
    purchase_stamp,
    purchases_behind,
    purchases_of,
    usual_products,
)
from apps.suppliers.tests.factories import PurchaseFactory, PurchaseLineFactory, ShopFactory
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    ago,
    branch_of,
    save,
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
    return save(member, shop, a_bill(*lines, came_on=ago(days)))


# What New purchase lists by itself (STOCK-22).


def test_stock_22_the_products_bought_most_often_come_first_then_the_last_bought_then_by_name(
    member, workshop, branch, shop, products
):
    bosch, castrol, mann = products
    oil = ProductFactory(workshop=workshop, name="Aral")
    bought(member, shop, mann, days=40, amount="900")
    bought(member, shop, mann, days=30, amount="901")
    bought(member, shop, castrol, bosch, days=20)
    bought(member, shop, oil, days=9)

    assert usual_products(workshop, branch, shop) == [mann, oil, bosch, castrol]


def test_stock_22_only_what_this_shop_brought_in_the_last_12_months_is_listed(
    member, workshop, branch, shop, products
):
    last_year, this_year, elsewhere = products
    bought(member, shop, last_year, days=366, amount="900")
    bought(member, shop, this_year, days=365, amount="901")
    bought(member, ShopFactory(workshop=workshop, stock=True), elsewhere)

    assert usual_products(workshop, branch, shop) == [this_year]


def test_stock_5_a_turned_off_product_is_in_no_new_purchase(
    member, workshop, branch, shop, products
):
    bought(member, shop, *products)
    products[1].is_active = False
    products[1].save()

    assert usual_products(workshop, branch, shop) == [products[0], products[2]]


def test_stock_22_a_very_long_list_stops_at_its_most(
    member, workshop, branch, shop, products, monkeypatch
):
    monkeypatch.setattr(selectors, "USUAL_PRODUCTS_MOST", 2)
    bought(member, shop, *products)

    assert len(usual_products(workshop, branch, shop)) == 2


# The last price of one (STOCK-23).


def test_stock_23_the_last_price_is_that_of_the_last_bill_from_any_shop(
    member, workshop, branch, shop, products
):
    oil = products[0]
    other = ShopFactory(workshop=workshop, stock=True)
    bought(member, shop, oil, days=9, amount="5000", quantity="5")
    # Typed after it, for goods that came long before: not the last bill.
    bought(member, other, oil, days=40, amount="2700", quantity="3")
    assert last_prices(workshop, branch, [oil.pk]) == {oil.pk: D("1000.00")}

    bought(member, other, oil, days=2, amount="3100", quantity="3")
    assert last_prices(workshop, branch, [oil.pk]) == {oil.pk: D("1033.33")}


def test_stock_23_free_goods_are_no_price(member, workshop, branch, shop, products):
    oil = products[0]
    bought(member, shop, oil, days=9, amount="900")
    bought(member, shop, oil, days=2, amount="0")

    assert last_prices(workshop, branch, [oil.pk]) == {oil.pk: D("900.00")}


def test_stock_23_a_purchase_that_is_changed_is_never_its_own_last_bill(
    member, workshop, branch, shop, products
):
    oil = products[0]
    bought(member, shop, oil, days=9, amount="900")
    newest = bought(member, shop, oil, days=2, amount="950")

    assert last_prices(workshop, branch, [oil.pk], but=newest) == {oil.pk: D("900.00")}


def test_stock_23_a_price_of_another_branch_is_not_read(workshop, branch, products):
    there = BranchFactory(workshop=workshop)
    PurchaseLineFactory(workshop=workshop, branch=there, movement__product=products[0])

    assert last_prices(workshop, branch, [products[0].pk]) == {}


@pytest.mark.parametrize(
    ("price", "last", "far"),
    [
        (D("500"), D("1000"), True),
        (D("990"), D("1000"), False),
        # Free goods are no slip, and neither is the first bill of a product.
        (D("0"), D("1000"), False),
        (D("500"), None, False),
        (None, D("1000"), False),
    ],
)
def test_stock_23_only_a_price_far_from_the_last_one_is_marked(price, last, far):
    assert LinePrice(price, last).is_far is far


# A stock shop's figures and its history (STOCK-15, STOCK-17, STOCK-60).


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


def test_stock_17_the_history_is_by_the_day_the_goods_came_the_newest_first(
    member, workshop, branch, shop, products
):
    late = bought(member, shop, products[0], days=2)
    early = bought(member, shop, products[1], products[0], days=9)
    same_day = bought(member, shop, products[2], days=2, amount="7")

    history = purchases_of(workshop, branch, shop, ALL_TIME)

    assert [row.purchase for row in history.rows] == [same_day, late, early]
    assert (history.count, history.rows[2].products) == (3, 2)
    assert [line.product for line in history.rows[2].lines] == [products[1], products[0]]


def test_shop_45_the_history_holds_only_the_purchases_of_its_period(
    member, workshop, branch, shop, products
):
    inside = bought(member, shop, products[0], days=1)
    bought(member, shop, products[0], days=800)

    history = purchases_of(workshop, branch, shop, asked_for(Period.CUSTOM, ago(5), ago(0)))

    assert [row.purchase for row in history.rows] == [inside]


def test_stock_17_a_page_comes_back_to_the_page_of_the_history_that_holds_the_purchase(
    workshop, branch, shop
):
    older = PurchaseFactory(workshop=workshop, shop=shop, came_on=ago(9))
    newer = PurchaseFactory.create_batch(HISTORY_PAGE_SIZE, workshop=workshop, shop=shop)

    assert asked_with_purchase(workshop, branch, shop, ALL_TIME, older).page == 2
    assert asked_with_purchase(workshop, branch, shop, ALL_TIME, newer[0]).page == 1
    assert len(purchases_of(workshop, branch, shop, ALL_TIME).rows) == HISTORY_PAGE_SIZE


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


# What a page remembers of the purchase it opened (STOCK-29).


def test_stock_29_the_stamp_changes_with_the_money_the_goods_and_the_day_and_nothing_else(
    member, shop, products
):
    purchase = save(member, shop, a_bill(a_line(products[0]), a_line(products[1]), total="23600"))

    def stamp():
        fresh = Purchase.objects.get(pk=purchase.pk)
        return purchase_stamp(fresh, saved_lines(fresh))

    stamps = [stamp()]
    for box, value in (
        ("bill_number", "4521"),
        ("bill_date", ago(3)),
        ("came_on", ago(1)),
        ("total", D("23601")),
        ("bill_total", D("23602")),
        ("gst", D("3601")),
    ):
        Purchase.objects.filter(pk=purchase.pk).update(**{box: value})
        stamps.append(stamp())
    line = saved_lines(purchase)[0]
    type(line).objects.filter(pk=line.pk).update(amount=D("9999"))
    stamps.append(stamp())
    type(line.movement).objects.filter(pk=line.movement_id).update(quantity=D("9"))
    stamps.append(stamp())
    line.delete()
    stamps.append(stamp())

    assert stamps[0] == stamps[1] == stamps[2]
    assert len(set(stamps)) == len(stamps) - 2
    # The same for two reads of one purchase, whenever they are made.
    assert stamp() == stamps[-1]
    assert timezone.now() - purchase.typed_at < timedelta(hours=1)
