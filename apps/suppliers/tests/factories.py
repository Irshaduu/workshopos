"""Test data for suppliers (factory-boy, ADR-0013)."""

from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.suppliers.models import Shop, ShopPart
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class ShopFactory(DjangoModelFactory):
    """A shop turned on."""

    class Meta:
        model = Shop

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
