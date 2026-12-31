"""What stands under a bill's products, and what its total then says
(apps/suppliers/purchase_foot.py, docs/rules/stock.md, STOCK-24, STOCK-59 and STOCK-65). How a bill
adds up is plain sums, tested in test_purchase_money.py."""

from dataclasses import replace
from decimal import Decimal

import pytest

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers.purchase_check import read_bill, typed_as
from apps.suppliers.purchase_foot import LAST_BILLS, HadGst, Says, foot_of, gst_before
from apps.suppliers.purchase_money import BillFigures
from apps.suppliers.selectors import ShopMoney
from apps.suppliers.tests.factories import PurchaseFactory, ShopFactory
from apps.suppliers.tests.purchases import a_bill, a_line, ago, branch_of, save, saved_lines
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


def place_of(shop):
    return shop.workshop, branch_of(shop.workshop), shop


def older(shop, days, *, gst="1800", total="11800", **more):
    """A bill of this shop from so many days ago."""
    figures = {"gst": D(gst), "total": D(total)} | more
    return PurchaseFactory(workshop=shop.workshop, shop=shop, bill_date=ago(days), **figures)


def foot(shop, oil, total, *, before=None, purchase=None, **under):
    """What stands under 10 litres for 10,000, with this total."""
    bill = a_bill(a_line(oil), total=total or 0, **under)
    if total is None:
        bill = replace(bill, total=None)
    return replace(foot_of(*place_of(shop), bill, purchase), before=before)


# Where GST was before (STOCK-59).


def test_stock_59_one_of_the_shops_last_5_bills_says_whether_gst_is_likely(shop):
    """One slip saved with no GST does not take the mark away, and a shop that truly stops adding it
    loses the mark after 5 bills."""
    place = place_of(shop)
    assert gst_before(*place) == HadGst.NO_BILL
    older(shop, 90)
    assert gst_before(*place) == HadGst.LAST_BILL

    for days in range(4):
        older(shop, 80 - days, gst="0", total="10000")
        assert gst_before(*place) == HadGst.EARLIER_BILL
    older(shop, 9, gst="0", total="10000")

    assert gst_before(*place) == HadGst.NEVER


def test_stock_59_the_last_bill_is_the_newest_by_its_date(shop):
    place = place_of(shop)
    first = older(shop, 9)
    # Typed later, for an earlier day: the first is still the last one.
    older(shop, 20, gst="0", total="300")
    assert gst_before(*place) == HadGst.LAST_BILL
    # Of one day, the one typed last.
    older(shop, 9, gst="0", total="300")
    assert gst_before(*place) == HadGst.EARLIER_BILL
    # On a change its own GST from before counts first, and it is none of the others.
    assert gst_before(*place, first) == HadGst.THIS_BILL
    first.gst = D("0")
    assert gst_before(*place, first) == HadGst.NEVER


def test_stock_59_free_goods_alone_say_nothing_and_a_bill_a_credit_paid_whole_does(shop):
    place = place_of(shop)
    older(shop, 2, gst="0", total="0")
    assert gst_before(*place) == HadGst.NO_BILL
    older(shop, 9, gst="0", total="10000")
    assert gst_before(*place) == HadGst.NEVER

    older(shop, 1, gst="1800", total="0", discount=D("11800"))
    assert gst_before(*place) == HadGst.LAST_BILL
    older(shop, 0, gst="0", total="0", discount=D("9000"))
    assert gst_before(*place) == HadGst.EARLIER_BILL


def test_stock_59_only_this_shops_bills_in_this_branch_are_looked_at(shop):
    there = BranchFactory(workshop=shop.workshop)
    PurchaseFactory(workshop=shop.workshop, shop=shop, branch=there, bill_date=ago(1))
    older(ShopFactory(workshop=shop.workshop, stock=True), 1)

    assert gst_before(*place_of(shop)) == HadGst.NO_BILL


def test_stock_59_a_gst_at_a_shop_that_had_none_leaves_the_boxes_open(shop, oil):
    """A transport of 500 on 10,000 reads as a GST of 5%, and there it is typed in its own box."""
    assert not foot(shop, oil, "11800").needs_its_boxes
    older(shop, 9, gst="0", total="10000")

    found = foot(shop, oil, "10500")
    assert (found.says, found.reading.gst, found.needs_its_boxes) == (Says.MATCHES, 500, True)
    assert not foot(shop, oil, "10000").needs_its_boxes
    typed = foot(shop, oil, "10500", charge="500")
    assert (typed.says, typed.reading.gst) == (Says.MATCHES, 0)

    # Once one of its bills had a GST, another one is no news.
    older(shop, 5)
    assert not foot(shop, oil, "10500").needs_its_boxes


