"""An amount on each job, Later and the card's total, at their services and reads
(docs/rules/job-card.md, JOB-73 to JOB-80, ADR-0051). The boxes are in test_forms.py, the pages in
test_job_amounts_pages.py, and what stops a settle in test_settled.py."""

import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.postgresql import back_to_the_newest, models_at, wait_for_a_lock
from apps.jobs.card_total import CardTotal, JobNow
from apps.jobs.models import JobCard, JobLine, NumberCounter, StepKind
from apps.jobs.selectors import bill_total, charged_jobs
from apps.jobs.services import RowsRefused
from apps.jobs.tests.cards import change, fresh, make
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.workshops.models import Branch
from apps.workshops.tests.factories import WorkshopFactory

pytestmark = pytest.mark.django_db


def place_of(role, workshop=None):
    """A workshop, its first branch, and who acts there, in this role."""
    member = MembershipFactory(role=role, workshop=workshop or WorkshopFactory())
    return member.workshop, Branch.objects.for_workshop(member.workshop).first(), member.user


@pytest.fixture
def office():
    return place_of(Role.OFFICE)


@pytest.fixture
def floor(office):
    """Floor of Office's workshop."""
    return place_of(Role.FLOOR, office[0])


def rupees(amount):
    return None if amount is None else Decimal(amount)


def job(text, amount=None, **more):
    """A new job as the page sends it."""
    return {"text": text, "amount": rupees(amount), **more}


def priced(amount, opened=None):
    """An amount typed over what its box opened with."""
    return {"amount": rupees(amount), "amount_opened": rupees(opened)}


def line_of(card, text):
    return card.job_lines.get(text=text)


def steps(card):
    """The prices that changed, as the card's steps keep them."""
    found = card.steps.filter(kind=StepKind.PRICE_CHANGED)
    return [(step.about, step.was, step.now) for step in found]


def refused_rows(send):
    """Each row that a save refused, with its box and its words; nothing is saved."""
    with pytest.raises(RowsRefused) as caught:
        send()
    return [(problem.row, problem.box, problem.words) for problem in caught.value.problems]


# The amount, and the labour charge (JOB-73, JOB-74).


def test_job_73_office_types_an_amount_before_the_work_or_after_it(office):
    card = make(office, job_lines=[job("Clutch overhaul", "8500"), job("AC gas refill")])
    later = line_of(card, "AC gas refill")

    change(office, card, saved_lines=[(later.pk, {"done": True, **priced("1500.50")})])

    assert [(line.amount, line.done) for line in card.job_lines.all()] == [
        (Decimal("8500.00"), False),
        (Decimal("1500.50"), True),
    ]


def test_job_73_a_0_is_kept_as_0_and_an_emptied_amount_is_not_priced_again(office):
    card = make(office, job_lines=[job("Brake pads", "1800"), job("Brake discs", "900")])
    pads, discs = card.job_lines.all()

    change(
        office,
        card,
        saved_lines=[(pads.pk, priced(None, "1800")), (discs.pk, priced("0", "900"))],
    )

    assert [line.amount for line in card.job_lines.all()] == [None, Decimal("0.00")]


def test_job_74_the_labour_charge_is_the_amounts_of_the_done_jobs(office):
    card = make(
        office,
        job_lines=[
            job("Full service", "2500", done=True),
            job("Front brake pads", "1800.50", done=True),
            job("Front brake discs", "0", done=True),
            job("AC gas refill", "1500"),
            job("Wheel alignment", done=True),
            job("Rear shocks", "2000", later=True),
        ],
    )

    assert bill_total(office[0], card) == Decimal("4300.50")
    # One with no amount yet charges nothing, and stops the settle (SETTLE-55).
    assert charged_jobs(office[0], card) == [
        ("Full service", Decimal("2500.00")),
        ("Front brake pads", Decimal("1800.50")),
        ("Front brake discs", Decimal("0")),
        ("Wheel alignment", Decimal("0")),
    ]


