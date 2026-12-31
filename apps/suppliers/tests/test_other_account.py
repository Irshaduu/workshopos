"""The line that names a shop's account on the other list, on the pages of both (STOCK-16), and what
it reads (apps/suppliers/selectors.py)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.suppliers.models import CASH_PURCHASE, ShopKind
from apps.suppliers.selectors import ShopMoney, money_of, other_account_of
from apps.suppliers.services import add_cash_purchase
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import ago, branch_of, content, part_of, words_of
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db

NAME = "Malabar Lubes"


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def workshop(member):
    return member.workshop


@pytest.fixture
def office(client, member):
    client.force_login(member.user)
    return client


@pytest.fixture
def stock(workshop):
    return ShopFactory(workshop=workshop, stock=True, name=NAME)


@pytest.fixture
def spare(workshop):
    return ShopFactory(workshop=workshop, name=NAME)


def balance(shop, amount, **more):
    """Makes this much to pay to a shop, or with a minus an advance."""
    amount = Decimal(amount)
    common = {"workshop": shop.workshop, "shop": shop, **more}
    if amount < 0:
        ShopPaymentFactory(amount=-amount, **common)
    elif shop.kind == ShopKind.STOCK:
        PurchaseFactory(total=amount, gst=Decimal("0"), **common)
    else:
        ShopPartFactory(shop_price=amount, **common)


def other_of(shop):
    branch = branch_of(shop.workshop)
    return other_account_of(shop.workshop, branch, shop, money_of(shop.workshop, branch, shop))


def address_of(shop):
    name = "stock_shop" if shop.kind == ShopKind.STOCK else "shop"
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk})


def line_on(office, shop):
    """The line on a shop's page, as its code; None when it has none."""
    page = content(office.get(address_of(shop)))
    if "top-block__also" not in page:
        return None
    return part_of(page, '<a class="top-block__also"', "</a>") + "</a>"


# Which shop it is.


def test_stock_16_each_account_names_the_other_with_its_figures(stock, spare):
    balance(stock, "2000")
    balance(spare, "5000")

    seen_from_stock, seen_from_spare = other_of(stock), other_of(spare)

    assert (seen_from_stock.shop, seen_from_spare.shop) == (spare, stock)
    assert (seen_from_stock.money.to_pay, seen_from_spare.money.to_pay) == (5000, 2000)
    # The two always add up to the shop's own book, whichever page says it (SHOP-2).
    assert seen_from_stock.together == seen_from_spare.together
    assert seen_from_stock.together.to_pay == 7000
    assert (seen_from_stock.together.items, seen_from_stock.together.purchases) == (1, 1)


def test_stock_16_together_counts_every_figure_of_the_two(workshop, stock, spare):
    """What was bought on both, less what was paid to both and what both let off."""
    for shop, bought, paid, let_off in (
        (stock, "9000", "2500", "40"),
        (spare, "5000", "700", "9.50"),
    ):
        balance(
            shop, bought, **({"bill_date": ago(9)} if shop == stock else {"ordered_on": ago(2)})
        )
        balance(shop, f"-{paid}")
        ShopDiscountFactory(workshop=workshop, shop=shop, amount=Decimal(let_off))
    ShopPartFactory(workshop=workshop, shop=spare, shop_price=None, ordered_on=ago(1))

    assert other_of(stock).together == ShopMoney(
        items=2,
        purchases=1,
        purchased=Decimal("14000"),
        not_priced=1,
        last_bought=ago(1),
        paid=Decimal("3200"),
        discount=Decimal("49.50"),
    )


@pytest.mark.parametrize("name", ["MALABAR LUBES", "malabar lubes"])
def test_stock_16_the_capitals_of_a_name_never_matter(workshop, stock, name):
    there = ShopFactory(workshop=workshop, name=name)

    assert other_of(stock).shop == there


def test_stock_16_another_name_or_another_workshops_shop_is_no_account_of_its(workshop, stock):
    ShopFactory(workshop=workshop, name="Malabar Lubes Kochi")
    ShopFactory(workshop=WorkshopFactory(), name=NAME)
    ShopFactory(workshop=workshop, stock=True, name="Kochi Oils")

    assert other_of(stock) is None


