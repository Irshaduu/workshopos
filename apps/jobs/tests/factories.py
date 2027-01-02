"""Test data for jobs (factory-boy, ADR-0013)."""

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.jobs.models import (
    Concern,
    JobCard,
    JobCardStep,
    JobLine,
    JobsSettings,
    NumberCounter,
    StepKind,
)
from apps.vehicles.tests.factories import CarFactory
from apps.workshops.tests.factories import WorkshopFactory, first_branch


class NumberCounterFactory(DjangoModelFactory):
    class Meta:
        model = NumberCounter

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)


class JobCardFactory(DjangoModelFactory):
    """An open job card, with its own car. To choose the branch, give the workshop too. With
    `labour` it has one done job of that amount, so its labour charge is that (JOB-74)."""

    class Meta:
        model = JobCard
        skip_postgeneration_save = True

    workshop = factory.SubFactory(WorkshopFactory)
    branch = factory.LazyAttribute(first_branch)
    # Never a number the service gives, like JC-0001, so the two never clash in one branch.
    number = factory.Sequence(lambda n: f"F-{n:05d}")
    car = factory.SubFactory(CarFactory, workshop=factory.SelfAttribute("..workshop"))
    plate = factory.LazyAttribute(lambda card: card.car.plate)
    admitted_date = factory.LazyFunction(timezone.localdate)

    @factory.post_generation
    def labour(card, create, amount, **_more):  # noqa: N805 (factory-boy hands over the card)
        if create and amount is not None:
            JobLineFactory(workshop=card.workshop, job_card=card, done=True, amount=amount)


class ConcernFactory(DjangoModelFactory):
    class Meta:
        model = Concern

    workshop = factory.SubFactory(WorkshopFactory)
    job_card = factory.SubFactory(JobCardFactory, workshop=factory.SelfAttribute("..workshop"))
    text = factory.Sequence(lambda n: f"Concern {n}")


class JobLineFactory(DjangoModelFactory):
    """A job not done and not priced yet; with put_off=True one that is for later (JOB-75)."""

    class Meta:
        model = JobLine

    class Params:
        put_off = factory.Trait(
            later_at=factory.LazyFunction(timezone.now),
            later_by=factory.SubFactory(UserFactory),
        )

    workshop = factory.SubFactory(WorkshopFactory)
    job_card = factory.SubFactory(JobCardFactory, workshop=factory.SelfAttribute("..workshop"))
    text = factory.Sequence(lambda n: f"Job {n}")


class JobCardStepFactory(DjangoModelFactory):
    class Meta:
        model = JobCardStep

    workshop = factory.SubFactory(WorkshopFactory)
    job_card = factory.SubFactory(JobCardFactory, workshop=factory.SelfAttribute("..workshop"))
    kind = StepKind.CAR_IN
    by = factory.SubFactory(UserFactory)


class JobsSettingsFactory(DjangoModelFactory):
    """A workshop's own settings for its job cards: its spare parts markup (PART-32)."""

    class Meta:
        model = JobsSettings

    workshop = factory.SubFactory(WorkshopFactory)
    spare_markup = 40
