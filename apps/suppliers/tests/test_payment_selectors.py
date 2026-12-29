"""What is to pay once a shop is paid, how far the payments reach down its parts, and the list of
them (apps/suppliers/selectors.py, docs/rules/shops.md). Each figure is held against a plain sum of
the rows, added up here by hand."""

import random
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.pages import one_page
from apps.core.periods import Period, chosen_period
from apps.suppliers.models import ShopKind, ShopPart, ShopPayment
from apps.suppliers.selectors import (
    PAYMENTS_PAGE_SIZE,
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    PaidMark,
    ShopMoney,
    money_of,
    money_without,
    payments_count,
    payments_of,
    reach_of,
    saved_pay,
    shops_for,
    to_pay_everywhere,
)
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.workshops.models import Branch
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def office():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def workshop(office):
    return office.workshop


@pytest.fixture
def branch(workshop):
    return Branch.objects.for_workshop(workshop).first()


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, name="Kochi Spares")


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def bought(shop, price, **values):
    price = None if price is None else Decimal(price)
    return ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=price, **values)


def paid(shop, amount, **values):
    return ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal(amount), **values)


def let_off(shop, amount, **values):
    return ShopDiscountFactory(workshop=shop.workshop, shop=shop, amount=Decimal(amount), **values)


# What is to pay.


def test_shop_40_what_is_to_pay_is_what_was_bought_less_what_was_paid_and_let_off(
    workshop, branch, shop
):
    # Over all time, because a debt is not a period.
    bought(shop, "100000", ordered_on=ago(700))
    bought(shop, "24300")
    paid(shop, "80000", paid_on=ago(600))
    paid(shop, "22000")
    let_off(shop, "150")

    money = money_of(workshop, branch, shop)

    assert (money.purchased, money.paid, money.discount) == (124300, 102000, 150)
    assert (money.to_pay, money.advance) == (22150, 0)


def test_shop_55_paid_is_cash_and_never_holds_a_discount(workshop, branch, shop):
    bought(shop, "1000")
    let_off(shop, "1000")

    money = money_of(workshop, branch, shop)

    assert (money.paid, money.discount, money.to_pay) == (0, 1000, 0)


@pytest.mark.parametrize(
    ("amount", "to_pay", "advance"),
    [("150.25", "0.25", "0"), ("150.50", "0", "0"), ("151", "0", "0.50")],
)
def test_shop_41_it_is_to_pay_or_an_advance_or_nothing_and_never_below_zero(
    workshop, branch, shop, amount, to_pay, advance
):
    bought(shop, "150.50")
    paid(shop, amount)

    money = money_of(workshop, branch, shop)

    assert (money.to_pay, money.advance) == (Decimal(to_pay), Decimal(advance))


def test_shop_51_a_shop_paid_before_anything_was_bought_holds_an_advance(workshop, branch, shop):
    paid(shop, "5000")

    money = money_of(workshop, branch, shop)

    assert (money.items, money.purchased, money.to_pay, money.advance) == (0, 0, 0, 5000)


def test_shop_62_the_figures_without_a_payment_and_its_discount_are_without_both(
    workshop, branch, shop
):
    bought(shop, "47000")
    entry = (paid(shop, "25000"), let_off(shop, "500"))
    paid(shop, "2000")

    money = money_without(workshop, branch, *entry)

    assert (money.paid, money.discount, money.to_pay) == (2000, 0, 45000)


@pytest.mark.parametrize("kind", [bought, paid, let_off])
def test_shop_62_the_figures_without_a_record_are_those_its_delete_leaves(
    workshop, branch, shop, kind
):
    bought(shop, "22150")
    bought(shop, None)
    paid(shop, "20000")
    let_off(shop, "150")
    record = kind(shop, "4200.50")
    foretold = money_without(workshop, branch, record)

    record.delete()

    found = money_of(workshop, branch, shop)
    assert (foretold.to_pay, foretold.advance) == (found.to_pay, found.advance)
    assert (foretold.purchased, foretold.paid, foretold.discount) == (
        found.purchased,
        found.paid,
        found.discount,
    )


