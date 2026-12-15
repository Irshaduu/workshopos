"""Reads for billing: rules that read data, never change it (ADR-0005).

One function builds everything a bill shows, bill_sheet(), so a second bill design later
only shows the same figures (ADR-0032, decision 10 of the build plan).
"""

import datetime
import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from django.db.models import Prefetch, Q, Sum
from django.utils import timezone
from django.utils.translation import gettext_lazy

from apps.audit.selectors import figures_after, money_change_refusal
from apps.billing.models import Bill, BillingSettings, Payment
from apps.core.money import PaymentMethod
from apps.core.pages import PAGE, one_page
from apps.core.periods import PERIOD, Period, chosen_period
from apps.core.text import tidy_spaces
from apps.jobs.models import JobLine
from apps.jobs.selectors import SEARCH, bill_total
from apps.vehicles.models import tidy_plate
from apps.workshops.selectors import letterhead_at

#: How many rows each table of the bill is padded to, so its foot sits at the same height
#: on every bill (v1's MIN_JOB_ROWS and MIN_PART_ROWS). A longer list is never cut.
JOB_ROWS = 9
PART_ROWS = 11
#: How many days back Office sees its paid bills, before today (ROLE-20, v1's
#: paid_bills_list). It is never shorter than the longest edit window, so Office always
#: finds a bill it may still change (PAID-4); a test holds the two together.
OFFICE_PAID_BILLS_DAYS = 7
#: The bills of a list to a page, as v1 (PAID-6, PAID-18).
BILLS_PAGE_SIZE = 45
#: Paid bills' periods: every one, Today first (PAID-5).
PAID_BILLS_PERIODS = tuple(Period.values)
#: The discount audit's periods, This year first: a discount is reviewed later (PAID-17).
DISCOUNT_AUDIT_PERIODS = (Period.THIS_YEAR, Period.LAST_YEAR, Period.CUSTOM)
#: The word a row's link to its bill carries in the address, naming the list the bill's back
#: control returns to (PAID-11).
BACK = "back"
#: A settled bill's own first words when Office is past the edit window (CHANGE-12).
SETTLED_AGO = gettext_lazy("Settled %(ago)s.")
#: The boxes of a settled bill a person may change: the date paid and one for each method
#: (SETTLE-39).
BOXES = ("paid_on", *PaymentMethod.values)
#: What may reach a PDF's name: letters, digits, spaces and dashes, so no app refuses the file
#: and no device renames it (PRINT-4, v1's safe_filename).
NOT_IN_A_FILE_NAME = re.compile(r"[^A-Za-z0-9 \-]")
#: A file's longest name: room for any car and its number, and short enough that no device
#: cuts it (PRINT-4).
FILE_NAME_LENGTH = 120
#: A file's name when nothing else is left (PRINT-4). Never translated: only the letters A to Z
#: reach a file's name.
FILE_NAME_FALLBACK = "Bill"
#: Every dash a person may type or paste, read as the plain one, so Mercedes–Benz keeps its dash.
DASHES = dict.fromkeys(range(0x2010, 0x2016), "-") | {0x2212: "-"}


def financial_year_of(day):
    """The year a financial year starts in, for a day in it: 1 April to 31 March, as Indian
    tax counts a year (SETTLE-28, SETTLE-30). 31 March 2027 is in 2026's year."""
    return day.year if day.month >= 4 else day.year - 1


def financial_year_days(year):
    """The first and the last day of the financial year that starts in `year`, so the date
    box and the server keep one rule (SETTLE-44)."""
    return datetime.date(year, 4, 1), datetime.date(year + 1, 3, 31)


def change_refusal(workshop, user, bill):
    """Why this person may no longer change this settled bill, in plain words; None when
    they may. Its edit window counts from the moment it was settled, never its date paid,
    and a change never starts it again (CHANGE-9, CHANGE-10, SETTLE-42)."""
    return money_change_refusal(workshop, user, bill.settled_at, happened=SETTLED_AGO)


