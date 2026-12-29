"""Changes of a product, its category and its number (apps/inventory/services.py,
docs/rules/stock.md)."""

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import QuerySet
from django.http import Http404
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.core.tests.postgresql import wait_for_a_lock
from apps.inventory.models import Category, MovementKind, Product, StockMovement, Unit
from apps.inventory.selectors import TypedCount, shelf_of
from apps.inventory.services import (
    CategoryThere,
    NumberMoved,
    ProductTurnedOff,
    SameName,
    StillOnTheShelf,
    add_product,
    change_category,
    change_product,
    count_stock,
    lock_products,
    turn_off,
    turn_on,
)
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
from apps.workshops.services import KeyUsed
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory, first_branch

D = Decimal
TAKEN = "This category already has a product with this name. If it is turned off, turn it on again."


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


def add(workshop, key=None, **values):
    right = {
        "category": "Engine oil",
        "name": "5W-30 Castrol Edge",
        "unit": Unit.LITRE,
        "usually_kept": D("20"),
    }
    return add_product(workshop, key or uuid.uuid7(), UserFactory(), **(right | values))


def change(workshop, key, **more):
    return change_product(workshop, key, UserFactory(), **more)


def products(workshop):
    return Product.objects.for_workshop(workshop)


# New product.


def test_stock_6_a_product_is_added_once_however_many_times_it_is_sent(workshop):
    key = uuid.uuid7()

    first, again = add(workshop, key), add(workshop, key)

    assert first == again == products(workshop).get()
    assert (first.pk, first.name, first.category.name) == (key, "5W-30 Castrol Edge", "Engine oil")
    assert (first.unit, first.usually_kept, first.is_active) == (Unit.LITRE, 20, True)


def test_stock_2_a_typed_category_is_the_one_there_is_whatever_the_capitals(workshop, oil):
    added = add(workshop, category=" engine  OIL ", name="0W-20 Mobil 1")

    assert added.category == oil.category
    assert oil.category.name == "Engine oil"
    assert Category.objects.for_workshop(workshop).count() == 1


def test_stock_2_a_category_nothing_is_in_takes_the_spelling_just_typed(workshop):
    """Nobody sees it, so its old spelling must not come back as a surprise."""
    CategoryFactory(workshop=workshop, name="engin OIL")

    assert add(workshop, category="Engin oil").category.name == "Engin oil"


def test_stock_3_a_name_its_category_has_is_refused_even_a_turned_off_products(workshop, oil):
    for again in (oil, ProductFactory(workshop=workshop, category=oil.category, is_active=False)):
        with pytest.raises(ValidationError) as refused:
            add(workshop, name=again.name.upper())
        assert refused.value.message_dict == {"name": [TAKEN]}
    assert products(workshop).count() == 2


def test_stock_3_a_name_in_another_category_asks_first(workshop, oil):
    """The asked card keeps nothing: not even its new category."""
    with pytest.raises(SameName) as asked:
        add(workshop, category="Gear oil")

    assert asked.value.product == oil
    assert list(Category.objects.for_workshop(workshop)) == [oil.category]

    # A yes about some other product is no yes to this one, like a name changed after the question.
    with pytest.raises(SameName):
        add(workshop, category="Gear oil", another=uuid.uuid7())
    added = add(workshop, category="Gear oil", another=oil.pk)
    assert (added.name, added.category.name) == (oil.name, "Gear oil")


@pytest.mark.parametrize(
    "spelled", ["5W30 Castrol Edge", "5w-30castrol EDGE", "5W 30 Castrol-Edge"]
)
@pytest.mark.parametrize("category", ["Engine oil", "Gear oil"])
def test_stock_3_a_name_that_only_looks_like_one_asks_in_its_own_category_too(
    workshop, oil, spelled, category
):
    """Each shop's bill prints a grade its own way, and one oil typed twice would split its number
    and its cost."""
    with pytest.raises(SameName) as asked:
        add(workshop, name=spelled, category=category)
    assert asked.value.product == oil
    assert products(workshop).count() == 1

    added = add(workshop, name=spelled, category=category, another=oil.pk)
    assert (added.name, added.category.name) == (spelled, category)


