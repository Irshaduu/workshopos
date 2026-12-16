"""Cancelling a bill settled by mistake, in a real browser (docs/rules/settle-bill.md): the
bill's menu, its question over the page, and the Preview it leaves, with its line."""

from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.billing.tests.factories import BillFactory, PaymentFactory


def test_settle_59_61_66_67_a_bill_is_cancelled_from_its_menu_after_its_question(
    page, sign_in, office, workshop
):
    bill = BillFactory(
        workshop=workshop,
        job_card__car__plate="KL07EF4321",
        job_card__labour=Decimal("43000.00"),
        discount=Decimal("3000.00"),
        settled_by=office,
    )
    PaymentFactory(workshop=workshop, bill=bill, amount=Decimal("40000.00"))
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[bill.job_card_id]))

    # The menu's last row asks first, on a card over the page; Keep bill closes it (SETTLE-61).
    page.locator(".paper-bar__menu summary").click()
    page.get_by_role("link", name="Cancel bill").click()
    question = page.get_by_role("dialog", name=f"Cancel bill {bill.number}?")
    expect(question).to_be_visible()
    question.get_by_role("link", name="Keep bill").click()
    expect(question).to_be_hidden()

    # Again, with a reason: the bill is cancelled, and its card's bill is a Preview again,
    # with its notice (SETTLE-59, SETTLE-67).
    page.locator(".paper-bar__menu summary").click()
    page.get_by_role("link", name="Cancel bill").click()
    question.get_by_label("Reason").fill("Settled the wrong car")
    question.get_by_role("button", name="Cancel bill").click()
    expect(
        page.get_by_text(
            f"{bill.number} is cancelled. KL07EF4321 waits on the Completed list, to be "
            "settled again."
        )
    ).to_be_visible()
    expect(page.locator(".paper-bar").get_by_text("Preview", exact=True)).to_be_visible()

    # Its line says who cancelled it and why, and what it said behind a tap (SETTLE-66).
    line = page.locator(f"#cancelled-{bill.number}")
    expect(line).to_contain_text("Settled the wrong car")
    expect(line.get_by_text("₹ 43,000.00")).to_be_hidden()
    line.get_by_text("What it said").click()
    expect(line.get_by_text("₹ 43,000.00")).to_be_visible()
    expect(line.locator(".bill-sum__row--net")).to_contain_text("₹ 40,000.00")
