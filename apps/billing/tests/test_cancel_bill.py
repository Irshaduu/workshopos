"""Cancel bill and the sales register (docs/rules/settle-bill.md: SETTLE-56 to SETTLE-70), at
the service (apps/billing/services.py) and the selectors. The jobs half, a settled card back on
the Completed list, is in apps/jobs/tests/test_completed.py; Paid bills and the discount audit
in their own tests; the page's wiring in test_cancel_bill_page.py; who may open the page in
tests/test_permissions.py."""

import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps as django_apps
from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.audit.services import PastTheWindow
from apps.audit.tests.factories import AuditSettingsFactory
from apps.billing.models import Bill, BillCounter
from apps.billing.selectors import (
    BOXES,
    bill_figures,
    bill_of,
    cancelled_bills_of,
)
from apps.billing.services import (
    BillCancelled,
    cancel_bill,
    change_payments,
)
from apps.billing.tests.conftest import (
    Place,
    changes,
    payments,
    refused,
    settled,
    settled_by_an_owner_for,
    settled_hours_ago,
)
from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.models import JobCard, JobCardStatus, StepKind
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


def fresh(card):
    return JobCard.objects.get(pk=card.pk)


def bills_of(card):
    """Every bill of a card, cancelled or not, oldest first."""
    return list(Bill.objects.filter(job_card=card).order_by("settled_at"))


# What a cancel keeps, and what it does (SETTLE-57 to SETTLE-59).


def test_settle_57_a_cancelled_bill_keeps_its_number_and_every_figure(office):
    card = settled(office, cash="20000", upi="20000")
    bill = office.bill_of(card)
    kept = (
        bill.number,
        bill.date,
        bill.discount,
        bill.settled_at,
        bill.settled_by_id,
        bill.customer_name,
        bill.brand,
        bill.car_model,
    )

    cancelled, changed = office.cancel(card, reason="  Settled   the wrong car ")

    cancelled.refresh_from_db()
    assert changed
    assert (
        cancelled.number,
        cancelled.date,
        cancelled.discount,
        cancelled.settled_at,
        cancelled.settled_by_id,
        cancelled.customer_name,
        cancelled.brand,
        cancelled.car_model,
    ) == kept
    assert payments(cancelled) == {"cash": Decimal("20000.00"), "upi": Decimal("20000.00")}
    assert cancelled.is_cancelled
    assert cancelled.cancelled_by == office.by
    assert cancelled.cancel_reason == "Settled the wrong car"
    assert timezone.now() - cancelled.cancelled_at < timedelta(minutes=1)


def test_settle_59_its_job_card_goes_back_to_the_completed_list(office):
    card = settled(office)

    office.cancel(card)

    back = fresh(card)
    assert back.status == JobCardStatus.COMPLETED
    assert back.steps.last().kind == StepKind.BILL_CANCELLED
    assert bill_of(office.workshop, office.branch, back) is None


def test_settle_59_settled_again_the_card_gets_a_new_bill_with_the_next_number(office):
    card = settled(office)
    first = office.bill_of(card)
    office.cancel(card)

    again = office.settle(fresh(card), cash="43000")

    assert again.pk != first.pk
    assert int(again.number[-4:]) == int(first.number[-4:]) + 1
    assert bills_of(card) == [first, again]
    assert office.bill_of(card) == again
    assert fresh(card).is_settled


def test_settle_59_a_card_settled_again_can_be_cancelled_again(office):
    card = settled(office)
    office.cancel(card)
    office.settle(fresh(card), cash="43000")

    office.cancel(fresh(card), reason="Settled before the customer paid")

    assert [bill.is_cancelled for bill in bills_of(card)] == [True, True]
    assert fresh(card).is_completed


# Who may cancel, and when (SETTLE-60).


def test_settle_60_office_may_cancel_within_the_edit_window(office):
    card = settled(office)
    settled_hours_ago(card, 23)

    _bill, changed = office.cancel(card)

    assert changed


def test_settle_60_office_past_the_edit_window_is_refused_and_nothing_changes(office):
    card = settled(office)
    settled_hours_ago(card, 25)

    with pytest.raises(PastTheWindow) as late:
        office.cancel(card)

    assert "Ask an owner" in late.value.words
    assert not office.bill_of(card).is_cancelled
    assert fresh(card).is_settled


def test_settle_60_an_owner_may_cancel_at_any_time(owner):
    card = settled(owner)
    settled_hours_ago(card, 24 * 400)

    _bill, changed = owner.cancel(card)

    assert changed


def test_settle_60_change_21_office_never_cancels_a_bill_of_a_day_it_may_not_settle_it_on_again(
    office,
):
    owner, card = settled_by_an_owner_for(office, 10)
    bill = office.bill_of(card)

    with pytest.raises(PastTheWindow) as too_far:
        office.cancel(card)

    assert too_far.value.words == (
        f"Dated {date_format(bill.date)}. Office can cancel a bill only up to 3 days back. "
        "Ask an owner."
    )
    assert not office.bill_of(card).is_cancelled
    assert fresh(card).is_settled
    # Only its payments keep the day, so Office may still change those (CHANGE-21).
    _bill, change = office.change(card, cash="39000")
    assert change.moved
    assert owner.cancel(card)[1]