# What the page says of the total (STOCK-24, STOCK-59).


def test_stock_24_a_usual_bill_adds_up_and_nothing_is_open(shop, oil):
    for total, gst, rate in (("11800", "1800", 18), ("10500", "500", 5)):
        found = foot(shop, oil, total)

        assert (found.says, found.rate, found.is_open) == (Says.MATCHES, rate, False)
        assert found.figures == BillFigures(D(total), D(gst))


def test_stock_24_with_no_total_yet_it_says_nothing_and_keeps_nothing(shop, oil):
    found = foot(shop, oil, None)

    assert (found.says, found.is_calm, found.is_open, found.figures) == (None, True, False, None)
    # The box of the GST holds the usual one meanwhile, as the price for one counts with it.
    assert found.own.gst == 1800


@pytest.mark.parametrize(
    ("total", "under", "says", "amount", "alone"),
    [
        pytest.param("10620", {}, Says.LESS, 1180, 11800, id="less"),
        pytest.param("12095", {}, Says.MORE, 295, 11800, id="more"),
        # What is typed counts, with its GST where it has one: 10,250 and 18% of it.
        pytest.param("12300", {"charge": "250"}, Says.MORE, 205, 12095, id="more than a charge"),
        # Of the ways to take a discount off, the one that comes nearest: here before the GST.
        pytest.param("10100", {"discount": "1180"}, Says.LESS, 308, 10408, id="less than its rest"),
        pytest.param(
            "10600", {"charge": "250", "discount": "1000"}, Says.LESS, 270, 10870, id="with both"
        ),
    ],
)
def test_stock_24_it_says_both_figures_and_never_asks_why(
    shop, oil, total, under, says, amount, alone
):
    older(shop, 9)

    found = foot(shop, oil, total, **under)

    assert (found.says, found.amount, found.alone) == (says, amount, alone)
    assert found.is_open and found.figures is None


@pytest.mark.parametrize(
    ("total", "under", "figures"),
    [
        pytest.param(
            "10915",
            {"charge": "250", "discount": "1000"},
            BillFigures(D("10915"), D("1665"), D("250"), D("1000")),
            id="both",
        ),
        pytest.param(
            "12800", {"gst": "2800"}, BillFigures(D("12800"), D("2800")), id="a GST typed by hand"
        ),
    ],
)
def test_stock_24_what_the_bill_prints_explains_its_total(shop, oil, total, under, figures):
    older(shop, 9)

    found = foot(shop, oil, total, **under)

    assert found.is_calm and not found.is_open
    assert found.figures == figures
    assert found.figures.bill_total == D(total)


@pytest.mark.parametrize(
    ("total", "under", "says"),
    [
        # A scheme that is in the amounts already, typed though the bill adds up without it.
        pytest.param("11800", {"discount": "271"}, Says.WITHOUT_DISCOUNT, id="a discount"),
        pytest.param("11800", {"charge": "250"}, Says.WITHOUT_CHARGE, id="a charge"),
        pytest.param(
            "11800", {"charge": "250", "discount": "271"}, Says.WITHOUT_BOTH, id="both of them"
        ),
        # The other box is needed: 250 of transport, with its GST.
        pytest.param(
            "12095", {"charge": "250", "discount": "271"}, Says.WITHOUT_DISCOUNT, id="one of two"
        ),
        pytest.param(
            "12800", {"gst": "2800", "discount": "271"}, Says.WITHOUT_DISCOUNT, id="with a GST"
        ),
    ],
)
def test_stock_24_a_figure_that_is_in_the_amounts_already_is_named(shop, oil, total, under, says):
    found = foot(shop, oil, total, **under)

    assert (found.says, found.is_in_the_amounts, found.is_open) == (says, True, True)


def test_stock_24_a_tick_on_parts_for_a_car_counts_for_its_own_amount(shop, oil):
    older(shop, 9)

    assert foot(shop, oil, "14160", car_parts="2360").has_car_parts
    for total, is_open in (("14161", True), ("9000", True), ("11800", False), ("10000", False)):
        found = foot(shop, oil, total, car_parts="2360")
        assert (found.has_car_parts, found.is_open) == (False, is_open)


# The GST in its box (STOCK-59).


