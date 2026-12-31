"""What a purchase has to ask before it is saved, and what it never asks
(apps/suppliers/purchase_check.py, docs/rules/stock.md): a bill that is here already, whether goods
came before their product was counted, and what the total has besides its lines."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.money import rounded
from apps.core.periods import financial_year_days, financial_year_of
from apps.inventory.models import StockMovement, Unit
from apps.inventory.selectors import right_after, start_of
from apps.inventory.tests.factories import ProductFactory, StockMovementFactory
from apps.suppliers.models import Purchase
from apps.suppliers.purchase_check import (
    NO_ANSWERS,
    Answers,
    Came,
    HadGst,
    LeftQuestion,
    Questions,
    TypedPurchase,
    check_purchase,
    figures_of,
    last_bill_had_gst,
    months_back,
    read_bill,
    twin_of,
    typed_as,
)
from apps.suppliers.purchase_money import WHY_LESS, WHY_MORE, BillFigures, WhyLeft
from apps.suppliers.tests.factories import PurchaseFactory, ShopFactory
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    ago,
    answered,
    branch_of,
    change_answered,
    counted,
    its_question,
    said_of,
    save,
    save_answered,
    saved_lines,
)
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

D = Decimal


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def shop(member):
    return ShopFactory(workshop=member.workshop, name="Malabar Lubes", stock=True)


@pytest.fixture
def oil(member):
    return ProductFactory(workshop=member.workshop, name="5W-30 Castrol Edge")


def check(shop, bill, answers=NO_ANSWERS, **more):
    return check_purchase(shop.workshop, branch_of(shop.workshop), shop, bill, answers, **more)


# A usual purchase (STOCK-37, STOCK-59).


@pytest.mark.parametrize(
    ("total", "figures"),
    [
        pytest.param("11800", BillFigures(D("11800"), D("1800")), id="GST under the products"),
        pytest.param("10000", BillFigures(D("10000")), id="GST inside, or none"),
    ],
)
def test_stock_37_a_usual_purchase_has_nothing_to_ask(shop, oil, total, figures):
    found = check(shop, a_bill(a_line(oil), total=total))

    assert found.figures == figures
    assert found.questions == Questions()
    assert found.questions.answered_by(NO_ANSWERS)


# The same bill typed twice (STOCK-36).


def twin(shop, bill, **more):
    return twin_of(shop.workshop, branch_of(shop.workshop), shop, bill, **more)


def older(shop, *, total="11800", bill_date=None, number="", **more):
    return PurchaseFactory(
        workshop=shop.workshop,
        shop=shop,
        total=D(total),
        gst=0,
        bill_date=bill_date or ago(5),
        bill_number=number,
        **more,
    )


def nothing_but(number, bill_date=None):
    """A bill whose number is typed first, before anything else of it."""
    return TypedPurchase(bill_date=bill_date, total=None, lines=(), bill_number=number)


@pytest.mark.parametrize(
    ("typed", "there"),
    [("INV/6530", "inv 6530"), ("KL-4521", "kl4521"), ("  b.2312", "B-2312"), ("45", "45")],
)
def test_stock_36_two_numbers_are_one_when_their_letters_and_digits_are(shop, oil, typed, there):
    first = older(shop, total="500", number=there, bill_date=date(2026, 5, 2))

    found = twin(shop, a_bill(a_line(oil), number=typed, bill_date=date(2026, 12, 1)))

    assert (found.purchase, found.same_number, found.is_another) == (first, True, False)
    # It is said as soon as the number is typed, before a line or the total is.
    assert twin(shop, nothing_but(typed, date(2026, 12, 1))).purchase == first


@pytest.mark.parametrize(
    ("typed", "there"), [("4521", "14521"), ("4521", "4512"), ("-", "."), ("", "")]
)
def test_stock_36_another_number_or_none_finds_nothing(shop, oil, typed, there):
    older(shop, total="500", number=there, bill_date=date(2026, 5, 2))

    assert twin(shop, a_bill(a_line(oil), number=typed, bill_date=date(2026, 12, 1))) is None


def test_stock_36_the_same_number_in_another_financial_year_is_another_bill(shop, oil):
    older(shop, number="4521", bill_date=date(2026, 3, 31))

    assert twin(shop, a_bill(a_line(oil), number="4521", bill_date=date(2026, 4, 1))) is None


def test_stock_36_while_the_date_is_empty_the_number_is_looked_for_in_this_financial_year(shop):
    _first, last_of_the_year_before = financial_year_days(financial_year_of(ago(0)) - 1)
    older(shop, number="45", bill_date=last_of_the_year_before)
    assert twin(shop, nothing_but("45")) is None

    this_year = older(shop, number="45", bill_date=ago(0))
    assert twin(shop, nothing_but("45")).purchase == this_year


@pytest.mark.parametrize(
    ("days", "total", "asks"),
    [
        pytest.param(5, "11800", True, id="the same date and total"),
        pytest.param(4, "11800", False, id="another date, like next week's same refill"),
        pytest.param(5, "11801", False, id="another total"),
    ],
)
@pytest.mark.parametrize("number", ["", "4512"])
def test_stock_36_the_same_date_with_the_same_total_asks_whatever_the_numbers_say(
    shop, oil, days, total, asks, number
):
    """One of two numbers may be a slip, like 4521 and 4512."""
    older(shop, number="4521")

    found = twin(shop, a_bill(a_line(oil), total=total, number=number, bill_date=ago(days)))

    assert (found is not None) is asks
    assert not (found and found.same_number)


def test_stock_36_of_several_the_same_number_comes_first_then_the_newest(shop, oil):
    # Days of one financial year, because the numbers start again each April.
    day = date(2026, 12, 19)
    older(shop, bill_date=day)
    newest = older(shop, bill_date=day)
    bill = a_bill(a_line(oil), total="11800", bill_date=day)
    assert twin(shop, bill).purchase == newest

    # By its date, whichever was typed first.
    numbered = older(shop, total="700", number="4521", bill_date=date(2026, 11, 19))
    older(shop, total="700", number="4521", bill_date=date(2026, 11, 2))
    bill = replace(bill, bill_number="4521")
    assert twin(shop, bill).purchase == numbered


def test_stock_36_of_two_older_bills_with_one_number_the_closest_is_shown(shop, oil):
    """A shop used number 7 twice. A yes to "It is another bill" about the wrong one of them would
    let a copy of the other one through."""
    first = older(shop, number="7", total="8000", bill_date=ago(20))
    second = older(shop, number="7", total="4000", bill_date=ago(3))

    def shown(total, days):
        bill = a_bill(a_line(oil), total=total, number="7", bill_date=ago(days))
        return twin(shop, bill).purchase

    # A copy of each, then the first one printed again with a product more, then another bill.
    assert [shown("8000", 20), shown("4000", 3)] == [first, second]
    assert [shown("9500", 20), shown("900", 1)] == [first, second]


def test_stock_36_only_this_shops_purchases_in_this_branch_are_looked_at(shop, oil):
    older(ShopFactory(workshop=shop.workshop, stock=True))
    older(shop, branch=BranchFactory(workshop=shop.workshop))
    itself = older(shop)
    bill = a_bill(a_line(oil), total="11800", bill_date=ago(5))

    assert twin(shop, bill).purchase == itself
    # A change that brings in nothing of its own finds nothing, not even itself.
    assert twin(shop, bill, but=itself) is None


def test_stock_36_a_tick_counts_for_the_older_bill_it_was_set_for_alone(shop, oil):
    first = older(shop, number="45", bill_date=ago(0))
    paper = a_bill(a_line(oil), number="45")
    ticked = Answers(another=first.pk)

    assert twin(shop, paper, another=first.pk).is_another
    assert check(shop, paper, ticked).questions.answered_by(ticked)

    # Someone else saves one more of that number meanwhile: the page asks about that one.
    newer = older(shop, number="45", bill_date=ago(0))
    asked = check(shop, paper, ticked).questions
    assert (asked.twin.purchase, asked.twin.is_another) == (newer, False)
    assert not asked.answered_by(ticked)


def test_stock_36_a_year_of_bills_is_read_in_one_query(shop, oil, django_assert_num_queries):
    for number in range(12):
        older(shop, number=f"B/{number}", bill_date=ago(0))

    place = (shop.workshop, branch_of(shop.workshop), shop)

    # The year's, the one that is found with who typed it, and its lines.
    with django_assert_num_queries(3):
        found = twin_of(*place, nothing_but("b 7"))
    assert found.purchase.bill_number == "B/7"
    with django_assert_num_queries(0):
        assert twin_of(*place, nothing_but("")) is None


# A date that may be a year wrong (STOCK-26).


@pytest.mark.parametrize(
    ("days", "months"), [(0, None), (90, None), (91, 3), (336, 11), (365, 12), (900, 30)]
)
def test_stock_26_a_date_more_than_90_days_back_says_how_many_months(shop, oil, days, months):
    typed = a_bill(a_line(oil), bill_date=ago(days))

    assert months_back(typed) == months
    # The date that a saved purchase has already says nothing, and a new one on it does.
    itself = older(shop, bill_date=ago(days))
    assert months_back(typed, itself) is None
    assert months_back(typed, older(shop, bill_date=ago(1000))) == months
    assert months_back(nothing_but("45")) is None


# What the total has besides its lines (STOCK-24).


def test_stock_24_the_question_starts_with_the_gst_when_the_last_bill_had_it(shop, oil):
    bill = a_bill(a_line(oil), total="11300")
    # No bill before it: the paper says it, and the box is empty.
    assert check(shop, bill).questions.left == LeftQuestion(D("10000"), D("0"), D("11300"))

    older(shop, total="590", bill_date=ago(9)).__class__.objects.update(gst=D("90"))

    question = check(shop, bill).questions.left
    assert (question.gst, question.left, question.amount, question.is_more) == (
        1800,
        -500,
        500,
        False,
    )
    assert question.choices == list(WHY_LESS)


def test_stock_59_the_last_bill_is_the_newest_by_its_date(shop, oil):
    branch = branch_of(shop.workshop)
    had_it = lambda but=None: last_bill_had_gst(shop.workshop, branch, shop, but=but)  # noqa: E731
    assert not had_it()

    first = older(shop, bill_date=ago(9))
    first.gst = D("1800")
    first.save()
    assert had_it()
    # Typed later, for an earlier day: the first is still the last one.
    older(shop, total="300", bill_date=ago(20))
    assert had_it()
    assert not had_it(but=first)
    # Of one day, the one typed last; and one of free goods alone says nothing.
    older(shop, total="0", bill_date=ago(1))
    assert had_it()
    older(shop, total="300", bill_date=ago(9))
    assert not had_it()


def test_stock_59_a_last_bill_that_a_credit_paid_whole_still_says_its_gst(shop, oil):
    """Free goods alone say nothing; this one says what its paper printed."""
    plain = {"total": D("10000"), "gst": D("0")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, bill_date=ago(9), **plain)
    paid = {"total": D("0"), "gst": D("1800"), "discount": D("11800")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, bill_date=ago(2), **paid)
    place = (shop.workshop, branch_of(shop.workshop), shop)

    assert last_bill_had_gst(*place) is True
    free = {"total": D("0"), "gst": D("0"), "discount": D("0")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, bill_date=ago(1), **free)
    assert last_bill_had_gst(*place) is True
    PurchaseFactory(workshop=shop.workshop, shop=shop, **free | {"discount": D("9000")})
    assert last_bill_had_gst(*place) is False


def test_stock_24_the_gst_typed_in_the_box_moves_what_is_left(shop, oil):
    bill = a_bill(a_line(oil), total="10500")

    asked = check(shop, bill, Answers(gst=D("500")))
    half = check(shop, bill, Answers(gst=D("250")))

    # Another rate, 5%, explains it all: nothing is left to answer.
    assert (asked.questions.left.left, asked.questions.left.choices) == (0, [])
    assert asked.figures == BillFigures(D("10500"), D("500"))
    assert (half.questions.left.left, half.questions.left.choices) == (250, list(WHY_MORE))
    assert half.figures is None


@pytest.mark.parametrize("why", [WhyLeft.WRONG, WhyLeft.DISCOUNT, "", "sent by hand"])
def test_stock_24_an_answer_that_does_not_fit_what_is_left_is_none(oil, why):
    # The bill says more, so a discount does not explain it.
    bill = a_bill(a_line(oil), total="12300")

    assert figures_of(bill, Answers(gst=D("1800"), why=why)) is None


# Goods whose product was counted since their bill's day (STOCK-11, ADR-0048).


def asks_of(shop, bill, answers=NO_ANSWERS, **more):
    """What the counts ask of a bill, each as its product, how many and its two answers."""
    return check(shop, bill, answers, **more).questions.counts


def shelves_of(question):
    """What the shelf says after each answer, and whether that is what it says now."""
    return [(one.came, one.shown_shelf, one.stays) for one in question.choices]


@pytest.mark.parametrize(
    ("days", "asks"),
    [
        pytest.param(4, True, id="a bill older than the count"),
        pytest.param(3, True, id="of the very day"),
        pytest.param(2, False, id="a bill dated after it"),
    ],
)
def test_stock_11_a_count_of_the_bills_day_or_later_asks_whether_the_goods_came_before_it(
    shop, oil, days, asks
):
    counted(oil, "20", days_ago=3)
    bill = a_bill(a_line(oil, "16"), bill_date=ago(days))

    questions = asks_of(shop, bill)

    assert [one.product for one in questions] == ([oil] if asks else [])
    for one in questions:
        assert (one.shown_counted, one.shown_many, one.is_open) == ("20 litres", "16", True)
        assert one.shelf.counted_on == ago(3)
        assert shelves_of(one) == [
            (Came.BEFORE, "20 litres", True),
            (Came.AFTER, "36 litres", False),
        ]
        assert not check(shop, bill).questions.answered_by(NO_ANSWERS)


def test_stock_11_a_count_at_midnight_is_of_the_day_that_starts(shop, oil):
    counted(oil, "20", days_ago=2, hour=0)

    assert asks_of(shop, a_bill(a_line(oil), bill_date=ago(2)))
    assert not asks_of(shop, a_bill(a_line(oil), bill_date=ago(1)))


def test_stock_11_with_no_date_or_no_count_nothing_is_asked(shop, oil):
    other = BranchFactory(workshop=shop.workshop)
    counted(oil, "20", branch=other)
    assert not asks_of(shop, a_bill(a_line(oil), bill_date=ago(5)))

    counted(oil, "20")
    assert asks_of(shop, a_bill(a_line(oil), bill_date=ago(5)))
    assert not asks_of(shop, replace(a_bill(a_line(oil)), bill_date=None))


def test_stock_11_a_product_is_asked_about_once_with_its_rows_together(shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    never_counted = ProductFactory(workshop=shop.workshop)
    counted(oil, "20", days_ago=1)
    counted(grease, "2", days_ago=0, hour=0)
    lines = a_line(oil, "16"), a_line(grease, "1"), a_line(never_counted), a_line(oil, "8")

    questions = asks_of(shop, a_bill(*lines, bill_date=ago(2)))

    assert [(one.product, one.many) for one in questions] == [(oil, 24), (grease, 1)]
    assert [one.is_one for one in questions] == [False, True]
    assert shelves_of(questions[0])[1] == (Came.AFTER, "44 litres", False)


def test_stock_11_of_two_counts_the_last_one_asks(shop, oil):
    counted(oil, "5", days_ago=4)
    counted(oil, "21", days_ago=2)

    (question,) = asks_of(shop, a_bill(a_line(oil, "16"), bill_date=ago(6)))

    assert (question.shown_counted, question.shelf.counted_on) == ("21 litres", ago(2))


def test_stock_11_the_answers_say_the_shelf_as_it_is_now_not_as_it_was_counted(shop, oil):
    """20 were counted, and 5 used since."""
    counted(oil, "20", days_ago=3)
    StockMovementFactory(
        workshop=shop.workshop,
        product=oil,
        used=True,
        quantity=D("5"),
        happened_at=start_of(ago(1)),
    )

    (question,) = asks_of(shop, a_bill(a_line(oil, "16"), bill_date=ago(5)))

    assert question.shown_counted == "20 litres"
    assert shelves_of(question) == [
        (Came.BEFORE, "15 litres", True),
        (Came.AFTER, "31 litres", False),
    ]


def test_stock_11_its_words_speak_of_one_piece_as_one(shop):
    blade = ProductFactory(workshop=shop.workshop, unit=Unit.PIECE)
    counted(blade, "4")

    (one,) = asks_of(shop, a_bill(a_line(blade, "1"), bill_date=ago(1)))
    (two,) = asks_of(shop, a_bill(a_line(blade, "2"), bill_date=ago(1)))

    assert (one.is_one, two.is_one) == (True, False)
    assert shelves_of(one)[1] == (Came.AFTER, "5 pieces", False)


def test_stock_11_yes_puts_the_goods_at_the_start_of_their_day_and_no_right_after_the_count(
    shop, oil
):
    count = counted(oil, "20", days_ago=2)
    lines = a_line(oil, "16"), a_line(oil, "8")
    bill = a_bill(*lines, bill_date=ago(4))
    (question,) = asks_of(shop, bill)

    for came, moment in (
        (Came.BEFORE, start_of(ago(4))),
        (Came.AFTER, right_after(count.happened_at)),
    ):
        found = check(shop, bill, said_of(question, came))
        assert found.moments == [moment, moment]
        assert found.questions.counts[0].answer == came
        assert found.questions.answered_by(said_of(question, came))


def test_stock_37_an_answer_goes_with_the_count_and_the_quantity_it_was_about(shop, oil):
    counted(oil, "20", days_ago=2)
    bill = a_bill(a_line(oil, "16"), bill_date=ago(4))
    (question,) = asks_of(shop, bill)
    yes = said_of(question, Came.BEFORE)

    def holds(typed):
        (now,) = asks_of(shop, typed, yes)
        return now.answer == Came.BEFORE

    assert holds(bill)
    # The same goods on another day before the count, or written another way, are the same question.
    assert holds(replace(bill, bill_date=ago(3)))
    assert holds(a_bill(a_line(oil, "16.00"), bill_date=ago(4), number="45", total="500"))
    # Another quantity asks again, and so does a new count.
    assert not holds(a_bill(a_line(oil, "14"), bill_date=ago(4)))
    assert not holds(a_bill(a_line(oil, "16"), a_line(oil, "8"), bill_date=ago(4)))
    counted(oil, "20", days_ago=1)
    assert not holds(bill)


def test_stock_37_nothing_picked_leaves_the_question_open(shop, oil):
    counted(oil, "20", days_ago=1)
    bill = a_bill(a_line(oil), bill_date=ago(1))
    (question,) = asks_of(shop, bill)

    assert asks_of(shop, bill, said_of(question, ""))[0].is_open


# On a change goods keep their side of the last count (STOCK-64, ADR-0048).


@pytest.fixture
def in_the_count(member, shop, oil):
    """16 litres of a bill of 9 days ago, which came before 20 were counted 5 days ago."""
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(9)))
    counted(oil, "20", days_ago=5)
    return purchase


@pytest.fixture
def after_the_count(member, shop, oil):
    """The same bill, whose goods came after that count: the shelf says 36."""
    counted(oil, "20", days_ago=5)
    bill = a_bill(a_line(oil, "16"), bill_date=ago(9))
    return save_answered(member, shop, bill, came=Came.AFTER)


def dated(purchase, day, **more):
    """A saved purchase as typed with another date, and another quantity or amount when it is
    given."""
    typed = typed_as(purchase, saved_lines(purchase))
    first, *rest = typed.lines
    figures = {box: D(figure) for box, figure in more.items() if figure is not None}
    return replace(typed, bill_date=day, lines=(replace(first, **figures), *rest))


def change_check(purchase, typed, answers=NO_ANSWERS):
    lines = saved_lines(purchase)
    return check(purchase.shop, typed, answers, purchase=purchase, lines=lines)


def test_stock_64_a_change_shows_the_answer_its_goods_have(member, oil, in_the_count):
    question = its_question(member, in_the_count, oil)

    assert (question.answer, question.stands, question.moves_goods) == (Came.BEFORE,) * 2 + (False,)
    # The other answer would move them: the shelf says 20 now, and 36 after it.
    assert shelves_of(question) == [
        (Came.BEFORE, "20 litres", True),
        (Came.AFTER, "36 litres", False),
    ]
    itself = dated(in_the_count, ago(9))
    assert change_check(in_the_count, itself).questions.answered_by(NO_ANSWERS)


def test_stock_64_goods_that_came_after_the_count_say_so_too(member, oil, after_the_count):
    question = its_question(member, after_the_count, oil)

    assert question.answer == Came.AFTER
    assert shelves_of(question) == [
        (Came.BEFORE, "20 litres", False),
        (Came.AFTER, "36 litres", True),
    ]


@pytest.mark.parametrize("kind", ["in_the_count", "after_the_count"])
def test_stock_64_a_change_of_anything_else_moves_no_goods(request, kind):
    """Neither another quantity, nor an amount, nor a date on the same side of the count asks."""
    purchase = request.getfixturevalue(kind)
    (line,) = saved_lines(purchase)
    side = its_question(purchase_member(purchase), purchase, line.product).answer

    for more in ({"quantity": "14"}, {"amount": "9000"}, {}):
        found = change_check(purchase, dated(purchase, ago(9), **more))
        assert found.moments == [line.movement.happened_at]
        assert found.questions.open_on_the_page == 0
    # The day of the count is a day before it, for a paper: the goods stay on their side.
    for day in (ago(12), ago(7), ago(5)):
        found = change_check(purchase, dated(purchase, day))
        assert [one.answer for one in found.questions.counts] == [side]
        assert found.questions.answered_by(NO_ANSWERS)
        count = found.questions.counts[0].shelf.counted_at
        assert found.moments == [start_of(day) if side == Came.BEFORE else right_after(count)]


def purchase_member(purchase):
    """Someone of a purchase's workshop, for its page."""
    return MembershipFactory(workshop=purchase.workshop, role=Role.OFFICE)