def test_shop_3_another_branchs_payments_are_its_own(workshop, branch, shop):
    there = BranchFactory(workshop=workshop)
    bought(shop, "1000")
    bought(shop, "1000", branch=there)
    paid(shop, "400")
    paid(shop, "900", branch=there)
    let_off(shop, "100", branch=there)

    assert money_of(workshop, branch, shop).to_pay == 600
    assert money_of(workshop, there, shop).to_pay == 0


def test_shop_10_one_branchs_advance_never_hides_what_another_has_to_pay(workshop, branch, shop):
    there = BranchFactory(workshop=workshop)
    bought(shop, "1000")
    paid(shop, "1000", branch=there)

    assert to_pay_everywhere(workshop, shop) == 1000

    paid(shop, "1000")

    assert to_pay_everywhere(workshop, shop) == 0


def test_shop_15_an_advance_at_one_shop_never_lowers_what_the_others_are_owed(workshop, branch):
    for is_active, price, amount in [
        (True, "22150", None),
        (True, "8400", None),
        (True, "46200", "49050"),
        (True, "18750", "18750"),
        # Turned off with an advance, which is allowed (SHOP-10).
        (False, "7200", "7700"),
    ]:
        shop = ShopFactory(workshop=workshop, is_active=is_active)
        bought(shop, price)
        if amount:
            paid(shop, amount)

    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert (listed.to_pay, listed.shops_to_pay) == (30550, 2)
    assert (listed.advance, listed.shops_with_advance) == (3350, 2)


def some_rows(shop, seed):
    """Rows of every kind, the same for one seed: parts priced, free and not priced, on few days so
    many share one, and payments and discounts of any size."""
    chance = random.Random(seed)  # noqa: S311
    for _ in range(chance.randint(5, 14)):
        price = chance.choice([None, "0", "0.05", "99.99", "1250.50", "4200"])
        bought(
            shop,
            price,
            quantity=Decimal(chance.choice(["1", "2", "6.5", "0.01"])),
            ordered_on=ago(chance.randint(0, 4)),
        )
    for _ in range(chance.randint(0, 4)):
        payment = paid(shop, chance.choice(["0.01", "500", "2500.75", "9000"]))
        if chance.random() < 0.5:
            let_off(shop, chance.choice(["0.05", "150"]), id=payment.pk)
    for _ in range(chance.randint(0, 2)):
        let_off(shop, chance.choice(["0.05", "150"]))


SEEDS = pytest.mark.parametrize("seed", range(12))


@SEEDS
def test_shop_42_the_list_and_the_page_show_the_plain_sum_of_the_rows(workshop, branch, shop, seed):
    some_rows(shop, seed)
    some_rows(ShopFactory(workshop=workshop), seed + 100)

    (row,) = [
        row for row in shops_for(workshop, branch, ShopKind.SPARE).turned_on if row.shop == shop
    ]

    money = money_of(workshop, branch, shop)
    assert row.money == money
    parts = ShopPart.objects.filter(shop=shop)
    plain = sum((part.amount for part in parts if part.is_priced), Decimal("0"))
    plain -= sum(record.amount for row in every_payment(shop) for record in row.entry.records)
    assert money.to_pay - money.advance == plain
    assert money.to_pay == 0 or money.advance == 0


def every_payment(shop):
    owner = MembershipFactory(owner=True, workshop=shop.workshop)
    chosen = chosen_days(Period.ALL_TIME)
    rows, page, pages = [], 1, 1
    while page <= pages:
        found = payments_of(
            shop.workshop,
            Branch.objects.for_workshop(shop.workshop).first(),
            owner.user,
            shop,
            chosen,
            page,
        )
        rows += found.rows
        page, pages = page + 1, found.pages
    return rows


# The paid marks.