def test_stock_59_a_typed_gst_counts_as_it_is_whatever_else_is_typed_then(shop, oil):
    """It is the paper's, so it stays when an amount or the total is put right."""
    older(shop, 9)

    fits = foot(shop, oil, "12800", gst="2800")
    assert (fits.says, fits.is_gst_typed, fits.reading.gst) == (Says.MATCHES, True, 2800)
    # 18% makes this one, and the person typed another GST: theirs counts, and the page says so.
    other = foot(shop, oil, "11800", gst="2800")
    assert (other.says, other.amount, other.alone) == (Says.LESS, 1000, 12800)
    # What the page would work out stays known, for the words beside the box.
    assert (other.own.gst, other.rate) == (1800, 18)


def test_stock_59_the_very_gst_that_the_page_works_out_is_the_pages_own(shop, oil):
    found = foot(shop, oil, "11800", gst="1800")

    assert (found.is_gst_typed, found.reading.rate) == (False, 18)


def test_stock_59_an_emptied_box_says_that_the_bill_adds_none(shop, oil):
    older(shop, 9)

    found = foot(shop, oil, "10500", gst="0", charge="500")
    assert (found.says, found.figures) == (
        Says.MATCHES,
        BillFigures(D("10500"), other_charge=D("500")),
    )
    # They said it themselves, so no mark asks about it.
    assert foot(shop, oil, "10000", gst="0").says == Says.MATCHES
    assert foot(shop, oil, "12360", gst="0", car_parts="2360").says == Says.MATCHES


def test_stock_59_no_gst_where_one_is_likely_is_marked_and_stops_nothing(shop, oil):
    first = foot(shop, oil, "10000")
    assert (first.says, first.had_gst, first.is_open) == (Says.NO_GST, HadGst.NO_BILL, False)
    assert first.figures == BillFigures(D("10000"))

    older(shop, 9)
    assert foot(shop, oil, "10000").had_gst == HadGst.LAST_BILL
    older(shop, 5, gst="0", total="10000")
    assert foot(shop, oil, "10000").had_gst == HadGst.EARLIER_BILL
    for days in range(LAST_BILLS):
        older(shop, days, gst="0", total="10000")
    assert foot(shop, oil, "10000").says == Says.MATCHES


def test_stock_59_free_goods_alone_miss_no_gst(shop, oil):
    bill = a_bill(a_line(oil, "4", "0"), total="0")

    found = foot_of(*place_of(shop), bill)

    assert (found.says, found.figures) == (Says.MATCHES, BillFigures(D("0")))


# Money that is in the shop's account already (STOCK-65).


def account(balance):
    """What was to pay before this bill, or with a minus the advance that the shop held."""
    balance = D(balance)
    return ShopMoney(purchased=max(balance, D("0")), paid=max(-balance, D("0")))


@pytest.mark.parametrize(
    ("total", "under", "alone", "charge"),
    [
        pytest.param("15800", {}, 11800, 0, id="left over"),
        pytest.param("15800", {"charge": "4000"}, 11800, 0, id="in its box too"),
        # The rest of the bill is right, whatever it has and however it adds up.
        pytest.param("16095", {"charge": "250"}, 12095, 250, id="beside a transport"),
        pytest.param("16050", {"charge": "250"}, 12050, 250, id="beside one with no GST on it"),
        pytest.param("14620", {"discount": "1000"}, 10620, 0, id="beside a discount"),
        pytest.param("14500", {}, 10500, 0, id="on a bill at 5%"),
        pytest.param("16800", {"gst": "2800"}, 12800, 0, id="with a GST typed by hand"),
    ],
)
def test_stock_65_the_old_balance_typed_into_a_bill_is_named(
    shop, oil, total, under, alone, charge
):
    older(shop, 9)

    found = foot(shop, oil, total, before=account("4000"), **under)

    assert (found.says, found.is_calm) == (Says.OLD_BALANCE, False)
    said = found.from_the_account
    assert (said.amount, said.alone, said.reading.charge) == (4000, alone, charge)
    # In its box it stops no save, because a true charge may be the same sum.
    assert found.is_open == (under.get("charge") != "4000")


