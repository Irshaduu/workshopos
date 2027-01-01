"""No charge at its services: ending a job card as No charge, and an owner's undo
(apps/jobs/services.py, docs/rules/no-charge.md). The pages are in test_no_charge_pages.py; who
may open them, in tests/test_permissions.py; a No charge card on no list of bills, in
apps/billing/tests/test_paid_bills.py."""

import threading
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction

from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.models import HoldReason, JobCardStatus, StepKind
from apps.jobs.selectors import before_no_charge, completed_list_for, floor, no_charge_step
from apps.jobs.services import (
    JobsChanged,
    cancel_job_card,
    end_as_no_charge,
    end_as_settled,
    lock_job_card,
    mark_completed,
    put_on_hold,
    undo_no_charge,
)
from apps.jobs.tests.cards import change, end_free, fresh, make
from apps.staff.tests.factories import StaffMemberFactory

pytestmark = pytest.mark.django_db

REASON = "Free check, normal for this model"


def no_charge(place, card, reason=REASON):
    return end_free(place, card, reason)


def undo(place, card):
    workshop, branch, by = place
    return undo_no_charge(workshop, branch, card.pk, by)


def complete(place, card):
    workshop, branch, by = place
    return mark_completed(workshop, branch, card.pk, by)


def settle(place, card):
    """What billing does at a settle: the card locked first, then ended (SETTLE-25)."""
    workshop, branch, by = place
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)


def cancel(place, card):
    workshop, branch, by = place
    return cancel_job_card(workshop, branch, card.pk, by, "Made by mistake")


def kinds(card):
    return [step.kind for step in fresh(card).steps.all()]


def refused(act):
    with pytest.raises(ValidationError) as error:
        act()
    return error.value.messages


# No charge.


def test_nocharge_1_a_card_ends_as_no_charge_and_keeps_its_number_and_everything_on_it(place):
    card = make(
        place,
        concerns=[{"text": "Coolant leak at the hose"}],
        job_lines=[{"text": "Coolant hose replacement"}],
        note="Customer will think about it",
    )

    ended, changed = no_charge(place, card)

    assert changed
    card = fresh(card)
    assert card.status == JobCardStatus.NO_CHARGE
    assert card.has_ended
    assert card.has_no_bill
    assert card.number == ended.number
    assert card.note == "Customer will think about it"
    assert [row.text for row in card.concerns.all()] == ["Coolant leak at the hose"]
    assert [row.text for row in card.job_lines.all()] == ["Coolant hose replacement"]


@pytest.mark.parametrize("completed_first", [False, True])
def test_nocharge_1_it_leaves_the_live_board_and_the_completed_list(place, completed_first):
    workshop, branch, _by = place
    card = make(place)
    if completed_first:
        complete(place, card)

    no_charge(place, card)

    assert card.pk not in [row.pk for row in floor(workshop, branch)]
    assert card.pk not in [row.pk for row in completed_list_for(workshop, branch).cards]


def test_nocharge_1_its_car_is_free_at_once_for_a_new_card(place):
    card = make(place, plate="KL10AA1000")
    no_charge(place, card)

    newer = make(place, plate="KL10AA1000")

    assert newer.car == card.car
    assert newer.is_open


def test_nocharge_7_nothing_on_a_no_charge_card_is_saved_any_more(place):
    card = make(place)
    no_charge(place, card)

    assert refused(lambda: change(place, card, changes={"note": "Typed later"})) == [
        "This job card ended as No charge, so nothing was saved."
    ]
    assert refused(lambda: complete(place, card)) == [
        "This job card ended as No charge, so nothing was saved."
    ]
    cancel(place, card)
    card = fresh(card)
    assert card.is_no_charge
    assert card.note == ""


def test_nocharge_5_its_step_keeps_the_reason_tidied(place):
    workshop, _branch, _by = place
    card = make(place)

    no_charge(place, card, reason="  Free check,   charge 1,000 on the next visit ")

    step = no_charge_step(workshop, fresh(card))
    assert step.reason == "Free check, charge 1,000 on the next visit"


