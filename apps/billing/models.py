"""A job card's bill, its lines, and the money paid for it (docs/rules/settle-bill.md, ADR-0032).

A settled bill keeps all that it said, and none of it ever changes by itself: its number, its
date, its own lines with their total (SETTLE-74, ADR-0050), the discount, who settled it and when,
and the copy of what it prints about the customer and the car (SETTLE-34); and for a bill settled
by mistake, who cancelled it, when and why (SETTLE-57, ADR-0043). Only a preview, which is no
record, has a total worked out from its job card's rows each time it is read (SETTLE-3). Beside
them, a workshop's own billing settings (ADR-0024).

Every query on bills, their lines or their payments says which bills it reads: not_cancelled() for
every report, total and list figure, or cancelled(), or a line above that says why it reads both
(SETTLE-69, tests/test_queries.py).
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import KeptForGood, KeptForGoodQuerySet
from apps.core.money import DECIMAL_PLACES, MoneyField, PaymentMethod
from apps.core.quantity import QUANTITY_DIGITS, QUANTITY_PLACES
from apps.jobs.models import JOB_MAX_LENGTH, JobCard
from apps.vehicles.models import PLATE_MAX_LENGTH
from apps.workshops.constraints import SameBranch, SameWorkshop
from apps.workshops.models import BranchModel, BranchQuerySet, WorkshopModel, WorkshopQuerySet

#: A bill's number, like INV-26-27-0045: at most 16 characters, as GST allows (SETTLE-31).
NUMBER_LETTERS = "INV"
NUMBER_MAX_LENGTH = 16
#: The longest reason a cancel keeps, as every reason a money change asks for (CHANGE-5).
CANCEL_REASON_MAX_LENGTH = 255
#: The shape of every number, which PostgreSQL checks: the letters, the year, a count.
NUMBER_SHAPE = rf"^{NUMBER_LETTERS}-[0-9]{{2}}-[0-9]{{2}}-[0-9]{{4,6}}$"
#: The large discount line of a workshop that never chose its own: v1's, a flat rupee line, an
#: owner's choice of 2026-08-10 in place of 30% of the bill (PAID-14, PAID-15).
LARGE_DISCOUNT_LINE = Decimal("3500")
NO_MONEY = Decimal("0")


def discount_of(total, payments):
    """The discount of a bill: the rest of its total, after what was paid by each method
    (SETTLE-19). `payments` are the amounts by method. The one place that says so, and net_of() the
    one that says it back, because both change when a bill has tax on it (GST, Phase 9)."""
    return total - sum(payments.values(), NO_MONEY)


def net_of(total, discount):
    """What the customer pays: a bill's total less its discount (SETTLE-7)."""
    return total - discount


def number_from(year, count):
    """A bill's number: INV, the financial year that starts in `year`, and a count of at
    least four digits (SETTLE-28). 2026 and 45 give INV-26-27-0045."""
    return f"{NUMBER_LETTERS}-{year % 100:02d}-{(year + 1) % 100:02d}-{count:04d}"


class BillCounter(BranchModel):
    """The last bill number given in a branch in one financial year (SETTLE-29).

    A row locked in the same transaction as the settle, so two bills never take one number
    and a settle that fails uses none. A PostgreSQL sequence would skip a number when a save
    fails. The year's first bill makes its row.
    """

    #: The year the financial year starts in: 2026 for 1 April 2026 to 31 March 2027.
    financial_year = models.PositiveSmallIntegerField(_("financial year"))
    last_number = models.PositiveIntegerField(_("last number"), default=0, db_default=0)

    class Meta(BranchModel.Meta):
        verbose_name = _("bill counter")
        verbose_name_plural = _("bill counters")
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["branch", "financial_year"], name="billing_billcounter_one_a_year"
            ),
        ]

    def __str__(self):
        return number_from(self.financial_year, self.last_number)