def test_stock_3_another_grade_asks_nothing(workshop, oil):
    assert add(workshop, name="5W-40 Castrol Edge").name == "5W-40 Castrol Edge"


@pytest.mark.parametrize(
    ("values", "box", "words"),
    [
        ({"category": " "}, "category", "Type a category."),
        ({"unit": ""}, "unit", "This field cannot be blank."),
        ({"unit": Unit.PIECE, "usually_kept": D("2.5")}, "usually_kept", "A piece is a whole"),
        ({"usually_kept": D(0)}, "usually_kept", "Type a quantity above zero."),
    ],
)
def test_stock_1_and_4_a_wrong_product_is_refused_and_leaves_nothing(workshop, values, box, words):
    with pytest.raises(ValidationError) as refused:
        add(workshop, **values)

    assert refused.value.message_dict[box][0].startswith(words)
    assert not Category.objects.for_workshop(workshop).exists()


def test_stock_6_a_key_of_another_workshop_is_not_found(workshop):
    theirs = ProductFactory()

    with pytest.raises(Http404):
        add(workshop, theirs.pk)


# Edit product, Turn off and Turn on.


def test_stock_54_only_what_this_person_changed_is_saved(workshop, oil):
    """Two people with one card open: each keeps what the other typed (ADR-0030)."""
    change(workshop, oil.pk, changes={"usually_kept": D("60")})
    change(workshop, oil.pk, changes={"name": "5W-30 Castrol"})

    oil.refresh_from_db()
    assert (oil.name, oil.usually_kept) == ("5W-30 Castrol", 60)


def test_stock_54_a_product_moves_to_another_category(workshop, oil):
    changed = change(workshop, oil.pk, changes={"category": "Gear oil"})

    assert changed.category.name == "Gear oil"
    oil.refresh_from_db()
    assert oil.category == changed.category


def test_stock_3_a_changed_name_asks_about_another_category_too(workshop, oil):
    wipers = CategoryFactory(workshop=workshop, name="Wiper blade")
    bosch = ProductFactory(workshop=workshop, category=wipers, name="Bosch")

    with pytest.raises(SameName) as asked:
        change(workshop, oil.pk, changes={"name": "bosch"})
    assert asked.value.product == bosch

    changed = change(workshop, oil.pk, changes={"name": "bosch"}, another=bosch.pk)
    assert changed.name == "bosch"


def test_stock_3_a_changed_name_asks_about_one_it_only_looks_like(workshop, oil):
    other = ProductFactory(workshop=workshop, category=oil.category, name="0W-20 Mobil 1")

    with pytest.raises(SameName) as asked:
        change(workshop, other.pk, changes={"name": "5W30 Castrol Edge"})
    assert asked.value.product == oil

    changed = change(workshop, other.pk, changes={"name": "5W30 Castrol Edge"}, another=oil.pk)
    assert changed.name == "5W30 Castrol Edge"
    # Asked about once, as it was typed: another change of it asks nothing more.
    assert change(workshop, other.pk, changes={"usually_kept": D("60")}).usually_kept == 60


def test_stock_3_a_products_own_name_in_other_capitals_asks_nothing(workshop, oil):
    changes = {"name": "5w-30 castrol edge"}

    assert change(workshop, oil.pk, changes=changes).name == "5w-30 castrol edge"
    assert (
        change(workshop, oil.pk, changes={"name": "5W30 Castrol Edge"}).name == "5W30 Castrol Edge"
    )
    # Nor when it moves to a new category in the same save.
    changes |= {"name": oil.name, "category": "Motor oil"}
    assert change(workshop, oil.pk, changes=changes).category.name == "Motor oil"


def test_stock_3_a_taken_name_is_refused_on_a_change(workshop, oil):
    other = ProductFactory(workshop=workshop, category=oil.category, name="0W-20 Mobil 1")

    with pytest.raises(ValidationError) as refused:
        change(workshop, other.pk, changes={"name": oil.name})

    assert refused.value.message_dict == {"name": [TAKEN]}


