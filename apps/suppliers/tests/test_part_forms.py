"""What is typed about a part (apps/suppliers/forms.py, docs/rules/shops.md)."""

from copy import copy
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.suppliers.forms import (
    AddPartForm,
    ChangePartForm,
    DeleteForm,
    QuantityFormField,
    SumForm,
)
from apps.suppliers.models import ShopDiscount, ShopPart, ShopPayment
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory
from apps.workshops.tests.factories import WorkshopFactory

IN_NUMBERS = "Type the quantity in numbers, like 4 or 6.5."
TOO_LONG = "A quantity has at most 6 digits before the point and 2 after."


def today():
    return timezone.localdate()


def day(days_ago=0):
    return (today() - timedelta(days=days_ago)).isoformat()


# The quantity's box.


@pytest.mark.parametrize(
    ("typed", "quantity"),
    [("4", "4"), ("6.5", "6.5"), (" 2 ", "2"), (".5", "0.5"), ("999999.99", "999999.99")],
)
def test_shop_21_a_quantity_is_typed_whole_or_with_a_point(typed, quantity):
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
        pytest.param("4 nos", IN_NUMBERS, id="a word after it"),
        pytest.param("NaN", IN_NUMBERS, id="NaN"),
        pytest.param("6.555", TOO_LONG, id="a third decimal"),
        pytest.param("1000000", TOO_LONG, id="too many digits"),
    ],
)
def test_shop_21_anything_else_is_refused_in_plain_words(typed, words):
    with pytest.raises(Exception) as refused:
        QuantityFormField().clean(typed)

    assert refused.value.messages == [words]


@pytest.mark.parametrize(
    ("saved", "shown"), [(1, "1"), (Decimal("4.00"), "4"), (Decimal("6.50"), "6.5"), ("6.", "6.")]
)
def test_shop_21_a_saved_quantity_shows_ready_to_type_over(saved, shown):
    assert QuantityFormField().prepare_value(saved) == shown


# Add a part.


@pytest.fixture
def shop(db):
    return ShopFactory(name="Bosch Kochi")


def add(shop, /, may_price=True, **typed):
    right = {
        "shop": shop.pk,
        "name": "Wiper blades",
        "quantity": "1",
        "shop_price": "",
        "ordered_on": day(),
        "received_on": day(),
    }
    return AddPartForm(right | typed, workshop=shop.workshop, may_price=may_price)


def test_shop_26_and_37_a_new_part_starts_at_one_and_today(shop):
    form = AddPartForm(workshop=shop.workshop)

    assert list(form.fields) == [
        "shop",
        "name",
        "ordered_for",
        "quantity",
        "shop_price",
        "ordered_on",
        "received_on",
    ]
    assert form["quantity"].value() == "1"
    assert (form["ordered_on"].value(), form["received_on"].value()) == (today(), today())
    assert f'max="{day()}"' in str(form["ordered_on"])


def test_shop_26_a_part_on_the_way_has_its_received_emptied(shop):
    form = add(shop, received_on="", shop_price="850.5")

    assert form.is_valid()
    assert form.cleaned_data == {
        "shop": shop,
        "name": "Wiper blades",
        "ordered_for": "",
        "quantity": Decimal("1"),
        "shop_price": Decimal("850.50"),
        "ordered_on": today(),
        "received_on": None,
    }


@pytest.mark.parametrize(
    ("typed", "box", "words"),
    [
        ({"shop": ""}, "shop", "Choose the shop."),
        ({"name": "  "}, "name", "Type the part."),
        ({"ordered_on": ""}, "ordered_on", "Type the day it was ordered."),
        ({"ordered_on": "soon"}, "ordered_on", "Type a date, day first."),
        ({"shop_price": "3,400"}, "shop_price", "with no commas"),
        ({"shop_price": "-1"}, "shop_price", "An amount cannot be negative."),
        # Days ago: worked out as the test runs, which may be after midnight.
        ({"ordered_on": -1}, "ordered_on", "This day is in the future."),
        ({"received_on": 1}, "received_on", "Received is before Ordered."),
        (
            {"quantity": "999999", "shop_price": "99999999"},
            "shop_price",
            "This quantity and price come to too much.",
        ),
    ],
)
def test_shop_20_to_26_each_wrong_box_says_what_to_do(shop, typed, box, words):
    typed = {name: day(value) if isinstance(value, int) else value for name, value in typed.items()}
    form = add(shop, **typed)

    assert not form.is_valid()
    assert list(form.errors) == [box]
    assert words in form.errors[box][0]