def test_stock_64_a_date_put_right_over_a_count_asks_again(member, oil, in_the_count):
    """The bill of the 19th is put right to the 22nd, over a count of the 21st with its 16 litres in
    it: with no question they were added to it, 12,156 of oil that is not there."""
    (line,) = saved_lines(in_the_count)
    later = dated(in_the_count, ago(3))

    question = its_question(member, in_the_count, oil, later)

    assert (question.is_open, question.stands, question.moves_goods) == (True, "", False)
    assert shelves_of(question) == [
        (Came.BEFORE, "20 litres", True),
        (Came.AFTER, "36 litres", False),
    ]
    # Yes keeps the place they have, before the count; no puts them at the start of the new day.
    for came, moment in (
        (Came.BEFORE, line.movement.happened_at),
        (Came.AFTER, start_of(ago(3))),
    ):
        found = change_check(in_the_count, later, said_of(question, came))
        assert found.moments == [moment]
        assert found.questions.answered_by(said_of(question, came))


def test_stock_64_an_answer_that_nobody_touched_is_none_for_a_date_on_the_other_side(
    member, oil, in_the_count
):
    """The page sends the question it opened with, and that nobody picked anything in it."""
    untouched = said_of(its_question(member, in_the_count, oil), "")

    there_and_back = [ago(3), ago(9)]
    is_open = [
        change_check(in_the_count, dated(in_the_count, day), untouched).questions.counts[0].is_open
        for day in there_and_back
    ]
    # And back at the date it had, the goods stand where they stood.
    assert is_open == [True, False]


