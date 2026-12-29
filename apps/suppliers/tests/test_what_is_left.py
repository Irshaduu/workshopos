"""What is left to pay to a shop after a payment, and a like payment that is saved already
(docs/rules/shops.md, SHOP-89 and SHOP-90): the sum, the line under Record a payment as its boxes
are typed, and what Pay's question says of them. Who may open the line's address:
tests/test_permissions.py. The line in a real browser: tests/e2e/test_spare_shops.py."""

import random
import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.money import PaymentMethod
from apps.suppliers.models import Shop, ShopKind
from apps.suppliers.selectors import (
    OtherAccount,
    ShopMoney,
    WhatIsLeft,
    like_payment,
    money_of,
)
from apps.suppliers.services import TypedPay, check_pay, pay_shop
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import ago, branch_of, content, part_of, words_of
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

NAME = "Malabar Lubes"


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE, user__first_name="Anil KP")


@pytest.fixture
def owner(member):
    return MembershipFactory(owner=True, workshop=member.workshop, user__first_name="Ravi")


@pytest.fixture
def workshop(member):
    return member.workshop


@pytest.fixture
def office(client, member):
    client.force_login(member.user)
    return client


@pytest.fixture
def spare(workshop):
    return ShopFactory(workshop=workshop, name=NAME)


@pytest.fixture
def stock(workshop):
    return ShopFactory(workshop=workshop, name=NAME, stock=True)


def owed(shop, amount):
    """Makes this much to pay to a shop, or with a minus an advance."""
    amount, common = Decimal(amount), {"workshop": shop.workshop, "shop": shop}
    if amount < 0:
        ShopPaymentFactory(amount=-amount, **common)
    elif shop.kind == ShopKind.STOCK:
        PurchaseFactory(total=amount, gst=Decimal("0"), **common)
    else:
        ShopPartFactory(shop_price=amount, **common)
    return shop


def not_priced(shop, count=1):
    ShopPartFactory.create_batch(count, workshop=shop.workshop, shop=shop, shop_price=None)


def paid(shop, amount, **more):
    more = {"workshop": shop.workshop, "shop": shop, **more}
    return ShopPaymentFactory(amount=Decimal(amount), **more)


def an_account(balance, *, not_priced=0):
    """A shop's figures with this much to pay, or with a minus an advance."""
    balance = Decimal(balance)
    return ShopMoney(
        purchased=max(balance, Decimal("0")),
        paid=max(-balance, Decimal("0")),
        not_priced=not_priced,
    )


def left(now, amount=None, discount=None, there=None):
    """What is left at a stock shop with `now` to pay, whose account in Spare shops is `there`."""
    now = now if isinstance(now, ShopMoney) else an_account(now)
    if there is not None:
        there = there if isinstance(there, ShopMoney) else an_account(there)
        there = OtherAccount(Shop(kind=ShopKind.SPARE), there, now + there)
    return WhatIsLeft(
        now,
        there,
        None if amount is None else Decimal(amount),
        None if discount is None else Decimal(discount),
    )


# The sum.


@pytest.mark.parametrize(
    ("to_pay", "amount", "discount", "after"),
    [
        ("45000", "10000", None, "35000"),
        ("47000", "25000", "500", "21500"),
        ("25200", "25000", "200", "0"),
        ("25200", None, "200", "25000"),
        ("0.30", "0.10", "0.05", "0.15"),
        # Above what is to pay, and an advance already: never a minus on a page, only here.
        ("45000", "47000", None, "-2000"),
        ("-2850", "1000", None, "-3850"),
        ("45000", None, None, "45000"),
    ],
)
def test_shop_89_what_is_left_is_what_is_to_pay_less_the_payment_and_its_discount(
    to_pay, amount, discount, after
):
    assert left(to_pay, amount, discount).after.balance == Decimal(after)