def marks(workshop, branch, shop):
    """Each part's mark as its page reads it, the oldest part first: its name, its mark, and what is
    left of one paid in part."""
    reach = reach_of(workshop, branch, shop, money_of(workshop, branch, shop).covered)
    parts = ShopPart.objects.filter(shop=shop).order_by("ordered_on", "typed_at", "pk")
    return [(part.name, *reach.mark_of(part)) for part in parts]


def test_shop_63_payments_and_discounts_cover_the_oldest_parts_first(workshop, branch, shop):
    for name, price, quantity, days in [
        ("Air filter", "0", 1, 20),
        ("Coolant", "450", 3, 17),
        ("Thermostat housing", "6300", 1, 13),
        ("Shock absorber", "4200", 2, 11),
        ("Spark plugs", "1450", 4, 7),
        ("Wiper blades", None, 1, 1),
    ]:
        bought(shop, price, name=name, quantity=quantity, ordered_on=ago(days))
    # 1,350 and 6,300, and then 7,375 of the 8,400 of the shock absorbers.
    paid(shop, "14875")
    let_off(shop, "150")

    assert marks(workshop, branch, shop) == [
        ("Air filter", PaidMark.FREE, None),
        ("Coolant", PaidMark.PAID, None),
        ("Thermostat housing", PaidMark.PAID, None),
        ("Shock absorber", PaidMark.PART_PAID, Decimal("1025.00")),
        ("Spark plugs", PaidMark.NOT_PAID, None),
        ("Wiper blades", PaidMark.NOT_PRICED, None),
    ]


def test_shop_63_of_one_day_the_part_typed_first_is_covered_first(workshop, branch, shop):
    now = timezone.now()
    bought(shop, "100", name="Typed second", typed_at=now)
    bought(shop, "100", name="Typed first", typed_at=now - timedelta(minutes=5))
    paid(shop, "100")

    assert marks(workshop, branch, shop) == [
        ("Typed first", PaidMark.PAID, None),
        ("Typed second", PaidMark.NOT_PAID, None),
    ]


def test_shop_63_a_part_the_payments_only_just_reach_is_not_paid_yet(workshop, branch, shop):
    bought(shop, "100", name="Old", ordered_on=ago(2))
    bought(shop, "100", name="New")
    paid(shop, "100")

    assert [mark for _name, mark, _left in marks(workshop, branch, shop)] == ["paid", "not_paid"]


def test_shop_65_an_advance_leaves_every_priced_part_paid(workshop, branch, shop):
    bought(shop, "100", name="Priced", ordered_on=ago(2))
    bought(shop, None, name="Not priced")
    paid(shop, "5000")

    assert marks(workshop, branch, shop) == [
        ("Priced", PaidMark.PAID, None),
        ("Not priced", PaidMark.NOT_PRICED, None),
    ]


def test_shop_63_with_nothing_paid_every_priced_part_is_not_paid(workshop, branch, shop):
    bought(shop, None, name="Not priced", ordered_on=ago(9))
    bought(shop, "0", name="Free", ordered_on=ago(8))
    bought(shop, "100", name="Priced")

    assert [mark for _name, mark, _left in marks(workshop, branch, shop)] == [
        "not_priced",
        "free",
        "not_paid",
    ]


@SEEDS
def test_shop_63_the_marks_agree_with_a_plain_sum_down_the_parts(workshop, branch, shop, seed):
    some_rows(shop, seed)
    # Another shop's and another branch's parts are never counted.
    some_rows(ShopFactory(workshop=workshop), seed)
    bought(shop, "7000", ordered_on=ago(30), branch=BranchFactory(workshop=workshop))

    left_to_give = money_of(workshop, branch, shop).covered
    expected = []
    parts = ShopPart.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    for part in parts.order_by("ordered_on", "typed_at", "pk"):
        if part.shop_price is None:
            expected.append((part.name, "not_priced", None))
        elif part.amount == 0:
            expected.append((part.name, "free", None))
        else:
            given = min(part.amount, left_to_give)
            left_to_give -= given
            if given == part.amount:
                expected.append((part.name, "paid", None))
            elif given:
                expected.append((part.name, "part_paid", part.amount - given))
            else:
                expected.append((part.name, "not_paid", None))

    reach = reach_of(workshop, branch, shop, money_of(workshop, branch, shop).covered)
    ordered = parts.order_by("ordered_on", "typed_at", "pk")
    assert [(part.name, *reach.mark_of(part)) for part in ordered] == expected


