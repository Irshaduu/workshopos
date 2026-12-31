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
    Shop,
)
from apps.suppliers.purchase_money import BillFigures
from apps.suppliers.tests.factories import PurchaseFactory, PurchaseLineFactory, ShopFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("column", ["bill_total", "total", "gst", "other_charge", "discount"])
def test_stock_25_postgresql_holds_every_figure_at_zero_or_more(column):
    purchase = PurchaseFactory(**{column: Decimal("0")})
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


def test_stock_24_a_bill_says_more_or_less_and_never_both():
    PurchaseFactory(other_charge=Decimal("200"))
    PurchaseFactory(discount=Decimal("500"))

    refused_by_postgresql(
        lambda: PurchaseFactory(other_charge=Decimal("200"), discount=Decimal("500")),
        "more_or_less",
    )


@pytest.mark.parametrize("bill_total", ["14160", "11300"])
def test_stock_24_what_is_typed_elsewhere_is_the_one_reason_of_its_bill(bill_total):
    """Parts for a car, or goods given back: its total is not its bill's, and nothing else is."""
    purchase = PurchaseFactory(bill_total=Decimal(bill_total))
    purchase.refresh_from_db()
    elsewhere = Decimal(bill_total) - 11800
    assert (purchase.figures.elsewhere, purchase.figures.total) == (elsewhere, 11800)

    for more in ("other_charge", "discount"):
        refused_by_postgresql(
            lambda more=more: Purchase.objects.filter(pk=purchase.pk).update(**{more: 1}),
            "one_reason",
        )


TWO_DAYS, ONE_DATE = "0007_purchases_of_stock", "0008_one_date_for_a_purchase"


def test_stock_27_the_migration_to_one_date_keeps_every_day_and_goes_both_ways():
    """With no bill date a purchase takes the day its goods came. One that has both keeps its
    bill's. Undone, each still has a day, also one that was saved since."""
    empty, both = (PurchaseFactory(bill_date=date(2026, 12, 18)) for _ in range(2))

    def purchases_at(name):
        """The purchases as they stand at this migration."""
        with connection.cursor() as cursor:
            # What was just saved is checked now, or PostgreSQL lets no column change after it.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        executor = MigrationExecutor(connection)
        executor.migrate([("suppliers", name)])
        state = executor.loader.project_state([("suppliers", name)])
        return state.apps.get_model("suppliers", "Purchase").objects

    before = purchases_at(TWO_DAYS)
    assert set(before.values_list("came_on", flat=True)) == {date(2026, 12, 18)}
    before.filter(pk=empty.pk).update(bill_date=None, came_on=date(2026, 12, 16))
    before.filter(pk=both.pk).update(bill_date=date(2026, 12, 15))

    after = purchases_at(ONE_DATE)

    dates = dict(after.values_list("pk", "bill_date"))
    assert dates == {empty.pk: date(2026, 12, 16), both.pk: date(2026, 12, 15)}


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
