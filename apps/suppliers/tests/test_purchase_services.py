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
from apps.inventory.selectors import shelf_of, stock_history_of
from apps.inventory.services import ProductTurnedOff
from apps.inventory.tests.factories import ProductFactory, StockMovementFactory
from apps.suppliers import services
from apps.suppliers.models import Purchase, PurchaseLine, Shop, ShopPayment
from apps.suppliers.purchase_check import Answers, Came, IsTwin
from apps.suppliers.purchase_money import BillFigures, WhyLeft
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
)
from apps.suppliers.tests.factories import ShopFactory
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    ago,
    asked,
    branch_of,
    change,
    change_answered,
    counted,
    save,
    save_answered,
    saved_lines,
    stamp_of,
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


def agrees(purchase):
    """What must hold for every purchase, after each save (ADR-0046): each line and its movement are
    one fact in one branch, on the purchase's day, and the goods cost what is owed for them, with
    the discount on top."""
    purchase.refresh_from_db()
    lines = saved_lines(purchase)
    assert lines
    for line in lines:
        movement = line.movement
        assert (line.branch, line.workshop) == (purchase.branch, purchase.workshop)
        assert (movement.branch, movement.kind) == (purchase.branch, MovementKind.CAME_IN)
        assert timezone.localdate(movement.happened_at) == purchase.came_on
    assert sum(line.movement.cost for line in lines) == purchase.total + purchase.discount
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
        came_on=ago(3),
        number=" KL/4521 ",
        dated=ago(4),
    )

    purchase = agrees(save(member, shop, bill, key=key))

    assert (purchase.pk, purchase.shop, purchase.typed_by) == (key, shop, member.user)
    assert (purchase.came_on, purchase.bill_number, purchase.bill_date) == (
        ago(3),
        "KL/4521",
        ago(4),
    )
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
    alone = agrees(save(member, shop, a_bill(a_line(grease, "1", "0"), came_on=ago(90))))
    assert (alone.total, number_of(grease)) == (0, 2)


