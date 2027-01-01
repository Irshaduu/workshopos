"""How many are on the shelf, what that says, the Stock list, a product's stock history and Count
history (apps/inventory/selectors.py, docs/rules/stock.md)."""

import random
import uuid
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest
from django.http import Http404
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import MovementKind, Product, StockMovement, Unit
from apps.inventory.selectors import (
    BELOW_ZERO,
    HISTORY_PAGE_SIZE,
    LOW_STOCK,
    PRODUCTS_TO_A_PAGE,
    OnTheShelf,
    Step,
    categories_offered,
    categories_with_products,
    category_named,
    count_history_for,
    count_was_saved,
    difference_words,
    has_moved,
    list_page_of,
    look_at,
    named_alike,
    on_the_shelf,
    product_of,
    saved_product,
    shelf_of,
    steps_of,
    still_there,
    stock_history_of,
    stock_list_for,
    walk,
)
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
def someone(db):
    """A person who may see no shop, so no row says where its goods came from (STOCK-34)."""
    return UserFactory()


@pytest.fixture
def oil(workshop):
    engine_oil = CategoryFactory(workshop=workshop, name="Engine oil")
    return ProductFactory(workshop=workshop, category=engine_oil, name="5W-30 Castrol Edge")


def at(days_ago=0, hour=10):
    """A moment of a day, India time."""
    day = timezone.localdate() - timedelta(days=days_ago)
    return timezone.make_aware(datetime.combine(day, time(hour)))


def came_in(product, quantity, days_ago=0, **more):
    """Goods, which come first in their day (STOCK-46)."""
    return StockMovementFactory(
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        happened_at=at(days_ago, 0),
        **more,
    )


def used(product, quantity, days_ago=0, hour=10, **more):
    return StockMovementFactory(
        used=True,
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        happened_at=at(days_ago, hour),
        **more,
    )


def counted(product, quantity, days_ago=0, hour=18, said=None, reason="", **more):
    return StockMovementFactory(
        counted=True,
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        said=D(quantity if said is None else said),
        reason=reason or ("" if said is None else "Counted again"),
        happened_at=at(days_ago, hour),
        **more,
    )


def number_of(branch, product):
    return shelf_of(product.workshop, branch, product).number


def walked(branch, product):
    """All that moved the product on this branch's shelf, the first first, with the number after
    each."""
    return walk(steps_of(product.workshop, branch, product=product)[product.pk])


# How many are on the shelf.


def test_stock_7_the_number_is_what_came_in_less_what_was_used(branch, oil):
    assert number_of(branch, oil) == 0

    came_in(oil, "20", 5)
    used(oil, "6.5", 4)
    used(oil, "0.75", 1)

    assert number_of(branch, oil) == D("12.75")


def test_stock_8_the_number_may_go_below_zero_and_a_late_bill_heals_it(branch, oil):
    """v1's own case (NegativeStockTests): 2 on the shelf, 5 taken, then the missing bill of 10."""
    counted(oil, "2", 3)
    used(oil, "5", 2)
    assert number_of(branch, oil) == -3

    came_in(oil, "10", 2)

    assert number_of(branch, oil) == 7


def test_stock_10_a_purchase_typed_later_for_an_earlier_day_never_moves_a_count(branch, oil):
    """2 were there, 10 came on the 12th and 12 were counted on the 15th; their bill is typed on the
    16th. Adding them would say 22."""
    counted(oil, "2", 10)
    counted(oil, "12", 2, said="2")

    came_in(oil, "10", 5)

    assert number_of(branch, oil) == 12
    # What comes after the count does move it.
    used(oil, "3", 1)
    came_in(oil, "5", 1)
    assert number_of(branch, oil) == 14


def test_stock_46_goods_come_first_in_their_day_before_its_uses_and_its_counts(branch, oil):
    used(oil, "4", 0, hour=9)
    counted(oil, "8", 0, hour=11, said="-4")
    came_in(oil, "20", 0)

    assert number_of(branch, oil) == 8
    assert [(row.step.kind, row.after) for row in walked(branch, oil)] == [
        (MovementKind.CAME_IN, 20),
        (MovementKind.USED, 16),
        (MovementKind.COUNTED, 8),
    ]


