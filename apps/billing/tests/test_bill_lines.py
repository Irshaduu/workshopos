"""A settled bill keeps its own lines, its total and its mileage, and a settle compares all that it
showed (docs/rules/settle-bill.md: SETTLE-3, SETTLE-35, SETTLE-65, SETTLE-74, SETTLE-75, ADR-0050).
What PostgreSQL holds of a line is in test_models.py, and the settle box's page in test_pages.py."""

import threading
import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.db.models import Sum
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import Role
from apps.billing import selectors
from apps.billing.models import Bill, BillLine, BillLineKind
from apps.billing.selectors import lines_of
from apps.billing.services import NotOpen, PreviewChanged
from apps.billing.tests.conftest import Place, makes_it, settled
from apps.billing.tests.factories import BillFactory, PaymentFactory
from apps.core.tests.postgresql import models_at, wait_for_a_lock
from apps.jobs.models import JobCard, JobLine
from apps.jobs.selectors import bill_total
from apps.jobs.services import change_job_card
from apps.jobs.tests.factories import JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.vehicles.models import CarBrand, CarModel, Customer
from apps.vehicles.tests.factories import CustomerFactory
from apps.workshops.tests.factories import LetterheadFactory

pytestmark = pytest.mark.django_db


def job(place, card, text, done=True, amount="0"):
    """One more job on the card: 0 when its labour sits on another one (JOB-73)."""
    return JobLineFactory(
        workshop=place.workshop, job_card=card, text=text, done=done, amount=Decimal(amount)
    )


def said(bill):
    """All that a bill keeps of what it was for: each line's words and amount, its total and its
    mileage."""
    bill = Bill.objects.get(pk=bill.pk)
    lines = lines_of(bill.workshop, bill)
    return [(line.words, line.amount) for line in lines], bill.total, bill.mileage


# What the settle writes (SETTLE-74).


def test_settle_74_a_settle_keeps_each_done_job_in_its_order_with_the_total_and_mileage(office):
    card = office.card(labour="40000", mileage=45230)
    for text, done, amount in [
        ("Wheel alignment", True, "3000.50"),
        ("AC gas refill", False, "1500"),
        ("Brake disc replacement", True, "0"),
    ]:
        job(office, card, text, done, amount)

    bill = office.settle(card)

    assert said(bill) == (
        [
            ("Clutch plate replaced", Decimal("40000.00")),
            ("Wheel alignment", Decimal("3000.50")),
            ("Brake disc replacement", Decimal("0.00")),
        ],
        Decimal("43000.50"),
        45230,
    )


def test_settle_74_an_older_bills_labour_charge_with_no_job_done_prints_only_its_sum(office):
    """Before each job had an amount, a bill could charge for labour with no job done. Its line has
    no words, because the bill printed none."""
    bill = BillFactory(workshop=office.workshop, total=Decimal("12500"), line__words="")

    sheet = office.sheet_of(bill.job_card)

    assert (sheet.job_lines, len(sheet.job_pad), sheet.labour) == ([], 9, Decimal("12500.00"))


def test_settle_74_a_double_tap_and_a_refused_settle_write_no_line_more(office):
    card = office.card()
    job(office, card, "Wheel alignment")
    with pytest.raises(PreviewChanged):
        office.settle(card, seen="")
    assert not BillLine.objects.exists()
    key = uuid.uuid7()

    office.settle(card, key=key)
    office.settle(card, key=key)
    with pytest.raises(NotOpen):
        office.settle(card)

    assert BillLine.objects.count() == 2


def test_settle_51_74_a_bill_of_many_jobs_settles_with_no_more_queries(office):
    def queries(jobs):
        card = office.card()
        for number in range(jobs):
            job(office, card, f"Job {number}")
        seen = office.sheet_of(card).stamp
        with CaptureQueriesContext(connection) as asked:
            office.settle(card, seen=seen, cancels_seen=0)
        return len(asked)

    # The first settle of the year also makes its counter.
    queries(1)
    assert queries(2) == queries(12)


# Nothing changes them (SETTLE-35, SETTLE-65, SETTLE-74).