def test_stock_46_the_goods_stand_at_the_start_of_the_day_they_came(member, shop, oil):
    (line,) = saved_lines(save(member, shop, a_bill(a_line(oil), came_on=ago(3))))

    assert timezone.localtime(line.movement.happened_at).time() == time(0)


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
            lambda oil: a_bill(*[a_line(oil, "1", "9999999999.99")] * 2, total="1"),
            [TOO_MUCH],
            id="amounts too large together",
        ),
        pytest.param(
            lambda oil: a_bill(a_line(oil), came_on=ago(-1)),
            {"came_on": ["This day is in the future. Check the year."]},
            id="a day in the future",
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


def test_stock_29_an_answered_purchase_sent_twice_is_saved_once(member, shop, oil):
    key, bill = uuid.uuid7(), a_bill(a_line(oil), total="14160")
    answers = {"gst": D("1800"), "why": WhyLeft.CAR}
    first = save_answered(member, shop, bill, key=key, **answers)

    assert save(member, shop, bill, Answers(asked="any card", **answers), key) == first
    assert Purchase.objects.count() == 1


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(lambda oil: a_bill(a_line(oil, "11"), total="11800"), id="a quantity"),
        pytest.param(lambda oil: a_bill(a_line(oil), total="10000"), id="the total"),
        pytest.param(lambda oil: a_bill(a_line(oil), total="11800", number="1"), id="the number"),
        pytest.param(lambda oil: a_bill(a_line(oil), total="11800", dated=ago(1)), id="the date"),
        pytest.param(
            lambda oil: a_bill(a_line(oil), a_line(oil, "1", "0"), total="11800"), id="a line more"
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


def test_stock_37_nothing_is_saved_before_its_card_is_answered(member, shop, oil):
    with pytest.raises(Asks):
        save(member, shop, a_bill(a_line(oil), total="12300"))

    assert not Purchase.objects.exists()
    assert not StockMovement.objects.exists()


@pytest.mark.parametrize(
    ("total", "why", "kept", "owed"),
    [
        ("12000", WhyLeft.CHARGE, {"other_charge": D("200")}, "12000"),
        ("11300", WhyLeft.DISCOUNT, {"discount": D("500")}, "11300"),
        # Owed in Spare shops, and taken off the purchase the goods came with.
        ("14160", WhyLeft.CAR, {"elsewhere": D("2360")}, "11800"),
        ("11300", WhyLeft.BACK, {"elsewhere": D("-500")}, "11800"),
    ],
)
def test_stock_24_each_answer_is_owed_and_costed_right(member, shop, oil, total, why, kept, owed):
    bill = a_bill(a_line(oil), total=total)

    purchase = agrees(save_answered(member, shop, bill, gst=D("1800"), why=why))

    assert purchase.figures == BillFigures(D(owed), D("1800"), **kept)
    assert purchase.bill_total == D(total)
    assert to_pay(shop) == D(owed)
    # A discount never changes a cost (STOCK-33).
    (line,) = saved_lines(purchase)
    assert line.movement.cost == (12000 if why == WhyLeft.CHARGE else 11800)


def test_stock_24_a_credit_on_a_bill_typed_late_is_no_payment_of_office(member, shop, oil):
    """Office may date money only 3 days back, and a bill is typed later than that: its credit stays
    with it, and is in no figure of the shop's payments."""
    bill = a_bill(a_line(oil), total="11300", came_on=ago(20))

    save_answered(member, shop, bill, gst=D("1800"), why=WhyLeft.DISCOUNT)

    money = money_of(shop.workshop, branch_of(shop.workshop), shop)
    assert (money.purchased, money.discount, money.paid) == (11300, 0, 0)
    assert not ShopPayment.objects.exists()


def test_stock_36_another_bill_of_the_same_total_is_saved_once_it_is_said(member, shop, oil):
    save(member, shop, a_bill(a_line(oil), came_on=ago(7)))

    save_answered(member, shop, a_bill(a_line(oil)), twin=IsTwin.OTHER)

    assert (Purchase.objects.count(), number_of(oil), to_pay(shop)) == (2, 20, 20000)


def test_stock_11_goods_join_the_count_of_their_day_or_stand_in_it(member, shop, oil):
    counted(oil, "12", days_ago=1)

    save_answered(member, shop, a_bill(a_line(oil), came_on=ago(1)), came=Came.BEFORE)
    assert number_of(oil) == 12

    late = a_bill(a_line(oil), total="11800", came_on=ago(1))
    agrees(save_answered(member, shop, late, came=Came.AFTER))
    assert number_of(oil) == 22


def test_stock_10_a_bill_typed_late_for_goods_already_counted_moves_no_number(member, shop, oil):
    """2 litres are there, 10 come on the 12th, 12 are counted on the 15th, and the bill for the 10
    is typed on the 16th."""
    counted(oil, "2", days_ago=9)
    counted(oil, "12", days_ago=2, said=D("2"), reason="The bill had not come")

    agrees(save_answered(member, shop, a_bill(a_line(oil), came_on=ago(5))))

    assert (number_of(oil), to_pay(shop)) == (12, 10000)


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
    purchase = save(member, shop, a_bill(a_line(oil), a_line(oil, "1", "500"), came_on=ago(3)))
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


def test_stock_57_the_last_line_is_never_taken_off(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, ["lines"], a_bill(total="10000"))

    assert refused.value.messages == [NO_GOODS]
    assert len(saved_lines(purchase)) == 1


def test_stock_28_the_bills_number_and_its_date_ask_no_reason_and_keep_nothing(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    typed = a_bill(a_line(oil), number="4521", dated=ago(1))

    changed = change(member, purchase, ["bill_number", "bill_date"], typed, reason="")

    assert (changed.bill_number, changed.bill_date) == ("4521", ago(1))
    assert not Change.objects.exists()


@pytest.mark.parametrize(
    ("changed", "bill"),
    [
        (["lines"], lambda line: a_bill(a_line(line.product, "9", key=line.pk))),
        (["total"], lambda line: a_bill(total="11800")),
        (["came_on"], lambda line: a_bill(total="0", came_on=ago(2))),
    ],
)
def test_stock_28_a_change_of_money_goods_or_the_day_needs_its_reason(
    member, shop, oil, changed, bill
):
    purchase = save(member, shop, a_bill(a_line(oil)))
    (line,) = saved_lines(purchase)

    with pytest.raises(ValidationError) as refused:
        change(member, purchase, changed, bill(line), reason="  ")

    assert refused.value.message_dict == {"reason": [WHY_PURCHASE_CHANGES]}
    assert (number_of(oil), to_pay(shop)) == (10, 10000)


def test_stock_28_a_new_day_moves_the_goods_and_is_kept(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))

    changed = agrees(change(member, purchase, ["came_on"], a_bill(total="0", came_on=ago(8))))

    assert changed.came_on == ago(8)
    assert [(one["figure"], one["kind"]) for one in Change.objects.get().figures] == [
        ("came_on", "date")
    ]


def test_stock_28_the_figures_under_the_lines_may_be_put_right_alone(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))
    again = {"reopened": True, "gst": D("500"), "why": WhyLeft.CHARGE}

    changed = agrees(change_answered(member, purchase, [], a_bill(total="0"), **again))

    assert changed.figures == BillFigures(D("11800"), D("500"), other_charge=D("1300"))
    kept = Change.objects.get()
    assert figures_before(kept) == {"gst": 1800, "other_charge": None}
    assert figures_after(kept) == {"gst": 500, "other_charge": 1300}


def test_stock_28_office_changes_one_typed_long_ago_past_every_edit_window(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(200)))
    Purchase.objects.filter(pk=purchase.pk).update(
        typed_at=timezone.make_aware(timezone.datetime(2026, 2, 1))
    )

    change(member, purchase, ["total"], a_bill(total="11800"))

    assert to_pay(shop) == 11800


