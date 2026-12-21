"""What a product costs (apps/inventory/selectors.py, docs/rules/stock.md): the walk of its
movements, with v1's own cases and their figures, and made-up histories from a fixed seed against a
second working of the same sums. What is left on each one, and Price rose: test_prices.py."""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction

import pytest

from apps.accounts.tests.factories import UserFactory
from apps.core.money import rounded
from apps.inventory.models import MovementKind, StockMovement
from apps.inventory.selectors import (
    Step,
    TypedCount,
    cost_once_joined,
    costs_per_unit,
    count_history_for,
    look_at,
    shelf_of,
    stock_history_of,
    walk,
)
from apps.inventory.tests.factories import ProductFactory, StockMovementFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory, first_branch

D = Decimal
FIRST_DAY = datetime(2026, 12, 1, tzinfo=UTC)


def moment(day, hour=0):
    return FIRST_DAY + timedelta(days=day - 1, hours=hour)


def a_step(kind, quantity, happened_at, cost=None, typed_at=None):
    cost = None if cost is None else D(cost)
    return Step(uuid.uuid7(), kind, D(quantity), happened_at, typed_at or happened_at, cost)


def came_in(day, quantity, cost, **more):
    """Goods of a purchase, at the start of their day (STOCK-46)."""
    return a_step(MovementKind.CAME_IN, quantity, moment(day), cost, **more)


def used(day, quantity, hour=10):
    return a_step(MovementKind.USED, quantity, moment(day, hour))


def counted(day, number, hour=18):
    return a_step(MovementKind.COUNTED, number, moment(day, hour))


def cost_after(*steps):
    """What one costs after these movements, as a page shows it; None while it is not known."""
    cost = walk(steps)[-1].cost_per_unit
    return None if cost is None else rounded(cost)


def worth(*steps):
    """Each movement in rupees, in the order they happened."""
    return [walked.worth for walked in walk(steps)]


# The average of what was really paid (STOCK-32, STOCK-38, STOCK-39).


@pytest.mark.parametrize(
    ("steps", "cost"),
    [
        pytest.param([came_in(1, 2, 2400), came_in(2, 5, 5000)], "1057.14", id="v1's two shops"),
        pytest.param([came_in(1, 2, 2000), came_in(2, 10, 12000)], "1166.67", id="the rule's own"),
        pytest.param([came_in(1, 5, 5000)], "1000", id="an empty shelf takes the first price"),
        pytest.param(
            [came_in(1, 2, 2400), used(2, 2), came_in(3, 5, 5000)], "1000", id="used up, then new"
        ),
        pytest.param(
            [came_in(1, 2, 2400), used(2, 5), came_in(3, 10, 10000)], "1000", id="below zero"
        ),
        pytest.param([came_in(1, 2, 2400), came_in(2, 5, 5500)], "1128.57", id="a bill put right"),
        # v1's bill that moved across a use: 10 at 3,000 after it, then before it.
        pytest.param(
            [came_in(1, 10, 10000), used(11, 9), came_in(21, 10, 30000)], "2818.18", id="after it"
        ),
        pytest.param(
            [came_in(1, 10, 10000), used(11, 9), came_in(6, 10, 30000)], "2000", id="before it"
        ),
        # A lucky offer reads as it is, and the next purchases bring the cost back.
        pytest.param([came_in(1, 10, 15000), came_in(2, 20, 10000)], "833.33", id="an offer"),
    ],
)
def test_stock_39_goods_join_what_is_there_at_the_average_of_what_was_paid(steps, cost):
    assert cost_after(*steps) == D(cost)


def test_stock_39_goods_of_one_day_join_as_one_so_neither_is_first():
    """Below zero the first one would take all: 1,566.67 or 1,433.33, by which was typed first."""
    first, second = came_in(3, 5, 7000), came_in(3, 5, 8000)
    below = [came_in(1, 1, 1000), used(2, 5)]

    walked = walk([*below, first, second])

    assert walked == walk([*below, second, first])
    assert [(row.after, row.cost_per_unit) for row in walked[-2:]] == [(1, 1500), (6, 1500)]