@pytest.mark.parametrize(
    ("amount", "discount", "words"),
    [
        ("25000", "200", None),
        ("25300", None, None),
        (
            "25000",
            "200.01",
            "The amount and the discount come to 25,200.01, more than the 25,200 to pay. Lower one "
            "of them. If both are right, save the discount first, then the amount.",
        ),
        (None, "25201", "This discount is more than the 25,200 to pay."),
    ],
)
def test_shop_57_and_89_a_discount_that_would_be_refused_says_why(amount, discount, words):
    assert left("25200", amount, discount).problem == words


@pytest.mark.parametrize("now", ["0", "-500"])
def test_shop_57_with_nothing_to_pay_every_discount_is_refused(now):
    assert left(now, None, "1").problem == (
        "Nothing is to pay to this shop, so there is no discount to save."
    )


@pytest.mark.parametrize(
    ("now", "amount", "there", "together", "belongs_there"),
    [
        # What is left on both, as the collector's book has it.
        ("35000", "10000", "5000", "30000", "0"),
        # Nothing left here: what is to pay there is still in the book.
        ("20000", "20000", "5000", "5000", "0"),
        # An advance there takes off what is left here.
        ("35000", "10000", "-2600", "22400", "0"),
        ("2000", "1000", "-5000", "-4000", "0"),
        # Above this list's part: the rest belongs there, so the two are not added up.
        ("20000", "25000", "5000", None, "5000"),
        # Only the part that goes above it does, and never more than is to pay there.
        ("20000", "22000", "5000", None, "2000"),
        ("0", "2000", "30000", None, "2000"),
        ("20000", "30000", "5000", None, "5000"),
        ("0", "3000", "5000", None, "3000"),
        # An advance held before is no part of this payment.
        ("-1000", "3000", "5000", None, "3000"),
        # Above it, and nothing is to pay there either.
        ("20000", "25000", "-300", "-5300", "0"),
        # Nothing at the other account says nothing of it.
        ("20000", "10000", "0", None, "0"),
        ("20000", "10000", None, None, "0"),
    ],
)
def test_shop_89_at_a_shop_on_both_lists_the_two_are_said_together(
    now, amount, there, together, belongs_there
):
    found = left(now, amount, there=there)

    on_both = None if found.on_both is None else found.on_both.balance
    assert on_both == (None if together is None else Decimal(together))
    assert found.belongs_there == Decimal(belongs_there)
    # The last figure said is the one to read to the shop's collector.
    assert found.to_read_out == (found.after if together is None else found.on_both)


@pytest.mark.parametrize(
    ("now", "amount", "discount", "words"),
    [
        # One payment for both accounts, 25,000 with 150 let off: neither figure is wrong.
        (
            "20150",
            "25000",
            "150",
            "The amount and the discount come to 25,150, more than the 20,150 to pay. 5,000 is to "
            "pay in Spare shops. Type that part there.",
        ),
        (
            "20150",
            "22000",
            "150",
            "The amount and the discount come to 22,150, more than the 20,150 to pay. 5,000 is to "
            "pay in Spare shops. Type 2,000 of it there.",
        ),
        # Typed on the wrong list: "Type 5,000 of it there" would make 100 more paid than given.
        (
            "0",
            "4900",
            "100",
            "Nothing is to pay to this shop, so there is no discount to save. 5,000 is to pay in "
            "Spare shops. Type this payment there, with its discount.",
        ),
        (
            "0",
            None,
            "100",
            "Nothing is to pay to this shop, so there is no discount to save. 5,000 is to pay in "
            "Spare shops. Type this discount there.",
        ),
        # Never more than was paid, also when the discount alone is more than what is to pay here.
        (
            "300",
            "4000",
            "500",
            "The amount and the discount come to 4,500, more than the 300 to pay. 5,000 is to pay "
            "in Spare shops. Type 4,000 of it there.",
        ),
        ("300", None, "500", "This discount is more than the 300 to pay."),
    ],
)
def test_shop_57_and_89_a_refused_discount_says_what_is_to_pay_on_the_other_list(
    now, amount, discount, words
):
    assert left(now, amount, discount, there="5000").problem == words


