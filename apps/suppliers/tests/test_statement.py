"""What a shop's statement holds: its days, its lines in their order, and what is to pay after each
(apps/suppliers/selectors.py, docs/rules/shops.md). Each figure is held against a plain sum of the
rows, added up here by hand. How it prints, and its page: test_statement_pages.py."""

import datetime
import random
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.core.periods import Period, chosen_period
from apps.core.text import FILE_NAME_LENGTH
from apps.suppliers import selectors
from apps.suppliers.models import ShopDiscount, ShopKind, ShopPart, ShopPayment
from apps.suppliers.selectors import (
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    ShopMoney,
    money_of,
    shops_for,
    statement_file_name,
    statement_of,
)
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.workshops.models import Branch
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return Branch.objects.for_workshop(workshop).first()


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, name="Bosch Car Service Kochi")


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def india(*moment):
    """A moment by the workshop's own clock."""
    return datetime.datetime(*moment, tzinfo=timezone.get_default_timezone())


def bought(shop, price, on=None, **values):
    """One part, ordered on this day, today unless told."""
    price = None if price is None else Decimal(price)
    values |= {"shop_price": price, "ordered_on": on or ago(0)}
    return ShopPartFactory(workshop=shop.workshop, shop=shop, **values)


def paid(shop, amount, on=None, **values):
    values |= {"amount": Decimal(amount), "paid_on": on or ago(0)}
    return ShopPaymentFactory(workshop=shop.workshop, shop=shop, **values)


def let_off(shop, amount, on=None, **values):
    values |= {"amount": Decimal(amount), "given_on": on or ago(0)}
    return ShopDiscountFactory(workshop=shop.workshop, shop=shop, **values)


def asked(period, first=None, last=None):
    """A period as a shop's page reads it from its address."""
    return chosen_period(
        period,
        timezone.localdate(),
        offered=SHOP_PERIODS,
        first_period=SHOP_FIRST_PERIOD,
        first=first,
        last=last,
    )


def between(first, last):
    return asked(Period.CUSTOM, first, last)


def statement(shop, chosen=None, **more):
    branch = Branch.objects.for_workshop(shop.workshop).first()
    return statement_of(shop.workshop, branch, shop, chosen or asked(Period.ALL_TIME), **more)


def records_of(made):
    return [line.record for line in made.lines]


def balances_of(made):
    """What is to pay after each line, an advance with a minus."""
    return [line.after.balance for line in made.lines]


def a_mix_of(shop, seed, days=40):
    """Parts, payments and discounts in any order, over some days: priced, free and not priced."""
    chance = random.Random(seed)  # noqa: S311 (a test's made-up rows, not a secret)
    for _ in range(30):
        on = ago(chance.randrange(days))
        kind = chance.choice([bought, bought, bought, paid, let_off])
        amount = Decimal(chance.randrange(1, 900000)) / 100
        if kind is bought:
            quantity = Decimal(chance.choice(["1", "2", "6.5"]))
            kind(shop, chance.choice([amount, amount, None, "0"]), on, quantity=quantity)
        else:
            kind(shop, amount, on)


def effect_of(record):
    """What one row does to what is to pay, worked out from its own boxes."""
    if isinstance(record, ShopPart):
        return (record.quantity * (record.shop_price or 0)).quantize(
            Decimal("0.01"), rounding="ROUND_HALF_UP"
        )
    return -record.amount


# What it holds.


def test_shop_72_the_lines_run_from_what_was_to_pay_before_to_what_is_to_pay_at_the_end(shop):
    # The lab's own paper: 23,475 before 1 December, and 22,150 at its end.
    december = datetime.date(2026, 12, 1)
    now = india(2026, 12, 15, 15, 5)

    def on(day):
        return december.replace(day=day)

    bought(shop, "48475", december - timedelta(days=28))
    paid(shop, "25000", december - timedelta(days=11))
    bought(shop, "6300", on(2))
    bought(shop, "4200", on(4), quantity=2)
    paid(shop, "15000", on(6))
    bought(shop, "1450", on(8), quantity=4)
    bought(shop, "850", on(10), quantity=Decimal("6.5"))
    bought(shop, "9800", on(12))
    paid(shop, "22000", on(13))
    let_off(shop, "150", on(13))
    bought(shop, None, on(14))
    bought(shop, None, on(14))

    made = statement(shop, between(on(1), on(15)), now=now)

    assert (made.first, made.last, made.day_before) == (on(1), on(15), datetime.date(2026, 11, 30))
    assert made.before.to_pay == 23475
    assert balances_of(made) == [
        29775,
        38175,
        23175,
        28975,
        34500,
        44300,
        22300,
        22150,
        22150,
        22150,
    ]
    assert made.after.to_pay == 22150
    assert (made.parts, made.purchased, made.paid, made.discount) == (7, 35825, 37000, 150)
    assert made.made_at == now


