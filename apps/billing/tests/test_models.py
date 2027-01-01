"""What PostgreSQL holds for a bill, its lines and its payments (docs/rules/settle-bill.md)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DataError, transaction
from django.db.models import F, Value
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.billing.models import (
    Bill,
    BillLineKind,
    Payment,
    discount_of,
    net_of,
    number_from,
)
from apps.billing.tests.factories import BillFactory, BillLineFactory, PaymentFactory
from apps.core.money import rounded
from apps.core.tests.postgresql import refused_by_postgresql
from apps.jobs.models import JobCardStatus
from apps.jobs.tests.factories import JobCardFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("year", "count", "number"),
    [
        (2026, 45, "INV-26-27-0045"),
        (2026, 1, "INV-26-27-0001"),
        (2026, 12345, "INV-26-27-12345"),
        (2099, 7, "INV-99-00-0007"),
    ],
)
def test_settle_28_a_number_is_inv_its_financial_year_and_a_count(year, count, number):
    assert number_from(year, count) == number


def test_settle_31_a_number_is_at_most_16_characters_in_its_one_shape():
    assert len(number_from(2026, 999_999)) == 16

    bill = BillFactory()
    with pytest.raises(DataError), transaction.atomic():
        Bill.objects.filter(pk=bill.pk).update(number="INV-26-27-1000000")
    refused_by_postgresql(
        lambda: Bill.objects.filter(pk=bill.pk).update(number="JB-26-027"),
        "billing_bill_number_form",
    )


def test_settle_31_a_number_is_once_in_its_workshop_even_across_branches():
    first = BillFactory()
    there = BranchFactory(workshop=first.workshop)

    refused_by_postgresql(
        lambda: BillFactory(workshop=first.workshop, branch=there, number=first.number),
        "billing_bill_number_once",
    )


def test_settle_31_another_workshop_may_have_the_same_number():
    first = BillFactory()

    BillFactory(number=first.number)


def test_settle_19_a_discount_is_never_below_zero():
    bill = BillFactory()

    # An expression goes straight to PostgreSQL, past the column's own rules (ADR-0029).
    refused_by_postgresql(
        lambda: Bill.objects.filter(pk=bill.pk).update(discount=F("discount") - Decimal("1")),
        "billing_bill_discount_not_negative",
    )


def test_settle_18_a_bill_never_comes_to_zero():
    """Two rules hold it. PostgreSQL names the first one by its name, the discount below the total:
    with no discount, a total of 0 is not above it."""
    bill = BillFactory(discount=Decimal("0"))

    refused_by_postgresql(
        lambda: Bill.objects.filter(pk=bill.pk).update(total=F("total") * 0),
        "billing_bill_discount_below_total",
    )


def test_settle_16_a_discount_is_never_the_whole_bill():
    """The customer paid something, or the visit ends as No charge."""
    refused_by_postgresql(
        lambda: BillFactory(total=Decimal("3000"), discount=Decimal("3000")),
        "billing_bill_discount_below_total",
    )
    assert BillFactory(total=Decimal("3000"), discount=Decimal("2999.99")).net == Decimal("0.01")


def test_settle_7_19_the_discount_and_the_net_are_each_said_in_one_place():
    paid = {"cash": Decimal("20000"), "upi": Decimal("19999.50")}

    discount = discount_of(Decimal("43000"), paid)

    assert discount == Decimal("3000.50")
    assert net_of(Decimal("43000"), discount) == sum(paid.values())
    assert discount_of(Decimal("43000"), {}) == Decimal("43000")


# A line of a bill (SETTLE-74, ADR-0050).

A_PART = {
    "kind": BillLineKind.PART,
    "words": "Front brake pads",
    "quantity": Decimal("2"),
    "customer_price": Decimal("4760"),
    "amount": Decimal("9520"),
}


def test_settle_74_a_part_keeps_its_words_how_many_the_price_of_one_and_the_amount():
    part = BillLineFactory(**A_PART)

    part.refresh_from_db()
    assert (part.words, part.quantity, part.customer_price, part.amount) == (
        "Front brake pads",
        Decimal("2.00"),
        Decimal("4760.00"),
        Decimal("9520.00"),
    )


@pytest.mark.parametrize(
    ("quantity", "price"),
    [
        pytest.param("6.5", "1450", id="6.5 litres"),
        pytest.param("2.5", "33.33", id="half a paisa goes up, 83.325"),
        pytest.param("0.01", "0.50", id="half a paisa of nothing else, 0.005"),
        pytest.param("3", "33.33", id="a third of a hundred"),
        pytest.param("1", "0", id="given free"),
        pytest.param("999999.99", "9999.99", id="a lot"),
    ],
)
def test_settle_74_a_parts_amount_is_its_sum_rounded_half_up(quantity, price):
    """PostgreSQL holds the same rounding that the app works out (rounded(), ADR-0029)."""
    figures = {"quantity": Decimal(quantity), "customer_price": Decimal(price)}
    amount = rounded(figures["quantity"] * figures["customer_price"])

    BillLineFactory(**{**A_PART, **figures, "amount": amount})

    refused_by_postgresql(
        lambda: BillLineFactory(**{**A_PART, **figures, "amount": amount + Decimal("0.01")}),
        "billing_billline_a_job_or_a_whole_part",
    )


@pytest.mark.parametrize(
    "line",
    [
        pytest.param({**A_PART, "quantity": None}, id="a part with no number"),
        pytest.param({**A_PART, "customer_price": None}, id="a part with no price"),
        pytest.param(
            {**A_PART, "quantity": None, "customer_price": None}, id="a part with neither"
        ),
        pytest.param({**A_PART, "quantity": Decimal("0"), "amount": 0}, id="none of a part"),
        pytest.param({**A_PART, "words": " "}, id="a part with no words"),
        pytest.param({"quantity": Decimal("1")}, id="a job with a number"),
        pytest.param({"customer_price": Decimal("0")}, id="a job with a price for one"),
    ],
)
def test_settle_74_a_line_is_a_job_with_its_amount_or_a_whole_part(line):
    refused_by_postgresql(lambda: BillLineFactory(**line), "billing_billline_a_job_or_a_whole_part")


@pytest.mark.parametrize(
    ("line", "rule"),
    [
        # A job or a part, and nothing else, so a kind nobody knows is neither.
        pytest.param({"kind": "labour"}, "a_job_or_a_whole_part", id="another kind"),
        pytest.param(
            {"amount": Value(Decimal("-1"))}, "amount_not_negative", id="a job below zero"
        ),
        # So little of it that its amount is 0.00, which only the price's own rule refuses.
        pytest.param(
            {
                **A_PART,
                "quantity": Decimal("0.01"),
                "customer_price": Value(Decimal("-0.01")),
                "amount": Decimal("0"),
            },
            "customer_price_not_negative",
            id="a part's price below zero",
        ),
    ],
)
def test_settle_74_a_line_is_of_a_kind_we_know_and_never_below_zero(line, rule):
    refused_by_postgresql(lambda: BillLineFactory(**line), f"billing_billline_{rule}")


def test_a_lines_bill_is_of_its_own_workshop():
    theirs = BillFactory()

    refused_by_postgresql(
        lambda: BillLineFactory(bill=theirs), "billing_billline_bill_same_workshop"
    )


def test_settle_16_a_payment_is_above_zero():
    payment = PaymentFactory()

    refused_by_postgresql(
        lambda: Payment.objects.filter(pk=payment.pk).update(amount=F("amount") * 0),
        "billing_payment_amount_above_zero",
    )
    with pytest.raises(ValidationError):
        PaymentFactory.build(bill=payment.bill, workshop=payment.workshop, amount=0).full_clean()


def test_settle_15_a_bill_has_one_payment_for_each_method():
    payment = PaymentFactory()

    refused_by_postgresql(
        lambda: PaymentFactory(workshop=payment.workshop, bill=payment.bill, method=payment.method),
        "billing_payment_one_per_method",
    )


def test_settle_59_a_job_card_has_at_most_one_bill_not_cancelled():
    bill = BillFactory()

    refused_by_postgresql(
        lambda: BillFactory(workshop=bill.workshop, branch=bill.branch, job_card=bill.job_card),
        "billing_bill_one_not_cancelled_per_job_card",
    )


def test_settle_59_a_cancelled_bill_leaves_room_for_the_cards_next_bill():
    now = timezone.now()
    cancelled = BillFactory(
        settled_at=now - timedelta(hours=1),
        cancelled_at=now,
        cancelled_by=UserFactory(),
        cancel_reason="Wrong car",
    )

    again = BillFactory(
        workshop=cancelled.workshop, branch=cancelled.branch, job_card=cancelled.job_card
    )

    assert again.job_card_id == cancelled.job_card_id
    assert not again.is_cancelled
    assert cancelled.is_cancelled


@pytest.mark.parametrize(
    "cancel",
    [
        pytest.param({"cancelled_at": "now"}, id="when, with no who or why"),
        pytest.param({"cancelled_at": "now", "cancelled_by": "user"}, id="no why"),
        pytest.param({"cancel_reason": "Wrong car"}, id="why, with no when or who"),
        pytest.param({"cancelled_by": "user", "cancel_reason": "Wrong car"}, id="no when"),
    ],
)
def test_settle_57_who_when_and_why_of_a_cancel_come_together(cancel):
    now = timezone.now()
    values = {
        "settled_at": now - timedelta(hours=1),
        "cancelled_at": now if "cancelled_at" in cancel else None,
        "cancelled_by": UserFactory() if "cancelled_by" in cancel else None,
        "cancel_reason": cancel.get("cancel_reason", ""),
    }

    refused_by_postgresql(lambda: BillFactory(**values), "billing_bill_cancelled_whole")


def test_settle_57_a_bill_is_cancelled_after_it_was_settled_never_before():
    now = timezone.now()

    refused_by_postgresql(
        lambda: BillFactory(
            settled_at=now,
            cancelled_at=now - timedelta(minutes=1),
            cancelled_by=UserFactory(),
            cancel_reason="Wrong car",
        ),
        "billing_bill_cancelled_after_settled",
    )


def test_a_bills_branch_is_its_job_cards_by_postgresql():
    bill = BillFactory()
    there = BranchFactory(workshop=bill.workshop)
    card_there = JobCardFactory(workshop=bill.workshop, branch=there, status=JobCardStatus.SETTLED)

    refused_by_postgresql(
        lambda: Bill.objects.filter(pk=bill.pk).update(job_card=card_there),
        "billing_bill_job_card_same_branch",
    )
    with pytest.raises(ValidationError) as refused:
        BillFactory.build(
            workshop=bill.workshop, branch=bill.branch, job_card=card_there
        ).full_clean()
    assert "This belongs to another branch." in refused.value.messages