def test_stock_39_the_join_is_the_same_however_the_goods_of_a_day_are_split():
    whole = [came_in(5, 12, 13800)]
    split = [came_in(5, 4, 4600), came_in(5, 4, 4600), came_in(5, 4, 4600)]
    there = {"number": D(3), "cost": D("1057.142857")}

    assert cost_once_joined(goods=whole, **there) == cost_once_joined(goods=split, **there)


# A use costs what one cost at its own moment (STOCK-32, STOCK-40).


def test_stock_40_a_use_costs_as_many_as_it_took_at_the_cost_of_its_moment():
    """v1's own: 4 of 7 litres that cost 7,400. It is rounded once, at the end: v1 rounded the cost
    of one first, and said 4,228.56."""
    steps = [came_in(1, 2, 2400), came_in(2, 5, 5000), used(6, 4)]

    assert worth(*steps)[-1] == D("4228.57")
    # It never changes what one costs, and a dearer purchase after it never changes the use.
    assert cost_after(*steps) == cost_after(*steps[:2])
    assert worth(*steps, came_in(9, 10, 20000))[2] == D("4228.57")


def test_stock_32_a_bill_typed_late_prices_what_was_used_before_it():
    """v1's month: 30 litres are used before the bill of 40, for 48,000, is typed for its day."""
    uses = [used(5, 10), used(12, 10), used(20, 10)]
    assert worth(*uses) == [None, None, None]

    late = came_in(1, 40, 48000, typed_at=moment(30))

    assert worth(*uses, late) == [48000, 12000, 12000, 12000]
    assert cost_after(*uses, late) == 1200


def test_stock_40_each_use_takes_the_average_as_it_was_then():
    """v1's: 5 of the first 10, then 5 of what 5 at 1,000 and 10 at 3,000 make."""
    steps = [came_in(1, 10, 10000), came_in(21, 10, 30000), used(6, 5), used(26, 5)]

    assert worth(*steps) == [10000, 5000, 30000, D("11666.67")]


def test_stock_46_of_one_moment_the_goods_come_before_the_use():
    """So oil that came as the day began prices what was used at that same moment."""
    use = used(5, 2, hour=0)

    assert worth(use, came_in(5, 10, 12000)) == [12000, 2400]


# Not known is never 0 (STOCK-42).


def test_stock_42_a_product_that_was_only_counted_has_no_cost_and_nor_has_its_use():
    steps = [counted(1, 5), used(2, 2)]

    assert cost_after(*steps) is None
    assert worth(*steps) == [None, None]


def test_stock_42_a_use_with_no_purchase_before_it_stays_not_known():
    assert worth(counted(1, 5), used(2, 2), came_in(10, 10, 12000)) == [None, None, 12000]


def test_stock_42_a_use_whose_only_purchase_is_deleted_is_not_known_again():
    purchase, use = came_in(1, 10, 10000), used(2, 4)
    assert worth(purchase, use) == [10000, 4000]

    assert worth(use) == [None]


def test_stock_39_stock_of_no_known_cost_takes_the_first_price_that_comes():
    """Read as 0, 5 counted and 10 bought at 1,200 would cost 800 each."""
    assert cost_after(counted(1, 5), came_in(2, 10, 12000)) == 1200


def test_stock_42_free_goods_cost_0_which_is_a_real_cost():
    free, paid = came_in(1, 10, 0), came_in(5, 10, 10000)

    assert (cost_after(free), worth(free, used(2, 4))) == (0, [0, 0])
    assert cost_after(free, paid) == 500


def test_stock_42_free_goods_alone_never_make_what_was_there_free():
    """4 are counted with no purchase typed, and 1 more comes free: nobody knows yet what the 4
    cost, and the first price that comes is taken by all of it."""
    there = [counted(1, 4), came_in(2, 1, 0)]

    assert cost_after(*there) is None
    assert worth(*there, used(3, 2)) == [None, 0, None]
    assert cost_after(*there, came_in(4, 5, 6000)) == 1200
    # With a price beside them, or on an empty shelf, they are read as any goods.
    assert cost_after(counted(1, 4), came_in(2, 1, 0), came_in(2, 1, 1000)) == 500
    assert cost_after(counted(1, 4), used(2, 4), came_in(3, 1, 0)) == 0