@pytest.mark.parametrize("make", ["turned off", "theirs"])
def test_shop_14_a_shop_that_is_not_offered_is_refused(shop, make):
    other = (
        ShopFactory(workshop=shop.workshop, is_active=False)
        if make == "turned off"
        else ShopFactory()
    )

    form = add(shop, shop=other.pk)

    assert form.errors == {"shop": ["This shop can no longer be chosen. Choose another."]}


def test_shop_32_and_role_13_floors_form_has_no_price_box_and_never_reads_one(shop):
    form = add(shop, may_price=False, shop_price="850")

    assert "shop_price" not in form.fields
    assert form.is_valid()
    assert "shop_price" not in form.cleaned_data
    # No box of it asks the server for a sum either.
    assert "hx-get" not in form.as_p()


def test_shop_37_with_no_shop_turned_on_there_is_none_to_choose(db):
    workshop = WorkshopFactory()
    ShopFactory(workshop=workshop, is_active=False)

    assert not AddPartForm(workshop=workshop).any_shop


def test_shop_24_the_two_money_boxes_ask_the_server_for_their_sum_and_send_only_each_other(shop):
    form = AddPartForm(workshop=shop.workshop)

    for box in ("quantity", "shop_price"):
        html = str(form[box])
        assert 'hx-get="/shop-parts/sum/"' in html
        assert 'hx-include="#add-quantity, #add-shop_price"' in html
        assert 'hx-target="#add-sum"' in html
        assert 'type="number"' not in html
    assert "hx-get" not in str(form["name"])


def test_the_first_box_with_an_error_takes_the_keyboard(shop):
    form = add(shop, quantity="two", ordered_on="")
    form.is_valid()

    form.point_at_the_problem()

    assert [name for name in form.fields if " autofocus" in str(form[name])] == ["quantity"]


# A part's card.


def card(part, opened_with=None, **typed):
    """A part's card as a browser sends it: each box, beside the value its card opened with."""
    opened_with = opened_with or part
    opened = {
        "name": opened_with.name,
        "ordered_for": opened_with.ordered_for,
        "quantity": str(opened_with.quantity),
        "shop_price": "" if opened_with.shop_price is None else str(opened_with.shop_price),
        "ordered_on": opened_with.ordered_on.isoformat(),
        "received_on": opened_with.received_on.isoformat() if opened_with.received_on else "",
    }
    data = {f"initial-{box}": value for box, value in opened.items()}
    return ChangePartForm(data | opened | typed, part=part)


@pytest.fixture
def part(shop):
    return ShopPartFactory(
        workshop=shop.workshop,
        shop=shop,
        name="Shock absorber",
        ordered_for="BMW 520d",
        quantity=Decimal("2"),
        shop_price=Decimal("4200"),
    )


def test_shop_29_a_parts_card_holds_each_box_but_its_shop(part):
    form = ChangePartForm(part=part)

    assert list(form.fields) == [
        "name",
        "ordered_for",
        "quantity",
        "shop_price",
        "ordered_on",
        "received_on",
        "reason",
    ]
    assert (form["quantity"].value(), form["shop_price"].value()) == ("2", "4200")
    assert 'name="initial-shop_price" value="4200"' in str(form["shop_price"])
    # The pencil stands beside the price, so the card opens ready to type it.
    assert " autofocus" in str(form["shop_price"])


