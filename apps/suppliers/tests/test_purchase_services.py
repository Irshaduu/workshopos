"""Saving, changing and deleting a purchase of stock (apps/suppliers/services.py,
docs/rules/stock.md): what is owed for it, its goods on the shelf and what they cost, always in one
save."""

import threading
import uuid
from dataclasses import replace
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.audit.selectors import figures_after, figures_before
from apps.core.tests.postgresql import wait_for_a_lock
from apps.inventory.models import MovementKind, Product, StockMovement, Unit
from apps.inventory.selectors import right_after, shelf_of, start_of, stock_history_of
from apps.inventory.services import ProductTurnedOff
from apps.inventory.tests.factories import ProductFactory, StockMovementFactory
from apps.suppliers import services
from apps.suppliers.models import Purchase, PurchaseLine, Shop, ShopPayment
from apps.suppliers.purchase_check import Answers, Came, typed_as
from apps.suppliers.purchase_money import BillFigures
from apps.suppliers.selectors import money_of, to_pay_everywhere
from apps.suppliers.services import (
    FREE_GOODS_ALONE,
    NO_GOODS,
    TOO_MUCH,
    WHY_PURCHASE_CHANGES,
    Asks,
    PurchaseChanged,
    ShopTurnedOff,
    StillToPay,
    delete_purchase,
    turn_off,
    turned_off_goods,
)
from apps.suppliers.tests.factories import ShopFactory
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    ago,
    answered,
    asked,
    branch_of,
    change,
    change_answered,
    counted,
    its_question,
    said_of,
    save,
    save_answered,
    saved_lines,
    stamp_now,
)
from apps.workshops.services import KeyUsed

pytestmark = pytest.mark.django_db

D = Decimal


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def workshop(member):
    return member.workshop


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)


@pytest.fixture
def oil(workshop):
    return ProductFactory(workshop=workshop, name="5W-30 Castrol Edge")


@pytest.fixture
def grease(workshop):
    return ProductFactory(workshop=workshop, name="Grease", unit=Unit.KILOGRAM)


def number_of(product):
    return shelf_of(product.workshop, branch_of(product.workshop), product).number


def to_pay(shop):
    return money_of(shop.workshop, branch_of(shop.workshop), shop).to_pay


def stands_right(movement, day):
    """Whether goods of a bill of this day stand where they may (ADR-0048): at its start, right
    after a count of that day or later, or before a count that is older than the bill."""
    counts = StockMovement.objects.filter(product=movement.product, kind=MovementKind.COUNTED)
    moments = counts.values_list("happened_at", flat=True)
    start, stands = start_of(day), movement.happened_at
    return stands == start or any(
        right_after(moment) == stands if moment >= start else stands <= moment for moment in moments
    )


def agrees(purchase):
    """What must hold for every purchase, after each save (ADR-0046, ADR-0048): each line and its
    movement are one fact in one branch, the goods stand at the start of the bill's day or where an
    answer about a count put them, and they cost what is owed for them (STOCK-44)."""
    purchase.refresh_from_db()
    lines = saved_lines(purchase)
    assert lines
    for line in lines:
        movement = line.movement
        assert (line.branch, line.workshop) == (purchase.branch, purchase.workshop)
        assert (movement.branch, movement.kind) == (purchase.branch, MovementKind.CAME_IN)
        assert stands_right(movement, purchase.bill_date)
    assert sum(line.movement.cost for line in lines) == purchase.total
    assert abs(purchase.figures.round_off(sum(line.amount for line in lines))) < 1
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return purchase


# Saving one (STOCK-19, STOCK-20, STOCK-44, STOCK-46).


def test_stock_19_a_purchase_puts_its_goods_on_the_shelf_and_is_owed_whole(
    member, shop, oil, grease
):
    key = uuid.uuid7()
    bill = a_bill(
        a_line(oil, "20", "7500"),
        a_line(grease, "0.5", "2500"),
        total="11800",
        bill_date=ago(3),
        number=" KL/4521 ",
    )

    purchase = agrees(save(member, shop, bill, key=key))

    assert (purchase.pk, purchase.shop, purchase.typed_by) == (key, shop, member.user)
    assert (purchase.bill_date, purchase.bill_number) == (ago(3), "KL/4521")
    assert purchase.figures == BillFigures(D("11800"), D("1800"))
    assert [(line.product, line.quantity, line.amount) for line in saved_lines(purchase)] == [
        (oil, 20, 7500),
        (grease, D("0.5"), 2500),
    ]
    # Each line's goods cost their share of the GST too (STOCK-44).
    assert [line.movement.cost for line in saved_lines(purchase)] == [8850, 2950]
    assert (number_of(oil), number_of(grease), to_pay(shop)) == (20, D("0.5"), 11800)
    # Typing one is no change (CHANGE-7).
    assert not Change.objects.exists()


def test_stock_22_one_product_on_two_lines_stays_on_two(member, shop, oil):
    purchase = agrees(save(member, shop, a_bill(a_line(oil, "20"), a_line(oil, "3", "1650"))))

    assert [line.quantity for line in saved_lines(purchase)] == [20, 3]
    assert number_of(oil) == 23


def test_stock_20_free_goods_come_in_at_no_cost(member, shop, oil, grease):
    purchase = agrees(save(member, shop, a_bill(a_line(oil), a_line(grease, "1", "0"))))

    assert [line.movement.cost for line in saved_lines(purchase)] == [10000, 0]
    alone = agrees(save(member, shop, a_bill(a_line(grease, "1", "0"), bill_date=ago(90))))
    assert (alone.total, number_of(grease)) == (0, 2)


def test_stock_46_the_goods_stand_at_the_start_of_their_bills_day(member, shop, oil):
    (line,) = saved_lines(save(member, shop, a_bill(a_line(oil), bill_date=ago(3))))

    stands = timezone.localtime(line.movement.happened_at)
    assert (stands.date(), stands.time()) == (ago(3), time(0))


@pytest.mark.parametrize(
    ("bill", "refusal"),
    [
        pytest.param(lambda oil: a_bill(total="100"), [NO_GOODS], id="no product"),
        pytest.param(
            lambda oil: a_bill(a_line(oil, "1", "0"), total="100"),
            {"total": [FREE_GOODS_ALONE]},
            id="a total for free goods alone",
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil, "1", "0"), total="0", charge="50", discount="50"),
            {"charge": [FREE_GOODS_ALONE], "discount": [FREE_GOODS_ALONE]},
            id="any other figure for them",
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil, "10", "1000"), total="51000", gst="50000"),
            {"gst": ["This is more than the products themselves, 1,000. Type only their GST."]},
            id="a GST above what it is on",
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil, "10", "1000"), total="0", discount="1181"),
            {"discount": ["This is more than the products with their GST. Check it."]},
            id="a discount above all that it is taken from",
        ),
        pytest.param(
            lambda oil: a_bill(*[a_line(oil, "1", "9999999999.99")] * 2, total="1"),
            [TOO_MUCH],
            id="amounts too large together",
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil), total="14000", bill_date=ago(-1)),
            {"bill_date": ["This day is in the future. Check the year."]},
            id="a day in the future, before its total is asked about",
        ),
    ],
)
def test_a_bill_no_purchase_may_have_is_refused_in_plain_words(member, shop, oil, bill, refusal):
    with pytest.raises(ValidationError) as refused:
        save(member, shop, bill(oil))

    said = refused.value.message_dict if isinstance(refusal, dict) else refused.value.messages
    assert said == refusal
    assert not Purchase.objects.exists()
    assert not StockMovement.objects.exists()


