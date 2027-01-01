"""Reads for jobs: rules that read data, never change it (ADR-0005). The live board, the Completed
list, and a job card with its steps and what its bill comes to. What a plate names is in
known_plate_selectors.py, and what a visit left not done in follow_up_selectors.py: both stand on
this file, and it needs neither."""

from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal
from urllib.parse import urlencode

from django.db.models import F, OuterRef, Prefetch, Q, Subquery
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from apps.core.pages import SEARCH, Chip, list_query, one_page
from apps.core.stamps import stamp_of
from apps.jobs.models import (
    Concern,
    ConcernStatus,
    JobCard,
    JobCardStatus,
    JobCardStep,
    JobLine,
    StepKind,
)
from apps.vehicles.models import tidy_plate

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
    #: The jobs put off for later, in words: no rows, and in no count (BOARD-14).
    later: list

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
    every_job = list(card.job_lines.all())
    jobs = [job for job in every_job if not job.later]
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
        later=[job.text for job in every_job if job.later],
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


def found_cards(words, *, by_phone=False):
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
    shown = cards.filter(found_cards(typed)) if typed else cards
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


def charged_jobs(workshop, card):
    """What this card's bill charges for the work, in the order it prints: the words of each done
    job with its amount, because a job not done never prints and is never charged (SETTLE-1,
    JOB-69). Their sum is the labour charge (JOB-74). One with no amount yet adds nothing, and
    stops the settle (SETTLE-55). Its home is here, under billing, which makes the bill's lines
    from it (SETTLE-74), because the job card's menu and No charge ask what the card comes to
    (NOCHARGE-3)."""
    jobs = (
        JobLine.objects.for_workshop(workshop)
        .filter(job_card=card, done=True)
        .order_by("id")
        .values_list("text", "amount")
    )
    return [(text, amount or Decimal("0")) for text, amount in jobs]


def bill_total(workshop, card):
    """What a job card's bill comes to: all that it charges, added up each time it is read, the
    jobs today and the parts with Phase 6 (SETTLE-3). Never typed, never stored."""
    return sum((amount for _words, amount in charged_jobs(workshop, card)), Decimal("0"))


def nothing_to_settle(total):
    """A bill of 0.00 is never settled (SETTLE-18), and only a card that comes to 0 may end as
    No charge (NOCHARGE-3), so Settle and No charge never show together. The bill page, the job
    card's menu and both services ask this one rule, so they never disagree."""
    return total <= 0


def no_charge_offered(workshop, card):
    """Whether this card may end as No charge now: it has not ended, and it comes to 0, worked
    out as its bill's total is, so No charge never shows beside Settle (NOCHARGE-3). The
    service asks the same again under the card's lock."""
    return not card.has_ended and nothing_to_settle(bill_total(workshop, card))


def visits_of(workshop, car):
    """Every job card of a car, newest first, whatever its state. Known plate and Follow-up both
    read a car's history from here."""
    # not for_branch: a car's visits span its workshop's branches (ADR-0006, ADR-0028).
    return JobCard.objects.for_workshop(workshop).filter(car=car).order_by(*NEWEST_FIRST)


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
    missing, and for a concern or a job its own words. The card's own boxes have no name. One that
    `stops` the settle is money that nobody typed yet; the others only need a look (SETTLE-72)."""

    kind: str
    missing: str
    name: str = ""
    stops: bool = False


def _jobs_of(workshop, card):
    return list(JobLine.objects.for_workshop(workshop).filter(job_card=card).order_by("id"))


def what_stops_a_settle(workshop, card):
    """What this card's bill is never settled without, each by its own name (SETTLE-55): today each
    done job with no amount, and the parts' prices with them (Phase 6). A 0 typed on purpose is
    filled. The one home of it: Before you settle shows it first (SETTLE-72), and a settle sent
    anyway is refused."""
    return _stops_in(_jobs_of(workshop, card))


def _stops_in(jobs):
    return [
        Unfilled("amount", _("no amount"), job.text, stops=True)
        for job in jobs
        if job.done and job.amount is None
    ]


@dataclass(frozen=True)
class BeforeNoCharge:
    """What No charge's question says of a card's jobs before the card ends free (NOCHARGE-5): how
    many are not done, which stay for the car's next visit; and, so that no work ends free by
    mistake, each done one that nobody priced, and each priced one that nobody ticked, with its
    amount."""

    not_done: int
    not_priced: list
    not_ticked: list

    @property
    def stamp(self):
        """What the question said, in a few letters: another one when someone ticked, priced or
        added a job since (NOCHARGE-13)."""
        return stamp_of((self.not_done, self.not_priced, self.not_ticked))


def before_no_charge(workshop, card):
    jobs = _jobs_of(workshop, card)
    return BeforeNoCharge(
        not_done=sum(not job.done for job in jobs),
        not_priced=[thing.name for thing in _stops_in(jobs)],
        not_ticked=[
            f"{job.text} ({floatformat(job.amount, '-2g')})"
            for job in jobs
            if job.amount and not job.done and not job.later
        ],
    )


def unfilled(workshop, card):
    """What is still not filled on this job card (SETTLE-10 to SETTLE-13): first what stops its
    settle (SETTLE-72), then the rest, in the order someone would fix it: its car's VIN, its own
    boxes, each concern not marked Fixed and each job not done, in the job card's own order
    (JOB-57). Only the settle box reads it: no list of settled bills with gaps is kept.

    The VIN is the car's, so once it is saved, Known plate fills it at the car's next
    visit. A job not done stays off the bill (JOB-69), so naming it here, with the amount that it
    takes along (SETTLE-73), is the last check that it really was not done. One that was put off
    for later is not asked about (JOB-75)."""
    jobs = _jobs_of(workshop, card)
    found = _stops_in(jobs)
    if not card.car.vin:
        found.append(Unfilled("vin", _("no VIN")))
    if card.mileage is None:
        found.append(Unfilled("mileage", _("no mileage")))
    if card.lead_mechanic_id is None:
        found.append(Unfilled("mechanic", _("no lead mechanic")))
    found += [
        Unfilled("concern", _("not fixed"), concern.text)
        for concern in Concern.objects.for_workshop(workshop)
        .filter(job_card=card)
        .exclude(status=ConcernStatus.FIXED)
        .order_by("id")
    ]
    found += [
        Unfilled("job", _not_done_words(job), job.text)
        for job in jobs
        if not job.done and not job.later
    ]
    return found


def _not_done_words(job):
    """What is said of a job that is not done: how much it leaves off the bill, when it has an
    amount, because a forgotten tick costs just that (SETTLE-73)."""
    if not job.amount:
        return _("not done")
    return _("not done, so its %(amount)s is not on this bill") % {
        "amount": floatformat(job.amount, "-2g")
    }


@dataclass(frozen=True)
class OffTheBill:
    """What the total of a card's bill leaves out while it is a preview (SETTLE-76): how many jobs
    are not done, so they are not on it, and how many done ones have no amount yet, so it is too
    low."""

    not_done: int
    not_priced: int


def off_the_bill(workshop, card):
    """What a preview's total leaves out, or None when that is nothing (SETTLE-76). A job put off
    for later is left out on purpose, so it is not counted (JOB-75)."""
    jobs = _jobs_of(workshop, card)
    not_done = sum(not job.done and not job.later for job in jobs)
    not_priced = len(_stops_in(jobs))
    return OffTheBill(not_done, not_priced) if not_done or not_priced else None
