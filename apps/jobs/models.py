"""One visit of one car: the job card and its rows (docs/rules/job-card.md, ADR-0030), and the
workshop's own settings for them (docs/rules/parts.md, PART-32).

A job card builds on BranchModel. A row of a job card builds on WorkshopModel, with no
branch link of its own: it reaches its branch through its card, so that fact has one home.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.money import MoneyField
from apps.core.text import tidy_spaces
from apps.staff.models import StaffMember
from apps.vehicles.models import PLATE_MAX_LENGTH, Car, Customer
from apps.workshops.constraints import SameWorkshop
from apps.workshops.models import BranchModel, WorkshopModel

NUMBER_LETTERS = "JC"
MILEAGE_MAX = 2_000_000
#: The longest job and the longest concern (JOB-34). A bill keeps a job's words, so its line is as
#: long (SETTLE-74).
JOB_MAX_LENGTH = 150
CONCERN_MAX_LENGTH = 255


def number_from(count):
    """A job card's number, like JC-0027: at least four digits, then it grows (JOB-5)."""
    return f"{NUMBER_LETTERS}-{count:04d}"


class NumberCounter(BranchModel):
    """The last job card number given in a branch (JOB-6).

    A row locked in the same transaction as the job card, so two cards never take one
    number and a save that fails uses none. A PostgreSQL sequence would skip a number when
    a save fails.
    """

    last_number = models.PositiveIntegerField(_("last number"), default=0, db_default=0)

    class Meta(BranchModel.Meta):
        verbose_name = _("number counter")
        verbose_name_plural = _("number counters")
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch"], name="jobs_numbercounter_one_per_branch"),
        ]

    def __str__(self):
        return number_from(self.last_number)


class JobCardStatus(models.TextChoices):
    """A job card's state (JOB-3). An open card is on the floor, and may be on hold (BOARD-19).
    A completed card's work is done: it waits for its bill on the Completed list
    (COMPLETED-1). Settled ends it with its bill (SETTLE-23), No charge with nothing to pay
    after someone looked at the car (NOCHARGE-1), and Cancelled with no bill (JOB-49).
    """

    OPEN = "open", _("Open")
    COMPLETED = "completed", _("Completed")
    CANCELLED = "cancelled", _("Cancelled")
    SETTLED = "settled", _("Settled")
    NO_CHARGE = "no_charge", _("No charge")

    @classmethod
    def ended(cls):
        """The states that end a card: it is locked, and never back on the floor."""
        return [cls.SETTLED, cls.NO_CHARGE, cls.CANCELLED]


#: The longest note of a hold for another reason (BOARD-21).
HOLD_NOTE_MAX_LENGTH = 100
#: The most a markup may be, v1's: a fourth digit is a slip of the keyboard, never a price.
MARKUP_MOST = 999


class HoldReason(models.TextChoices):
    """Why a car on hold waits (BOARD-19): its parts, or something else, said in a note."""

    PARTS = "parts", _("Parts")
    OTHER = "other", _("Other")


def a_note_only_for_other():
    """Other always has its note, and Parts, or no hold at all, never has one (BOARD-21). A
    job card and its On hold step both keep this."""
    return Q(hold=HoldReason.OTHER, hold_note__regex=r"\S") | (
        ~Q(hold=HoldReason.OTHER) & Q(hold_note="")
    )


class FollowUpClosed(models.TextChoices):
    """How a visit's follow-up was closed (FOLLOW-3). Do not show again, on the note, hides it for
    good. Not coming back takes the car off the Follow-up list for good, and the car's next card
    still shows the note. Add the inspection closes it while its inspection job is on a card that
    is not cancelled."""

    CLOSED = "closed", _("Closed")
    INSPECTION_ADDED = "inspection_added", _("Inspection added")
    NOT_COMING_BACK = "not_coming_back", _("Not coming back")


