"""Reads for jobs: rules that read data, never change it (ADR-0005)."""

from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, replace
from urllib.parse import urlencode
from uuid import UUID

from django.db.models import (
    BooleanField,
    Case,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Value,
    When,
)
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from apps.core.pages import SEARCH, Chip, list_query, one_page
from apps.jobs.models import (
    Concern,
    ConcernStatus,
    FollowUpClosed,
    JobCard,
    JobCardStatus,
    JobCardStep,
    JobLine,
    StepKind,
)
from apps.vehicles.models import tidy_plate
from apps.vehicles.selectors import car_with_plate, cars_by_key

#: What a job card's page shows, in one query.
CARD_LINKS = ("car__car_model__brand", "customer", "lead_mechanic")
#: A car's visits, newest first: by the day it came in, then by the order cards were made.
NEWEST_FIRST = ("-admitted_date", "-id")
#: The most rows each section of a car's drawer shows; the rest are on its job card
#: (BOARD-15).
DRAWER_ROWS = 25
#: The board's address names its chip so (BOARD-17), and the cars with no lead mechanic by
#: this word (BOARD-16).
CHIP = "mechanic"
NO_MECHANIC = "none"
#: The Completed list's cards to a page (COMPLETED-22).
COMPLETED_PAGE_SIZE = 45
#: The Follow-up list's cars to a page (FOLLOW-9).
FOLLOW_UP_PAGE_SIZE = 45
#: The states that end a visit: a cancelled card is no visit (FOLLOW-2, JOB-49).
VISIT_ENDS = (JobCardStatus.SETTLED, JobCardStatus.NO_CHARGE)
#: The steps that end a visit, on the day it ended (FOLLOW-2, JOB-39).
VISIT_END_STEPS = (StepKind.SETTLED, StepKind.NO_CHARGE)


def floor(workshop, branch):
    """Every open job card of this branch: the list of the floor. The live board reads it, and
    the Live report will, so the two never disagree (R14).

    Each card comes with its car, model, brand and lead mechanic, its concerns and jobs in the
    order they were added (JOB-38), and `held_since`, the time of its newest On hold step. The
    card changed last comes first (BOARD-3). Three queries, however many cars. Never the
    customer: no board shows who the customer is (BOARD-12)."""
    held_since = (
        JobCardStep.objects.for_workshop(workshop)
        .filter(job_card=OuterRef("pk"), kind=StepKind.ON_HOLD)
        .order_by("-id")
        .values("at")[:1]
    )
    return (
        JobCard.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(status=JobCardStatus.OPEN)
        .select_related("car__car_model__brand", "lead_mechanic")
        .annotate(held_since=Subquery(held_since))
        .prefetch_related(
            Prefetch("concerns", queryset=Concern.objects.for_workshop(workshop).order_by("id")),
            Prefetch("job_lines", queryset=JobLine.objects.for_workshop(workshop).order_by("id")),
        )
        .order_by("-changed_at", "-id")
    )


def _chip_key(card):
    """The chip a card is under: its lead mechanic's key, or No mechanic (BOARD-16)."""
    return str(card.lead_mechanic_id) if card.lead_mechanic_id else NO_MECHANIC


def board_query(chip="", search=""):
    """The chip or the search in the board's address, never both, because a search lights All
    (BOARD-17, BOARD-31); nothing for the whole board."""
    if search:
        return f"?{urlencode({SEARCH: search})}"
    return f"?{urlencode({CHIP: chip})}" if chip else ""


@dataclass(frozen=True)
class BoardCar:
    """One car on the board, with what its card and its drawer show (BOARD-8 to BOARD-15)."""

    card: JobCard
    days_in: int
    days_on_hold: int | None
    fixed: int
    concerns_count: int
    concerns: list
    jobs_count: int
    jobs: list

    @property
    def percent(self):
        """The share of concerns fixed, cut down and never rounded up, so 100 means every
        one is fixed (BOARD-10)."""
        return self.fixed * 100 // self.concerns_count if self.concerns_count else 0

    @property
    def done(self):
        return self.concerns_count > 0 and self.fixed == self.concerns_count

    @property
    def more_concerns(self):
        return self.concerns_count - len(self.concerns)

    @property
    def more_jobs(self):
        return self.jobs_count - len(self.jobs)

    @property
    def why(self):
        """Why the car waits, and for how long, like Parts, 8 days (BOARD-11)."""
        return _hold_why(self.card, self.days_on_hold)