def test_stock_46_of_one_moment_a_count_holds_all_that_happened(branch, oil):
    """Goods of a day and a count at its very first moment: the goods are in the count."""
    moment = at(0, 0)
    common = {"workshop": oil.workshop, "product": oil, "happened_at": moment}
    StockMovementFactory(counted=True, quantity=5, **common)
    StockMovementFactory(quantity=20, **common)
    StockMovementFactory(used=True, quantity=2, **common)

    assert number_of(branch, oil) == 5
    assert walked(branch, oil)[-1].after == 5


def test_stock_7_each_branch_has_its_own_number(workshop, branch, oil):
    there = BranchFactory(workshop=workshop, name="Calicut")
    came_in(oil, "20")
    came_in(oil, "3", branch=there)

    assert (number_of(branch, oil), number_of(there, oil)) == (20, 3)
    assert [(f.branch, f.shelf.number) for f in still_there(workshop, oil)] == [
        (branch, 20),
        (there, 3),
    ]


def a_history(dice, rows):
    """Made-up movements of one product: a fifth came in, on the first moment of a day, some were
    counted, the rest used; some at the very same moment."""
    steps = []
    counts = set()
    for _ in range(rows):
        day = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=dice.randrange(40))
        moment = day + timedelta(minutes=dice.choice([0, dice.randrange(1440)]))
        quantity = D(dice.randrange(1, 2000)) / 100
        kind = dice.choices(list(MovementKind), weights=[2, 6, 2])[0]
        if kind == MovementKind.CAME_IN:
            moment = day
        if kind == MovementKind.COUNTED:
            # PostgreSQL holds that two counts never share a moment.
            while moment in counts:
                moment += timedelta(microseconds=1)
            counts.add(moment)
        cost = D(dice.randrange(5000)) if kind == MovementKind.CAME_IN else None
        steps.append(Step(uuid.uuid7(), kind, quantity, moment, moment, cost))
    return steps


def test_stock_7_and_38_postgresqls_number_is_the_walks_for_any_history(workshop, branch):
    """One query works out a whole list, and the walk one product, so a history can explain it. Both
    must always say the same (ADR-0046). 60 made-up products, from a fixed seed."""
    dice = random.Random(46)  # noqa: S311, made-up rows from a fixed seed, never a secret
    expected = {}
    category = CategoryFactory(workshop=workshop)
    by = StockMovementFactory(workshop=workshop).typed_by
    for number in range(60):
        product = ProductFactory(workshop=workshop, category=category, name=f"Made up {number}")
        steps = a_history(dice, dice.randrange(0, 30))
        StockMovement.objects.bulk_create(
            StockMovement(
                id=step.key,
                workshop=workshop,
                branch=branch,
                product=product,
                kind=step.kind,
                quantity=step.quantity,
                happened_at=step.happened_at,
                typed_at=step.typed_at,
                typed_by=by,
                cost=step.cost,
                said=step.quantity if step.kind == MovementKind.COUNTED else None,
                count_key=uuid.uuid7() if step.kind == MovementKind.COUNTED else None,
            )
            for step in steps
        )
        walked = walk(steps)
        expected[product.pk] = walked[-1].after if walked else D(0)
        # The same rows give the same answer in any order of typing.
        dice.shuffle(steps)
        assert walk(steps) == walked

    found = dict(
        on_the_shelf(workshop, branch).filter(pk__in=expected).values_list("pk", "on_the_shelf")
    )

    assert found == expected
    assert any(number < 0 for number in expected.values())


# What a number says.