def test_job_74_the_line_under_the_jobs_and_the_bill_say_the_same(office):
    """One figure in two places: the card adds up its rows, and the bill reads the done ones."""
    card = make(
        office,
        job_lines=[
            job("Full service", "2500", done=True),
            job("AC gas refill", "1500"),
            job("Wheel alignment", done=True),
            job("Rear shocks", "2000", later=True),
        ],
    )

    total = CardTotal.of(card.job_lines.all())

    assert total.labour == bill_total(office[0], card) == Decimal("2500.00")
    assert total.total == Decimal("4000.00")


# The card's total (JOB-76).


def test_job_76_the_total_has_every_job_that_is_not_for_later_done_or_not():
    def now(amount, done=False, later=False):
        return JobNow(done, later, rupees(amount))

    total = CardTotal.of(
        [now("2500", done=True), now("1800"), now("0"), now(None), now("2000", later=True)]
    )

    assert (total.total, total.labour) == (Decimal("4300"), Decimal("2500"))
    assert (total.jobs_count, total.done_count, total.later_count) == (4, 1, 1)
    # A 0 typed on purpose is a price, and nobody is asked for the amount of a job for later.
    assert total.not_priced == 1
    assert not total.is_empty


def test_job_76_a_card_with_no_job_has_no_total_and_one_with_only_jobs_for_later_has_0():
    assert CardTotal.of([]).is_empty
    only_later = CardTotal.of([JobNow(False, True, Decimal("2000"))])
    assert (only_later.total, only_later.not_priced, only_later.is_empty) == (0, 0, False)


# Later (JOB-75).


def test_job_75_a_job_put_off_keeps_who_and_when_and_one_tap_takes_it_back(office):
    card = make(office, job_lines=[job("Rear shocks", "2000")])
    line = line_of(card, "Rear shocks")
    before = timezone.now()

    change(office, card, saved_lines=[(line.pk, {"later": True})])

    line.refresh_from_db()
    assert line.later and line.later_by == office[2]
    assert before <= line.later_at <= timezone.now()
    # Its amount stays in its box.
    assert line.amount == Decimal("2000.00")

    change(office, card, saved_lines=[(line.pk, {"later": False, "done": True})])

    line.refresh_from_db()
    assert (line.later, line.later_by, line.done) == (False, None, True)


def test_job_75_a_new_job_may_be_for_later_from_the_start(office):
    card = make(office, job_lines=[job("Rear shocks", "2000", later=True)])

    line = line_of(card, "Rear shocks")
    assert line.later and line.later_by == office[2]


def test_job_75_put_off_twice_it_keeps_who_put_it_off_first(office):
    card = make(office, job_lines=[job("Rear shocks", later=True)])
    line = line_of(card, "Rear shocks")
    owner = place_of(Role.OWNER, office[0])

    change(owner, card, saved_lines=[(line.pk, {"later": True})])

    assert (line_of(card, "Rear shocks").later_by, line_of(card, "Rear shocks").later_at) == (
        office[2],
        line.later_at,
    )


@pytest.mark.parametrize("who", ["office", "floor"])
def test_job_75_a_tick_from_an_old_page_never_takes_a_later_off(office, floor, who):
    """The customer said not now, while a tablet had the card open: what Office set stays."""
    card = make(office, job_lines=[job("Rear shocks", later=True)])
    line = line_of(card, "Rear shocks")

    change({"office": office, "floor": floor}[who], card, saved_lines=[(line.pk, {"done": True})])

    line.refresh_from_db()
    assert line.later and not line.done


def test_job_75_a_later_from_an_old_page_never_takes_a_tick_off(office):
    card = make(office, job_lines=[job("Rear shocks", done=True)])
    line = line_of(card, "Rear shocks")

    change(office, card, saved_lines=[(line.pk, {"later": True})])

    line.refresh_from_db()
    assert line.done and not line.later


def test_board_3_a_later_and_an_amount_are_the_cards_last_change(office):
    card = make(office, job_lines=[job("Rear shocks"), job("Wheel alignment")])
    shocks, alignment = card.job_lines.all()

    for changes in [(shocks.pk, {"later": True}), (alignment.pk, priced("800"))]:
        before = fresh(card).changed_at
        change(office, card, saved_lines=[changes])
        assert fresh(card).changed_at > before