# A count (STOCK-10, STOCK-43).


@pytest.mark.parametrize(("number", "value"), [("6.5", "500"), ("7", "0"), ("9", "2000")])
def test_stock_43_a_count_never_changes_the_cost_and_is_worth_what_it_found(number, value):
    """7 are there at 1,000: 0.5 less is a loss of 500, and 2 more are worth 2,000."""
    steps = [came_in(1, 10, 10000), used(2, 3), counted(3, number)]

    assert cost_after(*steps) == 1000
    assert worth(*steps)[-1] == D(value)


def test_stock_43_a_count_is_worth_the_cost_of_its_own_moment():
    steps = [came_in(1, 10, 10000), counted(3, 8), came_in(9, 8, 24000)]

    assert worth(*steps)[1] == 2000
    assert cost_after(*steps) == 2000


def test_stock_43_goods_join_what_was_counted_not_what_the_movements_said():
    """10 at 1,000, and 2 are really there: 8 more at 2,000 make 10 at 1,800."""
    assert cost_after(came_in(1, 10, 10000), counted(3, 2), came_in(9, 8, 16000)) == 1800


def test_stock_43_a_count_of_0_leaves_the_last_known_cost_until_goods_come():
    emptied = [came_in(1, 10, 10000), counted(3, 0)]

    assert cost_after(*emptied) == 1000
    assert cost_after(*emptied, came_in(9, 5, 6000)) == 1200


# The same movements, the same answer (STOCK-38).


class Purse:
    """A second working of the same rules, to check the walk with: it keeps the rupees on the shelf
    in exact fractions, where the walk keeps what one costs."""

    def __init__(self):
        self.number, self.value, self.last = Fraction(0), Fraction(0), None

    def take(self, steps):
        kind, quantity = steps[0].kind, sum(Fraction(step.quantity) for step in steps)
        if kind == MovementKind.CAME_IN:
            paid = sum(Fraction(step.cost) for step in steps)
            if self.number > 0 and self.last is not None:
                self.last = (self.value + paid) / (self.number + quantity)
            elif self.number <= 0 or paid:
                # All of it takes the price of these goods, but for stock of no known cost that only
                # free goods join.
                self.last = paid / quantity
            self.number += quantity
        else:
            self.number = quantity if kind == MovementKind.COUNTED else self.number - quantity
        self.value = self.number * (self.last or 0)
        return self.last


def a_history(dice, size, *, below_zero=True):
    """Made-up movements of one product in the order they happened, one moment to a list: goods of
    some days, sometimes two or three of one day, uses, and a count now and then."""
    moments, number = [], D(0)
    for day in range(1, size + 1):
        kind = dice.choices(list(MovementKind), weights=[3, 6, 1])[0]
        if not below_zero and number <= 0:
            kind = MovementKind.CAME_IN
        if kind == MovementKind.CAME_IN:
            some = [
                came_in(
                    day,
                    D(dice.randrange(1, 4000)) / 100,
                    # One in five is free.
                    D(dice.randrange(1, 5000000)) / 100 if dice.randrange(5) else 0,
                )
                for _ in range(dice.choice([1, 1, 1, 2, 3]))
            ]
            number += sum(step.quantity for step in some)
        elif kind == MovementKind.USED:
            most = 4000 if below_zero else int(number * 100)
            some = [used(day, D(dice.randrange(1, most + 1)) / 100)]
            number -= some[0].quantity
        else:
            number = max(number + D(dice.randrange(-300, 300)) / 100, D(0))
            some = [counted(day, number)]
        moments.append(some)
    return moments