def test_stock_48_goods_given_back_after_a_count_leave_the_shelf_to_be_counted_again(
    member, shop, oil
):
    """10 came on the 12th, 10 were counted on the 15th, 2 went back on the 20th, and the purchase
    is put right to 8: the shelf still says 10, and the page says so first."""
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(8)))
    (line,) = saved_lines(purchase)
    counted(oil, "10", days_ago=5)
    fewer = a_bill(a_line(oil, "8", "8000", key=line.pk), total="8000")

    agrees(change_answered(member, purchase, ["lines", "total"], fewer))

    assert (number_of(oil), to_pay(shop)) == (10, 8000)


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
    opened = stamp_of(purchase)
    change(member, purchase, ["total"], a_bill(total="11800"))

    with pytest.raises(PurchaseChanged) as refused:
        change(member, purchase, ["came_on"], a_bill(total="0", came_on=ago(3)), opened=opened)

    assert refused.value.purchase == purchase
    purchase.refresh_from_db()
    assert (purchase.came_on, purchase.total) == (timezone.localdate(), 11800)


def test_stock_29_the_bills_number_is_put_over_someone_elses_change_of_the_money(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    opened = stamp_of(purchase)
    change(member, purchase, ["total"], a_bill(total="11800"))

    change(member, purchase, ["bill_number"], a_bill(number="4521"), opened=opened, reason="")

    purchase.refresh_from_db()
    assert (purchase.bill_number, purchase.total) == ("4521", 11800)


def test_stock_29_a_change_sent_twice_is_kept_once(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil)))
    opened, key = stamp_of(purchase), uuid.uuid7()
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