# Floor and a priced job (JOB-77).


def test_job_77_floor_ticks_and_unticks_a_priced_job(office, floor):
    card = make(office, job_lines=[job("Brake pad", "1800")])
    line = line_of(card, "Brake pad")

    change(floor, card, saved_lines=[(line.pk, {"done": True})])
    line.refresh_from_db()
    assert (line.done, line.amount) == (True, Decimal("1800.00"))

    change(floor, card, saved_lines=[(line.pk, {"done": False})])
    line.refresh_from_db()
    assert (line.done, line.amount) == (False, Decimal("1800.00"))
    # A tick moves no price (ADR-0042, JOB-78).
    assert steps(card) == []


@pytest.mark.parametrize(
    ("values", "words"),
    [
        pytest.param(
            {"amount": "1800"},
            "This job has a price, so it stays on the card. Ask the office to take it off.",
            id="priced",
        ),
        pytest.param(
            {"amount": "0"},
            "This job has a price, so it stays on the card. Ask the office to take it off.",
            id="priced 0",
        ),
        pytest.param(
            {"later": True},
            "This job is for later, so it stays on the card. Ask the office to take it off.",
            id="for later",
        ),
    ],
)
def test_job_77_floor_never_takes_off_what_office_priced_or_put_off(office, floor, values, words):
    card = make(office, job_lines=[job("Brake pads", **values), job("AC gas refill")])
    pads, gas = card.job_lines.all()
    emptied = [(pads.pk, {"text": ""}), (gas.pk, {"text": " "})]

    problems = refused_rows(lambda: change(floor, card, saved_lines=emptied))

    assert problems == [(pads.pk, "text", words)]
    # Nothing of the send is saved, not even the row that may go.
    assert card.job_lines.count() == 2


@pytest.mark.parametrize(
    ("values", "why"),
    [
        pytest.param({"amount": "1800"}, "this job has a price", id="priced"),
        pytest.param({"amount": "0"}, "this job has a price", id="priced 0"),
        pytest.param({"later": True}, "this job is for later", id="for later"),
    ],
)
def test_job_77_floor_never_makes_a_priced_job_another_job(office, floor, values, why):
    """A mechanic who writes a new job over an old one would leave its price on other work."""
    card = make(office, job_lines=[job("Brake pads", **values), job("AC gas refill")])
    pads, gas = card.job_lines.all()
    typed = [(pads.pk, {"text": "Clutch  overhaul"}), (gas.pk, {"text": "AC gas refill, 600 g"})]

    problems = refused_rows(lambda: change(floor, card, saved_lines=typed))

    words = (
        f"Clutch overhaul was not saved, because {why}. Ask the office to change its words, or "
        "write a new job in the empty row."
    )
    assert problems == [(pads.pk, "text", words)]
    assert [line.text for line in card.job_lines.all()] == ["Brake pads", "AC gas refill"]

    # Its own words again, with other spaces, change nothing; a job with no price is Floor's to
    # write; and Office writes any.
    change(floor, card, saved_lines=[(pads.pk, {"text": " Brake  pads "}), typed[1]])
    change(office, card, saved_lines=[(pads.pk, {"text": "Front brake pads"})])
    assert [line.text for line in card.job_lines.all()] == [
        "Front brake pads",
        "AC gas refill, 600 g",
    ]


def test_job_77_floor_takes_off_a_job_with_no_price_and_office_any(office, floor):
    card = make(office, job_lines=[job("Brake pads", "1800"), job("AC gas refill")])
    pads, gas = card.job_lines.all()

    change(floor, card, saved_lines=[(gas.pk, {"text": ""})])
    change(office, card, saved_lines=[(pads.pk, {"text": ""})])

    assert not card.job_lines.exists()


# The steps of a price (JOB-78).


