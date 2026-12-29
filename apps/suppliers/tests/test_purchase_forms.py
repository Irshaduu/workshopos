"""A purchase's form (apps/suppliers/forms.py): what a page's send holds, what a person changed, and
which of it answers the one card (docs/rules/stock.md). What its page says with it is in
test_purchase_pages.py."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.tests.factories import MembershipFactory
from apps.core.days import DAY_IN_THE_FUTURE, DAY_LONG_PAST
from apps.inventory.models import Unit
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers.forms import GoodsRow, PurchaseForm, rows_sent, rows_with
from apps.suppliers.purchase_check import NO_ANSWERS, Answers, TypedLine
from apps.suppliers.tests.factories import PurchaseFactory, PurchaseLineFactory
from apps.suppliers.tests.purchases import ago

pytestmark = pytest.mark.django_db

D = Decimal


@pytest.fixture
def oil():
    return ProductFactory(workshop=MembershipFactory().workshop, name="5W-30 Castrol Edge")


def sent(**boxes):
    """The top and the total of a bill, as a page sends them."""
    right = {"bill_number": "", "bill_date": "", "came_on": ago(0).isoformat(), "total": "900"}
    return right | boxes


def a_row(product, quantity="1", amount="900", line=None, last=None):
    """A row of the page, and the two boxes it sends."""
    row = GoodsRow(line.pk if line else uuid.uuid7(), product, line, last)
    return row, {f"quantity-{row.id}": quantity, f"amount-{row.id}": amount}


def form_of(*rows, purchase=None, answers_card=False, is_typed=False, **boxes):
    """The form of a page with these rows. A change's page sends what its boxes opened with too."""
    data = sent(**boxes)
    for row, typed in rows:
        data |= typed
        if row.line is not None:
            data |= {
                f"initial-quantity-{row.id}": str(row.line.quantity),
                f"initial-amount-{row.id}": str(row.line.amount),
            }
    if purchase is not None:
        data |= {
            "initial-bill_number": purchase.bill_number,
            "initial-bill_date": "",
            "initial-came_on": purchase.came_on.isoformat(),
            "initial-total": str(purchase.total),
            "reason": data.get("reason", ""),
        }
    lists = [row for row, _typed in rows]
    return PurchaseForm(
        data, rows=lists, purchase=purchase, answers_card=answers_card, is_typed=is_typed
    )


# What a page sends.


def test_stock_22_the_rows_come_in_the_pages_own_order_and_anything_else_is_none_of_ours():
    first, second, oil, grease = (uuid.uuid7() for _ in range(4))

    found = rows_sent(
        {
            f"row-{first}": str(oil),
            "total": "900",
            "row-nothing": str(oil),
            f"row-{second}": "nothing",
            f"row-{second}".upper().replace("ROW", "row"): str(grease),
            # The same id written another way is one row, never two lines of one key.
            f"row-{{{first}}}": str(grease),
        }
    )

    assert found == [(first, grease), (second, grease)]


def sent_rows(*rows):
    """What a page sends of its rows: each one's product, quantity and amount, as they are typed."""
    data = {}
    for product, quantity, amount in rows:
        row = uuid.uuid7()
        data |= {f"row-{row}": str(product), f"quantity-{row}": quantity, f"amount-{row}": amount}
    return data


def test_stock_22_a_product_found_again_gets_its_empty_row():
    oil, grease = uuid.uuid7(), uuid.uuid7()
    # A row with only a space in it is empty. The first of two is the one.
    data = sent_rows((grease, "", ""), (oil, "16", "900"), (oil, " ", ""), (oil, "", ""))

    rows, place = rows_with(data, oil)

    assert (rows, place) == (rows_sent(data), 2)


@pytest.mark.parametrize("half", [("16", ""), ("", "900"), ("16", "900")])
def test_stock_22_a_product_whose_row_is_typed_gets_one_more_right_under_its_last(half):
    """A bill may list one oil in two can sizes. A row with only one figure is typed too."""
    oil, grease = uuid.uuid7(), uuid.uuid7()
    data = sent_rows((oil, *half), (oil, "8", "450"), (grease, "", ""))

    rows, place = rows_with(data, oil)

    assert place == 2
    assert [product for _row, product in rows] == [oil, oil, oil, grease]
    new = rows.pop(place)
    assert new[0] not in dict(rows)
    assert rows == rows_sent(data)


