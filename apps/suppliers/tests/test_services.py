"""What changes a shop (apps/suppliers/services.py)."""

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext

from apps.suppliers.models import NAME_TAKEN, Shop, ShopKind
from apps.suppliers.services import ShopTurnedOff, add_shop, change_shop, turn_off, turn_on
from apps.suppliers.tests.factories import ShopFactory
from apps.workshops.tests.factories import WorkshopFactory


@pytest.fixture
def workshop(db):
    return WorkshopFactory()


def shops_in(workshop):
    return Shop.objects.for_workshop(workshop)


def as_saved(shop):
    shop.refresh_from_db()
    return shop.name, shop.phone, shop.address, shop.is_active


# Adding.


def test_shop_6_a_new_shop_is_saved_in_the_workshop_and_turned_on(workshop):
    key = uuid.uuid7()

    shop = add_shop(
        workshop,
        key,
        kind=ShopKind.SPARE,
        name="Kochi Spares",
        phone="9000000002",
        address="MG Road, Kochi",
    )

    assert shop.pk == key
    assert shop.workshop == workshop
    assert as_saved(shop) == ("Kochi Spares", "9000000002", "MG Road, Kochi", True)


def test_shop_4_a_new_shop_is_tidied_with_no_form_in_front(workshop):
    shop = add_shop(
        workshop, uuid.uuid7(), kind=ShopKind.SPARE, name="  kochi   spares ", phone=" 9000000002 "
    )

    assert as_saved(shop) == ("kochi spares", "9000000002", "", True)


def test_shop_6_a_repeat_adds_one_shop_and_gets_the_one_saved_first(workshop):
    key = uuid.uuid7()
    add_shop(workshop, key, kind=ShopKind.SPARE, name="Kochi Spares")

    repeat = add_shop(workshop, key, kind=ShopKind.SPARE, name="Typed Again")

    assert (repeat.pk, repeat.name) == (key, "Kochi Spares")
    assert shops_in(workshop).count() == 1


@pytest.mark.parametrize(
    "second",
    [
        pytest.param("kochi spares", id="other capitals"),
        pytest.param("Kochi   Spares", id="a double space"),
        pytest.param("Kochi Spares​", id="a mark copied text carries"),
    ],
)
def test_shop_5_a_taken_name_is_refused_with_a_new_key(workshop, second):
    add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name="Kochi Spares")

    with pytest.raises(ValidationError, match="already on the list"):
        add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name=second)

    assert shops_in(workshop).count() == 1


@pytest.mark.parametrize(
    ("one_way", "another"),
    [
        pytest.param("Caf\u00e9 Parts", "Cafe\u0301 Parts", id="an accent"),
        pytest.param(
            "\u0d15\u0d4a\u0d32\u0d4d\u0d32\u0d02",
            "\u0d15\u0d46\u0d3e\u0d32\u0d4d\u0d32\u0d02",
            id="Malayalam",
        ),
    ],
)
def test_shop_5_a_name_that_looks_the_same_is_taken_however_its_letters_are_stored(
    workshop, one_way, another
):
    # One device stores the letter as one character, another as two. Both look the same.
    assert one_way != another
    add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name=another)

    with pytest.raises(ValidationError, match="already on the list"):
        add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name=one_way)


def test_shop_5_two_people_typing_one_name_at_once_get_the_same_answer(workshop, monkeypatch):
    # The name was free when it was checked, then another person took it. The answer is the
    # plain refusal, not a server error page.
    add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name="Kochi Spares")
    monkeypatch.setattr(Shop, "full_clean", lambda *args, **kwargs: None)

    with pytest.raises(ValidationError) as refused:
        add_shop(workshop, uuid.uuid7(), kind=ShopKind.SPARE, name="Kochi Spares")

    assert refused.value.messages == [NAME_TAKEN]
    # The refused save left the test's own transaction working.
    assert shops_in(workshop).count() == 1


def test_shop_3_a_key_taken_in_another_workshop_is_not_found_and_changes_nothing(workshop):
    theirs = ShopFactory(name="Theirs")

    with pytest.raises(Http404):
        add_shop(workshop, theirs.pk, kind=ShopKind.SPARE, name="Ours")

    assert not shops_in(workshop).exists()
    assert as_saved(theirs)[0] == "Theirs"


# Changing.


def test_shop_7_a_change_keeps_the_same_record(workshop):
    shop = ShopFactory(workshop=workshop, name="Old Name")

    changed = change_shop(
        workshop,
        shop.pk,
        changes={"name": "New Name", "phone": "9000000002", "address": "Kottakkal"},
    )

    assert changed.pk == shop.pk
    assert as_saved(shop) == ("New Name", "9000000002", "Kottakkal", True)
    assert shops_in(workshop).count() == 1


def test_shop_7_two_people_changing_different_boxes_never_undo_each_other(workshop):
    # Both opened the card, then each saved their own change.
    shop = ShopFactory(workshop=workshop, name="Kochi Spares", phone="9000000002")

    change_shop(workshop, shop.pk, changes={"name": "Kochi Auto Spares"})
    change_shop(workshop, shop.pk, changes={"phone": "9000000003"})

    assert as_saved(shop)[:2] == ("Kochi Auto Spares", "9000000003")


