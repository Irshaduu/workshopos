"""Follow-up at its selectors and services (apps/jobs/follow_up_selectors.py, follow_up_services.py,
docs/rules/follow-up.md): a visit's follow-up, the note on the car's next card, the three ways to
close it, and the Follow-up list; and No charge's undo while its inspection is on a later card
(NOCHARGE-12). The pages are in test_follow_up_pages.py; who may open them, in
tests/test_permissions.py; the queries, in tests/test_query_counts.py."""

import threading
from datetime import date, datetime, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.follow_up_selectors import (
    FOLLOW_UP_PAGE_SIZE,
    follow_up_list_for,
    follow_up_of,
    inspection_card_of,
    last_visit,
    on_the_follow_up_list,
    visit_ended_on,
)
from apps.jobs.follow_up_services import add_inspection, close_follow_up, not_coming_back
from apps.jobs.models import FollowUpClosed, JobCardStatus, JobCardStep, JobLine, StepKind
from apps.jobs.services import (
    cancel_job_card,
    end_as_settled,
    lock_job_card,
    mark_completed,
    undo_no_charge,
)
from apps.jobs.tests.cards import change, end_free, fresh, make
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

PLATE = "KL10AA1000"
REASON = "Free check. Charge 1,000 on the next visit"
#: The workshop's own time, India's, as a visit's steps keep it.
INDIA = timezone.get_default_timezone()


# Visits, made and ended through their services, as the workshop makes them.


def visit(place, *, jobs=(), done=(), plate=PLATE, days_ago=0, **more):
    """A new job card of the car, still open: its jobs not done, then its jobs done. Anil KP is
    its customer unless told otherwise."""
    more.setdefault("customer_name", "Anil KP")
    more.setdefault("contact_number", "9000000011")
    rows = [{"text": text} for text in jobs] + [{"text": text, "done": True} for text in done]
    admitted = timezone.localdate() - timedelta(days=days_ago)
    return make(place, plate=plate, job_lines=rows, admitted_date=admitted, **more)


def settle(place, card):
    """What billing does at a settle: the card locked first, then ended (SETTLE-25)."""
    workshop, branch, by = place
    with transaction.atomic():
        end_as_settled(lock_job_card(workshop, branch, card.pk), by)
    return fresh(card)


def no_charge(place, card, reason=REASON):
    end_free(place, card, reason)
    return fresh(card)


def ended_at(card, moment):
    """The visit ended at this moment: its Settled or No charge step is moved there."""
    JobCardStep.objects.filter(
        job_card=card, kind__in=[StepKind.SETTLED, StepKind.NO_CHARGE]
    ).update(at=moment)
    return fresh(card)


def note(place, card):
    workshop, _branch, _by = place
    return follow_up_of(workshop, fresh(card))


def listed(place, search=""):
    workshop, branch, _by = place
    return [row.number for row in follow_up_list_for(workshop, branch, search).cards]


def close(place, card, visit_card):
    workshop, branch, by = place
    return close_follow_up(workshop, branch, card.pk, by, visit=visit_card.pk)


def add(place, card, visit_card):
    workshop, branch, by = place
    return add_inspection(workshop, branch, card.pk, by, visit=visit_card.pk)


def gone(place, visit_card):
    workshop, branch, by = place
    return not_coming_back(workshop, branch, visit_card.pk, by)


def cancel(place, card):
    workshop, branch, by = place
    return cancel_job_card(workshop, branch, card.pk, by, "Customer left before the check")


def refused(act):
    with pytest.raises(ValidationError) as error:
        act()
    return error.value.messages


def jobs_of(card):
    return [(row.text, row.done) for row in fresh(card).job_lines.all()]


def a_free_check(place, **more):
    """A visit that ended No charge with two jobs not done, and the car back on a new card."""
    first = no_charge(place, visit(place, jobs=["Front brake disc", "AC gas refill"], **more))
    return first, visit(place)


# FOLLOW-1: a visit leaves a follow-up when it ended with a job not done.


@pytest.mark.parametrize("end", [settle, no_charge])
def test_follow_1_a_visit_that_ended_with_a_job_not_done_leaves_a_follow_up(place, end):
    first = end(place, visit(place, jobs=["Rear wiper blade"], done=["Oil service"]))
    back = visit(place)

    shown = note(place, back)

    assert shown.visit == first
    assert [job.text for job in shown.jobs] == ["Rear wiper blade"]
    assert listed(place) == []