@pytest.mark.parametrize(
    ("number", "usually", "unit", "says"),
    [
        # A quarter or less is low, and a quarter itself counts (v1 asked for below it).
        ("5", "20", Unit.LITRE, "low"),
        ("5.01", "20", Unit.LITRE, ""),
        ("0.1", "20", Unit.LITRE, "low"),
        ("0", "20", Unit.LITRE, "low none"),
        ("-0.5", "20", Unit.LITRE, "below"),
        # Of 4 filters it warns at 1, and of 2 or 3 at the last one too (v1 only at 0).
        ("1", "4", Unit.PIECE, "low"),
        ("2", "4", Unit.PIECE, ""),
        ("1", "3", Unit.PIECE, "low"),
        ("1", "2", Unit.PIECE, "low"),
        # A product of which 1 is kept is full at 1.
        ("1", "1", Unit.PIECE, ""),
        ("0", "1", Unit.PIECE, "low none"),
        # The last litre says nothing by itself.
        ("1", "3", Unit.LITRE, ""),
    ],
)
def test_stock_8_and_14_what_a_number_says(number, usually, unit, says):
    shelf = OnTheShelf(Product(unit=unit, usually_kept=D(usually)), D(number))

    said = " ".join(
        word
        for word, true in (
            ("low", shelf.is_low),
            ("none", shelf.is_none_left),
            ("below", shelf.is_below_zero),
        )
        if true
    )
    assert said == says


@pytest.mark.parametrize(
    ("number", "usually", "fill"),
    [("20", "20", 100), ("25", "20", 100), ("19.99", "20", 99), ("0", "20", 0), ("-4", "20", 0)],
)
def test_stock_53_a_row_is_filled_by_how_full_the_shelf_is(number, usually, fill):
    assert OnTheShelf(Product(usually_kept=D(usually)), D(number)).fill == fill


def test_stock_53_a_number_shows_alone_and_with_its_unit():
    shelf = OnTheShelf(Product(unit=Unit.LITRE, usually_kept=D(20)), D("1250.50"))

    assert (shelf.shown, shelf.shown_with_unit) == ("1,250.5", "1,250.5 litres")


# The Stock list.


def names(rows):
    return [row.product.name for row in rows]


@pytest.fixture
def a_shelf(workshop):
    """Seven products turned on, in three categories, and one turned off."""

    def product(category, name, number, usually="20", unit=Unit.LITRE, **more):
        made = ProductFactory(
            workshop=workshop,
            category=category,
            name=name,
            usually_kept=D(usually),
            unit=unit,
            **more,
        )
        if D(number) > 0:
            came_in(made, number)
        elif D(number) < 0:
            used(made, str(-D(number)))
        return made

    oils = CategoryFactory(workshop=workshop, name="Engine oil")
    filters = CategoryFactory(workshop=workshop, name="air filter")
    washer = CategoryFactory(workshop=workshop, name="Washer fluid")
    return {
        "0W-20": product(oils, "0W-20 Mobil 1", "2"),
        "5W-30": product(oils, "5W-30 Castrol Edge", "47", "60"),
        "Bosch": product(filters, "bosch F 026", "0", "4", Unit.PIECE),
        "Mann": product(filters, "Mann C 25", "1", "8", Unit.PIECE),
        "Mahle": product(filters, "Mahle LX 10", "6", "6", Unit.PIECE),
        "Sonax": product(washer, "Sonax concentrate", "-2", "5"),
        "Off": product(washer, "Old washer", "0", is_active=False),
    }


def test_stock_53_the_list_stands_by_category_then_by_name(workshop, branch, a_shelf):
    listed = stock_list_for(workshop, branch)

    assert [(shelf.category, names(shelf.rows)) for shelf in listed.shelves] == [
        ("air filter", ["bosch F 026", "Mahle LX 10", "Mann C 25"]),
        ("Engine oil", ["0W-20 Mobil 1", "5W-30 Castrol Edge"]),
        ("Washer fluid", ["Sonax concentrate"]),
    ]
    assert (listed.count, listed.found, listed.rows, listed.query) == (6, 6, [], "")
    assert listed.turned_off == [a_shelf["Off"]]


def chips_of(listed):
    return [(chip.name, chip.count, chip.query, chip.lit) for chip in listed.chips]


