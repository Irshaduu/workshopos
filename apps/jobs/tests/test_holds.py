"""A car on hold and the card's last change, at their services (apps/jobs/services.py,
docs/rules/live-board.md: BOARD-3 and BOARD-19 to BOARD-28). What PostgreSQL itself holds is in
test_models.py; the board's pages are in test_pages.py."""

import threading

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404

from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.models import ConcernStatus, HoldReason, StepKind
from apps.jobs.services import (
    cancel_job_card,
    end_as_settled,
    lock_job_card,
    put_on_hold,
    take_off_hold,
)
from apps.jobs.tests.cards import change, fresh, make
from apps.jobs.tests.factories import JobCardFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

HOLD_STEPS = (StepKind.ON_HOLD, StepKind.OFF_HOLD)


def hold(place, card, reason=HoldReason.PARTS, note=""):
    workshop, branch, by = place
    return put_on_hold(workshop, branch, card.pk, by, hold=reason, note=note)


def off(place, card):
    workshop, branch, by = place
    return take_off_hold(workshop, branch, card.pk, by)


def settle(place, card):
    """What billing does at a settle: the card locked first, then ended (SETTLE-25)."""
    workshop, branch, by = place
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)


def cancel(place, card):
    workshop, branch, by = place
    return cancel_job_card(workshop, branch, card.pk, by, "Customer left")


def hold_steps(card):
    """Each On hold and Off hold step of the card, oldest first, with what it keeps."""
    return [
        (step.kind, step.hold, step.hold_note) for step in card.steps.filter(kind__in=HOLD_STEPS)
    ]


def a_concern(status=ConcernStatus.PENDING):
    return {"text": "Oil leak at the sump", "status": status}


def working(row):
    return [(row.pk, {"status": ConcernStatus.WORKING})]


# Putting a car on hold.


def test_board_21_parts_holds_the_car_at_once_with_no_note(place):
    card = make(place)

    held, changed = hold(place, card, note="Typed by mistake")

    assert changed
    card = fresh(card)
    assert (card.hold, card.hold_note) == (HoldReason.PARTS, "")
    assert held.waits_for == "Parts"
    assert hold_steps(card) == [(StepKind.ON_HOLD, HoldReason.PARTS, "")]


def test_board_21_other_keeps_its_note_tidied(place):
    card = make(place)

    held, _changed = hold(place, card, HoldReason.OTHER, "  Customer   to approve the cost ")

    card = fresh(card)
    assert (card.hold, card.hold_note) == (HoldReason.OTHER, "Customer to approve the cost")
    assert held.waits_for == "Customer to approve the cost"
    assert hold_steps(card) == [
        (StepKind.ON_HOLD, HoldReason.OTHER, "Customer to approve the cost")
    ]


def test_board_2_a_card_on_hold_is_open_and_cannot_be_worked_on(place):
    card = make(place)
    assert card.can_be_worked_on

    hold(place, card)

    card = fresh(card)
    assert card.is_open
    assert card.is_on_hold
    assert not card.can_be_worked_on


def test_board_22_take_off_hold_ends_it_with_its_step(place):
    card = make(place)
    hold(place, card, HoldReason.OTHER, "Customer to approve the cost")

    _card, changed = off(place, card)

    assert changed
    card = fresh(card)
    assert (card.hold, card.hold_note) == ("", "")
    assert card.can_be_worked_on
    assert hold_steps(card)[-1] == (StepKind.OFF_HOLD, "", "")


# A send that finds the card as it already is, or ended.


def test_board_25_a_card_already_on_hold_changes_nothing_and_keeps_its_own_reason(place):
    card = make(place)
    hold(place, card)

    held, changed = hold(place, card, HoldReason.OTHER, "Customer to approve the cost")

    assert not changed
    assert held.waits_for == "Parts"
    assert (fresh(card).hold, fresh(card).hold_note) == (HoldReason.PARTS, "")
    assert len(hold_steps(card)) == 1


def test_board_25_a_card_not_on_hold_changes_nothing_when_taken_off(place):
    card = make(place)

    _card, changed = off(place, card)

    assert not changed
    assert hold_steps(card) == []


@pytest.mark.parametrize(
    ("end", "words"),
    [
        (settle, "This job card is settled, so nothing was saved."),
        (cancel, "This job card is cancelled, so nothing was saved."),
    ],
)
@pytest.mark.parametrize("act", [hold, off])
def test_board_25_an_ended_card_cannot_go_on_hold_or_come_off(place, end, words, act):
    card = make(place)
    end(place, card)

    with pytest.raises(ValidationError) as refused:
        act(place, card)

    assert refused.value.messages == [words]
    assert hold_steps(card) == []


