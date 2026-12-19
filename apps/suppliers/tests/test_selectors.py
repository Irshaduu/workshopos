"""What the Spare shops list, a shop's page and Parts in hand read (apps/suppliers/selectors.py)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.core.periods import Period, chosen_period
from apps.suppliers.models import ShopKind
from apps.suppliers.selectors import (
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    SeenBy,
    ShopMoney,
    asked_with,
    history_of,
    money_of,
    parts_in_hand_for,
    saved_part,
    saved_shop,
    shop_of,
    shops_for,
    shops_to_choose,
    to_pay_everywhere,
)
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory
from apps.workshops.models import Branch
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return Branch.objects.for_workshop(workshop).first()


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, name="Bosch Kochi")


def a_part(shop, price=None, **values):
    price = None if price is None else Decimal(price)
    return ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=price, **values)


def names(shops):
    return [row.shop.name for row in shops]


def ago(days):
    return timezone.localdate() - timedelta(days=days)


# One shop.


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


def test_shop_14_only_shops_turned_on_are_offered_by_name(workshop):
    for name in ["star motors", "Euro Spares"]:
        ShopFactory(workshop=workshop, name=name)
    ShopFactory(workshop=workshop, name="Old Highway", is_active=False)
    ShopFactory(name="Theirs")

    assert [shop.name for shop in shops_to_choose(workshop)] == ["Euro Spares", "star motors"]


# What is to pay.


def test_shop_40_what_is_to_pay_is_the_amounts_of_every_part(workshop, branch, shop):
    a_part(shop, "3400", quantity=4, ordered_on=ago(400))
    a_part(shop, "850", quantity=Decimal("6.5"), ordered_on=ago(2))
    # Free, on the way, and not priced: none of them adds anything (SHOP-22).
    a_part(shop, "0")
    a_part(shop, "100", received_on=None, ordered_on=ago(1))
    a_part(shop)

    money = money_of(workshop, branch, shop)

    assert (money.items, money.not_priced) == (5, 1)
    assert money.purchased == money.to_pay == Decimal("19225.00")
    assert money.last_bought == timezone.localdate()


def test_shop_40_a_shop_with_nothing_bought_has_nothing_to_pay(workshop, branch, shop):
    assert money_of(workshop, branch, shop) == ShopMoney()
    assert ShopMoney().to_pay == 0


def test_shop_42_the_list_and_the_shops_page_show_one_number(workshop, branch, shop):
    for price in ("0.05", "1250.50", None, "99999.99"):
        a_part(shop, price, quantity=Decimal("2.5"))

    (row,) = shops_for(workshop, branch, ShopKind.SPARE).turned_on

    assert row.money == money_of(workshop, branch, shop)
    assert row.money.to_pay == sum(
        part.amount for part in (r for r in parts(shop) if r.amount is not None)
    )


def parts(shop):
    return [row.part for row in parts_in_hand_for(shop.workshop, first(shop)).shops[0].rows]


def first(shop):
    return Branch.objects.for_workshop(shop.workshop).first()


def test_shop_3_another_branchs_parts_are_its_own_but_turn_off_counts_them_all(
    workshop, branch, shop
):
    there = BranchFactory(workshop=workshop)
    a_part(shop, "100")
    a_part(shop, "900", branch=there)

    assert money_of(workshop, branch, shop).to_pay == 100
    assert money_of(workshop, there, shop).to_pay == 900
    assert to_pay_everywhere(workshop, shop) == 1000


# The Spare shops list.


def test_shop_16_the_shops_last_bought_from_come_first_then_those_with_nothing_by_name(
    workshop, branch
):
    for name, days in [
        ("Bosch", 9),
        ("star motors", 2),
        ("Euro", 2),
        ("lubes", None),
        ("ABC", None),
    ]:
        shop = ShopFactory(workshop=workshop, name=name)
        if days is not None:
            a_part(shop, "100", ordered_on=ago(days))
            a_part(shop, "100", ordered_on=ago(days + 30))

    listed = shops_for(workshop, branch, ShopKind.SPARE)

    # Of one day by name, whatever the capitals.
    assert names(listed.turned_on) == ["Euro", "star motors", "Bosch", "ABC", "lubes"]
    assert listed.turned_off == []


def test_shop_13_the_turned_off_shops_come_apart_by_name(workshop, branch):
    ShopFactory(workshop=workshop, name="Euro Spares")
    old = ShopFactory(workshop=workshop, name="old highway", is_active=False)
    a_part(old, None)
    ShopFactory(workshop=workshop, name="City Electricals", is_active=False)

    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert names(listed.turned_on) == ["Euro Spares"]
    assert names(listed.turned_off) == ["City Electricals", "old highway"]


def test_shop_16_the_order_does_not_depend_on_the_servers_own_language_setting(workshop, branch):
    # This server's setting may already ignore capitals, and another server's may not, so the
    # query itself must ask.
    with CaptureQueriesContext(connection) as queries:
        shops_for(workshop, branch, ShopKind.SPARE)

    assert 'ORDER BY LOWER("suppliers_shop"."name")' in queries.captured_queries[-1]["sql"]


def test_shop_15_what_is_to_pay_to_every_shop_is_added_up_with_how_many_shops(workshop, branch):
    for amounts in (["22150"], ["8400", "100"], [None], []):
        shop = ShopFactory(workshop=workshop)
        for amount in amounts:
            a_part(shop, amount)

    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert (listed.to_pay, listed.shops_to_pay) == (30650, 2)


def test_shop_15_with_nothing_to_pay_the_total_is_nothing(workshop, branch, shop):
    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert (listed.to_pay, listed.shops_to_pay) == (0, 0)


def test_shop_3_the_list_shows_only_this_workshops_shops_and_parts(workshop, branch, shop):
    a_part(ShopFactory(name="Theirs"), "700")

    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert names(listed.turned_on) == ["Bosch Kochi"]
    assert listed.to_pay == 0


# The purchase history.


def asked(period=SHOP_FIRST_PERIOD, *, by=SeenBy.ORDERED, page=1, first=None, last=None):
    chosen = chosen_period(
        period,
        timezone.localdate(),
        offered=SHOP_PERIODS,
        first_period=SHOP_FIRST_PERIOD,
        first=first,
        last=last,
    )
    return HistoryAsk(chosen, by, page)


def read_history(workshop, branch, shop, ask):
    """A shop's history as its page reads it, with what its payments and discounts cover."""
    return history_of(workshop, branch, shop, ask, money_of(workshop, branch, shop).covered)