def test_nocharge_5_a_blank_reason_is_refused_and_nothing_changes(place):
    """The page refuses it first; the service refuses it too, so a send that the page let
    through, like one whose card was priced at its first read, never saves a step with no
    reason."""
    card = make(place)

    assert refused(lambda: no_charge(place, card, reason="   ")) == [
        "Type why the customer pays nothing."
    ]

    card = fresh(card)
    assert card.is_open
    assert kinds(card) == [StepKind.CAR_IN]


def test_nocharge_6_an_open_card_is_completed_first_and_both_steps_keep_who_and_the_mechanic(
    place,
):
    workshop, _branch, by = place
    mechanic = StaffMemberFactory(workshop=workshop)
    card = make(place, lead_mechanic=mechanic)

    no_charge(place, card)

    steps = list(fresh(card).steps.all())[-2:]
    assert [(step.kind, step.by, step.mechanic) for step in steps] == [
        (StepKind.COMPLETED, by, mechanic),
        (StepKind.NO_CHARGE, by, mechanic),
    ]


def test_nocharge_6_a_completed_card_gets_no_second_completed_step(place):
    card = make(place)
    complete(place, card)

    no_charge(place, card)

    assert kinds(card).count(StepKind.COMPLETED) == 1
    assert kinds(card)[-1] == StepKind.NO_CHARGE


def test_nocharge_6_a_card_on_hold_ends_its_hold_with_its_off_hold_step(place):
    workshop, branch, by = place
    card = make(place)
    put_on_hold(workshop, branch, card.pk, by, hold=HoldReason.PARTS)

    no_charge(place, card)

    card = fresh(card)
    assert (card.hold, card.hold_note) == ("", "")
    assert kinds(card)[-4:] == [
        StepKind.ON_HOLD,
        StepKind.OFF_HOLD,
        StepKind.COMPLETED,
        StepKind.NO_CHARGE,
    ]


def test_nocharge_9_its_jobs_keep_their_ticks(place):
    card = make(
        place,
        job_lines=[
            {"text": "Scanner check", "done": True},
            {"text": "Coolant hose replacement"},
        ],
    )

    no_charge(place, card)

    assert [(row.text, row.done) for row in fresh(card).job_lines.all()] == [
        ("Scanner check", True),
        ("Coolant hose replacement", False),
    ]


# Undo No charge.


def test_nocharge_11_an_undo_puts_the_card_back_on_the_completed_list(place):
    workshop, branch, by = place
    mechanic = StaffMemberFactory(workshop=workshop)
    card = make(place, lead_mechanic=mechanic)
    no_charge(place, card)

    undone, changed = undo(place, card)

    assert changed
    card = fresh(card)
    assert card.is_completed
    assert not card.has_ended
    assert card.pk in [row.pk for row in completed_list_for(workshop, branch).cards]
    last = card.steps.order_by("-id").first()
    assert (last.kind, last.by, last.mechanic) == (StepKind.NO_CHARGE_UNDONE, by, mechanic)


def test_nocharge_11_the_reason_stays_on_its_step_after_an_undo(place):
    workshop, _branch, _by = place
    card = make(place)
    no_charge(place, card)

    undo(place, card)

    assert no_charge_step(workshop, fresh(card)).reason == REASON


def test_nocharge_11_a_card_undone_can_be_changed_and_settled(place):
    card = make(place)
    no_charge(place, card)
    undo(place, card)

    change(place, card, changes={"note": "The customer pays after all"})
    settle(place, card)

    assert fresh(card).is_settled


# Saving once, and what is refused.


def test_nocharge_13_a_card_already_no_charge_changes_nothing(place):
    workshop, _branch, _by = place
    card = make(place)
    no_charge(place, card)

    _ended, changed = no_charge(place, card, reason="Another reason")

    assert not changed
    assert kinds(card).count(StepKind.NO_CHARGE) == 1
    assert no_charge_step(workshop, fresh(card)).reason == REASON


@pytest.mark.parametrize(
    ("end", "words"),
    [
        (settle, "This job card is settled, so nothing was saved."),
        (cancel, "This job card is cancelled, so nothing was saved."),
    ],
)
def test_nocharge_13_a_settled_or_cancelled_card_never_ends_as_no_charge(place, end, words):
    card = make(place)
    end(place, card)
    before = kinds(card)

    assert refused(lambda: no_charge(place, card)) == [words]

    assert kinds(card) == before


