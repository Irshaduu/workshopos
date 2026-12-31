"""A purchase's form (apps/suppliers/forms.py): what a page's send holds, what stands under its
products, what a person changed, and which of it answers what the page asked (docs/rules/stock.md).
What its page says with it is in test_purchase_pages.py."""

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
from apps.suppliers.purchase_check import Came, Said, TypedLine, typed_as
from apps.suppliers.tests.factories import PurchaseFactory, PurchaseLineFactory
from apps.suppliers.tests.purchases import ago

pytestmark = pytest.mark.django_db

D = Decimal


@pytest.fixture
def oil():
    return ProductFactory(workshop=MembershipFactory().workshop, name="5W-30 Castrol Edge")


def sent(**boxes):
    """The top and the foot of a bill, as a page sends them."""
    right = {"bill_number": "", "bill_date": ago(0).isoformat(), "total": "900"}
    return right | dict.fromkeys(("charge", "discount", "gst", "gst_own"), "") | boxes


def a_row(product, quantity="1", amount="900", line=None, last=None):
    """A row of the page, and the two boxes it sends."""
    row = GoodsRow(line.pk if line else uuid.uuid7(), product, line, last)
    return row, {f"quantity-{row.id}": quantity, f"amount-{row.id}": amount}


def form_of(*rows, purchase=None, **boxes):
    """The form of a page with these rows. A change's page sends what its boxes opened with too."""
    data = sent(**boxes)
    for row, typed in rows:
        data |= typed
        if row.line is not None:
            data |= {
                f"initial-quantity-{row.id}": str(row.line.quantity),
                f"initial-amount-{row.id}": str(row.line.amount),
            }
    saved = None
    if purchase is not None:
        saved = typed_as(purchase, [row.line for row, _typed in rows if row.line])
        # The page puts its own GST in that box, and a person may type another over it.
        opened = {"gst": "1800", "gst_own": "1800"}
        data |= {box: held for box, held in opened.items() if box not in boxes}
        data |= {
            "initial-bill_number": purchase.bill_number,
            "initial-bill_date": purchase.bill_date.isoformat(),
            "initial-total": str(purchase.total),
            "initial-charge": "",
            "initial-discount": "",
            "initial-gst": "1800",
            "initial-gst_own": "1800",
            "initial-car_parts": "",
            "reason": data.get("reason", ""),
        }
        data |= {box: held for box, held in boxes.items() if box.startswith("initial-")}
    return PurchaseForm(data, rows=[row for row, _typed in rows], saved=saved)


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
    assert (typed.bill_date, typed.total, typed.bill_number) == (ago(0), D("4500.50"), "")


def test_stock_37_what_is_typed_so_far_is_what_the_page_can_ask_about(oil):
    """A quantity alone is enough for a count's question, and a number for a bill that is here."""
    form = form_of(
        a_row(oil, "16", ""), a_row(oil, "about 4", "400"), bill_number="45", bill_date="", total=""
    )
    form.is_valid()

    so_far = form.typed_so_far()

    assert so_far.lines == (TypedLine(oil.pk, D("16"), D("0")),)
    assert (so_far.bill_number, so_far.bill_date, so_far.total) == ("45", None, None)


def test_stock_23_while_it_is_typed_the_lines_are_those_that_can_be_read_already(oil):
    form = form_of(a_row(oil, "4", "4000"), a_row(oil, "4", "about 400"), a_row(oil, "4", ""))

    assert not form.is_valid()
    assert [line.amount for line in form.lines()] == [4000]


def test_stock_4_the_figures_are_typed_as_the_bill_prints_them(oil):
    form = form_of(a_row(oil, "16.000", "11,186.44"), total="13,200.00")

    assert form.is_valid(), form.errors
    assert form.lines() == [TypedLine(oil.pk, D("16"), D("11186.44"))]
    assert form.typed().total == 13200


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
    same = {"bill_number": "4521", "bill_date": purchase.bill_date.isoformat(), "total": "11800"}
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
        ({"total": "11801"}, {"total"}),
        ({"quantity": "9"}, {"lines"}),
        ({"amount": "9000"}, {"lines"}),
        ({"quantity": ""}, {"lines"}),
        ({"bill_number": " 4521 "}, set()),
        ({"charge": "250"}, {"charge"}),
        ({"discount": "500"}, {"discount"}),
        ({"gst": "2800"}, {"gst"}),
        ({"gst": ""}, {"gst"}),
        ({"car_parts": "200.00"}, {"car_parts"}),
        # 0 in a box is an empty one.
        ({"charge": "0", "discount": "0.00"}, set()),
    ],
)
def test_stock_29_it_names_just_the_boxes_this_person_changed(line, boxes, changed):
    form = change_of(line, **boxes)
    form.is_valid()

    assert form.changed() == changed