def days_of(history):
    """The history, shorter to read: each day with the names and the numbers under it."""
    return [(day.day, [(row.number, row.part.name) for row in day.rows]) for day in history.days]


def test_shop_46_the_history_shows_each_part_under_the_day_it_was_ordered_newest_first(
    workshop, branch, shop
):
    a_part(shop, "100", name="Old", ordered_on=ago(3))
    a_part(shop, "100", name="First today")
    a_part(shop, None, name="Second today")

    history = read_history(workshop, branch, shop, asked(Period.ALL_TIME))

    assert history.count == 3
    assert days_of(history) == [
        (timezone.localdate(), [(1, "Second today"), (2, "First today")]),
        (ago(3), [(3, "Old")]),
    ]


def test_shop_28_seen_by_received_the_parts_on_the_way_come_first_in_every_period(
    workshop, branch, shop
):
    a_part(shop, name="Came today", ordered_on=ago(9), received_on=ago(0))
    a_part(shop, name="Came long ago", ordered_on=ago(800), received_on=ago(790))
    a_part(shop, name="On the way since long", ordered_on=ago(800), received_on=None)
    a_part(shop, name="On the way", ordered_on=ago(1), received_on=None)

    history = read_history(workshop, branch, shop, asked(Period.TODAY, by=SeenBy.RECEIVED))

    assert history.count == 3
    assert days_of(history) == [
        (None, [(1, "On the way"), (2, "On the way since long")]),
        (timezone.localdate(), [(3, "Came today")]),
    ]


def test_shop_28_the_period_reads_the_day_the_history_is_seen_by(workshop, branch, shop):
    # Ordered last year, received this year.
    a_part(shop, name="Over new year", ordered_on=date(2025, 12, 30), received_on=date(2026, 1, 2))
    in_2025 = {"first": date(2025, 1, 1), "last": date(2025, 12, 31)}
    in_2026 = {"first": date(2026, 1, 1), "last": date(2026, 1, 31)}

    def count(by, **days):
        return read_history(workshop, branch, shop, asked(Period.CUSTOM, by=by, **days)).count

    assert (count(SeenBy.ORDERED, **in_2025), count(SeenBy.ORDERED, **in_2026)) == (1, 0)
    assert (count(SeenBy.RECEIVED, **in_2025), count(SeenBy.RECEIVED, **in_2026)) == (0, 1)


def test_shop_45_a_period_counts_both_its_days_and_never_moves_the_figures(workshop, branch, shop):
    for days in (0, 1, 2, 3):
        a_part(shop, "100", ordered_on=ago(days))

    history = read_history(workshop, branch, shop, asked(Period.CUSTOM, first=ago(2), last=ago(1)))

    assert history.count == 2
    assert money_of(workshop, branch, shop).to_pay == 400


def test_shop_46_the_history_has_45_parts_to_a_page_each_page_numbered_from_1(
    workshop, branch, shop
):
    ShopPartFactory.create_batch(46, workshop=workshop, shop=shop)

    first_page = read_history(workshop, branch, shop, asked())
    second = read_history(workshop, branch, shop, asked(page=2))

    assert (first_page.count, first_page.pages, first_page.asked.page) == (46, 2, 1)
    assert [row.number for day in first_page.days for row in day.rows] == list(range(1, 46))
    assert (first_page.previous_query, first_page.next_query) == (None, "?page=2")
    assert [row.number for day in second.days for row in day.rows] == [1]
    assert (second.previous_query, second.next_query) == ("", None)


def test_shop_46_a_page_past_the_end_shows_the_last_and_keeps_its_own_number(
    workshop, branch, shop
):
    a_part(shop)

    history = read_history(workshop, branch, shop, asked(page="99"))

    assert (history.asked.page, history.asked.query) == (1, "")