class BillQuerySet(BranchQuerySet):
    """Which bills a query reads (SETTLE-69): every query on bills chooses one, or says why it
    reads both."""

    def not_cancelled(self):
        """The bills that count: every report, total and list figure reads only these
        (SETTLE-58)."""
        return self.filter(cancelled_at__isnull=True)

    def cancelled(self):
        """Only the bills cancelled because they were settled by mistake (SETTLE-57)."""
        return self.filter(cancelled_at__isnull=False)


class BillRowQuerySet(WorkshopQuerySet):
    """Which rows of bills a query reads, their lines or their payments: a row counts only while its
    bill is not cancelled (SETTLE-58, SETTLE-69)."""

    def not_cancelled(self):
        return self.filter(bill__cancelled_at__isnull=True)

    def cancelled(self):
        return self.filter(bill__cancelled_at__isnull=False)


class Bill(BranchModel):
    """What a customer paid for one job card, once it is settled (SETTLE-1). A job card that
    is still open has a preview, which is no record at all (SETTLE-2). A bill settled by
    mistake is cancelled: it keeps everything, counts in nothing, and its job card may then
    be settled again under a new number (SETTLE-57 to SETTLE-59).

    Its branch is its job card's, by PostgreSQL (SameBranch). Its job card never reads it:
    jobs sits below billing (docs/ARCHITECTURE.md).
    """

    # Its own index: the one-bill rule below covers only the bills not cancelled, and a
    # card's cancelled bills are read by it too (SETTLE-66).
    job_card = models.ForeignKey(
        JobCard,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("job card"),
    )
    number = models.CharField(_("bill number"), max_length=NUMBER_MAX_LENGTH, editable=False)
    #: The date paid: a walk-in's bill is dated the day the customer paid (SETTLE-22).
    date = models.DateField(_("date"))
    #: When it was settled and by whom: the moment the money was typed in, which the edit
    #: window counts from and a back-dated bill is judged by (SETTLE-22, CHANGE-10, CHANGE-17).
    settled_at = models.DateTimeField(_("settled at"), default=timezone.now, editable=False)
    settled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("settled by"),
    )
    #: What its lines add up to, kept with them by the settle, and never changed (SETTLE-74). Its
    #: payments with its discount always come to the same (SETTLE-65). It has no default in the
    #: database, unlike the plate and the cancel below: code from before it, still running during a
    #: deploy, would save a bill with no lines, so its settle is refused, and nothing is saved.
    total = MoneyField(_("total"))
    discount = MoneyField(_("discount"), allow_zero=True)
    # The frozen copy: what the bill prints about the customer and the car, as it was when
    # the bill was settled (SETTLE-34).
    customer_name = models.CharField(_("customer name"), max_length=150, blank=True)
    brand = models.CharField(_("car brand"), max_length=100)
    car_model = models.CharField(_("car model"), max_length=100)
    # The plate it printed: its job card may change after a cancel, even move to another car
    # (KNOWN-14), and a cancelled bill still shows and is found by what it printed. Its default
    # in the database lets older code still save a bill.
    plate = models.CharField(
        _("plate number"), max_length=PLATE_MAX_LENGTH, blank=True, default="", db_default=""
    )
    #: The visit's kilometres, as the job card had them; empty when nobody read them (JOB-22).
    mileage = models.PositiveIntegerField(_("mileage"), null=True, blank=True)
    # A bill settled by mistake and cancelled keeps all of the above; these say who cancelled
    # it, when and why, and stay empty while it counts (SETTLE-57). Each has a default in the
    # database, so code that does not know them yet still saves a bill, as during a deploy.
    cancelled_at = models.DateTimeField(_("cancelled at"), null=True, blank=True, editable=False)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("cancelled by"),
    )
    cancel_reason = models.CharField(
        _("reason"),
        max_length=CANCEL_REASON_MAX_LENGTH,
        blank=True,
        default="",
        db_default="",
        editable=False,
    )

    objects = BillQuerySet.as_manager()

    class Meta(BranchModel.Meta):
        verbose_name = _("bill")
        verbose_name_plural = _("bills")
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("job_card", name="billing_bill_job_card_same_workshop"),
            SameBranch("job_card", name="billing_bill_job_card_same_branch"),
            # A job card may have several bills, and at most one that is not cancelled: a
            # cancel lets it be settled again under a new number (SETTLE-59).
            models.UniqueConstraint(
                fields=["job_card"],
                condition=Q(cancelled_at__isnull=True),
                name="billing_bill_one_not_cancelled_per_job_card",
                violation_error_message=_("This job card already has its bill."),
            ),
            # Who cancelled it, when and why come together, and a cancel always says why
            # (SETTLE-57, SETTLE-61).
            models.CheckConstraint(
                condition=(
                    Q(cancelled_at__isnull=True, cancelled_by__isnull=True, cancel_reason="")
                    | (
                        Q(cancelled_at__isnull=False, cancelled_by__isnull=False)
                        & ~Q(cancel_reason="")
                    )
                ),
                name="billing_bill_cancelled_whole",
            ),
            # A bill is cancelled after it was settled, never before (SETTLE-57).
            models.CheckConstraint(
                condition=Q(cancelled_at__isnull=True) | Q(cancelled_at__gte=F("settled_at")),
                name="billing_bill_cancelled_after_settled",
            ),
            # Unique in the workshop, not only the branch, so a second place cannot settle
            # until it has letters of its own (SETTLE-31, SETTLE-32).
            models.UniqueConstraint(
                fields=["workshop", "number"],
                name="billing_bill_number_once",
                violation_error_message=_("Another bill of this workshop has this number."),
            ),
            models.CheckConstraint(
                condition=Q(number__regex=NUMBER_SHAPE),
                name="billing_bill_number_form",
            ),
            # A bill of nothing is never settled (SETTLE-18).
            models.CheckConstraint(
                condition=Q(total__gt=0),
                name="billing_bill_total_above_zero",
                violation_error_message=_("Type an amount above zero."),
            ),
            models.CheckConstraint(
                condition=Q(discount__gte=0),
                name="billing_bill_discount_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            # A customer always pays something, or the visit ends as No charge (SETTLE-16).
            models.CheckConstraint(
                condition=Q(discount__lt=F("total")),
                name="billing_bill_discount_below_total",
            ),
        ]

    def __str__(self):
        return self.number

    @property
    def net(self):
        """What the customer paid: the total less the discount (SETTLE-7)."""
        return net_of(self.total, self.discount)

    @property
    def is_cancelled(self):
        """Cancelled because it was settled by mistake: it keeps its number and counts in
        nothing (SETTLE-57, SETTLE-58)."""
        return self.cancelled_at is not None