@pytest.mark.django_db(transaction=True)
def test_board_25_a_hold_that_waits_for_a_settle_finds_the_card_ended(place):
    """The hold read nothing before the settle's lock, so it sees the card as the settle left
    it (SETTLE-25)."""
    workshop, branch, by = place
    card = make(place)
    refused = []

    def hold_it():
        try:
            put_on_hold(workshop, branch, card.pk, by, hold=HoldReason.PARTS)
        except ValidationError as error:
            refused.append(error.messages)
        finally:
            connection.close()

    thread = threading.Thread(target=hold_it)
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert refused == [["This job card is settled, so nothing was saved."]]
    assert not fresh(card).is_on_hold


@pytest.mark.parametrize("act", [hold, off])
def test_job_2_a_card_of_another_branch_or_workshop_is_not_found(place, act):
    workshop, _branch, _by = place
    there = JobCardFactory(workshop=workshop, branch=BranchFactory(workshop=workshop))
    theirs = JobCardFactory()

    for card in (there, theirs):
        with pytest.raises(Http404):
            act(place, card)

    assert hold_steps(there) == hold_steps(theirs) == []


# Starting a concern.


def test_board_24_a_save_that_starts_a_concern_takes_the_car_off_hold(place):
    card = make(place, concerns=[a_concern()])
    hold(place, card)

    change(place, card, saved_concerns=working(card.concerns.get()))

    card = fresh(card)
    assert card.can_be_worked_on
    assert [kind for kind, _hold, _note in hold_steps(card)] == list(HOLD_STEPS)


def test_board_24_a_new_concern_already_working_takes_it_off_hold_too(place):
    card = make(place)
    hold(place, card)

    change(place, card, new_concerns=[a_concern(ConcernStatus.WORKING)])

    assert fresh(card).can_be_worked_on


@pytest.mark.parametrize("before", [ConcernStatus.PENDING, ConcernStatus.WORKING])
def test_board_24_marking_a_concern_fixed_keeps_the_hold(place, before):
    """A small job is often fixed while a part is on the way."""
    card = make(place, concerns=[a_concern(before)])
    hold(place, card)

    change(place, card, saved_concerns=[(card.concerns.get().pk, {"status": ConcernStatus.FIXED})])

    assert fresh(card).is_on_hold


def test_board_24_a_save_that_starts_nothing_keeps_the_hold(place):
    card = make(place, concerns=[a_concern(ConcernStatus.WORKING)])
    hold(place, card)
    row = card.concerns.get()

    change(
        place,
        card,
        changes={"note": "Waiting for the gasket"},
        saved_concerns=[(row.pk, {"text": "Oil leak at the sump plug"})],
        new_lines=[{"text": "Sump plug cleaned"}],
    )
    # A repeat: the concern is Working already, so this starts nothing.
    change(place, card, saved_concerns=working(row))

    assert fresh(card).is_on_hold


def test_board_24_a_concern_started_on_a_card_not_on_hold_adds_no_hold_step(place):
    card = make(place, concerns=[a_concern()])

    change(place, card, saved_concerns=working(card.concerns.get()))

    assert hold_steps(card) == []


# Settling and cancelling.


def test_board_26_settling_a_card_on_hold_ends_its_hold_first(place):
    """A card still open is completed by its settle, and its hold ends first (COMPLETED-13)."""
    card = make(place)
    hold(place, card)

    settle(place, card)

    card = fresh(card)
    assert (card.is_settled, card.hold, card.hold_note) == (True, "", "")
    assert [step.kind for step in card.steps.all()][-4:] == [
        StepKind.ON_HOLD,
        StepKind.OFF_HOLD,
        StepKind.COMPLETED,
        StepKind.SETTLED,
    ]


def test_board_26_cancelling_a_card_on_hold_ends_its_hold_first(place):
    card = make(place)
    hold(place, card, HoldReason.OTHER, "Customer to approve the cost")

    cancel(place, card)

    card = fresh(card)
    assert (card.is_cancelled, card.hold, card.hold_note) == (True, "", "")
    assert [step.kind for step in card.steps.all()][-3:] == [
        StepKind.ON_HOLD,
        StepKind.OFF_HOLD,
        StepKind.CANCELLED,
    ]