def test_stock_14_low_stock_is_a_chip_that_lists_the_emptiest_first(workshop, branch, a_shelf):
    listed = stock_list_for(workshop, branch, show=LOW_STOCK)

    assert names(listed.rows) == ["bosch F 026", "0W-20 Mobil 1", "Mann C 25"]
    assert (listed.shelves, listed.query) == ([], "?show=low")
    assert chips_of(listed) == [
        ("All", 6, "", False),
        ("Low stock", 3, "?show=low", True),
        ("Below zero", 1, "?show=below", False),
    ]


def test_stock_53_a_chip_with_something_waiting_says_so_and_all_never_does(
    workshop, branch, a_shelf
):
    waiting = {chip.name: chip.waits for chip in stock_list_for(workshop, branch).chips}
    assert waiting == {"All": False, "Low stock": True, "Below zero": True}

    # With nothing low its count is plain, as All's is.
    full = WorkshopFactory()
    came_in(ProductFactory(workshop=full), "20")
    there = first_branch(StockMovement(workshop=full))
    assert [chip.waits for chip in stock_list_for(full, there).chips] == [False, False]


def test_stock_8_below_zero_has_a_chip_of_its_own_only_while_a_product_is(
    workshop, branch, a_shelf
):
    listed = stock_list_for(workshop, branch, show=BELOW_ZERO)
    assert names(listed.rows) == ["Sonax concentrate"]

    came_in(a_shelf["Sonax"], "10")
    after = stock_list_for(workshop, branch, show=BELOW_ZERO)

    assert [chip.name for chip in after.chips] == ["All", "Low stock"]
    # A chip that is not there any more shows All, never an empty list.
    assert after.show == ""
    assert after.chips[0].lit


@pytest.mark.parametrize(
    ("search", "found"),
    [
        ("castrol", ["5W-30 Castrol Edge"]),
        ("FILTER", ["bosch F 026", "Mahle LX 10", "Mann C 25"]),
        # Every word, in any order, in the name or in the category.
        ("edge  engine", ["5W-30 Castrol Edge"]),
        ("mann oil", []),
        ("30", ["5W-30 Castrol Edge"]),
        # Each shop's bill prints a grade its own way (STOCK-3), and so does a person.
        ("5W30", ["5W-30 Castrol Edge"]),
        ("5w-30", ["5W-30 Castrol Edge"]),
        ("5W 30", ["5W-30 Castrol Edge"]),
        ("lx-10", ["Mahle LX 10"]),
        # A word with no letter and no digit counts for nothing.
        ("castrol -", ["5W-30 Castrol Edge"]),
    ],
)
def test_stock_53_the_search_looks_in_the_whole_list(workshop, branch, a_shelf, search, found):
    listed = stock_list_for(workshop, branch, show=LOW_STOCK, search=search)

    assert [name for shelf in listed.shelves for name in names(shelf.rows)] == found
    # It lights All, and the chips still count every product.
    assert chips_of(listed)[0] == ("All", 6, "", True)
    assert (listed.found, listed.nothing_found) == (len(found), not found)
    assert listed.search == " ".join(search.split())
    assert "show" not in listed.query


def test_stock_53_a_search_that_looks_for_nothing_is_no_search(workshop, branch, a_shelf):
    listed = stock_list_for(workshop, branch, show=LOW_STOCK, search=" - ")

    assert (listed.search, listed.show, listed.query) == ("", LOW_STOCK, "?show=low")
    assert listed.found == 3


def test_stock_53_the_name_and_the_category_are_two_things(workshop, branch, a_shelf):
    """Edge ends one and engine starts the other: together they make no word."""
    assert stock_list_for(workshop, branch, search="edgeengine").found == 0


def test_stock_53_the_search_reads_a_letter_stored_in_two_parts(workshop, branch):
    """One device stores an accented letter as one character, another as two."""
    ProductFactory(workshop=workshop, name="Caf\u00e9 racer oil")

    assert stock_list_for(workshop, branch, search="cafe\u0301").found == 1


def test_stock_53_the_search_finds_a_turned_off_product_among_the_turned_off(
    workshop, branch, a_shelf
):
    assert stock_list_for(workshop, branch, search="old").turned_off == [a_shelf["Off"]]
    other = stock_list_for(workshop, branch, search="castrol")
    # The menu still leads to them, whatever the search found.
    assert (other.turned_off, other.any_turned_off) == ([], True)