def test_follow_1_a_job_put_off_for_later_is_left_too(place):
    """The customer said not now, so its words are there when the car comes back (JOB-75)."""
    first = visit(place, done=["Oil service"])
    JobLineFactory(workshop=place[0], job_card=first, text="Rear shocks", amount=2000, put_off=True)
    settle(place, first)

    shown = note(place, visit(place))

    assert [job.text for job in shown.jobs] == ["Rear shocks"]


def test_follow_1_a_visit_with_every_job_done_leaves_none(place):
    settle(place, visit(place, done=["Oil service"]))

    assert note(place, visit(place)) is None


def test_follow_1_a_visit_with_no_job_at_all_leaves_none(place):
    settle(place, visit(place))

    assert listed(place) == []


# FOLLOW-2: the car's follow-up is its last visit's.


def test_follow_2_the_last_visit_is_the_one_that_came_in_last_then_the_one_made_last(place):
    workshop, _branch, _by = place
    older = settle(place, visit(place, jobs=["Old job"], days_ago=9))
    same_day_first = settle(place, visit(place, jobs=["First of the day"], days_ago=2))
    same_day_last = settle(place, visit(place, jobs=["Last of the day"], days_ago=2))

    assert last_visit(workshop, older.car) == same_day_last
    assert same_day_first != same_day_last
    assert listed(place) == [same_day_last.number]


def test_follow_2_a_job_left_on_an_older_visit_never_shows_again(place):
    settle(place, visit(place, jobs=["Front brake disc"], days_ago=30))
    settle(place, visit(place, done=["Oil service"], days_ago=5))

    assert note(place, visit(place)) is None
    assert listed(place) == []


def test_follow_2_a_cancelled_card_is_no_visit(place):
    first = settle(place, visit(place, jobs=["Front brake disc"], days_ago=10))
    cancel(place, visit(place, jobs=["Something else"], days_ago=3))

    assert note(place, visit(place)).visit == first


@pytest.mark.parametrize("completed", [False, True])
def test_follow_2_a_card_that_has_not_ended_is_no_visit(place, completed):
    workshop, branch, by = place
    first = settle(place, visit(place, jobs=["Front brake disc"], days_ago=10))
    waiting = visit(place, jobs=["Not a visit yet"], days_ago=1)
    if completed:
        mark_completed(workshop, branch, waiting.pk, by)

    assert note(place, waiting).visit == first


def test_follow_2_a_visit_in_another_branch_is_the_cars_last_visit_too(place):
    workshop, branch, by = place
    there = BranchFactory(workshop=workshop)
    first = settle(place, visit(place, jobs=["Front brake disc"], days_ago=20))
    elsewhere = settle((workshop, there, by), visit((workshop, there, by), jobs=["AC gas refill"]))

    assert last_visit(workshop, first.car) == elsewhere
    assert note(place, visit(place)).visit == elsewhere
    assert listed(place) == []


def test_follow_2_a_visit_ended_on_the_day_of_its_step(place):
    workshop, _branch, _by = place
    first = ended_at(
        settle(place, visit(place, jobs=["Front brake disc"], days_ago=40)),
        datetime(2026, 11, 12, 18, 30, tzinfo=INDIA),
    )

    assert visit_ended_on(workshop, first) == date(2026, 11, 12)
    assert note(place, visit(place)).ended_on == date(2026, 11, 12)


def test_follow_2_a_card_with_no_end_step_ended_on_its_admitted_date(place):
    workshop, _branch, _by = place
    made = JobCardFactory(
        workshop=workshop, status=JobCardStatus.SETTLED, admitted_date=date(2026, 10, 3)
    )

    assert visit_ended_on(workshop, made) == date(2026, 10, 3)


# FOLLOW-3: three ways to close it, and when it opens again.


def test_follow_3_close_hides_the_note_for_good_and_keeps_who_when_and_how(place):
    _workshop, _branch, by = place
    first, back = a_free_check(place)

    closed, changed = close(place, back, first)

    assert changed
    first = fresh(first)
    assert first.follow_up_closed == FollowUpClosed.CLOSED
    assert first.follow_up_closed_by == by
    assert first.follow_up_closed_at is not None
    assert note(place, back) is None
    cancel(place, back)
    assert note(place, visit(place)) is None
    assert listed(place) == []


