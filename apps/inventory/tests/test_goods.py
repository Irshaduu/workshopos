"""Goods that come in with a purchase, as the shelf sees them (apps/inventory/services.py and
selectors.py, docs/rules/stock.md): where they stand among the counts, what the shelf would then
say, and what names a movement."""

import uuid
from dataclasses import replace
from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.inventory import selectors
from apps.inventory.models import WHOLE_PIECES, MovementKind, StockMovement, Unit
from apps.inventory.selectors import (
    Placed,
    Source,
    last_counts_on,
    products_found,
    right_after,
    shelf_of,
    shelves_then,
    start_of,
    stock_history_of,
)
from apps.inventory.services import GoodsIn, ProductTurnedOff, lock_products, set_goods
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory, first_branch

D = Decimal


@pytest.fixture
def workshop(db):
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return first_branch(StockMovement(workshop=workshop))


@pytest.fixture
def by(db):
    return UserFactory()


@pytest.fixture
def oil(workshop):
    engine_oil = CategoryFactory(workshop=workshop, name="Engine oil")
    return ProductFactory(workshop=workshop, category=engine_oil, name="5W-30 Castrol Edge")


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def at(days_ago, hour):
    return timezone.make_aware(datetime.combine(ago(days_ago), time(hour)))


def counted(product, quantity, days_ago, hour=18, **more):
    return StockMovementFactory(
        counted=True,
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        happened_at=at(days_ago, hour),
        **more,
    )


def goods(product, quantity, days_ago=0, cost="1000", key=None, happened_at=None):
    return GoodsIn(
        key or uuid.uuid7(),
        product.pk,
        D(quantity),
        happened_at or start_of(ago(days_ago)),
        D(cost),
    )


def set_to(branch, by, *some, saved=()):
    """Makes these goods what came in, as a purchase's service does: locked first, in one
    transaction."""
    workshop = branch.workshop
    with transaction.atomic():
        keys = {one.product for one in some} | {movement.product_id for movement in saved}
        products = lock_products(workshop, keys)
        set_goods(workshop, branch, by, products=products, saved=saved, goods=some)
    return list(StockMovement.objects.for_workshop(workshop).for_branch(branch).order_by("pk"))


# Where goods stand (STOCK-46).


def test_stock_46_goods_stand_at_the_start_of_their_day_india_time(workshop, branch, by, oil):
    (movement,) = set_to(branch, by, goods(oil, "10", days_ago=3, cost="11800"))

    assert timezone.localtime(movement.happened_at).time() == time(0)
    assert timezone.localdate(movement.happened_at) == ago(3)
    assert (movement.kind, movement.quantity, movement.cost) == (MovementKind.CAME_IN, 10, 11800)
    assert (movement.typed_by, movement.said, movement.count_key, movement.reason) == (
        by,
        None,
        None,
        "",
    )


def test_stock_10_goods_before_a_count_move_no_number_and_right_after_it_they_do(
    workshop, branch, by, oil
):
    count = counted(oil, "12", days_ago=1)

    set_to(branch, by, goods(oil, "10", days_ago=1))
    assert shelf_of(workshop, branch, oil).number == 12

    set_to(branch, by, goods(oil, "10", happened_at=right_after(count.happened_at)))
    assert shelf_of(workshop, branch, oil).number == 22


def test_stock_11_the_last_count_of_that_day_is_the_one_asked_about(workshop, branch, oil):
    other = ProductFactory(workshop=workshop)
    counted(oil, "5", days_ago=1, hour=9)
    last = counted(oil, "4", days_ago=1, hour=17)
    counted(oil, "3", days_ago=0, hour=1)
    counted(oil, "9", days_ago=1, branch=BranchFactory(workshop=workshop))
    counted(other, "7", days_ago=2)

    found = last_counts_on(workshop, branch, [oil.pk, other.pk], ago(1))

    assert found == {oil.pk: last.happened_at}


# Changing what came in.