def test_stock_22_a_product_with_no_row_gets_a_new_one_at_the_end():
    oil, grease = uuid.uuid7(), uuid.uuid7()
    data = sent_rows((grease, "", ""))

    rows, place = rows_with(data, oil)

    assert (place, [product for _row, product in rows]) == (1, [grease, oil])
    assert rows_with({}, oil)[1] == 0


def test_stock_22_only_the_rows_with_both_boxes_are_lines(oil):
    row, typed = a_row(oil, "4.5", "4500.50")
    empty = a_row(oil, "", "")

    form = form_of(empty, (row, typed), total="4500.50")

    assert form.is_valid(), form.errors
    assert form.lines() == [TypedLine(oil.pk, D("4.50"), D("4500.50"))]
    typed = form.typed()
    assert (typed.came_on, typed.total, typed.bill_date) == (ago(0), D("4500.50"), None)


def test_stock_23_while_it_is_typed_the_lines_are_those_that_can_be_read_already(oil):
    form = form_of(a_row(oil, "4", "4000"), a_row(oil, "4", "about 400"), a_row(oil, "4", ""))

    assert not form.is_valid()
    assert [line.amount for line in form.lines()] == [4000]


def test_stock_4_the_figures_are_typed_as_the_bill_prints_them(oil):
    form = form_of(a_row(oil, "16.000", "11,186.44"), total="13,200.00")

    assert form.is_valid(), form.errors
    assert form.lines() == [TypedLine(oil.pk, D("16"), D("11186.44"))]
    assert form.typed().total == 13200


def test_a_refused_page_points_at_its_first_wrong_box_in_the_pages_own_order(oil):
    """The total stands under the rows."""
    row = a_row(oil, "4", "")
    form = form_of(row, total="", came_on="")
    form.is_valid()

    assert list(form.fields)[:5] == [
        "bill_number",
        "bill_date",
        "came_on",
        f"quantity-{row[0].id}",
        f"amount-{row[0].id}",
    ]
    assert list(form.errors) == ["came_on", "total", f"amount-{row[0].id}"]


@pytest.mark.parametrize("amount", ["0", "0.00", "00"])
def test_stock_22_an_amount_of_0_is_free_goods_and_not_an_empty_box(oil, amount):
    form = form_of(a_row(oil, "4", amount), total="0")

    assert form.is_valid(), form.errors
    assert form.lines()[0].amount == 0


@pytest.mark.parametrize(
    ("quantity", "amount", "wrong"),
    [("4", "", "amount"), ("", "400", "quantity"), ("0", "400", "quantity")],
)
def test_stock_22_a_row_has_both_its_boxes_or_neither(oil, quantity, amount, wrong):
    row = a_row(oil, quantity, amount)

    form = form_of(row)

    assert list(form.errors) == [f"{wrong}-{row[0].id}"]


def test_stock_22_a_space_in_a_row_that_is_not_on_the_bill_is_no_figure(oil):
    empty, typed = a_row(oil, " ", " "), a_row(oil, " 4 ", " 900 ")

    form = form_of(empty, typed)

    assert form.is_valid(), form.errors
    assert [(line.quantity, line.amount) for line in form.lines()] == [(4, 900)]


def test_stock_4_a_piece_is_a_whole_number():
    battery = ProductFactory(unit=Unit.PIECE)
    row = a_row(battery, "1.5", "900")

    assert list(form_of(row).errors) == [f"quantity-{row[0].id}"]


# What this person changed (STOCK-28, STOCK-29, STOCK-57).


@pytest.fixture
def line(oil):
    """A saved line, 10 for 10,000, on a purchase of 11,800."""
    purchase = PurchaseFactory(workshop=oil.workshop, bill_number="4521")
    return PurchaseLineFactory(workshop=oil.workshop, purchase=purchase, movement__product=oil)


def change_of(line, quantity="10", amount="10000", rows=(), **boxes):
    purchase = line.purchase
    same = {"bill_number": "4521", "came_on": purchase.came_on.isoformat(), "total": "11800"}
    saved = a_row(line.product, quantity, amount, line)
    return form_of(saved, *rows, purchase=purchase, **same | boxes)