def test_follow_3_not_coming_back_takes_the_car_off_the_list_and_its_next_card_shows_the_note(
    place,
):
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    assert listed(place) == [first.number]

    closed, changed = gone(place, first)

    assert changed
    assert fresh(first).follow_up_closed == FollowUpClosed.NOT_COMING_BACK
    assert listed(place) == []
    back = visit(place)
    assert note(place, back).visit == first
    assert note(place, back).offers_inspection
    cancel(place, back)
    assert listed(place) == []


def test_follow_3_add_the_inspection_closes_it_while_its_job_is_on_a_card(place):
    first, back = a_free_check(place)

    add(place, back, first)

    assert fresh(first).follow_up_closed == FollowUpClosed.INSPECTION_ADDED
    assert note(place, back) is None
    assert listed(place) == []


def test_follow_3_a_cancel_of_that_card_opens_it_again_at_once(place):
    first, back = a_free_check(place)
    add(place, back, first)

    cancel(place, back)

    assert listed(place) == [first.number]
    again = visit(place)
    assert note(place, again).visit == first
    assert note(place, again).offers_inspection


def test_follow_3_the_inspection_job_taken_off_opens_it_again(place):
    first, back = a_free_check(place)
    add(place, back, first)
    line = fresh(back).job_lines.get()

    change(place, back, saved_lines=[(line.pk, {"text": ""})])

    shown = note(place, back)
    assert shown.visit == first
    assert shown.offers_inspection


def test_follow_3_new_words_on_the_inspection_job_keep_it_closed(place):
    first, back = a_free_check(place)
    add(place, back, first)
    line = fresh(back).job_lines.get()

    change(place, back, saved_lines=[(line.pk, {"text": "Scanner check, last visit"})])

    assert note(place, back) is None
    assert fresh(back).job_lines.get().inspection_of == first


@pytest.mark.parametrize("end", [settle, no_charge])
def test_follow_3_the_inspection_stays_on_a_card_that_ends_settled_or_no_charge(place, end):
    first, back = a_free_check(place)
    add(place, back, first)

    end(place, back)

    workshop, _branch, _by = place
    assert inspection_card_of(workshop, first) == back
    assert listed(place) == []


def test_follow_3_a_note_that_changed_since_the_page_opened_is_refused(place):
    """A page opened before a newer visit ended still shows the older visit's note."""
    first = no_charge(place, visit(place, jobs=["Front brake disc"], days_ago=20))
    newer = no_charge(place, visit(place, jobs=["Coolant hose"], days_ago=5))
    again = visit(place)

    words = ["This car's follow-up changed since the page opened, so nothing changed."]
    assert refused(lambda: close(place, again, first)) == words
    assert refused(lambda: add(place, again, first)) == words
    workshop, branch, by = place
    assert refused(lambda: close_follow_up(workshop, branch, again.pk, by, visit=None)) == words
    assert refused(lambda: close_follow_up(workshop, branch, again.pk, by, visit=again.pk)) == words
    assert fresh(first).follow_up_closed == ""
    assert fresh(newer).follow_up_closed == ""


def test_follow_3_a_follow_up_closed_another_way_is_refused_naming_who_when_and_how(place):
    workshop, branch, by = place
    by.first_name, by.last_name = "Priya", ""
    by.save()
    first, back = a_free_check(place)
    close(place, back, first)

    words = refused(lambda: add(place, back, first))

    assert len(words) == 1
    assert words[0].startswith("This follow-up was closed already by Priya, ")
    assert words[0].endswith(": Closed.")
    assert jobs_of(back) == []


def test_follow_3_a_second_close_changes_nothing(place):
    first, back = a_free_check(place)
    close(place, back, first)
    at = fresh(first).follow_up_closed_at

    closed, changed = close(place, back, first)

    assert not changed
    assert fresh(first).follow_up_closed_at == at


def test_follow_3_close_after_not_coming_back_hides_it_for_good(place):
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    gone(place, first)
    back = visit(place)

    close(place, back, first)

    assert fresh(first).follow_up_closed == FollowUpClosed.CLOSED
    assert note(place, back) is None