def test_shop_38_the_history_is_asked_on_the_page_that_holds_a_part(workshop, branch, shop):
    for days in range(50):
        a_part(shop, ordered_on=ago(days), received_on=None)
    newest, oldest = a_part(shop), a_part(shop, ordered_on=ago(700))

    def page_with(part, *period, **keys):
        return asked_with(workshop, branch, shop, asked(*period, **keys), part).page

    assert page_with(newest, Period.ALL_TIME, page=2) == 1
    assert page_with(oldest, Period.ALL_TIME) == 2
    # Seen by the day received, the 50 parts on the way come first.
    assert page_with(newest, Period.ALL_TIME, by=SeenBy.RECEIVED) == 2
    # On none of the period's pages, so the page stays as it was asked.
    assert page_with(oldest, Period.TODAY, page=3) == 3


def test_shop_3_the_history_shows_only_this_shops_parts_in_this_branch(workshop, branch, shop):
    a_part(ShopFactory(workshop=workshop))
    a_part(shop, branch=BranchFactory(workshop=workshop))
    ShopPartFactory()

    assert read_history(workshop, branch, shop, asked(Period.ALL_TIME)).count == 0


def test_shop_28_and_45_the_address_keeps_the_period_the_switch_and_the_page():
    plain = asked()
    other = asked(Period.LAST_YEAR, by=SeenBy.RECEIVED, page=3)

    # The page it opens on has a bare address (PERIOD-13).
    assert (plain.query, plain.received_query) == ("", "?by=received")
    assert other.query == "?period=last_year&by=received&page=3"
    # The switch goes back to the first page, and the pages keep both.
    assert other.ordered_query == "?period=last_year"
    assert other.previous_query == "?period=last_year&by=received&page=2"
    assert other.next_query == "?period=last_year&by=received&page=4"
    assert (plain.period_keep, other.period_keep) == ({}, {"by": "received"})


def test_shop_33_every_row_opens_its_cards_with_keys_of_its_own(workshop, branch, shop):
    a_part(shop)
    a_part(shop)

    rows = [row for day in read_history(workshop, branch, shop, asked()).days for row in day.rows]

    keys = {key for row in rows for key in (row.change_key, row.delete_key)}
    assert len(keys) == 4
    assert {key.version for key in keys} == {7}


# Parts in hand.


def test_shop_35_parts_in_hand_are_by_shop_by_name_each_the_newest_ordered_first(workshop, branch):
    star = ShopFactory(workshop=workshop, name="star motors")
    euro = ShopFactory(workshop=workshop, name="Euro Spares", is_active=False)
    ShopFactory(workshop=workshop, name="Nothing in hand")
    a_part(star, name="Filter", ordered_on=ago(5))
    a_part(euro, name="Horn", ordered_on=ago(9))
    a_part(star, name="Belt", ordered_on=ago(1), received_on=None)

    in_hand = parts_in_hand_for(workshop, branch)

    # A turned-off shop's parts still show (SHOP-14).
    assert [(card.shop.name, [row.part.name for row in card.rows]) for card in in_hand.shops] == [
        ("Euro Spares", ["Horn"]),
        ("star motors", ["Belt", "Filter"]),
    ]


def test_shop_36_the_head_counts_them_adds_their_amounts_and_says_how_many_are_not_priced(
    workshop, branch, shop
):
    for price in ("690", None, "480", None, "0"):
        a_part(shop, price, quantity=2)

    in_hand = parts_in_hand_for(workshop, branch)

    assert (in_hand.count, in_hand.total, in_hand.not_priced) == (5, 2340, 2)


def test_shop_3_parts_in_hand_are_this_branchs(workshop, branch, shop):
    a_part(shop, branch=BranchFactory(workshop=workshop))
    ShopPartFactory()

    in_hand = parts_in_hand_for(workshop, branch)

    assert (in_hand.shops, in_hand.count, in_hand.total) == ([], 0, 0)


def test_shop_33_a_saved_part_is_found_by_its_key_in_its_branch(workshop, branch, shop):
    part = a_part(shop)

    assert saved_part(workshop, branch, part.pk) == part
    assert saved_part(workshop, BranchFactory(workshop=workshop), part.pk) is None
    assert saved_part(workshop, branch, ShopPartFactory().pk) is None


@pytest.mark.parametrize(
    ("read", "queries"),
    [
        pytest.param(lambda w, b, s: shops_for(w, b, ShopKind.SPARE), 5, id="the list"),
        pytest.param(lambda w, b, s: money_of(w, b, s), 4, id="a shop's figures"),
        pytest.param(lambda w, b, s: history_of(w, b, s, asked(), 0), 3, id="its history"),
        pytest.param(lambda w, b, s: parts_in_hand_for(w, b), 1, id="parts in hand"),
    ],
)
def test_each_page_reads_its_parts_in_as_few_queries_as_it_can(
    workshop, branch, shop, django_assert_num_queries, read, queries
):
    for _ in range(3):
        a_part(shop, "100")

    with django_assert_num_queries(queries):
        read(workshop, branch, shop)
