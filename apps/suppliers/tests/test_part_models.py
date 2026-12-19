"""What PostgreSQL holds for a shop part, and its amount, which PostgreSQL works out
(docs/rules/shops.md, SHOP-18 to SHOP-26, ADR-0044)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.suppliers.models import ShopPart, amount_of
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory
from apps.workshops.tests.factories import WorkshopFactory, first_branch

pytestmark = pytest.mark.django_db

FUTURE = "This day is in the future. Check the year."
TOO_EARLY = "Received is before Ordered. Fix one of the two days."
TOO_BIG = "This quantity and price come to too much. Check both."


def today():
    return timezone.localdate()


def a_part(**values):
    """A right part, not saved, as a service makes one before it checks every rule."""
    workshop = WorkshopFactory()
    right = {
        "workshop": workshop,
        "shop": ShopFactory(workshop=workshop),
        "name": "Wiper blades",
        "quantity": Decimal("1"),
        "ordered_on": today(),
        "typed_by": UserFactory(),
    }
    part = ShopPart(**right | values)
    part.branch = first_branch(part)
    return part


def refused(part):
    with pytest.raises(ValidationError) as problem:
        part.full_clean()
    return problem.value.message_dict


# The amount.


@pytest.mark.parametrize(
    ("quantity", "price", "amount"),
    [
        pytest.param("4", "3400", "13600.00", id="four at one price per unit"),
        pytest.param("6.5", "850", "5525.00", id="six and a half litres"),
        pytest.param("0.05", "0.10", "0.01", id="half a paisa goes up"),
        pytest.param("1.5", "0.03", "0.05", id="four and a half paise go up, not to the even one"),
        pytest.param("2.5", "0.01", "0.03", id="two and a half paise go up"),
        pytest.param("0.33", "0.10", "0.03", id="a third of a paisa goes down"),
        pytest.param("3", "0", "0.00", id="a free part"),
        pytest.param("2", None, None, id="not priced"),
        pytest.param("999999.99", "9999.99", "9999989900.00", id="nearly the most a column holds"),
    ],
)
def test_shop_23_the_amount_is_the_quantity_times_the_price_per_unit_rounded_half_up(
    quantity, price, amount
):
    quantity, price = Decimal(quantity), None if price is None else Decimal(price)
    amount = None if amount is None else Decimal(amount)

    saved = ShopPartFactory(quantity=quantity, shop_price=price)

    # PostgreSQL's answer, as saved and as read back, and the one given before saving are one.
    assert saved.amount == amount
    assert ShopPart.objects.get(pk=saved.pk).amount == amount
    assert amount_of(quantity, price) == amount


def test_shop_23_a_changed_quantity_or_price_changes_the_amount_by_itself():
    part = ShopPartFactory(quantity=Decimal("1"), shop_price=Decimal("3400"))

    part.quantity = Decimal("4")
    part.save(update_fields=["quantity"])

    assert part.amount == Decimal("13600.00")


def test_shop_23_nobody_can_type_an_amount():
    part = ShopPartFactory(quantity=Decimal("2"), shop_price=Decimal("500"))
    field = ShopPart._meta.get_field("amount")

    assert field.generated and not field.editable
    with pytest.raises(Exception, match="generated column"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("UPDATE suppliers_shoppart SET amount = 1 WHERE id = %s", [part.pk])


def test_shop_25_an_amount_too_large_for_a_money_column_is_refused_in_plain_words():
    part = a_part(quantity=Decimal("999999.99"), shop_price=Decimal("99999999.99"))

    assert refused(part) == {"shop_price": [TOO_BIG]}


# The quantity and the price.


@pytest.mark.parametrize(
    ("quantity", "words"),
    [
        ("0", "Type a quantity above zero."),
        ("-1", "Type a quantity above zero."),
        ("1.555", "Ensure that there are no more than 2 decimal places."),
        ("1000000", "Ensure that there are no more than 6 digits before the decimal point."),
    ],
)
def test_shop_21_a_quantity_is_above_zero_with_at_most_two_decimals(quantity, words):
    assert words in refused(a_part(quantity=Decimal(quantity)))["quantity"]


@pytest.mark.parametrize("quantity", ["0", "-1"])
def test_shop_21_postgresql_refuses_a_quantity_that_is_not_above_zero(quantity):
    with pytest.raises(IntegrityError, match="quantity_above_zero"), transaction.atomic():
        ShopPartFactory(quantity=Decimal(quantity), shop_price=None)


def test_shop_22_a_part_with_no_price_is_not_priced_and_one_at_0_is_free():
    not_priced = ShopPartFactory(shop_price=None)
    free = ShopPartFactory(shop_price=Decimal("0"))

    assert (not_priced.is_priced, not_priced.amount) == (False, None)
    assert (free.is_priced, free.amount) == (True, Decimal("0"))


def test_shop_22_postgresql_refuses_a_price_below_zero():
    # The column itself refuses it first, so this goes around it, as an import might.
    part = ShopPartFactory()

    with pytest.raises(IntegrityError, match="not_negative"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("UPDATE suppliers_shoppart SET shop_price = -1 WHERE id = %s", [part.pk])


def test_shop_24_a_quantity_shows_as_people_write_it():
    assert ShopPart(quantity=Decimal("6.50")).shown_quantity == "6.5"


# The words.


@pytest.mark.parametrize("name", ["", "   "])
def test_shop_20_a_part_has_a_name(name):
    assert refused(a_part(name=name))
    with pytest.raises(IntegrityError, match="name_given"), transaction.atomic():
        ShopPartFactory(name=name)


@pytest.mark.parametrize(("box", "most"), [("name", 100), ("ordered_for", 255)])
def test_shop_20_each_box_for_words_stops_at_its_length(box, most):
    a_part(**{box: "x" * most}).full_clean()

    assert list(refused(a_part(**{box: "x" * (most + 1)}))) == [box]


def test_shop_20_its_words_are_tidied_and_keep_their_capitals():
    part = a_part(name="  wiper   blades ", ordered_for=" BMW  X5 KL07AB1234 ")

    part.full_clean()

    assert (part.name, part.ordered_for) == ("wiper blades", "BMW X5 KL07AB1234")


# The two days.


def test_shop_26_a_part_may_be_on_the_way():
    part = a_part()

    part.full_clean()

    assert part.on_the_way
    assert not ShopPartFactory().on_the_way


@pytest.mark.parametrize(
    ("ordered", "received", "problems"),
    [
        pytest.param(1, None, {"ordered_on": [FUTURE]}, id="ordered in the future"),
        pytest.param(0, 1, {"received_on": [FUTURE]}, id="received in the future"),
        pytest.param(0, -1, {"received_on": [TOO_EARLY]}, id="received before it was ordered"),
        # A mistyped year on both says only that, once for each box.
        pytest.param(
            400, 365, {"ordered_on": [FUTURE], "received_on": [FUTURE]}, id="both in the future"
        ),
    ],
)
def test_shop_26_neither_day_is_in_the_future_and_received_is_never_before_ordered(
    ordered, received, problems
):
    part = a_part(
        ordered_on=today() + timedelta(days=ordered),
        received_on=None if received is None else today() + timedelta(days=received),
    )

    assert refused(part) == problems


def test_shop_26_a_year_typed_with_two_digits_is_refused():
    """Typed as 18/12/26, the year 26."""
    part = a_part(ordered_on=date(26, 12, 18), received_on=None)

    assert refused(part) == {"ordered_on": ["This day is long past. Check the year."]}


@pytest.mark.parametrize("days_ago", [0, 4, 400])
def test_shop_27_any_day_back_is_fine(days_ago):
    day = today() - timedelta(days=days_ago)

    a_part(ordered_on=day, received_on=day).full_clean()


def test_shop_26_postgresql_refuses_a_part_received_before_it_was_ordered():
    with pytest.raises(IntegrityError, match="received_after_ordered"), transaction.atomic():
        ShopPartFactory(received_on=today() - timedelta(days=1))


# Who and where.


def test_shop_20_a_part_keeps_who_typed_it_and_when():
    before = timezone.now()
    typed_by = UserFactory()

    part = ShopPartFactory(typed_by=typed_by)

    assert part.typed_by == typed_by
    assert before <= part.typed_at <= timezone.now()


def test_shop_3_postgresql_refuses_a_part_at_another_workshops_shop():
    theirs = ShopFactory()

    with pytest.raises(IntegrityError, match="shop_same_workshop"), transaction.atomic():
        ShopPartFactory(shop=theirs, workshop=WorkshopFactory())
        connection.check_constraints()


def test_a_part_reads_as_its_name():
    assert str(ShopPart(id=uuid.uuid7(), name="Wiper blades")) == "Wiper blades"
