"""The live board's read (apps/jobs/selectors.py, docs/rules/live-board.md): floor(), the list of
the floor, and live_board_for(). Its pages are in test_pages.py, and the hold's services in
test_holds.py."""

import uuid
from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.jobs.models import ConcernStatus, HoldReason, JobCardStatus, StepKind
from apps.jobs.selectors import DRAWER_ROWS, NO_MECHANIC, floor, held, live_board_for
from apps.jobs.services import cancel_job_card, mark_completed, put_on_hold, take_off_hold
from apps.jobs.tests.cards import change, fresh, make
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


def board(place, chip="", search=""):
    workshop, branch, _by = place
    return live_board_for(workshop, branch, chip, search)


def plates(cars):
    return [car.card.plate for car in cars]


def hold(place, card, reason=HoldReason.PARTS, note=""):
    workshop, branch, by = place
    put_on_hold(workshop, branch, card.pk, by, hold=reason, note=note)


def mechanic(place, name):
    workshop, branch, _by = place
    return StaffMemberFactory(workshop=workshop, branch=branch, name=name)


def on_hold_since(card, at):
    """Moves the card's On hold step to this time, as if it was put on hold then."""
    card.steps.filter(kind=StepKind.ON_HOLD).update(at=at)


# What the board shows.


def test_board_1_every_open_card_of_this_branch_and_no_other(place):
    workshop, branch, by = place
    here = make(place, plate="KL10AA1000")
    gone = make(place, plate="KL10AA1001")
    cancel_job_card(workshop, branch, gone.pk, by, "Customer left")
    JobCardFactory(workshop=workshop, status=JobCardStatus.SETTLED)
    JobCardFactory(workshop=workshop, branch=BranchFactory(workshop=workshop))
    JobCardFactory()

    shown = board(place)

    assert plates(shown.workable) == [here.plate]
    assert shown.on_hold == []
    assert list(floor(workshop, branch)) == [here]


def test_board_2_the_cars_that_can_be_worked_on_come_first_then_the_cars_on_hold(place):
    make(place, plate="KL10AA1000")
    held = make(place, plate="KL10AA1001")
    hold(place, held)

    shown = board(place)

    assert plates(shown.workable) == ["KL10AA1000"]
    assert plates(shown.on_hold) == ["KL10AA1001"]


def test_board_3_in_each_group_the_card_changed_last_comes_first(place):
    first = make(place, plate="KL10AA1000")
    second = make(place, plate="KL10AA1001")
    third = make(place, plate="KL10AA1002")
    assert plates(board(place).workable) == ["KL10AA1002", "KL10AA1001", "KL10AA1000"]

    change(place, first, changes={"note": "Customer waits"})
    # A save that changed nothing moves nothing.
    change(place, third)
    assert plates(board(place).workable) == ["KL10AA1000", "KL10AA1002", "KL10AA1001"]

    hold(place, second)
    hold(place, first)
    assert plates(board(place).on_hold) == ["KL10AA1000", "KL10AA1001"]

    workshop, branch, by = place
    take_off_hold(workshop, branch, second.pk, by)
    assert plates(board(place).workable) == ["KL10AA1001", "KL10AA1002"]


def test_board_4_the_whole_floor_is_one_page(place):
    """v1 showed 45 cards to a page."""
    workshop, branch, _by = place
    JobCardFactory.create_batch(50, workshop=workshop, branch=branch)
    held = JobCardFactory.create_batch(4, workshop=workshop, branch=branch, hold=HoldReason.PARTS)

    shown = board(place)

    assert (len(shown.workable), len(shown.on_hold), shown.in_workshop) == (50, 4, 54)
    assert {car.card for car in shown.on_hold} == set(held)


def test_board_5_the_all_chip_counts_every_open_card_and_nothing_narrows_it(place):
    """The head has no count of its own: the All chip has it (BOARD-16)."""
    ajay = mechanic(place, "Ajay")
    make(place, plate="KL10AA1000", lead_mechanic=ajay)
    hold(place, make(place, plate="KL10AA1001"))

    for shown in (board(place), board(place, str(ajay.pk)), board(place, search="KL10AA1001")):
        assert (shown.in_workshop, shown.chips[0].name, shown.chips[0].count) == (2, "All", 2)