def test_stock_59_a_gst_is_a_slip_only_above_the_products_and_the_charge(oil):
    def wrong(gst, **under):
        bill = a_bill(a_line(oil, "10", "1000"), total="5000", gst=gst, **under)
        return list(services.wrong_sums(bill))

    assert (wrong("1000"), wrong("1000.01")) == ([], ["gst"])
    assert (wrong("1250", charge="250"), wrong("1250.01", charge="250")) == ([], ["gst"])


def test_stock_4_half_a_piece_never_comes_in(member, shop, workshop):
    filters = ProductFactory(workshop=workshop, unit=Unit.PIECE)

    with pytest.raises(ValidationError, match="whole number"):
        save(member, shop, a_bill(a_line(filters, "2.5")))

    assert not Purchase.objects.exists()


def test_shop_1_a_spare_shop_takes_no_purchase_and_another_workshops_is_not_found(
    member, workshop, oil
):
    for other in (ShopFactory(workshop=workshop), ShopFactory(stock=True)):
        with pytest.raises(Http404):
            save(member, other, a_bill(a_line(oil)))


def test_a_product_of_another_workshop_is_not_found(member, shop):
    with pytest.raises(Http404):
        save(member, shop, a_bill(a_line(ProductFactory())))


def test_shop_12_a_turned_off_shop_takes_no_purchase(member, shop, oil):
    turn_off(shop.workshop, shop.pk)

    with pytest.raises(ShopTurnedOff):
        save(member, shop, a_bill(a_line(oil)))


def test_stock_5_a_turned_off_product_asks_to_be_turned_on_before_anything_else(
    member, shop, oil, grease
):
    Product.objects.filter(pk=grease.pk).update(is_active=False)

    with pytest.raises(ProductTurnedOff) as refused:
        # It would have to ask about its total as well.
        save(member, shop, a_bill(a_line(oil), a_line(grease), total="100"))

    assert refused.value.product == grease


# Once, however many times it is sent (STOCK-29).


def test_stock_29_a_purchase_sent_twice_is_saved_once(member, shop, oil):
    key, bill = uuid.uuid7(), a_bill(a_line(oil), total="11800", number="4521")
    first = save(member, shop, bill, key=key)

    assert save(member, shop, bill, key=key) == first
    assert (Purchase.objects.count(), number_of(oil)) == (1, 10)


@pytest.mark.parametrize(
    ("total", "under"),
    [
        pytest.param("14160", {"car_parts": "2360"}, id="parts for a car"),
        pytest.param("10620", {"discount": "1180"}, id="a credit"),
        pytest.param("12800", {"gst": "2800"}, id="a GST typed by hand"),
    ],
)
def test_stock_29_a_purchase_with_more_under_its_products_is_saved_once(
    member, shop, oil, total, under
):
    key, bill = uuid.uuid7(), a_bill(a_line(oil), total=total, **under)
    first = save(member, shop, bill, key=key)

    assert save(member, shop, bill, key=key) == first
    assert Purchase.objects.count() == 1


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(lambda oil: a_bill(a_line(oil, "11"), total="11800"), id="a quantity"),
        pytest.param(lambda oil: a_bill(a_line(oil), total="10000"), id="the total"),
        pytest.param(lambda oil: a_bill(a_line(oil), total="11800", number="1"), id="the number"),
        pytest.param(
            lambda oil: a_bill(a_line(oil), total="11800", bill_date=ago(1)), id="the date"
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil), a_line(oil, "1", "0"), total="11800"), id="a line more"
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil), total="11800", gst="0", charge="1800"), id="a charge"
        ),
    ],
)
def test_stock_29_a_used_key_with_something_else_is_never_answered_as_saved(
    member, shop, oil, other
):
    key = uuid.uuid7()
    save(member, shop, a_bill(a_line(oil), total="11800"), key=key)

    with pytest.raises(KeyUsed):
        save(member, shop, other(oil), key=key)

    assert (Purchase.objects.count(), number_of(oil)) == (1, 10)


@pytest.mark.parametrize("came", [Came.BEFORE, Came.AFTER])
def test_stock_29_an_answer_is_a_repeat_also_when_someone_counted_since(member, shop, oil, came):
    """Its answer was lost on the way, and the browser sends it again. The new count has the goods
    in it, whatever was said of the older one."""
    counted(oil, "20", days_ago=2)
    key, bill = uuid.uuid7(), a_bill(a_line(oil), bill_date=ago(4))
    questions = asked(lambda: save(member, shop, bill, key=key))
    said, other = (
        answered(questions, came=one)
        for one in (came, {Came.BEFORE, Came.AFTER}.difference([came]).pop())
    )
    first = save(member, shop, bill, said, key)
    counted(oil, "30", days_ago=0, hour=0)

    assert save(member, shop, bill, said, key) == first
    with pytest.raises(KeyUsed):
        save(member, shop, bill, other, key)


def test_stock_29_an_answer_about_another_quantity_is_a_repeat_only_where_it_was_not_asked(
    member, shop, oil
):
    """No was picked for 16. The date was put past the count, and the quantity to 10, so nothing was
    asked any more, and the page sends that No all the same."""
    counted(oil, "20", days_ago=2)
    questions = asked(lambda: save(member, shop, a_bill(a_line(oil, "16"), bill_date=ago(4))))
    key, bill = uuid.uuid7(), a_bill(a_line(oil, "10"), bill_date=ago(1))
    no, yes = (answered(questions, came=one) for one in (Came.AFTER, Came.BEFORE))
    first = save(member, shop, bill, no, key)

    assert (save(member, shop, bill, no, key), number_of(oil)) == (first, 30)
    with pytest.raises(KeyUsed):
        save(member, shop, bill, yes, key)


def test_stock_29_the_key_of_a_purchase_deleted_since_never_saves_another(member, shop, oil):
    key, bill = uuid.uuid7(), a_bill(a_line(oil))
    delete(member, save(member, shop, bill, key=key))

    with pytest.raises(KeyUsed):
        save(member, shop, bill, key=key)


def test_stock_29_a_key_used_at_another_shop_is_not_found(member, shop, oil):
    key, bill = uuid.uuid7(), a_bill(a_line(oil))
    save(member, shop, bill, key=key)

    with pytest.raises(Http404):
        save(member, ShopFactory(workshop=shop.workshop, stock=True), bill, key=key)


# What it asks, and what each answer keeps (STOCK-11, STOCK-24, STOCK-36, STOCK-37).


def test_stock_37_nothing_is_saved_while_a_question_is_open(member, shop, oil):
    with pytest.raises(Asks):
        save(member, shop, a_bill(a_line(oil), total="12300"))
    assert not StockMovement.objects.exists()
    counted(oil, "20", days_ago=1)

    with pytest.raises(Asks):
        save(member, shop, a_bill(a_line(oil), bill_date=ago(1)))

    assert not Purchase.objects.exists()
    assert number_of(oil) == 20


