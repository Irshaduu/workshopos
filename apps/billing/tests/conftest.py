"""What the billing tests share."""

import uuid
from datetime import timedelta
from decimal import Decimal
from itertools import count

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.billing.models import Bill, Payment
from apps.billing.selectors import BOXES, bill_figures, bill_sheet
from apps.billing.services import cancel_bill, change_payments, settle_bill
from apps.jobs.models import JobLine
from apps.jobs.selectors import job_card as read_card
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.workshops.models import Branch

#: A VIN for each card's car, each its own, because a workshop has one car for a VIN.
VINS = (f"WBA8E9C50GK{number:06}" for number in count(1))


class Place:
    """A workshop, its first branch, and who acts there: a new workshop, or one given."""

    def __init__(self, role, workshop=None):
        member = MembershipFactory(role=role, **({"workshop": workshop} if workshop else {}))
        self.workshop = member.workshop
        self.branch = Branch.objects.for_workshop(self.workshop).first()
        self.by = member.user

    def card(self, labour="43000", **more):
        """An open job card worth `labour`, the amount of its one done job, with a lead mechanic and
        its car's VIN, so it has nothing left to fill but its mileage and its concerns."""
        if "car" not in more:
            more.setdefault("car__vin", next(VINS))
        card = JobCardFactory(
            workshop=self.workshop,
            branch=more.pop("branch", self.branch),
            lead_mechanic=StaffMemberFactory(workshop=self.workshop),
            mileage=more.pop("mileage", 45230),
            **more,
        )
        JobLineFactory(
            workshop=self.workshop,
            job_card=card,
            text="Clutch plate replaced",
            done=True,
            amount=Decimal(labour),
        )
        return card

    def concern(self, card, **more):
        return ConcernFactory(workshop=self.workshop, job_card=card, **more)

    def sheet_of(self, job_card):
        """The card's bill as its page shows it now."""
        card = read_card(self.workshop, job_card.branch, job_card.pk)
        return bill_sheet(self.workshop, job_card.branch, card)

    def settle(self, job_card, seen=None, key=None, paid_on=None, cancels_seen=None, **payments):
        """Settles through the service, as the settle box does, with Cash 40000 unless told.
        Each payment is named by its method, like cash="20000". The box shows the bill as it is
        now, unless told the stamp of another (SETTLE-75), and it knew of the card's cancelled
        bills, as one opened now does, unless told (SETTLE-63)."""
        payments = {method: Decimal(amount) for method, amount in payments.items()} or {
            "cash": Decimal("40000")
        }
        if cancels_seen is None:
            cancels_seen = Bill.objects.filter(job_card=job_card).cancelled().count()
        return settle_bill(
            self.workshop,
            job_card.branch,
            job_card.pk,
            key or uuid.uuid7(),
            self.by,
            paid_on=paid_on or timezone.localdate(),
            payments=payments,
            seen=self.sheet_of(job_card).stamp if seen is None else seen,
            cancels_seen=cancels_seen,
        )

    def bill_of(self, job_card):
        """The card's bill that is not cancelled."""
        return Bill.objects.for_workshop(self.workshop).not_cancelled().get(job_card=job_card)

    def change(
        self,
        job_card,
        reason="UPI was part of it",
        opening=None,
        paid_on=None,
        key=None,
        bill_key=None,
        **payments,
    ):
        """Changes the card's settled bill through the service, as the change box does: with a
        new change key, and with the bill as saved for what the box opened with, and its key,
        unless told. Each payment is named by its method, like upi="2000"; a method not named
        is left empty."""
        bill = self.bill_of(job_card)
        saved = bill_figures(self.workshop, bill)
        return change_payments(
            self.workshop,
            job_card.branch,
            job_card.pk,
            key or uuid.uuid7(),
            self.by,
            bill_key=bill.pk if bill_key is None else bill_key,
            paid_on=saved["paid_on"] if paid_on is None else paid_on,
            payments={method: Decimal(amount) for method, amount in payments.items()},
            opening={box: saved[box] for box in BOXES} if opening is None else opening,
            reason=reason,
        )

    def cancel(self, job_card, reason="Settled the wrong car", bill=None):
        """Cancels the card's bill through the service, as the cancel question does: the bill
        that is not cancelled, unless told. It answers with the bill and whether it changed."""
        bill = bill or self.bill_of(job_card)
        return cancel_bill(
            self.workshop, job_card.branch, job_card.pk, bill.pk, self.by, reason=reason
        )


def makes_it(card, amount):
    """Someone else makes the amount of the card's jobs this one, meanwhile."""
    JobLine.objects.filter(job_card=card).update(amount=Decimal(amount))


def refused(send):
    """The words of each box a settle or a change was refused for; nothing is saved."""
    with pytest.raises(ValidationError) as caught:
        send()
    return (
        caught.value.message_dict if hasattr(caught.value, "error_dict") else caught.value.messages
    )


def payments(bill):
    """A bill's payments as saved, by method."""
    return {payment.method: payment.amount for payment in Payment.objects.filter(bill=bill)}


def changes(place):
    """The changes kept in this place's workshop."""
    return Change.objects.for_workshop(place.workshop)


def settled(place, **payments):
    """A card worth 43,000, settled today with these payments (Cash 40,000 unless told)."""
    card = place.card(labour="43000")
    place.settle(card, **payments)
    return card


def settled_by_an_owner_for(office, days_ago):
    """A card of Office's workshop that its owner settled just now, for a day so many days back."""
    owner = Place(Role.OWNER, workshop=office.workshop)
    today = timezone.localdate()
    card = office.card(labour="43000", admitted_date=today - timedelta(days=30))
    owner.settle(card, paid_on=today - timedelta(days=days_ago))
    return owner, card


def settled_hours_ago(card, hours):
    """As if the card's bill was settled that many hours ago, for the edit window."""
    Bill.objects.filter(job_card=card).update(settled_at=timezone.now() - timedelta(hours=hours))


@pytest.fixture
def office(db):
    return Place(Role.OFFICE)


@pytest.fixture
def owner(db):
    return Place(Role.OWNER)
