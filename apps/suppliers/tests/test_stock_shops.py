"""The two kinds of shop, and the Stock shops list with a stock shop's page as the Spare shops' twin
(docs/rules/stock.md, STOCK-15 and STOCK-17; docs/rules/shops.md, SHOP-2)."""

import re
import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers.models import CASH_PURCHASE, NAME_TAKEN, Shop, ShopKind, ShopPayment
from apps.suppliers.selectors import shops_for, shops_to_choose
from apps.suppliers.services import add_cash_purchase, add_part, add_shop
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import a_bill, a_line, ago, save
from apps.workshops.models import Branch

pytestmark = pytest.mark.django_db


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def workshop(member):
    return member.workshop


@pytest.fixture
def branch(workshop):
    return Branch.objects.for_workshop(workshop).first()


@pytest.fixture
def office(client, member):
    client.force_login(member.user)
    return client


def page_of(shop, name="stock_shop", **keys):
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk, **keys})


# The kind (SHOP-2, SHOP-5).


def test_shop_2_one_name_stands_once_on_each_list_with_two_accounts(workshop):
    for kind in ShopKind:
        add_shop(workshop, uuid.uuid7(), kind=kind, name="Malabar Lubes")

    with pytest.raises(ValidationError) as refused:
        add_shop(workshop, uuid.uuid7(), kind=ShopKind.STOCK, name="MALABAR LUBES")

    assert refused.value.messages == [NAME_TAKEN]
    assert Shop.objects.for_workshop(workshop).count() == 2


def test_shop_5_postgresql_holds_a_name_to_one_on_each_list(workshop):
    ShopFactory(workshop=workshop, name="Malabar Lubes")
    ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    connection.check_constraints()

    with pytest.raises(IntegrityError, match="shop_name_once"), transaction.atomic():
        ShopFactory(workshop=workshop, name="malabar lubes", stock=True)


@pytest.mark.parametrize("kind", ["", "other"])
def test_shop_2_postgresql_refuses_a_shop_of_no_known_kind(kind):
    with pytest.raises(IntegrityError, match="shop_kind_known"), transaction.atomic():
        ShopFactory(kind=kind)


@pytest.mark.parametrize("name", [CASH_PURCHASE, "cash purchase"])
def test_shop_67_no_stock_shop_may_take_the_name_of_cash_purchase_either(workshop, name):
    with pytest.raises(ValidationError) as refused:
        add_shop(workshop, uuid.uuid7(), kind=ShopKind.STOCK, name=name)

    assert "Give this shop another name." in refused.value.messages[0]


def test_shop_1_a_part_for_a_car_is_never_bought_from_a_stock_shop(member, workshop, branch):
    spare = ShopFactory(workshop=workshop)
    stock = ShopFactory(workshop=workshop, stock=True)

    assert list(shops_to_choose(workshop)) == [spare]
    with pytest.raises(Http404):
        add_part(
            workshop,
            branch,
            uuid.uuid7(),
            member.user,
            shop=stock,
            name="Oil filter",
            quantity=Decimal("1"),
            ordered_on=timezone.localdate(),
        )


# The Stock shops list (STOCK-15).


def test_stock_15_each_list_shows_its_own_shops_with_its_own_total(workshop, branch):
    spare = ShopFactory(workshop=workshop, name="Kochi Spares")
    ShopPartFactory(workshop=workshop, shop=spare, shop_price=Decimal("700"))
    add_cash_purchase(workshop)
    stock = ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    ShopPaymentFactory(workshop=workshop, shop=stock, amount=Decimal("250"))

    spares = shops_for(workshop, branch, ShopKind.SPARE)
    stocks = shops_for(workshop, branch, ShopKind.STOCK)

    assert [row.shop for row in spares.turned_on] == [spare]
    assert (spares.to_pay, spares.advance) == (700, 0)
    assert [row.shop for row in stocks.turned_on] == [stock]
    assert (stocks.to_pay, stocks.advance) == (0, 250)
    # Until it is built, the Stock shops list shows no Cash purchase (STOCK-30).
    assert (spares.cash_purchase is not None, stocks.cash_purchase) == (True, None)


