"""What the Spare shops list and a shop's page read (apps/suppliers/selectors.py)."""

import uuid

import pytest
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext

from apps.suppliers.selectors import saved_shop, shop_of, spare_shops_for
from apps.suppliers.tests.factories import ShopFactory
from apps.workshops.tests.factories import WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


def names(shops):
    return [shop.name for shop in shops]


def test_shop_16_shops_with_nothing_bought_come_by_name_whatever_the_capitals(workshop):
    for name in ["star motors", "Euro Spares", "bosch Kochi"]:
        ShopFactory(workshop=workshop, name=name)

    turned_on, turned_off = spare_shops_for(workshop)

    assert names(turned_on) == ["bosch Kochi", "Euro Spares", "star motors"]
    assert turned_off == []


def test_shop_13_the_turned_off_shops_come_apart_by_name_too(workshop):
    ShopFactory(workshop=workshop, name="Euro Spares")
    ShopFactory(workshop=workshop, name="old highway", is_active=False)
    ShopFactory(workshop=workshop, name="City Electricals", is_active=False)

    turned_on, turned_off = spare_shops_for(workshop)

    assert names(turned_on) == ["Euro Spares"]
    assert names(turned_off) == ["City Electricals", "old highway"]


def test_shop_16_the_order_does_not_depend_on_the_servers_own_language_setting(workshop):
    # This server's setting may already ignore capitals, and another server's may not, so the
    # query itself must ask.
    with CaptureQueriesContext(connection) as queries:
        spare_shops_for(workshop)

    (sql,) = [query["sql"] for query in queries.captured_queries]
    assert 'ORDER BY LOWER("suppliers_shop"."name")' in sql


def test_shop_3_the_list_shows_only_this_workshops_shops(workshop):
    ShopFactory(workshop=workshop, name="Ours")
    ShopFactory(name="Theirs")
    ShopFactory(name="Theirs, turned off", is_active=False)

    assert [names(shops) for shops in spare_shops_for(workshop)] == [["Ours"], []]


@pytest.mark.parametrize("is_active", [True, False])
def test_shop_12_a_shop_is_found_turned_on_or_off(workshop, is_active):
    shop = ShopFactory(workshop=workshop, is_active=is_active)

    assert shop_of(workshop, shop.pk) == shop
    assert saved_shop(workshop, shop.pk) == shop


@pytest.mark.parametrize("make", [lambda: ShopFactory().pk, uuid.uuid7])
def test_shop_3_any_other_shop_is_not_found(workshop, make):
    key = make()

    with pytest.raises(Http404):
        shop_of(workshop, key)
    assert saved_shop(workshop, key) is None