def test_stock_53_a_hundred_products_to_a_page_and_a_category_goes_on(workshop, branch):
    category = CategoryFactory(workshop=workshop, name="Bulbs")
    made = [
        ProductFactory(workshop=workshop, category=category, name=f"Bulb {number:03}")
        for number in range(PRODUCTS_TO_A_PAGE + 2)
    ]

    first = stock_list_for(workshop, branch)
    last = stock_list_for(workshop, branch, page=2)

    assert [len(page.shelves[0].rows) for page in (first, last)] == [PRODUCTS_TO_A_PAGE, 2]
    assert (first.next_query, first.previous_query) == ("?page=2", None)
    assert (last.next_query, last.previous_query) == (None, "")
    assert (first.found, first.pages) == (PRODUCTS_TO_A_PAGE + 2, 2)
    assert [list_page_of(workshop, product) for product in (made[0], made[-1])] == [1, 2]
    # Its chips keep their own pages too.
    assert stock_list_for(workshop, branch, show=LOW_STOCK).next_query == "?show=low&page=2"


def test_stock_53_an_empty_list_has_no_chips(workshop, branch):
    listed = stock_list_for(workshop, branch, show=LOW_STOCK)

    assert (listed.count, listed.chips, listed.shelves, listed.nothing_found) == (0, [], [], False)


def test_a_turned_off_product_is_on_no_page_of_the_list(workshop, a_shelf):
    assert list_page_of(workshop, a_shelf["Off"]) == 1


# A product's stock history.


def test_stock_13_each_row_says_by_how_many_and_what_it_left(workshop, branch, someone, oil):
    came_in(oil, "20", 6)
    used(oil, "26", 5)
    counted(oil, "3", 4, said="-6", reason="A bill was not typed")
    used(oil, "0.5", 3)

    history = stock_history_of(workshop, branch, someone, oil)

    assert [(row.shown_change, row.shown_after, row.difference) for row in history.rows] == [
        ("-0.5", "2.5", ""),
        ("+9", "3", "9 litres more"),
        ("-26", "-6", ""),
        ("+20", "20", ""),
    ]
    assert (history.count, history.shelf.number) == (4, D("2.5"))
    assert history.rows[1].shown_counted == "3 litres"
    assert history.shelf.number == number_of(branch, oil)


def test_stock_13_a_counts_difference_follows_what_is_typed_since(workshop, branch, someone, oil):
    """10 more were counted than typed. Once their purchase is typed for a day before the count, the
    rows still add up, and the count agrees. Count history says so too, beside what the system said
    as it was counted (STOCK-56)."""
    counted(oil, "2", 9)
    counted(oil, "12", 2, said="2", reason="A bill is missing")

    came_in(oil, "10", 5)

    rows = stock_history_of(workshop, branch, someone, oil).rows
    assert [(row.shown_change, row.shown_after, row.difference) for row in rows] == [
        ("0", "12", ""),
        ("+10", "12", ""),
        ("+2", "2", "2 litres more"),
    ]
    (row,) = count_history_for(workshop, branch).rows
    assert (row.shown_said, row.shown_change, row.says_now) == ("2", "0", "12")


def test_stock_13_the_history_shows_45_to_a_page_each_with_the_number_it_left(
    workshop, branch, someone, oil
):
    for number in range(HISTORY_PAGE_SIZE + 5):
        used(oil, "1", number + 1)

    first, last = (stock_history_of(workshop, branch, someone, oil, page) for page in (1, 2))

    assert (len(first.rows), len(last.rows), first.count) == (45, 5, 50)
    assert (first.rows[0].after, last.rows[-1].after) == (-50, -1)
    assert (first.next_query, first.previous_query) == ("?page=2", None)
    assert (last.next_query, last.previous_query) == (None, "")


def test_stock_13_a_product_nothing_moved_has_an_empty_history(workshop, branch, someone, oil):
    history = stock_history_of(workshop, branch, someone, oil)

    assert (history.count, history.rows, history.shelf.number) == (0, [], 0)


