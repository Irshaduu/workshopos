"""The Completed state, Mark Completed and Undo Completion at their services, and the Completed
list at its selector (apps/jobs/services.py, apps/jobs/selectors.py,
docs/rules/completed-list.md). The pages are in test_completed_pages.py; who may open them, in
tests/test_permissions.py."""

import threading
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.utils import timezone

from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs import services
from apps.jobs.models import (
    ConcernStatus,
    FollowUpClosed,
    HoldReason,
    JobCard,
    JobCardStatus,
    StepKind,
)
from apps.jobs.selectors import (
    COMPLETED_PAGE_SIZE,
    completed_list_for,
    floor,
    list_query,
)
from apps.jobs.services import (
    CarHasOpenCard,
    cancel_job_card,
    end_as_no_charge,
    end_as_settled,
    lock_job_card,
    mark_completed,
    put_on_hold,
    take_off_hold,
    undo_completion,
    undo_no_charge,
)
from apps.jobs.tests.cards import change, fresh, make, said
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.vehicles.tests.factories import CarFactory, CustomerFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db

COMPLETION_STEPS = (StepKind.COMPLETED, StepKind.COMPLETION_UNDONE)


def complete(place, card):
    workshop, branch, by = place
    return mark_completed(workshop, branch, card.pk, by)


def undo(place, card):
    workshop, branch, by = place
    return undo_completion(workshop, branch, card.pk, by)


def hold(place, card):
    workshop, branch, by = place
    return put_on_hold(workshop, branch, card.pk, by, hold=HoldReason.PARTS)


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
    return cancel_job_card(workshop, branch, card.pk, by, "Customer took the car away")


def kinds(card):
    return [step.kind for step in fresh(card).steps.all()]


# Completed.


def test_completed_1_marking_a_card_completed_takes_it_off_the_board(place):
    workshop, branch, _by = place
    card = make(place)

    done, changed = complete(place, card)

    assert changed
    card = fresh(card)
    assert card.is_completed
    assert not card.is_open
    assert not card.has_ended
    assert card not in floor(workshop, branch)
    assert kinds(card)[-1] == StepKind.COMPLETED


def test_completed_2_a_completed_card_frees_its_car_for_a_new_card(place):
    card = make(place, plate="KL10AA1000")
    complete(place, card)

    newer = make(place, plate="KL10AA1000")

    assert newer.car == card.car
    assert newer.is_open
    assert fresh(card).is_completed


def test_completed_3_completing_a_card_on_hold_ends_its_hold_first(place):
    card = make(place)
    hold(place, card)

    complete(place, card)

    card = fresh(card)
    assert (card.hold, card.hold_note) == ("", "")
    assert kinds(card)[-3:] == [StepKind.ON_HOLD, StepKind.OFF_HOLD, StepKind.COMPLETED]


@pytest.mark.parametrize("act", [hold, off])
def test_completed_3_a_completed_card_never_goes_on_hold_or_comes_off(place, act):
    card = make(place)
    complete(place, card)

    with pytest.raises(ValidationError) as refused:
        act(place, card)

    assert refused.value.messages == ["This job card is completed, so nothing was saved."]
    assert kinds(card)[-1] == StepKind.COMPLETED


def test_completed_3_postgresql_never_lets_a_completed_card_be_on_hold(place):
    card = make(place)
    complete(place, card)

    with pytest.raises(IntegrityError), transaction.atomic():
        JobCard.objects.filter(pk=card.pk).update(hold=HoldReason.PARTS)


def test_completed_4_a_completed_card_is_still_changed_and_stays_completed(place):
    card = make(place, concerns=[{"text": "Oil leak at the sump"}])
    row = card.concerns.get()
    complete(place, card)

    change(
        place,
        card,
        changes={"note": "Customer wants the old part back"},
        saved_concerns=[(row.pk, {"status": ConcernStatus.WORKING})],
        new_lines=[{"text": "Sump gasket replaced"}],
    )

    card = fresh(card)
    assert card.is_completed
    assert card.note == "Customer wants the old part back"
    assert card.job_lines.get().text == "Sump gasket replaced"
    assert card.concerns.get().status == ConcernStatus.WORKING
    # A concern started on it starts no hold step: it is never on hold (COMPLETED-3).
    assert StepKind.OFF_HOLD not in kinds(card)


