"""Test data for suppliers (factory-boy, ADR-0013)."""

from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.core.money import PaymentMethod
from apps.suppliers.models import (
    CASH_PURCHASE,
    PAID_BY,
    PART_BOXES,
    Shop,
    ShopDiscount,
    ShopPart,
    ShopPayment,
)
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class ShopFactory(DjangoModelFactory):
    """A shop turned on. With `cash_purchase=True` it is the workshop's Cash purchase (SHOP-66)."""

    class Meta:
        model = Shop

    class Params:
        cash_purchase = factory.Trait(name=CASH_PURCHASE, is_cash_purchase=True)

    workshop = factory.SubFactory(WorkshopFactory)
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