@pytest.mark.parametrize(
    ("total", "under", "figures"),
    [
        pytest.param(
            "12095",
            {"charge": "250"},
            BillFigures(D("12095"), D("1845"), other_charge=D("250")),
            id="transport, with its GST",
        ),
        # Every amount taken off makes its goods cheaper, whatever it is for (STOCK-33).
        pytest.param(
            "10620",
            {"discount": "1000"},
            BillFigures(D("10620"), D("1620"), discount=D("1000")),
            id="a discount before the GST",
        ),
        pytest.param(
            "10620",
            {"discount": "1180"},
            BillFigures(D("10620"), D("1800"), discount=D("1180")),
            id="a credit note after it",
        ),
        # Owed in Spare shops, so it is no part of what is owed here.
        pytest.param(
            "14160",
            {"car_parts": "2360"},
            BillFigures(D("11800"), D("1800"), car_parts=D("2360")),
            id="parts for a car",
        ),
        pytest.param(
            "13275",
            {"charge": "250", "discount": "1000", "gst": "1845", "car_parts": "2180"},
            BillFigures(D("11095"), D("1845"), D("250"), D("1000"), D("2180")),
            id="all of them",
        ),
        pytest.param(
            "0",
            {"discount": "11800"},
            BillFigures(D("0"), D("1800"), discount=D("11800")),
            id="a credit that pays the bill whole",
        ),
    ],
)
def test_stock_24_what_a_bill_prints_is_owed_and_costed_right(
    member, shop, oil, total, under, figures
):
    purchase = agrees(save(member, shop, a_bill(a_line(oil), total=total, **under)))

    assert purchase.figures == figures
    assert purchase.bill_total == D(total)
    assert to_pay(shop) == figures.total
    (line,) = saved_lines(purchase)
    assert line.movement.cost == figures.total


def test_stock_44_the_biggest_bill_there_may_be_is_saved(member, shop, oil, grease):
    """Its amounts with their GST came to more than a money column holds, and to an error page."""
    lines = a_line(oil, "10", "9000000000"), a_line(grease, "1", "900000000")

    bill = a_bill(*lines, total="9999999999.99", discount="1682000000.01", gst="1782000000")

    purchase = agrees(save(member, shop, bill))
    assert to_pay(shop) == purchase.total == D("9999999999.99")


def test_stock_24_a_credit_on_a_bill_typed_late_is_no_payment_of_office(member, shop, oil):
    """Office may date money only 3 days back, and a bill is typed later than that: its credit stays
    with it, and is in no figure of the shop's payments."""
    save(member, shop, a_bill(a_line(oil), total="11300", discount="500", bill_date=ago(20)))

    money = money_of(shop.workshop, branch_of(shop.workshop), shop)
    assert (money.purchased, money.discount, money.paid) == (11300, 0, 0)
    assert not ShopPayment.objects.exists()


def test_stock_36_another_bill_of_the_same_date_and_total_is_saved_once_it_is_said(
    member, shop, oil
):
    save(member, shop, a_bill(a_line(oil)))

    save_answered(member, shop, a_bill(a_line(oil)), another=True)

    assert (Purchase.objects.count(), number_of(oil), to_pay(shop)) == (2, 20, 20000)


@pytest.mark.parametrize("days", [1, 3])
def test_stock_11_goods_that_were_counted_move_no_number_and_others_join_it(
    member, shop, oil, days
):
    """A bill of the count's own day, and one that is older."""
    counted(oil, "20", days_ago=1)

    for came, number, total in ((Came.BEFORE, 20, "10000"), (Came.AFTER, 36, "11800")):
        bill = a_bill(a_line(oil, "16"), total=total, bill_date=ago(days))
        (question,) = asked(lambda bill=bill: save(member, shop, bill)).counts
        foretold = {one.came: one.shown_shelf for one in question.choices}

        agrees(save_answered(member, shop, bill, came=came))

        assert number_of(oil) == number
        assert foretold[came] == f"{number} litres"


def test_stock_10_a_bill_typed_late_for_goods_already_counted_moves_no_number(member, shop, oil):
    """2 litres are there, 10 come on the 12th, 12 are counted on the 15th, and the bill for the 10
    is typed on the 16th."""
    counted(oil, "2", days_ago=9)
    counted(oil, "12", days_ago=2, said=D("2"), reason="The bill had not come")
    bill = a_bill(a_line(oil), bill_date=ago(5))

    agrees(save_answered(member, shop, bill, came=Came.BEFORE))

    assert (number_of(oil), to_pay(shop)) == (12, 10000)


def test_stock_39_goods_of_two_bills_that_came_after_one_count_join_as_one(member, shop, oil):
    """Neither is first, so one costs the average of the two, and then of what was there."""
    save(member, shop, a_bill(a_line(oil, "10", "9000"), bill_date=ago(9)))
    counted(oil, "10", days_ago=5)
    for dated, amount in ((6, "10000"), (8, "14000")):
        bill = a_bill(a_line(oil, "10", amount), bill_date=ago(dated))
        agrees(save_answered(member, shop, bill, came=Came.AFTER))

    history = stock_history_of(member.workshop, branch_of(member.workshop), member.user, oil)

    assert (history.shelf.number, history.cost_per_unit) == (30, 1100)
    newest = [row.movement.happened_at for row in history.rows[:2]]
    assert newest[0] == newest[1]


# Changing one (STOCK-28, STOCK-57).


def test_stock_28_only_what_this_person_changed_is_saved_with_its_reason(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil, "20", "7500"), total="7500", number="4521"))
    (line,) = saved_lines(purchase)
    typed = a_bill(a_line(oil, "2", "750", key=line.pk), total="750", number="not mine")
    key = uuid.uuid7()

    agrees(change(member, purchase, ["lines", "total"], typed, key=key, reason=" A  slip "))

    (line_now,) = saved_lines(purchase)
    assert (line_now.pk, line_now.quantity, line_now.amount) == (line.pk, 2, 750)
    assert (purchase.bill_number, number_of(oil), to_pay(shop)) == ("4521", 2, 750)
    kept = Change.objects.get()
    assert (kept.pk, kept.what, kept.record_key, kept.by, kept.reason) == (
        key,
        "purchase",
        purchase.pk,
        member.user,
        "A slip",
    )
    assert kept.label == "Malabar Lubes, bill 4521, 750"
    assert [(one["figure"], one["before"], one["after"]) for one in kept.figures] == [
        ("total", "7500.00", "750.00"),
        ("quantity", "20.00", "2.00"),
        ("amount", "7500.00", "750.00"),
    ]
    assert kept.figures[1]["of"] == "5W-30 Castrol Edge, litres"


def test_stock_57_a_wrong_product_is_put_right_with_two_rows(member, shop, oil, grease):
    purchase = save(member, shop, a_bill(a_line(oil), a_line(oil, "1", "500"), bill_date=ago(3)))
    first, second = saved_lines(purchase)
    typed = a_bill(a_line(oil, key=first.pk), a_line(grease, "4", "500"), total="10500")

    agrees(change(member, purchase, ["lines"], typed))

    assert [(line.product, line.quantity) for line in saved_lines(purchase)] == [
        (oil, 10),
        (grease, 4),
    ]
    assert (number_of(oil), number_of(grease)) == (10, 4)
    assert not StockMovement.objects.filter(pk=second.movement_id).exists()
    figures = [
        (one["figure"], one.get("of"), one["before"], one["after"])
        for one in Change.objects.get().figures
    ]
    assert figures == [
        ("quantity", "5W-30 Castrol Edge, litres", "1.00", None),
        ("amount", "5W-30 Castrol Edge", "500.00", None),
        ("quantity", "Grease, kg", None, "4.00"),
        ("amount", "Grease", None, "500.00"),
    ]