def test_stock_37_what_was_picked_about_an_older_count_leaves_the_next_one_open(
    member, oil, in_the_count
):
    """A person puts the answer right while someone counts again. Their word was about the count
    they saw, and is neither taken for the new one nor dropped without a word."""
    after = said_of(its_question(member, in_the_count, oil), Came.AFTER)
    counted(oil, "20", days_ago=1)

    (question,) = change_check(in_the_count, dated(in_the_count, ago(9)), after).questions.counts

    assert (question.stands, question.is_open) == (Came.BEFORE, True)


@pytest.mark.parametrize("came", [Came.BEFORE, Came.AFTER])
def test_stock_64_what_a_person_picked_holds_whatever_date_they_type_then(
    member, oil, in_the_count, came
):
    """It is about the shelf on the day of the count, and no date of a paper changes that."""
    picked = said_of(its_question(member, in_the_count, oil), came)

    for day in (ago(3), ago(9), ago(6)):
        (question,) = change_check(in_the_count, dated(in_the_count, day), picked).questions.counts
        assert question.answer == came


def test_stock_11_a_yes_for_new_goods_holds_when_the_date_is_put_past_the_count(shop, oil):
    """The date was read wrong, and the answer was given already. With no word about it the goods
    were added to a count that had them."""
    counted(oil, "20", days_ago=5)
    first = a_bill(a_line(oil, "16"), bill_date=ago(7))
    (question,) = asks_of(shop, first)
    later = replace(first, bill_date=ago(4))

    found = check(shop, later, said_of(question, Came.BEFORE))

    (held,) = found.questions.counts
    assert (held.answer, shelves_of(held)[0]) == (Came.BEFORE, (Came.BEFORE, "20 litres", True))
    # Before the count, on its own day, because the paper's day is after it.
    assert found.moments == [start_of(ago(5))]
    # A no agrees with the later date, and stays in sight. With no answer nothing is asked there.
    found = check(shop, later, said_of(question, Came.AFTER))
    assert [one.answer for one in found.questions.counts] == [Came.AFTER]
    assert found.moments == [start_of(ago(4))]
    for said in (said_of(question, ""), NO_ANSWERS):
        found = check(shop, later, said)
        assert (found.questions.counts, found.moments) == ([], [start_of(ago(4))])


