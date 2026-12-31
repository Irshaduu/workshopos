"""What PostgreSQL and the model hold for a purchase of stock (docs/rules/stock.md, STOCK-19 to
STOCK-28)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Value
from django.utils import timezone

from apps.audit.models import LABEL_MAX_LENGTH
from apps.core.days import DAY_IN_THE_FUTURE, DAY_LONG_PAST
from apps.core.tests.postgresql import refused_by_postgresql
from apps.inventory.tests.factories import ProductFactory, StockMovementFactory
from apps.suppliers.models import (
    BILL_NUMBER_MAX_LENGTH,
    NAME_MAX_LENGTH,
    Purchase,
    PurchaseLine,
    Shop,
)
from apps.suppliers.purchase_money import BillFigures
from apps.suppliers.tests.factories import PurchaseFactory, PurchaseLineFactory, ShopFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("column", ["bill_total", "total", "gst", "other_charge", "discount"])
def test_stock_25_postgresql_holds_every_figure_at_zero_or_more(column):
    # With nothing owed, so no other rule of its row stands in the way.
    purchase = PurchaseFactory(**{"total": Decimal("0"), column: Decimal("0")})
    # A plain amount never gets so far: the column itself refuses it first.
    below = {column: Value(Decimal("-0.01"))}

    refused_by_postgresql(
        lambda: Purchase.objects.filter(pk=purchase.pk).update(**below), f"{column}_not_negative"
    )


def test_stock_20_a_line_may_be_free_and_never_below_zero():
    line = PurchaseLineFactory(amount=Decimal("0"))

    refused_by_postgresql(
        lambda: type(line).objects.filter(pk=line.pk).update(amount=Value(Decimal("-1"))),
        "amount_not_negative",
    )


def test_stock_25_a_charge_a_discount_and_parts_for_a_car_may_stand_on_one_bill():
    figures = {"other_charge": Decimal("250"), "discount": Decimal("1000")}
    purchase = PurchaseFactory(bill_total=Decimal("14160"), **figures)

    purchase.refresh_from_db()

    kept = purchase.figures
    assert (kept.other_charge, kept.discount) == (250, 1000)
    assert (kept.total, kept.car_parts, kept.bill_total) == (11800, 2360, 14160)


def test_stock_25_what_is_owed_is_never_more_than_the_papers_total():
    purchase = PurchaseFactory()

    refused_by_postgresql(
        lambda: Purchase.objects.filter(pk=purchase.pk).update(bill_total=Decimal("11799.99")),
        "total_within_its_bill",
    )


def purchases_at(name):
    """The purchases as they stand at this migration, once the database went there."""
    with connection.cursor() as cursor:
        # What was just saved is checked now, or PostgreSQL lets no column change after it.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    executor = MigrationExecutor(connection)
    executor.migrate([("suppliers", name)])
    state = executor.loader.project_state([("suppliers", name)])
    return state.apps.get_model("suppliers", "Purchase").objects


TWO_DAYS, ONE_DATE = "0007_purchases_of_stock", "0008_one_date_for_a_purchase"
UNDER_ITS_PRODUCTS = "0009_what_a_bill_has_under_its_products"


def test_stock_27_the_migration_to_one_date_keeps_every_day_and_goes_both_ways():
    """With no bill date a purchase takes the day its goods came. One that has both keeps its
    bill's. Undone, each still has a day, also one that was saved since."""
    empty, both = (PurchaseFactory(bill_date=date(2026, 12, 18)) for _ in range(2))

    before = purchases_at(TWO_DAYS)
    assert set(before.values_list("came_on", flat=True)) == {date(2026, 12, 18)}
    before.filter(pk=empty.pk).update(bill_date=None, came_on=date(2026, 12, 16))
    before.filter(pk=both.pk).update(bill_date=date(2026, 12, 15))

    after = purchases_at(ONE_DATE)

    dates = dict(after.values_list("pk", "bill_date"))
    assert dates == {empty.pk: date(2026, 12, 16), both.pk: date(2026, 12, 15)}


def costs_in(purchase):
    """What the goods of a purchase cost on the shelf, in the order of its lines."""
    lines = PurchaseLine.objects.filter(purchase=purchase.pk).order_by("pk")
    return list(lines.values_list("movement__cost", flat=True))


def with_goods(costs):
    """A purchase of 7,500 and 2,500 of goods, with the costs its older rule gave them."""
    purchase = PurchaseFactory()
    place = {"workshop": purchase.workshop, "branch": purchase.branch}
    for amount, cost in zip(("7500", "2500"), costs, strict=True):
        movement = StockMovementFactory(cost=Decimal(cost), **place)
        PurchaseLineFactory(purchase=purchase, movement=movement, amount=Decimal(amount), **place)
    return purchase