def test_stock_16_a_sign_in_a_name_is_only_a_sign(workshop):
    """A name is compared whole, so a percent sign or a line under never stands for any letter."""
    shop = ShopFactory(workshop=workshop, stock=True, name="100% Oils_")
    ShopFactory(workshop=workshop, name="100 and more Oils!")

    assert other_of(shop) is None


def test_stock_16_cash_purchase_is_no_shop_so_it_has_no_other_account(workshop):
    """The stock shops will have their own Cash purchase, with the same name (STOCK-30)."""
    cash = add_cash_purchase(workshop)
    theirs = ShopFactory(workshop=workshop, stock=True, name=CASH_PURCHASE, is_cash_purchase=True)

    assert (other_of(cash), other_of(theirs)) == (None, None)


def test_stock_16_a_turned_off_account_is_still_named(stock, spare):
    """With an advance it can be turned off (SHOP-10), and that money is the workshop's."""
    balance(stock, "2000")
    balance(spare, "-500")
    spare.is_active = False
    spare.save()

    assert other_of(stock).money.advance == 500


def test_stock_16_it_reads_this_branch_alone(workshop, stock, spare):
    balance(spare, "5000", branch=BranchFactory(workshop=workshop))

    assert other_of(stock).money.to_pay == 0


# What the line says.


@pytest.mark.parametrize(
    ("here", "there", "said"),
    [
        ("2000", "5000", "Rs 5,000 to pay. Together Rs 7,000 ."),
        # With nothing on one side, the two together are a figure the page has already.
        ("0.00", "5000", "Rs 5,000 to pay."),
        ("2000", None, "Nothing to pay."),
        ("2000.50", "0.75", "Rs 0.75 to pay. Together Rs 2,001.25 ."),
        # An advance takes off what is to pay, and the word is said again when it is another one.
        ("2000", "-500", "Advance Rs 500 . Together: Rs 1,500 to pay."),
        ("2000", "-2600", "Advance Rs 2,600 . Together Rs 600 ."),
        ("-2000", "5000", "Rs 5,000 to pay. Together Rs 3,000 ."),
        ("-2000", "500", "Rs 500 to pay. Together: Advance Rs 1,500 ."),
        ("-2000", "-500", "Advance Rs 500 . Together Rs 2,500 ."),
        ("2000", "-2000", "Advance Rs 2,000 . Together: Nothing to pay."),
    ],
)
def test_stock_16_one_line_says_what_is_to_pay_there_and_the_two_together(
    office, stock, spare, here, there, said
):
    if Decimal(here):
        balance(stock, here)
    if there is not None:
        balance(spare, there)

    assert words_of(line_on(office, stock)) == f"Also in Spare shops: {said}"


@pytest.mark.parametrize(
    ("there", "not_priced", "said"),
    [
        (None, 1, "Nothing to pay. 1 part not priced."),
        ("5000", 2, "Rs 5,000 to pay. 2 parts not priced. Together Rs 7,000 ."),
    ],
)
def test_stock_16_parts_there_with_no_price_yet_are_said_because_they_are_owed_too(
    office, stock, spare, there, not_priced, said
):
    balance(stock, "2000")
    if there is not None:
        balance(spare, there)
    ShopPartFactory.create_batch(not_priced, workshop=spare.workshop, shop=spare, shop_price=None)

    assert words_of(line_on(office, stock)) == f"Also in Spare shops: {said}"


def test_stock_16_each_page_names_the_other_list_and_opens_the_account_there(office, stock, spare):
    balance(stock, "2000")
    balance(spare, "5000")

    on_stock, on_spare = line_on(office, stock), line_on(office, spare)

    assert f'href="{address_of(spare)}"' in on_stock
    assert f'href="{address_of(stock)}"' in on_spare
    assert words_of(on_spare) == "Also in Stock shops: Rs 2,000 to pay. Together Rs 7,000 ."


def test_stock_16_a_shop_on_one_list_has_no_line(office, workshop, stock):
    assert line_on(office, stock) is None
    assert line_on(office, ShopFactory(workshop=workshop, name="Kochi Spares")) is None