class JobCard(BranchModel):
    """One visit of one car to one branch (JOB-1). It is never deleted (JOB-49).

    It keeps what is true of the visit, like the plate it came with. What is true of the
    car lives on the car (JOB-12, JOB-13).
    """

    number = models.CharField(_("job card number"), max_length=20, editable=False)
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=JobCardStatus,
        default=JobCardStatus.OPEN,
        db_default=JobCardStatus.OPEN,
        editable=False,
    )
    car = models.ForeignKey(
        Car, on_delete=models.PROTECT, related_name="job_cards", verbose_name=_("car")
    )
    plate = models.CharField(_("plate number"), max_length=PLATE_MAX_LENGTH)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="job_cards",
        null=True,
        blank=True,
        verbose_name=_("customer"),
    )
    lead_mechanic = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="job_cards",
        null=True,
        blank=True,
        verbose_name=_("lead mechanic"),
    )
    admitted_date = models.DateField(_("admitted date"))
    # A whole number of kilometres at this visit. Empty when the odometer does not work
    # or was not read, and settling warns about that (JOB-22).
    mileage = models.PositiveIntegerField(
        _("mileage"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(MILEAGE_MAX)],
    )
    note = models.CharField(_("internal note"), max_length=255, blank=True)
    cancel_reason = models.CharField(_("reason"), max_length=255, blank=True, editable=False)
    # Empty when the card is not on hold. Only a service changes them, with their step
    # (BOARD-28), so no form can take them by mistake.
    hold = models.CharField(
        _("on hold"), max_length=20, choices=HoldReason, blank=True, editable=False
    )
    hold_note = models.CharField(
        _("what it waits for"), max_length=HOLD_NOTE_MAX_LENGTH, blank=True, editable=False
    )
    # The card's last change (BOARD-3): it was made, a box, a concern or a job changed, or it
    # went on hold or came off. The live board puts the card changed last first.
    changed_at = models.DateTimeField(_("last change"), default=timezone.now, editable=False)
    # How this visit's follow-up was closed, who closed it and when (FOLLOW-3). Empty while it is
    # open, and on a card that has left no follow-up. Only a service changes them. Their defaults
    # in the database let code that does not know them yet still save a card, as during a deploy.
    follow_up_closed = models.CharField(
        _("follow-up closed"),
        max_length=20,
        choices=FollowUpClosed,
        blank=True,
        default="",
        db_default="",
        editable=False,
    )
    follow_up_closed_at = models.DateTimeField(
        _("follow-up closed at"), null=True, blank=True, editable=False
    )
    follow_up_closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("follow-up closed by"),
    )

    #: The jobs that a save took off this card, as they went: only the card that the save answers
    #: with has any, for its notice (JOB-36).
    taken_off = ()

    class Meta(BranchModel.Meta):
        verbose_name = _("job card")
        verbose_name_plural = _("job cards")
        # A plate no car has today is looked for among the job cards (KNOWN-1).
        indexes = [models.Index(fields=["workshop", "plate"], name="jobs_jobcard_plate")]
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("car", name="jobs_jobcard_car_same_workshop"),
            SameWorkshop("customer", name="jobs_jobcard_customer_same_workshop"),
            SameWorkshop("lead_mechanic", name="jobs_jobcard_lead_mechanic_same_workshop"),
            models.UniqueConstraint(
                fields=["car"],
                condition=Q(status="open"),
                name="jobs_jobcard_one_open_per_car",
                violation_error_message=_("This car already has an open job card."),
            ),
            models.UniqueConstraint(fields=["branch", "number"], name="jobs_jobcard_number_once"),
            # So a bill can be kept in its card's branch by PostgreSQL (SameBranch, ADR-0032).
            models.UniqueConstraint(fields=["branch", "id"], name="jobs_jobcard_branch_id"),
            models.CheckConstraint(
                condition=Q(status__in=JobCardStatus.values),
                name="jobs_jobcard_status_known",
            ),
            models.CheckConstraint(
                condition=Q(plate__regex=r"^[A-Z0-9]+$"),
                name="jobs_jobcard_plate_form",
            ),
            models.CheckConstraint(
                condition=Q(mileage__isnull=True) | Q(mileage__gte=1, mileage__lte=MILEAGE_MAX),
                name="jobs_jobcard_mileage_in_range",
            ),
            models.CheckConstraint(
                condition=(
                    (~Q(status=JobCardStatus.CANCELLED) & Q(cancel_reason=""))
                    | Q(status=JobCardStatus.CANCELLED, cancel_reason__regex=r"\S")
                ),
                name="jobs_jobcard_cancelled_has_a_reason",
            ),
            models.CheckConstraint(
                condition=Q(hold="") | Q(hold__in=HoldReason.values),
                name="jobs_jobcard_hold_known",
            ),
            # Only an open card is ever on hold: a completed or ended one never is (BOARD-26,
            # COMPLETED-3).
            models.CheckConstraint(
                condition=Q(hold="") | Q(status=JobCardStatus.OPEN),
                name="jobs_jobcard_on_hold_only_when_open",
            ),
            models.CheckConstraint(
                condition=a_note_only_for_other(), name="jobs_jobcard_hold_note_only_for_other"
            ),
            models.CheckConstraint(
                condition=Q(follow_up_closed="") | Q(follow_up_closed__in=FollowUpClosed.values),
                name="jobs_jobcard_follow_up_closed_known",
            ),
            # How, who and when are kept together, or none of them (FOLLOW-3).
            models.CheckConstraint(
                condition=(
                    Q(
                        follow_up_closed="",
                        follow_up_closed_at__isnull=True,
                        follow_up_closed_by__isnull=True,
                    )
                    | (
                        ~Q(follow_up_closed="")
                        & Q(follow_up_closed_at__isnull=False, follow_up_closed_by__isnull=False)
                    )
                ),
                name="jobs_jobcard_follow_up_closed_whole",
            ),
        ]

    def __str__(self):
        return self.number

    @property
    def is_open(self):
        """On the floor: its work is not done yet (JOB-3). A car has one at a time (JOB-4)."""
        return self.status == JobCardStatus.OPEN

    @property
    def is_completed(self):
        """Its work is done, and it waits for its bill (COMPLETED-1)."""
        return self.status == JobCardStatus.COMPLETED

    @property
    def has_ended(self):
        """Settled, No charge or cancelled: locked, and never back on the floor (JOB-3)."""
        return self.status in JobCardStatus.ended()

    @property
    def is_settled(self):
        return self.status == JobCardStatus.SETTLED

    @property
    def is_cancelled(self):
        return self.status == JobCardStatus.CANCELLED

    @property
    def is_no_charge(self):
        return self.status == JobCardStatus.NO_CHARGE

    @property
    def has_no_bill(self):
        """Cancelled or No charge: it ended with no bill, so its menu has no Bill, its bill's
        address opens the card, unless a bill of it was cancelled first, and its PDF is not found
        (SETTLE-4, NOCHARGE-8)."""
        return self.status in (JobCardStatus.CANCELLED, JobCardStatus.NO_CHARGE)

    @property
    def is_on_hold(self):
        return bool(self.hold)

    @property
    def can_be_worked_on(self):
        """Open and not on hold, so its mechanic can work on it now (BOARD-2). The one home of
        this rule: the live board reads it, and the Live report will."""
        return self.is_open and not self.is_on_hold

    @property
    def waits_for(self):
        """What a car on hold waits for, in words: Parts, or the note of Other (BOARD-11)."""
        return self.hold_note or self.get_hold_display()