def test_stock_45_a_late_bill_an_amount_a_new_day_and_a_delete_are_in_the_next_read(
    member, shop, oil
):
    """4 of 10 litres are used. Then each save that can change what those 4 cost is made as its page
    makes it, and no code runs for the cost: the page that reads it next walks the movements."""

    def read():
        """What one costs now, and what the 4 cost."""
        history = stock_history_of(member.workshop, branch_of(member.workshop), member.user, oil)
        (use,) = (row for row in history.rows if row.movement.kind == MovementKind.USED)
        return history.cost_per_unit, use.worth

    first = save(member, shop, a_bill(a_line(oil, "10", "10000"), came_on=ago(20)))
    noon = timezone.now() - timedelta(days=10)
    StockMovementFactory(
        used=True, workshop=member.workshop, product=oil, quantity=D(4), happened_at=noon
    )
    assert read() == (1000, 4000)

    save(member, shop, a_bill(a_line(oil, "10", "14000"), came_on=ago(15)))
    assert read() == (1200, 4800)

    (line,) = saved_lines(first)
    put_right = a_bill(a_line(oil, "10", "12000", key=line.pk))
    change(member, first, ["lines", "total"], put_right)
    assert read() == (1300, 5200)

    # It came after the use: the 4 were of the other 10 alone.
    change(member, first, ["came_on"], a_bill(total="12000", came_on=ago(5)))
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
    bill = a_bill(a_line(oil), a_line(grease, "2", "500"), total="12000", number="4521")
    purchase = save_answered(member, shop, bill, why=WhyLeft.CHARGE)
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
        ("came_on", None, timezone.localdate().isoformat(), None),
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
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(5)))
    counted(oil, "9", days_ago=2, said=D("10"), reason="Spilled")

    delete(member, purchase)

    assert number_of(oil) == 9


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
    assert [one.product for one in answers[0].check.questions.counted_then] == [oil]


def test_date_boxes_are_days_and_never_moments(member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil), dated=date(2026, 12, 1)))

    assert purchase.bill_date == date(2026, 12, 1)
    assert asked(lambda: save(member, shop, a_bill(a_line(oil), dated=date(2026, 12, 1)))).twin


# What the review of 2026-12-18 found.


def test_stock_29_the_same_bill_with_another_answer_is_never_called_saved(member, shop, oil):
    """The goods were said to be in the count, and an old card then says they came after it."""
    counted(oil, "20", days_ago=1)
    bill = a_bill(a_line(oil), came_on=ago(1))
    key = uuid.uuid7()
    questions = asked(lambda: save(member, shop, bill))
    before, after = (Answers(questions.token, came=came) for came in (Came.BEFORE, Came.AFTER))

    saved = save(member, shop, bill, before, key)

    assert save(member, shop, bill, before, key) == saved
    with pytest.raises(KeyUsed):
        save(member, shop, bill, after, key)
    assert number_of(oil) == 20


def test_stock_29_a_change_with_another_answer_is_never_called_saved(member, shop, oil):
    """What the bill says less was a discount. An old card then says it was goods given back, which
    would be owed whole."""
    purchase = save(member, shop, a_bill(a_line(oil)))
    bill, key, stamp = a_bill(a_line(oil), total="9500"), uuid.uuid7(), stamp_of(purchase)

    questions = asked(lambda: change(member, purchase, {"total"}, bill, opened=stamp))
    discount, back = (
        Answers(questions.token, gst=D("0"), why=why) for why in (WhyLeft.DISCOUNT, WhyLeft.BACK)
    )
    for _tap in range(2):
        change(member, purchase, {"total"}, bill, discount, opened=stamp, key=key)

    with pytest.raises(PurchaseChanged):
        change(member, purchase, {"total"}, bill, back, opened=stamp, key=key)
    purchase.refresh_from_db()
    assert (purchase.total, purchase.discount) == (D("9500"), D("500"))


def test_stock_11_a_new_row_answered_after_the_count_is_the_same_send_twice(member, shop, oil):
    """Its older line stands before the count, and stays there."""
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(1)))
    counted(oil, "10", days_ago=1)
    (line,) = saved_lines(purchase)
    lines = (a_line(oil, "10", "10000", line.pk), a_line(oil, "2", "2000"))
    bill, key, stamp = a_bill(*lines, came_on=ago(1)), uuid.uuid7(), stamp_of(purchase)
    more = {"opened": stamp, "key": key}
    questions = asked(lambda: change(member, purchase, {"lines", "total"}, bill, **more))
    after = Answers(questions.token, came=Came.AFTER)

    for _tap in range(2):
        change(member, purchase, {"lines", "total"}, bill, after, **more)

    assert number_of(oil) == 12
    with pytest.raises(PurchaseChanged):
        before = Answers(questions.token, came=Came.BEFORE)
        change(member, purchase, {"lines", "total"}, bill, before, **more)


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
        change(member, purchase, {"total"}, a_bill(total="10500"), reason=" ")

    assert "reason" in refused.value.message_dict