def test_follow_3_a_card_that_ended_closes_nothing(place):
    first, back = a_free_check(place)
    settle(place, back)

    assert refused(lambda: close(place, back, first)) == [
        "This job card is settled, so nothing was saved."
    ]
    assert fresh(first).follow_up_closed == ""


# FOLLOW-4 and FOLLOW-5: the note on the car's next card.


@pytest.mark.parametrize("completed", [False, True])
def test_follow_4_an_open_or_completed_card_shows_its_cars_follow_up(place, completed):
    workshop, branch, by = place
    first, back = a_free_check(place)
    if completed:
        mark_completed(workshop, branch, back.pk, by)

    shown = note(place, back)

    assert shown.visit == first
    assert shown.visit.customer.name == "Anil KP"
    assert shown.visit.no_charge_reason == REASON
    assert [job.text for job in shown.jobs] == ["Front brake disc", "AC gas refill"]


@pytest.mark.parametrize("end", [settle, no_charge, cancel])
def test_follow_4_a_card_that_has_ended_shows_none(place, end):
    _first, back = a_free_check(place)
    if end is cancel:
        cancel(place, back)
    else:
        end(place, back)

    assert note(place, back) is None


def test_follow_4_a_settled_visit_has_no_reason_even_after_an_undone_no_charge(place):
    workshop, branch, by = place
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    undo_no_charge(workshop, branch, first.pk, by)
    settle(place, first)

    assert listed(place) == [first.number]
    assert follow_up_list_for(workshop, branch).cards[0].no_charge_reason == ""
    shown = note(place, visit(place))
    assert shown.visit.no_charge_reason == ""
    assert not shown.offers_inspection


def test_follow_5_the_note_names_the_last_visits_customer_not_the_new_cards(place):
    no_charge(place, visit(place, jobs=["Front brake disc"]))
    back = visit(place, customer_name="Ravi Menon", contact_number="9000000012")

    shown = note(place, back)

    assert shown.visit.customer.name == "Anil KP"
    assert fresh(back).customer.name == "Ravi Menon"


# FOLLOW-6: Add the inspection.


def test_follow_6_it_adds_the_job_with_the_day_the_visit_ended_ticked_done(place):
    first, back = a_free_check(place, days_ago=30)
    first = ended_at(first, datetime(2026, 11, 12, 10, 0, tzinfo=INDIA))

    shown, changed = add(place, back, first)

    assert changed
    assert jobs_of(back) == [("Inspection on 12 Nov 2026", True)]
    line = fresh(back).job_lines.get()
    assert line.inspection_of == first


def test_follow_6_it_is_the_cards_last_change_and_adds_no_amount(place):
    first, back = a_free_check(place)
    before = fresh(back)

    add(place, back, first)

    after = fresh(back)
    assert after.changed_at > before.changed_at
    assert after.job_lines.get().amount is None


def test_follow_6_only_after_a_visit_that_ended_no_charge(place):
    first = settle(place, visit(place, jobs=["Front brake disc"]))
    back = visit(place)

    assert not note(place, back).offers_inspection
    assert refused(lambda: add(place, back, first)) == [
        f"{first.number} did not end as No charge, so it has no inspection to add."
    ]
    assert jobs_of(back) == []
    assert fresh(first).follow_up_closed == ""


def test_follow_6_a_job_with_the_same_words_becomes_the_inspection(place):
    first, _back = a_free_check(place, days_ago=30)
    first = ended_at(first, datetime(2026, 11, 12, 10, 0, tzinfo=INDIA))
    cancel(place, _back)
    back = make(place, plate=PLATE, job_lines=[{"text": "inspection on 12 nov 2026"}])

    add(place, back, first)

    assert jobs_of(back) == [("inspection on 12 nov 2026", True)]
    assert fresh(back).job_lines.get().inspection_of == first


def test_follow_6_an_inspection_that_was_put_off_for_later_is_on_the_bill_again(place):
    """Its customer pays for it now, and a job is done or for later, never both (JOB-75)."""
    first, back = a_free_check(place, days_ago=30)
    first = ended_at(first, datetime(2026, 11, 12, 10, 0, tzinfo=INDIA))
    JobLineFactory(
        workshop=place[0], job_card=back, text="Inspection on 12 Nov 2026", amount=500, put_off=True
    )

    add(place, back, first)

    line = fresh(back).job_lines.get()
    assert (line.done, line.later, line.later_by, line.amount) == (True, False, None, 500)