def test_stock_57_a_line_with_a_key_of_another_purchase_is_a_new_line(member, shop, oil, grease):
    """Whatever a page sends, a change never takes the goods of another purchase."""
    other = save(member, shop, a_bill(a_line(grease, "4", "2000"), number="7"))
    (theirs,) = saved_lines(other)
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)
    more = a_bill(a_line(oil, key=line.pk), a_line(grease, "1", "500", key=theirs.pk))

    agrees(change(member, purchase, ["lines", "total"], more))

    assert [one.pk for one in saved_lines(other)] == [theirs.pk]
    assert [one.quantity for one in saved_lines(purchase)] == [10, 1]
    assert number_of(grease) == 5


def test_stock_57_the_last_line_is_never_taken_off(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, ["lines"], a_bill(total="10000"))

    assert refused.value.messages == [NO_GOODS]
    assert len(saved_lines(purchase)) == 1


def test_stock_28_the_bills_number_asks_no_reason_and_keeps_nothing(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    typed = a_bill(a_line(oil), number="4521", bill_date=ago(1))

    changed = change(member, purchase, ["bill_number"], typed, reason="")

    # Only the box this person changed is saved.
    assert (changed.bill_number, changed.bill_date) == ("4521", ago(0))
    assert not Change.objects.exists()


@pytest.mark.parametrize(
    ("changed", "bill"),
    [
        (["lines"], lambda line: a_bill(a_line(line.product, "9", key=line.pk))),
        (["total"], lambda line: a_bill(total="11800")),
        (["bill_date"], lambda line: a_bill(total="0", bill_date=ago(2))),
        (["charge"], lambda line: a_bill(total="0", charge="50")),
        (["discount"], lambda line: a_bill(total="0", discount="50")),
        (["gst"], lambda line: a_bill(total="0", gst="50")),
    ],
)
def test_stock_28_a_change_of_money_goods_or_the_date_needs_its_reason(
    member, shop, oil, changed, bill
):
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, changed, bill(line), reason="  ")

    assert refused.value.message_dict == {"reason": [WHY_PURCHASE_CHANGES]}
    assert (number_of(oil), to_pay(shop)) == (10, 10000)


def test_stock_28_the_gst_of_a_change_is_the_one_that_its_page_says(member, shop, oil):
    """No bill of this shop had one, and a colleague saves its first bill with a GST while a change
    is open. The page then counts with 18%, and so does the save."""
    save(member, shop, a_bill(a_line(oil, "1", "900"), bill_date=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil), total="12360", car_parts="2360"))
    (line,) = saved_lines(purchase)
    save(member, shop, a_bill(a_line(oil), total="11800", number="9"))

    bill = a_bill(a_line(oil, "9", "9000", line.pk), total="12980", car_parts="2360")
    changed = change(member, purchase, ["lines", "total"], bill)

    assert (changed.total, changed.gst) == (D("10620"), D("1620"))


def test_stock_28_parts_for_a_car_that_are_none_need_their_reason(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), total="14160", car_parts="2360"))

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, ["car_parts"], a_bill(total="0"), reason=" ")

    assert refused.value.message_dict == {"reason": [WHY_PURCHASE_CHANGES]}


@pytest.mark.parametrize(
    ("changed", "bill"),
    [
        (["charge", "gst"], {"charge": "295", "gst": "1800"}),
        (["gst"], {"gst": "1845.50"}),
        (["car_parts", "charge", "gst"], {"car_parts": "295", "charge": "0", "gst": "1800"}),
    ],
)
def test_stock_29_a_figure_under_the_lines_from_an_old_page_is_refused_whole(
    member, shop, oil, changed, bill
):
    """Someone else put its discount right meanwhile."""
    purchase = save(member, shop, a_bill(a_line(oil), total="12095", charge="250"))
    opened = stamp_now(purchase)
    change(member, purchase, ["discount", "total"], a_bill(total="11095", discount="1000"))

    with pytest.raises(PurchaseChanged):
        change(member, purchase, changed, a_bill(total="0", **bill), opened=opened)


def test_stock_29_a_charge_and_a_discount_that_moved_together_make_an_old_page_too(
    member, shop, oil
):
    """The total and the GST stay the same then."""
    bill = a_bill(a_line(oil), total="10915", charge="250", discount="1000")
    purchase = save(member, shop, bill)
    opened = stamp_now(purchase)
    both = a_bill(total="0", charge="350", discount="1100")
    changed = change(member, purchase, ["charge", "discount"], both)
    assert (changed.total, changed.gst) == (10915, 1665)

    with pytest.raises(PurchaseChanged):
        change(member, purchase, ["charge"], a_bill(total="0", charge="250"), opened=opened)


def test_stock_28_a_new_date_moves_the_goods_and_is_kept(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))

    changed = agrees(change(member, purchase, ["bill_date"], a_bill(total="0", bill_date=ago(8))))

    assert changed.bill_date == ago(8)
    assert [(one["figure"], one["kind"]) for one in Change.objects.get().figures] == [
        ("bill_date", "date")
    ]


def test_stock_28_the_figures_under_the_lines_may_be_put_right_alone(member, shop, oil):
    """What was typed as a discount was transport with a GST of 5%, on a bill of three figures."""
    bill = a_bill(a_line(oil), total="11050", charge="250", discount="1000")
    purchase = save(member, shop, bill)
    assert purchase.gst == 1800

    typed = a_bill(total="0", charge="550", gst="500")
    changed = agrees(change(member, purchase, ["charge", "discount", "gst"], typed))

    assert changed.figures == BillFigures(D("11050"), D("500"), other_charge=D("550"))
    kept = Change.objects.get()
    assert figures_before(kept) == {"gst": 1800, "other_charge": 250, "discount": 1000}
    assert figures_after(kept) == {"gst": 500, "other_charge": 550, "discount": None}
    # It cost what is owed for it before and after, so nothing of the shelf moved.
    assert saved_lines(changed)[0].movement.cost == 11050


def test_stock_28_office_changes_one_typed_long_ago_past_every_edit_window(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(200)))
    Purchase.objects.filter(pk=purchase.pk).update(
        typed_at=timezone.make_aware(timezone.datetime(2026, 2, 1))
    )

    change(member, purchase, ["total"], a_bill(total="11800"))

    assert to_pay(shop) == 11800


def test_stock_48_goods_given_back_after_a_count_leave_the_shelf_to_be_counted_again(
    member, shop, oil
):
    """10 came on the 12th, 10 were counted on the 15th, 2 went back on the 20th, and the purchase
    is put right to 8: the shelf still says 10, and nothing is asked."""
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(8)))
    (line,) = saved_lines(purchase)
    counted(oil, "10", days_ago=5)
    fewer = a_bill(a_line(oil, "8", "8000", key=line.pk), total="8000")

    agrees(change(member, purchase, ["lines", "total"], fewer))

    assert (number_of(oil), to_pay(shop)) == (10, 8000)