def test_stock_3_a_move_to_another_category_asks_only_when_that_one_has_the_name(workshop, oil):
    """Its name was asked about when it was typed. Two of one name in one category are still
    refused."""
    gear_oil = CategoryFactory(workshop=workshop, name="Gear oil")
    other = ProductFactory(workshop=workshop, category=gear_oil, name=oil.name.upper())

    with pytest.raises(ValidationError) as refused:
        change(workshop, other.pk, changes={"category": "engine oil"})
    assert refused.value.message_dict == {"name": [TAKEN]}

    changed = change(workshop, other.pk, changes={"category": "Axle oil"})
    assert changed.category.name == "Axle oil"


def test_stock_4_a_unit_changes_only_until_the_product_has_moved(workshop, oil):
    assert change(workshop, oil.pk, changes={"unit": Unit.PIECE}).unit == Unit.PIECE

    StockMovementFactory(workshop=workshop, product=oil)
    with pytest.raises(ValidationError) as refused:
        change(workshop, oil.pk, changes={"unit": Unit.LITRE})

    assert refused.value.message_dict == {
        "unit": ["Its unit is fixed now, because its stock has moved."]
    }
    # The same unit sent again is no change.
    assert change(workshop, oil.pk, changes={"unit": Unit.PIECE}).unit == Unit.PIECE


def test_stock_5_a_turned_off_product_changes_nothing_until_it_is_turned_on(workshop, oil):
    turn_off(workshop, oil.pk)

    with pytest.raises(ProductTurnedOff) as refused:
        change(workshop, oil.pk, changes={"name": "Other"})
    assert refused.value.product == oil

    turn_on(workshop, oil.pk)
    assert change(workshop, oil.pk, changes={"name": "Other"}).name == "Other"


@pytest.mark.parametrize("kind", ["came in", "used"])
def test_stock_5_a_product_is_turned_off_only_at_zero(workshop, branch, oil, kind):
    StockMovementFactory(workshop=workshop, product=oil, quantity=3, used=kind == "used")

    with pytest.raises(StillOnTheShelf) as refused:
        turn_off(workshop, oil.pk)

    assert [found.shelf.number for found in refused.value.branches] == [
        3 if kind == "came in" else -3
    ]
    oil.refresh_from_db()
    assert oil.is_active


def test_stock_5_another_branchs_shelf_keeps_it_turned_on_too(workshop, branch, oil):
    there = BranchFactory(workshop=workshop, name="Calicut")
    StockMovementFactory(workshop=workshop, branch=there, product=oil, quantity=3)

    with pytest.raises(StillOnTheShelf) as refused:
        turn_off(workshop, oil.pk)

    assert [found.branch for found in refused.value.branches] == [there]


def test_stock_5_turning_off_twice_changes_nothing_more(workshop, oil):
    assert not turn_off(workshop, oil.pk).is_active
    assert not turn_off(workshop, oil.pk).is_active
    assert turn_on(workshop, oil.pk).is_active
    assert turn_on(workshop, oil.pk).is_active


@pytest.mark.parametrize("turn", [turn_off, turn_on])
def test_a_product_of_another_workshop_is_never_changed(workshop, turn):
    with pytest.raises(Http404):
        turn(workshop, ProductFactory().pk)
    with pytest.raises(Http404):
        change(workshop, ProductFactory().pk, changes={"name": "Other"})


# Change a category.


def test_stock_2_a_new_name_is_every_products(workshop, oil):
    ProductFactory(workshop=workshop, category=oil.category, is_active=False)

    category, count = change_category(workshop, oil.category.pk, name=" Motor  oil ")

    assert (category, category.name, count) == (oil.category, "Motor oil", 2)


def test_stock_2_its_own_name_in_other_capitals_is_just_saved(workshop, oil):
    category, _count = change_category(workshop, oil.category.pk, name="ENGINE OIL")

    assert (category.pk, category.name) == (oil.category.pk, "ENGINE OIL")


def test_stock_2_a_name_that_is_there_asks_before_the_products_move(workshop, oil):
    typo = CategoryFactory(workshop=workshop, name="Engin oil")
    moving = ProductFactory.create_batch(3, workshop=workshop, category=typo)

    with pytest.raises(CategoryThere) as asked:
        change_category(workshop, typo.pk, name="engine oil")
    assert (asked.value.category, asked.value.products) == (oil.category, 3)
    assert products(workshop).filter(category=typo).count() == 3

    # A yes about some other category is no yes to this one.
    with pytest.raises(CategoryThere):
        change_category(workshop, typo.pk, name="engine oil", into=typo.pk)
    category, count = change_category(workshop, typo.pk, name="engine oil", into=oil.category.pk)

    assert (category, category.name, count) == (oil.category, "Engine oil", 3)
    for product in moving:
        product.refresh_from_db()
        assert product.category == oil.category