@pytest.mark.parametrize("end", [settle, cancel])
def test_board_26_ending_a_card_not_on_hold_adds_no_hold_step(place, end):
    card = make(place)

    end(place, card)

    assert hold_steps(card) == []


# The history.


def test_board_28_an_on_hold_step_keeps_its_reason_as_it_was(place):
    card = make(place)
    hold(place, card, HoldReason.OTHER, "Customer to approve the cost")
    off(place, card)
    hold(place, card)

    assert hold_steps(card) == [
        (StepKind.ON_HOLD, HoldReason.OTHER, "Customer to approve the cost"),
        (StepKind.OFF_HOLD, "", ""),
        (StepKind.ON_HOLD, HoldReason.PARTS, ""),
    ]


def test_board_28_a_hold_step_keeps_who_acted_and_the_mechanic_at_that_moment(place):
    workshop, branch, by = place
    mechanic = StaffMemberFactory(workshop=workshop, branch=branch)
    card = make(place, lead_mechanic=mechanic)

    hold(place, card)

    step = fresh(card).steps.get(kind=StepKind.ON_HOLD)
    assert (step.by, step.mechanic) == (by, mechanic)


def agrees(card):
    """Whether the card's hold and its newest hold step agree (BOARD-28)."""
    card = fresh(card)
    newest = card.steps.filter(kind__in=HOLD_STEPS).last()
    if card.is_on_hold:
        return newest is not None and (newest.kind, newest.hold, newest.hold_note) == (
            StepKind.ON_HOLD,
            card.hold,
            card.hold_note,
        )
    return newest is None or newest.kind == StepKind.OFF_HOLD


def test_board_28_a_cards_hold_and_its_newest_hold_step_always_agree(place):
    card = make(place, concerns=[a_concern()])
    row = card.concerns.get()
    settled = make(place, plate="KL10AA1001")

    for act in (
        lambda: hold(place, card),
        lambda: hold(place, card, HoldReason.OTHER, "Customer to approve the cost"),
        lambda: off(place, card),
        lambda: off(place, card),
        lambda: hold(place, card, HoldReason.OTHER, "Customer to approve the cost"),
        lambda: change(place, card, saved_concerns=[(row.pk, {"status": ConcernStatus.FIXED})]),
        lambda: change(place, card, saved_concerns=working(row)),
        lambda: hold(place, card),
        lambda: cancel(place, card),
        lambda: hold(place, settled),
        lambda: settle(place, settled),
    ):
        act()
        assert agrees(card)
        assert agrees(settled)


# The card's last change.


def changed_at(card):
    return fresh(card).changed_at


def test_board_3_a_new_card_is_its_own_last_change(place):
    card = make(place)

    assert changed_at(card) is not None


@pytest.mark.parametrize(
    "what",
    [
        {"changes": {"note": "Customer waits"}},
        {"new_concerns": [{"text": "AC smell", "status": ConcernStatus.PENDING}]},
        {"new_lines": [{"text": "Oil changed"}]},
    ],
)
def test_board_3_a_save_that_changes_a_box_a_concern_or_a_job_moves_it(place, what):
    card = make(place)
    before = changed_at(card)

    change(place, card, **what)

    assert changed_at(card) > before


def test_board_3_a_concerns_status_moves_it(place):
    card = make(place, concerns=[a_concern()])
    before = changed_at(card)

    change(place, card, saved_concerns=working(card.concerns.get()))

    assert changed_at(card) > before


def test_board_3_a_save_that_changes_nothing_moves_nothing(place):
    card = make(place, concerns=[a_concern(ConcernStatus.WORKING)], job_lines=[{"text": "Oil"}])
    before = changed_at(card)

    change(place, card)
    # Repeats: the status and the words are already so, and the new rows are already there.
    change(
        place,
        card,
        saved_concerns=working(card.concerns.get()),
        new_concerns=[a_concern()],
        new_lines=[{"text": "Oil"}],
    )

    assert changed_at(card) == before


def test_board_3_a_hold_and_its_end_move_it_and_a_repeat_does_not(place):
    card = make(place)
    times = [changed_at(card)]

    hold(place, card)
    times.append(changed_at(card))
    hold(place, card)
    times.append(changed_at(card))
    off(place, card)
    times.append(changed_at(card))

    assert times[0] < times[1] == times[2] < times[3]