class BillLineKind(models.TextChoices):
    """What a line of a bill is for: a job that was done, or a part (SETTLE-74)."""

    JOB = "job", _("Job")
    PART = "part", _("Part")


class BillLineQuerySet(KeptForGoodQuerySet, BillRowQuerySet):
    """Which bills' lines a query reads (SETTLE-69), and that none is ever changed or removed
    (SETTLE-74)."""


class BillLine(KeptForGood, WorkshopModel):
    """One line of a settled bill, as it was settled: a done job with its amount, or a part with
    its words as they print, how many, the customer's price for one, and the amount (SETTLE-74,
    ADR-0050). The settle writes a bill's lines once, in the order they print, and they add up to
    its total. A row of its bill, so it reaches its branch through the bill. A preview has the
    same lines, made each time it is read and never saved (lines_now() in selectors.py).

    It has no link to the job card's own row, because the card may change once its bill is
    cancelled (SETTLE-59). On a bill settled before each job had an amount of its own (JOB-73) the
    first job has the whole labour charge; with no job done, the charge stands on a line of its own,
    with no words, because the bill printed none for it.
    """

    # No way back from a bill, which Django would give a way past the guard: lines_of() reads them.
    bill = models.ForeignKey(
        Bill, on_delete=models.PROTECT, related_name="+", verbose_name=_("bill")
    )
    kind = models.CharField(_("kind"), max_length=10, choices=BillLineKind)
    words = models.CharField(_("words"), max_length=JOB_MAX_LENGTH, blank=True)
    #: A part's alone: a job is one piece of work, with its amount.
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=QUANTITY_DIGITS,
        decimal_places=QUANTITY_PLACES,
        null=True,
        blank=True,
    )
    customer_price = MoneyField(
        _("customer price per unit"), allow_zero=True, null=True, blank=True
    )
    amount = MoneyField(_("amount"), allow_zero=True)

    objects = BillLineQuerySet.as_manager()

    class Meta(WorkshopModel.Meta):
        ordering = ["id"]
        verbose_name = _("bill line")
        verbose_name_plural = _("bill lines")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("bill", name="billing_billline_bill_same_workshop"),
            models.CheckConstraint(
                condition=Q(kind__in=BillLineKind.values), name="billing_billline_kind_known"
            ),
            models.CheckConstraint(
                condition=Q(customer_price__gte=0),
                name="billing_billline_customer_price_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="billing_billline_amount_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            # A job has its amount alone. A part has its words, how many and the price of one, and
            # its amount is the two multiplied, rounded half up to the paisa (ADR-0050, PRINT-24).
            models.CheckConstraint(
                condition=(
                    Q(kind=BillLineKind.JOB, quantity__isnull=True, customer_price__isnull=True)
                    | Q(
                        kind=BillLineKind.PART,
                        words__regex=r"\S",
                        quantity__isnull=False,
                        quantity__gt=0,
                        customer_price__isnull=False,
                        amount=Round(F("quantity") * F("customer_price"), DECIMAL_PLACES),
                    )
                ),
                name="billing_billline_a_job_or_a_whole_part",
            ),
        ]

    def __str__(self):
        return f"{self.words} {self.amount}".strip()