def test_job_78_an_amount_that_changes_leaves_a_step_with_who_and_the_mechanic(office):
    mechanic = StaffMemberFactory(workshop=office[0])
    card = make(office, job_lines=[job("Brake pads", "1800")], lead_mechanic=mechanic)
    line = line_of(card, "Brake pads")

    # Its words change in the same save, so the step names it as the card does now.
    changes = {"text": "Front brake pads", **priced("1500.50", "1800")}
    change(office, card, saved_lines=[(line.pk, changes)])

    assert steps(card) == [("Front brake pads", "1800.00", "1500.50")]
    step = card.steps.get(kind=StepKind.PRICE_CHANGED)
    assert (step.by, step.mechanic) == (office[2], mechanic)


def test_job_78_an_amount_that_goes_leaves_one_too(office):
    card = make(office, job_lines=[job("Brake pads", "1800"), job("AC gas refill", "0")])
    pads, gas = card.job_lines.all()

    change(office, card, saved_lines=[(pads.pk, priced(None, "1800")), (gas.pk, {"text": ""})])

    # An emptied amount, and one that went with its job.
    assert sorted(steps(card)) == [("AC gas refill", "0.00", ""), ("Brake pads", "1800.00", "")]


def test_job_78_a_first_price_a_later_and_a_save_that_moves_none_leave_no_step(office):
    card = make(office, job_lines=[job("Brake pads", "1800"), job("AC gas refill")])
    pads, gas = card.job_lines.all()

    change(
        office,
        card,
        saved_lines=[(gas.pk, priced("1500")), (pads.pk, {"text": "Pads", "later": True})],
    )
    # The same send a second time, as a double tap brings it.
    change(office, card, saved_lines=[(gas.pk, priced("1500"))])

    assert steps(card) == []


def test_job_78_an_amount_emptied_in_its_row_and_typed_in_a_new_one_leaves_one_step(office):
    """What it was before the save, and what it is after it."""
    card = make(office, job_lines=[job("Brake pads", "1800")])
    line = line_of(card, "Brake pads")

    change(
        office,
        card,
        saved_lines=[(line.pk, priced(None, "1800"))],
        new_lines=[job("brake pads", "2000", done=True)],
        lines_shown=[line.pk],
    )

    line.refresh_from_db()
    assert (line.amount, line.done) == (Decimal("2000.00"), True)
    assert steps(card) == [("Brake pads", "1800.00", "2000.00")]


def test_job_78_a_double_tap_keeps_one_step(office):
    card = make(office, job_lines=[job("Brake pads", "1800")])
    sent = [(line_of(card, "Brake pads").pk, priced("1500", "1800"))]

    change(office, card, saved_lines=sent)
    change(office, card, saved_lines=sent)

    assert steps(card) == [("Brake pads", "1800.00", "1500.00")]


# An amount that someone else changed meanwhile (JOB-79).


def test_job_79_an_amount_changed_meanwhile_is_refused_with_what_it_is_now(office):
    card = make(office, job_lines=[job("Clutch overhaul", "14000")])
    line = line_of(card, "Clutch overhaul")
    owner = place_of(Role.OWNER, office[0])
    change(owner, card, saved_lines=[(line.pk, priced("14900", "14000"))])

    typed = [(line.pk, {"done": True, **priced("14500", "14000")})]
    problems = refused_rows(
        lambda: change(office, card, changes={"note": "Typed"}, saved_lines=typed)
    )

    assert problems == [
        (
            line.pk,
            "amount",
            "This was changed to 14,900 while your page was open. Check it, then save again.",
        )
    ]
    line.refresh_from_db()
    assert (line.amount, line.done, fresh(card).note) == (Decimal("14900.00"), False, "")

    # The page that came back opened with what it is now, so the person has seen it.
    change(office, card, saved_lines=[(line.pk, priced("14500", "14900"))])
    assert line_of(card, "Clutch overhaul").amount == Decimal("14500.00")
    assert steps(card)[-1] == ("Clutch overhaul", "14900.00", "14500.00")