def test_goods_are_changed_added_and_taken_away_to_be_just_what_the_purchase_says(
    workshop, branch, by, oil
):
    grease = ProductFactory(workshop=workshop, name="Grease")
    first, second = goods(oil, "10"), goods(grease, "2")
    saved = set_to(branch, by, first, second)
    typed_at = saved[0].typed_at
    someone_else = UserFactory()

    changed = replace(first, quantity=D("8"), cost=D("900"), happened_at=start_of(ago(5)))
    new = goods(grease, "3", days_ago=5)
    now = set_to(branch, someone_else, changed, new, saved=saved)

    assert [(one.pk, one.quantity, one.cost) for one in now] == [
        (first.key, 8, 900),
        (new.key, 3, 1000),
    ]
    assert all(timezone.localdate(one.happened_at) == ago(5) for one in now)
    # A changed movement keeps who typed it first, and when.
    assert (now[0].typed_by, now[0].typed_at) == (by, typed_at)
    assert shelf_of(workshop, branch, grease).number == 3


def test_with_no_goods_left_every_movement_of_the_purchase_is_gone(workshop, branch, by, oil):
    other = StockMovementFactory(workshop=workshop, product=oil)
    set_to(branch, by, goods(oil, "10"))
    saved = [StockMovement.objects.exclude(pk=other.pk).get()]

    assert set_to(branch, by, saved=saved) == [other]


def test_stock_4_a_piece_is_a_whole_number(workshop, branch, by):
    filters = ProductFactory(workshop=workshop, unit=Unit.PIECE)

    with pytest.raises(ValidationError) as refused:
        set_to(branch, by, goods(filters, "2.5"))

    assert refused.value.message_dict == {"quantity": [WHOLE_PIECES]}
    assert not StockMovement.objects.exists()


def test_stock_5_a_turned_off_products_shelf_stays_and_only_its_cost_may_change(
    workshop, branch, by, oil
):
    first = goods(oil, "10")
    saved = set_to(branch, by, first)
    StockMovementFactory(workshop=workshop, product=oil, used=True, quantity=D("10"))
    oil.is_active = False
    oil.save()

    for moved in (
        [replace(first, quantity=D("9"))],
        [replace(first, happened_at=start_of(ago(1)))],
        [],
        [first, goods(oil, "1")],
    ):
        with pytest.raises(ProductTurnedOff) as refused:
            set_to(branch, by, *moved, saved=saved)
        assert refused.value.product == oil
        assert shelf_of(workshop, branch, oil).number == 0

    set_to(branch, by, replace(first, cost=D("1250.50")), saved=saved)
    saved[0].refresh_from_db()
    assert (saved[0].quantity, saved[0].cost) == (10, D("1250.50"))


def test_goods_of_another_workshops_product_are_not_found(branch, by):
    with pytest.raises(Http404):
        set_to(branch, by, goods(ProductFactory(), "1"))


def test_goods_come_in_only_inside_their_purchases_transaction(workshop, branch, by, oil):
    class Outside:
        in_atomic_block = False

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("apps.inventory.services.transaction.get_connection", Outside)
        with pytest.raises(RuntimeError, match="inside the transaction"):
            set_goods(workshop, branch, by, products={}, saved=[], goods=[])


# What the shelf would then say (STOCK-27, STOCK-28, STOCK-48).


def placed(product, quantity, days_ago):
    return Placed(product.pk, D(quantity), start_of(ago(days_ago)))


def test_stock_27_goods_before_the_last_count_leave_the_number_and_those_after_it_join(
    workshop, branch, oil
):
    counted(oil, "12", days_ago=2)
    StockMovementFactory(workshop=workshop, product=oil, used=True, quantity=D("3"))
    grease = ProductFactory(workshop=workshop)

    then = shelves_then(
        workshop, branch, come=[placed(oil, "10", 3), placed(oil, "5", 1), placed(grease, "2", 3)]
    )

    assert (then[oil.pk].now, then[oil.pk].then) == (9, 14)
    assert (then[oil.pk].counted_on, then[oil.pk].shown_then) == (ago(2), "14 litres")
    # Never counted, so nothing holds it.
    assert (then[grease.pk].now, then[grease.pk].then, then[grease.pk].counted_at) == (0, 2, None)


def test_stock_28_what_goes_is_taken_off_only_where_no_count_holds_it(workshop, branch, by, oil):
    first, late = goods(oil, "10", days_ago=5), goods(oil, "4", days_ago=1)
    set_to(branch, by, first, late)
    counted(oil, "11", days_ago=3)

    then = shelves_then(workshop, branch, gone=[placed(oil, "10", 5), placed(oil, "4", 1)], come=[])

    assert (then[oil.pk].now, then[oil.pk].then) == (15, 11)


