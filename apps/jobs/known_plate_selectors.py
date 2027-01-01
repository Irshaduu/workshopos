"""What the workshop knows about a typed plate, and what an answered save did to the cars
(docs/rules/known-plate.md). Rules that only read (ADR-0005): what a save asks before it uses one
car's record for another is in known_plate_services.py."""

from contextlib import suppress
from dataclasses import dataclass
from uuid import UUID

from django.utils.translation import gettext

from apps.jobs.models import JobCard, JobCardStatus
from apps.jobs.selectors import NEWEST_FIRST, open_card_of, visits_of
from apps.vehicles.models import tidy_plate
from apps.vehicles.selectors import car_with_plate, cars_by_key


def car_for_plate(workshop, plate):
    """The car a tidied plate names; None when it names none (KNOWN-1).

    The car that has it today comes first. A plate no car has today, but that a job card came
    with, is an old plate: it names the car of the newest such card, because a car keeps its
    history when its plate changes.
    """
    car = car_with_plate(workshop, plate)
    if car is not None:
        return car
    # not for_branch: a car's visits span its workshop's branches (ADR-0006, ADR-0028).
    newest = (
        JobCard.objects.for_workshop(workshop)
        .filter(plate=plate)
        .select_related("car__car_model__brand")
        .order_by(*NEWEST_FIRST)
        .first()
    )
    return newest.car if newest is not None else None


def newest_visit(workshop, car, besides=None):
    """The car's newest job card other than `besides`, in any branch; None when it has none."""
    visits = visits_of(workshop, car)
    if besides is not None:
        visits = visits.exclude(pk=besides.pk)
    return visits.first()


def has_other_visits(workshop, car, card):
    """Whether the car has a job card other than this one, of any state (KNOWN-10, KNOWN-15)."""
    return newest_visit(workshop, car, besides=card) is not None


@dataclass(frozen=True)
class CarsBefore:
    """The cars an answered save may change, as they were just before it (KNOWN-21): `named`, by
    their keys, are those its questions named, and `own` is the car it is for when no answer says
    otherwise: the one its plate names, or the saved job card's. `card_was_on` is the key of the
    car a saved job card was on, None for a new one."""

    named: dict
    own: object
    card_was_on: object


def cars_before_an_answered_save(workshop, answers, *, plate="", card=None, vin_emptied=False):
    """What a page keeps before it saves with these answers, so its notice can say what the save
    did. None when no answer names a car: then the save was asked nothing. A saved card whose VIN
    box was emptied is told about too, because that takes the car's own VIN away."""
    keys = []
    for answer in answers:
        # What no button sent names no car.
        with suppress(ValueError):
            keys.append(UUID(answer.rpartition(":")[2]))
    named = cars_by_key(workshop, keys) if keys else {}
    if not named and not vin_emptied:
        return None
    if card is not None:
        return CarsBefore(named=named, own=card.car, card_was_on=card.car_id)
    own = car_for_plate(workshop, tidy_plate(plate))
    return CarsBefore(named=named, own=own, card_was_on=None)


def what_the_answers_did(workshop, before, card):
    """What a save that was answered did to the cars, a sentence for each thing (KNOWN-21). It is
    read from the records, never from the answers, so it is true whatever was tapped. A save that
    was asked nothing has nothing to say."""
    if before is None:
        return []
    were = dict(before.named)
    if before.own is not None:
        were.setdefault(before.own.pk, before.own)
    now = cars_by_key(workshop, were)
    told = []
    if card.car_id not in were:
        told.append(gettext("It is saved as a new car."))
    elif before.card_was_on not in (None, card.car_id):
        words = {"car": card.car.name}
        told.append(gettext("This job card is on %(car)s now.") % words)
    # Read after the save, so another save may have moved the card and removed its car since.
    if card.car_id in were and card.car_id in now:
        told += _changed_on_this_car(were[card.car_id], now[card.car_id], card.plate)
    for key, was in were.items():
        # A car that a move left with no job card is gone (KNOWN-16).
        if key != card.car_id and key in now:
            told += _became_of_the_other_car(was, now[key], named=key in before.named)
    return told


def _changed_on_this_car(was, now, plate):
    """What a save changed on the car its job card is on, with what it was before, so a wrong tap
    is seen and can be put right by hand. `plate` is the job card's own, because its car can have
    none (KNOWN-3)."""
    told = []
    if now.name != was.name:
        words = {"plate": plate, "car": now.name, "before": was.name}
        told.append(gettext("%(plate)s is %(car)s now. It was %(before)s.") % words)
    if now.plate != was.plate:
        words = {"car": now.name, "plate": now.plate, "before": was.plate}
        told.append(
            gettext("The plate of %(car)s is %(plate)s now. It was %(before)s.") % words
            if was.plate
            else gettext("The plate of %(car)s is %(plate)s now.") % words
        )
    if was.vin and now.vin != was.vin:
        words = {"car": now.name, "before": was.vin}
        told.append(
            gettext("The VIN of %(car)s is changed. It was %(before)s.") % words
            if now.vin
            else gettext("%(car)s has no VIN now. It was %(before)s.") % words
        )
    return told


def _became_of_the_other_car(was, now, *, named):
    """What an answered save did to a car that its job card is not on. One that a question named
    is told about even when nothing changed on it, because the person may wonder."""
    words = {"car": f"{now.name}, {now.plate}" if now.plate else now.name}
    if was.plate and not now.plate:
        gone = gettext("The other car, %(car)s, has no plate now, and keeps its visits.")
        return [gone % words]
    if was.vin and not now.vin:
        return [gettext("The other car, %(car)s, has no VIN now.") % words]
    return [gettext("The other car, %(car)s, stays as it was.") % words] if named else []


def last_customer(workshop, car):
    """A car's customer today: the one on its newest job card that has one (JOB-29). A cancelled
    card is left out: it was made by mistake, so its customer may be too. None when no card has
    one."""
    visits = visits_of(workshop, car).exclude(status=JobCardStatus.CANCELLED)
    card = visits.filter(customer__isnull=False).select_related("customer").first()
    return card.customer if card is not None else None


@dataclass(frozen=True)
class KnownCar:
    """What the workshop knows about a typed plate, for a new job card (KNOWN-4 to KNOWN-9)."""

    car: object
    old: bool
    open_card: object
    customer: object


def known_car(workshop, plate, *, with_customer):
    """What a new job card may be filled with for this tidied plate; None for a plate that
    names no car (KNOWN-1, KNOWN-4).

    The customer is read only for a role whose form has the customer, so Floor's answer
    holds nothing about them (KNOWN-8).
    """
    car = car_for_plate(workshop, plate)
    if car is None:
        return None
    return KnownCar(
        car=car,
        old=car.plate != plate,
        open_card=open_card_of(workshop, car),
        customer=last_customer(workshop, car) if with_customer else None,
    )