def test_stock_2_and_3_a_move_that_makes_two_of_one_name_is_refused_whole(workshop, oil):
    typo = CategoryFactory(workshop=workshop, name="Engin oil")
    for name in ("5w-30 CASTROL edge", "0W-20 Mobil 1"):
        ProductFactory(workshop=workshop, category=typo, name=name)

    with pytest.raises(ValidationError) as refused:
        change_category(workshop, typo.pk, name="Engine oil", into=oil.category.pk)

    assert refused.value.messages == [
        "Both categories have 5w-30 CASTROL edge. Change one name first, then move them."
    ]
    assert products(workshop).filter(category=typo).count() == 2


@pytest.mark.django_db(transaction=True)
def test_stock_2_and_3_a_name_added_there_during_the_move_is_refused_in_words(monkeypatch):
    """Another person adds it after this move read the names there, and before it moves its own."""
    workshop = WorkshopFactory()
    typo, right = (
        CategoryFactory(workshop=workshop, name=name) for name in ("Engin oil", "Engine oil")
    )
    moving = ProductFactory(workshop=workshop, category=typo, name="0W-20 Mobil 1")
    ProductFactory(workshop=workshop, category=right)
    move = QuerySet.update

    def add():
        try:
            ProductFactory(workshop=workshop, category=right, name="0w-20 MOBIL 1")
        finally:
            connection.close()

    def someone_adds_it_first(products, **values):
        monkeypatch.setattr(QuerySet, "update", move)
        thread = threading.Thread(target=add)
        thread.start()
        thread.join(timeout=20)
        assert not thread.is_alive(), "The move makes a product added to its category wait."
        return products.update(**values)

    monkeypatch.setattr(QuerySet, "update", someone_adds_it_first)
    with pytest.raises(ValidationError) as refused:
        change_category(workshop, typo.pk, name="Engine oil", into=right.pk)

    assert refused.value.messages == [
        "Both categories have 0W-20 Mobil 1. Change one name first, then move them."
    ]
    moving.refresh_from_db()
    assert moving.category == typo


def test_stock_2_a_name_only_an_empty_category_has_asks_nothing(workshop, oil):
    """That category shows nowhere, so a question about it would make no sense."""
    empty = CategoryFactory(workshop=workshop, name="motor OIL")

    category, count = change_category(workshop, oil.category.pk, name="Motor oil")

    assert (category, category.name, count) == (empty, "Motor oil", 1)


@pytest.mark.django_db(transaction=True)
def test_stock_2_a_move_waits_for_a_purchase_of_its_products_and_neither_stops_the_other():
    """A purchase locks its products in the order of their keys. A move locks its own in that order
    too, so the one that comes second waits, and the two never hold what the other needs. A product
    may also be given to one of the two categories at that same moment."""
    workshop = WorkshopFactory()
    typo, right = (CategoryFactory(workshop=workshop, name=name) for name in ("Engin oil", "Oil"))
    first, second = (ProductFactory(workshop=workshop, category=typo) for _ in range(2))
    ProductFactory(workshop=workshop, category=right)
    moved = []

    def move():
        try:
            moved.append(change_category(workshop, typo.pk, name="Oil", into=right.pk)[1])
        finally:
            connection.close()

    thread = threading.Thread(target=move)
    with transaction.atomic():
        lock_products(workshop, [first.pk])
        thread.start()
        wait_for_a_lock(1)
        # It holds neither the second product, nor the categories against a product's save.
        lock_products(workshop, [second.pk])
        change(workshop, second.pk, changes={"category": "Oil"})
    thread.join()

    # The second is there already, so one is moved.
    assert moved == [1]
    assert set(products(workshop).values_list("category", flat=True)) == {right.pk}


def test_stock_2_a_category_needs_a_name_and_one_of_another_workshop_is_not_found(workshop, oil):
    with pytest.raises(ValidationError, match="Type a category"):
        change_category(workshop, oil.category.pk, name="  ")
    with pytest.raises(Http404):
        change_category(workshop, CategoryFactory().pk, name="Motor oil")