def test_stock_29_a_page_sent_as_it_opened_changes_nothing(line):
    form = change_of(line)

    assert form.is_valid(), form.errors
    assert form.changed() == set()
    assert form.lines() == [TypedLine(line.product.pk, D("10"), D("10000"), line.pk)]


def test_stock_29_a_figure_written_another_way_is_no_change(line):
    assert change_of(line, "10.00", "10000.00", total="11800.00").changed() == set()


@pytest.mark.parametrize(
    ("boxes", "changed"),
    [
        ({"bill_number": "4522"}, {"bill_number"}),
        ({"bill_date": ago(1).isoformat()}, {"bill_date"}),
        ({"came_on": ago(1).isoformat()}, {"came_on"}),
        ({"total": "11801"}, {"total"}),
        ({"quantity": "9"}, {"lines"}),
        ({"amount": "9000"}, {"lines"}),
        ({"quantity": ""}, {"lines"}),
        ({"bill_number": " 4521 "}, set()),
    ],
)
def test_stock_29_it_names_just_the_boxes_this_person_changed(line, boxes, changed):
    form = change_of(line, **boxes)
    form.is_valid()

    assert form.changed() == changed


def test_stock_5_a_row_of_a_turned_off_product_says_so_while_its_goods_would_move(line):
    line.product.is_active = False
    line.product.save()

    # Another amount leaves the goods where they are.
    assert change_of(line, amount="9000", total="10620", is_typed=True).is_valid()
    moves = (
        change_of(line, quantity="9", is_typed=True),
        change_of(line, quantity="", is_typed=True),
        change_of(line, came_on=ago(3).isoformat(), is_typed=True),
    )
    assert [list(form.errors) for form in moves] == [[f"quantity-{line.pk}"]] * 3
    # What someone else changed since the page opened is not this person's.
    opened = {f"initial-quantity-{line.pk}": "12", f"quantity-{line.pk}": "12"}
    same = PurchaseForm(
        change_of(line, total="11800").data | opened,
        rows=[GoodsRow(line.pk, line.product, line)],
        purchase=line.purchase,
        is_typed=True,
    )
    assert same.is_valid(), same.errors
    more, boxes = a_row(line.product, "1", "900")
    typed = change_of(line, rows=[(more, boxes)], is_typed=True)
    assert list(typed.errors) == [f"quantity-{more.id}"]
    # The save itself is refused by its service, which first looks whether it is a repeat.
    assert change_of(line, quantity="9").is_valid()


def test_stock_29_the_saved_lines_come_first_wherever_a_new_row_stands(line):
    """As the purchase keeps them, so a change that is sent twice reads the same."""
    new, boxes = a_row(line.product, "4", "4000")
    saved = GoodsRow(line.pk, line.product, line)
    boxes |= {f"quantity-{line.pk}": "10", f"amount-{line.pk}": "10000"}

    form = PurchaseForm(sent() | boxes, rows=[new, saved], purchase=line.purchase)
    form.is_valid()

    assert [one.quantity for one in form.lines()] == [10, 4]


def test_stock_57_a_new_row_is_a_change_of_the_lines(line):
    form = change_of(line, rows=[a_row(line.product, "1", "0")])

    assert form.is_valid(), form.errors
    assert form.changed() == {"lines"}
    assert [one.key for one in form.lines()] == [line.pk, None]


def test_stock_57_a_saved_line_is_taken_off_by_its_quantity_alone(line):
    """Its amount may still stand there. A new row with no quantity asks how many came."""
    form = change_of(line, quantity="", rows=[a_row(line.product, "3", "900")])

    assert form.is_valid(), form.errors
    assert [(one.key, one.quantity) for one in form.lines()] == [(None, 3)]


# What answers the one card (STOCK-24, STOCK-28, STOCK-37).


def test_stock_37_a_pages_own_send_answers_nothing_whatever_a_closed_card_still_holds(oil):
    form = form_of(a_row(oil), gst="18 percent", why="charge", asked="a-token", twin="other")

    assert form.is_valid(), form.errors
    assert form.answers() == NO_ANSWERS