def test_completed_4_a_completed_card_still_moves_to_the_right_car(place):
    card = make(place, plate="KL10AA1000")
    complete(place, card)
    other = make(place, plate="KL10AA2000")
    cancel(place, other)

    change(
        place,
        card,
        changes={"plate": "KL10AA2000"},
        answers=[said("move", "move", other.car)],
    )

    card = fresh(card)
    assert card.car == other.car
    assert card.plate == "KL10AA2000"
    assert card.is_completed


def test_completed_6_a_completed_card_can_be_cancelled(place):
    card = make(place)
    complete(place, card)

    cancel(place, card)

    card = fresh(card)
    assert card.is_cancelled
    assert kinds(card)[-2:] == [StepKind.COMPLETED, StepKind.CANCELLED]


# Mark Completed.


def test_completed_9_marking_completed_checks_nothing_first(place):
    """No mileage, no lead mechanic, no labour charge and a concern not fixed: it is still
    marked completed, because what is not filled is listed before settling (SETTLE-10)."""
    card = make(place, concerns=[{"text": "AC not cooling"}])

    _done, changed = complete(place, card)

    assert changed
    assert fresh(card).is_completed


def test_completed_11_a_card_already_completed_changes_nothing(place):
    card = make(place)
    complete(place, card)

    _done, changed = complete(place, card)

    assert not changed
    assert kinds(card).count(StepKind.COMPLETED) == 1


@pytest.mark.parametrize(
    ("end", "words"),
    [
        (settle, "This job card is settled, so nothing was saved."),
        (cancel, "This job card is cancelled, so nothing was saved."),
    ],
)
def test_completed_11_a_card_that_has_ended_is_never_completed(place, end, words):
    card = make(place)
    end(place, card)
    before = kinds(card)

    with pytest.raises(ValidationError) as refused:
        complete(place, card)

    assert refused.value.messages == [words]
    assert kinds(card) == before


@pytest.mark.django_db(transaction=True)
def test_completed_11_a_mark_that_waits_for_a_settle_finds_the_card_ended(place):
    """The mark read nothing before the settle's lock, so it sees the card as the settle left
    it, like a board left open while Office settles (SETTLE-25)."""
    workshop, branch, by = place
    card = make(place)
    refused = []

    def mark_it():
        try:
            mark_completed(workshop, branch, card.pk, by)
        except ValidationError as error:
            refused.append(error.messages)
        finally:
            connection.close()

    thread = threading.Thread(target=mark_it)
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert refused == [["This job card is settled, so nothing was saved."]]
    assert kinds(card).count(StepKind.COMPLETED) == 1


# Mark Completed from the job card's menu: what was typed is saved first (COMPLETED-12).


def complete_with(place, card, **typed):
    workshop, branch, by = place
    return mark_completed(workshop, branch, card.pk, by, typed={"changes": {}, **typed})


def test_completed_12_what_was_typed_is_saved_and_the_card_completed_in_one_step(place):
    card = make(place, concerns=[{"text": "Brake noise"}])
    row = card.concerns.get()

    done, changed = complete_with(
        place,
        card,
        changes={"note": "Customer collects on Friday"},
        saved_concerns=[(row.pk, {"status": ConcernStatus.FIXED})],
        new_lines=[{"text": "Brake pads replaced"}],
    )

    card = fresh(card)
    assert (changed, done, card.is_completed) == (True, card, True)
    assert card.note == "Customer collects on Friday"
    assert card.concerns.get().status == ConcernStatus.FIXED
    assert card.job_lines.get().text == "Brake pads replaced"
    assert kinds(card)[-1] == StepKind.COMPLETED


def test_completed_12_a_refused_row_saves_nothing_and_completes_nothing(place):
    card = make(place, concerns=[{"text": "Oil leak"}, {"text": "AC not cooling"}])
    second = card.concerns.get(text="AC not cooling")

    with pytest.raises(services.RowRefused):
        complete_with(
            place,
            card,
            saved_concerns=[(second.pk, {"text": "OIL LEAK"})],
            new_lines=[{"text": "Oil seal replaced"}],
        )

    card = fresh(card)
    assert card.is_open
    assert not card.job_lines.exists()
    assert StepKind.COMPLETED not in kinds(card)