def test_settle_60_change_21_office_cancels_a_bill_of_the_last_day_it_may_settle_on(office):
    _owner, card = settled_by_an_owner_for(office, 3)

    assert office.cancel(card)[1]
    # And so it settles the card again on that day.
    day = timezone.localdate() - timedelta(days=3)
    assert office.settle(fresh(card), paid_on=day).date == day


def test_settle_60_change_18_the_days_are_the_workshops_own(office):
    AuditSettingsFactory(workshop=office.workshop, back_date_days=1)
    _owner, card = settled_by_an_owner_for(office, 2)

    with pytest.raises(PastTheWindow, match="Office can cancel a bill only up to 1 day back."):
        office.cancel(card)


def test_settle_60_office_past_the_window_and_the_days_reads_the_window(office):
    """One reason is enough, and the window holds for Change payments too."""
    _owner, card = settled_by_an_owner_for(office, 10)
    settled_hours_ago(card, 30)

    with pytest.raises(PastTheWindow, match="^Settled 30 hours ago."):
        office.cancel(card)


# The reason, and sends that come again or late (SETTLE-61 to SETTLE-63).


def test_settle_61_a_cancel_needs_a_reason(office):
    card = settled(office)

    assert refused(lambda: office.cancel(card, reason="   ")) == {
        "reason": ["Type why this bill is cancelled."]
    }
    assert not office.bill_of(card).is_cancelled
    assert fresh(card).is_settled


def test_settle_62_a_cancel_sent_again_changes_nothing(office):
    card = settled(office)
    bill = office.bill_of(card)
    office.cancel(card, reason="Wrong car")

    again, changed = office.cancel(card, reason="Another reason", bill=bill)

    again.refresh_from_db()
    assert not changed
    assert again.cancel_reason == "Wrong car"
    assert list(fresh(card).steps.filter(kind=StepKind.BILL_CANCELLED)) == [
        fresh(card).steps.last()
    ]


def test_settle_62_a_late_cancel_never_cancels_the_bill_made_after_it(office):
    card = settled(office)
    first = office.bill_of(card)
    office.cancel(card)
    again = office.settle(fresh(card), cash="43000")

    _bill, changed = office.cancel(fresh(card), bill=first)

    again.refresh_from_db()
    assert not changed
    assert not again.is_cancelled
    assert fresh(card).is_settled


def test_settle_62_a_bill_of_another_card_is_never_cancelled(office):
    one = settled(office)
    two = settled(office)

    with pytest.raises(Http404):
        cancel_bill(
            office.workshop, office.branch, one.pk, office.bill_of(two).pk, office.by, reason="x"
        )

    assert not office.bill_of(two).is_cancelled
    assert fresh(one).is_settled


def test_settle_63_an_old_settle_box_sent_after_the_cancel_settles_nothing(office):
    card = office.card()
    key = uuid.uuid7()
    first = office.settle(card, key=key)
    office.cancel(card)

    with pytest.raises(BillCancelled) as gone:
        office.settle(fresh(card), key=key)

    assert gone.value.bill == first
    assert bills_of(card) == [first]
    assert fresh(card).is_completed


def test_settle_63_a_box_opened_before_a_cancel_settles_nothing_whatever_its_key(office):
    card = settled(office)
    first = office.bill_of(card)
    office.cancel(card)

    # A box opened before the cancel, even before the first settle, knew of no cancelled bill.
    with pytest.raises(BillCancelled) as gone:
        office.settle(fresh(card), cancels_seen=0)

    assert gone.value.bill == first
    assert bills_of(card) == [first]
    assert fresh(card).is_completed


def test_settle_63_a_box_opened_after_the_cancel_settles(office):
    card = settled(office)
    office.cancel(card)

    again = office.settle(fresh(card), cancels_seen=1)

    assert not again.is_cancelled
    assert fresh(card).is_settled


def test_settle_63_an_old_change_box_changes_nothing_even_on_a_new_bill_with_the_same_figures(
    office,
):
    card = settled(office, cash="40000")
    first = office.bill_of(card)
    office.cancel(card)
    # Settled again with the same payment and date: the old box's opening values match it.
    again = office.settle(fresh(card), cash="40000")

    with pytest.raises(BillCancelled) as gone:
        office.change(fresh(card), bill_key=first.pk, upi="40000")

    assert gone.value.bill == first
    assert payments(again) == {"cash": Decimal("40000.00")}
    assert not changes(office).exists()