# Counting.


def typed(product, counted, said=None):
    """One box of a count: how many, and what the page said."""
    said = counted if said is None else said
    return TypedCount(product.pk, D(str(counted)), None if said == "" else D(str(said)))


def count(workshop, branch, by, *rows, key=None, reason=""):
    return count_stock(workshop, branch, key or uuid.uuid7(), by, list(rows), reason=reason)


def movements(workshop):
    return StockMovement.objects.filter(workshop=workshop).order_by("happened_at", "pk")


def test_stock_12_a_count_keeps_what_it_found_what_the_system_said_why_who_and_when(
    workshop, branch, by, oil
):
    StockMovementFactory(workshop=workshop, product=oil, quantity=10)
    key, before = uuid.uuid7(), timezone.now()

    (kept,) = count(workshop, branch, by, typed(oil, 8, 10), key=key, reason=" Spilled  twice ")

    kept.refresh_from_db()
    assert (kept.kind, kept.quantity, kept.said) == (MovementKind.COUNTED, 8, 10)
    assert (kept.reason, kept.typed_by, kept.count_key) == ("Spilled twice", by, key)
    assert before <= kept.happened_at <= timezone.now()
    assert shelf_of(workshop, branch, oil).number == 8


def test_stock_9_many_are_counted_at_once_with_one_reason_for_those_that_differ(
    workshop, branch, by, oil
):
    others = ProductFactory.create_batch(2, workshop=workshop)

    saved = count(
        workshop,
        branch,
        by,
        typed(oil, 35, 0),
        typed(others[0], 0),
        typed(others[1], "4.5", 0),
        reason="First count",
    )

    # The one that agrees keeps no reason: it needs none.
    assert [(m.product, m.quantity, m.reason) for m in saved] == [
        (oil, 35, "First count"),
        (others[0], 0, ""),
        (others[1], D("4.5"), "First count"),
    ]
    assert len({movement.happened_at for movement in saved}) == 1


def test_stock_9_a_count_that_differs_needs_its_reason(workshop, branch, by, oil):
    with pytest.raises(ValidationError) as refused:
        count(workshop, branch, by, typed(oil, 5, 0), reason="  ")

    assert refused.value.message_dict == {"reason": ["Type why the count is different."]}
    assert not movements(workshop).exists()
    # One that agrees is kept, and asks for none.
    assert len(count(workshop, branch, by, typed(oil, 0))) == 1


def test_stock_12_a_number_that_moved_meanwhile_saves_nothing(workshop, branch, by, oil):
    """The page said 10 of both. A part was then taken, so that count is of a shelf that is gone,
    and the send is saved whole or not at all."""
    other = ProductFactory(workshop=workshop)
    for product in (oil, other):
        StockMovementFactory(workshop=workshop, product=product, quantity=10)
    StockMovementFactory(used=True, workshop=workshop, product=oil, quantity=2)

    with pytest.raises(NumberMoved) as refused:
        count(workshop, branch, by, typed(oil, 9, 10), typed(other, 9, 10), reason="Spilled")

    assert refused.value.products == [oil]
    assert not movements(workshop).filter(kind=MovementKind.COUNTED).exists()


def test_stock_12_a_send_that_does_not_say_what_the_page_said_saves_nothing(
    workshop, branch, by, oil
):
    with pytest.raises(NumberMoved) as refused:
        count(workshop, branch, by, typed(oil, 5, ""), reason="Why")

    assert refused.value.products == [oil]


def test_stock_5_a_product_turned_off_meanwhile_is_not_counted(workshop, branch, by, oil):
    turn_off(workshop, oil.pk)

    with pytest.raises(ProductTurnedOff) as refused:
        count(workshop, branch, by, typed(oil, 3, 0), reason="Found some")

    assert refused.value.product == oil
    assert not movements(workshop).exists()


def test_stock_12_a_count_sent_twice_is_kept_once_with_the_same_answer(workshop, branch, by, oil):
    other = ProductFactory(workshop=workshop)
    key, rows = uuid.uuid7(), [typed(oil, 5, 0), typed(other, 0)]

    first, again = (
        count(workshop, branch, by, *rows, key=key, reason="First count") for _ in range(2)
    )

    assert movements(workshop).count() == 2
    assert {movement.pk for movement in first} == {movement.pk for movement in again}