@pytest.mark.parametrize("more", [["10"], ["16", "6"]], ids=["put right", "a second can size"])
def test_stock_37_a_yes_is_asked_for_again_with_another_quantity_at_a_later_date_too(
    shop, oil, more
):
    """Counted, said so, then the date put past that count, and then the quantity. Dropped, the
    goods were added to the count that had them."""
    counted(oil, "20", days_ago=5)
    (question,) = asks_of(shop, a_bill(a_line(oil, "16"), bill_date=ago(7)))
    later = a_bill(*(a_line(oil, many) for many in more), bill_date=ago(4))

    (again,) = asks_of(shop, later, said_of(question, Came.BEFORE))

    assert again.is_open
    # A no needs none: the goods stand after that count by their date.
    assert asks_of(shop, later, said_of(question, Came.AFTER)) == []


def test_stock_64_a_no_holds_when_the_date_goes_back_before_the_count(member, shop, oil):
    """The purchase was typed before the count, which found all of it, so nothing is asked of it by
    itself. A person said at a later date that its goods came after that count."""
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(9)))
    typed_days_ago(purchase, 9)
    counted(oil, "16", days_ago=5)
    assert its_question(member, purchase, oil) is None
    question = its_question(member, purchase, oil, dated(purchase, ago(3)))

    back = change_check(purchase, dated(purchase, ago(7)), said_of(question, Came.AFTER))

    assert [one.answer for one in back.questions.counts] == [Came.AFTER]
    assert back.moments == [right_after(question.shelf.counted_at)]


