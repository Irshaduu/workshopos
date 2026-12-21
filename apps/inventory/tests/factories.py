"""Test data for inventory (factory-boy, ADR-0013)."""

import uuid
from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Category, MovementKind, Product, StockMovement, Unit
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class CategoryFactory(DjangoModelFactory):
    class Meta:
        model = Category

    workshop = factory.SubFactory(WorkshopFactory)
    name = factory.Sequence(lambda n: f"Category {n}")


class ProductFactory(DjangoModelFactory):
    """A product turned on, in litres, of which 20 are usually kept. Nothing has moved it yet, and
    it has no selling price: with `selling_price=1500` someone typed it just now."""

    class Meta:
        model = Product

    workshop = factory.SubFactory(WorkshopFactory)
    category = factory.SubFactory(CategoryFactory, workshop=factory.SelfAttribute("..workshop"))
    name = factory.Sequence(lambda n: f"Product {n}")
    unit = Unit.LITRE
    usually_kept = Decimal("20")
    selling_price = None
    selling_price_typed_by = factory.Maybe("selling_price", factory.SubFactory(UserFactory))
    selling_price_typed_at = factory.Maybe("selling_price", factory.LazyFunction(timezone.now))


class StockMovementFactory(DjangoModelFactory):
    """10 that came in now, for 1,000. With `used=True` 10 were used, and with `counted=True` 10
    were counted, as the system said. To choose the branch, give the workshop too."""

    class Meta:
        model = StockMovement

    class Params:
        used = factory.Trait(kind=MovementKind.USED, cost=None)
        counted = factory.Trait(
            kind=MovementKind.COUNTED,
            cost=None,
            said=factory.SelfAttribute("quantity"),
            count_key=factory.LazyFunction(uuid.uuid7),
        )

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    product = factory.SubFactory(ProductFactory, workshop=factory.SelfAttribute("..workshop"))
    kind = MovementKind.CAME_IN
    quantity = Decimal("10")
    cost = Decimal("1000")
    happened_at = factory.LazyFunction(timezone.now)
    typed_at = factory.SelfAttribute("happened_at")
    typed_by = factory.SubFactory(UserFactory)