def test_stock_13_another_branchs_movements_are_not_in_it(workshop, branch, someone, oil):
    came_in(oil, "20", branch=BranchFactory(workshop=workshop))

    assert stock_history_of(workshop, branch, someone, oil).count == 0


@pytest.mark.parametrize(
    ("difference", "unit", "words"),
    [
        ("-3", Unit.PIECE, "3 pieces fewer"),
        ("-1", Unit.PIECE, "1 piece fewer"),
        ("2", Unit.PIECE, "2 pieces more"),
        ("-1.2", Unit.KILOGRAM, "1.2 kg less"),
        ("10", Unit.LITRE, "10 litres more"),
    ],
)
def test_stock_9_a_difference_is_said_in_words(difference, unit, words):
    assert difference_words(D(difference), unit) == words


# Counting.


def test_stock_12_a_key_is_used_once_its_count_is_saved(workshop, branch, oil):
    key = uuid.uuid7()
    assert not count_was_saved(workshop, branch, key)

    counted(oil, "5", count_key=key)

    assert count_was_saved(workshop, branch, key)
    assert not count_was_saved(workshop, BranchFactory(workshop=workshop), key)
    assert not count_was_saved(WorkshopFactory(), branch, key)


@pytest.mark.parametrize(
    ("counted", "difference", "worth", "is_more"),
    [
        ("8.5", "1.5 litres less", "150", False),
        ("12", "2 litres more", "200", True),
        # As the system says: nothing to say, and nothing to ask.
        ("10", "", None, False),
    ],
)
def test_stock_9_the_look_says_what_a_count_would_change(
    workshop, branch, oil, counted, difference, worth, is_more
):
    came_in(oil, "10", 3, cost=D("1000"))

    look = look_at(workshop, branch, shelf_of(workshop, branch, oil), D(counted), with_cost=True)

    assert (look.difference, look.is_more) == (difference, is_more)
    assert look.worth == (worth and D(worth))


def test_stock_34_the_look_says_no_rupees_to_a_role_that_sees_no_cost(workshop, branch, oil):
    came_in(oil, "10", 3, cost=D("1000"))

    look = look_at(workshop, branch, shelf_of(workshop, branch, oil), D("8"))

    assert (look.difference, look.worth) == ("2 litres less", None)


def test_stock_56_count_history_lists_the_counts_that_differed(workshop, branch, oil):
    came_in(oil, "10", 7)
    counted(oil, "8", 6, said="10", reason="Spilled")
    counted(oil, "8", 5)
    counted(oil, "9", 1, said="8", reason="Found one behind")
    counted(oil, "1", 0, said="4", branch=BranchFactory(workshop=workshop))

    history = count_history_for(workshop, branch)

    assert [
        (row.shown_change, row.shown_counted, row.shown_said, row.movement.reason)
        for row in history.rows
    ] == [("+1", "9 litres", "8", "Found one behind"), ("-2", "8 litres", "10", "Spilled")]
    assert (history.count, history.next_query, history.previous_query) == (2, None, None)


# Products and categories.


def test_a_product_of_another_workshop_is_not_found(workshop, oil):
    theirs = ProductFactory()

    assert product_of(workshop, oil.pk) == oil
    with pytest.raises(Http404):
        product_of(workshop, theirs.pk)
    assert saved_product(workshop, theirs.pk) is None
    assert saved_product(workshop, oil.pk) == oil


def test_stock_2_a_category_is_found_whatever_the_capitals(workshop, oil):
    CategoryFactory(name="Engine oil")

    assert category_named(workshop, " ENGINE  oil") == oil.category
    assert category_named(workshop, "Gear oil") is None


def test_stock_2_a_category_with_no_product_is_not_offered(workshop, oil):
    CategoryFactory(workshop=workshop, name="Nothing in it")
    off = CategoryFactory(workshop=workshop, name="brake fluid")
    ProductFactory(workshop=workshop, category=off, is_active=False)

    assert list(categories_with_products(workshop)) == [off, oil.category]