def test_follow_6_a_repeat_changes_nothing(place):
    first, back = a_free_check(place)
    add(place, back, first)

    shown, changed = add(place, back, first)

    assert not changed
    assert len(jobs_of(back)) == 1


def test_follow_6_an_inspection_on_another_card_is_refused_naming_how_it_was_closed(place):
    workshop, branch, by = place
    first, back = a_free_check(place)
    mark_completed(workshop, branch, back.pk, by)
    another = visit(place)
    add(place, back, first)

    words = refused(lambda: add(place, another, first))

    assert words[0].endswith(": Inspection added.")
    assert jobs_of(another) == []


@pytest.mark.django_db(transaction=True)
def test_follow_6_two_cards_that_add_it_at_once_get_one_inspection(place):
    """The visit is locked before it is read, so the second card waits, then finds the
    follow-up closed, and adds nothing (FOLLOW-3)."""
    workshop, branch, by = place
    first, back = a_free_check(place)
    mark_completed(workshop, branch, back.pk, by)
    another = visit(place)
    words = []

    def add_to_another():
        try:
            add_inspection(workshop, branch, another.pk, by, visit=first.pk)
        except ValidationError as error:
            words.append(error.messages)
        finally:
            connection.close()

    thread = threading.Thread(target=add_to_another)
    with transaction.atomic():
        add_inspection(workshop, branch, back.pk, by, visit=first.pk)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert len(words) == 1
    assert words[0][0].endswith(": Inspection added.")
    assert JobLine.objects.filter(inspection_of=first).count() == 1


# FOLLOW-7: until Close, the note shows on every card of the car.


def test_follow_7_until_close_it_shows_on_every_card_of_the_car(place):
    workshop, branch, by = place
    first, back = a_free_check(place)
    mark_completed(workshop, branch, back.pk, by)
    another = visit(place)

    assert note(place, back).visit == first
    assert note(place, another).visit == first

    close(place, another, first)

    assert note(place, back) is None


def test_follow_7_a_newer_visit_then_has_its_own(place):
    _first, back = a_free_check(place)
    newer = settle(place, change(place, back, new_lines=[{"text": "Wheel alignment"}]))

    assert listed(place) == [newer.number]
    assert note(place, visit(place)).visit == newer


# FOLLOW-8: the Follow-up list.


def test_follow_8_a_car_that_comes_back_leaves_the_list_at_once(place):
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    assert listed(place) == [first.number]

    back = visit(place)

    assert listed(place) == []
    assert note(place, back).visit == first


def test_follow_8_a_car_whose_last_visit_was_in_another_branch_is_not_on_this_list(place):
    workshop, branch, by = place
    there = (workshop, BranchFactory(workshop=workshop), by)
    settle(place, visit(place, jobs=["Front brake disc"], days_ago=20))
    elsewhere = settle(there, visit(there, jobs=["AC gas refill"]))

    assert listed(place) == []
    assert listed(there) == [elsewhere.number]


def test_follow_8_the_list_holds_each_cars_last_visit_and_agrees_with_last_visit(place):
    """Made-up cars of every kind: the list holds exactly the cars whose last visit, as
    last_visit() says, left a job not done, while the car has not come back."""
    workshop, branch, by = place
    # A car that left a job twice: only its newest visit counts.
    settle(place, visit(place, plate="KL10AB0001", jobs=["Old job"], days_ago=30))
    twice = settle(place, visit(place, plate="KL10AB0001", jobs=["Newer job"], days_ago=3))
    # A car whose newest visit left nothing.
    settle(place, visit(place, plate="KL10AB0002", jobs=["Old job"], days_ago=30))
    settle(place, visit(place, plate="KL10AB0002", done=["Everything"], days_ago=3))
    # A car that came back, on a completed card.
    settle(place, visit(place, plate="KL10AB0003", jobs=["Old job"], days_ago=30))
    mark_completed(workshop, branch, visit(place, plate="KL10AB0003").pk, by)
    # A car that is still on the list after a cancelled card.
    kept = no_charge(place, visit(place, plate="KL10AB0004", jobs=["A check"], days_ago=8))
    cancel(place, visit(place, plate="KL10AB0004"))
    # A car off the list for good.
    gone(place, no_charge(place, visit(place, plate="KL10AB0005", jobs=["A check"])))

    listing = follow_up_list_for(workshop, branch)

    assert {row.number for row in listing.cards} == {twice.number, kept.number}
    for row in listing.cards:
        assert last_visit(workshop, row.car) == row
        assert on_the_follow_up_list(workshop, branch, row)
    assert listing.count == 2