def test_change_7_a_part_not_priced_is_asked_no_reason(part):
    part.shop_price = None

    assert "reason" not in ChangePartForm(part=part).fields


def changes_of(form):
    """The boxes this person changed, as the service tells them: what was typed, against what the
    card opened with."""
    assert form.is_valid()
    opened = form.opened()
    return {box: value for box, value in form.typed().items() if opened[box] != value}


def test_shop_82_only_the_boxes_this_person_changed_are_changes(part):
    form = card(part, shop_price="4700", name="  Shock   absorber ", quantity="2.00")

    assert changes_of(form) == {"shop_price": Decimal("4700.00")}
    assert not form.nothing_typed()


@pytest.mark.parametrize(
    ("typed", "changes"),
    [
        ({"shop_price": ""}, {"shop_price": None}),
        ({"received_on": ""}, {"received_on": None}),
        ({"ordered_for": ""}, {"ordered_for": ""}),
        ({"reason": "The shop's bill"}, {}),
    ],
)
def test_shop_30_a_box_emptied_is_a_change_and_a_reason_alone_is_none(part, typed, changes):
    form = card(part, **typed)

    assert changes_of(form) == changes
    assert form.nothing_typed() is (changes == {})


def test_shop_82_the_card_says_what_it_held_when_it_opened(part):
    # Opened at 4,200; then someone else made it 4,700.
    before = copy(part)
    part.shop_price = Decimal("4700")

    form = card(part, opened_with=before, shop_price="4500")

    assert form.opened() == {
        "name": before.name,
        "ordered_for": before.ordered_for,
        "quantity": Decimal("2"),
        "shop_price": Decimal("4200"),
        "ordered_on": before.ordered_on,
        "received_on": before.received_on,
    }


def test_a_refusal_shows_beside_its_box_or_under_the_card_with_no_such_box(part):
    # As when a part was paid while its card was open: the card has no box for its day any more.
    form = card(part, name="Horn")
    form.is_valid()
    del form.fields["ordered_on"]

    form.refuse(ValidationError({"ordered_on": ["Too old."], "received_on": ["Too early."]}))
    form.refuse(ValidationError("Nothing typed."))

    assert form.errors["received_on"] == ["Too early."]
    assert form.non_field_errors() == ["Too old.", "Nothing typed."]


def test_shop_82_a_send_with_no_opening_values_never_matches_a_saved_value(part):
    form = card(part, shop_price="1")
    form.data = {
        name: value for name, value in form.data.items() if not name.startswith("initial-")
    }

    assert form.opened() == {}


@pytest.mark.parametrize("reason", ["", "   ", None])
@pytest.mark.parametrize(
    ("model", "words"),
    [
        (ShopPart, "Type why this part is deleted."),
        (ShopPayment, "Type why this payment is deleted."),
        (ShopDiscount, "Type why this discount is deleted."),
    ],
)
def test_shop_31_and_62_a_delete_asks_for_its_reason(model, words, reason):
    form = DeleteForm({} if reason is None else {"reason": reason}, model=model)

    assert form.errors == {"reason": [words]}


# The sum.


def shown(form):
    return form.sum and (form.sum["quantity"], form.sum["shop_price"], form.sum["amount"])


def test_shop_24_a_card_opens_with_its_parts_sum_and_a_refused_one_with_what_was_typed(part):
    assert shown(ChangePartForm(part=part)) == ("2", 4200, 8400)
    assert shown(card(part, quantity="4", name="")) == ("4", 4200, 16800)
    assert shown(card(part, quantity="four")) is None


def test_shop_24_a_new_part_shows_no_sum_until_something_is_typed(shop):
    assert AddPartForm(workshop=shop.workshop).sum is None
    assert shown(add(shop, quantity="4", shop_price="3400")) == ("4", 3400, 13600)


def test_shop_24_the_sum_needs_a_quantity_and_takes_an_empty_price():
    assert SumForm({"quantity": "4", "shop_price": ""}).is_valid()
    assert not SumForm({"quantity": "", "shop_price": "100"}).is_valid()
