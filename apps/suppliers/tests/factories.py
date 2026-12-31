"""Test data for suppliers (factory-boy, ADR-0013)."""

from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.core.money import PaymentMethod
from apps.inventory.selectors import start_of
from apps.inventory.tests.factories import StockMovementFactory
from apps.suppliers.models import (
    CASH_PURCHASE,
    PAID_BY,
    PART_BOXES,
    Purchase,
    PurchaseLine,
    Shop,
    ShopDiscount,
    ShopKind,
    ShopPart,
    ShopPayment,
)
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class ShopFactory(DjangoModelFactory):
    """A spare shop turned on, with `stock=True` a stock shop (SHOP-2), and with
    `cash_purchase=True` the spare shops' Cash purchase (SHOP-66)."""

    class Meta:
        model = Shop

    class Params:
        cash_purchase = factory.Trait(name=CASH_PURCHASE, is_cash_purchase=True)
        stock = factory.Trait(kind=ShopKind.STOCK)

    workshop = factory.SubFactory(WorkshopFactory)
    kind = ShopKind.SPARE
    name = factory.Sequence(lambda n: f"Shop {n}")


class ShopPartFactory(DjangoModelFactory):
    """A part in hand, ordered and received today, one of it at 1,000. To choose the branch, give
    the workshop too."""

    class Meta:
        model = ShopPart

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    shop = factory.SubFactory(ShopFactory, workshop=factory.SelfAttribute("..workshop"))
    name = factory.Sequence(lambda n: f"Part {n}")
    quantity = Decimal("1")
    shop_price = Decimal("1000")
    ordered_on = factory.LazyFunction(timezone.localdate)
    received_on = factory.SelfAttribute("ordered_on")
    typed_by = factory.SubFactory(UserFactory)


def card_as(part):
    """What a part's card holds as it opens, box by box, for change_part(): its own boxes, and at
    Cash purchase Paid by. A part paid there has no box for its day (SHOP-71)."""
    boxes = {box: getattr(part, box) for box in PART_BOXES}
    if part.shop.is_cash_purchase:
        payment = ShopPayment.objects.filter(part=part).first()
        boxes[PAID_BY] = payment.method if payment else PaymentMethod.CASH.value
        if payment:
            del boxes["ordered_on"]
    return boxes


class ShopPaymentFactory(DjangoModelFactory):
    """1,000 paid to a shop in cash, today. To choose the branch, give the workshop too."""

    class Meta:
        model = ShopPayment

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    shop = factory.SubFactory(ShopFactory, workshop=factory.SelfAttribute("..workshop"))
    amount = Decimal("1000")
    method = PaymentMethod.CASH
    paid_on = factory.LazyFunction(timezone.localdate)
    typed_by = factory.SubFactory(UserFactory)


class ShopDiscountFactory(DjangoModelFactory):
    """A discount of 100 from a shop, given today. To choose the branch, give the workshop too."""

    class Meta:
        model = ShopDiscount

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    shop = factory.SubFactory(ShopFactory, workshop=factory.SelfAttribute("..workshop"))
    amount = Decimal("100")
    given_on = factory.LazyFunction(timezone.localdate)
    typed_by = factory.SubFactory(UserFactory)


class PurchaseFactory(DjangoModelFactory):
    """A purchase from a stock shop, of a bill of today, of 11,800 with a GST of 1,800, and with no
    line yet. To choose the branch, give the workshop too."""

    class Meta:
        model = Purchase

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    shop = factory.SubFactory(ShopFactory, stock=True, workshop=factory.SelfAttribute("..workshop"))
    bill_date = factory.LazyFunction(timezone.localdate)
    total = Decimal("11800")
    bill_total = factory.SelfAttribute("total")
    gst = Decimal("1800")
    typed_by = factory.SubFactory(UserFactory)


class PurchaseLineFactory(DjangoModelFactory):
    """A purchase's one line: 10 of a product for 10,000, on the shelf from the day of its bill, at
    a cost of the purchase's whole total."""

    class Meta:
        model = PurchaseLine

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    purchase = factory.SubFactory(
        PurchaseFactory,
        workshop=factory.SelfAttribute("..workshop"),
        branch=factory.SelfAttribute("..branch"),
    )
    movement = factory.SubFactory(
        StockMovementFactory,
        workshop=factory.SelfAttribute("..workshop"),
        branch=factory.SelfAttribute("..branch"),
        cost=factory.SelfAttribute("..purchase.total"),
        happened_at=factory.LazyAttribute(
            lambda goods: start_of(goods.factory_parent.purchase.bill_date)
        ),
    )
    amount = Decimal("10000")