# FOLLOW-9 and FOLLOW-10: its order, its pages and its rows.


def test_follow_9_oldest_first_by_the_moment_its_visit_ended_then_the_newest_card(place):
    late = ended_at(
        settle(place, visit(place, plate="KL10AB0001", jobs=["A job"])),
        datetime(2026, 12, 5, 9, 0, tzinfo=INDIA),
    )
    early = ended_at(
        settle(place, visit(place, plate="KL10AB0002", jobs=["A job"])),
        datetime(2026, 11, 2, 9, 0, tzinfo=INDIA),
    )
    same_first = ended_at(
        no_charge(place, visit(place, plate="KL10AB0003", jobs=["A job"])),
        datetime(2026, 11, 20, 9, 0, tzinfo=INDIA),
    )
    same_second = ended_at(
        no_charge(place, visit(place, plate="KL10AB0004", jobs=["A job"])),
        datetime(2026, 11, 20, 9, 0, tzinfo=INDIA),
    )

    assert listed(place) == [early.number, same_second.number, same_first.number, late.number]


def test_follow_9_45_cars_to_a_page(place):
    workshop, branch, _by = place
    for _ in range(FOLLOW_UP_PAGE_SIZE + 1):
        card = JobCardFactory(workshop=workshop, status=JobCardStatus.SETTLED)
        JobLineFactory(workshop=workshop, job_card=card)

    first = follow_up_list_for(workshop, branch)
    second = follow_up_list_for(workshop, branch, page=2)
    past_the_end = follow_up_list_for(workshop, branch, page=9)

    assert FOLLOW_UP_PAGE_SIZE == 45
    assert (len(first.cards), first.pages, first.count) == (45, 2, 46)
    assert len(second.cards) == 1
    assert past_the_end.page == 2


def test_follow_10_a_row_has_the_day_its_visit_ended_its_reason_and_its_jobs_not_done(place):
    workshop, branch, _by = place
    first = ended_at(
        no_charge(place, visit(place, jobs=["Front brake disc", "AC gas refill"], done=["Scan"])),
        datetime(2026, 11, 12, 10, 0, tzinfo=INDIA),
    )

    row = follow_up_list_for(workshop, branch).cards[0]

    assert row == first
    assert timezone.localdate(row.ended_at) == date(2026, 11, 12)
    assert row.no_charge_reason == REASON
    assert [job.text for job in row.jobs_not_done] == ["Front brake disc", "AC gas refill"]
    assert row.customer.contact_number == "9000000011"


# FOLLOW-11: the search.


@pytest.mark.parametrize(
    "typed",
    ["kl10ab0002", "KL 10 AB 0002", "sanjay", "9000000013", "00013", "audi", "q7", "JC-0002"],
)
def test_follow_11_the_search_finds_by_plate_number_customer_phone_and_car(place, typed):
    settle(place, visit(place, plate="KL10AB0001", jobs=["A job"]))
    wanted = settle(
        place,
        visit(
            place,
            plate="KL10AB0002",
            jobs=["A job"],
            brand="Audi",
            car_model="Q7",
            customer_name="Sanjay R",
            contact_number="9000000013",
        ),
    )

    assert listed(place, typed) == [wanted.number]


def test_follow_11_the_search_finds_by_chassis_code_and_vin(place):
    wanted = settle(
        place,
        visit(place, jobs=["A job"], chassis_code="F30", vin="WBA8E9C50GK123456"),
    )
    settle(place, visit(place, plate="KL10AB0002", jobs=["A job"]))

    assert listed(place, "f30") == [wanted.number]
    assert listed(place, "gk1234") == [wanted.number]


