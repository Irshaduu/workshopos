"""Test data for billing (factory-boy, ADR-0013)."""

from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.billing.models import (
    Bill,
    BillCounter,
    BillingSettings,
    BillLine,
    BillLineKind,
    Payment,
)
from apps.core.money import PaymentMethod
from apps.jobs.models import JobCardStatus
from apps.jobs.selectors import bill_total
from apps.jobs.tests.factories import JobCardFactory
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class BillCounterFactory(DjangoModelFactory):
    class Meta:
        model = BillCounter

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    financial_year = 2026


class BillFactory(DjangoModelFactory):
    """A settled bill, with its own settled job card in the same branch. To choose the branch,
    give the workshop too. Its total is what the card comes to, or 1,000 after its discount when
    that is nothing, and its one line, `line`, has the whole of it (SETTLE-74); with line=None it
    has no line yet."""

    class Meta:
        model = Bill
        skip_postgeneration_save = True

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    job_card = factory.SubFactory(
        JobCardFactory,
        workshop=factory.SelfAttribute("..workshop"),
        branch=factory.SelfAttribute("..branch"),
        status=JobCardStatus.SETTLED,
    )
    # A year no settle gives, like JobCardFactory's numbers, so the two never clash.
    number = factory.Sequence(lambda n: f"INV-99-00-{n:04d}")
    date = factory.LazyFunction(timezone.localdate)
    settled_by = factory.SubFactory(UserFactory)
    total = factory.LazyAttribute(
        lambda bill: bill_total(bill.workshop, bill.job_card) or bill.discount + Decimal("1000.00")
    )
    discount = Decimal("0")
    brand = "BMW"
    car_model = "520d"
    # What it printed of its visit, its job card's (SETTLE-34, SETTLE-74).
    plate = factory.SelfAttribute("job_card.plate")
    mileage = factory.SelfAttribute("job_card.mileage")
    line = factory.RelatedFactory(
        "apps.billing.tests.factories.BillLineFactory",
        factory_related_name="bill",
        workshop=factory.SelfAttribute("..workshop"),
        amount=factory.SelfAttribute("..total"),
    )


class BillLineFactory(DjangoModelFactory):
    """One line of a settled bill, a done job (SETTLE-74). Its bill has no other, unless given."""

    class Meta:
        model = BillLine

    workshop = factory.SubFactory(WorkshopFactory)
    bill = factory.SubFactory(BillFactory, workshop=factory.SelfAttribute("..workshop"), line=None)
    kind = BillLineKind.JOB
    words = factory.Sequence(lambda n: f"Job {n}")
    amount = Decimal("0")


class PaymentFactory(DjangoModelFactory):
    class Meta:
        model = Payment

    workshop = factory.SubFactory(WorkshopFactory)
    bill = factory.SubFactory(BillFactory, workshop=factory.SelfAttribute("..workshop"))
    method = PaymentMethod.CASH
    amount = Decimal("1000.00")


class BillingSettingsFactory(DjangoModelFactory):
    """A workshop's own billing settings: its large discount line (PAID-15)."""

    class Meta:
        model = BillingSettings

    workshop = factory.SubFactory(WorkshopFactory)
    large_discount_line = Decimal("3500")