def test_settle_74_a_cancelled_bill_keeps_what_it_was_for_when_its_card_changes(office):
    card = office.card(labour="43000", mileage=45230)
    job(office, card, "Wheel alignment")
    bill = office.settle(card)
    kept = said(bill)
    office.cancel(card)
    first, second = card.job_lines.order_by("id")

    change_job_card(
        office.workshop,
        office.branch,
        card.pk,
        office.by,
        changes={"mileage": 45320},
        saved_lines=[
            (
                first.pk,
                {
                    "text": "Clutch kit replacement",
                    "amount": Decimal("38000"),
                    "amount_opened": Decimal("43000"),
                },
            ),
            (second.pk, {"text": ""}),
        ],
        new_lines=[{"text": "Flywheel skim", "done": True, "amount": Decimal("0")}],
        lines_shown=[first.pk, second.pk],
    )
    again = office.settle(JobCard.objects.get(pk=card.pk), cash="38000")

    assert said(bill) == kept
    assert said(again) == (
        [("Clutch kit replacement", Decimal("38000.00")), ("Flywheel skim", Decimal("0.00"))],
        Decimal("38000.00"),
        45320,
    )


def test_settle_35_74_a_settled_bill_reads_nothing_from_its_card(office):
    """Its card is locked, and this is so whatever changes it: an old mistake put right by hand in
    the records never moves a bill that a customer holds."""
    card = settled(office)
    card.refresh_from_db()
    before = office.sheet_of(card)

    JobCard.objects.filter(pk=card.pk).update(mileage=7, plate="KL99ZZ9999")
    JobLine.objects.filter(job_card=card).update(
        text="Something else", done=False, amount=Decimal("1")
    )

    after = office.sheet_of(card)
    for figure in ("job_lines", "labour", "parts", "total", "discount", "net", "mileage", "plate"):
        assert getattr(after, figure) == getattr(before, figure), figure
    assert after.job_lines == ["Clutch plate replaced"]


def test_settle_74_a_line_is_never_changed_or_removed(office):
    """As a kept change is not (CHANGE-6): one guard holds both (KeptForGood)."""
    (line,) = lines_of(office.workshop, office.settle(office.card()))

    line.amount = Decimal("1")
    for change in (
        line.save,
        line.delete,
        lambda: BillLine.objects.filter(pk=line.pk).update(amount=1),
        lambda: BillLine.objects.bulk_create(
            [line], update_conflicts=True, unique_fields=["id"], update_fields=["amount"]
        ),
        lambda: BillLine.objects.filter(pk=line.pk).delete(),
    ):
        with pytest.raises(TypeError, match="A bill line is kept for good"):
            change()

    line.refresh_from_db()
    assert line.amount == Decimal("43000.00")


def test_settle_19_39_65_74_every_bills_lines_and_its_payments_with_its_discount_make_its_total(
    office,
):
    """The two invariants, over bills settled, changed, cancelled and settled again."""
    cards = [
        settled(office, cash="40000"),
        settled(office, cash="20000", upi="23000"),
        settled(office, card="1"),
        office.card(labour="999.99"),
    ]
    job(office, cards[3], "Wheel alignment")
    office.settle(cards[3], upi="0.01")
    office.change(cards[0], cash="30000", upi="5000")
    office.change(cards[2], bank_transfer="42999.99")
    office.cancel(cards[1])
    makes_it(cards[1], "50000")
    office.settle(JobCard.objects.get(pk=cards[1].pk), cash="49000.50")

    bills = Bill.objects.for_workshop(office.workshop)

    assert bills.count() == 5
    for bill in bills:
        of_its_lines = BillLine.objects.filter(bill=bill).aggregate(all=Sum("amount"))["all"]
        paid = bill.payments.aggregate(all=Sum("amount"))["all"]
        assert bill.total == of_its_lines == paid + bill.discount, bill
        assert bill.net == paid


def test_settle_63_74_a_bill_read_at_the_moment_of_its_cancel_is_still_whole(office, monkeypatch):
    """The page reads the bill, then its letterhead, then its lines. A cancel saved in between never
    leaves a total with no job under it, on the page or in the PDF that is sent from it."""
    card = settled(office)
    card.refresh_from_db()
    real = selectors.letterhead_at

    def cancelled_meanwhile(*args):
        office.cancel(card)
        return real(*args)

    monkeypatch.setattr(selectors, "letterhead_at", cancelled_meanwhile)

    sheet = office.sheet_of(card)

    assert (sheet.job_lines, sheet.labour) == (["Clutch plate replaced"], sheet.total)


@pytest.mark.parametrize("labour", ["43000", "0.01", "0"])
@pytest.mark.parametrize("done", [True, False])
def test_settle_3_a_previews_lines_add_up_to_what_the_job_card_says(office, labour, done):
    """What the job card's menu and No charge ask (bill_total) and what the bill page shows are one
    figure, so No charge never shows beside Settle (NOCHARGE-3). Only done jobs are in it (JOB-69),
    and one with no amount yet adds nothing (JOB-74)."""
    card = office.card(labour=labour)
    job(office, card, "Wheel alignment", amount="1200.50")
    job(office, card, "AC gas refill", done=False, amount="1500")
    JobLineFactory(workshop=office.workshop, job_card=card, text="Oil change", done=True)
    JobLine.objects.filter(job_card=card, text="Clutch plate replaced").update(done=done)

    sheet = office.sheet_of(card)

    assert sheet.total == sheet.labour + sheet.parts == bill_total(office.workshop, card)
    assert sheet.total == Decimal("1200.50") + (Decimal(labour) if done else 0)