def in_categories(workshop, *names):
    for name in names:
        category = CategoryFactory(workshop=workshop, name=name)
        ProductFactory(workshop=workshop, category=category)


def test_name_25_with_nothing_typed_every_category_is_offered_from_a_to_z(workshop, oil):
    in_categories(workshop, "coolant", "Air filter")
    CategoryFactory(workshop=workshop, name="Nothing in it")
    ProductFactory(category__name="Another workshop's")

    for nothing in ("", "   "):
        offered = categories_offered(workshop, nothing)
        assert offered.names == ["Air filter", "coolant", "Engine oil"]
        assert offered.new == ""


def test_name_25_a_typed_word_leaves_the_categories_that_fit(workshop, oil):
    in_categories(workshop, "Gear oil", "Oil filter", "Coolant")

    assert categories_offered(workshop, "oi").names == ["Engine oil", "Gear oil", "Oil filter"]
    assert categories_offered(workshop, "FILTER oil").names == ["Oil filter"]


@pytest.mark.parametrize("typed", ["Engine oil", " ENGINE   oil ", "engine oil\u200b"])
def test_name_26_a_category_that_is_there_is_no_new_one(workshop, oil, typed):
    offered = categories_offered(workshop, typed)

    assert (offered.names, offered.new) == (["Engine oil"], "")


@pytest.mark.parametrize(
    ("typed", "names", "new"),
    [
        pytest.param("Engine  oils ", ["Engine oil"], "Engine oils", id="a near name comes first"),
        pytest.param("Grease", [], "Grease", id="nothing like it"),
        pytest.param("eng", ["Engine oil"], "eng", id="half of a name"),
        pytest.param("-", ["Engine oil"], "-", id="a sign alone, which the save would keep"),
    ],
)
def test_name_26_any_other_word_is_said_to_be_a_new_category(workshop, oil, typed, names, new):
    offered = categories_offered(workshop, typed)

    assert (offered.names, offered.new) == (names, new)


def test_name_26_a_category_nobody_can_see_is_a_new_one_too(workshop, oil):
    """With no product it shows nowhere, and takes the spelling typed when it is used again
    (STOCK-2); and another workshop's is none of ours."""
    CategoryFactory(workshop=workshop, name="GREASE")
    in_categories(WorkshopFactory(), "Coolant")

    assert categories_offered(workshop, "Grease").new == "Grease"
    assert categories_offered(workshop, "Coolant").new == "Coolant"


def test_stock_3_a_name_that_looks_like_it_is_found_in_every_category(workshop, oil):
    """Those turned on come first, then those of the very same name, whatever the capitals."""
    ProductFactory(name=oil.name)
    off, on = (
        ProductFactory(
            workshop=workshop,
            category=CategoryFactory(workshop=workshop, name=category),
            name=oil.name.upper(),
            is_active=category != "Axle oil",
        )
        for category in ("Axle oil", "Gear oil")
    )

    spelled = ProductFactory(workshop=workshop, category=oil.category, name="5W30 Castrol Edge")

    def alike(name, but=None):
        found = named_alike(workshop, name, but=but or uuid.uuid7())
        return [(one, one.has_this_name) for one in found]

    assert alike(" 5w-30  CASTROL edge") == [(oil, True), (on, True), (spelled, False), (off, True)]
    assert alike("5W 30 castrol edge")[0] == (oil, False)
    # The product being saved is never the other.
    assert [one for one, _same in alike(oil.name, but=oil.pk)] == [on, spelled, off]
    assert alike("5W-40 Castrol Edge") == alike("Castrol Edge") == []


def test_stock_3_its_question_reads_the_names_in_one_query(
    workshop, oil, django_assert_num_queries
):
    ProductFactory.create_batch(5, workshop=workshop)

    with django_assert_num_queries(1):
        named_alike(workshop, "5W30 castrol edge", but=uuid.uuid7())


def test_stock_4_a_product_has_moved_once_anything_moved_it_in_any_branch(workshop, oil):
    assert not has_moved(workshop, oil)

    came_in(oil, "1", branch=BranchFactory(workshop=workshop))

    assert has_moved(workshop, oil)