# Where the goods stand, on a change (STOCK-64, ADR-0048).


@pytest.fixture
def in_the_count(member, shop, oil):
    """The 16 litres of a bill of 9 days ago were among the 20 that were counted 5 days ago."""
    purchase = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(9)))
    counted(oil, "20", days_ago=5)
    return purchase


def test_stock_64_a_date_put_right_over_a_count_never_adds_its_goods_twice(
    member, shop, oil, in_the_count
):
    later = a_bill(total="0", bill_date=ago(3))
    with pytest.raises(Asks):
        change(member, in_the_count, ["bill_date"], later)
    assert number_of(oil) == 20

    changed = change_answered(member, in_the_count, ["bill_date"], later, came=Came.BEFORE)

    assert (agrees(changed).bill_date, number_of(oil)) == (ago(3), 20)
    # The answer holds on the next change, which asks nothing about it.
    agrees(change(member, in_the_count, ["total"], a_bill(total="11800")))
    assert number_of(oil) == 20


def test_stock_64_a_date_put_right_over_a_count_adds_goods_that_came_after_it(
    member, shop, oil, in_the_count
):
    later = a_bill(total="0", bill_date=ago(3))

    agrees(change_answered(member, in_the_count, ["bill_date"], later, came=Came.AFTER))

    assert number_of(oil) == 36
    # Put back, its old date says that it may have been there, so it asks once more.
    back = a_bill(total="0", bill_date=ago(9))
    agrees(change_answered(member, in_the_count, ["bill_date"], back, came=Came.BEFORE))
    assert number_of(oil) == 20


def test_stock_64_a_wrong_answer_is_put_right_with_its_reason_and_is_kept(
    member, shop, oil, in_the_count
):
    """It moves goods worth 10,000 on the shelf, so it is a change like another quantity."""
    question = its_question(member, in_the_count, oil)
    no = said_of(question, Came.AFTER)
    with pytest.raises(ValidationError) as refused:
        change(member, in_the_count, [], a_bill(total="0"), no, reason=" ")
    assert refused.value.message_dict == {"reason": [WHY_PURCHASE_CHANGES]}

    key, opened = uuid.uuid7(), stamp_now(in_the_count)
    for _tap in range(2):
        agrees(change(member, in_the_count, [], a_bill(total="0"), no, key=key, opened=opened))

    assert number_of(oil) == 36
    kept = Change.objects.get()
    assert [(one["figure"], one["of"], one["before"], one["after"]) for one in kept.figures] == [
        ("counted_on", "5W-30 Castrol Edge", ago(5).isoformat(), None)
    ]
    # And back again, by its own question.
    yes = said_of(its_question(member, in_the_count, oil), Came.BEFORE)
    agrees(change(member, in_the_count, [], a_bill(total="0"), yes))
    assert number_of(oil) == 20


def test_stock_64_the_answer_the_goods_have_changes_nothing(member, oil, in_the_count):
    yes = said_of(its_question(member, in_the_count, oil), Came.BEFORE)

    change(member, in_the_count, [], a_bill(total="0"), yes, reason="")
    change(member, in_the_count, ["bill_number"], a_bill(number="45"), yes, reason="")

    in_the_count.refresh_from_db()
    assert in_the_count.bill_number == "45"
    assert not Change.objects.exists()


def test_stock_64_an_answer_after_someone_elses_is_refused_whole(member, oil, in_the_count):
    """Two people open the change, and both put its answer right."""
    opened = stamp_now(in_the_count)
    no = said_of(its_question(member, in_the_count, oil), Came.AFTER)
    change(member, in_the_count, [], a_bill(total="0"), no, opened=opened)

    with pytest.raises(PurchaseChanged):
        change(member, in_the_count, ["total"], a_bill(total="11800"), no, opened=opened)
    # The bill's number undoes nothing.
    change(member, in_the_count, ["bill_number"], a_bill(number="45"), no, opened=opened, reason="")
    assert number_of(oil) == 36


def test_stock_28_what_is_kept_says_which_count_has_the_goods_in_it(
    member, shop, oil, grease, in_the_count
):
    """A can that was forgotten, and a product that came after its own count."""
    counted(grease, "2", days_ago=5)
    (line,) = saved_lines(in_the_count)
    lines = (
        a_line(oil, "16", "10000", key=line.pk),
        a_line(oil, "4", "2500"),
        a_line(grease, "1", "500"),
    )
    more = a_bill(*lines, bill_date=ago(9))

    agrees(change_answered(member, in_the_count, ["lines", "total"], more, came=Came.AFTER))

    # Every product was answered with one word here, so the oil moved too.
    assert (number_of(oil), number_of(grease)) == (40, 3)
    kept = {(one["figure"], one.get("of")): one["after"] for one in Change.objects.get().figures}
    assert kept["counted_on", "5W-30 Castrol Edge"] is None
    assert ("counted_on", "Grease") not in kept


def test_stock_5_only_the_amounts_of_a_turned_off_products_purchase_change(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)
    StockMovementFactory(workshop=shop.workshop, product=oil, used=True, quantity=D("10"))
    Product.objects.filter(pk=oil.pk).update(is_active=False)
    cheaper = a_bill(a_line(oil, "10", "9000", key=line.pk), total="9000")
    fewer = a_bill(a_line(oil, "9", "9000", key=line.pk), total="9000")

    with pytest.raises(ProductTurnedOff):
        change(member, purchase, ["lines", "total"], fewer)
    with pytest.raises(ProductTurnedOff):
        delete(member, purchase)
    agrees(change(member, purchase, ["lines", "total"], cheaper))

    assert (to_pay(shop), number_of(oil)) == (9000, 0)


@pytest.mark.parametrize(
    ("what", "moves"),
    [
        pytest.param(lambda typed: replace(typed, total=D("11800")), False, id="the total"),
        pytest.param(lambda typed: with_quantity(typed, "14"), True, id="a quantity"),
        pytest.param(lambda typed: replace(typed, bill_date=ago(12)), True, id="an older date"),
        pytest.param(lambda typed: replace(typed, bill_date=ago(3)), False, id="over its count"),
        pytest.param(lambda typed: replace(typed, bill_date=None), False, id="no date for now"),
    ],
)
def test_stock_5_the_page_says_of_a_turned_off_product_what_its_save_would(
    member, oil, in_the_count, what, moves
):
    """One judge for both: whether its goods would move on the shelf. Its count has them in it, as a
    person said, so a date after that count moves nothing."""
    oil.is_active = False
    oil.save()
    lines = saved_lines(in_the_count)
    typed = what(typed_as(in_the_count, lines))
    place = in_the_count.workshop, in_the_count.branch
    question = its_question(member, in_the_count, oil, typed) if typed.bill_date else None
    yes = said_of(question, Came.BEFORE) if question else Answers()

    changed = {"lines", "total", "bill_date"}
    said = turned_off_goods(
        *place, typed, yes, [oil], purchase=in_the_count, lines=lines, changed=changed
    )

    assert said == ([oil] if moves else [])
    if typed.bill_date is None:
        return
    if moves:
        with pytest.raises(ProductTurnedOff):
            change(member, in_the_count, changed, typed, yes)
    else:
        change(member, in_the_count, changed, typed, yes)
    assert number_of(oil) == 20


