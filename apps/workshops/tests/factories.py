"""Test data for workshops (factory-boy, ADR-0013)."""

import factory
from factory.django import DjangoModelFactory

from apps.workshops.models import Branch, Letterhead, Workshop


class WorkshopFactory(DjangoModelFactory):
    """A workshop with its first branch, like a real one (ADR-0006)."""

    class Meta:
        model = Workshop
        # The first branch saves itself; the workshop needs no second save.
        skip_postgeneration_save = True

    name = factory.Sequence(lambda n: f"Workshop {n}")
    short_code = factory.Sequence(lambda n: f"w{n}")
    first_branch = factory.RelatedFactory(
        "apps.workshops.tests.factories.BranchFactory", factory_related_name="workshop"
    )


class BranchFactory(DjangoModelFactory):
    class Meta:
        model = Branch

    # With no workshop given, the branch being made is its workshop's first.
    workshop = factory.SubFactory(WorkshopFactory, first_branch=None)
    name = factory.Sequence(lambda n: f"Branch {n}")


def first_branch(record):
    """The workshop's first branch, the one its pages work in today (branch_of())."""
    workshop = record.workshop
    return Branch.objects.for_workshop(workshop).first() or BranchFactory(workshop=workshop)


class LetterheadFactory(DjangoModelFactory):
    """One saved version of a branch's letterhead, with words and no logo. Fake details only.
    To choose the branch, give the workshop too."""

    class Meta:
        model = Letterhead

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    address = "1 Example Road, Sample Nagar\nMalappuram, Kerala 676000"
    phone = "+91 90000 00001"
    email = "office@example.com"
    contact_name = "Anil KP"
    contact_phone = "+91 90000 00002"