@pytest.mark.parametrize(
    ("opened", "now", "is_changed"),
    [
        # Each is what the box holds, and what the page itself works out.
        pytest.param(("1800", "1800"), ("2160", "2160"), False, id="it follows the amounts"),
        pytest.param(("1800", "1800"), ("1800", "2160"), True, id="typed as the page opened"),
        pytest.param(("", ""), ("0.00", "1800"), True, id="none, and it had none"),
        # It is the same sum here, and the service then says that nothing moves.
        pytest.param(("1800", "1800"), ("1,800.00", "1800"), True, id="its own, typed"),
        pytest.param(("2800", "1800"), ("2800", "2160"), False, id="a typed one stays"),
        pytest.param(("2800", "1800"), ("1800", "1800"), True, id="back to its own"),
    ],
)
def test_stock_59_a_gst_that_a_person_typed_is_their_word_and_the_pages_own_is_none(
    line, opened, now, is_changed
):
    names = "initial-gst", "initial-gst_own", "gst", "gst_own"

    form = change_of(line, **dict(zip(names, (*opened, *now), strict=True)))
    form.is_valid()

    assert ("gst" in form.changed()) == is_changed


def test_stock_29_the_saved_lines_come_first_wherever_a_new_row_stands(line):
    """As the purchase keeps them, so a change that is sent twice reads the same."""
    new, boxes = a_row(line.product, "4", "4000")
    saved = GoodsRow(line.pk, line.product, line)
    boxes |= {f"quantity-{line.pk}": "10", f"amount-{line.pk}": "10000"}

    form = PurchaseForm(sent() | boxes, rows=[new, saved], saved=typed_as(line.purchase, [line]))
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


# What stands under the products (STOCK-24, STOCK-59).


def test_stock_24_an_empty_box_says_that_the_bill_has_none_of_it(oil):
    form = form_of(a_row(oil))
    assert form.is_valid(), form.errors

    typed = form.typed()

    assert (typed.charge, typed.discount, typed.gst, typed.car_parts) == (0, 0, None, 0)
    assert not form.holds_more


def test_stock_24_each_is_read_as_the_bill_prints_it(oil):
    form = form_of(
        a_row(oil), charge="250", discount="1,180.00", gst="1,028.61", car_parts="2360.00"
    )
    form.is_valid()

    typed = form.typed_so_far()

    assert (typed.charge, typed.discount) == (250, 1180)
    assert (typed.gst, typed.car_parts) == (D("1028.61"), 2360)
    assert form.holds_more


@pytest.mark.parametrize("box", ["charge", "discount", "gst"])
def test_stock_24_a_box_that_holds_no_number_says_so_and_stays_in_view(oil, box):
    for typed in ("2,95", "--1000", "18%"):
        form = form_of(a_row(oil), **{box: typed})

        assert list(form.errors) == [box]
        assert form.holds_more


def test_stock_59_a_gst_is_typed_only_when_it_is_not_the_pages_own(oil):
    """The page puts its own in the box, and sends that beside it."""

    def gst(held, own, **mark):
        form = form_of(a_row(oil), gst=held, gst_own=own, **mark)
        form.is_valid()
        return form.typed_so_far().gst, form.holds_more

    assert gst("162", "162") == (None, False)
    assert gst("161.99", "162") == (D("161.99"), True)
    # Emptied, it says that the bill adds none.
    assert gst("", "162") == (0, True)
    assert gst("", "") == (None, False)
    assert gst("45", "") == (45, True)
    # The page's script marks what a person typed, which may be the page's very figure.
    assert gst("162", "162", gst_typed="1") == (162, True)


def test_stock_59_the_box_holds_the_pages_own_gst_until_another_is_typed(oil):
    own = form_of(a_row(oil), gst="162", gst_own="162")
    own.show_own_gst(D("171.90"))
    assert (own["gst"].value(), own.own_gst) == ("171.90", "171.90")

    theirs = form_of(a_row(oil), gst="45", gst_own="162")
    theirs.show_own_gst(D("171.90"))
    assert (theirs["gst"].value(), theirs.own_gst) == ("45", "171.90")
    assert (own.gst_typed, theirs.gst_typed) == ("", "1")
    # With no GST that the page would add, the box is empty.
    own.show_own_gst(D("0"))
    assert (own["gst"].value(), own.own_gst) == ("", "")