def test_board_7_an_empty_board_has_no_car_and_no_chip(place):
    shown = board(place)

    assert (shown.in_workshop, shown.workable, shown.on_hold, shown.chips) == (0, [], [], [])


# One car's card.


@pytest.mark.parametrize("days", [0, 1, 8])
def test_board_9_days_in_counts_whole_days_from_the_admitted_date(place, days):
    make(place, admitted_date=timezone.localdate() - timedelta(days=days))

    assert board(place).workable[0].days_in == days


def test_board_9_a_hold_never_pauses_days_in(place):
    card = make(place, admitted_date=timezone.localdate() - timedelta(days=6))
    hold(place, card)
    on_hold_since(card, timezone.now() - timedelta(days=4))

    assert board(place).on_hold[0].days_in == 6


def concerns(*statuses):
    return [{"text": f"Typed concern {n}", "status": status} for n, status in enumerate(statuses)]


def test_board_10_the_ring_counts_the_concerns_fixed_and_cuts_the_share_down(place):
    make(place, concerns=concerns("fixed", "fixed", "pending"))

    car = board(place).workable[0]

    assert (car.fixed, car.concerns_count, car.percent, car.done) == (2, 3, 66, False)


def test_board_10_a_hundred_percent_means_every_concern_is_fixed(place):
    card = make(place, concerns=concerns("pending"))
    for _ in range(199):
        ConcernFactory(workshop=card.workshop, job_card=card, status=ConcernStatus.FIXED)

    car = board(place).workable[0]
    assert (car.fixed, car.percent, car.done) == (199, 99, False)

    change(place, card, saved_concerns=[(card.concerns.first().pk, {"status": "fixed"})])

    car = board(place).workable[0]
    assert (car.fixed, car.percent, car.done) == (200, 100, True)


def test_board_10_a_card_with_no_concern_has_nothing_fixed_and_is_not_done(place):
    """Its ring is empty, with 0 (test_pages.py)."""
    make(place)

    car = board(place).workable[0]

    assert (car.fixed, car.concerns_count, car.percent, car.done) == (0, 0, 0, False)


@pytest.mark.parametrize(
    ("days", "why"), [(0, "Parts, today"), (1, "Parts, 1 day"), (8, "Parts, 8 days")]
)
def test_board_11_a_car_on_hold_says_why_and_for_how_long(place, days, why):
    card = make(place)
    hold(place, card)
    on_hold_since(card, timezone.now() - timedelta(days=days))

    assert board(place).on_hold[0].why == why


def test_board_11_other_says_its_note(place):
    hold(place, make(place), HoldReason.OTHER, "Customer to approve the cost")

    assert board(place).on_hold[0].why == "Customer to approve the cost, today"


def test_board_11_the_days_are_counted_in_india_time(place):
    """A minute after midnight in India is still yesterday in UTC: counted in UTC, it would
    say 1 day."""
    card = make(place)
    hold(place, card)
    on_hold_since(card, timezone.make_aware(datetime.combine(timezone.localdate(), time(0, 1))))

    assert board(place).on_hold[0].why == "Parts, today"


def test_board_11_it_counts_from_the_newest_hold(place):
    workshop, branch, by = place
    card = make(place)
    hold(place, card)
    on_hold_since(card, timezone.now() - timedelta(days=5))
    take_off_hold(workshop, branch, card.pk, by)

    hold(place, card)

    assert board(place).on_hold[0].why == "Parts, today"


# The hold on the job card's own page (JOB-67).