# The settle compares all that it showed (SETTLE-75).


def rename(model, name):
    """Gives the one record of this kind, the customer, the brand or the model, another name."""
    return lambda _office, _card: model.objects.update(name=name)


def change_the_card(**values):
    return lambda _office, card: JobCard.objects.filter(pk=card.pk).update(**values)


def the_clutch(card):
    return JobLine.objects.filter(job_card=card, text="Clutch plate replaced")


def change_the_job(**values):
    return lambda _office, card: the_clutch(card).update(**values)


def swap_a_job(office, card):
    """One job off and another on, with the total as it was."""
    the_clutch(card).delete()
    job(office, card, "Flywheel skim", amount="43000")


def move_an_amount(_office, card):
    """500 less on one job and 500 more on the other: the total is the same."""
    the_clutch(card).update(amount=Decimal("42500"))
    JobLine.objects.filter(job_card=card, text="Engine overhaul").update(amount=Decimal("41500"))


ON_THE_BILL = {
    "a job's words": change_the_job(text="Clutch kit replacement"),
    "a job's words, by one capital": change_the_job(text="Clutch plate Replaced"),
    "a job taken off it": change_the_job(done=False),
    "a job more": lambda office, card: job(office, card, "Wheel alignment"),
    "a job in another's place": swap_a_job,
    "a job's amount, by a paisa": change_the_job(amount=Decimal("43000.01")),
    "500 from one job to another": move_an_amount,
    "the mileage": change_the_card(mileage=45231),
    "no mileage": change_the_card(mileage=None),
    "the plate": change_the_card(plate="KL99ZZ9999"),
    "no customer": change_the_card(customer=None),
    "the customer's name": rename(Customer, "Ravi M"),
    "the brand's name": rename(CarBrand, "Renamed"),
    "the model's name": rename(CarModel, "530d"),
}


def card_with_everything(office):
    card = office.card(
        labour="43000", customer=CustomerFactory(workshop=office.workshop, name="Ravi Menon")
    )
    job(office, card, "Engine overhaul", amount="41000")
    job(office, card, "AC gas refill", done=False)
    return card


@pytest.mark.parametrize("change", ON_THE_BILL.values(), ids=ON_THE_BILL.keys())
def test_settle_75_a_bill_that_changed_in_anything_since_it_was_shown_is_not_settled(
    office, change
):
    card = card_with_everything(office)
    seen = office.sheet_of(card).stamp

    change(office, card)

    with pytest.raises(PreviewChanged) as changed:
        office.settle(card, seen=seen)
    total = office.sheet_of(card).total
    assert changed.value.messages == [
        f"This bill changed while you were settling, so nothing was saved. Its total is now "
        f"{total:,.2f}. Close this box to look at the bill, then check the payments and settle "
        "again."
    ]
    assert not Bill.objects.exists()
    card.refresh_from_db()
    assert card.is_open
    # Seen as it is now, it settles, and what is kept is what was seen.
    sheet = office.sheet_of(card)
    bill = office.settle(card, seen=sheet.stamp)
    card.refresh_from_db()
    kept = office.sheet_of(card)
    assert kept.bill == bill
    for name in ("job_lines", "total", "customer_name", "brand", "car_model", "plate", "mileage"):
        assert getattr(kept, name) == getattr(sheet, name), name


A_JOB = {"kind": BillLineKind.JOB, "words": "Pads", "amount": Decimal("1800")}
A_PART = {
    "kind": BillLineKind.PART,
    "words": "Pads",
    "quantity": Decimal("2"),
    "customer_price": Decimal("4760"),
    "amount": Decimal("9520"),
}