def test_shop_72_all_time_starts_at_nothing_and_ends_today(shop):
    first = bought(shop, "1000", ago(900))
    last = paid(shop, "400")

    made = statement(shop, asked(Period.ALL_TIME))

    assert made.first is None
    assert made.before == ShopMoney()
    assert made.last == ago(0)
    assert records_of(made) == [first, last]
    assert balances_of(made) == [1000, 600]


def test_shop_72_a_period_that_ends_later_ends_today(shop):
    made = statement(shop, between(ago(5), ago(-20)))

    assert (made.first, made.last) == (ago(5), ago(0))


def test_shop_72_a_period_that_has_not_begun_is_todays(shop):
    earlier = bought(shop, "1000", ago(1))
    todays = bought(shop, "500")

    made = statement(shop, between(ago(-10), ago(-20)))

    assert (made.first, made.last) == (ago(0), ago(0))
    assert made.before.to_pay == earlier.amount
    assert records_of(made) == [todays]


def test_shop_72_a_period_typed_from_the_first_day_there_is_has_no_day_before_it(shop):
    part = bought(shop, "1000", ago(1))

    made = statement(shop, between(datetime.date.min, ago(0)))

    assert made.day_before is None
    assert (made.before, records_of(made)) == (ShopMoney(), [part])


def test_shop_72_a_period_with_nothing_in_it_still_says_what_is_to_pay(shop):
    bought(shop, "1000", ago(30))

    made = statement(shop, between(ago(9), ago(5)))

    assert made.lines == []
    assert (made.before.to_pay, made.after.to_pay) == (1000, 1000)
    assert (made.parts, made.purchased, made.paid, made.discount) == (0, 0, 0, 0)


def test_shop_72_both_the_first_and_the_last_day_count_and_the_days_beside_them_do_not(shop):
    for days in (6, 5, 4, 3, 2):
        bought(shop, "100", ago(days))
        paid(shop, "10", ago(days))
        let_off(shop, "1", ago(days))

    made = statement(shop, between(ago(5), ago(3)))

    assert {record.day for record in records_of(made)} == {ago(5), ago(4), ago(3)}
    assert len(made.lines) == 9
    assert (made.before.balance, made.after.balance) == (89, 4 * 89)


def test_shop_28_a_part_stands_on_the_day_it_was_ordered_whenever_it_came(shop):
    came_later = bought(shop, "700", ago(6), received_on=ago(1))
    bought(shop, "300", ago(8), received_on=ago(5))

    made = statement(shop, between(ago(7), ago(4)))

    assert records_of(made) == [came_later]
    assert made.before.to_pay == 300


# The order of one day.


def test_shop_83_of_one_day_the_parts_come_first_then_the_payments_then_the_discounts(shop):
    now = timezone.now()

    def typed(hours):
        return {"typed_at": now - timedelta(hours=hours)}

    # Typed the other way round: what was paid for the part that morning, then the part.
    discount = let_off(shop, "50", ago(2), **typed(9))
    second_payment = paid(shop, "450", ago(2), **typed(7))
    first_payment = paid(shop, "500", ago(2), **typed(8))
    second_part = bought(shop, "400", ago(2), **typed(5))
    first_part = bought(shop, "600", ago(2), **typed(6))
    next_day = bought(shop, "90", ago(1), **typed(10))

    made = statement(shop)

    assert records_of(made) == [
        first_part,
        second_part,
        first_payment,
        second_payment,
        discount,
        next_day,
    ]
    # So no line shows an advance that never was one.
    assert balances_of(made) == [600, 1000, 500, 50, 0, 90]


# One number, wherever it shows.


@pytest.mark.parametrize("seed", range(4))
def test_shop_72_each_line_is_the_plain_sum_of_the_rows_so_far(shop, seed):
    a_mix_of(shop, seed)

    made = statement(shop, between(ago(25), ago(0)))

    every = [*ShopPart.objects.all(), *ShopPayment.objects.all(), *ShopDiscount.objects.all()]
    so_far = sum(effect_of(record) for record in every if record.day < ago(25))
    assert made.before.balance == so_far
    for line in made.lines:
        so_far += effect_of(line.record)
        assert line.after.balance == so_far
    assert len(made.lines) == sum(record.day >= ago(25) for record in every)


@pytest.mark.parametrize("seed", range(4))
def test_shop_42_its_last_line_is_the_figure_of_the_shops_page_and_of_the_list(
    workshop, branch, shop, seed
):
    a_mix_of(shop, seed)

    page = money_of(workshop, branch, shop)
    listed = shops_for(workshop, branch, ShopKind.SPARE).turned_on[0].money

    # Every figure, not only what is to pay, whatever the period's first day.
    for chosen in (asked(Period.ALL_TIME), asked(Period.THIS_YEAR), between(ago(9), ago(0))):
        assert statement(shop, chosen).after == page == listed