def _days_on_hold(since, today):
    """Whole days since a car was put on hold, in India time: 0 on that day (BOARD-11)."""
    return (today - timezone.localdate(since)).days


def _hold_why(card, days):
    """Why a car on hold waits, and for how long, like Parts, 8 days, or its reason alone when it
    is not known since when (BOARD-11). The board and the job card say it the same way
    (JOB-67)."""
    reason = card.waits_for
    if days is None:
        return reason
    if days == 0:
        return _("%(reason)s, today") % {"reason": reason}
    return ngettext("%(reason)s, %(days)d day", "%(reason)s, %(days)d days", days) % {
        "reason": reason,
        "days": days,
    }


@dataclass(frozen=True)
class Board:
    """The live board as one person asked for it (BOARD-1 to BOARD-32): the count of its open
    cards, the chips, the search as its box shows it, and the cars of the lit chip or of the
    search in two groups."""

    in_workshop: int
    chips: list
    lit: str
    search: str
    workable: list
    on_hold: list

    @property
    def query(self):
        """The lit chip or the search in an address, so every action comes back to it
        (BOARD-17, BOARD-31)."""
        return board_query(self.lit, self.search)

    @property
    def nothing_found(self):
        """A search that found no car on the board (BOARD-31)."""
        return bool(self.search) and not self.workable and not self.on_hold

    @property
    def found(self):
        """How many cars the board shows: with a search, the cars it found, for the line a
        screen reader hears (BOARD-32)."""
        return len(self.workable) + len(self.on_hold)


def _board_car(card, today):
    concerns = list(card.concerns.all())
    jobs = list(card.job_lines.all())
    return BoardCar(
        card=card,
        # Whole days in India time; a hold never pauses it (BOARD-9).
        days_in=max((today - card.admitted_date).days, 0),
        days_on_hold=(
            _days_on_hold(card.held_since, today) if card.is_on_hold and card.held_since else None
        ),
        fixed=sum(1 for concern in concerns if concern.status == ConcernStatus.FIXED),
        concerns_count=len(concerns),
        concerns=concerns[:DRAWER_ROWS],
        jobs_count=len(jobs),
        jobs=jobs[:DRAWER_ROWS],
    )


def _chips(cars):
    """All first, then each mechanic who holds a car, by name whatever the capitals, then No
    mechanic, only while a car has none (BOARD-16). A mechanic turned off who still holds a car
    keeps theirs. The counts add up to All."""
    counts = Counter(_chip_key(car.card) for car in cars)
    names = {
        _chip_key(car.card): car.card.lead_mechanic.name for car in cars if car.card.lead_mechanic
    }
    mechanics = sorted(names, key=lambda key: (names[key].casefold(), key))
    # A chip's address never keeps the search: a chip ends it (BOARD-31).
    chips = [Chip("", _("All"), len(cars))]
    chips += [Chip(key, names[key], counts[key], board_query(key)) for key in mechanics]
    if counts[NO_MECHANIC]:
        query = board_query(NO_MECHANIC)
        chips.append(Chip(NO_MECHANIC, _("No mechanic"), counts[NO_MECHANIC], query, alert=True))
    return chips


def _found(card, words):
    """Whether every typed word is in the car's name or its plate, capitals or not, and a plate
    with or without its spaces and dashes, as it is saved (BOARD-31, JOB-16). Only what the card
    shows, never the customer (BOARD-12). `words` are each word as typed, in small letters, and
    tidied as a plate."""
    name = card.car.name.casefold()
    return all(word in name or (as_plate and as_plate in card.plate) for word, as_plate in words)