@pytest.mark.parametrize(
    ("to_pay", "amount", "why"),
    [
        (
            "25000",
            "25000",
            "The amount and the discount come to 25,500, more than the 25,000 to pay.",
        ),
        ("300", None, "This discount is more than the 300 to pay."),
        ("0", "25000", "Nothing is to pay to this shop, so there is no discount to save."),
    ],
)
def test_shop_57_and_89_a_refused_discount_names_the_parts_not_priced_in_place_of_lower_one(
    to_pay, amount, why
):
    """They may be why the shop's own figure is higher, and then neither figure is wrong."""
    now = an_account(to_pay, not_priced=3)

    assert left(now, amount, "500").problem == (
        f"{why} 3 parts are not priced yet, so more may be to pay."
    )


def test_shop_57_the_discount_goes_first_only_where_it_can():
    """25,000 with 500 off, where the last bill is not typed yet: the 500 alone is refused too."""
    too_much = "The amount and the discount come to 25,500, more than the 300 to pay."

    assert left("300", "25000", "500").problem == f"{too_much} Lower one of them."


def test_shop_89_parts_not_priced_are_counted_on_both_lists():
    here, there = an_account("5000", not_priced=2), an_account("300", not_priced=1)

    assert left(here).not_priced == 2
    assert left(here, there=there).not_priced == 3


# The line, as the boxes are typed.


def address_of(shop):
    name = "stock_shop_what_is_left" if shop.kind == ShopKind.STOCK else "what_is_left"
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk})


def line(client, shop, amount="", discount="", **more):
    """What the line says once this is typed, from the server's answer."""
    response = client.get(address_of(shop), {"amount": amount, "discount": discount} | more)
    assert response.status_code == 200
    return words_of(response.text)


@pytest.mark.parametrize(
    ("amount", "discount", "says"),
    [
        ("", "", "45,000 to pay."),
        ("10000", "", "45,000 to pay. After this, 35,000 is left."),
        ("25000", "500", "45,000 to pay. After this, 19,500 is left."),
        ("44800", "200", "45,000 to pay. After this, nothing is left."),
        ("", "200", "45,000 to pay. After this, 44,800 is left."),
        ("0.50", "", "45,000 to pay. After this, 44,999.50 is left."),
        ("47000", "", "45,000 to pay. After this, the shop holds an advance of 2,000 ."),
        (
            "44801",
            "200",
            "The amount and the discount come to 45,001, more than the 45,000 to pay. Lower one of "
            "them. If both are right, save the discount first, then the amount.",
        ),
        # A box that cannot be read, or is still being typed, leaves the line at what is to pay.
        ("2,95", "", "45,000 to pay."),
        ("10000", "x", "45,000 to pay."),
        ("-", "", "45,000 to pay."),
        ("0", "", "45,000 to pay."),
        ("1.234", "", "45,000 to pay."),
    ],
)
def test_shop_89_the_line_says_what_is_left_as_it_is_typed(office, spare, amount, discount, says):
    owed(spare, "45000")

    assert line(office, spare, amount, discount) == says


@pytest.mark.parametrize(
    ("balance", "amount", "says"),
    [
        ("0", "", "Nothing to pay."),
        ("0", "500", "Nothing to pay. After this, the shop holds an advance of 500 ."),
        ("-2850", "", "The shop holds an advance of 2,850."),
        (
            "-2850",
            "1000",
            "The shop holds an advance of 2,850. After this, the shop holds an advance of 3,850 .",
        ),
    ],
)
def test_shop_89_with_nothing_to_pay_the_line_says_how_the_account_stands(
    office, spare, balance, amount, says
):
    if Decimal(balance):
        owed(spare, balance)

    assert line(office, spare, amount) == says


