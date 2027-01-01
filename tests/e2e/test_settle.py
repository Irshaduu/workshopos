"""Settling a bill, in a real browser (docs/rules/settle-bill.md): the cards over the page,
the check, and the settle that is sent once."""

import re
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.billing.models import Bill
from apps.jobs.models import JobLine
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory


def test_settle_10_20_25_a_bill_settles_through_its_check_and_a_second_send_sends_nothing(
    page, sign_in, office, workshop, send_twice
):
    card = JobCardFactory(workshop=workshop, car__plate="KL07EF4321", labour=Decimal("3000.00"))
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[card.pk]))

    # Settle bill first says what is not filled, and never stops the settle (SETTLE-10):
    # the car has no VIN and the card no mileage.
    page.get_by_role("button", name="Settle bill").click()
    before = page.get_by_role("dialog", name="Before you settle")
    expect(before).to_contain_text("no VIN")
    expect(before).to_contain_text("no mileage")
    before.get_by_role("button", name="Continue").click()

    # Sent with nothing typed, the box comes back ready for the first amount, not on its Close.
    box = page.get_by_role("dialog", name="Settle bill")
    box.get_by_role("button", name="Settle bill").click()
    expect(box).to_contain_text("Type what the customer paid, in at least one box.")
    expect(box.get_by_label("Cash")).to_be_focused()

    # What the customer paid, by method. The rest of the bill is the discount, shown before
    # anything is saved (SETTLE-20).
    box.get_by_label("Cash").fill("2500")
    box.get_by_role("button", name="Settle bill").click()
    check = page.get_by_role("dialog", name="Discount ₹ 500.00")
    expect(check).to_contain_text("Net")
    expect(check).to_contain_text("₹ 2,500.00")

    # The busy button stops a second send of the check's Settle bill, and the one send
    # settles the bill, with its number (SETTLE-24, SETTLE-25).
    send_twice(page, check.get_by_role("button", name="Settle bill"), "**/bill/settle/*/")
    expect(
        page.get_by_text(
            re.compile(r"^KL07EF4321 settled\. Its bill number is INV-\d\d-\d\d-0001\.$")
        )
    ).to_be_visible()
    expect(page.locator(".paper-bar").get_by_text("Settled", exact=True)).to_be_visible()


def test_settle_55_72_a_done_job_with_no_amount_stops_the_settle_until_its_amount_is_typed(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop, labour=Decimal("3000"))
    pads = JobLineFactory(workshop=workshop, job_card=card, text="Front brake pads", done=True)
    sign_in(page.context, office)
    bill = reverse("billing:bill", args=[card.pk])
    page.goto(bill)
    settle = page.get_by_role("button", name="Settle bill")

    # What stops it is named, and the job card is the only way on.
    settle.click()
    before = page.get_by_role("dialog", name="Before you settle")
    expect(before).to_contain_text("1 thing stops this settle.")
    expect(before.locator("li").first).to_contain_text("Front brake pads")
    expect(before.get_by_role("button")).to_have_count(0)
    before.get_by_role("link", name="Open job card").click()

    # Its amount is typed there, and the bill opens again with no stop.
    page.get_by_label("Amount of job 2").fill("1800")
    page.get_by_label(f"Actions for {card.car.name}, {card.plate}").click()
    page.get_by_role("button", name="Bill", exact=True).click()
    settle.click()
    expect(before).to_contain_text("3 things are not filled.")
    before.get_by_role("button", name="Continue").click()
    box = page.get_by_role("dialog", name="Settle bill")
    expect(box).to_contain_text("4,800.00")

    # Someone else empties it while the box is open: nothing is saved, and what stops the settle
    # opens by itself.
    JobLine.objects.filter(pk=pads.pk).update(amount=None)
    box.get_by_label("Cash").fill("4800")
    box.get_by_role("button", name="Settle bill").click()
    expect(page.get_by_text("Nothing was saved.")).to_be_visible()
    expect(before).to_contain_text("1 thing stops this settle.")
    assert not Bill.objects.for_workshop(workshop).exists()