@pytest.mark.parametrize(
    "others",
    [
        pytest.param(
            [A_JOB | {"amount": Decimal("2300")}, A_PART | {"amount": Decimal("9020")}],
            id="500 more on the job and 500 less on the part",
        ),
        pytest.param([A_JOB, A_PART | {"quantity": Decimal("4")}], id="another number of a part"),
        pytest.param([A_JOB, A_PART | {"customer_price": Decimal("1")}], id="another price of one"),
        pytest.param([A_JOB | {"kind": BillLineKind.PART}, A_PART], id="a part, and not a job"),
        pytest.param([A_PART, A_JOB], id="another order"),
    ],
)
def test_settle_75_the_stamp_reads_every_figure_of_every_line_though_the_total_is_the_same(
    office, others
):
    def stamp_of_lines(lines):
        sheet = office.sheet_of(card)
        return replace(sheet, lines=[BillLine(**line) for line in lines], total=11320).stamp

    card = office.card()

    assert stamp_of_lines([A_JOB, A_PART]) == stamp_of_lines([A_JOB, A_PART])
    assert stamp_of_lines(others) != stamp_of_lines([A_JOB, A_PART])


NOT_ON_THE_BILL = {
    "a job that is not done": lambda office, card: job(office, card, "Rear pads", done=False),
    "the words of a job that is not done": lambda _office, card: JobLine.objects.filter(
        job_card=card, done=False
    ).update(text="Cabin filter"),
    "a concern": lambda office, card: office.concern(card),
    "the note": change_the_card(note="Customer comes at 5"),
    "the lead mechanic": lambda office, card: change_the_card(
        lead_mechanic=StaffMemberFactory(workshop=office.workshop)
    )(office, card),
    "the customer's number": lambda _office, _card: Customer.objects.update(
        contact_number="9000000002"
    ),
    "the letterhead": lambda office, _card: LetterheadFactory(
        workshop=office.workshop, branch=office.branch
    ),
}


@pytest.mark.parametrize("change", NOT_ON_THE_BILL.values(), ids=NOT_ON_THE_BILL.keys())
def test_settle_75_what_the_bill_does_not_keep_never_stops_a_settle(office, change):
    card = card_with_everything(office)
    seen = office.sheet_of(card).stamp

    change(office, card)

    assert office.settle(card, seen=seen).total == Decimal("84000.00")


@pytest.mark.django_db(transaction=True)
def test_settle_75_a_change_saved_as_the_settle_waits_for_its_card_is_seen():
    """The settle waits for the card's lock, then compares the bill as the other save left it."""
    place = Place(Role.OFFICE)
    card = place.card()
    seen = place.sheet_of(card).stamp
    found = []

    def send():
        try:
            found.append(place.settle(card, seen=seen, cancels_seen=0))
        except PreviewChanged as changed:
            found.append(changed)
        finally:
            connection.close()

    thread = threading.Thread(target=send)
    with transaction.atomic():
        JobCard.objects.select_for_update().get(pk=card.pk)
        thread.start()
        wait_for_a_lock()
        JobLine.objects.filter(job_card=card).update(text="Clutch kit replacement")
    thread.join()

    assert [type(answer).__name__ for answer in found] == ["PreviewChanged"]
    assert not Bill.objects.exists()


# The bills settled before: the migration (SETTLE-74).

BEFORE, ITS_OWN_LINES = "0003_cancel_bill", "0004_a_bills_own_lines"


def test_settle_74_the_migration_gives_each_older_bill_its_lines_its_total_and_its_mileage(office):
    usual = office.card(labour="43000", mileage=45230)
    job(office, usual, "Wheel alignment")
    job(office, usual, "AC gas refill", done=False)
    # Settled before each job had an amount: a labour charge with no job done.
    no_job = BillFactory(
        workshop=office.workshop,
        total=Decimal("12500"),
        discount=Decimal("500"),
        line__words="",
        job_card__mileage=None,
    )
    JobLineFactory(workshop=office.workshop, job_card=no_job.job_card, text="Not done")
    PaymentFactory(workshop=office.workshop, bill=no_job, amount=Decimal("12000"))
    changed = office.card(labour="9000")
    bills = [office.settle(usual), no_job, office.settle(changed, cash="8000")]
    kept = [said(bill) for bill in bills]

    older = models_at("billing", BEFORE).get_model("billing", "Bill").objects
    # Cancelled before its bill had lines, and its card changed after that: its money is its own.
    older.filter(pk=bills[2].pk).update(
        cancelled_at=bills[2].settled_at, cancelled_by_id=office.by.pk, cancel_reason="Wrong car"
    )
    JobCard.objects.filter(pk=changed.pk).update(mileage=9)
    makes_it(changed, "50")
    models_at("billing", ITS_OWN_LINES)

    assert [said(bill) for bill in bills[:2]] == kept[:2]
    assert said(bills[2]) == (
        [("Clutch plate replaced", Decimal("9000.00"))],
        Decimal("9000.00"),
        9,
    )
    # An undo would lose what a cancelled bill said, so it is refused.
    with pytest.raises(RuntimeError, match="cannot be undone"), transaction.atomic():
        models_at("billing", BEFORE)