@pytest.mark.parametrize(
    ("count", "amount", "says"),
    [
        (1, "10000", "45,000 to pay. After this, 35,000 is left, and 1 part not priced yet."),
        (2, "10000", "45,000 to pay. After this, 35,000 is left, and 2 parts not priced yet."),
        (
            2,
            "45000",
            "45,000 to pay. After this, nothing is left. 2 parts are not priced yet, so more may "
            "be to pay.",
        ),
        (
            1,
            "46000",
            "45,000 to pay. After this, the shop holds an advance of 1,000 . 1 part is not priced "
            "yet, so more may be to pay.",
        ),
        (2, "", "45,000 to pay."),
    ],
)
def test_shop_89_the_line_names_the_parts_not_priced_yet(office, spare, count, amount, says):
    owed(spare, "45000")
    not_priced(spare, count)

    assert line(office, spare, amount) == says


@pytest.mark.parametrize(
    ("there", "amount", "says"),
    [
        ("5000", "10000", "After this, 35,000 is left. With Spare shops, 40,000 ."),
        ("5000", "45000", "After this, nothing is left. With Spare shops, 5,000 ."),
        ("-2600", "10000", "After this, 35,000 is left. With Spare shops, 32,400 ."),
        ("-9000", "44000", "After this, 1,000 is left. With Spare shops, an advance of 8,000 ."),
        ("-1000", "44000", "After this, 1,000 is left. With Spare shops, nothing is left."),
        (
            "5000",
            "50000",
            "After this, the shop holds an advance of 5,000 . 5,000 is to pay in Spare shops. Type "
            "that part there.",
        ),
        (
            "5000",
            "47000",
            "After this, the shop holds an advance of 2,000 . 5,000 is to pay in Spare shops. Type "
            "2,000 of it there.",
        ),
        (
            "-300",
            "50000",
            "After this, the shop holds an advance of 5,000 . With Spare shops, an advance of "
            "5,300 .",
        ),
        ("0", "10000", "After this, 35,000 is left."),
    ],
)
def test_shop_89_at_a_shop_on_both_lists_the_line_says_the_two_together(
    office, stock, spare, there, amount, says
):
    owed(stock, "45000")
    if Decimal(there):
        owed(spare, there)

    assert line(office, stock, amount) == f"45,000 to pay. {says}"


def test_shop_89_the_other_list_goes_by_its_own_name_and_its_parts_not_priced_count(
    office, stock, spare
):
    owed(stock, "5000")
    owed(spare, "45000")
    not_priced(spare, 2)

    assert line(office, spare, "10000") == (
        "45,000 to pay. After this, 35,000 is left. With Stock shops, 40,000 , and 2 parts not "
        "priced yet."
    )
    # From the shelf's own page the two parts stand with the last figure too.
    assert line(office, stock, "1000") == (
        "5,000 to pay. After this, 4,000 is left. With Spare shops, 49,000 , and 2 parts not "
        "priced yet."
    )


def test_shop_89_the_line_holds_what_it_was_worked_out_from(office, spare):
    """So the page can tell an old answer from the one for what its boxes hold now."""
    owed(spare, "45000")

    typed = office.get(address_of(spare), {"amount": "10,000", "discount": '<b>"5"'}).text
    row = row_of(office.get(page_of(spare)))

    assert 'data-amount="10,000" data-discount="&lt;b&gt;&quot;5&quot;"' in typed
    assert 'data-pay-left><span data-amount="" data-discount="">45,000 to pay.</span>' in row


@pytest.mark.parametrize("amount", ["47000", "1"])
def test_shop_89_more_than_what_is_to_pay_is_in_a_warnings_amber(office, spare, amount):
    owed(spare, "45000")

    html = office.get(address_of(spare), {"amount": amount, "discount": ""}).text

    assert ('<span class="pay__warn">' in html) is (amount == "47000")


def test_shop_89_the_line_reads_only_and_a_box_never_sent_counts_for_nothing(office, spare):
    owed(spare, "45000")

    assert words_of(office.get(address_of(spare), {"amount": "10000"}).text) == "45,000 to pay."
    assert office.post(address_of(spare), {"amount": "10000"}).status_code == 405


def test_shop_71_and_89_cash_purchase_has_no_line(office, workshop):
    cash = ShopFactory(workshop=workshop, cash_purchase=True)

    assert office.get(address_of(cash)).status_code == 404