def test_completed_12_a_question_completes_nothing_until_it_is_answered(place):
    card = make(place, plate="KL10AA1000")
    other = make(place, plate="KL10AA2000")
    cancel(place, other)

    with pytest.raises(services.Question):
        complete_with(place, card, changes={"plate": "KL10AA2000"})
    assert fresh(card).is_open

    complete_with(
        place, card, changes={"plate": "KL10AA2000"}, answers=[said("move", "move", other.car)]
    )
    card = fresh(card)
    assert (card.car, card.is_completed) == (other.car, True)


def test_completed_12_a_card_completed_meanwhile_still_keeps_what_was_typed(place):
    card = make(place)
    complete(place, card)

    done, changed = complete_with(place, card, changes={"note": "Wash it before delivery"})

    card = fresh(card)
    assert (changed, card.is_completed) == (False, True)
    assert card.note == "Wash it before delivery"
    assert kinds(card).count(StepKind.COMPLETED) == 1


def test_completed_13_settling_a_card_still_open_completes_it_first(place):
    card = make(place)

    settle(place, card)

    assert kinds(card)[-2:] == [StepKind.COMPLETED, StepKind.SETTLED]


def test_completed_13_settling_a_completed_card_adds_no_second_completed_step(place):
    card = make(place)
    complete(place, card)

    settle(place, card)

    assert fresh(card).is_settled
    assert kinds(card).count(StepKind.COMPLETED) == 1
    assert kinds(card)[-1] == StepKind.SETTLED


# Undo Completion.


def test_completed_16_undo_is_refused_while_the_car_has_another_open_card(place):
    card = make(place, plate="KL10AA1000")
    complete(place, card)
    newer = make(place, plate="KL10AA1000")

    with pytest.raises(CarHasOpenCard) as refused:
        undo(place, card)

    assert refused.value.card == newer
    assert fresh(card).is_completed
    assert kinds(card)[-1] == StepKind.COMPLETED

    # Once that card has ended, the undo goes through.
    cancel(place, newer)
    _undone, changed = undo(place, card)
    assert changed


def test_completed_16_an_open_card_made_in_the_same_moment_refuses_the_undo_too(place, monkeypatch):
    """The car had no open card when the undo looked, then another send made one: PostgreSQL
    refuses the second open card, and the undo names it (JOB-4)."""
    workshop, _branch, _by = place
    card = make(place)
    complete(place, card)
    newer = JobCardFactory(workshop=workshop, car=card.car)
    looked = []
    real = services.open_card_of

    def not_yet_the_first_time(*asked):
        looked.append(asked)
        return None if len(looked) == 1 else real(*asked)

    monkeypatch.setattr(services, "open_card_of", not_yet_the_first_time)

    with pytest.raises(CarHasOpenCard) as refused:
        undo(place, card)

    assert refused.value.card == newer
    assert fresh(card).is_completed


def test_completed_17_undo_puts_the_card_back_open_not_on_hold_on_top_of_the_board(place):
    workshop, branch, _by = place
    card = make(place, plate="KL10AA1000")
    hold(place, card)
    complete(place, card)
    make(place, plate="KL10AA1001")

    _undone, changed = undo(place, card)

    assert changed
    card = fresh(card)
    assert card.is_open
    assert not card.is_on_hold
    assert list(floor(workshop, branch))[0] == card
    assert kinds(card)[-1] == StepKind.COMPLETION_UNDONE


def test_completed_18_undo_of_a_card_already_open_changes_nothing(place):
    card = make(place)

    _card, changed = undo(place, card)

    assert not changed
    assert not set(kinds(card)) & set(COMPLETION_STEPS)


@pytest.mark.parametrize(
    ("end", "words"),
    [
        (settle, "This job card is settled, so nothing was saved."),
        (cancel, "This job card is cancelled, so nothing was saved."),
    ],
)
def test_completed_18_a_card_that_has_ended_is_never_undone(place, end, words):
    card = make(place)
    complete(place, card)
    end(place, card)

    with pytest.raises(ValidationError) as refused:
        undo(place, card)

    assert refused.value.messages == [words]
    assert StepKind.COMPLETION_UNDONE not in kinds(card)


