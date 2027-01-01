"""Reads of Follow-up (ADR-0005, docs/rules/follow-up.md): the jobs that a car's last visit left not
done, the note about them on its next job card, and the list of the cars that have not come back."""

from dataclasses import dataclass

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
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext

from apps.core.pages import one_page
from apps.jobs.models import (
    FollowUpClosed,
    JobCard,
    JobCardStatus,
    JobCardStep,
    JobLine,
    StepKind,
)
from apps.jobs.selectors import NEWEST_FIRST, CardList, found_cards, visits_of

#: The Follow-up list's cars to a page (FOLLOW-9).
FOLLOW_UP_PAGE_SIZE = 45
#: The states that end a visit: a cancelled card is no visit (FOLLOW-2, JOB-49).
VISIT_ENDS = (JobCardStatus.SETTLED, JobCardStatus.NO_CHARGE)
#: The steps that end a visit, on the day it ended (FOLLOW-2, JOB-39).
VISIT_END_STEPS = (StepKind.SETTLED, StepKind.NO_CHARGE)


def _visits_that_ended(workshop, car):
    """A car's visits, newest first: its cards that ended settled or No charge (FOLLOW-2)."""
    return visits_of(workshop, car).filter(status__in=VISIT_ENDS)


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
    return visits_of(workshop, car).exclude(status__in=JobCardStatus.ended()).first()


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
    shown = visits.filter(found_cards(typed, by_phone=True)) if typed else visits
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
