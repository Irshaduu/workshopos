"""What is typed about a shop (apps/suppliers/forms.py)."""

import pytest

from apps.suppliers.forms import ShopForm
from apps.suppliers.models import Shop


def new_shop(**typed):
    return ShopForm({"name": "Kochi Spares", **typed}, may_see_phone=True)


def edited(shop, may_see_phone=True, opened_with=None, **typed):
    """Edit shop's card as a browser sends it: each box, beside the value its card opened with."""
    opened_with = opened_with or shop
    boxes = ["name", "phone", "address"] if may_see_phone else ["name", "address"]
    data = {f"initial-{box}": getattr(opened_with, box) for box in boxes}
    data |= {box: getattr(opened_with, box) for box in boxes} | typed
    return ShopForm(data, shop=shop, may_see_phone=may_see_phone)


@pytest.fixture
def shop():
    return Shop(name="Kochi Spares", phone="9000000002", address="MG Road, Kochi")


@pytest.mark.parametrize("name", ["", "   ", "​"])
def test_shop_4_a_name_is_required(name):
    form = new_shop(name=name)

    assert not form.is_valid()
    assert form.errors == {"name": ["Type a name."]}


def test_shop_4_the_phone_and_the_address_may_be_empty():
    form = new_shop()

    assert form.is_valid()
    assert form.cleaned_data == {"name": "Kochi Spares", "phone": "", "address": ""}


@pytest.mark.parametrize(("box", "most"), [("name", 150), ("phone", 20), ("address", 300)])
def test_shop_4_each_box_stops_at_its_length_once_its_spaces_are_tidied(box, most):
    # Two spaces between, so it is longer as typed than as it is kept.
    longest = "9  " + "9" * (most - 2)
    assert new_shop(**{box: longest}).is_valid()

    form = new_shop(**{box: longest + "9"})

    assert not form.is_valid()
    assert list(form.errors) == [box]


def test_shop_7_only_the_boxes_this_person_changed_are_changes(shop):
    form = edited(shop, phone="9000000003")

    assert form.is_valid()
    assert form.changes() == {"phone": "9000000003"}


def test_shop_7_a_box_is_compared_with_what_its_card_opened_with_not_with_the_shop_now(shop):
    # The card opened, then someone else renamed the shop. Only the address was changed here.
    before = Shop(name="Kochi Sparse", phone="9000000002", address="MG Road, Kochi")

    form = edited(shop, opened_with=before, address="Edappally, Kochi")

    assert form.is_valid()
    assert form.changes() == {"address": "Edappally, Kochi"}


def test_shop_7_a_box_changed_only_by_its_spaces_is_no_change(shop):
    form = edited(shop, name="  Kochi   Spares ", address="MG Road,  Kochi")

    assert form.is_valid()
    assert form.changes() == {}


def test_shop_7_a_box_emptied_is_a_change(shop):
    form = edited(shop, phone="")

    assert form.is_valid()
    assert form.changes() == {"phone": ""}


def test_shop_77_and_role_13_a_role_that_may_not_see_a_phone_has_no_box_for_it(shop):
    form = edited(shop, may_see_phone=False, phone="9000000009")

    assert list(form.fields) == ["name", "address"]
    assert form.is_valid()
    assert form.changes() == {}
    assert "9000000002" not in form.as_p()