# The list of payments and discounts.


def chosen_days(period=SHOP_FIRST_PERIOD, first=None, last=None):
    return chosen_period(
        period,
        timezone.localdate(),
        offered=SHOP_PERIODS,
        first_period=SHOP_FIRST_PERIOD,
        first=first,
        last=last,
    )


def listed(member, branch, shop, chosen=None, page=1):
    return payments_of(
        member.workshop, branch, member.user, shop, chosen or chosen_days(Period.ALL_TIME), page
    )


def test_shop_47_payments_and_discounts_are_one_list_the_newest_day_first(office, branch, shop):
    now = timezone.now()
    old = paid(shop, "10000", paid_on=ago(16))
    # Typed after the next one, for an older day.
    back_dated = paid(shop, "15000", paid_on=ago(9), typed_at=now + timedelta(minutes=1))
    weekly = paid(shop, "22000", paid_on=ago(2), typed_at=now)
    round_off = let_off(shop, "150", given_on=ago(2), typed_at=now - timedelta(minutes=1))

    found = listed(office, branch, shop)

    assert [row.entry.record for row in found.rows] == [weekly, round_off, back_dated, old]
    assert (found.count, found.page, found.pages) == (4, 1, 1)
    assert found.rows[0].entry.record.typed_by == weekly.typed_by


def test_shop_47_a_payment_and_the_discount_saved_with_it_are_one_entry(office, branch, shop):
    now, key = timezone.now(), uuid.uuid7()
    weekly = paid(shop, "22000", id=key, typed_at=now)
    with_it = let_off(shop, "150", id=key, typed_at=now)
    alone = let_off(shop, "50", typed_at=now - timedelta(minutes=5))
    # A discount of another shop never comes into it, not even one with a payment's key.
    lone = paid(shop, "1000")
    let_off(ShopFactory(workshop=shop.workshop), "7", id=lone.pk)

    found = listed(office, branch, shop)

    entries = [(row.entry.payment, row.entry.discount) for row in found.rows]
    assert sorted(entries, key=str) == sorted(
        [(weekly, with_it), (None, alone), (lone, None)], key=str
    )
    assert found.count == 3
    assert payments_count(shop.workshop, branch, shop, chosen_days(Period.ALL_TIME)) == 3
    with_a_payment = next(row.entry for row in found.rows if row.entry.payment == weekly)
    assert (with_a_payment.record, with_a_payment.discount_with_it) == (weekly, with_it)
    by_itself = next(row.entry for row in found.rows if row.entry.discount == alone)
    assert (by_itself.record, by_itself.discount_with_it) == (alone, None)


def test_shop_45_the_period_cuts_them_by_the_day_paid_both_its_days_counted(office, branch, shop):
    for days in (0, 1, 2, 3):
        paid(shop, "100", paid_on=ago(days), note=f"{days} back")
    let_off(shop, "5", given_on=ago(2), note="Let off")
    let_off(shop, "5", given_on=ago(4))
    two_days = chosen_days(Period.CUSTOM, first=ago(2), last=ago(1))

    found = listed(office, branch, shop, two_days)

    # Of one day, the last typed comes first.
    assert [row.entry.record.note for row in found.rows] == ["1 back", "Let off", "2 back"]
    assert found.count == payments_count(shop.workshop, branch, shop, two_days) == 3


def test_shop_47_a_long_list_has_15_to_a_page_as_v1(office, branch, shop):
    for days in range(PAYMENTS_PAGE_SIZE + 2):
        paid(shop, "100", paid_on=ago(days), note=str(days))

    first, second = listed(office, branch, shop), listed(office, branch, shop, page=2)

    assert (PAYMENTS_PAGE_SIZE, len(first.rows), first.has_previous, first.has_next) == (
        15,
        15,
        False,
        True,
    )
    assert [row.entry.record.note for row in second.rows] == ["15", "16"]
    assert (second.page, second.has_previous, second.has_next) == (2, True, False)