def test_stock_38_the_walk_is_right_for_any_history_in_any_order_of_typing():
    """300 made-up products against a second working, each typed in another order too."""
    dice = random.Random(38)  # noqa: S311, made-up rows from a fixed seed, never a secret
    for _ in range(300):
        history = a_history(dice, dice.randrange(1, 40))
        steps = [step for some in history for step in some]
        walked = walk(steps)

        purse, at = Purse(), iter(walked)
        for some in history:
            expected = purse.take(some)
            for _step in some:
                row = next(at)
                if expected is None:
                    assert row.cost_per_unit is None
                else:
                    assert abs(Fraction(row.cost_per_unit) - expected) < Fraction(1, 10**15)
        assert Fraction(walked[-1].after) == purse.number

        dice.shuffle(steps)
        assert walk(steps) == walked


def test_stock_39_40_and_43_what_was_paid_is_what_was_used_lost_and_left():
    """While the shelf never goes below zero, no rupee is lost and none is made: 300 made-up
    products. Each figure is rounded to the paisa where it is added up, so each may be half a paisa
    away."""
    dice = random.Random(40)  # noqa: S311, made-up rows from a fixed seed, never a secret
    used_up = 0
    for _ in range(300):
        history = a_history(dice, dice.randrange(1, 60), below_zero=False)
        walked = walk([step for some in history for step in some])

        paid = sum(row.worth for row in walked if row.step.kind == MovementKind.CAME_IN)
        out = sum(row.worth for row in walked if row.step.kind == MovementKind.USED)
        moved = [(row, row.after - row.before) for row in walked]
        counts = [(row, by) for row, by in moved if row.step.kind == MovementKind.COUNTED]
        lost = sum(row.worth for row, by in counts if by < 0)
        found = sum(row.worth for row, by in counts if by > 0)
        last = walked[-1]
        left = last.after * last.cost_per_unit

        gap = abs(paid + found - out - lost - left)
        assert gap <= len(walked) * D("0.005") + D("0.000001")
        used_up += out > 0
    assert used_up > 200


# Read from the database.


@pytest.fixture
def workshop(db):
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return first_branch(StockMovement(workshop=workshop))


def move(product, quantity, day, hour=0, **more):
    return StockMovementFactory(
        workshop=product.workshop,
        product=product,
        quantity=D(quantity),
        happened_at=moment(day, hour),
        **more,
    )


def test_stock_32_the_page_reads_the_cost_of_this_branch_alone(workshop, branch):
    oil = ProductFactory(workshop=workshop)
    move(oil, "2", 1, cost=2400)
    move(oil, "5", 2, cost=5000)
    move(oil, "50", 2, cost=500000, branch=BranchFactory(workshop=workshop))

    history = stock_history_of(workshop, branch, UserFactory(), oil)

    assert rounded(history.cost_per_unit) == D("1057.14")
    # Each row of goods says what one of them cost, with its share of the bill's GST (STOCK-44).
    assert [row.shown_cost_per_unit for row in history.rows] == [1000, 1200]


def test_stock_42_a_product_nothing_moved_has_no_cost(workshop, branch):
    oil = ProductFactory(workshop=workshop)

    assert stock_history_of(workshop, branch, UserFactory(), oil).cost_per_unit is None
    assert costs_per_unit(workshop, branch, [oil.pk]) == {}


def test_stock_38_many_products_are_walked_in_one_query(
    workshop, branch, django_assert_num_queries
):
    oil, grease, counted_only = ProductFactory.create_batch(3, workshop=workshop)
    move(oil, "2", 1, cost=2400)
    move(oil, "5", 2, cost=5000)
    move(grease, "1", 1, cost=350)
    move(counted_only, "4", 1, counted=True)

    with django_assert_num_queries(1):
        costs = costs_per_unit(workshop, branch, [oil.pk, grease.pk, counted_only.pk])

    assert rounded(costs.pop(oil.pk)) == D("1057.14")
    assert costs == {grease.pk: 350, counted_only.pk: None}