class ConcernStatus(models.TextChoices):
    """Each with its word and its colour (JOB-33)."""

    PENDING = "pending", _("Pending")
    WORKING = "working", _("Working")
    FIXED = "fixed", _("Fixed")


class Concern(WorkshopModel):
    """One thing the customer reported (JOB-33). Rows sort by their key, which keeps the
    order they were added in (JOB-38)."""

    job_card = models.ForeignKey(
        JobCard, on_delete=models.PROTECT, related_name="concerns", verbose_name=_("job card")
    )
    text = models.CharField(_("concern"), max_length=CONCERN_MAX_LENGTH)
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=ConcernStatus,
        default=ConcernStatus.PENDING,
        db_default=ConcernStatus.PENDING,
    )

    class Meta(WorkshopModel.Meta):
        ordering = ["id"]
        verbose_name = _("concern")
        verbose_name_plural = _("concerns")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("job_card", name="jobs_concern_job_card_same_workshop"),
            models.UniqueConstraint(Lower("text"), "job_card", name="jobs_concern_text_once"),
            models.CheckConstraint(condition=Q(text__regex=r"\S"), name="jobs_concern_text_given"),
            models.CheckConstraint(
                condition=Q(status__in=ConcernStatus.values), name="jobs_concern_status_known"
            ),
        ]

    def __str__(self):
        return self.text

    def clean(self):
        self.text = tidy_spaces(self.text)