def printed_names(card):
    """What a bill prints about the customer and the car: the customer's name, the brand and
    the model (SETTLE-34). A preview reads them from the records each time, and settling
    freezes them on the bill, so both come from here. The plate is the job card's own, frozen
    on the bill too."""
    model = card.car.car_model
    return (card.customer.name if card.customer_id else "", model.brand.name, model.name)


def saved_bill(workshop, branch, key):
    """The bill saved under this key, cancelled or not; None when none is. The settle box asks
    this first, so a double tap shows the bill settled the first time (SETTLE-25), and a send
    whose bill was cancelled since settles nothing (SETTLE-63)."""
    # with cancelled: a key names one bill, and the settle box asks whether it was cancelled.
    return Bill.objects.for_workshop(workshop).for_branch(branch).filter(pk=key).first()


def bill_by_key(workshop, branch, card, key):
    """This job card's bill under this key, cancelled or not; None when the card has none so.
    A cancel names its bill (SETTLE-62), and so does the change box (SETTLE-63)."""
    return (
        # with cancelled: a cancel or a change names its bill, which may be cancelled already.
        Bill.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(pk=key, job_card=card)
        .select_related("cancelled_by")
        .first()
    )


def bill_of(workshop, branch, card):
    """The job card's bill that is not cancelled; None while the card is open or completed
    (SETTLE-2), and so after its bill was cancelled (SETTLE-59). Only settling makes a bill, so
    a card that is not settled asks nothing."""
    if not card.is_settled:
        return None
    return (
        Bill.objects.for_workshop(workshop)
        .for_branch(branch)
        .not_cancelled()
        .filter(job_card=card)
        .select_related("settled_by")
        .first()
    )


def cancelled_total(bill, payments):
    """A cancelled bill's total: its payments plus its discount, read from its own rows, never
    from its job card, which may change after the cancel (SETTLE-65). A bill's total always
    equals the two while it counts (SETTLE-19, SETTLE-39), so this is the total it had."""
    return sum((payment.amount for payment in payments), Decimal("0")) + bill.discount


def cancelled_bills_of(workshop, branch, card):
    """A job card's cancelled bills, newest first, each with its total and net from its own
    rows and its payments, for the bill page's lines (SETTLE-65, SETTLE-66). Two queries,
    however many: the bills with who settled and cancelled each, and their payments."""
    payments = Payment.objects.for_workshop(workshop).cancelled()
    bills = (
        Bill.objects.for_workshop(workshop)
        .for_branch(branch)
        .cancelled()
        .filter(job_card=card)
        .select_related("settled_by", "cancelled_by")
        .prefetch_related(Prefetch("payments", queryset=payments, to_attr="paid"))
        .order_by("-cancelled_at")
    )
    rows = []
    for bill in bills:
        paid = _in_method_order(bill.paid)
        total = cancelled_total(bill, paid)
        rows.append(PaidBill(bill, total, total - bill.discount, paid))
    return rows


def cancelled_since(workshop, branch, card, seen):
    """The job card's newest cancelled bill when the card has more cancelled bills than `seen`,
    the number a settle box knew of when it opened; None when it has no more. So a box opened
    before a cancel saves nothing, whatever its key (SETTLE-63). With `seen` 0, the newest
    cancelled bill of a card that has one."""
    bills = Bill.objects.for_workshop(workshop).for_branch(branch).cancelled().filter(job_card=card)
    if bills.count() <= seen:
        return None
    return bills.select_related("cancelled_by").order_by("-cancelled_at").first()


def payments_of(workshop, bill):
    """A bill's payments, in the settle box's order of methods."""
    # with cancelled: one bill's own payments, which a cancelled bill keeps (SETTLE-57).
    return _in_method_order(Payment.objects.for_workshop(workshop).filter(bill=bill))


def _in_method_order(payments):
    return sorted(payments, key=lambda payment: PaymentMethod.values.index(payment.method))