class BillingSettings(WorkshopModel):
    """A workshop's own billing settings (ADR-0024): its large discount line (PAID-14). A
    workshop with no saved row uses the value above, and reading never writes one. Only an
    owner changes it, and the change is kept: built with the first way to change a setting, a
    settings screen or a command (PAID-15, CHANGE-18). No admin: platform staff never change
    a workshop's settings (ADR-0023)."""

    large_discount_line = MoneyField(
        _("large discount line"),
        allow_zero=True,
        default=LARGE_DISCOUNT_LINE,
        db_default=LARGE_DISCOUNT_LINE,
        help_text=_("A discount above this amount is a large one."),
    )

    class Meta(WorkshopModel.Meta):
        verbose_name = _("billing settings")
        verbose_name_plural = _("billing settings")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.UniqueConstraint(fields=["workshop"], name="billing_billingsettings_one_each"),
            models.CheckConstraint(
                condition=Q(large_discount_line__gte=0),
                name="billing_billingsettings_line_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
        ]

    def __str__(self):
        return str(self.large_discount_line)


class Payment(WorkshopModel):
    """Money a customer paid toward a bill, by one method (SETTLE-15, SETTLE-16). A row of its
    bill, so it reaches its branch through the bill, and its date is the bill's: a walk-in
    pays all at once (ADR-0032)."""

    # Its one-payment-per-method rule below starts with the bill, so that is its index.
    bill = models.ForeignKey(
        Bill,
        on_delete=models.PROTECT,
        related_name="payments",
        db_index=False,
        verbose_name=_("bill"),
    )
    method = models.CharField(_("payment method"), max_length=20, choices=PaymentMethod)
    amount = MoneyField(_("amount"))

    objects = BillRowQuerySet.as_manager()

    class Meta(WorkshopModel.Meta):
        ordering = ["id"]
        verbose_name = _("payment")
        verbose_name_plural = _("payments")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("bill", name="billing_payment_bill_same_workshop"),
            models.UniqueConstraint(
                fields=["bill", "method"],
                name="billing_payment_one_per_method",
                violation_error_message=_("This bill already has a payment by this method."),
            ),
            models.CheckConstraint(
                condition=Q(method__in=PaymentMethod.values), name="billing_payment_method_known"
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="billing_payment_amount_above_zero",
                violation_error_message=_("Type an amount above zero."),
            ),
        ]

    def __str__(self):
        return f"{self.get_method_display()} {self.amount}"