def live_board_for(workshop, branch, chip="", search=""):
    """The live board (BOARD-1 to BOARD-31): every open card of the branch, the ones that can be
    worked on first, each group in the order of its last change (BOARD-2, BOARD-3).

    `chip` shows only that mechanic's cars, in the same groups and order. A chip that is no
    longer there, like a mechanic whose last car left, shows All (BOARD-17). `search` shows only
    the cars it finds, from the whole board, so it lights All, and the chips still count every
    car (BOARD-31). With no car there is no chip and no search (BOARD-18, BOARD-31). It reads
    floor(), so its queries never grow (BOARD-30)."""
    today = timezone.localdate()
    cars = [_board_car(card, today) for card in floor(workshop, branch)]
    chips = _chips(cars) if cars else []
    typed = search.split() if cars else []
    words = [(word.casefold(), tidy_plate(word)) for word in typed]
    if words:
        lit = ""
        shown = [car for car in cars if _found(car.card, words)]
    else:
        lit = chip if chip in {other.key for other in chips[1:]} else ""
        shown = [car for car in cars if not lit or _chip_key(car.card) == lit]
    return Board(
        in_workshop=len(cars),
        chips=[replace(other, lit=other.key == lit) for other in chips],
        lit=lit,
        search=" ".join(typed),
        workable=[car for car in shown if car.card.can_be_worked_on],
        on_hold=[car for car in shown if car.card.is_on_hold],
    )