def bill_figures(workshop, bill):
    """A settled bill's figures that Change payments may move, by name: the date paid, what
    was paid by each method (None for a method not used), and the discount (SETTLE-39,
    SETTLE-41). The change box opens with them, and a kept Change compares them."""
    paid = {payment.method: payment.amount for payment in payments_of(workshop, bill)}
    return {
        "paid_on": bill.date,
        **{method: paid.get(method) for method in PaymentMethod.values},
        "discount": bill.discount,
    }


def typed_boxes(paid_on, payments):
    """What a person typed in BOXES, as bill_figures() names them: the date paid, and what was
    paid by each method, None for a method left empty."""
    return {"paid_on": paid_on, **{method: payments.get(method) for method in PaymentMethod.values}}


def holds(workshop, bill, paid_on, payments):
    """Whether the bill holds just what was typed. A settle sent under a key used already is a
    repeat only then: anything else came from an old box, like one brought back by Back, and was
    never saved, so its page must say so (SETTLE-25)."""
    figures = bill_figures(workshop, bill)
    return {box: figures[box] for box in BOXES} == typed_boxes(paid_on, payments)


def is_kept_as(kept, opening, paid_on, payments, reason):
    """Whether a kept change is just what this send typed, so the send is that change sent twice
    (SETTLE-52): the boxes as they opened, with what the change moved put over them, and the same
    reason. Read from the change, never from the bill, which someone else may have changed since."""
    if opening is None:
        return False
    became = figures_after(kept)
    after = {box: became.get(box, opening[box]) for box in BOXES}
    return after == typed_boxes(paid_on, payments) and kept.reason == tidy_spaces(reason)


def bill_totals_sum():
    """What bill_total() (apps/jobs/selectors.py) adds up, as the database sums it over many
    bills: the labour charge today, and the parts with Phase 6 (SETTLE-3). The two change
    together; a test holds the owners' figures equal to the rows (PAID-8)."""
    return Sum("job_card__labour")


@dataclass(frozen=True)
class PaidBill:
    """One row of Paid bills (PAID-10, PAID-25) or of the discount audit (PAID-20), or one
    cancelled bill of a job card (SETTLE-66): the bill, its total and net, its payments, and its
    discount's share of the total in whole percent, None under half a percent."""

    bill: Bill
    total: Decimal
    net: Decimal
    payments: list
    share: int | None = None


@dataclass(frozen=True)
class Figures:
    """The owners' figures of a period (PAID-8): the total, the discount and the net of its
    bills, each worked out when the page is read."""

    total: Decimal
    discount: Decimal
    net: Decimal