def test_shop_2_each_lists_line_answers_only_for_its_own_shops(office, stock, spare):
    for shop, name in ((stock, "what_is_left"), (spare, "stock_shop_what_is_left")):
        address = reverse(f"suppliers:{name}", kwargs={"key": shop.pk})
        assert office.get(address).status_code == 404


# The line on the page itself.


def page_of(shop):
    name = "stock_shop" if shop.kind == ShopKind.STOCK else "shop"
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk})


def row_of(response):
    return part_of(content(response), '<section class="card pay', "</section>")


def line_on(row):
    """The words of the line in a row, and whether Add a discount stands at its end."""
    band = part_of(row, '<div class="pay__left">', "</div>")
    words = part_of(band, "data-pay-left>", "</p>").removeprefix("data-pay-left>")
    return words_of(words), "data-add-discount" in band


def test_shop_89_the_page_opens_with_what_is_to_pay_and_asks_the_shops_own_address(
    office, stock, spare
):
    owed(stock, "45000")
    owed(spare, "22150")

    for shop, says in ((stock, "45,000 to pay."), (spare, "22,150 to pay.")):
        row = row_of(office.get(page_of(shop)))
        assert line_on(row) == (says, True)
        for box in ("amount", "discount"):
            asks = part_of(row, f'<input type="text" name="{box}"', ">")
            assert f'hx-get="{address_of(shop)}"' in asks
            assert 'hx-include="#pay-amount, #pay-discount, #pay-paid_on"' in asks
            # The same figure typed again asks again, because the first ask may have failed.
            assert 'hx-trigger="input delay:300ms"' in asks
            assert 'hx-target="#pay-left"' in asks
        # The answer goes there, and a screen reader says it.
        assert 'id="pay-left" aria-live="polite"' in row


@pytest.mark.parametrize(("balance", "offered"), [("1", True), ("0", False), ("-500", False)])
def test_shop_56_add_a_discount_is_offered_only_while_something_is_to_pay(
    office, spare, balance, offered
):
    if Decimal(balance):
        owed(spare, balance)

    _says, has_button = line_on(row_of(office.get(page_of(spare))))

    assert has_button is offered


# What the question says.


def typed(amount="", discount="", **more):
    right = {"paid_on": ago(0).isoformat(), "amount": amount, "discount": discount}
    return right | {"method": "cash", "note": ""} | more


def question(client, shop, *what, **more):
    """Pay's question, as its code."""
    name = "pay_stock_shop" if shop.kind == ShopKind.STOCK else "pay_shop"
    address = reverse(f"suppliers:{name}", kwargs={"key": shop.pk, "new_key": uuid.uuid7()})
    html = client.post(address, typed(*what, **more)).text
    begin = html.rindex("<dialog", 0, html.index('id="pay-question"'))
    return html[begin : html.index("</dialog>", begin)]


@pytest.mark.parametrize(
    ("amount", "discount", "says"),
    [
        ("10000", "", "By Cash. 35,000 is left to pay after this."),
        ("25000", "500", "By Cash, and a discount of Rs 500. 19,500 is left to pay after this."),
        ("45000", "", "By Cash. Nothing is left to pay after this."),
        ("", "200", "Save a discount of Rs 200 from Malabar Lubes? 44,800 is left to pay after"),
    ],
)
def test_shop_52_the_question_says_what_is_left_after_it(office, spare, amount, discount, says):
    owed(spare, "45000")

    assert says in words_of(question(office, spare, amount, discount))


def test_shop_52_and_89_the_question_names_the_parts_not_priced_and_the_other_list(
    office, stock, spare
):
    owed(stock, "45000")
    owed(spare, "5000")

    assert "35,000 is left to pay after this. With Spare shops, 40,000 ." in words_of(
        question(office, stock, "10000")
    )
    not_priced(spare, 2)
    assert "With Spare shops, 40,000 , and 2 parts not priced yet." in words_of(
        question(office, stock, "10000")
    )
    spare.name = "Another"
    spare.save()
    assert "4,000 is left to pay after this, and 2 parts not priced yet." in words_of(
        question(office, spare, "1000")
    )