def test_shop_7_a_repeat_saves_the_same_values_again(workshop):
    shop = ShopFactory(workshop=workshop, name="Old Name")

    for _ in range(2):
        change_shop(workshop, shop.pk, changes={"name": "New Name"})

    assert as_saved(shop)[0] == "New Name"


def test_shop_4_a_change_is_tidied_with_no_form_in_front(workshop):
    shop = ShopFactory(workshop=workshop)

    change_shop(workshop, shop.pk, changes={"name": " new   name ", "address": " MG  Road "})

    assert as_saved(shop) == ("new name", "", "MG Road", True)


def test_shop_5_a_shop_can_fix_the_capitals_of_its_own_name(workshop):
    shop = ShopFactory(workshop=workshop, name="kochi spares")

    change_shop(workshop, shop.pk, changes={"name": "Kochi Spares"})

    assert as_saved(shop)[0] == "Kochi Spares"


def test_shop_5_a_change_to_a_taken_name_is_refused_and_changes_nothing(workshop):
    ShopFactory(workshop=workshop, name="Kochi Spares", is_active=False)
    shop = ShopFactory(workshop=workshop, name="Euro Spares")

    with pytest.raises(ValidationError, match="already on the list"):
        change_shop(workshop, shop.pk, changes={"name": "kochi spares", "phone": "9000000002"})

    assert as_saved(shop) == ("Euro Spares", "", "", True)


def test_shop_5_a_change_racing_for_one_name_gets_the_same_answer(workshop, monkeypatch):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    shop = ShopFactory(workshop=workshop, name="Euro Spares")
    monkeypatch.setattr(Shop, "full_clean", lambda *args, **kwargs: None)

    with pytest.raises(ValidationError) as refused:
        change_shop(workshop, shop.pk, changes={"name": "Kochi Spares"})

    assert refused.value.messages == [NAME_TAKEN]
    assert as_saved(shop)[0] == "Euro Spares"


def test_a_change_checks_every_rule_before_it_saves(workshop):
    # A service called with no form in front of it gets the plain refusal of the rule it broke,
    # not the database's.
    shop = ShopFactory(workshop=workshop)

    with pytest.raises(ValidationError) as refused:
        change_shop(workshop, shop.pk, changes={"phone": "9" * 21})

    assert list(refused.value.message_dict) == ["phone"]


def test_shop_12_a_turned_off_shop_is_not_changed(workshop):
    shop = ShopFactory(workshop=workshop, name="Kochi Spares", is_active=False)

    with pytest.raises(ShopTurnedOff) as refused:
        change_shop(workshop, shop.pk, changes={"name": "New Name"})

    assert refused.value.shop == shop
    assert as_saved(shop) == ("Kochi Spares", "", "", False)


# Turning off and on.


def test_shop_9_turning_off_keeps_the_record_and_turn_on_brings_it_back(workshop):
    shop = ShopFactory(workshop=workshop, name="Kochi Spares", phone="9000000002")

    assert turn_off(workshop, shop.pk).is_active is False
    assert as_saved(shop) == ("Kochi Spares", "9000000002", "", False)

    assert turn_on(workshop, shop.pk).is_active is True
    assert as_saved(shop) == ("Kochi Spares", "9000000002", "", True)


@pytest.mark.parametrize(("turn", "ends"), [(turn_off, False), (turn_on, True)])
def test_shop_11_a_repeat_ends_the_way_it_was_tapped_and_writes_nothing(
    workshop, django_assert_num_queries, turn, ends
):
    shop = ShopFactory(workshop=workshop, is_active=not ends)
    turn(workshop, shop.pk)

    # The savepoint, the locked read, and its release: no write.
    with django_assert_num_queries(3):
        turn(workshop, shop.pk)

    assert as_saved(shop)[3] is ends


#: Every change to a saved shop, with the state it is made in.
CHANGES = [
    pytest.param(turn_off, True, id="turn off"),
    pytest.param(turn_on, False, id="turn on"),
    pytest.param(
        lambda workshop, key: change_shop(workshop, key, changes={"name": "Changed"}),
        True,
        id="edit",
    ),
]


@pytest.mark.parametrize(("change", "is_active"), CHANGES)
def test_a_change_to_a_saved_shop_locks_its_row(workshop, change, is_active):
    # CONTRIBUTING.md: a change to a saved record runs in one locked transaction.
    shop = ShopFactory(workshop=workshop, is_active=is_active)

    with CaptureQueriesContext(connection) as queries:
        change(workshop, shop.pk)

    assert [q["sql"] for q in queries.captured_queries if "FOR UPDATE" in q["sql"]]


@pytest.mark.parametrize(("change", "is_active"), CHANGES)
def test_shop_3_a_shop_of_another_workshop_is_not_found_and_stays_as_it_was(
    workshop, change, is_active
):
    theirs = ShopFactory(name="Theirs", is_active=is_active)

    with pytest.raises(Http404):
        change(workshop, theirs.pk)

    assert as_saved(theirs) == ("Theirs", "", "", is_active)