def with_quantity(typed, quantity):
    """A purchase as it is typed, with another quantity in its first line."""
    first, *rest = typed.lines
    return replace(typed, lines=(replace(first, quantity=D(quantity)), *rest))


def test_stock_5_another_answer_moves_a_turned_off_products_goods_within_one_day_too(
    member, shop, oil
):
    """Counted on the bill's own day, so before that count and after it are places of one day."""
    purchase = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(5)))
    counted(oil, "20", days_ago=5)
    after = said_of(its_question(member, purchase, oil), Came.AFTER)
    oil.is_active = False
    oil.save()

    with pytest.raises(ProductTurnedOff):
        change(member, purchase, [], typed_as(purchase, saved_lines(purchase)), after)

    assert number_of(oil) == 20


def test_stock_5_an_open_question_says_nothing_yet_of_a_turned_off_product(
    member, oil, in_the_count
):
    """The date is put past the count, and only the answer says whether its goods move."""
    oil.is_active = False
    oil.save()
    lines = saved_lines(in_the_count)
    later = replace(typed_as(in_the_count, lines), bill_date=ago(3))
    place, saved = (in_the_count.workshop, in_the_count.branch), {"purchase": in_the_count}
    saved |= {"lines": lines, "changed": {"bill_date"}}
    question = its_question(member, in_the_count, oil, later)

    assert question.is_open
    assert turned_off_goods(*place, later, Answers(), [oil], **saved) == []
    with pytest.raises(Asks):
        change(member, in_the_count, ["bill_date"], later)

    no, yes = (said_of(question, one) for one in (Came.AFTER, Came.BEFORE))
    assert turned_off_goods(*place, later, no, [oil], **saved) == [oil]
    with pytest.raises(ProductTurnedOff):
        change(member, in_the_count, ["bill_date"], later, no)
    agrees(change(member, in_the_count, ["bill_date"], later, yes))
    assert number_of(oil) == 20


def test_stock_5_what_someone_else_changed_is_not_said_of_a_turned_off_product(member, shop, oil):
    """A colleague put the quantity right, then the product was counted to nothing and turned off.
    An old page still holds the older quantity, and this person types only the bill's number."""
    purchase = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(5)))
    old = typed_as(purchase, saved_lines(purchase))
    change(member, purchase, ["lines"], with_quantity(old, "10"))
    oil.is_active = False
    oil.save()
    place, lines = (purchase.workshop, purchase.branch), saved_lines(purchase)

    def said(**more):
        return turned_off_goods(
            *place, old, Answers(), [oil], purchase=purchase, lines=lines, **more
        )

    assert said(changed={"bill_number"}) == []
    assert said(changed={"lines"}) == [oil]


def test_stock_5_every_turned_off_product_that_would_move_is_said(member, shop, oil, grease):
    """And a new one too, also while the bill has no date yet. One that nothing is typed for is
    left alone."""
    other = ProductFactory(workshop=shop.workshop, name="Coolant")
    for product in (oil, grease, other):
        product.is_active = False
        product.save()
    typed = replace(a_bill(a_line(oil), a_line(grease)), bill_date=None)
    place = shop.workshop, branch_of(shop.workshop)

    assert turned_off_goods(*place, typed, Answers(), [oil, grease, other]) == [oil, grease]


def test_shop_12_nothing_of_a_turned_off_shops_purchase_changes(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    Shop.objects.filter(pk=shop.pk).update(is_active=False)

    with pytest.raises(ShopTurnedOff):
        change(member, purchase, ["total"], a_bill(total="11800"))
    with pytest.raises(ShopTurnedOff):
        delete(member, purchase)


# Two people, and a double tap (STOCK-29, SHOP-82).


def test_stock_29_a_change_after_someone_elses_is_refused_whole(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    opened = stamp_now(purchase)
    change(member, purchase, ["total"], a_bill(total="11800"))

    with pytest.raises(PurchaseChanged) as refused:
        change(member, purchase, ["bill_date"], a_bill(total="0", bill_date=ago(3)), opened=opened)

    assert refused.value.purchase == purchase
    purchase.refresh_from_db()
    assert (purchase.bill_date, purchase.total) == (timezone.localdate(), 11800)


def test_stock_29_an_old_page_is_never_judged_with_someone_elses_figures(member, shop, oil):
    """The page shows the oil at 10,000. Someone else made it free, and this person types a total:
    the words about free goods would be about a line they do not see."""
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))
    opened, (line,) = stamp_now(purchase), saved_lines(purchase)
    free = a_bill(a_line(oil, "10", "0", line.pk), total="0")
    change(member, purchase, ["lines", "total"], free)

    with pytest.raises(PurchaseChanged):
        change(member, purchase, ["total"], a_bill(total="11900"), opened=opened)