@pytest.mark.parametrize(
    ("reason", "note", "days"),
    [
        (HoldReason.PARTS, "", 0),
        (HoldReason.PARTS, "", 1),
        (HoldReason.PARTS, "", 8),
        (HoldReason.OTHER, "Customer to approve the cost", 2),
    ],
)
def test_job_67_board_11_the_job_card_says_the_hold_in_the_boards_words(place, reason, note, days):
    workshop, _branch, _by = place
    card = make(place)
    hold(place, card, reason, note)
    on_hold_since(card, timezone.now() - timedelta(days=days))

    assert held(workshop, fresh(card)).why == board(place).on_hold[0].why


def test_job_67_who_and_when_come_from_the_newest_on_hold_step(place):
    workshop, branch, by = place
    card = make(place)
    hold(place, card)
    take_off_hold(workshop, branch, card.pk, by)
    later = UserFactory()
    put_on_hold(workshop, branch, card.pk, later, hold=HoldReason.OTHER, note="Paint shop")

    shown = held(workshop, fresh(card))

    newest = card.steps.filter(kind=StepKind.ON_HOLD).latest("id")
    assert (shown.step, shown.step.by, shown.why) == (newest, later, "Paint shop, today")


def test_job_67_a_hold_with_no_step_says_its_reason_alone(place):
    """Only a test makes a card on hold with no step, but the page must still open."""
    workshop, _branch, _by = place
    card = JobCardFactory(workshop=workshop, hold=HoldReason.PARTS)

    assert (held(workshop, card).why, held(workshop, card).step) == ("Parts", None)


@pytest.mark.parametrize("state", ["never held", "taken off hold", "completed", "cancelled"])
def test_job_67_a_card_not_on_hold_has_no_hold_to_show(place, state):
    workshop, branch, by = place
    card = make(place)
    if state != "never held":
        hold(place, card)
    if state == "taken off hold":
        take_off_hold(workshop, branch, card.pk, by)
    elif state == "completed":
        mark_completed(workshop, branch, card.pk, by)
    elif state == "cancelled":
        cancel_job_card(workshop, branch, card.pk, by, "Customer left")

    assert held(workshop, fresh(card)) is None


# The drawer.


def test_board_14_the_rows_keep_the_order_they_were_added_in(place):
    make(
        place,
        concerns=concerns("fixed", "working", "pending"),
        job_lines=[{"text": "Wheel alignment"}, {"text": "AC gas refill"}],
    )

    car = board(place).workable[0]

    assert [concern.text for concern in car.concerns] == [
        "Typed concern 0",
        "Typed concern 1",
        "Typed concern 2",
    ]
    assert [job.text for job in car.jobs] == ["Wheel alignment", "AC gas refill"]


def test_board_15_a_drawer_section_shows_25_rows_and_keeps_the_true_count(place):
    card = make(place)
    for _ in range(DRAWER_ROWS + 5):
        ConcernFactory(workshop=card.workshop, job_card=card)
    for _ in range(DRAWER_ROWS):
        JobLineFactory(workshop=card.workshop, job_card=card)

    car = board(place).workable[0]

    assert (len(car.concerns), car.concerns_count, car.more_concerns) == (25, 30, 5)
    assert (len(car.jobs), car.jobs_count, car.more_jobs) == (25, 25, 0)


# The chips.


def chips_of(shown):
    return [(chip.name, chip.count) for chip in shown.chips]


def test_board_16_all_then_each_mechanic_by_name_whatever_the_capitals_then_no_mechanic(place):
    biju, ajay, faisal = mechanic(place, "biju"), mechanic(place, "Ajay"), mechanic(place, "Faisal")
    mechanic(place, "Zubair")
    make(place, plate="KL10AA1000", lead_mechanic=biju)
    make(place, plate="KL10AA1001", lead_mechanic=ajay)
    make(place, plate="KL10AA1002", lead_mechanic=ajay)
    hold(place, make(place, plate="KL10AA1003", lead_mechanic=faisal))
    make(place, plate="KL10AA1004")

    shown = board(place)

    # Zubair holds no car, so has no chip; a car on hold counts.
    assert chips_of(shown) == [
        ("All", 5),
        ("Ajay", 2),
        ("biju", 1),
        ("Faisal", 1),
        ("No mechanic", 1),
    ]
    assert sum(chip.count for chip in shown.chips[1:]) == shown.chips[0].count