def test_settle_63_an_old_change_box_changes_nothing_while_the_card_waits(office):
    card = settled(office, cash="40000")
    first = office.bill_of(card)
    opened = bill_figures(office.workshop, first)
    office.cancel(card)

    with pytest.raises(BillCancelled):
        change_payments(
            office.workshop,
            office.branch,
            card.pk,
            uuid.uuid7(),
            office.by,
            bill_key=first.pk,
            paid_on=first.date,
            payments={"upi": Decimal("40000")},
            opening={box: opened[box] for box in BOXES},
            reason="UPI, not cash",
        )

    assert payments(first) == {"cash": Decimal("40000.00")}
    assert not changes(office).exists()


@pytest.mark.django_db(transaction=True)
def test_settle_63_a_change_sent_at_the_moment_of_the_cancel_waits_then_saves_nothing():
    place = Place(Role.OFFICE)
    card = settled(place, cash="40000")
    bill = place.bill_of(card)
    found = []

    def change_it():
        try:
            found.append(place.change(card, bill_key=bill.pk, upi="40000"))
        except BillCancelled as gone:
            found.append(gone)
        finally:
            connection.close()

    # The test cancels under the card's lock; the change, sent at that moment, waits for it.
    thread = threading.Thread(target=change_it)
    with transaction.atomic():
        cancel_bill(place.workshop, place.branch, card.pk, bill.pk, place.by, reason="Wrong car")
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert [type(answer).__name__ for answer in found] == ["BillCancelled"]
    assert payments(bill) == {"cash": Decimal("40000.00")}
    assert not changes(place).exists()


# What a cancel keeps, and the total it had (SETTLE-64, SETTLE-65).


def test_settle_64_a_cancel_keeps_nothing_in_the_change_history(office):
    card = settled(office)

    office.cancel(card)

    assert not changes(office).exists()


def test_settle_64_the_changes_kept_before_a_cancel_stay(office):
    card = settled(office, cash="40000")
    office.change(card, cash="30000", upi="10000")

    office.cancel(card)

    assert changes(office).count() == 1


def test_settle_65_a_cancelled_bill_keeps_its_total_when_its_card_changes(office):
    card = settled(office, cash="40000")
    office.cancel(card)

    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("50000"))

    (row,) = cancelled_bills_of(office.workshop, office.branch, card)
    assert (row.bill.total, row.bill.discount, row.bill.net) == (
        Decimal("43000.00"),
        Decimal("3000.00"),
        Decimal("40000.00"),
    )
    assert [payment.method for payment in row.payments] == ["cash"]


def test_settle_66_a_cards_cancelled_bills_come_newest_first_with_who_cancelled_each(office):
    card = settled(office)
    first = office.bill_of(card)
    office.cancel(card, reason="Wrong car")
    office.settle(fresh(card), cash="43000")
    second = office.bill_of(card)
    office.cancel(fresh(card), reason="Before the customer paid")

    rows = cancelled_bills_of(office.workshop, office.branch, card)

    assert [row.bill for row in rows] == [second, first]
    assert [row.bill.cancelled_by for row in rows] == [office.by, office.by]


def test_settle_66_another_branchs_cancelled_bill_is_never_read(office):
    card = settled(office)
    office.cancel(card)

    assert cancelled_bills_of(office.workshop, BranchFactory(workshop=office.workshop), card) == []


# The sales register (SETTLE-68 to SETTLE-70).


def test_settle_68_70_a_branchs_one_series_has_no_gap_after_settles_and_cancels(office):
    cards = [settled(office) for _ in range(3)]
    office.cancel(cards[1])
    office.settle(fresh(cards[1]), cash="43000")
    office.cancel(cards[0])
    office.cancel(fresh(cards[1]))

    numbers = sorted(
        int(number[-4:])
        for number in Bill.objects.for_workshop(office.workshop).values_list("number", flat=True)
    )
    counter = BillCounter.objects.for_workshop(office.workshop).get()
    assert numbers == list(range(1, counter.last_number + 1))
    assert counter.last_number == 4


# The plate it printed, and the migration that brings Cancel bill (SETTLE-34, SETTLE-57).


def test_settle_34_a_bill_keeps_the_plate_it_printed_when_its_card_changes_after_a_cancel(
    office,
):
    card = settled(office)
    bill = office.bill_of(card)
    printed = card.plate
    office.cancel(card)

    JobCard.objects.filter(pk=card.pk).update(plate="KL99ZZ9999")

    bill.refresh_from_db()
    assert bill.plate == printed


def migration_0003():
    return import_module("apps.billing.migrations.0003_cancel_bill")


def test_settle_34_each_bill_saved_before_takes_its_job_cards_plate(office):
    card = settled(office)
    Bill.objects.filter(job_card=card).update(plate="")

    migration_0003().keep_each_bills_plate(django_apps, None)

    assert office.bill_of(card).plate == card.plate


def test_settle_57_the_migration_is_never_undone_while_a_bill_is_cancelled(office):
    card = settled(office)
    # Nothing is cancelled yet: the undo may go on.
    migration_0003().refuse_while_a_bill_is_cancelled(django_apps, None)
    office.cancel(card)

    with pytest.raises(RuntimeError, match="cannot be undone"):
        migration_0003().refuse_while_a_bill_is_cancelled(django_apps, None)
