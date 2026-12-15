"""Test data for suppliers (factory-boy, ADR-0013)."""

import factory
from factory.django import DjangoModelFactory

from apps.suppliers.models import Shop
from apps.workshops.tests.factories import WorkshopFactory


class ShopFactory(DjangoModelFactory):
    """A shop turned on."""

    class Meta:
        model = Shop

    workshop = factory.SubFactory(WorkshopFactory)
    name = factory.Sequence(lambda n: f"Shop {n}")