def test_stock_29_a_question_answered_as_it_is_kept_is_done_when_it_is_sent_again(
    member, shop, oil
):
    """Put it right, with the same figures, and the bill's number beside it. The number keeps no
    entry, so the second tap has none to know the first by."""
    save(member, shop, a_bill(a_line(oil, "9", "9000"), number="101"))
    purchase = save(member, shop, a_bill(a_line(oil), total="11800"))
    stamp, bill = stamp_of(purchase), a_bill(a_line(oil), total="11800", number="101")
    more = {"opened": stamp, "key": uuid.uuid7(), "reason": ""}
    again = Answers(gst=D("1800"), reopened=True)
    questions = asked(lambda: change(member, purchase, {"bill_number"}, bill, again, **more))
    assert questions.twin
    answers = replace(again, asked=questions.token, twin=IsTwin.OTHER)

    for _tap in range(2):
        change(member, purchase, {"bill_number"}, bill, answers, **more)

    purchase.refresh_from_db()
    assert (purchase.bill_number, purchase.gst) == ("101", D("1800"))
    assert not Change.objects.exists()


def test_stock_28_a_question_opened_again_always_comes_first(member, shop, oil):
    """Nothing is answered yet, so nothing is taken for granted: not even that it has no GST."""
    purchase = save(member, shop, a_bill(a_line(oil)))

    again = Answers(reopened=True)

    questions = asked(lambda: change(member, purchase, set(), a_bill(a_line(oil)), again))

    assert questions.left.gst == 0


# What the check of those fixes found, the same night.


def test_stock_28_parts_for_a_car_answered_by_mistake_are_put_right_as_a_charge(member, shop, oil):
    """The paper's own total is kept, so its question opens on all that was left."""
    bill = a_bill(a_line(oil), total="12000")
    purchase = save_answered(member, shop, bill, gst=D("1800"), why=WhyLeft.CAR)
    again = {"reopened": True, "gst": D("1800"), "why": WhyLeft.CHARGE}

    agrees(change_answered(member, purchase, [], a_bill(total="0"), **again))

    assert to_pay(shop) == 12000
    kept = Change.objects.get()
    assert figures_before(kept) == {"total": 11800, "other_charge": None, "car_parts": 200}
    assert figures_after(kept) == {"total": 12000, "other_charge": 200, "car_parts": None}


def test_stock_28_another_total_on_the_paper_alone_is_kept_too(member, shop, oil):
    """The parts for a car on it cost 100 more than was read. What is owed here stays."""
    bill = a_bill(a_line(oil), total="14160")
    purchase = save_answered(member, shop, bill, gst=D("1800"), why=WhyLeft.CAR)
    (line,) = saved_lines(purchase)
    more = a_bill(a_line(oil, key=line.pk), total="14260")

    changed = agrees(change_answered(member, purchase, ["total"], more, why=WhyLeft.CAR))

    assert (changed.total, changed.bill_total, to_pay(shop)) == (11800, 14260, 11800)
    kept = Change.objects.get()
    assert (figures_before(kept), figures_after(kept)) == (
        {"car_parts": 2360},
        {"car_parts": 2460},
    )


def test_stock_5_a_change_nothing_can_save_asks_nothing_first(member, shop, oil):
    """10 came, all were used and counted at 0, and the oil was turned off. Fewer goods would ask
    about that count, and the answer could not be saved."""
    purchase = save(member, shop, a_bill(a_line(oil), came_on=ago(9)))
    (line,) = saved_lines(purchase)
    counted(oil, "0", days_ago=4)
    Product.objects.filter(pk=oil.pk).update(is_active=False)
    fewer = a_bill(a_line(oil, "8", "8000", key=line.pk), total="8000", came_on=ago(9))
    later = a_bill(a_line(oil, key=line.pk), came_on=ago(2))

    for boxes, bill in ((["lines", "total"], fewer), (["came_on"], later)):
        with pytest.raises(ProductTurnedOff):
            change(member, purchase, boxes, bill)
    assert number_of(oil) == 0