def test_board_16_no_mechanic_only_while_a_card_has_none(place):
    make(place, lead_mechanic=mechanic(place, "Ajay"))

    assert chips_of(board(place)) == [("All", 1), ("Ajay", 1)]


def test_board_16_a_mechanic_turned_off_who_holds_a_car_keeps_the_chip(place):
    ajay = mechanic(place, "Ajay")
    make(place, lead_mechanic=ajay)
    ajay.is_active = False
    ajay.save()

    assert chips_of(board(place)) == [("All", 1), ("Ajay", 1)]


def test_board_17_a_chip_shows_only_its_cars_in_the_same_groups_and_order(place):
    ajay, biju = mechanic(place, "Ajay"), mechanic(place, "Biju")
    held = make(place, plate="KL10AA1000", lead_mechanic=ajay)
    make(place, plate="KL10AA1001", lead_mechanic=biju)
    make(place, plate="KL10AA1002", lead_mechanic=ajay)
    make(place, plate="KL10AA1003", lead_mechanic=ajay)
    make(place, plate="KL10AA1004")
    hold(place, held)

    shown = board(place, str(ajay.pk))

    assert plates(shown.workable) == ["KL10AA1003", "KL10AA1002"]
    assert plates(shown.on_hold) == ["KL10AA1000"]
    assert [chip.name for chip in shown.chips if chip.lit] == ["Ajay"]
    assert shown.query == f"?mechanic={ajay.pk}"
    assert plates(board(place, NO_MECHANIC).workable) == ["KL10AA1004"]


@pytest.mark.parametrize("asked", ["", "gone", "nonsense", NO_MECHANIC])
def test_board_17_a_chip_that_is_not_there_shows_all(place, asked):
    ajay = mechanic(place, "Ajay")
    make(place, plate="KL10AA1000", lead_mechanic=ajay)
    make(place, plate="KL10AA1001", lead_mechanic=mechanic(place, "Biju"))
    if asked == "gone":
        asked = str(uuid.uuid7())

    shown = board(place, asked)

    assert shown.lit == ""
    assert shown.query == ""
    assert [chip.lit for chip in shown.chips] == [True, False, False]
    assert len(shown.workable) == 2


# The search.


def three_cars(place):
    make(place, plate="KL07BD1234", brand="BMW", car_model="520d")
    make(place, plate="KL10AA1000", brand="Audi", car_model="Q7")
    make(place, plate="KL01ZZ0200", brand="Mercedes-Benz", car_model="C 200")


def found(place, search):
    shown = board(place, search=search)
    return sorted(plates(shown.workable + shown.on_hold))


@pytest.mark.parametrize(
    ("search", "cars"),
    [
        ("bd12", ["KL07BD1234"]),
        ("Audi", ["KL10AA1000"]),
        ("q7", ["KL10AA1000"]),
        ("benz", ["KL01ZZ0200"]),
        # In the name and in the plate of one car.
        ("200", ["KL01ZZ0200"]),
        ("KL", ["KL01ZZ0200", "KL07BD1234", "KL10AA1000"]),
    ],
)
def test_board_31_a_word_of_the_plate_or_the_car_finds_it(place, search, cars):
    three_cars(place)

    assert found(place, search) == cars


def test_board_31_every_word_must_be_found_in_any_order_capitals_or_not(place):
    three_cars(place)

    assert found(place, "520D bmw") == ["KL07BD1234"]
    assert found(place, "bmw KL07") == ["KL07BD1234"]
    # A word of another car finds nothing.
    assert found(place, "bmw q7") == []


@pytest.mark.parametrize(
    "search", ["KL07BD1234", "kl 07 bd 1234", "KL-07-BD-1234", "kl07 bd-1234", "07bd"]
)
def test_board_31_a_plate_is_found_with_or_without_its_spaces_and_dashes(place, search):
    three_cars(place)

    assert found(place, search) == ["KL07BD1234"]


