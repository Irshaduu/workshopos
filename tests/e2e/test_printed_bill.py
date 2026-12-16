"""The printed bill in a real browser (docs/rules/printed-bill.md): Share on a touch screen,
and a print of the bill page. The PDF itself, its name and what it may read are tested in
apps/billing/tests/test_printed_bill.py.

Safari's engine runs as an owner's iPhone, a touch screen, and Chrome's as the office laptop,
with a mouse (conftest.py)."""

from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.billing.tests.factories import BillFactory
from apps.jobs.tests.factories import JobCardFactory

#: A share sheet that only remembers what it was given: a test cannot open the device's own.
SHARE_SHEET = """
window.shared = [];
Object.defineProperty(navigator, "canShare", {
  configurable: true,
  value: (data) => Boolean(data && data.files && data.files.length),
});
Object.defineProperty(navigator, "share", {
  configurable: true,
  value: (data) => {
    if (window.shareFails) {
      return Promise.reject(new DOMException("Refused", "NotAllowedError"));
    }
    window.shared.push(data.files.map((file) => [file.name, file.type, file.size > 0]));
    return Promise.resolve();
  },
});
"""


def test_print_7_8_26_share_sends_the_pdf_itself_from_a_phone_and_a_laptop_keeps_pdf(
    page, sign_in, office, workshop, browser_name
):
    card = JobCardFactory(workshop=workshop, car__plate="KL07EF4321", labour=Decimal("3000"))
    page.add_init_script(SHARE_SHEET)
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[card.pk]))
    share = page.get_by_role("button", name="Share")
    pdf = page.get_by_role("link", name="PDF", exact=True)
    settle = page.get_by_role("button", name="Settle bill")
    page.locator(".paper-bar__menu summary").click()
    open_pdf = page.get_by_role("link", name="Open PDF")
    download = page.get_by_role("link", name="Download PDF")

    if browser_name == "chromium":
        # The office laptop, with a mouse: PDF stays, which is how it prints (PRINT-7), the bar
        # keeps one row, and the menu saves the file but has no second way to open it.
        expect(pdf).to_be_visible()
        expect(share).to_be_hidden()
        expect(download).to_be_visible()
        expect(open_pdf).to_be_hidden()
        assert pdf.bounding_box()["y"] == settle.bounding_box()["y"]
        return

    # The iPhone: Share is there at once, busy until the PDF has arrived, the first one of the
    # server slower, as it loads WeasyPrint and the fonts; the menu opens the PDF instead.
    expect(share).to_be_visible()
    expect(pdf).to_be_hidden()
    expect(open_pdf).to_be_visible()
    expect(download).to_be_visible()
    expect(share).not_to_have_attribute("aria-busy", "true", timeout=20_000)
    # One row under the bill's state: Office has no WhatsApp, so Share and Settle bill fit
    # side by side, equally.
    shared_box, settle_box = share.bounding_box(), settle.bounding_box()
    assert shared_box["y"] == settle_box["y"]
    assert round(shared_box["width"]) == round(settle_box["width"])

    page.locator(".paper-bar__menu summary").click()
    share.click()
    page.wait_for_function("window.shared.length > 0")

    # The file itself, alone, named after the car and the job card (PRINT-4).
    ((name, kind, has_content),) = page.evaluate("window.shared[0]")
    assert name.endswith(f" KL07EF4321 {card.number}.pdf")
    assert (kind, has_content) == ("application/pdf", True)

    # A share that fails says so and stays on the page: an app installed on an iPhone would
    # have no way back from the PDF.
    address = page.url
    page.evaluate("window.shareFails = true")
    share.click()
    expect(page.locator(".paper-share-failed")).to_have_text(
        "This phone could not share the bill. Please try again."
    )
    assert page.url == address

    # In an app installed on an iPhone, nothing opens the PDF itself: Share only (PRINT-26).
    page.add_init_script('Object.defineProperty(navigator, "standalone", {value: true});')
    page.reload()
    expect(share).to_be_visible()
    for way in (pdf, open_pdf, download):
        expect(way).to_be_hidden()


def test_print_11_a_print_of_the_bill_page_holds_only_the_sheet_at_its_true_size(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop, labour=Decimal("3000"))
    # A bill of the card cancelled earlier, whose line, with its reason, never prints
    # (SETTLE-66).
    now = timezone.now()
    BillFactory(
        workshop=workshop,
        job_card=card,
        settled_at=now - timedelta(hours=1),
        cancelled_at=now,
        cancelled_by=office,
        cancel_reason="Settled before the customer paid",
    )
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[card.pk]))
    expect(page.locator(".bill-cancelled")).to_be_visible()
    # On the iPhone the sheet is scaled down to fit the screen; paper takes none of it.
    page.emulate_media(media="print")

    for part in (".tab-bar", ".back", ".paper-bar", ".bill-cancelled"):
        expect(page.locator(part).first).to_be_hidden()
    sheet = page.locator(".sheet")
    expect(sheet).to_be_visible()
    assert sheet.evaluate("sheet => getComputedStyle(sheet).transform") == "none"