def test_stock_37_the_cards_own_send_is_its_answers(oil):
    card = {"answered": "1", "asked": "a-token", "twin": "other", "came": "after", "why": "charge"}

    form = form_of(a_row(oil), answers_card=True, gst="180", **card)

    assert form.is_valid(), form.errors
    assert form.answers() == Answers("a-token", "other", "after", D("180"), "charge")


def test_stock_24_an_empty_gst_is_an_answer_and_means_none(oil):
    card = {"answered": "1", "asked": "a-token"}

    emptied = form_of(a_row(oil), answers_card=True, gst="", **card)
    without = form_of(a_row(oil), answers_card=True, **card)

    assert (emptied.is_valid(), without.is_valid()) == (True, True)
    # A card with no question about the total has no GST box, and says nothing of one.
    assert (emptied.answers().gst, without.answers().gst) == (0, None)


def test_stock_28_the_figures_are_opened_again_by_their_button_or_on_their_own_card(line):
    opened = change_of(line, reopened="1")
    on_the_card = {"answered": "1", "still_reopened": "1"}
    answered = change_of(line, answers_card=True, **on_the_card)
    closed = change_of(line, still_reopened="1")

    assert (opened.is_reopened, answered.is_reopened, closed.is_reopened) == (True, True, False)


def test_stock_28_a_new_purchase_has_no_figures_to_open_again(oil):
    assert not form_of(a_row(oil), reopened="1").is_reopened


def test_stock_5_a_turned_off_product_says_so_beside_the_quantity_that_was_typed(line):
    """Of its two rows, the one this person changed."""
    added = a_row(line.product, "1", "900")
    form = change_of(line, rows=[added])
    form.is_valid()

    form.refuse_product(line.product, "It is turned off.")

    assert list(form.errors) == [f"quantity-{added[0].id}"]


# What the review of 2026-12-18 found.


@pytest.mark.parametrize("box", ["came_on", "bill_date"])
def test_stock_27_a_day_nobody_meant_is_refused_beside_its_box(oil, box):
    """A paper prints 18/12/26, and a date box then sends the year 26."""
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()

    for day, problem in (("0026-12-18", DAY_LONG_PAST), (tomorrow, DAY_IN_THE_FUTURE)):
        form = form_of(a_row(oil), **{box: day})
        assert form.errors == {box: [problem]}


def test_stock_29_a_line_taken_off_by_this_very_change_is_no_new_row_when_it_is_sent_again(line):
    """Its quantity was emptied, and its amount still stands there. The first send took the line."""
    _row, typed = a_row(line.product, "", "10000", line)
    keeps = a_row(line.product, "3", "900")
    gone = GoodsRow(line.pk, line.product)
    opened = {f"initial-quantity-{line.pk}": "10.00", f"initial-amount-{line.pk}": "10000.00"}

    form = form_of((gone, typed | opened), keeps, total="900")

    assert form.is_valid(), form.errors
    assert [one.quantity for one in form.lines()] == [3]


def test_stock_29_a_line_someone_else_took_off_is_no_change_of_this_person(line):
    """They changed only the bill's number, so that is all their page names."""
    purchase = line.purchase
    _row, typed = a_row(line.product, "10", "10000", line)
    opened = {f"initial-quantity-{line.pk}": "10.00", f"initial-amount-{line.pk}": "10000.00"}
    same = {"came_on": purchase.came_on.isoformat(), "total": "11800"}

    form = form_of(
        (GoodsRow(line.pk, line.product), typed | opened),
        purchase=purchase,
        bill_number="4522",
        **same,
    )

    assert form.is_valid(), form.errors
    assert form.changed() == {"bill_number"}


def test_stock_37_a_reason_typed_on_a_closed_card_is_never_kept_for_another_change(line):
    """The card has a reason box of its own. Closed, it is still in the page."""
    closed = change_of(line, quantity="9", card_reason="It was transport")
    on_the_card = {"answered": "1", "still_reopened": "1", "card_reason": "It was transport"}
    answered = change_of(line, answers_card=True, **on_the_card)

    assert (closed.is_valid(), answered.is_valid()) == (True, True)
    assert (closed.why, answered.why) == ("", "It was transport")