def test_follow_11_the_count_stays_the_lists_and_nothing_found_says_so(place):
    workshop, branch, _by = place
    settle(place, visit(place, plate="KL10AB0001", jobs=["A job"]))
    settle(place, visit(place, plate="KL10AB0002", jobs=["A job"]))

    found = follow_up_list_for(workshop, branch, "kl10ab0001")
    nothing = follow_up_list_for(workshop, branch, "zz9")

    assert (found.count, found.found, found.search) == (2, 1, "kl10ab0001")
    assert (nothing.count, nothing.found, nothing.nothing_found) == (2, 0, True)


# Not coming back (FOLLOW-10), refused in plain words.


def test_follow_10_not_coming_back_twice_changes_nothing_the_second_time(place):
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    gone(place, first)
    at = fresh(first).follow_up_closed_at

    closed, changed = gone(place, first)

    assert not changed
    assert fresh(first).follow_up_closed_at == at


def test_follow_10_not_coming_back_for_a_car_that_came_back_is_refused_naming_its_card(place):
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    back = visit(place)

    assert refused(lambda: gone(place, first)) == [
        f"{PLATE} came back on {back.number}, so its follow-up shows on that card."
    ]
    assert fresh(first).follow_up_closed == ""


def test_follow_10_not_coming_back_for_a_visit_that_is_no_longer_the_last_is_refused(place):
    workshop, branch, by = place
    first = no_charge(place, visit(place, jobs=["Front brake disc"]))
    undo_no_charge(workshop, branch, first.pk, by)

    assert refused(lambda: gone(place, first)) == [
        "This car's follow-up changed since the page opened, so nothing changed."
    ]


def test_follow_10_not_coming_back_after_close_is_refused_naming_how(place):
    first, back = a_free_check(place)
    close(place, back, first)
    cancel(place, back)

    words = refused(lambda: gone(place, first))

    assert words[0].endswith(": Closed.")


# NOCHARGE-12: no undo while the inspection is on a later card.


def test_nocharge_12_an_undo_is_refused_while_the_inspection_is_on_a_later_card(place):
    workshop, branch, by = place
    first, back = a_free_check(place)
    add(place, back, first)

    assert refused(lambda: undo_no_charge(workshop, branch, first.pk, by)) == [
        f"Its inspection is on {back.number}, so {first.number} stays No charge. A check is "
        "never charged twice."
    ]
    assert fresh(first).is_no_charge


def test_nocharge_12_once_that_card_is_cancelled_the_undo_is_allowed(place):
    workshop, branch, by = place
    first, back = a_free_check(place)
    add(place, back, first)
    cancel(place, back)

    undone, changed = undo_no_charge(workshop, branch, first.pk, by)

    assert changed
    assert fresh(first).is_completed


def test_nocharge_12_once_the_job_is_taken_off_the_undo_is_allowed(place):
    workshop, branch, by = place
    first, back = a_free_check(place)
    add(place, back, first)
    line = fresh(back).job_lines.get()
    change(place, back, saved_lines=[(line.pk, {"text": ""})])

    undone, changed = undo_no_charge(workshop, branch, first.pk, by)

    assert changed


def test_nocharge_11_an_undo_forgets_a_close_so_its_next_ending_leaves_a_new_follow_up(place):
    """An undone card is no visit: a close made while it was one is forgotten (FOLLOW-3)."""
    workshop, branch, by = place
    first, back = a_free_check(place)
    close(place, back, first)
    cancel(place, back)

    undo_no_charge(workshop, branch, first.pk, by)

    assert fresh(first).follow_up_closed == ""
    assert fresh(first).follow_up_closed_by is None
    change(place, first, new_lines=[{"text": "Coolant hose"}])
    no_charge(place, first)
    assert listed(place) == [first.number]


def test_follow_6_a_job_with_the_same_words_that_is_another_visits_inspection_is_refused(place):
    workshop, _branch, _by = place
    first, back = a_free_check(place, days_ago=30)
    first = ended_at(first, datetime(2026, 11, 12, 10, 0, tzinfo=INDIA))
    other = JobCardFactory(workshop=workshop, status=JobCardStatus.NO_CHARGE)
    JobLineFactory(
        workshop=workshop, job_card=back, text="Inspection on 12 Nov 2026", inspection_of=other
    )

    assert refused(lambda: add(place, back, first)) == [
        "Inspection on 12 Nov 2026 is on this card already, as another visit's inspection."
    ]
    assert fresh(first).follow_up_closed == ""