def test_shop_52_and_89_more_than_this_lists_part_says_where_the_rest_belongs(office, stock, spare):
    owed(stock, "20000")
    owed(spare, "5000")

    card = question(office, stock, "25000")

    assert card.startswith('<dialog class="confirm confirm--warning')
    assert (
        "This is 5,000 more than the 20,000 to pay. The shop will then owe you 5,000, as an "
        "advance. 5,000 is to pay in Spare shops. Type that part there."
    ) in words_of(card)
    assert "is left to pay" not in card


# A like payment.


@pytest.mark.parametrize("days", [-3, -1, 0, 1, 3])
def test_shop_90_a_payment_of_the_same_sum_within_3_days_is_like_it(workshop, spare, days):
    here = branch_of(workshop)
    payment = paid(spare, "10000", paid_on=ago(10) + timedelta(days=days), method="upi")

    assert like_payment(workshop, here, [spare], Decimal("10000"), ago(10)) == payment


@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"paid_on": 14}, id="4 days before"),
        pytest.param({"paid_on": 6}, id="4 days after"),
        pytest.param({"amount": Decimal("10000.01")}, id="another sum"),
        pytest.param({"shop": "another"}, id="another shop"),
        pytest.param({"branch": "another"}, id="another branch"),
    ],
)
def test_shop_90_any_other_payment_is_not(workshop, spare, other):
    other = dict(other)
    shop = ShopFactory(workshop=workshop) if other.pop("shop", None) else spare
    if "paid_on" in other:
        other = {"paid_on": ago(other["paid_on"])}
    elif "branch" in other:
        other = {"branch": BranchFactory(workshop=workshop)}
    paid(shop, **({"amount": "10000", "paid_on": ago(10)} | other))
    # A discount of that sum is no payment.
    ShopDiscountFactory(workshop=workshop, shop=spare, amount=Decimal("10000"), given_on=ago(10))

    assert like_payment(workshop, branch_of(workshop), [spare], Decimal("10000"), ago(10)) is None


def test_shop_90_of_several_the_nearest_day_then_the_last_typed_is_named(workshop, spare):
    here, now = branch_of(workshop), timezone.now()
    paid(spare, "10000", paid_on=ago(8), typed_at=now)
    paid(spare, "10000", paid_on=ago(9), typed_at=now - timedelta(hours=2))
    nearest = paid(spare, "10000", paid_on=ago(9), typed_at=now - timedelta(hours=1))

    assert like_payment(workshop, here, [spare], Decimal("10000"), ago(10)) == nearest


def test_shop_90_both_lists_are_looked_at(workshop, stock, spare):
    payment = paid(spare, "10000")

    assert like_payment(
        workshop, branch_of(workshop), [stock, spare], Decimal("10000"), ago(0)
    ) == (payment)


def test_shop_90_of_one_day_the_one_on_this_list_is_named_first(workshop, stock, spare):
    """20,000 paid for both lists in two halves. The other half, typed last, must not hide that this
    one is saved already."""
    here, now, sum_ = branch_of(workshop), timezone.now(), Decimal("10000")
    on_stock = paid(stock, "10000", typed_at=now - timedelta(minutes=5))
    on_spare = paid(spare, "10000", typed_at=now)

    assert like_payment(workshop, here, [stock, spare], sum_, ago(0)) == on_stock
    assert like_payment(workshop, here, [spare, stock], sum_, ago(0)) == on_spare
    # A nearer day still comes first, on either list.
    on_stock.paid_on = ago(2)
    on_stock.save()
    assert like_payment(workshop, here, [stock, spare], sum_, ago(0)) == on_spare


