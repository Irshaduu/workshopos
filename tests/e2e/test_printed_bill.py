"""The printed bill in a real browser (docs/rules/printed-bill.md): Share on a touch screen,
and a print of the bill page. The PDF itself, its name and what it may read are tested in
apps/billing/tests/test_printed_bill.py.

Safari's engine runs as an owner's iPhone, a touch screen, and Chrome's as the office laptop,
with a mouse (conftest.py)."""

from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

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
    window.shared.push(data.files.map((file) => [file.name, file.type, file.size > 0]));
    return Promise.resolve();
  },
});
"""


def test_print_7_8_share_sends_the_pdf_itself_from_a_phone_and_a_laptop_keeps_pdf(
    page, sign_in, office, workshop, browser_name
):
    card = JobCardFactory(workshop=workshop, car__plate="KL07EF4321", labour=Decimal("3000"))
    page.add_init_script(SHARE_SHEET)
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[card.pk]))
    share = page.get_by_role("button", name="Share")
    pdf = page.get_by_role("link", name="PDF")

    if browser_name == "chromium":
        # The office laptop, with a mouse: PDF stays, which is how it prints (PRINT-7).
        expect(pdf).to_be_visible()
        expect(share).to_be_hidden()
        return

    # The iPhone: Share takes PDF's place once the PDF has arrived, the first one of the
    # server slower, as it loads WeasyPrint and the fonts.
    expect(share).to_be_visible(timeout=20_000)
    expect(pdf).to_be_hidden()
    share.click()
    page.wait_for_function("window.shared.length > 0")

    # The file itself, alone, named after the car and the job card (PRINT-4).
    ((name, kind, has_content),) = page.evaluate("window.shared[0]")
    assert name.endswith(f" KL07EF4321 {card.number}.pdf")
    assert (kind, has_content) == ("application/pdf", True)


def test_print_11_a_print_of_the_bill_page_holds_only_the_sheet_at_its_true_size(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop, labour=Decimal("3000"))
    sign_in(page.context, office)
    page.goto(reverse("billing:bill", args=[card.pk]))
    # On the iPhone the sheet is scaled down to fit the screen; paper takes none of it.
    page.emulate_media(media="print")

    for part in (".tab-bar", ".back", ".bill-bar"):
        expect(page.locator(part).first).to_be_hidden()
    sheet = page.locator(".sheet")
    expect(sheet).to_be_visible()
    assert sheet.evaluate("sheet => getComputedStyle(sheet).transform") == "none"