def test_stock_64_the_other_way_a_date_put_right_asks_too(member, shop, oil):
    """The bill was dated after the count, so nothing asked. Its date was read wrong."""
    counted(oil, "20", days_ago=5)
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(3)))
    earlier = dated(purchase, ago(9))
    question = its_question(member, purchase, oil, earlier)

    assert question.is_open
    assert shelves_of(question) == [
        (Came.BEFORE, "20 litres", False),
        (Came.AFTER, "36 litres", True),
    ]
    yes = change_check(purchase, earlier, said_of(question, Came.BEFORE))
    no = change_check(purchase, earlier, said_of(question, Came.AFTER))
    assert yes.moments == [start_of(ago(9))]
    assert no.moments == [right_after(question.shelf.counted_at)]


def test_stock_64_a_yes_for_a_later_date_holds_on_the_next_change(member, oil, in_the_count):
    """Its bill is dated after the count that has its goods in it, and that was asked about."""
    (line,) = saved_lines(in_the_count)
    in_the_count.bill_date = ago(3)
    in_the_count.save()

    question = its_question(member, in_the_count, oil)
    assert (question.answer, question.stands) == (Came.BEFORE, Came.BEFORE)
    # One more day later says nothing new; and a day before the count agrees with the answer.
    for day, moment in ((ago(2), line.movement.happened_at), (ago(6), start_of(ago(6)))):
        found = change_check(in_the_count, dated(in_the_count, day))
        assert found.questions.answered_by(NO_ANSWERS)
        assert found.moments == [moment]
    # The other answer puts them at the start of their bill's day.
    no = said_of(question, Came.AFTER)
    assert change_check(in_the_count, dated(in_the_count, ago(3)), no).moments == [start_of(ago(3))]


@pytest.mark.parametrize(
    ("kind", "moment"),
    [
        ("in_the_count", lambda count: right_after(count)),
        ("after_the_count", lambda _count: start_of(ago(9))),
    ],
)
def test_stock_64_a_wrong_answer_is_put_right_on_the_change(request, oil, kind, moment):
    purchase = request.getfixturevalue(kind)
    question = its_question(purchase_member(purchase), purchase, oil)
    other = Came.AFTER if question.answer == Came.BEFORE else Came.BEFORE

    found = change_check(purchase, dated(purchase, ago(9)), said_of(question, other))

    (put_right,) = found.questions.counts
    assert (put_right.answer, put_right.moves_goods) == (other, True)
    assert found.moments == [moment(question.shelf.counted_at)]


@pytest.mark.parametrize("kind", ["in_the_count", "after_the_count"])
def test_stock_64_a_product_that_is_new_on_the_bill_is_asked_about_and_more_of_one_there_is_not(
    request, shop, oil, kind
):
    purchase = request.getfixturevalue(kind)
    side = its_question(purchase_member(purchase), purchase, oil).answer
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    counted(grease, "2", days_ago=5)
    (line,) = saved_lines(purchase)
    itself = dated(purchase, ago(9))
    more = replace(itself, lines=(*itself.lines, a_line(oil, "8", "8000"), a_line(grease, "1")))

    found = change_check(purchase, more)

    asked = {one.product: (one.many, one.answer) for one in found.questions.counts}
    assert asked == {oil: (24, side), grease: (1, "")}
    # The can that was forgotten joins the others where they stand, on their side of the count.
    assert found.moments[:2] == [line.movement.happened_at] * 2