@dataclass(frozen=True)
class BillList:
    """Paid bills or the discount audit as one person asked for it: the period chosen (None for
    Office's 7 days, PAID-4), the count of its bills (PAID-7), the search as its box shows it and
    how many it found, one page of rows, and for owners the period's figures (PAID-8).
    `any_bill` says whether the branch has any settled bill at all (PAID-9). `page_name` is the
    list's page, `back` the word the bill page's back control names it by (PAID-11)."""

    page_name: str
    back: str
    chosen: object
    count: int
    search: str
    found: int
    rows: list
    page: int
    pages: int
    figures: Figures | None
    any_bill: bool
    #: The large discount line the discount audit lists by (PAID-19); None on Paid bills.
    line: Decimal | None = None

    @property
    def nothing_found(self):
        """A search that found no bill in the period (PAID-12)."""
        return bool(self.search) and not self.found

    def _query(self, *, period_keys=None, search=None, page=1):
        """The list's address keys (PERIOD-13): its period's, unless others are given, its
        search, unless another is given, and its page after the first."""
        if period_keys is None:
            period_keys = self.chosen.keys if self.chosen else {}
        asked = dict(period_keys)
        search = self.search if search is None else search
        if search:
            asked[SEARCH] = search
        if page > 1:
            asked[PAGE] = page
        return f"?{urlencode(asked)}" if asked else ""

    @property
    def query(self):
        """This page with this period and search, so every action comes back to it (PERIOD-13)."""
        return self._query(page=self.page)

    @property
    def previous_query(self):
        return self._query(page=self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return self._query(page=self.page + 1) if self.page < self.pages else None

    @property
    def clear_query(self):
        """The period with no search, for Clear the search (PAID-12)."""
        return self._query(search="")

    @property
    def offers_all_time(self):
        """A search that found nothing offers to search all time, for owners in any period but
        All time (PERIOD-16)."""
        return (
            self.nothing_found
            and self.chosen is not None
            and Period.ALL_TIME in self.chosen.offered
            and self.chosen.period != Period.ALL_TIME
        )

    @property
    def all_time_query(self):
        return self._query(period_keys={PERIOD: Period.ALL_TIME})

    @property
    def bill_query(self):
        """What a row's link to its bill carries, so the bill's back control returns to this
        list as it was left (PAID-11)."""
        keys = {BACK: self.back}
        query = self.query
        return f"?{urlencode(keys)}&{query[1:]}" if query else f"?{urlencode(keys)}"


def _in_period(bills, chosen):
    """The bills of the period, by the day each was paid, never the moment it was settled
    (PAID-5, PAID-17)."""
    if chosen.first is None:
        return bills
    return bills.filter(date__range=(chosen.first, chosen.last))


def _found_bill(words):
    """Every typed word found in the bill's number, its job card's number, or the plate, the
    customer's name, brand or model the bill keeps, or the car's chassis code or VIN, capitals or
    not; a plate with or without its spaces and dashes, as it is saved (PAID-9, JOB-16). The
    plate is the bill's own, so a cancelled bill is found by the plate it printed (SETTLE-34)."""
    found = Q()
    for word in words:
        one = (
            Q(number__icontains=word)
            | Q(job_card__number__icontains=word)
            | Q(customer_name__icontains=word)
            | Q(brand__icontains=word)
            | Q(car_model__icontains=word)
            | Q(job_card__car__chassis_code__icontains=word)
            | Q(job_card__car__vin__icontains=word)
        )
        if as_plate := tidy_plate(word):
            one |= Q(plate__contains=as_plate)
        found &= one
    return found


def _page_of(bills, page, workshop, *, with_share=False, with_payments=True):
    """One page of rows, newest first by the date paid, then by the moment settled, 45 to a page
    (PAID-6, PAID-18). Three queries at most, however many bills: the count, the rows with their
    cards and cars, and their payments, which the discount audit never shows (PAID-24). A cancelled
    row's total comes from its own payments and discount (SETTLE-65); only Paid bills has one, with
    its payments (PAID-25, PAID-26)."""
    bills = bills.select_related("job_card__car", "settled_by").order_by("-date", "-settled_at")
    if with_payments:
        # with cancelled: the payments of a page's rows, a cancelled bill's too (PAID-25).
        payments = Payment.objects.for_workshop(workshop)
        bills = bills.prefetch_related(Prefetch("payments", queryset=payments, to_attr="paid"))
    shown = one_page(bills, page, BILLS_PAGE_SIZE)
    rows = []
    for bill in shown.object_list:
        paid = _in_method_order(bill.paid) if with_payments else []
        if bill.is_cancelled:
            total = cancelled_total(bill, paid)
        else:
            # The labour charge, read with the bill. When parts join the total (Phase 6), they
            # come in one query for every row, or tests/test_query_counts.py fails.
            total = bill_total(workshop, bill.job_card)
        share = discount_share(bill.discount, total) if with_share else None
        rows.append(PaidBill(bill, total, total - bill.discount, paid, share))
    return shown, rows


def paid_bills_for(workshop, branch, user, *, chosen=None, search="", page=1, today=None):
    """Paid bills (PAID-3 to PAID-12): the settled bills of this branch this person may see.

    Office sees those settled in the last 7 days, counted from the moment each was settled, as
    v1 counted, so a bill an owner dated far back today is still there while Office may change
    it; the server keeps to it whatever was asked (PAID-4, ROLE-20, CHANGE-10). Owners see the
    bills paid in the chosen period, Today first (PAID-5), and its figures (PAID-8). `search`
    shows only the bills it finds, inside the period (PAID-9); the count and the figures stay
    the period's (PAID-7, PAID-8). A cancelled bill keeps its row, marked, and counts in neither
    the count nor the figures (PAID-25)."""
    today = today or timezone.localdate()
    # with cancelled: a cancelled bill keeps its row, and only the count and figures leave it out.
    every = Bill.objects.for_workshop(workshop).for_branch(branch)
    owner = user.has_perm("billing.see_every_paid_bill")
    if owner:
        chosen = chosen or chosen_period(
            Period.TODAY, today, offered=PAID_BILLS_PERIODS, first_period=Period.TODAY
        )
        bills = _in_period(every, chosen)
    else:
        chosen = None
        since = today - datetime.timedelta(days=OFFICE_PAID_BILLS_DAYS)
        # The moment that day starts in India, so the filter reads settled_at as it is kept.
        start = datetime.datetime.combine(since, datetime.time.min, timezone.get_current_timezone())
        bills = every.filter(settled_at__gte=start)
    counted = bills.not_cancelled()
    count = counted.count()
    figures = None
    if owner:
        sums = counted.aggregate(total=bill_totals_sum(), discount=Sum("discount"))
        total, discount = sums["total"] or Decimal("0"), sums["discount"] or Decimal("0")
        figures = Figures(total=total, discount=discount, net=total - discount)
    typed = search.split()
    shown = bills.filter(_found_bill(typed)) if typed else bills
    page_shown, rows = _page_of(shown, page, workshop)
    return BillList(
        page_name="billing:paid_bills",
        back="paid_bills",
        chosen=chosen,
        count=count,
        search=" ".join(typed),
        found=page_shown.paginator.count,
        rows=rows,
        page=page_shown.number,
        pages=page_shown.paginator.num_pages,
        figures=figures,
        # Office's "at all" is its 7 days: with none there, there is nothing to search. A
        # cancelled bill is a row too, so a list of only cancelled bills still shows them.
        any_bill=count > 0 or bills.exists() or (owner and every.exists()),
    )


def billing_settings(workshop):
    """The workshop's own billing settings, or the defaults when it never chose its own
    (PAID-15). Reading never writes: the answer for a workshop with no row is a row that is
    never saved."""
    return BillingSettings.objects.for_workshop(workshop).first() or BillingSettings(
        workshop=workshop
    )


def is_large_discount(workshop, discount):
    """Whether a discount is large: above the workshop's large discount line, never equal to it
    (PAID-14). The one answer, for the discount audit, whose filter large_discounts() says the
    same to the database, and, with the bell, for the large discount alert."""
    return discount > billing_settings(workshop).large_discount_line


def large_discounts(line):
    """is_large_discount() said to the database, for a list of bills (PAID-14). A test holds the
    two together, at the line and just above it."""
    return Q(discount__gt=line)


def discount_audit_for(workshop, branch, *, chosen=None, page=1, today=None):
    """The discount audit (PAID-13 to PAID-21): the bills of this branch settled with a large
    discount, paid in the chosen period, This year first (PAID-17), newest first and 45 to a
    page (PAID-18), each with its discount's share of the total and who settled it (PAID-20).
    It has no search. Its count is the period's (PAID-19). A cancelled bill is never listed:
    its discount was never given (PAID-26)."""
    today = today or timezone.localdate()
    chosen = chosen or chosen_period(
        Period.THIS_YEAR, today, offered=DISCOUNT_AUDIT_PERIODS, first_period=Period.THIS_YEAR
    )
    line = billing_settings(workshop).large_discount_line
    every = Bill.objects.for_workshop(workshop).for_branch(branch).not_cancelled()
    bills = _in_period(every, chosen).filter(large_discounts(line))
    count = bills.count()
    page_shown, rows = _page_of(bills, page, workshop, with_share=True, with_payments=False)
    return BillList(
        page_name="billing:discount_audit",
        back="discount_audit",
        chosen=chosen,
        count=count,
        search="",
        found=page_shown.paginator.count,
        rows=rows,
        page=page_shown.number,
        pages=page_shown.paginator.num_pages,
        figures=None,
        any_bill=count > 0,
        line=line,
    )


def discount_share(discount, total):
    """A discount's share of its bill's total in whole percent, rounded half up on purpose; None
    under half a percent, which reads as under 1% (PAID-20)."""
    if total <= 0:
        return None
    percent = (discount * 100 / total).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(percent) if percent >= 1 else None


@dataclass(frozen=True)
class Sheet:
    """Everything a bill shows, worked out once (SETTLE-6 to SETTLE-9, SETTLE-34, SETTLE-35).

    A preview reads the records as they are now; a settled bill reads its own frozen copy.
    """

    bill: object
    #: The date it prints: a settled bill's date paid, a preview's today (PRINT-13).
    date: datetime.date
    #: The branch's letterhead in force when the bill was settled, or the newest for a preview;
    #: None before the branch had one (PRINT-17, PRINT-19).
    letterhead: object
    customer_name: str
    brand: str
    car_model: str
    plate: str
    mileage: object
    job_lines: list
    job_pad: range
    part_pad: range
    labour: Decimal
    parts: Decimal
    total: Decimal
    discount: Decimal
    net: Decimal
    payments: list

    @property
    def settled(self):
        return self.bill is not None


def bill_sheet(workshop, branch, card):
    """The bill of this job card, as it shows and prints. The card comes from job_card(), with
    its car, model, brand and customer already read."""
    bill = bill_of(workshop, branch, card)
    # Only the done jobs: a job not done never prints and is never charged (SETTLE-1, JOB-69).
    job_lines = list(
        JobLine.objects.for_workshop(workshop)
        .filter(job_card=card, done=True)
        .order_by("id")
        .values_list("text", flat=True)
    )
    total = bill_total(workshop, card)
    if bill is None:
        customer_name, brand, car_model = printed_names(card)
        plate, discount, payments = card.plate, Decimal("0"), []
    else:
        customer_name, brand, car_model = bill.customer_name, bill.brand, bill.car_model
        plate, discount, payments = bill.plate, bill.discount, payments_of(workshop, bill)
    return Sheet(
        bill=bill,
        date=timezone.localdate() if bill is None else bill.date,
        letterhead=letterhead_at(workshop, branch, None if bill is None else bill.settled_at),
        customer_name=customer_name,
        brand=brand,
        car_model=car_model,
        plate=plate,
        mileage=card.mileage,
        job_lines=job_lines,
        job_pad=range(max(0, JOB_ROWS - len(job_lines))),
        # Parts fill this table with Parts on the job card (Phase 6).
        part_pad=range(PART_ROWS),
        labour=card.labour,
        parts=Decimal("0"),
        total=total,
        discount=discount,
        net=total - discount,
        payments=payments,
    )


def _file_word(text):
    """Text as a file's name may hold it: an accent dropped from its letter, so Škoda reads
    Skoda; anything else but letters, digits, spaces and dashes taken out, not replaced, so A/4
    reads A4; and its spaces tidied (PRINT-4)."""
    plain = unicodedata.normalize("NFKD", str(text or "")).translate(DASHES)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return " ".join(NOT_IN_A_FILE_NAME.sub("", " ".join(plain.split())).split())


def file_name(sheet, card):
    """The name of the bill's PDF, with no ".pdf": the car's brand, model and plate, then the
    bill's number, or the job card's while the bill is a preview, like BMW 520d KL10AA1000
    INV-26-27-0045 (PRINT-4). A part that is missing is left out. The number is never cut: the
    car's part is cut to fit."""
    words = (_file_word(text) for text in (sheet.brand, sheet.car_model, sheet.plate))
    car = " ".join(word for word in words if word)
    number = _file_word(sheet.bill.number if sheet.settled else card.number)
    if not number:
        return car[:FILE_NAME_LENGTH].strip() or FILE_NAME_FALLBACK
    car = car[: FILE_NAME_LENGTH - len(number) - 1].strip()
    return f"{car} {number}" if car else number