def test_stock_37_a_tick_for_another_amount_waits_and_a_newer_one_counts_before_it(oil):
    def ticked(**boxes):
        form = form_of(a_row(oil), **boxes)
        form.is_valid()
        return form.typed_so_far().car_parts

    assert ticked(car_parts_kept="2360.00") == 2360
    assert ticked(car_parts="500.00", car_parts_kept="2360.00") == 500
    # One that no page of ours sent is none.
    for sent_by_hand in ("on", "NaN", "-5", "1e9"):
        assert ticked(car_parts=sent_by_hand) == 0


def test_stock_24_what_the_foot_holds_is_one_text_for_the_pages_script(oil):
    """As it was typed, with a word for the page's own GST: the script compares it with the
    boxes, and an emptied one says that the bill adds none."""
    boxes = {"total": "11,800.00", "charge": "250", "discount": ""}

    own = form_of(a_row(oil), gst="162", gst_own="162", **boxes)
    theirs = form_of(a_row(oil), gst="45 ", gst_own="162", **boxes)

    emptied = form_of(a_row(oil), gst="", gst_own="162", **boxes)

    assert own.held("") == "11,800.00|250||own|"
    assert theirs.held("2360.00") == "11,800.00|250||45 |2360.00"
    assert emptied.held("") == "11,800.00|250|||"


# What answers the page (STOCK-11, STOCK-36, STOCK-37).


def test_stock_37_what_the_page_asked_is_answered_with_what_it_was_about(oil):
    older, other = uuid.uuid7(), ProductFactory(workshop=oil.workshop)
    page = {
        "another_bill": str(older),
        f"count-{oil.pk}": "after",
        f"count-about-{oil.pk}": "that-count",
        # Nothing is picked, and one that is not on the page says nothing.
        f"count-about-{other.pk}": "another-count",
        f"count-{uuid.uuid7()}": "before",
    }
    rows = a_row(oil), a_row(oil), a_row(other)

    answers = form_of(*rows, **page).answers()

    assert answers.another == older
    assert answers.said == {
        oil.pk: Said(Came.AFTER, "that-count"),
        other.pk: Said("", "another-count"),
    }


@pytest.mark.parametrize("sent_by_hand", ["yes", "In", ""])
def test_stock_37_an_answer_there_is_not_is_none(oil, sent_by_hand):
    page = {f"count-{oil.pk}": sent_by_hand, f"count-about-{oil.pk}": "it", "another_bill": "x"}

    answers = form_of(a_row(oil), **page).answers()

    assert (answers.another, answers.said) == (None, {oil.pk: Said("", "it")})


def test_stock_5_a_turned_off_product_says_so_beside_the_quantity_that_was_typed(line):
    """Of its two rows, the one this person changed."""
    added = a_row(line.product, "1", "900")
    form = change_of(line, rows=[added])
    form.is_valid()

    form.refuse_product(line.product, "It is turned off.")

    assert list(form.errors) == [f"quantity-{added[0].id}"]


# What the review of 2026-12-18 found.


def test_stock_27_a_day_nobody_meant_is_refused_beside_its_box(oil):
    """A paper prints 18/12/26, and a date box then sends the year 26."""
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()

    for day, problem in (("0026-12-18", DAY_LONG_PAST), (tomorrow, DAY_IN_THE_FUTURE)):
        form = form_of(a_row(oil), bill_date=day)
        assert form.errors == {"bill_date": [problem]}
        assert form.typed_so_far().bill_date is None


def test_stock_26_the_date_is_needed_and_says_what_to_do_with_a_bill_that_has_none(oil):
    form = form_of(a_row(oil), bill_date="")

    said = "Type the bill's date. No date on it? Type the day the goods came."
    assert form.errors == {"bill_date": [said]}
    assert "max" not in form.fields["bill_date"].widget.attrs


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
    same = {"bill_date": purchase.bill_date.isoformat(), "total": "11800"}

    form = form_of(
        (GoodsRow(line.pk, line.product), typed | opened),
        purchase=purchase,
        bill_number="4522",
        **same,
    )

    assert form.is_valid(), form.errors
    assert form.changed() == {"bill_number"}