def test_stock_64_a_purchase_typed_before_the_last_count_shows_no_question(
    member, oil, after_the_count
):
    """Its goods were on the shelf when it was counted again, and nobody was asked about that. So an
    old purchase opens with no question, also for a page that was open meanwhile, and still sends
    the older one with the answer that nobody touched."""
    untouched = said_of(its_question(member, after_the_count, oil), "")
    typed_days_ago(after_the_count, 3)
    counted(oil, "36", days_ago=1)
    (line,) = saved_lines(after_the_count)

    for quantity, answers in ((None, NO_ANSWERS), ("14", NO_ANSWERS), (None, untouched)):
        typed = dated(after_the_count, ago(9), quantity=quantity)
        found = change_check(after_the_count, typed, answers)
        assert found.questions.counts == []
        assert found.moments == [line.movement.happened_at]
    # A date put right over that count is asked about all the same.
    (question,) = change_check(after_the_count, dated(after_the_count, ago(0))).questions.counts
    assert (question.is_open, question.shown_counted) == (True, "36 litres")


@pytest.mark.parametrize(
    ("found", "is_shown"),
    [
        pytest.param("4", True, id="none of the 16"),
        pytest.param("12", True, id="half of them"),
        pytest.param("12.5", False, id="a little spilled, or used and not typed"),
        pytest.param("20", False, id="all of them"),
    ],
)
def test_stock_64_goods_that_their_count_did_not_find_may_be_put_right(
    member, shop, oil, found, is_shown
):
    """Office typed the bill that a shop sent ahead. An owner counted that evening, and the goods
    came the next day. Each did right, and the shelf says 4 where 20 are."""
    counted(oil, "4", days_ago=9)
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(5)))
    typed_days_ago(purchase, 5)
    counted(oil, found, days_ago=4, said=D("20"), reason="" if found == "20" else "Not here")

    question = its_question(member, purchase, oil)

    assert (question is not None) == is_shown
    if is_shown:
        assert question.answer == Came.BEFORE
        after = change_check(purchase, dated(purchase, ago(5)), said_of(question, Came.AFTER))
        assert after.moments == [right_after(question.shelf.counted_at)]


def test_stock_64_a_product_put_on_later_is_shown_with_its_own_answer(member, shop, oil):
    """The purchase was typed before the grease was counted, and its grease after that."""
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(9)))
    typed_days_ago(purchase, 8)
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    for product in (oil, grease):
        counted(product, "20", days_ago=5)
    itself = dated(purchase, ago(9))
    more = replace(itself, total=D("11000"), lines=(*itself.lines, a_line(grease, "4", "1000")))
    change_answered(member, purchase, {"lines", "total"}, more, came=Came.BEFORE)

    questions = change_check(purchase, dated(purchase, ago(9))).questions.counts

    assert [(one.product, one.answer) for one in questions] == [(grease, Came.BEFORE)]


def typed_days_ago(purchase, days):
    """A purchase that was typed so many days ago, with its goods."""
    moment = timezone.now() - timedelta(days=days)
    Purchase.objects.filter(pk=purchase.pk).update(typed_at=moment)
    lines = [line.movement_id for line in saved_lines(purchase)]
    StockMovement.objects.filter(pk__in=lines).update(typed_at=moment)
    purchase.refresh_from_db()


def test_stock_64_a_new_date_never_carries_goods_over_an_older_count(member, shop, oil):
    """They came after the first count, as a person said, and the second one has them. The number is
    the last count's either way; but over the first one they made a loss that never was, and beside
    the second a find of the same."""
    counted(oil, "4", days_ago=8)
    bill = a_bill(a_line(oil, "16"), bill_date=ago(9))
    purchase = save_answered(member, shop, bill, came=Came.AFTER)
    (line,) = saved_lines(purchase)
    counted(oil, "20", days_ago=2)

    for day in (ago(10), ago(8)):
        assert change_check(purchase, dated(purchase, day)).moments == [line.movement.happened_at]
    # Between the two counts no older one is in the way, so they go to their bill's day.
    assert change_check(purchase, dated(purchase, ago(5))).moments == [start_of(ago(5))]


def test_stock_64_goods_an_older_count_had_stay_before_it_too(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(9)))
    (line,) = saved_lines(purchase)
    counted(oil, "20", days_ago=7)
    counted(oil, "20", days_ago=3)

    found = change_check(purchase, dated(purchase, ago(5)))

    assert found.moments == [line.movement.happened_at]
    assert found.questions.answered_by(NO_ANSWERS)


def test_stock_64_goods_that_stand_on_both_sides_of_a_count_are_asked_about(member, shop, oil):
    """No save makes such goods. One moved by hand is asked about all the same, and never
    guessed."""
    purchase = save(member, shop, a_bill(a_line(oil, "16"), a_line(oil, "8"), bill_date=ago(9)))
    counted(oil, "20", days_ago=5)
    first, second = saved_lines(purchase)
    second.movement.happened_at = start_of(ago(3))
    second.movement.save()
    later = dated(purchase, ago(2))

    question = its_question(member, purchase, oil, later)

    assert question.is_open
    # The 8 stand after the count now, so without the bill's goods the shelf says 20.
    assert [one.shown_shelf for one in question.choices] == ["20 litres", "44 litres"]
    yes = change_check(purchase, later, said_of(question, Came.BEFORE))
    assert yes.moments == [first.movement.happened_at] * 2


def test_stock_64_goods_that_stand_on_another_day_than_their_bill_stay_there(member, shop, oil):
    """A purchase from before one date: its bill is of the 15th, and its goods stand on the 16th."""
    purchase = save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(5)))
    purchase.bill_date = ago(6)
    purchase.save()
    (line,) = saved_lines(purchase)

    cheaper = replace(dated(purchase, ago(6)), total=D("9000"))
    assert change_check(purchase, cheaper).moments == [line.movement.happened_at]
    # Another date takes them along.
    assert change_check(purchase, dated(purchase, ago(7))).moments == [start_of(ago(7))]


# What is open on the page, and an answer that counts only for the card a person saw (STOCK-37).