@pytest.mark.parametrize("act", [complete, undo])
def test_job_2_mark_and_undo_never_find_a_card_of_another_branch_or_workshop(place, act):
    workshop, _branch, _by = place
    there = JobCardFactory(
        workshop=workshop, branch=BranchFactory(workshop=workshop), status=JobCardStatus.COMPLETED
    )
    theirs = JobCardFactory(status=JobCardStatus.COMPLETED)

    for card in (there, theirs):
        with pytest.raises(Http404):
            act(place, card)
        assert fresh(card).is_completed


# History.


def test_completed_19_its_steps_keep_who_acted_and_the_mechanic_at_that_moment(place):
    workshop, _branch, by = place
    mechanic = StaffMemberFactory(workshop=workshop)
    card = make(place, lead_mechanic=mechanic)

    complete(place, card)
    undo(place, card)

    steps = fresh(card).steps.filter(kind__in=COMPLETION_STEPS)
    assert [(step.kind, step.by, step.mechanic) for step in steps] == [
        (StepKind.COMPLETED, by, mechanic),
        (StepKind.COMPLETION_UNDONE, by, mechanic),
    ]


def agrees(card):
    """A completed, settled or No charge card's newest completion step is Completed, and an
    open card's, when it has one, is Completion undone (COMPLETED-19)."""
    card = fresh(card)
    newest = card.steps.filter(kind__in=COMPLETION_STEPS).order_by("-id").first()
    if card.is_completed or card.is_settled or card.is_no_charge:
        return newest is not None and newest.kind == StepKind.COMPLETED
    if card.is_open:
        return newest is None or newest.kind == StepKind.COMPLETION_UNDONE
    return True


def test_completed_19_a_cards_state_and_its_newest_completion_step_always_agree(place):
    card = make(place, concerns=[{"text": "Oil leak at the sump"}])
    row = card.concerns.get()
    other = make(place, plate="KL10AA1001")
    free = make(place, plate="KL10AA1002")
    workshop, branch, by = place

    for act in (
        lambda: complete(place, card),
        lambda: complete(place, card),
        lambda: undo(place, card),
        lambda: undo(place, card),
        lambda: hold(place, card),
        lambda: complete(place, card),
        lambda: change(place, card, saved_concerns=[(row.pk, {"status": ConcernStatus.FIXED})]),
        lambda: undo(place, card),
        lambda: settle(place, card),
        lambda: complete(place, other),
        lambda: cancel(place, other),
        # No charge completes an open card first, and its undo leaves it completed
        # (NOCHARGE-6, NOCHARGE-11).
        lambda: end_as_no_charge(workshop, branch, free.pk, by, "Free check"),
        lambda: undo_no_charge(workshop, branch, free.pk, by),
        lambda: undo(place, free),
        lambda: end_as_no_charge(workshop, branch, free.pk, by, "Free check again"),
    ):
        act()
        assert agrees(card)
        assert agrees(other)
        assert agrees(free)


# The Completed list.


def completed_card(workshop, at=None, **values):
    """A completed card with its Completed step, at this moment unless told."""
    card = JobCardFactory(workshop=workshop, status=JobCardStatus.COMPLETED, **values)
    JobCardStepFactory(
        workshop=workshop,
        job_card=card,
        kind=StepKind.COMPLETED,
        at=at or timezone.now(),
    )
    return card


def numbers(listing):
    return [card.number for card in listing.cards]


def test_completed_20_the_list_holds_only_this_branchs_completed_cards(place):
    workshop, branch, _by = place
    ours = completed_card(workshop)
    JobCardFactory(workshop=workshop)
    JobCardFactory(workshop=workshop, status=JobCardStatus.SETTLED)
    JobCardFactory(workshop=workshop, status=JobCardStatus.CANCELLED, cancel_reason="Not wanted")
    completed_card(workshop, branch=BranchFactory(workshop=workshop))
    completed_card(WorkshopFactory())

    listing = completed_list_for(workshop, branch)

    assert numbers(listing) == [ours.number]
    assert listing.count == 1