def test_board_31_a_dash_alone_is_no_plate(place):
    """Tidied as a plate it is nothing, and nothing is in every plate: it finds only a name
    with a dash."""
    three_cars(place)

    assert found(place, "-") == ["KL01ZZ0200"]


@pytest.mark.parametrize("search", ["Arun", "9000000001", "waits"])
def test_board_31_it_never_finds_what_a_card_does_not_show(place, search):
    make(
        place,
        plate="KL10AA1000",
        customer_name="Arun Kumar",
        contact_number="9000000001",
        note="Customer waits",
    )

    assert board(place, search=search).nothing_found


def test_board_31_it_looks_at_the_whole_board_lights_all_and_the_chips_count_every_car(place):
    ajay, biju = mechanic(place, "Ajay"), mechanic(place, "Biju")
    make(place, plate="KL10AA1000", lead_mechanic=ajay)
    make(place, plate="KL10AA1001", lead_mechanic=biju)

    # Asked with Ajay's chip too, as an address typed by hand could.
    shown = board(place, str(ajay.pk), "KL10AA1001")

    assert plates(shown.workable) == ["KL10AA1001"]
    assert (shown.lit, [chip.lit for chip in shown.chips]) == ("", [True, False, False])
    assert chips_of(shown) == [("All", 2), ("Ajay", 1), ("Biju", 1)]
    # A chip ends the search: its address never keeps it.
    assert [chip.query for chip in shown.chips] == [
        "",
        f"?mechanic={ajay.pk}",
        f"?mechanic={biju.pk}",
    ]


def test_board_31_the_groups_show_only_the_cars_found_in_the_same_order(place):
    make(place, plate="KL10AA1000")
    make(place, plate="KL10AA1001")
    hold(place, make(place, plate="KL10AA1002"))
    make(place, plate="KL20BB2000")

    shown = board(place, search="KL10")

    assert plates(shown.workable) == ["KL10AA1001", "KL10AA1000"]
    assert plates(shown.on_hold) == ["KL10AA1002"]


def test_board_31_the_address_keeps_the_search_as_its_box_shows_it(place):
    make(place, plate="KL10AA1000")

    shown = board(place, search="  kl10   AA ")

    assert (shown.search, shown.query) == ("kl10 AA", "?search=kl10+AA")
    assert not shown.nothing_found


def test_board_31_spaces_alone_are_no_search(place):
    make(place, plate="KL10AA1000")

    shown = board(place, search="   ")

    assert (shown.search, shown.query, shown.nothing_found) == ("", "", False)
    assert len(shown.workable) == 1


def test_board_31_nothing_found_is_said_and_the_search_kept(place):
    make(place, plate="KL10AA1000")

    shown = board(place, search="KL99")

    assert (shown.nothing_found, shown.workable, shown.on_hold) == (True, [], [])
    assert shown.query == "?search=KL99"


def test_board_31_with_no_open_card_there_is_no_search(place):
    shown = board(place, search="KL10")

    assert (shown.search, shown.query, shown.nothing_found) == ("", "", False)


# Its queries.


def test_board_30_three_queries_however_many_cars(place, django_assert_num_queries):
    workshop, branch, _by = place
    for number in range(4):
        card = make(place, plate=f"KL10AA100{number}", lead_mechanic=mechanic(place, f"M{number}"))
        ConcernFactory(workshop=workshop, job_card=card)
        JobLineFactory(workshop=workshop, job_card=card)
        if number % 2:
            hold(place, card)

    with django_assert_num_queries(3):
        shown = live_board_for(workshop, branch)
        assert [car.why for car in shown.on_hold] == ["Parts, today", "Parts, today"]
        assert [chip.count for chip in shown.chips] == [4, 1, 1, 1, 1]


def test_board_30_a_search_adds_no_query(place, django_assert_num_queries):
    """The car's name it reads comes with the floor's list."""
    workshop, branch, _by = place
    for number in range(4):
        make(place, plate=f"KL10AA100{number}")

    with django_assert_num_queries(3):
        assert len(live_board_for(workshop, branch, search="bmw kl10").workable) == 4