def test_stock_37_what_the_page_asks_at_its_own_places_comes_before_the_card(shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    counted(oil, "12", days_ago=4)
    counted(grease, "2", days_ago=1)
    older(shop, total="23600", bill_date=ago(4))
    bill = a_bill(a_line(oil), a_line(grease), total="23600", bill_date=ago(4))
    bill = replace(bill, total=D("24000"), bill_number="7")
    older(shop, total="500", number="7", bill_date=ago(4))

    questions = check(shop, bill, Answers(gst=D("3600"))).questions

    assert (questions.open_on_the_page, len(questions.counts)) == (3, 2)
    assert questions.left.left == 400
    all_of_it = answered(questions, another=True, came=Came.BEFORE, why=WhyLeft.CHARGE)
    # The card's own answer is not enough while one of the others is open.
    for missing in ({"another": None}, {"said": {}}):
        given = replace(all_of_it, **missing)
        assert not check(shop, bill, given).questions.answered_by(given)
    assert check(shop, bill, all_of_it).questions.open_on_the_page == 0
    assert check(shop, bill, all_of_it).questions.answered_by(all_of_it)


def test_stock_37_the_cards_answers_count_only_with_the_token_of_what_was_asked(shop, oil):
    bill = a_bill(a_line(oil), total="12300")
    given = {"gst": D("1800"), "why": WhyLeft.CHARGE}
    questions = check(shop, bill, Answers(gst=D("1800"))).questions

    assert questions.answered_by(Answers(asked=questions.token, **given))
    for missing in ({"why": ""}, {"why": WhyLeft.WRONG}, {"why": WhyLeft.DISCOUNT}):
        assert not questions.answered_by(Answers(asked=questions.token, **(given | missing)))
    assert not questions.answered_by(Answers(**given))
    assert not questions.answered_by(Answers(asked="0" * 16, **given))


def test_stock_37_another_figure_on_the_card_makes_another_token(shop, oil):
    bill = a_bill(a_line(oil), total="12300")

    def token(typed=bill, **answers):
        return check(shop, typed, Answers(**answers)).questions.token

    # Nothing typed in the GST box, and 0, are one card.
    assert token() == token(gst=D("0")) == token(gst=D("0.00")) != ""
    others = {token(), token(gst=D("1800")), token(replace(bill, total=D("12301")))}
    assert len(others) == 3
    assert token(replace(bill, total=D("11800"))) == ""


def test_with_nothing_to_ask_there_is_nothing_to_answer():
    assert Questions().answered_by(NO_ANSWERS)
    assert Questions().open_on_the_page == 0


# A change asks about what it changes (STOCK-28, STOCK-36).


def saved_with_a_discount(member, shop, oil, **bill):
    return save_answered(
        member,
        shop,
        a_bill(a_line(oil), total="11300", **bill),
        gst=D("1800"),
        why=WhyLeft.DISCOUNT,
    )


def check_change(purchase, answers=NO_ANSWERS, **changes):
    """What a change of these boxes of a purchase would ask."""
    lines = saved_lines(purchase)
    typed = replace(typed_as(purchase, lines), **changes)
    return check(purchase.shop, typed, answers, purchase=purchase, lines=lines)


def test_stock_28_the_figures_stay_until_an_amount_or_the_total_changes(member, shop, oil):
    purchase = saved_with_a_discount(member, shop, oil)
    (line,) = saved_lines(purchase)

    another_quantity = (a_line(oil, "9", "10000", key=line.pk),)
    found = check_change(purchase, lines=another_quantity, bill_date=ago(1), bill_number="4521")
    assert (found.figures, found.questions.left) == (purchase.figures, None)

    another_amount = (a_line(oil, "10", "10100", key=line.pk),)
    question = check_change(purchase, lines=another_amount).questions.left
    # The page reads the bill again, with the GST this purchase's own paper has.
    assert (question.gst, question.left) == (1818, -618)
    assert check_change(purchase, total=D("11800")).figures == BillFigures(D("11800"), D("1800"))


def test_stock_28_the_question_opens_again_on_what_was_kept(member, shop, oil):
    purchase = saved_with_a_discount(member, shop, oil)

    question = check_change(purchase, Answers(reopened=True)).questions.left

    assert (question.gst, question.left) == (1800, -500)


def test_stock_28_a_reading_by_the_page_itself_may_be_opened_too(member, shop, oil):
    """18% by chance, where the paper had 5% and transport."""
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))

    found = check_change(purchase, Answers(reopened=True, gst=D("500"), why=WhyLeft.CHARGE))

    assert found.figures == BillFigures(D("11800"), D("500"), other_charge=D("1300"))


def test_stock_36_a_change_asks_only_about_what_it_brings_in(member, shop, oil):
    older(shop, total="500", number="4521", bill_date=ago(0))
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)

    assert check_change(purchase, bill_number="KL 4521").questions.twin is None
    assert check_change(purchase, bill_number="4521").questions.twin.same_number
    # With the total of that one, and its date, though its number is another.
    assert check_change(purchase, total=D("500"), bill_number="9").questions.twin
    purchase.bill_number = "4521"
    purchase.save()
    # It is there now, so another change does not ask it again, nor the same number spelled anew.
    fewer = (a_line(oil, "9", "10000", key=line.pk),)
    assert not check_change(purchase, lines=fewer).questions.twin
    assert not check_change(purchase, bill_number="45-21").questions.twin
    # Nor two papers of one day with one total, which were both saved as they are.
    older(shop, total="10000", bill_date=ago(0))
    assert not check_change(purchase, lines=fewer).questions.twin


# What the review of 2026-12-18 found.


@pytest.mark.parametrize(
    ("total", "why", "kept"),
    [("14160", WhyLeft.CAR, "11800"), ("11300", WhyLeft.BACK, "11800")],
)
@pytest.mark.parametrize("number", ["", "4521"])
def test_stock_36_a_paper_with_more_on_it_is_found_again_whatever_was_answered(
    member, shop, oil, total, why, kept, number
):
    """Such a purchase keeps another total than its paper's: the parts for a car are owed in Spare
    shops, and goods given back come off the purchase they came with (STOCK-24)."""
    bill = a_bill(a_line(oil), total=total, number=number)
    first = save_answered(member, shop, bill, gst=D("1800"), why=why)
    assert first.total == D(kept)

    found = check(shop, bill).questions.twin

    assert (found.purchase, found.same_number) == (first, bool(number))


def test_stock_37_an_answer_that_says_not_to_save_never_saves_whatever_is_left_to_ask():
    assert not Questions().answered_by(Answers(why=WhyLeft.WRONG))


def test_stock_24_why_alone_is_half_an_answer_because_the_card_sends_its_gst_too(shop, oil):
    """Without the GST it was given with, the same answer sent twice could not be told from
    another."""
    PurchaseFactory(workshop=shop.workshop, shop=shop, bill_date=ago(90))
    questions = check(shop, a_bill(a_line(oil), total="12500")).questions
    assert questions.left.gst == D("1800")

    why = {"asked": questions.token, "why": WhyLeft.CHARGE}
    assert not questions.answered_by(Answers(**why))
    assert questions.answered_by(Answers(**why, gst=D("1800")))