def test_shop_89_and_90_a_like_payment_on_the_other_list_keeps_where_the_rest_belongs(
    office, owner, stock, spare
):
    """It may be the other half of this one, so it explains nothing away, and nothing is lowered."""
    owed(stock, "20000")
    owed(spare, "30000")
    paid(spare, "25000", typed_by=owner.user)

    assert line(office, stock, "25000", "150") == (
        "Ravi already saved 25,000 for this shop in Spare shops today. The amount and the discount "
        "come to 25,150, more than the 20,000 to pay. 5,000 is to pay in Spare shops. Type that "
        "part there."
    )
    owed(spare, "-5000")
    assert line(office, stock, "25000", "150") == (
        "Ravi already saved 25,000 for this shop in Spare shops today. The amount and the discount "
        "come to 25,150, more than the 20,000 to pay."
    )


def like_line(card):
    """The words that name a like payment on the question."""
    return next(
        (
            words
            for words in map(words_of, re.findall(r'<p class="confirm__warn">.*?</p>', card, re.S))
            if "already saved" in words
        ),
        None,
    )


@pytest.mark.parametrize(
    ("on_the_other", "days", "says"),
    [
        (False, 0, "Ravi already saved 10,000 for this shop today."),
        (False, 2, "Ravi already saved 10,000 for this shop, dated {day}."),
        (True, 0, "Ravi already saved 10,000 for this shop in Spare shops today."),
        (True, 2, "Ravi already saved 10,000 for this shop in Spare shops, dated {day}."),
    ],
)
def test_shop_90_the_question_says_who_saved_it_when_and_where(
    office, owner, stock, spare, on_the_other, days, says
):
    owed(stock, "47000")
    paid(
        spare if on_the_other else stock,
        "10000",
        paid_on=ago(days),
        typed_by=owner.user,
        method=PaymentMethod.UPI,
    )

    card = question(office, stock, "10000")

    # One of the other list may be the other half of this payment: another 10,000, not the same.
    same = "10,000" if on_the_other else "payment"
    assert like_line(card) == (
        f"{says.format(day=date_format(ago(days)))} If this is the same {same}, press Cancel."
    )
    assert card.startswith('<dialog class="confirm confirm--warning')


def test_shop_90_the_walk_of_28_december_the_second_10_000_is_named(office, owner, stock):
    """47,000 to pay. An owner types 10,000 at the gate, then Office the same from the receipt."""
    owed(stock, "47000")
    first = question(office, stock, "10000")
    assert like_line(first) is None
    assert first.startswith('<dialog class="confirm confirm--success')
    paid(stock, "10000", typed_by=owner.user)

    said = words_of(question(office, stock, "10000"))

    assert "Ravi already saved 10,000 for this shop today." in said
    assert "27,000 is left to pay after this." in said


@pytest.mark.parametrize("day", [0, 9])
def test_shop_90_the_line_of_a_refused_discount_names_the_like_payment_of_the_day_typed(
    office, owner, spare, day
):
    """The line gives its advice first, while it is typed, so it never says to lower one either."""
    owed(spare, "47000")
    paid(spare, "25000", typed_by=owner.user, paid_on=ago(9))
    too_much = "The amount and the discount come to 25,500, more than the 22,000 to pay."

    says = line(office, spare, "25000", "500", paid_on=ago(day).isoformat())

    if day == 9:
        dated = date_format(ago(9))
        assert says == f"Ravi already saved 25,000 for this shop, dated {dated}. {too_much}"
    else:
        assert says.startswith(f"{too_much} Lower one of them.")


@pytest.mark.parametrize("day", ["", "x", "2026-13-40"])
def test_shop_90_with_no_day_to_read_the_line_takes_today(office, owner, spare, day):
    owed(spare, "25000")
    paid(spare, "24000", typed_by=owner.user)

    says = line(office, spare, "24000", "100", paid_on=day)

    assert says.startswith("Ravi already saved 24,000 for this shop today.")