def test_stock_13_a_counts_row_says_what_its_difference_is_worth(workshop, branch):
    """As the movements are now: the missing purchase, typed since, fills part of it."""
    oil = ProductFactory(workshop=workshop)
    move(oil, "2", 1, cost=2400)
    move(oil, "6", 5, 18, counted=True, said=2, reason="Found")
    user = UserFactory()
    assert stock_history_of(workshop, branch, user, oil).rows[0].worth == 4800

    move(oil, "3", 3, cost=2600)

    row = stock_history_of(workshop, branch, user, oil).rows[0]
    assert (row.difference, row.worth) == ("1 litre more", 1000)
    # Then the row says what the system said as it was counted, because it says another number now.
    assert row.said_then == "2"


def test_stock_43_what_a_count_found_of_free_goods_is_worth_0_and_never_not_known(workshop, branch):
    free, never_bought = ProductFactory.create_batch(2, workshop=workshop)
    move(free, "5", 1, cost=0)
    move(free, "3", 2, 18, counted=True, said=5, reason="Spilled")
    move(never_bought, "3", 2, 18, counted=True, said=0, reason="The first count")
    user = UserFactory()

    assert stock_history_of(workshop, branch, user, free).rows[0].worth == 0
    assert stock_history_of(workshop, branch, user, never_bought).rows[0].worth is None
    by_product = {
        row.product: row.worth for row in count_history_for(workshop, branch, with_costs=True).rows
    }
    assert by_product == {free: 0, never_bought: None}


def test_stock_9_the_look_says_what_each_difference_is_worth_only_when_asked(workshop, branch):
    oil, grease, new = ProductFactory.create_batch(3, workshop=workshop)
    move(oil, "10", 1, cost=10000)
    move(grease, "4", 1, cost=1400)
    rows = [shelf_of(workshop, branch, product) for product in (oil, grease, new)]
    typed = [
        TypedCount(row.product.pk, D(number), row.number)
        for row, number in zip(rows, ("8.5", "4", "2"), strict=True)
    ]

    look = look_at(workshop, branch, rows, typed, with_costs=True)

    assert look.same == 1
    # A product that nothing moved has no cost, so its difference has no value, and never 0.
    assert [(row.product, row.worth) for row in look.differing] == [(oil, 1500), (new, None)]
    for other in (look_at(workshop, branch, rows, typed), look_at(workshop, branch, rows, [])):
        assert [row.worth for row in other.differing] in ([None, None], [])


def test_stock_56_count_history_says_what_each_difference_was_worth_then(
    workshop, branch, django_assert_num_queries
):
    """By the cost of that moment, and by what the system said to the person who counted."""
    oil, grease = ProductFactory.create_batch(2, workshop=workshop)
    move(oil, "10", 1, cost=10000)
    move(oil, "8", 2, 18, counted=True, said=10, reason="Spilled")
    move(oil, "8", 3, cost=24000)
    move(oil, "17", 4, 18, counted=True, said=16, reason="Found")
    move(grease, "3", 5, 18, counted=True, said=0, reason="The first count")

    with django_assert_num_queries(3):
        rows = count_history_for(workshop, branch, with_costs=True).rows

    assert [(row.product, row.worth) for row in rows] == [(grease, None), (oil, 2000), (oil, 2000)]
    assert [row.worth for row in count_history_for(workshop, branch).rows] == [None] * 3


def test_stock_56_what_a_count_differs_by_is_read_as_the_movements_are_now(workshop, branch):
    """A purchase typed as 100 litres in place of 10, and a count that finds 10: 90 less than the
    system then said, worth 10,800. Once the quantity is put right nothing went missing, so the row
    never says 1,08,000: it says what the system says now."""
    oil = ProductFactory(workshop=workshop)
    typo = move(oil, "100", 1, cost=12000)
    move(oil, "10", 2, 18, counted=True, said=100, reason="Spilled")
    (row,) = count_history_for(workshop, branch, with_costs=True).rows
    assert (row.shown_change, row.worth, row.says_now) == ("-90", 10800, "")

    StockMovement.objects.filter(pk=typo.pk).update(quantity=10)

    (row,) = count_history_for(workshop, branch, with_costs=True).rows
    assert (row.shown_said, row.shown_change, row.worth, row.says_now) == ("100", "0", 0, "10")