def test_stock_29_the_bills_number_is_put_over_someone_elses_change_of_the_money(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    opened = stamp_now(purchase)
    change(member, purchase, ["total"], a_bill(total="11800"))

    change(member, purchase, ["bill_number"], a_bill(number="4521"), opened=opened, reason="")

    purchase.refresh_from_db()
    assert (purchase.bill_number, purchase.total) == ("4521", 11800)


def test_stock_29_a_change_sent_twice_is_kept_once(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    opened, key = stamp_now(purchase), uuid.uuid7()
    (line,) = saved_lines(purchase)
    bill = a_bill(a_line(oil, "12", "12000", key=line.pk), a_line(oil, "1", "0"), total="12000")
    sent = {"opened": opened, "key": key, "reason": "The bill says so"}

    first = change(member, purchase, ["lines", "total"], bill, **sent)

    assert change(member, purchase, ["lines", "total"], bill, **sent) == first
    assert Change.objects.count() == 1
    assert (number_of(oil), len(saved_lines(purchase))) == (13, 2)


def test_stock_29_a_used_change_key_with_something_else_is_refused(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    key = uuid.uuid7()
    change(member, purchase, ["total"], a_bill(total="11800"), key=key)

    for typed, reason in (("11801", "The bill says so"), ("11800", "Another reason")):
        with pytest.raises(PurchaseChanged):
            change(member, purchase, ["total"], a_bill(total=typed), key=key, reason=reason)

    other = save(member, shop, a_bill(a_line(oil, "1", "70")))
    with pytest.raises(Http404):
        change(member, other, ["total"], a_bill(total="11800"), key=key)


def test_with_nothing_changed_nothing_is_saved(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))

    assert change(member, purchase, [], a_bill(total="5")) == purchase

    assert not Change.objects.exists()


# Nothing worked out is stored, so every save is in the next read (STOCK-45).


def test_stock_45_a_late_bill_an_amount_a_new_date_and_a_delete_are_in_the_next_read(
    member, shop, oil
):
    """4 of 10 litres are used. Then each save that can change what those 4 cost is made as its page
    makes it, and no code runs for the cost: the page that reads it next walks the movements."""

    def read():
        """What one costs now, and what the 4 cost."""
        history = stock_history_of(member.workshop, branch_of(member.workshop), member.user, oil)
        (use,) = (row for row in history.rows if row.movement.kind == MovementKind.USED)
        return history.cost_per_unit, use.worth

    first = save(member, shop, a_bill(a_line(oil, "10", "10000"), bill_date=ago(20)))
    noon = timezone.now() - timedelta(days=10)
    StockMovementFactory(
        used=True, workshop=member.workshop, product=oil, quantity=D(4), happened_at=noon
    )
    assert read() == (1000, 4000)

    save(member, shop, a_bill(a_line(oil, "10", "14000"), bill_date=ago(15)))
    assert read() == (1200, 4800)

    (line,) = saved_lines(first)
    put_right = a_bill(a_line(oil, "10", "12000", key=line.pk))
    change(member, first, ["lines", "total"], put_right)
    assert read() == (1300, 5200)

    # It came after the use: the 4 were of the other 10 alone.
    change(member, first, ["bill_date"], a_bill(total="12000", bill_date=ago(5)))
    assert read() == (1275, 5600)

    delete(member, first)
    assert read() == (1400, 5600)


# Deleting one (STOCK-28).


def delete(member, purchase, key=None, reason="Typed at the wrong shop"):
    return delete_purchase(
        member.workshop,
        branch_of(member.workshop),
        purchase.pk,
        key or uuid.uuid7(),
        member.user,
        reason=reason,
    )


def test_stock_28_a_delete_takes_its_goods_away_and_is_kept_whole(member, shop, oil, grease):
    lines = a_line(oil), a_line(grease, "2", "500")
    bill = a_bill(*lines, total="12000", number="4521", charge="1500")
    purchase = save(member, shop, bill)
    keys = [line.pk for line in saved_lines(purchase)]
    key = uuid.uuid7()

    kept = delete(member, purchase, key)

    assert not Purchase.objects.exists()
    assert not PurchaseLine.objects.exists()
    assert not StockMovement.objects.exists()
    assert (number_of(oil), to_pay(shop)) == (0, 0)
    assert (kept.pk, kept.deleted, kept.label) == (key, True, "Malabar Lubes, bill 4521, 12,000")
    words = [(one["figure"], one.get("of"), one["before"], one["after"]) for one in kept.figures]
    assert words == [
        ("bill_date", None, timezone.localdate().isoformat(), None),
        ("total", None, "12000.00", None),
        ("other_charge", None, "1500.00", None),
        ("quantity", "5W-30 Castrol Edge, litres", "10.00", None),
        ("amount", "5W-30 Castrol Edge", "10000.00", None),
        ("quantity", "Grease, kg", "2.00", None),
        ("amount", "Grease", "500.00", None),
    ]
    assert {uuid.UUID(one["row"]) for one in kept.figures if "row" in one} == set(keys)
    # The same delete again is a double tap; with another reason it is not found.
    assert delete(member, purchase, key) == kept
    with pytest.raises(Http404):
        delete(member, purchase, key, reason="Something else")


def test_stock_28_a_delete_needs_its_reason(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))

    with pytest.raises(ValidationError) as refused:
        delete(member, purchase, reason=" ")

    assert refused.value.message_dict == {"reason": ["Type why this purchase is deleted."]}
    assert number_of(oil) == 10


def test_stock_48_a_delete_after_a_count_leaves_the_shelf_as_it_was_counted(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(5)))
    counted(oil, "9", days_ago=2, said=D("10"), reason="Spilled")

    kept = delete(member, purchase)

    assert number_of(oil) == 9
    # And the change history says why it stayed.
    assert kept.figures[-1]["figure"] == "counted_on"
    assert (kept.figures[-1]["before"], kept.figures[-1]["after"]) == (ago(2).isoformat(), None)


def test_shop_10_a_stock_shop_with_a_purchase_to_pay_is_not_turned_off(member, shop, oil):
    save(member, shop, a_bill(a_line(oil)))

    with pytest.raises(StillToPay) as refused:
        turn_off(shop.workshop, shop.pk)

    assert refused.value.to_pay == to_pay_everywhere(shop.workshop, shop) == 10000


# Two saves at one moment. These need real commits.


def at_once(*sends):
    """Runs these saves in threads of their own, held until all of them wait for one lock, and
    answers with what each one gave or raised."""
    answers = [None] * len(sends)

    def run(index, send):
        try:
            answers[index] = send()
        except Exception as raised:  # noqa: BLE001 (the test looks at what it is)
            answers[index] = raised
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=one) for one in enumerate(sends)]
    return threads, answers


@pytest.mark.django_db(transaction=True)
def test_stock_29_and_36_two_sends_of_one_bill_at_one_moment_never_save_it_twice(member, shop, oil):
    """One double tap, and beside it the same paper typed by someone else: the first is saved, its
    repeat gets it, and the other is asked, because the shop's row is locked before anyone looks."""
    key, bill = uuid.uuid7(), a_bill(a_line(oil), number="4521")
    threads, answers = at_once(
        lambda: save(member, shop, bill, key=key),
        lambda: save(member, shop, bill, key=key),
        lambda: save(member, shop, bill),
    )

    with transaction.atomic():
        Shop.objects.select_for_update().get(pk=shop.pk)
        for thread in threads:
            thread.start()
        wait_for_a_lock(3)
    for thread in threads:
        thread.join(timeout=20)

    assert Purchase.objects.count() == 1
    kinds = sorted(type(answer).__name__ for answer in answers)
    # Whichever of the two papers came first, the other one asked.
    assert kinds in (["Asks", "Purchase", "Purchase"], ["Asks", "Asks", "Purchase"])


@pytest.mark.django_db(transaction=True)
def test_stock_11_a_count_saved_a_moment_before_is_asked_about(member, shop, oil):
    """The purchase waits for the product's row, so a count that has it is seen, never missed."""
    threads, answers = at_once(lambda: save(member, shop, a_bill(a_line(oil))))

    with transaction.atomic():
        Product.objects.select_for_update().get(pk=oil.pk)
        threads[0].start()
        wait_for_a_lock()
        counted(oil, "12", days_ago=0, hour=0)
    threads[0].join(timeout=20)

    assert isinstance(answers[0], Asks)
    assert [one.product for one in answers[0].check.questions.counts] == [oil]


@pytest.mark.django_db(transaction=True)
def test_stock_64_a_count_saved_a_moment_before_a_change_is_asked_about_too(member, shop, oil):
    """The date of a bill is put right while a colleague saves a count between the two days. Read
    before the lock, the count would be missed, and the shelf would say 36 where 20 are."""
    purchase = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(9)))
    later = a_bill(total="0", bill_date=ago(3))
    threads, answers = at_once(lambda: change(member, purchase, ["bill_date"], later))

    with transaction.atomic():
        Product.objects.select_for_update().get(pk=oil.pk)
        threads[0].start()
        wait_for_a_lock()
        counted(oil, "20", days_ago=5)
    threads[0].join(timeout=20)

    assert isinstance(answers[0], Asks)
    assert [one.product for one in answers[0].check.questions.counts] == [oil]
    assert number_of(oil) == 20


def test_date_boxes_are_days_and_never_moments(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=date(2026, 12, 1)))

    assert purchase.bill_date == date(2026, 12, 1)
    assert asked(lambda: save(member, shop, a_bill(a_line(oil), bill_date=date(2026, 12, 1)))).twin


# What the review of 2026-12-18 found.