def test_job_79_a_first_price_and_an_emptied_one_are_someones_too(office):
    card = make(office, job_lines=[job("Clutch overhaul"), job("Wheel alignment", "800")])
    clutch, alignment = card.job_lines.all()
    change(
        office,
        card,
        saved_lines=[(clutch.pk, priced("14900")), (alignment.pk, priced(None, "800"))],
    )

    problems = refused_rows(
        lambda: change(
            office,
            card,
            saved_lines=[(clutch.pk, priced("14500")), (alignment.pk, priced("900", "800"))],
        )
    )

    # Each row that is refused is named at once.
    assert problems == [
        (
            clutch.pk,
            "amount",
            "This was changed to 14,900 while your page was open. Check it, then save again.",
        ),
        (
            alignment.pk,
            "amount",
            "This amount was emptied while your page was open. Check it, then save again.",
        ),
    ]


def test_job_79_a_refused_row_keeps_every_other_row_of_its_send_from_being_saved(office):
    """Its new words are not saved, so its old ones are not free for the rows after it: a saved one,
    and a new one. Both wait for the next save, with no word of their own."""
    card = make(
        office,
        job_lines=[job("Wheel alignment", "800"), job("AC gas refill"), job("Front pads", "1800")],
    )
    alignment, gas, pads = card.job_lines.all()
    change(office, card, saved_lines=[(alignment.pk, priced("900", "800"))])
    change(office, card, saved_lines=[(pads.pk, priced("1900", "1800"))])

    def send(opened):
        return change(
            office,
            card,
            saved_lines=[
                (alignment.pk, {"text": "Four wheel alignment", **priced("1000", opened[0])}),
                (gas.pk, {"text": "Wheel alignment"}),
                (pads.pk, {"text": "Front brake pads", **priced("2000", opened[1])}),
            ],
            new_lines=[job("Front pads", "500")],
        )

    problems = refused_rows(lambda: send(("800", "1800")))

    assert [(row, box) for row, box, _words in problems] == [
        (alignment.pk, "amount"),
        (pads.pk, "amount"),
    ]
    assert [(line.text, line.amount) for line in card.job_lines.all()] == [
        ("Wheel alignment", Decimal("900.00")),
        ("AC gas refill", None),
        ("Front pads", Decimal("1900.00")),
    ]

    send(("900", "1900"))
    assert [(line.text, line.amount) for line in card.job_lines.all()] == [
        ("Four wheel alignment", Decimal("1000.00")),
        ("Wheel alignment", None),
        ("Front brake pads", Decimal("2000.00")),
        ("Front pads", Decimal("500.00")),
    ]


def test_job_36_79_a_row_cleared_whole_keeps_a_price_that_this_person_did_not_see(office):
    """They emptied the amount too, and someone else had made it another one meanwhile."""
    card = make(office, job_lines=[job("Clutch overhaul", "14000"), job("Full service", "2500")])
    clutch, service = card.job_lines.all()
    owner = place_of(Role.OWNER, office[0])
    change(owner, card, saved_lines=[(clutch.pk, priced("14900", "14000"))])
    cleared = [
        (clutch.pk, {"text": "", **priced(None, "14000")}),
        (service.pk, {"text": "", **priced(None, "2500")}),
    ]

    problems = refused_rows(lambda: change(office, card, saved_lines=cleared))

    # Its row stands empty on their page, so this says which job it is.
    words = (
        "Clutch overhaul was changed to 14,900 while your page was open. Check it, then save again "
        "to take it off."
    )
    assert problems == [(clutch.pk, "amount", words)]
    assert card.job_lines.count() == 2

    # The page that came back opened with the 14,900, so now they have seen what goes.
    cleared[0] = (clutch.pk, {"text": "", **priced(None, "14900")})
    change(office, card, saved_lines=cleared)
    assert not card.job_lines.exists()


def test_job_79_the_same_figure_from_two_people_is_no_problem(office):
    card = make(office, job_lines=[job("Clutch overhaul", "14000")])
    line = line_of(card, "Clutch overhaul")
    change(office, card, saved_lines=[(line.pk, priced("14900", "14000"))])

    change(place_of(Role.OWNER, office[0]), card, saved_lines=[(line.pk, priced("14900", "14000"))])

    assert steps(card) == [("Clutch overhaul", "14000.00", "14900.00")]


