"""A job card's end with its bill (SETTLE-10 to SETTLE-13, SETTLE-23, SETTLE-27, SETTLE-37):
what jobs gives billing, at its selectors and services. The bill itself is billing's."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.jobs.models import ConcernStatus, JobCardStatus, JobCardStep, StepKind
from apps.jobs.selectors import (
    OffTheBill,
    off_the_bill,
    settled_step,
    unfilled,
    what_stops_a_settle,
)
from apps.jobs.services import cancel_job_card, end_as_settled, lock_job_card
from apps.jobs.tests.cards import change
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory

pytestmark = pytest.mark.django_db

VIN = "WBA8E9C50GK123456"


def filled_card(place, **values):
    """A card with everything filled: its car's VIN, a mileage, a lead mechanic, and a done job
    with its amount."""
    workshop, branch, _by = place
    values.setdefault("car__vin", VIN)
    values.setdefault("mileage", 45230)
    values.setdefault("lead_mechanic", StaffMemberFactory(workshop=workshop))
    return JobCardFactory(workshop=workshop, branch=branch, labour=Decimal("1000"), **values)


def not_filled(place, card):
    return [(thing.kind, thing.missing, thing.name) for thing in unfilled(place[0], card)]


def settled(place, card):
    with transaction.atomic():
        end_as_settled(lock_job_card(place[0], place[1], card.pk), place[2])
    card.refresh_from_db()
    return card


def test_settle_10_a_filled_card_has_nothing_to_say(place):
    assert not_filled(place, filled_card(place)) == []


def test_settle_10_11_each_empty_box_of_the_card_is_one_short_phrase(place):
    card = filled_card(place, car__vin="", mileage=None, lead_mechanic=None)

    assert not_filled(place, card) == [
        ("vin", "no VIN", ""),
        ("mileage", "no mileage", ""),
        ("mechanic", "no lead mechanic", ""),
    ]


def test_settle_10_a_car_with_no_vin_is_listed_until_its_vin_is_saved(place):
    card = filled_card(place, car__vin="")
    assert not_filled(place, card) == [("vin", "no VIN", "")]

    card.car.vin = VIN
    card.car.save()
    card.refresh_from_db()

    assert not_filled(place, card) == []


def test_settle_10_11_each_concern_not_fixed_is_named_by_its_own_words(place):
    card = filled_card(place)
    workshop = place[0]
    ConcernFactory(workshop=workshop, job_card=card, text="AC not cooling")
    ConcernFactory(workshop=workshop, job_card=card, text="Brake noise", status=ConcernStatus.FIXED)
    ConcernFactory(workshop=workshop, job_card=card, text="Oil leak", status=ConcernStatus.WORKING)

    assert not_filled(place, card) == [
        ("concern", "not fixed", "AC not cooling"),
        ("concern", "not fixed", "Oil leak"),
    ]


def test_settle_10_11_each_job_not_done_is_named_by_its_own_words_after_the_concerns(place):
    card = filled_card(place)
    workshop = place[0]
    JobLineFactory(workshop=workshop, job_card=card, text="AC gas refill")
    JobLineFactory(workshop=workshop, job_card=card, text="Alignment", done=True, amount=800)
    JobLineFactory(workshop=workshop, job_card=card, text="Rear wiper blade replacement")
    ConcernFactory(workshop=workshop, job_card=card, text="AC not cooling")

    # The job card's own order: its concerns, then its jobs (JOB-57).
    assert not_filled(place, card) == [
        ("concern", "not fixed", "AC not cooling"),
        ("job", "not done", "AC gas refill"),
        ("job", "not done", "Rear wiper blade replacement"),
    ]


def test_settle_73_a_job_not_done_says_how_much_it_leaves_off_the_bill(place):
    card = filled_card(place)
    workshop = place[0]
    JobLineFactory(workshop=workshop, job_card=card, text="AC gas refill", amount=Decimal("1500"))
    JobLineFactory(workshop=workshop, job_card=card, text="Wiper blades", amount=Decimal("99.50"))
    JobLineFactory(workshop=workshop, job_card=card, text="Brake discs", amount=Decimal("0"))

    assert not_filled(place, card) == [
        ("job", "not done, so its 1,500 is not on this bill", "AC gas refill"),
        ("job", "not done, so its 99.50 is not on this bill", "Wiper blades"),
        ("job", "not done", "Brake discs"),
    ]


def test_settle_10_a_job_put_off_for_later_is_not_asked_about(place):
    card = filled_card(place)
    JobLineFactory(workshop=place[0], job_card=card, text="AC gas refill", put_off=True)

    assert not_filled(place, card) == []


def test_settle_55_72_only_a_done_job_with_no_amount_stops_a_settle_and_is_named_first(place):
    card = filled_card(place, mileage=None)
    workshop = place[0]
    for text, done, amount in [
        ("Front brake pad replacement", True, None),
        # 0 is typed on purpose, when its labour sits on another job (JOB-73).
        ("Front brake disc replacement", True, Decimal("0")),
        ("AC gas refill", False, None),
        ("Wheel alignment", True, None),
    ]:
        JobLineFactory(workshop=workshop, job_card=card, text=text, done=done, amount=amount)
    JobLineFactory(workshop=workshop, job_card=card, text="Rear shocks", put_off=True)

    found = unfilled(workshop, card)

    assert [(thing.stops, thing.missing, thing.name) for thing in found] == [
        (True, "no amount", "Front brake pad replacement"),
        (True, "no amount", "Wheel alignment"),
        (False, "no mileage", ""),
        (False, "not done", "AC gas refill"),
    ]
    assert what_stops_a_settle(workshop, card) == found[:2]


def test_settle_76_what_a_previews_total_leaves_out_is_counted(place):
    card = filled_card(place)
    workshop = place[0]
    assert off_the_bill(workshop, card) is None
    JobLineFactory(workshop=workshop, job_card=card, text="Rear shocks", put_off=True)
    assert off_the_bill(workshop, card) is None

    JobLineFactory(workshop=workshop, job_card=card, text="AC gas refill")
    JobLineFactory(workshop=workshop, job_card=card, text="Wiper blades", amount=Decimal("500"))
    JobLineFactory(workshop=workshop, job_card=card, text="Wheel alignment", done=True)

    assert off_the_bill(workshop, card) == OffTheBill(not_done=2, not_priced=1)


def test_job_69_a_job_not_done_stays_on_its_card_when_the_card_is_settled(place):
    card = filled_card(place)
    JobLineFactory(workshop=place[0], job_card=card, text="AC gas refill")

    card = settled(place, card)

    assert [(line.text, line.done) for line in card.job_lines.order_by("id")][1:] == [
        ("AC gas refill", False)
    ]


def test_settle_23_a_settled_card_has_its_step_with_who_and_the_mechanic(place):
    card = settled(place, filled_card(place))

    assert card.status == JobCardStatus.SETTLED
    step = settled_step(place[0], card)
    assert (step.kind, step.by, step.mechanic) == (StepKind.SETTLED, place[2], card.lead_mechanic)


def test_settle_23_only_an_open_card_is_settled(place):
    card = settled(place, filled_card(place))

    with pytest.raises(ValueError), transaction.atomic():
        end_as_settled(lock_job_card(place[0], place[1], card.pk), place[2])
    assert JobCardStep.objects.filter(job_card=card, kind=StepKind.SETTLED).count() == 1


def test_settle_27_a_change_that_reaches_a_settled_card_saves_nothing(place):
    card = settled(place, filled_card(place))

    with pytest.raises(ValidationError) as refused:
        change(place, card, saved_lines=[(card.job_lines.get().pk, {"done": False})])

    assert refused.value.messages == ["This job card is settled, so nothing was saved."]
    assert card.job_lines.get().done


def test_settle_37_a_settled_card_is_never_cancelled(place):
    card = settled(place, filled_card(place))

    cancel_job_card(place[0], place[1], card.pk, place[2], "By mistake")

    card.refresh_from_db()
    assert (card.status, card.cancel_reason) == (JobCardStatus.SETTLED, "")