class JobLine(WorkshopModel):
    """One job the car needs or got, in words (JOB-34), done or not (JOB-68), with its amount
    (JOB-73, ADR-0051). One that the customer does not want now is for later (JOB-75)."""

    job_card = models.ForeignKey(
        JobCard, on_delete=models.PROTECT, related_name="job_lines", verbose_name=_("job card")
    )
    text = models.CharField(_("job"), max_length=JOB_MAX_LENGTH)
    # Its Done tick. A new job is not done until someone ticks it, so a bill never shows work
    # that was not done (JOB-68, JOB-69, ADR-0042).
    done = models.BooleanField(_("done"), default=False, db_default=False)
    # What the customer pays for it: the quote before the work, and the charge once it is done.
    # Empty is not priced yet, and 0 is typed on purpose, when its labour sits on another job
    # (JOB-73).
    amount = MoneyField(_("amount"), allow_zero=True, null=True, blank=True)
    # Who put it off for later, and when; both empty while it is not (JOB-75). Only a service
    # changes them.
    later_at = models.DateTimeField(_("put off at"), null=True, blank=True, editable=False)
    later_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("put off by"),
    )
    # The visit whose inspection this job is, when Add the inspection wrote it (FOLLOW-6). While
    # it is on a card that is not cancelled, that visit's follow-up stays closed, and its No
    # charge is never undone (FOLLOW-3, NOCHARGE-12). Only a service sets it, and new words keep
    # it.
    inspection_of = models.ForeignKey(
        JobCard,
        on_delete=models.PROTECT,
        related_name="inspections",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("inspection of"),
    )

    class Meta(WorkshopModel.Meta):
        ordering = ["id"]
        verbose_name = _("job line")
        verbose_name_plural = _("job lines")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("job_card", name="jobs_jobline_job_card_same_workshop"),
            SameWorkshop("inspection_of", name="jobs_jobline_inspection_of_same_workshop"),
            models.UniqueConstraint(Lower("text"), "job_card", name="jobs_jobline_text_once"),
            models.CheckConstraint(condition=Q(text__regex=r"\S"), name="jobs_jobline_text_given"),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="jobs_jobline_amount_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            models.CheckConstraint(
                condition=(
                    Q(later_at__isnull=True, later_by__isnull=True)
                    | Q(later_at__isnull=False, later_by__isnull=False)
                ),
                name="jobs_jobline_later_whole",
            ),
            models.CheckConstraint(
                condition=Q(later_at__isnull=True) | Q(done=False),
                name="jobs_jobline_done_or_later",
            ),
        ]

    def __str__(self):
        return self.text

    def clean(self):
        self.text = tidy_spaces(self.text)

    @property
    def later(self):
        """The customer does not want it now: it counts in no total and is never on the bill
        (JOB-75)."""
        return self.later_at is not None


class StepKind(models.TextChoices):
    """The steps a job card has today (JOB-39): No charge and its undo too (NOCHARGE-6,
    NOCHARGE-11), Bill cancelled, when a settled card's bill is cancelled (SETTLE-59), and Price
    changed, when a saved amount becomes another or goes (JOB-78). Part ordered and received come
    with parts (Phase 6)."""

    CAR_IN = "car_in", _("Car in")
    CONCERN_PENDING = "concern_pending", _("Concern pending")
    CONCERN_WORKING = "concern_working", _("Concern working")
    CONCERN_FIXED = "concern_fixed", _("Concern fixed")
    ON_HOLD = "on_hold", _("On hold")
    OFF_HOLD = "off_hold", _("Off hold")
    COMPLETED = "completed", _("Completed")
    COMPLETION_UNDONE = "completion_undone", _("Completion undone")
    CANCELLED = "cancelled", _("Cancelled")
    SETTLED = "settled", _("Settled")
    BILL_CANCELLED = "bill_cancelled", _("Bill cancelled")
    NO_CHARGE = "no_charge", _("No charge")
    NO_CHARGE_UNDONE = "no_charge_undone", _("No charge undone")
    PRICE_CHANGED = "price_changed", _("Price changed")


#: An amount as a step keeps it: with its paise, like 1800.00.
KEPT_AMOUNT = r"[0-9]+\.[0-9]{2}"

#: The step that says a concern reached this status.
CONCERN_STEPS = {
    ConcernStatus.PENDING: StepKind.CONCERN_PENDING,
    ConcernStatus.WORKING: StepKind.CONCERN_WORKING,
    ConcernStatus.FIXED: StepKind.CONCERN_FIXED,
}