@pytest.mark.parametrize("seed", range(4))
def test_shop_73_two_periods_back_to_back_join_with_no_gap(shop, seed):
    a_mix_of(shop, seed)
    whole = statement(shop, between(ago(30), ago(0)))

    for split in (29, 17, 8, 1):
        first = statement(shop, between(ago(30), ago(split)))
        second = statement(shop, between(ago(split - 1), ago(0)))

        assert first.after == second.before
        assert second.day_before == first.last
        assert records_of(first) + records_of(second) == records_of(whole)
        for figure in ("parts", "purchased", "paid", "discount"):
            together = getattr(first, figure) + getattr(second, figure)
            assert together == getattr(whole, figure), figure


def test_shop_84_it_knows_how_many_earlier_parts_are_not_priced(shop):
    bought(shop, None, ago(20))
    bought(shop, None, ago(15))
    bought(shop, "0", ago(15))
    bought(shop, None, ago(3))

    made = statement(shop, between(ago(10), ago(0)))

    assert (made.before.not_priced, made.after.not_priced) == (2, 3)


def test_shop_3_it_holds_only_this_shops_rows_of_this_branch(workshop, shop):
    own = bought(shop, "1000")
    elsewhere = BranchFactory(workshop=workshop)
    another = ShopFactory(workshop=workshop)
    for record in (bought, paid, let_off):
        record(another, "77")
        record(shop, "99", branch=elsewhere)
        record(shop, "99", ago(400), branch=elsewhere)

    made = statement(shop, asked(Period.THIS_YEAR))

    assert records_of(made) == [own]
    assert made.before == ShopMoney()


# How long it may be, and what it costs.


def test_shop_88_one_line_too_many_is_no_statement(shop, monkeypatch):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 3)
    # What stood before the period is one line, however many rows it came from.
    for _ in range(5):
        bought(shop, "10", ago(30))
    bought(shop, "100", ago(3))
    paid(shop, "40", ago(2))
    let_off(shop, "10", ago(1))
    week = between(ago(7), ago(0))

    assert len(statement(shop, week).lines) == 3

    paid(shop, "5")

    assert statement(shop, week) is None
    assert statement(shop, between(ago(7), ago(1))) is not None


def test_shop_88_a_long_period_is_never_read_whole(shop, monkeypatch):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 3)
    for _ in range(9):
        bought(shop, "10")

    with CaptureQueriesContext(connection) as queries:
        assert statement(shop) is None

    # One for each kind of record: the parts, the purchases, the payments and the discounts.
    read = [query["sql"] for query in queries.captured_queries[-4:]]
    assert "suppliers_shoppart" in read[0]
    assert all("LIMIT 4" in sql for sql in read)


@pytest.mark.parametrize(("period", "made"), [(Period.THIS_MONTH, 9), (Period.ALL_TIME, 5)])
def test_shop_72_a_longer_statement_makes_no_more_queries(workshop, branch, shop, period, made):
    """Four for what stood before the period, four for its records, and one that looks for the shop
    on the other list (STOCK-61)."""
    for count in (1, 9):
        for _ in range(count):
            bought(shop, "10")
            paid(shop, "5")
        with CaptureQueriesContext(connection) as queries:
            statement_of(workshop, branch, shop, asked(period))
        assert len(queries) == made


# The name of its file.


def named(shop, chosen, now=None):
    return statement_file_name(statement(shop, chosen, now=now))


def test_shop_74_its_file_is_named_after_the_shop_and_its_days(shop):
    now = india(2026, 12, 17, 9, 0)
    first, last = datetime.date(2026, 12, 1), datetime.date(2026, 12, 15)

    assert named(shop, between(first, last), now) == (
        "Bosch Car Service Kochi Statement 1-Dec-2026 to 15-Dec-2026"
    )
    assert named(shop, between(last, last), now) == "Bosch Car Service Kochi Statement 15-Dec-2026"
    # A period that ends later is named by the day it really ends on.
    assert named(shop, between(first, datetime.date(2026, 12, 31)), now) == (
        "Bosch Car Service Kochi Statement 1-Dec-2026 to 17-Dec-2026"
    )
    assert named(shop, asked(Period.ALL_TIME), now) == (
        "Bosch Car Service Kochi Statement up to 17-Dec-2026"
    )


@pytest.mark.parametrize(
    ("shop_name", "start"),
    [
        ("A/C & Turbo (Kochi)", "AC Turbo Kochi Statement 1-"),
        # A name with no letter a file's name may hold leaves the word and the days.
        ("കൊച്ചി", "Statement 1-"),
    ],
)
def test_shop_74_the_name_takes_only_the_letters_a_bills_does(workshop, shop_name, start):
    shop = ShopFactory(workshop=workshop, name=shop_name)

    assert named(shop, asked(Period.THIS_YEAR)).startswith(start)


def test_shop_74_a_long_shop_name_is_cut_never_the_days(workshop):
    shop = ShopFactory(workshop=workshop, name="Spares " * 21)
    first, last = datetime.date(2026, 11, 30), datetime.date(2026, 12, 15)

    name = named(shop, between(first, last))

    assert len(name) <= FILE_NAME_LENGTH
    assert name.startswith("Spares Spares")
    assert name.endswith(" Statement 30-Nov-2026 to 15-Dec-2026")