def test_nocharge_13_a_card_that_comes_to_more_than_0_is_refused_naming_its_total(place):
    card = make(place, job_lines=[{"text": "Scanning", "done": True, "amount": Decimal("1500")}])

    assert refused(lambda: no_charge(place, card)) == [
        f"{card.number} comes to 1,500.00, so it cannot end as No charge. Take the price off "
        "first, or settle its bill."
    ]

    card = fresh(card)
    assert card.is_open
    assert StepKind.NO_CHARGE not in kinds(card)


def test_nocharge_13_an_undo_of_a_card_already_back_on_the_list_changes_nothing(place):
    card = make(place)
    no_charge(place, card)
    undo(place, card)

    _undone, changed = undo(place, card)

    assert not changed
    assert kinds(card).count(StepKind.NO_CHARGE_UNDONE) == 1


@pytest.mark.parametrize("end", [None, settle, cancel])
def test_nocharge_13_an_undo_of_a_card_that_is_not_no_charge_is_refused(place, end):
    card = make(place)
    if end is not None:
        end(place, card)
    before = (fresh(card).status, kinds(card))

    assert refused(lambda: undo(place, card)) == [
        f"{card.number} is not No charge now, so nothing changed."
    ]

    assert (fresh(card).status, kinds(card)) == before


@pytest.mark.parametrize(
    "meanwhile",
    [
        pytest.param({"saved": {"done": True}}, id="a job was ticked done"),
        pytest.param({"new": {"text": "Coolant hose", "done": True}}, id="a done job was added"),
        pytest.param({"saved": {"amount": Decimal("1500")}}, id="a job got its price"),
    ],
)
def test_nocharge_13_a_card_whose_jobs_changed_since_the_question_is_asked_again(place, meanwhile):
    """Office's page stood open while the work went on, so its question was about less."""
    workshop, branch, by = place
    card = make(place, job_lines=[{"text": "Scanning"}])
    scanning = card.job_lines.get()
    seen = before_no_charge(workshop, card).stamp
    saved = [(scanning.pk, meanwhile["saved"])] if "saved" in meanwhile else []
    new = [meanwhile["new"]] if "new" in meanwhile else []
    change(place, card, saved_lines=saved, new_lines=new)

    with pytest.raises(JobsChanged):
        end_as_no_charge(workshop, branch, card.pk, by, REASON, seen=seen)

    assert fresh(card).is_open
    assert StepKind.NO_CHARGE not in kinds(card)
    # Asked on what is true now, it ends.
    _ended, changed = no_charge(place, card)
    assert changed


def test_nocharge_13_a_send_that_does_not_say_what_it_saw_saves_nothing(place):
    workshop, branch, by = place
    card = make(place)

    with pytest.raises(JobsChanged):
        end_as_no_charge(workshop, branch, card.pk, by, REASON, seen="")

    assert fresh(card).is_open


@pytest.mark.django_db(transaction=True)
def test_nocharge_13_a_no_charge_that_waits_for_a_settle_finds_the_card_ended(place):
    """No charge read nothing before the settle's lock, so it sees the card as the settle left
    it, like a job card left open while Office settles its bill (SETTLE-25)."""
    workshop, branch, by = place
    card = make(place)
    words = []

    def end_it():
        try:
            no_charge(place, card)
        except ValidationError as error:
            words.append(error.messages)
        finally:
            connection.close()

    thread = threading.Thread(target=end_it)
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert words == [["This job card is settled, so nothing was saved."]]
    assert StepKind.NO_CHARGE not in kinds(card)


def test_job_39_no_charge_and_its_undo_are_steps_of_the_card(place):
    card = make(place)

    no_charge(place, card)
    undo(place, card)
    no_charge(place, card, reason="Free check after all")

    assert kinds(card) == [
        StepKind.CAR_IN,
        StepKind.COMPLETED,
        StepKind.NO_CHARGE,
        StepKind.NO_CHARGE_UNDONE,
        StepKind.NO_CHARGE,
    ]
