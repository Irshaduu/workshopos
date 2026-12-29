"""What a purchase has to ask before it is saved, and what it never asks
(apps/suppliers/purchase_check.py, docs/rules/stock.md): the same bill typed twice, a count of the
very day, what the total has besides its lines, and the counts that hold."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.money import rounded
from apps.inventory.selectors import right_after, start_of
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers.purchase_check import (
    NO_ANSWERS,
    Answers,
    Came,
    HadGst,
    IsTwin,
    LeftQuestion,
    Questions,
    check_purchase,
    figures_of,
    last_bill_had_gst,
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
    branch_of,
    counted,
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
    assert not found.questions.any
    assert found.questions.answered_by(NO_ANSWERS)


# The same bill typed twice (STOCK-36).


def twin(shop, bill, but=None):
    return twin_of(shop.workshop, branch_of(shop.workshop), shop, bill, but=but)


def older(shop, *, total="11800", came_on=None, number="", dated=None, **more):
    return PurchaseFactory(
        workshop=shop.workshop,
        shop=shop,
        total=D(total),
        gst=0,
        came_on=came_on or ago(5),
        bill_number=number,
        bill_date=dated,
        **more,
    )


def test_stock_36_the_same_number_asks_whatever_the_day_and_the_capitals(shop, oil):
    first = older(
        shop, total="500", number="kl-4521", dated=date(2026, 5, 2), came_on=date(2026, 5, 2)
    )

    found = twin(shop, a_bill(a_line(oil), number="KL-4521", dated=date(2026, 12, 1)))

    assert (found.purchase, found.same_number, found.same_total) == (first, True, False)


def test_stock_36_the_same_number_in_another_financial_year_is_another_bill(shop, oil):
    older(shop, number="4521", dated=date(2026, 3, 31), came_on=date(2026, 3, 31))
    bill = a_bill(a_line(oil), total="11800", number="4521", dated=date(2026, 4, 1))

    assert twin(shop, bill) is None


@pytest.mark.parametrize(
    ("typed", "there", "asks"),
    [
        pytest.param({}, {}, True, id="neither has a number or a date"),
        pytest.param({"number": "4521"}, {}, True, id="only one has a number"),
        pytest.param({"dated": 5}, {"dated": 5}, True, id="the same date"),
        pytest.param({"dated": 4}, {"dated": 5}, False, id="another date"),
        pytest.param({"number": "4521"}, {"number": "4530"}, False, id="another number"),
        pytest.param(
            {"number": "4521", "dated": 5},
            {"number": "4512", "dated": 5},
            True,
            id="another number of the same date may be a slip",
        ),
        pytest.param(
            {"number": "4521", "dated": 5},
            {"number": "4530"},
            False,
            id="another number, and a date on one only",
        ),
    ],
)
def test_stock_36_the_same_total_asks_unless_the_paper_shows_another_bill(
    shop, oil, typed, there, asks
):
    def paper(words):
        return words | ({"dated": ago(words["dated"])} if "dated" in words else {})

    older(shop, **paper(there))

    found = twin(shop, a_bill(a_line(oil), total="11800", came_on=ago(4), **paper(typed)))

    assert (found is not None) is asks


@pytest.mark.parametrize(("days", "asks"), [(60, True), (61, False)])
def test_stock_36_the_same_total_asks_within_60_days_either_way(shop, oil, days, asks):
    older(shop, came_on=ago(100))

    for came_on in (ago(100 - days), ago(100 + days)):
        found = twin(shop, a_bill(a_line(oil), total="11800", came_on=came_on))
        assert (found is not None) is asks


def test_stock_36_of_several_the_same_number_comes_first_then_the_newest(shop, oil):
    # Days of one financial year, because the numbers start again each April.
    today = date(2026, 12, 19)
    older(shop, came_on=date(2026, 12, 10))
    newest = older(shop, came_on=date(2026, 12, 17))
    bill = a_bill(a_line(oil), total="11800", came_on=today)
    assert twin(shop, bill).purchase == newest

    numbered = older(shop, total="700", number="4521", came_on=date(2026, 11, 19))
    bill = a_bill(a_line(oil), total="11800", number="4521", came_on=today)
    assert twin(shop, bill).purchase == numbered


def test_stock_36_only_this_shops_purchases_in_this_branch_are_looked_at(shop, oil):
    older(ShopFactory(workshop=shop.workshop, stock=True))
    older(shop, branch=BranchFactory(workshop=shop.workshop))
    itself = older(shop)
    bill = a_bill(a_line(oil), total="11800")

    assert twin(shop, bill).purchase == itself
    assert twin(shop, bill, but=itself) is None


def test_stock_36_two_answers_and_never_three(shop, oil):
    older(shop, total="11800", number="4521", came_on=ago(0))

    same = twin(shop, a_bill(a_line(oil), total="11800", number="4521"))
    changed = twin(shop, a_bill(a_line(oil), total="12980", number="4521"))

    assert same.choices == [IsTwin.SAME, IsTwin.OTHER]
    assert changed.choices == [IsTwin.CHANGED, IsTwin.OTHER]


# What the total has besides its lines (STOCK-24).


def test_stock_24_the_question_starts_with_the_gst_when_the_last_bill_had_it(shop, oil):
    bill = a_bill(a_line(oil), total="11300")
    # No bill before it: the paper says it, and the box is empty.
    assert check(shop, bill).questions.left == LeftQuestion(D("10000"), D("0"), D("11300"))

    older(shop, total="590", came_on=ago(9)).__class__.objects.update(gst=D("90"))

    question = check(shop, bill).questions.left
    assert (question.gst, question.left, question.amount, question.is_more) == (
        1800,
        -500,
        500,
        False,
    )
    assert question.choices == list(WHY_LESS)


def test_stock_59_the_last_bill_is_the_newest_by_the_day_its_goods_came(shop, oil):
    branch = branch_of(shop.workshop)
    had_it = lambda but=None: last_bill_had_gst(shop.workshop, branch, shop, but=but)  # noqa: E731
    assert not had_it()

    first = older(shop, came_on=ago(9))
    first.gst = D("1800")
    first.save()
    assert had_it()
    # Typed later, for an earlier day: the first is still the last one.
    older(shop, total="300", came_on=ago(20))
    assert had_it()
    assert not had_it(but=first)
    # Of one day, the one typed last; and one of free goods alone says nothing.
    older(shop, total="0", came_on=ago(1))
    assert had_it()
    older(shop, total="300", came_on=ago(9))
    assert not had_it()


def test_stock_59_a_last_bill_that_a_credit_paid_whole_still_says_its_gst(shop, oil):
    """Free goods alone say nothing; this one says what its paper printed."""
    plain = {"total": D("10000"), "gst": D("0")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, came_on=ago(9), **plain)
    paid = {"total": D("0"), "gst": D("1800"), "discount": D("11800")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, came_on=ago(2), **paid)
    place = (shop.workshop, branch_of(shop.workshop), shop)

    assert last_bill_had_gst(*place) is True
    free = {"total": D("0"), "gst": D("0"), "discount": D("0")}
    PurchaseFactory(workshop=shop.workshop, shop=shop, came_on=ago(1), **free)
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


# Goods and the counts around them (STOCK-11, STOCK-27).


def test_stock_11_a_count_of_the_very_day_asks_once_for_all_its_products(shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    filters = ProductFactory(workshop=shop.workshop, name="Filter")
    counts = [counted(one, "12", days_ago=2, hour=hour) for one, hour in ((oil, 9), (grease, 17))]
    bill = a_bill(a_line(grease), a_line(oil), a_line(filters), came_on=ago(2))

    questions = check(shop, bill).questions

    assert [(one.product, one.counted_at) for one in questions.counted_then] == [
        (oil, counts[0].happened_at),
        (grease, counts[1].happened_at),
    ]
    # The count holds, and a person is asked, so it is not told as well.
    assert questions.held == []


def test_stock_11_the_answer_places_the_goods_before_the_count_or_right_after_it(shop, oil):
    count = counted(oil, "12", days_ago=2)
    bill = a_bill(a_line(oil), came_on=ago(2))

    before = check(shop, bill, Answers(came=Came.BEFORE)).moments
    after = check(shop, bill, Answers(came=Came.AFTER)).moments

    assert before[0] < count.happened_at < after[0]
    assert timezone.localdate(before[0]) == timezone.localdate(after[0]) == ago(2)


def test_stock_27_a_count_of_a_later_day_is_told_with_what_the_shelf_will_say(shop, oil):
    """12 are counted on the 15th, and 10 come on the 17th with a bill dated the 14th: the shelf
    would say 12, where 22 are there."""
    counted(oil, "12", days_ago=3)

    (held,) = check(shop, a_bill(a_line(oil), came_on=ago(4))).questions.held

    assert (held.shelf.product, held.shelf.shown_then, held.shelf.counted_on) == (
        oil,
        "12 litres",
        ago(3),
    )
    assert not held.may_be_given_back
    assert not check(shop, a_bill(a_line(oil), came_on=ago(2))).questions.any


def test_stock_37_one_card_holds_all_there_is_to_ask(shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    counted(oil, "12", days_ago=4)
    counted(grease, "2", days_ago=1)
    older(shop, total="12345", came_on=ago(5))

    questions = check(
        shop, a_bill(a_line(oil), a_line(grease), total="12345", came_on=ago(4))
    ).questions

    assert questions.twin
    assert [one.product for one in questions.counted_then] == [oil]
    assert questions.left
    assert [one.shelf.product for one in questions.held] == [grease]


# An answer counts only for the card a person saw (STOCK-37).


def test_stock_37_answers_count_only_with_the_token_of_what_was_asked(shop, oil):
    older(shop, total="12300", came_on=ago(3))
    bill = a_bill(a_line(oil), total="12300")
    given = {"twin": IsTwin.OTHER, "gst": D("1800"), "why": WhyLeft.CHARGE}
    questions = check(shop, bill, Answers(gst=D("1800"))).questions

    assert questions.answered_by(Answers(asked=questions.token, **given))
    for missing in ({"twin": ""}, {"twin": IsTwin.SAME}, {"why": ""}, {"why": WhyLeft.WRONG}):
        assert not questions.answered_by(Answers(asked=questions.token, **(given | missing)))
    assert not questions.answered_by(Answers(**given))
    assert not questions.answered_by(Answers(asked="0" * 32, **given))


def test_stock_37_the_token_is_the_same_for_the_same_card_however_it_is_worked_out(shop, oil):
    """Nothing was typed in the GST box, and 0 was: one card. And the products counted that day come
    in one order, whatever order PostgreSQL finds them in."""
    for name in ("B", "a", "C"):
        counted(ProductFactory(workshop=shop.workshop, name=name), "1", days_ago=1)
    products = ProductFactory._meta.model.objects.filter(workshop=shop.workshop).exclude(pk=oil.pk)
    lines = [a_line(one) for one in products]

    tokens = {
        check(shop, a_bill(*some, total="31000", came_on=ago(1)), answers).questions.token
        for some in (lines, lines[::-1])
        for answers in (NO_ANSWERS, Answers(gst=D("0")), Answers(gst=D("0.00"), came=Came.AFTER))
    }

    assert len(tokens) == 1


def test_stock_37_anything_new_on_the_card_makes_another_token(shop, oil):
    bill = a_bill(a_line(oil), total="12300", came_on=ago(1))
    first = older(shop, total="12300", came_on=ago(3))
    tokens = [check(shop, bill).questions.token]

    tokens.append(check(shop, bill, Answers(gst=D("1800"))).questions.token)
    older(shop, total="12300", came_on=ago(2))
    tokens.append(check(shop, bill).questions.token)
    counted(oil, "5", days_ago=1)
    tokens.append(check(shop, bill).questions.token)
    counted(oil, "5", days_ago=0, hour=0)
    tokens.append(check(shop, bill).questions.token)
    first.delete()
    assert check(shop, bill).questions.token == tokens[-1]

    assert len(set(tokens)) == len(tokens) == 5


def test_with_nothing_to_ask_there_is_nothing_to_answer():
    assert Questions().answered_by(NO_ANSWERS)
    assert not Questions().any


# A change asks about what it changes (STOCK-28, STOCK-48).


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
    typed = typed_as(purchase, lines)
    values = {
        "came_on": typed.came_on,
        "total": typed.total,
        "lines": typed.lines,
        "bill_number": typed.bill_number,
        "bill_date": typed.bill_date,
    } | changes
    return check(purchase.shop, type(typed)(**values), answers, purchase=purchase, lines=lines)


def test_stock_28_the_figures_stay_until_an_amount_or_the_total_changes(member, shop, oil):
    purchase = saved_with_a_discount(member, shop, oil)
    (line,) = saved_lines(purchase)

    another_quantity = (a_line(oil, "9", "10000", key=line.pk),)
    found = check_change(purchase, lines=another_quantity, came_on=ago(1), bill_number="4521")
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


def test_stock_36_a_change_asks_only_when_it_brings_in_a_number_a_date_or_a_total(
    member, shop, oil
):
    older(shop, total="500", number="4521", came_on=ago(0))
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)

    assert check_change(purchase, bill_number="4521").questions.twin
    purchase.bill_number = "4521"
    purchase.save()
    # It is there now, so another change does not ask it again.
    fewer = (a_line(oil, "9", "10000", key=line.pk),)
    assert not check_change(purchase, lines=fewer).questions.twin


def test_stock_48_fewer_goods_after_a_count_say_the_shelf_stays(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(5)))
    (line,) = saved_lines(purchase)
    counted(oil, "10", days_ago=2)

    (held,) = check_change(purchase, lines=(a_line(oil, "8", key=line.pk),)).questions.held

    assert held.may_be_given_back
    assert (held.shelf.shown_then, held.shelf.counted_on) == ("10 litres", ago(2))
    # Only the amount changes: the shelf has nothing to do with it.
    cheaper = (a_line(oil, "10", "9000", key=line.pk),)
    assert check_change(purchase, lines=cheaper, total=D("9000")).questions.held == []


def test_stock_48_a_line_taken_off_after_a_count_says_so_too(member, shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    purchase = save(member, shop, a_bill(a_line(oil), a_line(grease), came_on=ago(5)))
    kept = next(line for line in saved_lines(purchase) if line.product == grease)
    counted(oil, "10", days_ago=2)

    held = check_change(purchase, lines=(a_line(grease, key=kept.pk),), total=D("10000")).questions

    assert [(one.shelf.product, one.may_be_given_back) for one in held.held] == [(oil, True)]


def test_stock_27_a_new_day_that_crosses_a_count_says_what_the_shelf_will_then_say(
    member, shop, oil
):
    counted(oil, "12", days_ago=4)
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(2)))

    (held,) = check_change(purchase, came_on=ago(6)).questions.held

    assert (held.shelf.now, held.shelf.then, held.may_be_given_back) == (22, 12, False)
    # The other way the goods join the number, and there is nothing to warn of.
    assert not check_change(purchase, came_on=ago(1)).questions.any


def test_stock_11_a_change_asks_about_a_count_only_for_goods_it_places(member, shop, oil):
    grease = ProductFactory(workshop=shop.workshop, name="Grease")
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(2)))
    (line,) = saved_lines(purchase)
    counted(oil, "10", days_ago=2)
    counted(grease, "1", days_ago=2)
    there = a_line(oil, key=line.pk)

    # The oil keeps its place; the grease is new, so only it is asked about.
    found = check_change(purchase, lines=(there, a_line(grease)), total=D("20000")).questions
    assert [one.product for one in found.counted_then] == [grease]
    moved = check_change(purchase, came_on=ago(2) - timedelta(days=1)).questions
    assert moved.counted_then == []


def test_the_key_of_a_line_that_is_not_this_purchases_is_a_new_line(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(2)))

    found = check_change(purchase, lines=(a_line(oil, "3", key=uuid.uuid7()),))

    assert len(found.moments) == 1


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

    assert found.purchase == first
    assert found.choices == [IsTwin.SAME, IsTwin.OTHER]


@pytest.mark.parametrize(
    "answer",
    [Answers(twin=IsTwin.SAME), Answers(twin=IsTwin.CHANGED), Answers(why=WhyLeft.WRONG)],
)
def test_stock_37_an_answer_that_says_not_to_save_never_saves_whatever_is_left_to_ask(answer):
    """The older bill may be gone by then, and then nothing is left to ask."""
    assert not Questions().answered_by(answer)


def test_stock_11_before_or_after_the_count_needs_its_answer(shop, oil):
    counted(oil, "20", days_ago=1)
    questions = check(shop, a_bill(a_line(oil), came_on=ago(1))).questions

    for came in ("", "after-1", "later"):
        assert not questions.answered_by(Answers(asked=questions.token, came=came))
    for came in (Came.BEFORE, Came.AFTER):
        assert questions.answered_by(Answers(asked=questions.token, came=came))


def test_stock_11_goods_that_came_between_two_counts_of_one_day_have_a_true_answer(shop, oil):
    """The oil was counted at 10 and the grease at 4. The goods came at 1, so the oil is added to
    its count, and the grease was in its own."""
    grease, filters = ProductFactory.create_batch(2, workshop=shop.workshop)
    at_ten, at_four = counted(oil, "20", 1, 10), counted(grease, "5", 1, 16)
    counted(filters, "6", 1, 16)
    bill = a_bill(a_line(oil), a_line(grease), a_line(filters), came_on=ago(1))

    questions = check(shop, bill).questions
    assert [(choice.value, choice.label) for choice in questions.came_choices] == [
        ("before", "Before 10:00\u00a0AM"),
        ("after-1", "After 10:00\u00a0AM and before 4:00\u00a0PM"),
        ("after", "After 4:00\u00a0PM"),
    ]

    day = start_of(ago(1))
    after_ten, after_four = right_after(at_ten.happened_at), right_after(at_four.happened_at)
    for came, moments in (
        (Came.BEFORE, [day, day, day]),
        ("after-1", [after_ten, day, day]),
        (Came.AFTER, [after_ten, after_four, after_four]),
    ):
        assert check(shop, bill, Answers(came=came)).moments == moments
        assert questions.answered_by(Answers(asked=questions.token, came=came))


def test_stock_37_one_card_is_answered_once_also_when_an_answer_moves_a_number_on_it(
    member, shop, oil
):
    """The line of the first oil is put right to 8, and 2 more of it get a row of their own. The
    card tells of the count for the first, and asks about it for the second."""
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(1)))
    counted(oil, "10", days_ago=1)
    (line,) = saved_lines(purchase)
    lines = (a_line(oil, "8", "8000", line.pk), a_line(oil, "2", "2000"))

    for came in (Came.BEFORE, Came.AFTER):
        asked = check_change(purchase, lines=lines).questions
        assert (len(asked.counted_then), len(asked.held)) == (1, 1)
        again = check_change(purchase, Answers(came=came), lines=lines).questions
        assert again.answered_by(Answers(asked=asked.token, came=came))


def test_stock_37_what_changed_on_the_rest_of_a_card_is_asked_though_its_gst_was_typed(shop, oil):
    """Only the question about the total is drawn again as its GST is typed. A count saved meanwhile
    is not on the card, so no answer given there counts for it."""
    bill = a_bill(a_line(oil), total="13000", came_on=ago(1))
    card = check(shop, bill).questions.token
    typed = Answers(gst=D("2800"), why=WhyLeft.CHARGE)

    fresh = check(shop, bill, typed).questions
    assert fresh.answered_by(replace(typed, asked=fresh.with_a_new_total(card)))

    counted(oil, "12", days_ago=0, hour=0)
    late = check(shop, bill, typed).questions
    assert late.held
    assert not late.answered_by(replace(typed, asked=late.with_a_new_total(card)))


def test_stock_27_a_new_day_that_takes_goods_out_of_a_count_says_they_are_added_again(
    member, shop, oil
):
    """12 were counted on the 15th with these 10 in them. On the 16th they are added to the 12."""
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(9)))
    counted(oil, "12", days_ago=6)

    (told,) = check_change(purchase, came_on=ago(5)).questions.held

    assert told.leaves_the_count
    assert (told.shelf.product, told.shelf.then) == (oil, 22)
    # A day before the count leaves them in it.
    assert not check_change(purchase, came_on=ago(8)).questions.held[0].leaves_the_count


def test_stock_24_why_alone_is_half_an_answer_because_the_card_sends_its_gst_too(shop, oil):
    """Without the GST it was given with, the same answer sent twice could not be told from
    another."""
    PurchaseFactory(workshop=shop.workshop, shop=shop, came_on=ago(90))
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

    save(member, shop, a_bill(a_line(oil), total="10000", came_on=ago(9)))
    assert (prices(), prices("11800"), prices("12050")) == ([1000], [1180], [1000])

    save(member, shop, a_bill(a_line(oil), total="11800", came_on=ago(2)))
    assert (prices(), prices("10000"), prices("12050")) == ([1180], [1000], [1180])


def test_stock_23_a_change_counts_with_its_own_gst_before_the_shops_last_bill(member, shop, oil):
    place = (oil.workshop, branch_of(oil.workshop), shop)
    purchase = save(member, shop, a_bill(a_line(oil), total="11800", came_on=ago(9)))
    save(member, shop, a_bill(a_line(oil), total="10000", came_on=ago(2)))
    lines = saved_lines(purchase)
    typed = [a_line(oil, "20", "20000", lines[0].pk)]

    # Its total is emptied, to be typed again.
    assert read_bill(*place, typed, None, purchase=purchase, saved=lines).prices == [1180]
    assert read_bill(*place, typed, None).prices == [1000]


def test_stock_23_a_change_with_no_gst_of_its_own_counts_as_its_question_asks(member, shop, oil):
    """The row and the foot of one page never say two things: both go by the shop's other last
    bill, because this one may have been saved without its GST by mistake."""
    place = (oil.workshop, branch_of(oil.workshop), shop)
    save(member, shop, a_bill(a_line(oil), total="11800", came_on=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil), total="10000", came_on=ago(2)))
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


@pytest.mark.parametrize("total", ["12000", "11300"])
def test_stock_36_a_bill_printed_again_with_a_charge_or_a_credit_is_a_changed_bill(
    member, shop, oil, total
):
    """What would be owed for the goods alone is the older bill's total, and it is another paper all
    the same: called the same bill, the charge or the credit would never be typed."""
    save(member, shop, a_bill(a_line(oil), total="11800", number="4521"))

    found = check(shop, a_bill(a_line(oil), total=total, number="4521")).questions

    assert found.left.gst == 1800
    assert found.twin.choices == [IsTwin.CHANGED, IsTwin.OTHER]


def test_stock_36_one_paper_is_found_again_whatever_gst_its_question_starts_with(member, shop, oil):
    """The last bill had a GST when it was typed first, and has none when it is typed again."""
    save(member, shop, a_bill(a_line(oil), total="11800", came_on=ago(30), number="1"))
    paper = a_bill(a_line(oil), total="14160", came_on=ago(9))
    first = save_answered(member, shop, paper, gst=D("1800"), why=WhyLeft.CAR)
    save(member, shop, a_bill(a_line(oil, "1", "900"), came_on=ago(2)))

    question = check(shop, paper).questions
    assert question.left.gst == 0
    assert question.twin.purchase == first

    for gst in ("0", "1800", "2360"):
        assert check(shop, paper, Answers(gst=D(gst))).questions.twin.purchase == first


def test_stock_36_a_change_asks_about_a_number_only_when_it_is_new(member, shop, oil):
    """Two bills that share one number, as two bill books do. The shop puts the total of one right,
    and nothing about the other is asked again: its answer would send a person to delete it."""
    save(member, shop, a_bill(a_line(oil), total="11800", number="45"))
    paper = a_bill(a_line(oil, "1", "900"), number="45")
    purchase = save_answered(member, shop, paper, twin=IsTwin.OTHER)

    assert check_change(purchase, total=D("950")).questions.twin is None
    # The very same paper is asked about, and so is a number that is new on it.
    assert check_change(purchase, total=D("11800")).questions.twin.choices == [
        IsTwin.SAME,
        IsTwin.OTHER,
    ]
    purchase.bill_number = "46"
    purchase.save()
    assert check_change(purchase, bill_number="45").questions.twin.choices == [
        IsTwin.CHANGED,
        IsTwin.OTHER,
    ]


def test_stock_36_a_new_day_that_brings_a_number_into_another_year_asks_about_it(member, shop, oil):
    """Shops start their numbers again each April. The date was read wrong: it is last year's."""
    save(member, shop, a_bill(a_line(oil), number="45", dated=date(2026, 2, 3), came_on=ago(300)))
    paper = a_bill(a_line(oil, "1", "900"), number="45", came_on=ago(1))
    purchase = save(member, shop, paper)

    questions = check_change(purchase, bill_date=date(2026, 2, 5)).questions

    assert questions.twin.choices == [IsTwin.CHANGED, IsTwin.OTHER]


def test_stock_11_two_counts_of_one_minute_are_one_time(shop, oil):
    """Each from its product's own page, half a minute apart. The card says minutes."""
    grease = ProductFactory(workshop=shop.workshop)
    counts = [counted(oil, "20", 1, 10), counted(grease, "5", 1, 10)]
    for count, second in zip(counts, (5, 45), strict=True):
        count.happened_at = count.happened_at.replace(second=second)
        count.save()
    bill = a_bill(a_line(oil), a_line(grease), came_on=ago(1))

    questions = check(shop, bill).questions

    assert [choice.value for choice in questions.came_choices] == [Came.BEFORE, Came.AFTER]
    assert check(shop, bill, Answers(came=Came.AFTER)).moments == [
        right_after(count.happened_at) for count in counts
    ]
    assert check(shop, bill, Answers(came=Came.BEFORE)).moments == [start_of(ago(1))] * 2