def test_stock_23_the_price_for_one_counts_with_what_this_shops_bills_have_until_the_total_says_it(
    member, shop, oil
):
    """10 for 10,000: 1,180 each with the usual GST, and 1,000 with none."""
    place = (oil.workshop, branch_of(oil.workshop), shop)
    typed = [a_line(oil)]

    def prices(total=None, **more):
        return read_bill(*place, typed, None if total is None else D(total), **more).prices

    # A shop's first bill counts with it, so its two guards come with the amount.
    assert prices() == [1180]
    # The total says none, or a rate that is typed on the card.
    assert (prices("10000"), prices("9500")) == ([1000], [1000])
    assert prices("12050") == [1180]

    save(member, shop, a_bill(a_line(oil), total="10000", bill_date=ago(9)))
    assert (prices(), prices("11800"), prices("12050")) == ([1000], [1180], [1000])

    save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(2)))
    assert (prices(), prices("10000"), prices("12050")) == ([1180], [1000], [1180])


def test_stock_23_a_change_counts_with_its_own_gst_before_the_shops_last_bill(member, shop, oil):
    place = (oil.workshop, branch_of(oil.workshop), shop)
    purchase = save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(9)))
    save(member, shop, a_bill(a_line(oil), total="10000", bill_date=ago(2)))
    lines = saved_lines(purchase)
    typed = [a_line(oil, "20", "20000", lines[0].pk)]

    # Its total is emptied, to be typed again.
    assert read_bill(*place, typed, None, purchase=purchase, saved=lines).prices == [1180]
    assert read_bill(*place, typed, None).prices == [1000]


def test_stock_23_a_change_with_no_gst_of_its_own_counts_as_its_question_asks(member, shop, oil):
    """The row and the foot of one page never say two things: both go by the shop's other last
    bill, because this one may have been saved without its GST by mistake."""
    place = (oil.workshop, branch_of(oil.workshop), shop)
    save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil), total="10000", bill_date=ago(2)))
    lines = saved_lines(purchase)
    typed = [a_line(oil, "10", "10100", lines[0].pk)]

    reading = read_bill(*place, typed, D("10000"), purchase=purchase, saved=lines)
    assert (reading.question.gst, reading.prices) == (D("1818"), [D("1191.80")])


def test_stock_23_the_prices_are_what_the_save_then_keeps(member, shop, oil):
    """The figure said while a bill is typed is the one its product's page says was paid."""
    place = (oil.workshop, branch_of(oil.workshop), shop)
    bill = a_bill(a_line(oil, "7", "4507.64"), a_line(oil, "3", "1931.85"), total="7599")

    prices = read_bill(*place, list(bill.lines), bill.total).prices

    kept = saved_lines(save(member, shop, bill))
    assert prices == [rounded(line.movement.cost / line.quantity) for line in kept]
    # 7,599 over amounts of 6,439.49: 5,319.30 for the 7, and 2,279.70 for the 3.
    assert prices == [D("759.90"), D("759.90")]


def test_stock_23_free_goods_cost_nothing_and_no_line_says_nothing(shop, oil):
    place = (oil.workshop, branch_of(oil.workshop), shop)

    assert read_bill(*place, [a_line(oil, "4", "0")], None).prices == [0]
    assert read_bill(*place, [a_line(oil, "4", "0")], D("500")).prices == [0]
    assert read_bill(*place, [], D("500")).prices == []


def test_stock_59_the_mark_says_which_bill_had_a_gst_before(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))
    lines = saved_lines(purchase)
    place = (shop.workshop, branch_of(shop.workshop), shop)
    typed = typed_as(purchase, lines).lines

    own = read_bill(*place, typed, D("10000"), purchase=purchase, saved=lines)
    new = read_bill(*place, typed, D("10000"))

    assert (own.missing_gst, new.missing_gst) == (HadGst.THIS_BILL, HadGst.LAST_BILL)
    # A bill that has its GST misses none, and neither does one of free goods.
    assert read_bill(*place, typed, D("11800")).missing_gst is None
    assert read_bill(*place, [a_line(oil, "1", "0")], D("0")).missing_gst is None


# What the check of those fixes found, the same night.


def test_stock_36_one_paper_is_found_again_whatever_gst_its_question_starts_with(member, shop, oil):
    """The last bill had a GST when it was typed first, and has none when it is typed again."""
    save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(30), number="1"))
    paper = a_bill(a_line(oil), total="14160", bill_date=ago(9))
    first = save_answered(member, shop, paper, gst=D("1800"), why=WhyLeft.CAR)
    save(member, shop, a_bill(a_line(oil, "1", "900"), bill_date=ago(2)))

    question = check(shop, paper).questions
    assert question.left.gst == 0
    assert question.twin.purchase == first

    for gst in ("0", "1800", "2360"):
        assert check(shop, paper, Answers(gst=D(gst))).questions.twin.purchase == first


def test_stock_36_a_change_asks_about_a_number_only_when_it_is_new(member, shop, oil):
    """Two bills that share one number, as two bill books do. The shop puts the total of one right,
    and nothing about the other is asked again: its words would send a person to delete it."""
    save(member, shop, a_bill(a_line(oil), total="11800", number="45"))
    paper = a_bill(a_line(oil, "1", "900"), number="45")
    purchase = save_answered(member, shop, paper, another=True)

    assert check_change(purchase, total=D("950")).questions.twin is None
    # The very same paper is asked about, and so is a number that is new on it.
    assert check_change(purchase, total=D("11800")).questions.twin
    purchase.bill_number = "46"
    purchase.save()
    assert check_change(purchase, bill_number="45").questions.twin.same_number


def test_stock_36_a_new_date_that_brings_a_number_into_another_year_asks_about_it(
    member, shop, oil
):
    """Shops start their numbers again each April. The date was read wrong: it is last year's."""
    save(member, shop, a_bill(a_line(oil), number="45", bill_date=date(2026, 2, 3)))
    paper = a_bill(a_line(oil, "1", "900"), number="45", bill_date=date(2026, 4, 5))
    purchase = save(member, shop, paper)

    assert check_change(purchase, bill_date=date(2026, 4, 9)).questions.twin is None
    assert check_change(purchase, bill_date=date(2026, 2, 5)).questions.twin.same_number