def test_job_43_79_an_amount_that_this_person_left_alone_never_stops_them(office):
    card = make(office, job_lines=[job("Clutch overhaul", "14000")])
    line = line_of(card, "Clutch overhaul")
    change(office, card, saved_lines=[(line.pk, priced("14900", "14000"))])

    # A page opened before that, where only the tick was changed.
    change(office, card, saved_lines=[(line.pk, {"done": True})])

    line.refresh_from_db()
    assert (line.amount, line.done) == (Decimal("14900.00"), True)


@pytest.mark.django_db(transaction=True)
def test_job_79_two_prices_saved_at_one_moment_never_write_over_each_other():
    """The second save waits for the card, then finds what the first one made."""
    office = place_of(Role.OFFICE)
    card = make(office, job_lines=[job("Clutch overhaul", "14000")])
    line = line_of(card, "Clutch overhaul")
    found = []

    def send():
        try:
            found.append(change(office, card, saved_lines=[(line.pk, priced("14500", "14000"))]))
        except RowsRefused as refused:
            found.append(refused.problems[0].holds)
        finally:
            connection.close()

    thread = threading.Thread(target=send)
    with transaction.atomic():
        JobCard.objects.select_for_update().get(pk=card.pk)
        thread.start()
        wait_for_a_lock()
        JobLine.objects.filter(pk=line.pk).update(amount=Decimal("14900"))
    thread.join()

    assert found == [Decimal("14900.00")]
    assert line_of(card, "Clutch overhaul").amount == Decimal("14900.00")


# A job typed again (JOB-80).


def test_job_80_a_job_typed_again_gives_its_amount_to_the_one_that_has_none(office):
    """Floor wrote it while Office had the card open, and Office typed it too, with its price."""
    card = make(office, job_lines=[job("Wheel alignment")])

    change(office, card, new_lines=[job("WHEEL  alignment", "800")])
    # The same price again changes nothing, as from a double tap.
    change(office, card, new_lines=[job("Wheel alignment", "800")])

    line = card.job_lines.get()
    assert (line.text, line.amount) == ("Wheel alignment", Decimal("800.00"))
    assert steps(card) == []


def test_job_80_another_amount_is_refused_next_to_the_row_that_was_typed(office):
    card = make(office, job_lines=[job("Wheel alignment", "800")])
    again, other = job("Wheel alignment", "900"), job("AC gas refill", "1500")

    problems = refused_rows(lambda: change(office, card, new_lines=[other, again]))

    words = "This job is on the card already, at 800. Change its amount there."
    assert [(row is again, box, said) for row, box, said in problems] == [(True, "amount", words)]
    assert [line.text for line in card.job_lines.all()] == ["Wheel alignment"]


def test_job_80_a_new_card_with_two_prices_for_one_job_is_refused_and_uses_no_number(office):
    twice = [job("Wheel alignment", "800"), job("wheel alignment", "900")]

    assert len(refused_rows(lambda: make(office, job_lines=twice))) == 1

    assert not JobCard.objects.for_workshop(office[0]).exists()
    assert not NumberCounter.objects.for_workshop(office[0]).filter(last_number__gt=0).exists()


def test_job_80_a_job_for_later_typed_again_stays_so_and_takes_the_amount(office):
    card = make(office, job_lines=[job("Rear shocks", later=True)])
    shocks = card.job_lines.get()

    change(
        office,
        card,
        new_lines=[job("Rear shocks", "2000", done=True)],
        lines_shown=[shocks.pk],
    )

    shocks.refresh_from_db()
    assert (shocks.later, shocks.done, shocks.amount) == (True, False, Decimal("2000.00"))


def test_job_80_a_job_typed_again_for_later_puts_nothing_off(office):
    card = make(office, job_lines=[job("Rear shocks")])
    shocks = card.job_lines.get()

    change(office, card, new_lines=[job("Rear shocks", later=True)], lines_shown=[shocks.pk])

    assert not card.job_lines.get().later