@pytest.mark.parametrize("day", ["0001-01-01", "0026-12-29", "9999-12-31"])
def test_shop_53_and_90_a_day_nobody_meant_is_refused_in_words_and_looks_for_none(
    office, owner, spare, day
):
    """Three days before the first day there is, or after the last one, there is no day to ask."""
    owed(spare, "25000")
    paid(spare, "10000", typed_by=owner.user)
    address = reverse("suppliers:pay_shop", kwargs={"key": spare.pk, "new_key": uuid.uuid7()})

    row = row_of(office.post(address, typed("10000", paid_on=day)))

    assert re.search(r'<p class="field__error"[^>]*>Day: This day is', row)
    assert "already saved" not in row
    assert line(office, spare, "10000", paid_on=day) == "15,000 to pay. After this, 5,000 is left."


def test_shop_89_a_refused_day_keeps_what_is_left_on_the_line(office, spare):
    """The amount can be read, and only its day is wrong. The day put right asks nothing again."""
    owed(spare, "47000")
    address = reverse("suppliers:pay_shop", kwargs={"key": spare.pk, "new_key": uuid.uuid7()})

    says, _button = line_on(
        row_of(office.post(address, typed("10000", paid_on=ago(9).isoformat())))
    )

    assert says == "47,000 to pay. After this, 37,000 is left."


def test_shop_90_a_discount_saved_alone_is_not_looked_for(office, owner, spare):
    owed(spare, "47000")
    paid(spare, "200", typed_by=owner.user)
    ShopDiscountFactory(workshop=spare.workshop, shop=spare, amount=Decimal("200"))

    assert like_line(question(office, spare, "", "200")) is None


def test_shop_90_pay_still_saves_because_two_true_payments_of_one_sum_happen(office, owner, spare):
    owed(spare, "47000")
    paid(spare, "10000", typed_by=owner.user)
    card = question(office, spare, "10000")
    action = re.search(r'<form action="([^"]+)"', card)[1]
    seen = re.search(r'name="seen" value="([^"]+)"', card)[1]

    office.post(action, typed("10000", seen=seen))

    assert money_of(spare.workshop, branch_of(spare.workshop), spare).to_pay == 27000


# All three say one figure.


@pytest.mark.parametrize("seed", range(8))
def test_shop_89_the_line_the_question_and_the_save_say_one_figure(
    office, member, stock, spare, seed
):
    """On made-up accounts of both lists, whatever is paid: the line's words are worked out from the
    figures the save then leaves, and so are the question's."""
    chance = random.Random(seed)  # noqa: S311
    workshop, here = member.workshop, branch_of(member.workshop)
    for shop in (stock, spare):
        for _ in range(chance.randint(0, 3)):
            owed(shop, chance.choice(["0.05", "499.50", "4200", "13200"]))
        for _ in range(chance.randint(0, 2)):
            paid(shop, chance.choice(["0.01", "500", "5000.75"]), paid_on=ago(30))
    not_priced(spare, chance.randint(0, 2))
    shop = chance.choice([stock, spare])
    to_pay = money_of(workshop, here, shop).to_pay
    amount = Decimal(chance.choice(["0.01", "500", "2500.75", "9000"]))
    discount = min(Decimal("150"), to_pay - amount) if to_pay > amount else None

    said = line(office, shop, str(amount), "" if discount is None else str(discount))
    pay = TypedPay(paid_on=ago(0), amount=amount, discount=discount)
    left = check_pay(workshop, here, member.user, shop, pay)
    asked = words_of(question(office, shop, str(amount), str(discount or "")))
    pay_shop(workshop, here, shop.pk, uuid.uuid7(), member.user, pay, seen=left.seen)

    after = money_of(workshop, here, shop)
    assert left.after == after
    to_pay, advance = floatformat(after.to_pay, "-2g"), floatformat(after.advance, "-2g")
    if after.to_pay:
        assert f"After this, {to_pay} is left" in said
        assert f"{to_pay} is left to pay after this" in asked
    elif after.advance:
        assert f"After this, the shop holds an advance of {advance}" in said
        assert f"will then owe you {advance}" in asked
    else:
        assert "After this, nothing is left." in said
        assert "Nothing is left to pay after this." in asked