def test_shop_16_the_stock_shop_last_bought_from_comes_first(member, workshop, branch):
    """By the date of its last bill, whatever its first one was, and whichever was typed first."""
    oil = ProductFactory(workshop=workshop)
    names = "Aluva Oils", "Malabar Lubes", "Kochi Filters"
    aluva, malabar, _never = (ShopFactory(workshop=workshop, stock=True, name=n) for n in names)
    for shop, days in ((malabar, 2), (aluva, 20), (malabar, 40)):
        save(member, shop, a_bill(a_line(oil), number=f"B/{days}", bill_date=ago(days)))

    found = shops_for(workshop, branch, ShopKind.STOCK)

    assert [row.shop.name for row in found.turned_on] == [
        "Malabar Lubes",
        "Aluva Oils",
        "Kochi Filters",
    ]


def test_stock_15_the_page_has_its_own_name_its_help_and_the_way_to_the_stock(office, workshop):
    ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    ShopFactory(workshop=workshop, name="Kochi Spares")

    html = office.get(reverse("suppliers:stock_shops")).text

    assert "<title>Stock shops |" in html
    assert "For things you keep on the shelf, like oil and filters." in html
    assert f'href="{reverse("inventory:stock_list")}" aria-label="Stock"' in html
    assert "Malabar Lubes" in html
    assert "Kochi Spares" not in html
    assert "Paid on the spot" not in html


def test_stock_15_an_empty_list_says_what_a_stock_shop_is_for(office):
    html = office.get(reverse("suppliers:stock_shops")).text

    assert "No stock shops yet" in html
    assert "Add the first shop you fill your shelf from." in html


def test_the_spare_shops_list_says_what_a_spare_shop_is_for(office):
    html = office.get(reverse("suppliers:spare_shops")).text

    assert "For parts bought for one car, and work sent outside, like module programming." in html


def test_shop_2_new_shop_adds_it_to_the_list_it_was_opened_on(office, workshop):
    key = uuid.uuid7()
    address = reverse("suppliers:new_stock_shop", kwargs={"key": key})

    response = office.post(address, {"name": "Malabar Lubes", "phone": "", "address": ""})

    shop = Shop.objects.get(pk=key)
    assert shop.kind == ShopKind.STOCK
    assert response.url == page_of(shop)
    # The same send again is a double tap; another name came from an old card (SHOP-6).
    assert office.post(address, {"name": "Malabar Lubes"}).url == page_of(shop)
    assert office.post(address, {"name": "Other"}).url == reverse("suppliers:stock_shops")


# A stock shop's page: what it does as a spare shop's does (STOCK-17).


@pytest.mark.parametrize(
    "name", ["stock_shop", "edit_stock_shop", "turn_off_stock_shop", "turn_on_stock_shop"]
)
def test_shop_2_a_shop_is_found_only_on_its_own_lists_pages(office, workshop, name):
    spare = ShopFactory(workshop=workshop)
    stock = ShopFactory(workshop=workshop, stock=True)
    its_twin = "shop" if name == "stock_shop" else name.replace("stock_", "")

    assert office.get(page_of(stock, name)).status_code == 200
    assert office.get(page_of(spare, name)).status_code == 404
    assert office.get(page_of(spare, its_twin)).status_code == 200
    assert office.get(page_of(stock, its_twin)).status_code == 404


def test_stock_17_every_link_of_its_page_stays_on_its_own_list(office, workshop):
    shop = ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    ShopPaymentFactory(workshop=workshop, shop=shop)

    html = office.get(page_of(shop)).text

    for name in ("edit_stock_shop", "turn_off_stock_shop", "stock_shop_payments"):
        assert page_of(shop, name) in html
    assert f"{page_of(shop)}pay/" in html
    assert f'class="back" href="{reverse("suppliers:stock_shops")}"' in html
    assert "/spare-shops/" not in html.split('<main class="app-main">')[1].split("</main>")[0]


