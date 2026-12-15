"""What PostgreSQL holds for a shop (docs/rules/shops.md)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction

from apps.suppliers.models import Shop
from apps.suppliers.tests.factories import ShopFactory
from apps.workshops.tests.factories import WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("second", ["Kochi Spares", "kochi spares", "KOCHI SPARES"])
def test_shop_5_postgresql_refuses_a_second_copy_of_a_name_whatever_the_capitals(second):
    first = ShopFactory(name="Kochi Spares")

    with pytest.raises(IntegrityError, match="shop_name_once"), transaction.atomic():
        ShopFactory(workshop=first.workshop, name=second)


def test_shop_5_a_turned_off_shops_name_still_counts():
    first = ShopFactory(name="Kochi Spares", is_active=False)

    with pytest.raises(IntegrityError, match="shop_name_once"), transaction.atomic():
        ShopFactory(workshop=first.workshop, name="Kochi Spares")


def test_shop_5_another_workshop_may_have_a_shop_of_the_same_name():
    ShopFactory(name="Kochi Spares")
    ShopFactory(name="Kochi Spares")

    connection.check_constraints()
    assert Shop.objects.filter(name="Kochi Spares").count() == 2


def test_shop_5_the_check_before_saving_says_it_in_plain_words_and_what_to_do():
    first = ShopFactory(name="Kochi Spares", is_active=False)
    second = ShopFactory.build(workshop=first.workshop, name="kochi spares")

    with pytest.raises(ValidationError) as refused:
        second.full_clean()

    assert refused.value.messages == [
        "A shop with this name is already on the list. If it is turned off, turn it on again."
    ]


@pytest.mark.parametrize("name", ["", "   "])
def test_shop_4_postgresql_refuses_a_name_with_nothing_in_it(name):
    with pytest.raises(IntegrityError, match="shop_name_given"), transaction.atomic():
        ShopFactory(name=name)


@pytest.mark.parametrize(("box", "most"), [("name", 150), ("phone", 20), ("address", 300)])
def test_shop_4_each_box_stops_at_its_length(box, most):
    workshop = WorkshopFactory()
    ShopFactory.build(workshop=workshop, **{box: "9" * most}).full_clean()

    with pytest.raises(ValidationError) as refused:
        ShopFactory.build(workshop=workshop, **{box: "9" * (most + 1)}).full_clean()

    assert list(refused.value.message_dict) == [box]


def test_shop_4_the_phone_and_the_address_may_be_empty():
    shop = ShopFactory.build(workshop=WorkshopFactory())

    shop.full_clean()

    assert (shop.phone, shop.address) == ("", "")


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        pytest.param("  Kochi   Spares ", "Kochi Spares", id="spaces at the ends and double"),
        pytest.param("kochi spares", "kochi spares", id="no capital is added"),
        pytest.param("MRF Tyres", "MRF Tyres", id="its own capitals stay"),
        pytest.param("‎Kochi Spares​", "Kochi Spares", id="marks copied text carries"),
        pytest.param("കൊച്ചി സ്പെയേഴ്സ്", "കൊച്ചി സ്പെയേഴ്സ്", id="Malayalam"),
    ],
)
def test_shop_4_every_box_is_tidied_and_its_capitals_stay_as_typed(typed, kept):
    shop = Shop(name=typed, phone=typed, address=typed)

    shop.clean()

    assert (shop.name, shop.phone, shop.address) == (kept, kept, kept)


def test_shop_6_a_new_shop_starts_turned_on_even_for_a_row_added_outside_django():
    assert ShopFactory().is_active is True
    assert Shop._meta.get_field("is_active").db_default is True


def test_a_shop_reads_as_its_name():
    assert str(Shop(name="Kochi Spares")) == "Kochi Spares"