def test_stock_27_the_number_foretold_is_the_number_the_shelf_then_says(workshop, branch, by, oil):
    """Goods moved from after a count to before it, and back, with another quantity each time."""
    counted(oil, "12", days_ago=4)
    one = goods(oil, "10", days_ago=2)
    saved = set_to(branch, by, one)
    saved = [movement for movement in saved if movement.kind == MovementKind.CAME_IN]
    for quantity, days_ago in (("7", 6), ("9", 4), ("2.5", 3), ("2.5", 9)):
        gone = [Placed(oil.pk, saved[0].quantity, saved[0].happened_at)]
        moved = replace(one, quantity=D(quantity), happened_at=start_of(ago(days_ago)))
        come = [Placed(oil.pk, moved.quantity, moved.happened_at)]

        foretold = shelves_then(workshop, branch, gone=gone, come=come)[oil.pk].then
        set_to(branch, by, moved, saved=saved)
        saved[0].refresh_from_db()

        assert foretold == shelf_of(workshop, branch, oil).number


# Finding a product (STOCK-22).


def test_stock_22_a_product_is_found_by_every_word_of_its_name_or_its_category(workshop, oil):
    coolant = CategoryFactory(workshop=workshop, name="Coolant")
    pink = ProductFactory(workshop=workshop, category=coolant, name="Pink concentrate")
    ProductFactory(workshop=workshop, category=coolant, name="Pink old", is_active=False)
    ProductFactory(name="5W-30 of another workshop")

    def found(search):
        return products_found(workshop, search, 8).products

    assert found("castrol ENGINE") == [oil]
    assert found("pink") == [pink]
    assert found("pink oil") == []
    # As a shop's bill prints it (STOCK-53).
    for spelled in ("5W30", "5w-30", "5W 30"):
        assert found(spelled) == [oil]


@pytest.mark.parametrize("search", ["", "  ", "-"])
def test_stock_22_with_nothing_to_look_for_there_is_no_answer(workshop, oil, search):
    assert products_found(workshop, search, 8) is None


def test_stock_22_only_the_first_few_are_answered_by_category_and_name(workshop, oil):
    """And it knows when more match, so nobody takes an oil that is not shown for one that is not
    there."""
    for name in ("B", "c", "A"):
        ProductFactory(workshop=workshop, category=oil.category, name=f"Oil {name}")

    few, all_of_them = (products_found(workshop, "oil", most) for most in (3, 4))

    assert [one.name for one in few.products] == ["5W-30 Castrol Edge", "Oil A", "Oil B"]
    assert (few.has_more, len(all_of_them.products), all_of_them.has_more) == (True, 4, False)


# What names a movement (STOCK-13, ADR-0046).


def test_stock_13_each_app_names_its_own_movements_for_who_may_see_them(
    workshop, branch, by, oil, monkeypatch
):
    (came,) = set_to(branch, by, goods(oil, "10"))
    other = StockMovementFactory(workshop=workshop, product=oil)
    count = counted(oil, "20", days_ago=0, hour=0)
    asked = []

    def names(*ask):
        asked.append(ask)
        return {came.pk: Source("Malabar Lubes", "/somewhere/")}

    monkeypatch.setattr(selectors, "SOURCES", [names, lambda *ask: {}])

    rows = stock_history_of(workshop, branch, by, oil).rows

    assert {row.movement.pk: row.source for row in rows} == {
        came.pk: Source("Malabar Lubes", "/somewhere/"),
        other.pk: None,
        count.pk: None,
    }
    ((asked_workshop, asked_branch, asked_user, keys),) = asked
    assert (asked_workshop, asked_branch, asked_user) == (workshop, branch, by)
    assert set(keys) == {came.pk, other.pk, count.pk}


def test_stock_46_goods_at_the_very_moment_of_a_count_are_in_it(workshop, branch, oil):
    count = counted(oil, "12", 3)
    goods = Placed(oil.pk, D("2"), count.happened_at)

    shelf = shelves_then(workshop, branch, gone=[goods])[oil.pk]

    assert (shelf.holds(count.happened_at), shelf.then) == (True, 12)
    assert not shelf.holds(right_after(count.happened_at))


def test_stock_11_a_count_at_midnight_is_of_the_day_that_starts(workshop, branch, oil):
    midnight = start_of(ago(2))
    counted(oil, "12", 2, 0)

    assert last_counts_on(workshop, branch, [oil.pk], ago(3)) == {}
    assert last_counts_on(workshop, branch, [oil.pk], ago(2)) == {oil.pk: midnight}