def test_stock_29_the_same_bill_with_another_answer_is_never_called_saved(member, shop, oil):
    """The goods were said to be in the count, and an old card then says they came after it."""
    counted(oil, "20", days_ago=1)
    bill = a_bill(a_line(oil), bill_date=ago(1))
    key = uuid.uuid7()
    questions = asked(lambda: save(member, shop, bill))
    yes, no = (answered(questions, came=one) for one in (Came.BEFORE, Came.AFTER))

    saved = save(member, shop, bill, yes, key)

    assert save(member, shop, bill, yes, key) == saved
    with pytest.raises(KeyUsed):
        save(member, shop, bill, no, key)
    assert number_of(oil) == 20


def test_stock_29_a_change_with_another_figure_is_never_called_saved(member, shop, oil):
    """What the bill says more was transport. An old page then says it was parts for a car, which
    are not owed here."""
    purchase = save(member, shop, a_bill(a_line(oil)))
    bill, key, stamp = a_bill(a_line(oil), total="10400"), uuid.uuid7(), stamp_now(purchase)
    transport = replace(bill, charge=D("400"))
    car = replace(bill, car_parts=D("400"))

    assert asked(lambda: change(member, purchase, {"total"}, bill, opened=stamp)).foot.is_open
    for _tap in range(2):
        change(member, purchase, {"total", "charge"}, transport, opened=stamp, key=key)

    with pytest.raises(PurchaseChanged):
        change(member, purchase, {"total", "car_parts", "charge"}, car, opened=stamp, key=key)
    purchase.refresh_from_db()
    assert (purchase.total, purchase.other_charge) == (D("10400"), D("400"))


def test_stock_64_a_product_put_on_a_change_is_asked_about_and_the_same_send_twice_is_one(
    member, shop, oil, grease
):
    """Its older line stands before a count, and stays there."""
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(1)))
    counted(oil, "10", days_ago=1)
    counted(grease, "2", days_ago=1)
    (line,) = saved_lines(purchase)
    lines = (a_line(oil, "10", "10000", line.pk), a_line(grease, "2", "2000"))
    bill, key, stamp = a_bill(*lines, bill_date=ago(1)), uuid.uuid7(), stamp_now(purchase)
    more = {"opened": stamp, "key": key}
    questions = asked(lambda: change(member, purchase, {"lines", "total"}, bill, **more))
    assert [(one.product, one.is_open) for one in questions.counts] == [
        (oil, False),
        (grease, True),
    ]
    (new,) = (one for one in questions.counts if one.is_open)

    for _tap in range(2):
        change(member, purchase, {"lines", "total"}, bill, said_of(new, Came.AFTER), **more)

    assert (number_of(oil), number_of(grease)) == (10, 4)
    with pytest.raises(PurchaseChanged):
        change(member, purchase, {"lines", "total"}, bill, said_of(new, Came.BEFORE), **more)


def test_stock_28_a_product_renamed_at_that_very_moment_is_no_change_of_the_purchase(
    member, shop, oil, monkeypatch
):
    """The change waits for the product that someone is renaming, and reads its name after that."""
    purchase = save(member, shop, a_bill(a_line(oil)))
    locked = services.lock_products

    def renamed_meanwhile(workshop, keys):
        Product.objects.filter(pk=oil.pk).update(name="5W-30 Castrol Edge LL")
        return locked(workshop, keys)

    monkeypatch.setattr(services, "lock_products", renamed_meanwhile)

    change(member, purchase, {"bill_number"}, a_bill(number="4521"), reason="")

    purchase.refresh_from_db()
    assert purchase.bill_number == "4521"
    assert not Change.objects.exists()


def test_stock_28_why_is_asked_before_any_question(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, {"total"}, a_bill(total="10400"), reason=" ")

    assert "reason" in refused.value.message_dict


def test_stock_29_a_number_that_asks_is_done_when_its_answer_is_sent_again(member, shop, oil):
    """The number keeps no entry, so the second tap has none to know the first by."""
    save(member, shop, a_bill(a_line(oil, "9", "9000"), number="101"))
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))
    stamp, bill = stamp_now(purchase), a_bill(a_line(oil), total="11800", number="101")
    more = {"opened": stamp, "key": uuid.uuid7(), "reason": ""}
    questions = asked(lambda: change(member, purchase, {"bill_number"}, bill, **more))
    answers = answered(questions, another=True)

    for _tap in range(2):
        change(member, purchase, {"bill_number"}, bill, answers, **more)

    purchase.refresh_from_db()
    assert (purchase.bill_number, purchase.gst) == ("101", D("1800"))
    assert not Change.objects.exists()


def test_stock_28_the_very_gst_that_the_page_works_out_is_no_change(member, shop, oil):
    """The paper's own GST typed over the page's, which is the same figure."""
    purchase = save(member, shop, a_bill(a_line(oil), total="10620", discount="1180"))

    change(member, purchase, {"gst"}, a_bill(total="0", gst="1800"), reason="")

    assert not Change.objects.exists()
    # A paisa away it is another one, and asks why.
    with pytest.raises(ValidationError):
        change(member, purchase, {"gst"}, a_bill(total="0", gst="1799.99"), reason="")


# What the check of those fixes found, the same night.


def test_stock_28_parts_for_a_car_ticked_by_mistake_are_put_right_as_a_charge(member, shop, oil):
    """The paper's own total is kept, so all of it is explained again."""
    save(member, shop, a_bill(a_line(oil), total="11800", bill_date=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil), total="12000", car_parts="200"))
    assert to_pay(shop) == 23600

    agrees(change(member, purchase, ["charge", "car_parts"], a_bill(total="0", charge="200")))

    assert to_pay(shop) == 23800
    kept = Change.objects.get()
    assert figures_before(kept) == {"total": 11800, "other_charge": None, "car_parts": 200}
    assert figures_after(kept) == {"total": 12000, "other_charge": 200, "car_parts": None}


def test_stock_28_another_total_on_the_paper_alone_is_kept_too(member, shop, oil):
    """The parts for a car on it cost 100 more than was read. What is owed here stays."""
    purchase = save(member, shop, a_bill(a_line(oil), total="14160", car_parts="2360"))
    # The tick is for another amount now, so it is asked for again.
    questions = asked(lambda: change(member, purchase, ["total"], a_bill(total="14260")))
    assert questions.foot.left == 2460

    more = a_bill(total="14260", car_parts="2460")
    changed = agrees(change(member, purchase, ["total", "car_parts"], more))

    assert (changed.total, changed.bill_total, to_pay(shop)) == (11800, 14260, 11800)
    kept = Change.objects.get()
    assert (figures_before(kept), figures_after(kept)) == (
        {"car_parts": 2360},
        {"car_parts": 2460},
    )


def test_stock_5_a_change_nothing_can_save_asks_nothing_first(member, shop, oil):
    """10 came, all were used and counted at 0, and the oil was turned off. Of another quantity
    the bill's total would be asked about, and no answer could save it."""
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(9)))
    (line,) = saved_lines(purchase)
    counted(oil, "0", days_ago=4)
    Product.objects.filter(pk=oil.pk).update(is_active=False)
    fewer = a_bill(a_line(oil, "8", "8000", key=line.pk), total="14000", bill_date=ago(9))

    with pytest.raises(ProductTurnedOff):
        change(member, purchase, ["lines", "total"], fewer)
    assert number_of(oil) == 0