def test_completed_22_the_newest_completed_comes_first_by_its_moment(place):
    workshop, branch, _by = place
    now = timezone.now()
    oldest = completed_card(workshop, at=now - timedelta(days=3))
    newest = completed_card(workshop, at=now)
    middle = completed_card(workshop, at=now - timedelta(hours=5))
    # Completed, undone and completed again: its newest Completed step counts.
    again = completed_card(workshop, at=now - timedelta(days=9))
    JobCardStepFactory(
        workshop=workshop,
        job_card=again,
        kind=StepKind.COMPLETION_UNDONE,
        at=now - timedelta(days=8),
    )
    JobCardStepFactory(
        workshop=workshop, job_card=again, kind=StepKind.COMPLETED, at=now - timedelta(hours=1)
    )

    listing = completed_list_for(workshop, branch)

    assert numbers(listing) == [newest.number, again.number, middle.number, oldest.number]
    assert [card.completed_at for card in listing.cards][1] == now - timedelta(hours=1)


def test_completed_22_two_completed_at_one_moment_show_the_newest_card_first(place):
    workshop, branch, _by = place
    now = timezone.now()
    first = completed_card(workshop, at=now)
    second = completed_card(workshop, at=now)

    assert numbers(completed_list_for(workshop, branch)) == [second.number, first.number]


def test_completed_22_45_to_a_page(place):
    workshop, branch, _by = place
    now = timezone.now()
    cards = [
        completed_card(workshop, at=now - timedelta(minutes=minutes))
        for minutes in range(COMPLETED_PAGE_SIZE + 1)
    ]

    first = completed_list_for(workshop, branch)
    second = completed_list_for(workshop, branch, page="2")

    assert COMPLETED_PAGE_SIZE == 45
    assert len(first.cards) == 45
    assert (first.page, first.pages) == (1, 2)
    assert numbers(second) == [cards[-1].number]
    assert first.count == second.count == 46
    # A page that is not a number is the first, and one past the end is the last.
    assert completed_list_for(workshop, branch, page="one").page == 1
    assert completed_list_for(workshop, branch, page="0").page == 1
    assert completed_list_for(workshop, branch, page="99").page == 2


def test_completed_23_the_count_stays_the_lists_and_found_counts_the_search(place):
    workshop, branch, _by = place
    completed_card(workshop, car=CarFactory(workshop=workshop, plate="KL07AB1234"))
    completed_card(workshop, car=CarFactory(workshop=workshop, plate="KL09CD5678"))

    listing = completed_list_for(workshop, branch, search="kl07")

    assert (listing.count, listing.found) == (2, 1)
    assert not listing.nothing_found


def search_for(workshop, branch, typed):
    return numbers(completed_list_for(workshop, branch, search=typed))


@pytest.mark.parametrize(
    "typed",
    [
        "kl07ab1234",
        "KL 07 AB-1234",
        "1234",
        "0027",
        "jc-0027",
        "arun",
        "ARUN KUMAR",
        "bmw",
        "520d",
        "bmw 520",
        "f10",
        "wba5a5c5",
        "kumar bmw kl07",
    ],
)
def test_completed_24_the_search_finds_a_card_by_each_of_its_boxes(place, typed):
    workshop, branch, _by = place
    car = CarFactory(
        workshop=workshop,
        plate="KL07AB1234",
        car_model__brand__name="BMW",
        car_model__name="520d",
        chassis_code="F10",
        vin="WBA5A5C59ED123456",
    )
    wanted = completed_card(
        workshop,
        car=car,
        number="JC-0027",
        customer=CustomerFactory(workshop=workshop, name="Arun Kumar"),
    )
    # Every box of the other card is fixed, so no count of a factory can match by chance.
    completed_card(
        workshop,
        car=CarFactory(
            workshop=workshop,
            plate="KL09CD5678",
            car_model__brand__name="Audi",
            car_model__name="Q7",
        ),
        number="JC-0031",
    )

    assert search_for(workshop, branch, typed) == [wanted.number]


@pytest.mark.parametrize("typed", ["bmw audi", "kl08", "meera"])
def test_completed_24_every_word_typed_must_be_found(place, typed):
    workshop, branch, _by = place
    completed_card(
        workshop,
        car=CarFactory(workshop=workshop, plate="KL07AB1234", car_model__brand__name="BMW"),
        customer=CustomerFactory(workshop=workshop, name="Arun Kumar"),
    )

    listing = completed_list_for(workshop, branch, search=typed)

    assert listing.cards == []
    assert listing.nothing_found