@pytest.mark.parametrize(
    "again",
    [
        pytest.param({"counted": 6}, id="another number"),
        pytest.param({"reason": "Another why"}, id="another reason"),
        pytest.param({"product": True}, id="another product"),
    ],
)
def test_stock_12_a_used_key_that_holds_something_else_is_refused(workshop, branch, by, oil, again):
    """An old page, brought back by Back and sent again, is never answered as saved."""
    key = uuid.uuid7()
    count(workshop, branch, by, typed(oil, 5, 0), key=key, reason="First count")
    product = ProductFactory(workshop=workshop) if again.get("product") else oil

    with pytest.raises(KeyUsed):
        count(
            workshop,
            branch,
            by,
            typed(product, again.get("counted", 5), 0),
            key=key,
            reason=again.get("reason", "First count"),
        )

    assert movements(workshop).count() == 1


def test_stock_4_half_a_piece_is_never_counted(workshop, branch, by):
    filters = ProductFactory(workshop=workshop, unit=Unit.PIECE, usually_kept=4)

    with pytest.raises(ValidationError, match="A piece is a whole number"):
        count(workshop, branch, by, typed(filters, "1.5", 0), reason="Why")


@pytest.mark.parametrize("counted", ["-1", "1000000", "1.555"])
def test_stock_9_a_count_postgresql_would_round_or_refuse_is_refused_in_words(
    workshop, branch, by, oil, counted
):
    with pytest.raises(ValidationError) as refused:
        count(workshop, branch, by, typed(oil, counted, 0), reason="Why")

    assert "quantity" in refused.value.message_dict


def test_a_product_of_another_workshop_is_never_counted(workshop, branch, by, oil):
    with pytest.raises(Http404):
        count(workshop, branch, by, typed(oil, 0), typed(ProductFactory(), 0))

    assert not StockMovement.objects.exists()


def test_stock_46_a_count_comes_after_all_that_moved_the_product_whatever_the_clock_says(
    workshop, branch, by, oil
):
    """A clock put right, or two saves in one moment: the count still holds all before it."""
    ahead = timezone.now() + timedelta(minutes=5)
    StockMovementFactory(workshop=workshop, product=oil, quantity=10, happened_at=ahead)

    (kept,) = count(workshop, branch, by, typed(oil, 4, 10), reason="Why")

    assert kept.happened_at == ahead + timedelta(microseconds=1)
    assert shelf_of(workshop, branch, oil).number == 4


def test_stock_12_a_count_costs_the_same_queries_however_many_products(
    workshop, branch, by, django_assert_num_queries
):
    few, many = (ProductFactory.create_batch(size, workshop=workshop) for size in (2, 30))

    # Its savepoint, the lock, what the key saved, the numbers, the last moment, and the rows.
    for rows in (few, many):
        with django_assert_num_queries(7):
            count(workshop, branch, by, *[typed(product, 3, 0) for product in rows], reason="Why")


@pytest.mark.django_db(transaction=True)
def test_stock_12_two_counts_of_one_product_at_one_moment_never_both_pass():
    workshop = WorkshopFactory()
    branch = first_branch(StockMovement(workshop=workshop))
    product, people = ProductFactory(workshop=workshop), UserFactory.create_batch(2)
    answers = []

    def send(person, number):
        try:
            count(workshop, branch, person, typed(product, number, 0), reason="Why")
            answers.append("saved")
        except NumberMoved:
            answers.append("moved")
        finally:
            connection.close()

    threads = [
        threading.Thread(target=send, args=pair) for pair in zip(people, (3, 4), strict=True)
    ]
    with transaction.atomic():
        # The test holds the product, so both counts start before either can save.
        Product.objects.select_for_update().get(pk=product.pk)
        for thread in threads:
            thread.start()
        wait_for_a_lock(2)
    for thread in threads:
        thread.join()

    # The second one sees the first: the number is no longer what its page said.
    assert sorted(answers) == ["moved", "saved"]
    assert StockMovement.objects.count() == 1