@pytest.mark.parametrize(
    ("first", "again", "becomes"),
    [
        pytest.param(
            (False, False, "800"), (False, False, "800"), (False, False, "800"), id="same"
        ),
        pytest.param(
            (False, False, None), (False, False, "800"), (False, False, "800"), id="amount"
        ),
        pytest.param((False, False, "800"), (True, False, None), (True, False, "800"), id="tick"),
        pytest.param((False, True, "800"), (True, False, None), (False, True, "800"), id="later"),
        pytest.param(
            (True, False, "0"), (False, True, "800"), (True, False, "0"), id="0 is its own"
        ),
    ],
)
def test_job_80_what_a_job_becomes_when_it_is_typed_again(first, again, becomes):
    """One rule for the save and for the sums while someone types."""

    def now(values):
        done, later, amount = values
        return JobNow(done, later, rupees(amount))

    assert now(first).typed_again(now(again)) == now(becomes)
    # An old send never puts back a tick (JOB-43).
    assert now(first).typed_again(now(again), may_tick=False).done == first[0]


# The cards saved before (ADR-0051).

BEFORE, AMOUNTS = "0009_bill_cancelled", "0010_an_amount_on_each_job"


@pytest.fixture
def older_tables(transactional_db):
    """For a test that runs a migration for real: the newest tables are back after it."""
    yield
    back_to_the_newest()


@pytest.mark.django_db(transaction=True)
def test_adr_51_the_migration_gives_each_labour_charge_to_one_of_its_jobs(older_tables):
    """Run for real, because it makes new jobs: a real run checks their links at its end."""
    workshop = WorkshopFactory()
    done_later, not_done, no_job, free = (
        JobCardFactory(workshop=workshop, admitted_date=timezone.localdate() - timedelta(days=n))
        for n in range(4)
    )
    JobLineFactory(workshop=workshop, job_card=done_later, text="AC gas refill")
    JobLineFactory(workshop=workshop, job_card=done_later, text="Clutch overhaul", done=True)
    JobLineFactory(workshop=workshop, job_card=done_later, text="Full service", done=True)
    JobLineFactory(workshop=workshop, job_card=not_done, text="Wheel alignment")
    JobLineFactory(workshop=workshop, job_card=free, text="Scanning", done=True)
    charges = {done_later: "14900.50", not_done: "800", no_job: "12500"}

    older = models_at("jobs", BEFORE).get_model("jobs", "JobCard").objects
    for card, labour in charges.items():
        older.filter(pk=card.pk).update(labour=Decimal(labour))
    models_at("jobs", AMOUNTS)

    def jobs(card):
        return [(line.text, line.done, line.amount) for line in card.job_lines.order_by("id")]

    # The labour of its other done job sits on the first one, so its bill can be settled as it is.
    assert jobs(done_later) == [
        ("AC gas refill", False, None),
        ("Clutch overhaul", True, Decimal("14900.50")),
        ("Full service", True, Decimal("0")),
    ]
    assert jobs(not_done) == [("Wheel alignment", False, Decimal("800.00"))]
    assert jobs(no_job) == [("Labour", True, Decimal("12500.00"))]
    # A card with no labour charge: nobody priced its job yet.
    assert jobs(free) == [("Scanning", True, None)]

    # The undo keeps what each card's bill came to, and the quote of one with no job done.
    JobLine.objects.filter(text="Full service").update(amount=Decimal("99.50"))
    JobLine.objects.filter(text="AC gas refill").update(amount=Decimal("1500"))
    older = models_at("jobs", BEFORE).get_model("jobs", "JobCard").objects
    labour = dict(older.values_list("pk", "labour"))
    models_at("jobs", AMOUNTS)
    assert [labour[card.pk] for card in (done_later, not_done, no_job, free)] == [
        Decimal("15000.00"),
        Decimal("800.00"),
        Decimal("12500.00"),
        Decimal("0.00"),
    ]