def test_completed_24_the_search_never_finds_another_workshops_card(place):
    workshop, branch, _by = place
    theirs = WorkshopFactory()
    completed_card(theirs, car=CarFactory(workshop=theirs, plate="KL07AB1234"))

    assert search_for(workshop, branch, "kl07ab1234") == []


def test_completed_25_the_address_keeps_the_search_and_the_page():
    assert list_query() == ""
    assert list_query("kl07", 1) == "?search=kl07"
    assert list_query("", 3) == "?page=3"
    assert list_query("arun kumar", 2) == "?search=arun+kumar&page=2"


def test_completed_25_the_list_moves_between_its_pages_with_its_search(place):
    workshop, branch, _by = place
    for _ in range(COMPLETED_PAGE_SIZE + 1):
        completed_card(workshop)

    first = completed_list_for(workshop, branch, search="kl00")
    second = completed_list_for(workshop, branch, search="kl00", page=2)

    assert (first.previous_query, first.next_query) == (None, "?search=kl00&page=2")
    assert (second.previous_query, second.next_query) == ("?search=kl00", None)


# A settled card back on the Completed list, when its bill is cancelled (SETTLE-59). Billing's
# cancel_bill() calls back_to_completed() under the card's lock; the cancel itself is tested in
# apps/billing/tests/test_cancel_bill.py.


def bill_cancelled(place, card):
    """What billing does at a cancel: the card locked first, then sent back."""
    workshop, branch, by = place
    with transaction.atomic():
        services.back_to_completed(lock_job_card(workshop, branch, card.pk), by)


def test_settle_59_a_settled_card_goes_back_to_completed_with_its_step(place):
    workshop, branch, by = place
    card = make(place, lead_mechanic=StaffMemberFactory(workshop=workshop))
    settle(place, card)

    bill_cancelled(place, card)

    back = fresh(card)
    assert back.status == JobCardStatus.COMPLETED
    assert not back.has_ended
    assert kinds(card)[-3:] == [StepKind.COMPLETED, StepKind.SETTLED, StepKind.BILL_CANCELLED]
    step = back.steps.last()
    assert (step.by, step.mechanic, step.reason) == (by, card.lead_mechanic, "")
    # Its newest completion step still says Completed (COMPLETED-19).
    assert [kind for kind in kinds(card) if kind in COMPLETION_STEPS][-1] == StepKind.COMPLETED


def test_completed_20_a_card_whose_bill_is_cancelled_is_back_on_the_list(place):
    workshop, branch, _by = place
    card = make(place)
    settle(place, card)
    assert numbers(completed_list_for(workshop, branch)) == []

    bill_cancelled(place, card)

    assert numbers(completed_list_for(workshop, branch)) == [card.number]


def test_settle_59_the_close_of_its_follow_up_stays(place):
    workshop, branch, by = place
    card = make(place)
    settle(place, card)
    closed_at = timezone.now()
    JobCard.objects.filter(pk=card.pk).update(
        follow_up_closed=FollowUpClosed.NOT_COMING_BACK,
        follow_up_closed_at=closed_at,
        follow_up_closed_by=by,
    )

    bill_cancelled(place, card)

    back = fresh(card)
    assert (back.follow_up_closed, back.follow_up_closed_at, back.follow_up_closed_by) == (
        FollowUpClosed.NOT_COMING_BACK,
        closed_at,
        by,
    )


@pytest.mark.parametrize(
    "status",
    [
        JobCardStatus.OPEN,
        JobCardStatus.COMPLETED,
        JobCardStatus.NO_CHARGE,
        JobCardStatus.CANCELLED,
    ],
)
def test_settle_59_only_a_settled_card_goes_back(place, status):
    workshop, _branch, _by = place
    card = JobCardFactory(
        workshop=workshop,
        status=status,
        cancel_reason="Not wanted" if status == JobCardStatus.CANCELLED else "",
    )

    with pytest.raises(ValueError, match="Only a settled job card"):
        bill_cancelled(place, card)

    assert fresh(card).status == status
    assert not fresh(card).steps.filter(kind=StepKind.BILL_CANCELLED).exists()