@dataclass(frozen=True)
class CardList:
    """A list of job cards as one person asked for it, the Completed list (COMPLETED-20 to
    COMPLETED-28) or the Follow-up list (FOLLOW-8 to FOLLOW-13): the count of cards on the list,
    the search as its box shows it, how many cards the search found, and one page of the cards."""

    count: int
    search: str
    found: int
    cards: list
    page: int
    pages: int

    @property
    def nothing_found(self):
        """A search that found no card on the list (COMPLETED-28, FOLLOW-13)."""
        return bool(self.search) and not self.found

    @property
    def query(self):
        """This page with this search, so every action comes back to it (COMPLETED-25)."""
        return list_query(self.search, self.page)

    @property
    def previous_query(self):
        return list_query(self.search, self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return list_query(self.search, self.page + 1) if self.page < self.pages else None


def _found_cards(words, *, by_phone=False):
    """Every typed word found in the card's plate, its job card number, its customer's name,
    or its car's brand, model, chassis code or VIN, capitals or not; a plate with or without
    its spaces and dashes, as it is saved (COMPLETED-24, JOB-16). `by_phone` finds the
    customer's number too, for a customer who calls (FOLLOW-11)."""
    found = Q()
    for word in words:
        one = (
            Q(number__icontains=word)
            | Q(customer__name__icontains=word)
            | Q(car__car_model__brand__name__icontains=word)
            | Q(car__car_model__name__icontains=word)
            | Q(car__chassis_code__icontains=word)
            | Q(car__vin__icontains=word)
        )
        if by_phone:
            one |= Q(customer__contact_number__icontains=word)
        if as_plate := tidy_plate(word):
            one |= Q(plate__contains=as_plate)
        found &= one
    return found


def completed_list_for(workshop, branch, search="", page=1):
    """The Completed list (COMPLETED-20): every completed job card of this branch, the cars
    waiting for their bill, the newest completed first, by the moment of its newest Completed
    step and then the newest card (COMPLETED-22), 45 to a page. A page that is not a number
    is the first, and one past the end is the last.

    `search` shows only the cards it finds (COMPLETED-24); the count stays the list's
    (COMPLETED-23). Three queries at most, however many cards (COMPLETED-31)."""
    completed_at = (
        JobCardStep.objects.for_workshop(workshop)
        .filter(job_card=OuterRef("pk"), kind=StepKind.COMPLETED)
        .order_by("-id")
        .values("at")[:1]
    )
    cards = (
        JobCard.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(status=JobCardStatus.COMPLETED)
    )
    typed = search.split()
    shown = cards.filter(_found_cards(typed)) if typed else cards
    shown = (
        shown.select_related("car__car_model__brand", "customer")
        .annotate(completed_at=Subquery(completed_at))
        .order_by(F("completed_at").desc(nulls_last=True), "-id")
    )
    shown = one_page(shown, page, COMPLETED_PAGE_SIZE)
    found = shown.paginator.count
    return CardList(
        count=cards.count() if typed else found,
        search=" ".join(typed),
        found=found,
        cards=list(shown.object_list),
        page=shown.number,
        pages=shown.paginator.num_pages,
    )


def _visits_that_ended(workshop, car):
    """A car's visits, newest first: its cards that ended settled or No charge (FOLLOW-2)."""
    return _visits(workshop, car).filter(status__in=VISIT_ENDS)


def last_visit(workshop, car):
    """A car's last visit: its newest card that ended settled or No charge, the one that came in
    last, and of one day the one made last (FOLLOW-2). None when it has none. Its follow-up is
    the car's; an older visit's never shows again."""
    return _visits_that_ended(workshop, car).first()


def _inspections_holding(workshop):
    """The inspection jobs on a card that is not cancelled. While one is there, Add the
    inspection keeps its visit's follow-up closed, and its No charge is never undone (FOLLOW-3,
    NOCHARGE-12)."""
    return (
        JobLine.objects.for_workshop(workshop)
        .filter(inspection_of__isnull=False)
        .exclude(job_card__status=JobCardStatus.CANCELLED)
    )


def follow_up_open(workshop):
    """Whether a visit's follow-up is open (FOLLOW-3): never closed, or closed by Add the
    inspection whose job is on no card that is not cancelled any more, because that card was
    cancelled or the job was taken off it. Its car may then be on the Follow-up list
    (FOLLOW-8). The one home of this rule, as a query: the list, the note and the services under
    their locks ask it, so they never disagree."""
    holding = _inspections_holding(workshop).filter(inspection_of=OuterRef("pk"))
    return Q(follow_up_closed="") | Q(
        Q(follow_up_closed=FollowUpClosed.INSPECTION_ADDED), ~Exists(holding)
    )


def follow_up_shown(workshop):
    """Whether the car's next card shows a visit's follow-up (FOLLOW-3, FOLLOW-7): it is open, or
    only Not coming back closed it, because a customer who said so may come back after all."""
    return follow_up_open(workshop) | Q(follow_up_closed=FollowUpClosed.NOT_COMING_BACK)


def _this_visit(workshop, visit):
    # not for_branch: a car's last visit may have been in another branch (FOLLOW-4).
    return JobCard.objects.for_workshop(workshop).filter(pk=visit.pk)


def is_follow_up_open(workshop, visit):
    """Whether this visit's follow-up is open now (FOLLOW-3), asked by the rule's own query."""
    return _this_visit(workshop, visit).filter(follow_up_open(workshop)).exists()


def is_follow_up_shown(workshop, visit):
    """Whether the car's next card shows this visit's follow-up now (FOLLOW-7), asked by the
    rule's own query."""
    return _this_visit(workshop, visit).filter(follow_up_shown(workshop)).exists()


def not_ended_card_of(workshop, car):
    """The car's newest card that has not ended, open or completed, in any branch; None when it
    has none. A car with one has come back, so it is on no Follow-up list (FOLLOW-8)."""
    return _visits(workshop, car).exclude(status__in=JobCardStatus.ended()).first()


def inspection_card_of(workshop, visit):
    """The job card that holds this visit's inspection now: the card of its inspection job that
    is not cancelled; None when no card holds it (FOLLOW-3, NOCHARGE-12)."""
    line = (
        _inspections_holding(workshop)
        .filter(inspection_of=visit)
        .select_related("job_card")
        .order_by("-id")
        .first()
    )
    return line.job_card if line is not None else None


def _end_steps(workshop):
    """The steps that ended a visit, newest first (FOLLOW-2)."""
    return (
        JobCardStep.objects.for_workshop(workshop).filter(kind__in=VISIT_END_STEPS).order_by("-id")
    )


def _with_its_end(visits, workshop):
    """Each visit with `ended_at`, the moment of its newest Settled or No charge step, so the
    day it ended (FOLLOW-2), and `no_charge_reason`, the reason of its newest No charge step
    while it is No charge, and "" for a settled visit (FOLLOW-4, FOLLOW-10)."""
    reason = (
        JobCardStep.objects.for_workshop(workshop)
        .filter(job_card=OuterRef("pk"), kind=StepKind.NO_CHARGE)
        .order_by("-id")
        .values("reason")[:1]
    )
    return visits.annotate(
        ended_at=Subquery(_end_steps(workshop).filter(job_card=OuterRef("pk")).values("at")[:1]),
        no_charge_reason=Case(
            When(status=JobCardStatus.NO_CHARGE, then=Subquery(reason)), default=Value("")
        ),
    )


def visit_ended_on(workshop, visit):
    """The day a visit ended, in India time: the day of its newest Settled or No charge step
    (FOLLOW-2). Its admitted date for a card with no such step, which only a test makes."""
    at = _end_steps(workshop).filter(job_card=visit).values_list("at", flat=True).first()
    return timezone.localdate(at) if at is not None else visit.admitted_date


def inspection_words(day):
    """The job Add the inspection writes, like Inspection on 12 Nov 2026, with the day the
    visit ended (FOLLOW-6)."""
    return gettext("Inspection on %(day)s") % {"day": date_format(day)}


@dataclass(frozen=True)
class FollowUp:
    """A car's follow-up as its next card shows it (FOLLOW-4 to FOLLOW-6): its last visit, with
    its customer, the day it ended and its reason when it ended No charge, and each job it left
    not done, in the visit's own order (JOB-57)."""

    visit: JobCard
    jobs: list

    @property
    def ended_on(self):
        """The day the visit ended, in India time (FOLLOW-2)."""
        return timezone.localdate(self.visit.ended_at) if self.visit.ended_at else None

    @property
    def offers_inspection(self):
        """Add the inspection, only after a visit that ended No charge (FOLLOW-6)."""
        return self.visit.is_no_charge


def follow_up_of(workshop, card):
    """The follow-up a job card that has not ended shows at its top (FOLLOW-4): its car's last
    visit's, when that visit left a job not done and the note still shows it (FOLLOW-1,
    FOLLOW-7); None otherwise. Two queries at most, whatever the car's history (FOLLOW-16)."""
    if card.has_ended:
        return None
    visit = (
        _with_its_end(_visits_that_ended(workshop, card.car_id), workshop)
        .select_related("customer")
        .annotate(shown=ExpressionWrapper(follow_up_shown(workshop), output_field=BooleanField()))
        .first()
    )
    if visit is None or not visit.shown:
        return None
    jobs = list(
        JobLine.objects.for_workshop(workshop).filter(job_card=visit, done=False).order_by("id")
    )
    return FollowUp(visit=visit, jobs=jobs) if jobs else None


def _waiting(workshop, branch):
    """The visits on the Follow-up list (FOLLOW-8): each car's last visit, when it was in this
    branch and left a job not done, its follow-up is open, and the car has no card that has not
    ended. The list and Not coming back's question both read it."""
    # A car's last visit is its newest in any branch (FOLLOW-2, ADR-0028), so the list keeps
    # only those in this branch, below.
    # not for_branch: each car's newest visit, wherever it was.
    last_visits = (
        JobCard.objects.for_workshop(workshop)
        .filter(status__in=VISIT_ENDS)
        .order_by("car", *NEWEST_FIRST)
        .distinct("car")
        .values("pk")
    )
    # not for_branch: a car that came back to any branch has left the list (FOLLOW-8).
    came_back = (
        JobCard.objects.for_workshop(workshop)
        .filter(car=OuterRef("car"))
        .exclude(status__in=JobCardStatus.ended())
    )
    not_done = JobLine.objects.for_workshop(workshop).filter(job_card=OuterRef("pk"), done=False)
    return (
        JobCard.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(pk__in=Subquery(last_visits))
        .filter(follow_up_open(workshop), Exists(not_done))
        .exclude(Exists(came_back))
    )


def on_the_follow_up_list(workshop, branch, visit):
    """Whether this visit's car is on the Follow-up list now (FOLLOW-8)."""
    return _waiting(workshop, branch).filter(pk=visit.pk).exists()


def follow_up_list_for(workshop, branch, search="", page=1):
    """The Follow-up list (FOLLOW-8): the cars whose last visit, in this branch, left a job not
    done, until they come back. Oldest first, by the moment its visit ended, then the newest card
    (FOLLOW-9), 45 to a page. A page that is not a number is the first, and one past the end is
    the last. Each visit comes with its car, model, brand and customer, `ended_at`,
    `no_charge_reason` and `jobs_not_done` (FOLLOW-10).

    `search` shows only the visits it finds (FOLLOW-11); the count stays the list's. Three
    queries, and one more for the list's own count with a search, however many cars
    (FOLLOW-16)."""
    visits = _waiting(workshop, branch)
    typed = search.split()
    shown = visits.filter(_found_cards(typed, by_phone=True)) if typed else visits
    not_done = JobLine.objects.for_workshop(workshop).filter(done=False).order_by("id")
    shown = (
        _with_its_end(shown, workshop)
        .select_related("car__car_model__brand", "customer")
        .prefetch_related(Prefetch("job_lines", queryset=not_done, to_attr="jobs_not_done"))
        .order_by(F("ended_at").asc(nulls_last=True), "-id")
    )
    shown = one_page(shown, page, FOLLOW_UP_PAGE_SIZE)
    found = shown.paginator.count
    return CardList(
        count=visits.count() if typed else found,
        search=" ".join(typed),
        found=found,
        cards=list(shown.object_list),
        page=shown.number,
        pages=shown.paginator.num_pages,
    )


def job_card(workshop, branch, key):
    """The job card with this key. Any other record answers "not found" (JOB-2)."""
    return get_object_or_404(
        JobCard.objects.for_workshop(workshop).for_branch(branch).select_related(*CARD_LINKS),
        pk=key,
    )


def saved_job_card(workshop, branch, key):
    """The job card saved under this key; None when none is. A form that makes a new
    record asks this first (JOB-42)."""
    return JobCard.objects.for_workshop(workshop).for_branch(branch).filter(pk=key).first()


def bill_total(workshop, card):
    """What a job card's bill adds up to, worked out from its rows each time it is read: the
    labour charge today, and the parts with Phase 6 (SETTLE-3). Never typed, never stored. Its
    home is here, under billing, because the job card's menu and No charge ask it too
    (NOCHARGE-3)."""
    return card.labour


def nothing_to_settle(total):
    """A bill of 0.00 is never settled (SETTLE-18), and only a card that comes to 0 may end as
    No charge (NOCHARGE-3), so Settle and No charge never show together. The bill page, the job
    card's menu and both services ask this one rule, so they never disagree."""
    return total <= 0


def open_card_of(workshop, car):
    """The car's open job card, in any branch of its workshop; None when it has none (JOB-4)."""
    # not for_branch: one open job card per car stays workshop-wide (ADR-0028).
    return JobCard.objects.for_workshop(workshop).filter(car=car, status=JobCardStatus.OPEN).first()


def cancelled_step(workshop, card):
    """Who cancelled this card, and when (JOB-51)."""
    return _step_of(workshop, card, StepKind.CANCELLED)


def settled_step(workshop, card):
    """Who settled this card's bill, and when (SETTLE-23, SETTLE-36)."""
    return _step_of(workshop, card, StepKind.SETTLED)


def completed_step(workshop, card):
    """Who marked this card completed, and when (COMPLETED-5)."""
    return _step_of(workshop, card, StepKind.COMPLETED)


def no_charge_step(workshop, card):
    """Why this card ended as No charge, who ended it, and when: its newest No charge step,
    which keeps the reason, so an undo loses none of it (NOCHARGE-7, NOCHARGE-11)."""
    return _step_of(workshop, card, StepKind.NO_CHARGE)


@dataclass(frozen=True)
class Held:
    """A card on hold as its own page shows it (JOB-67): why it waits and for how long, in the
    board's words (BOARD-11), and the step that put it on hold, for who and when."""

    why: str
    step: JobCardStep | None


def held(workshop, card):
    """A card on hold as its page shows it (JOB-67), or None for a card not on hold. Its days
    count from its newest On hold step, as the board's do (BOARD-11, BOARD-28)."""
    if not card.is_on_hold:
        return None
    step = _step_of(workshop, card, StepKind.ON_HOLD)
    days = _days_on_hold(step.at, timezone.localdate()) if step else None
    return Held(why=_hold_why(card, days), step=step)


#: The Completed list's page: the tab its pages light, and a completed card's (JOB-63).
COMPLETED_LIST = "jobs:completed_list"


def own_tab_of(card):
    """The tab a job card's pages light when it is not the home tab: Completed, for a completed
    card's job card and bill, so one tap goes back to the list (COMPLETED-27, JOB-63). A role
    with no such tab lights its home tab."""
    return COMPLETED_LIST if card.is_completed else None


def _step_of(workshop, card, kind):
    """The newest step of this kind, so a step that comes again later is read as it is now."""
    return (
        JobCardStep.objects.for_workshop(workshop)
        .filter(job_card=card, kind=kind)
        .select_related("by")
        .order_by("-id")
        .first()
    )


@dataclass(frozen=True)
class Unfilled:
    """One thing still not filled on a job card (SETTLE-11): what kind of thing, what is
    missing, and for a concern or a job its own words. The card's own boxes have no name."""

    kind: str
    missing: str
    name: str = ""


def unfilled(workshop, card):
    """What is still not filled on this job card, in the order someone would fix it
    (SETTLE-10 to SETTLE-13): its car's VIN, its own boxes, then each concern not marked
    Fixed and each job not done, in the job card's own order (JOB-57). Only the settle box
    reads it: no list of settled bills with gaps is kept.

    The VIN is the car's, so once it is saved, Known plate fills it at the car's next
    visit. A labour charge of 0 is asked for only when a done job is listed: a card with no
    done job is a parts-only bill, where 0 is right (v1). A job not done stays off the bill
    (JOB-69), so naming it here is the last check that it really was not done."""
    jobs = list(JobLine.objects.for_workshop(workshop).filter(job_card=card).order_by("id"))
    found = []
    if not card.car.vin:
        found.append(Unfilled("vin", _("no VIN")))
    if card.mileage is None:
        found.append(Unfilled("mileage", _("no mileage")))
    if card.lead_mechanic_id is None:
        found.append(Unfilled("mechanic", _("no lead mechanic")))
    if not card.labour and any(job.done for job in jobs):
        found.append(Unfilled("labour", _("no labour charge")))
    found += [
        Unfilled("concern", _("not fixed"), concern.text)
        for concern in Concern.objects.for_workshop(workshop)
        .filter(job_card=card)
        .exclude(status=ConcernStatus.FIXED)
        .order_by("id")
    ]
    found += [Unfilled("job", _("not done"), job.text) for job in jobs if not job.done]
    return found


def _visits(workshop, car):
    # not for_branch: a car's visits span its workshop's branches (ADR-0006, ADR-0028).
    return JobCard.objects.for_workshop(workshop).filter(car=car).order_by(*NEWEST_FIRST)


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
    visits = _visits(workshop, car)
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
    visits = _visits(workshop, car).exclude(status=JobCardStatus.CANCELLED)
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