class JobCardStep(WorkshopModel):
    """One change in a job card's life, with its time (JOB-39).

    It keeps who acted, by login, and the lead mechanic at that moment, because a shared
    Floor login says only its own name, like Floor tablet (JOB-40). It cannot be filled in
    later.
    """

    job_card = models.ForeignKey(
        JobCard, on_delete=models.PROTECT, related_name="steps", verbose_name=_("job card")
    )
    kind = models.CharField(_("kind"), max_length=30, choices=StepKind)
    concern = models.ForeignKey(
        Concern,
        on_delete=models.CASCADE,
        related_name="steps",
        null=True,
        blank=True,
        verbose_name=_("concern"),
    )
    at = models.DateTimeField(_("at"), default=timezone.now)
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", verbose_name=_("by")
    )
    mechanic = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        verbose_name=_("lead mechanic"),
    )
    # An On hold step keeps the hold as it was put on, so a later change never rewrites
    # its history (BOARD-28). Every other step has none.
    hold = models.CharField(_("on hold"), max_length=20, choices=HoldReason, blank=True)
    hold_note = models.CharField(
        _("what it waits for"), max_length=HOLD_NOTE_MAX_LENGTH, blank=True
    )
    # A No charge step keeps its reason, so an undo loses nothing: the card itself keeps none
    # (NOCHARGE-5, NOCHARGE-11). Every other step has none. Its default in the database lets code
    # that does not know the column yet still save a step, as during a deploy.
    reason = models.CharField(_("reason"), max_length=255, blank=True, default="", db_default="")
    # A Price changed step says which job it is about, in words, because the job may go, and what it
    # came to before and after (JOB-78): each as it was saved, like 1800.00, and nothing after one
    # that was emptied or went with its job. Every other step has none of the three.
    about = models.CharField(
        _("what it is about"), max_length=255, blank=True, default="", db_default=""
    )
    was = models.CharField(_("before"), max_length=255, blank=True, default="", db_default="")
    now = models.CharField(_("after"), max_length=255, blank=True, default="", db_default="")

    class Meta(WorkshopModel.Meta):
        ordering = ["id"]
        verbose_name = _("step")
        verbose_name_plural = _("steps")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("job_card", name="jobs_jobcardstep_job_card_same_workshop"),
            SameWorkshop("concern", name="jobs_jobcardstep_concern_same_workshop"),
            SameWorkshop("mechanic", name="jobs_jobcardstep_mechanic_same_workshop"),
            models.CheckConstraint(
                condition=Q(kind__in=StepKind.values), name="jobs_jobcardstep_kind_known"
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind__in=list(CONCERN_STEPS.values()), concern__isnull=False)
                    | (~Q(kind__in=list(CONCERN_STEPS.values())) & Q(concern__isnull=True))
                ),
                name="jobs_jobcardstep_concern_when_about_one",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=StepKind.ON_HOLD, hold__in=HoldReason.values)
                    | (~Q(kind=StepKind.ON_HOLD) & Q(hold=""))
                ),
                name="jobs_jobcardstep_hold_only_on_hold",
            ),
            models.CheckConstraint(
                condition=a_note_only_for_other(),
                name="jobs_jobcardstep_hold_note_only_for_other",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=StepKind.NO_CHARGE, reason__regex=r"\S")
                    | (~Q(kind=StepKind.NO_CHARGE) & Q(reason=""))
                ),
                name="jobs_jobcardstep_reason_only_on_no_charge",
            ),
            # A first price leaves no step, and neither does one that stays as it was (JOB-78).
            models.CheckConstraint(
                condition=(
                    (
                        Q(
                            kind=StepKind.PRICE_CHANGED,
                            about__regex=r"\S",
                            was__regex=rf"^{KEPT_AMOUNT}$",
                            now__regex=rf"^({KEPT_AMOUNT})?$",
                        )
                        & ~Q(was=F("now"))
                    )
                    | (~Q(kind=StepKind.PRICE_CHANGED) & Q(about="", was="", now=""))
                ),
                name="jobs_jobcardstep_a_price_says_what_changed",
            ),
        ]

    def __str__(self):
        return self.get_kind_display()


class JobsSettings(WorkshopModel):
    """A workshop's own settings for its job cards (ADR-0024): its spare parts markup (PART-32).

    A workshop has its row from the first time an owner typed the markup. With none, or with an
    empty one, nothing fills a price: no workshop's prices come from a number that it did not choose
    (ADR-0052). Only save_spare_markup() writes it, and it is never in the admin: platform staff
    never change a workshop's settings (ADR-0023)."""

    spare_markup = models.PositiveSmallIntegerField(
        _("spare parts markup"),
        null=True,
        blank=True,
        validators=[MaxValueValidator(MARKUP_MOST)],
        help_text=_("The whole percent put on what a shop asks for a spare part."),
    )

    class Meta(WorkshopModel.Meta):
        verbose_name = _("job card settings")
        verbose_name_plural = _("job card settings")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.UniqueConstraint(fields=["workshop"], name="jobs_jobssettings_one_each"),
            models.CheckConstraint(
                condition=Q(spare_markup__lte=MARKUP_MOST), name="jobs_jobssettings_markup_most"
            ),
        ]

    def __str__(self):
        return str(self.workshop)