def test_stock_65_an_old_balance_that_was_read_as_a_new_gst_is_named(shop, oil):
    """500 is 5% of the 10,000. A green line would owe it twice, where no bill had a GST before."""
    older(shop, 9, gst="0", total="10000")

    # Some paise away from 5%, the total is still read as one with a GST.
    for total, balance in (("10500", "500"), ("10500.40", "500.40")):
        found = foot(shop, oil, total, before=account(balance))
        assert (found.says, found.is_open) == (Says.OLD_BALANCE, False)
        assert (found.from_the_account.alone, found.from_the_account.reading.gst) == (10000, 0)
        # It is the total that is typed again, so the boxes stay shut.
        assert not found.needs_its_boxes
    # Typed as the bill's GST by a person, it is one.
    assert foot(shop, oil, "10500", before=account("500"), gst="500").says == Says.MATCHES
    # Another sum to pay names nothing, and the boxes stand open for a transport of 500.
    other = foot(shop, oil, "10500", before=account("700"))
    assert (other.says, other.needs_its_boxes) == (Says.MATCHES, True)
    # At a shop whose bills have a GST it is one.
    older(shop, 5)
    assert foot(shop, oil, "10500", before=account("500")).says == Says.MATCHES


def test_stock_65_an_old_balance_that_was_kept_as_a_gst_is_named_on_its_change(member, shop, oil):
    """The shop's other bills say that the GST is new, and never this one."""
    older(shop, 9, gst="0", total="10000")
    purchase = save(member, shop, a_bill(a_line(oil), total="10500"))
    assert purchase.gst == 500

    typed = typed_as(purchase, saved_lines(purchase))
    found = replace(foot_of(*place_of(shop), typed, purchase), before=account("500"))

    assert (found.says, found.had_gst) == (Says.OLD_BALANCE, HadGst.THIS_BILL)


@pytest.mark.parametrize(
    ("total", "under", "balance", "says"),
    [
        # Goods of 11,800, 2,360 for a car and the old balance, with the paper's GST typed.
        pytest.param(
            "18160", {"charge": "4000", "gst": "1800"}, "4000", Says.OLD_BALANCE, id="old"
        ),
        pytest.param("10160", {"discount": "4000"}, "-4000", Says.ADVANCE, id="an advance"),
    ],
)
def test_stock_65_money_of_the_account_is_named_beside_a_tick_too(
    shop, oil, total, under, balance, says
):
    """The tick takes whatever is left, so no total can say it, and a green line would call it
    right."""
    older(shop, 9)

    found = foot(shop, oil, total, before=account(balance), car_parts="2360", **under)

    assert (found.says, found.is_open) == (says, False)
    assert (found.from_the_account.amount, found.from_the_account.alone) == (4000, 14160)


def test_stock_65_the_old_balance_in_its_box_beside_the_right_total_is_named_too(shop, oil):
    older(shop, 9)

    found = foot(shop, oil, "11800", before=account("4000"), charge="4000")

    assert (found.says, found.is_from_the_account) == (Says.WITHOUT_CHARGE, True)
    # Any other charge that the total does not need may belong in the total.
    other = foot(shop, oil, "11800", before=account("4000"), charge="295")
    assert (other.says, other.is_from_the_account) == (Says.WITHOUT_CHARGE, False)


def test_stock_65_a_true_charge_of_the_same_sum_is_no_old_balance(shop, oil):
    """Without it the bill would not add up."""
    older(shop, 9)

    found = foot(shop, oil, "12095", before=account("250"), charge="250")

    assert (found.says, found.from_the_account) == (Says.MATCHES, None)


@pytest.mark.parametrize("under", [{}, {"discount": "4000"}], ids=["left over", "in its box too"])
def test_stock_65_an_advance_that_the_bill_takes_off_is_named(shop, oil, under):
    older(shop, 9)

    found = foot(shop, oil, "7800", before=account("-4000"), **under)

    assert found.says == Says.ADVANCE
    assert (found.from_the_account.amount, found.from_the_account.alone) == (4000, 11800)
    assert found.is_open == (not under)
    right = foot(shop, oil, "11800", before=account("-4000"), discount="4000")
    assert (right.says, right.is_from_the_account) == (Says.WITHOUT_DISCOUNT, True)


def test_stock_65_at_a_shops_first_bill_the_advance_says_that_there_is_a_gst(shop, oil):
    """Its total is below its amounts, so by itself it says that the bill has none."""
    found = foot(shop, oil, "7800", before=account("-4000"))

    assert found.says == Says.ADVANCE
    assert (found.from_the_account.alone, found.from_the_account.reading.gst) == (11800, 1800)