def test_stock_17_it_is_edited_turned_off_and_turned_on(office, workshop):
    shop = ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    boxes = {"name": "Malabar Oils", "phone": "", "address": ""}
    boxes |= {"initial-name": "Malabar Lubes", "initial-phone": "", "initial-address": ""}

    assert office.post(page_of(shop, "edit_stock_shop"), boxes).url == page_of(shop)
    assert office.post(page_of(shop, "turn_off_stock_shop")).url == page_of(shop)
    shop.refresh_from_db()
    assert (shop.name, shop.is_active) == ("Malabar Oils", False)

    office.post(page_of(shop, "turn_on_stock_shop"))
    shop.refresh_from_db()
    assert shop.is_active


def test_stock_17_it_is_paid_and_its_payment_is_deleted_on_its_own_pages(office, workshop):
    shop = ShopFactory(workshop=workshop, name="Malabar Lubes", stock=True)
    paying = page_of(shop, "pay_stock_shop", new_key=uuid.uuid7())
    today = timezone.localdate().isoformat()
    boxes = {"paid_on": today, "amount": "500", "discount": "", "method": "cash", "note": ""}

    question = office.post(paying, boxes).text
    assert "Pay &#8377; 500 to Malabar Lubes?" in question
    seen = re.search(r'name="seen" value="([^"]+)"', question)[1]
    assert office.post(paying, boxes | {"seen": seen}).url == page_of(shop)
    payment = ShopPayment.objects.get(shop=shop)

    card = office.get(page_of(shop, "stock_shop_payments"), headers={"HX-Request": "true"}).text
    assert f"/stock-shop-payments/{payment.pk}/delete/" in card
    keys = {"key": payment.pk, "change_key": uuid.uuid7()}
    address = reverse("suppliers:delete_stock_payment", kwargs=keys) + f"?back={shop.pk}"
    assert office.post(address, {"reason": "Typed twice"}).url == page_of(shop)
    assert not ShopPayment.objects.filter(shop=shop).exists()


@pytest.mark.parametrize("factory", [ShopPaymentFactory, ShopDiscountFactory])
def test_change_2_a_deleted_payment_says_which_of_two_shops_of_one_name_it_was(workshop, factory):
    """A shop that sells both is on both lists, with two accounts (SHOP-2), and a kept change never
    changes, so its words must tell the two apart."""
    words = [
        factory(
            workshop=workshop, shop=ShopFactory(workshop=workshop, name="Bosch Kochi", kind=kind)
        )
        .change_label()
        .split(", ")[:2]
        for kind in (ShopKind.SPARE, ShopKind.STOCK)
    ]

    assert words[0][0] == words[1][0] == "Bosch Kochi"
    assert (words[0][1] == "Stock shop", words[1][1] == "Stock shop") == (False, True)


def test_stock_17_a_payment_is_deleted_only_on_its_own_lists_page(office, workshop):
    stock = ShopPaymentFactory(workshop=workshop, shop=ShopFactory(workshop=workshop, stock=True))
    spare = ShopPaymentFactory(workshop=workshop)

    for payment, name in ((stock, "delete_payment"), (spare, "delete_stock_payment")):
        keys = {"key": payment.pk, "change_key": uuid.uuid7()}
        address = reverse(f"suppliers:{name}", kwargs=keys)
        assert office.get(address).status_code == 404
        assert office.post(address, {"reason": "Sent by hand"}).status_code == 404
    assert ShopPayment.objects.filter(pk__in=[stock.pk, spare.pk]).count() == 2


def test_stock_17_a_stock_shops_discount_comes_back_to_its_own_page(office, workshop):
    shop = ShopFactory(workshop=workshop, stock=True)
    discount = ShopDiscountFactory(workshop=workshop, shop=shop)
    keys = {"key": discount.pk, "change_key": uuid.uuid7()}

    address = reverse("suppliers:delete_discount", kwargs=keys) + f"?back={shop.pk}"

    assert office.post(address, {"reason": "Typed twice"}).url == page_of(shop)