def test_stock_33_the_migration_makes_the_goods_of_a_discount_cheaper_and_goes_both_ways():
    """Goods given back become a discount, so the paper's own total is owed; and what a bill took
    off comes off the cost of its goods. A purchase with no discount is not touched."""
    # Made first, with today's columns: a later migration may add one.
    usual, credit, given_back = (with_goods(["8850", "2950"]) for _ in range(3))
    before = purchases_at(ONE_DATE)
    # A quarter and three quarters of it both round up, and the larger line gives the paisa back.
    paid = Decimal("10620.02")
    taken_off = {"total": paid, "bill_total": paid, "discount": Decimal("1179.98")}
    before.filter(pk=credit.pk).update(**taken_off)
    before.filter(pk=given_back.pk).update(bill_total=Decimal("11210"))

    after = purchases_at(UNDER_ITS_PRODUCTS)

    assert costs_in(usual) == [8850, 2950]
    assert costs_in(credit) == [Decimal("7965.01"), Decimal("2655.01")]
    assert after.values_list("total", "bill_total", "discount").get(pk=given_back.pk) == (
        11210,
        11210,
        590,
    )
    assert costs_in(given_back) == [Decimal("8407.50"), Decimal("2802.50")]

    purchases_at(ONE_DATE)

    assert costs_in(credit) == costs_in(given_back) == [8850, 2950]
    purchases_at(UNDER_ITS_PRODUCTS)
    assert costs_in(credit) == [Decimal("7965.01"), Decimal("2655.01")]


def test_a_purchase_and_its_goods_stay_in_one_branch():
    line = PurchaseLineFactory()
    there = BranchFactory(workshop=line.workshop)
    elsewhere = StockMovementFactory(
        workshop=line.workshop, branch=there, product=ProductFactory(workshop=line.workshop)
    )

    for column, link in (("movement", elsewhere), ("branch", there)):
        moved = type(line).objects.filter(pk=line.pk)
        refused_by_postgresql(
            lambda moved=moved, to={column: link}: moved.update(**to), "same_branch"
        )


def test_a_purchase_keeps_to_a_shop_of_its_own_workshop():
    purchase = PurchaseFactory()

    theirs = ShopFactory(stock=True)

    refused_by_postgresql(
        lambda: Purchase.objects.filter(pk=purchase.pk).update(shop=theirs), "shop_same_workshop"
    )


def test_stock_27_its_day_is_never_in_the_future_india_time():
    purchase = Purchase(bill_date=timezone.localdate() + timedelta(days=1))

    with pytest.raises(ValidationError) as refused:
        purchase.clean()

    assert refused.value.message_dict == {"bill_date": [DAY_IN_THE_FUTURE]}


def test_stock_26_the_bills_number_is_tidied_and_may_stay_empty_but_never_its_date():
    purchase = Purchase(bill_date=timezone.localdate(), bill_number="  KL / 4521  ")
    purchase.clean()
    assert purchase.bill_number == "KL / 4521"

    purchase = PurchaseFactory()
    assert purchase.bill_number == ""
    with pytest.raises(IntegrityError), transaction.atomic():
        Purchase.objects.filter(pk=purchase.pk).update(bill_date=None)


def test_stock_28_it_is_named_by_its_shop_its_bills_number_or_its_day_and_its_total():
    shop = ShopFactory(name="Malabar Lubes", stock=True)
    common = {"workshop": shop.workshop, "shop": shop, "total": Decimal("29100")}

    with_a_number = PurchaseFactory(bill_number="4521", **common)
    with_none = PurchaseFactory(bill_date=date(2026, 1, 5), **common)

    assert with_a_number.change_label() == "Malabar Lubes, bill 4521, 29,100"
    assert with_none.change_label() == "Malabar Lubes, 5 Jan 2026, 29,100"


def test_change_2_the_longest_words_of_a_purchase_still_fit_the_change_history():
    purchase = Purchase(
        shop=Shop(name="S" * NAME_MAX_LENGTH),
        bill_number="9" * BILL_NUMBER_MAX_LENGTH,
        total=Decimal("9999999999.99"),
    )

    assert len(purchase.change_label()) <= LABEL_MAX_LENGTH


def test_a_purchase_says_the_figures_under_its_lines():
    purchase = PurchaseFactory(total=Decimal("11300"), discount=Decimal("500"))

    assert purchase.figures == BillFigures(
        Decimal("11300"), Decimal("1800"), discount=Decimal("500")
    )
    assert purchase.day == purchase.bill_date


def test_stock_4_a_line_says_how_many_came_with_their_unit():
    line = PurchaseLineFactory(amount=Decimal("100"), movement__quantity=Decimal("3"))

    assert line.shown_quantity == "3 litres"
    assert str(line) == f"{line.product.name} 3 litres"


@pytest.mark.parametrize("day", [date(1, 1, 1), date(26, 12, 18), date(1999, 12, 31)])
def test_stock_27_a_year_nobody_meant_is_refused(day):
    """A paper prints 18/12/26, and a date box takes the year 26 as 0026."""
    purchase = PurchaseFactory()
    purchase.bill_date = day

    with pytest.raises(ValidationError) as refused:
        purchase.full_clean()

    assert refused.value.message_dict == {"bill_date": [DAY_LONG_PAST]}