@pytest.mark.parametrize("under", [{}, {"discount": "11800"}], ids=["left over", "in its box"])
def test_stock_65_an_advance_that_pays_the_bill_whole_is_named_with_no_total(shop, oil, under):
    """A total of 0 says nothing of what the bill was, and the rest of the advance stays."""
    older(shop, 9)

    found = foot(shop, oil, "0", before=account("-20000"), **under)

    said = found.from_the_account
    assert (found.says, said.amount, said.alone) == (Says.ADVANCE, 11800, None)
    # A credit note that the bill has too is none of it: the advance took the rest.
    beside = foot(shop, oil, "0", before=account("-20000"), discount="1180").from_the_account
    assert (beside.says, beside.amount, beside.reading.discount) == (Says.ADVANCE, 10408, 1180)
    # With no advance there, it is a credit that pays the bill whole.
    assert foot(shop, oil, "0", before=account("0"), discount="11800").says == Says.MATCHES


def test_stock_65_any_other_figure_is_only_said(shop, oil):
    older(shop, 9)

    for total, under in (("15801", {}), ("16150", {"charge": "3500"}), ("7800", {})):
        found = foot(shop, oil, total, before=account("4000"), **under)
        assert found.says in (Says.MORE, Says.LESS)
    # A slip in an amount beside it: the total less the old balance is no bill, so none is said.
    slip = foot(shop, oil, "11824", before=account("15000"), charge="15000")
    assert (slip.says, slip.from_the_account) == (Says.LESS, None)
    # With nothing to pay before it, a bill that adds up names nothing.
    assert foot(shop, oil, "11800", before=account("0")).says == Says.MATCHES


def test_stock_65_the_old_balance_is_none_of_a_cars_parts(shop, oil):
    """Ticked as parts for a car it would be typed once more, in Spare shops."""
    older(shop, 9)

    found = foot(shop, oil, "15800", before=account("4000"), car_parts="4000")

    assert found.says == Says.OLD_BALANCE


# A saved purchase, and the prices beside its rows.


@pytest.mark.parametrize(
    ("total", "under", "typed_gst"),
    [
        pytest.param("11800", {}, None, id="a usual one"),
        pytest.param("10000", {}, None, id="with no GST"),
        pytest.param("10620", {"discount": "1180"}, None, id="with a credit"),
        pytest.param("12800", {"gst": "2800"}, 2800, id="with a GST typed by hand"),
        pytest.param("14160", {"car_parts": "2360"}, None, id="with parts for a car"),
        # The paper has no GST, where the total alone would say 18%.
        pytest.param("11800", {"car_parts": "1800", "gst": "0"}, 0, id="and none of its own GST"),
    ],
)
def test_stock_28_a_saved_purchase_reads_as_the_figures_it_keeps(
    member, shop, oil, total, under, typed_gst
):
    """Whatever the shop's other bills had by then, so an old one never changes by being opened."""
    older(shop, 9)
    purchase = save(member, shop, a_bill(a_line(oil), total=total, **under))
    for days in range(LAST_BILLS):
        older(shop, days, gst="0", total="10000")

    typed = typed_as(purchase, saved_lines(purchase))

    assert foot_of(*place_of(shop), typed, purchase).figures == purchase.figures
    # Only a GST that the page would not work out itself is one that a person typed.
    assert typed.gst == typed_gst


def test_stock_23_the_price_for_one_follows_what_the_boxes_under_the_total_hold(shop, oil):
    """10 litres for 10,000: 1,180 each, with 1,180 taken off 1,062, and with transport more."""
    place, line = place_of(shop), a_line(oil)

    def price(total, **under):
        bill = replace(a_bill(line, **under), total=total and D(total))
        return read_bill(*place, bill, [line]).prices

    assert price("11800") == [1180]
    assert price("10620", discount="1180") == [1062]
    assert price("12095", charge="250") == [D("1209.50")]
    # While something is left, and with no total, it counts with what is typed.
    assert price("12300", charge="250") == price(None, charge="250") == [D("1209.50")]
    # Parts for a car are no part of what these goods cost.
    assert price("14160", car_parts="2360") == [1180]


def test_stock_23_goods_of_a_bill_that_a_credit_paid_whole_are_no_price(shop, oil):
    line = a_line(oil)
    bill = a_bill(line, total="0", discount="11800")

    reading = read_bill(*place_of(shop), bill, [line])

    assert (reading.prices, reading.is_free) == ([0], True)
    assert not read_bill(*place_of(shop), a_bill(line, total="11800"), [line]).is_free