def test_shop_47_one_deleted_while_the_list_is_read_is_left_out(office, branch, shop, monkeypatch):
    kept, gone = paid(shop, "100"), paid(shop, "200")

    def read_then_deleted(rows, number, size):
        page = one_page(rows, number, size)
        page.object_list = list(page.object_list)
        ShopPayment.objects.filter(pk=gone.pk).delete()
        return page

    monkeypatch.setattr("apps.suppliers.selectors.one_page", read_then_deleted)

    listed = payments_of(
        office.workshop, branch, office.user, shop, chosen_days(Period.ALL_TIME), 1
    )

    assert [row.entry.record for row in listed.rows] == [kept]


def test_shop_3_only_this_shops_in_this_branch_are_listed(office, branch, shop):
    paid(ShopFactory(workshop=shop.workshop), "1")
    paid(shop, "2", branch=BranchFactory(workshop=shop.workshop))
    ShopPaymentFactory()
    let_off(ShopFactory(workshop=shop.workshop), "3")

    found = listed(office, branch, shop)

    assert (found.count, found.rows) == (0, [])


def test_shop_61_office_sees_why_an_old_one_cannot_be_deleted_and_an_owner_is_never_refused(
    office, branch, shop
):
    hours_ago = timezone.now() - timedelta(hours=30)
    # Dated three days ago, and typed now: the window counts from when it was typed (CHANGE-10).
    paid(shop, "100", paid_on=ago(3), note="Typed now")
    paid(shop, "100", note="Typed yesterday", typed_at=hours_ago)
    let_off(shop, "5", given_on=ago(1), note="Let off", typed_at=hours_ago)
    # Typed now too, by an owner, for a day that Office could not type again (CHANGE-21).
    paid(shop, "100", paid_on=ago(40), note="Of long ago")
    owner = MembershipFactory(owner=True, workshop=shop.workshop)
    late = "Typed 30 hours ago. Office can change money only within 24 hours. Ask an owner."

    told = {row.entry.record.note: row.refusal for row in listed(office, branch, shop).rows}

    assert told == {
        "Typed now": None,
        "Typed yesterday": late,
        "Let off": late,
        "Of long ago": f"Dated {date_format(ago(40))}. Office can type or delete money only up to "
        "3 days back. Ask an owner.",
    }
    assert [row.refusal for row in listed(owner, branch, shop).rows] == [None] * 4


def test_shop_47_a_longer_list_never_means_more_queries(
    office, branch, shop, django_assert_num_queries
):
    for _ in range(2):
        let_off(shop, "5", id=paid(shop, "100").pk)
        let_off(shop, "5")
    # The member's permissions are read before, as a page's check reads them.
    listed(office, branch, shop)

    # The count, the keys, the payments, the discounts, and the workshop's limits.
    with django_assert_num_queries(5):
        listed(office, branch, shop)
    for _ in range(6):
        let_off(shop, "5", id=paid(shop, "100").pk)
        let_off(shop, "5")
    with django_assert_num_queries(5):
        listed(office, branch, shop)


# What one send saved.


def test_shop_54_what_one_send_saved_is_found_by_its_one_key(workshop, branch, shop):
    key = uuid.uuid7()
    assert saved_pay(workshop, branch, key) is None
    payment = paid(shop, "100", id=key)

    found = saved_pay(workshop, branch, key)
    assert (found.payment, found.discount, found.shop_id) == (payment, None, shop.pk)

    discount = let_off(shop, "5", id=key)

    assert saved_pay(workshop, branch, key).discount == discount
    assert saved_pay(workshop, BranchFactory(workshop=workshop), key) is None


def test_shop_40_a_shop_with_no_rows_has_every_figure_at_nothing():
    money = ShopMoney()

    assert (money.paid, money.discount, money.to_pay, money.advance) == (0, 0, 0, 0)
