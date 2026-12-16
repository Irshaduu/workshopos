"""The printed bill in a real browser (docs/rules/printed-bill.md): how its PDF leaves a computer
and a phone, and a print of the bill page. The PDF itself, its name and what it may read are tested
in apps/billing/tests/test_printed_bill.py, and the ways out of every kind of device in
tests/js/paper.test.js.

Chrome's engine runs as the office laptop, with a mouse, and Safari's as an owner's iPhone, a touch
screen (conftest.py)."""

from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.billing.tests.factories import BillFactory
from apps.jobs.tests.factories import JobCardFactory
from apps.suppliers.tests.factories import ShopPartFactory

#: A browser with no share list, as on some computers.
NO_SHARE_LIST = 'Object.defineProperty(navigator, "canShare", {value: undefined});'
#: The address of any bill's PDF.
PDF = "**/bill/pdf/"
#: Puts the page's clock six minutes on.
LATER = "(() => { const at = Date.now() + 360000; Date.now = () => at; })()"
#: Adds up how much of the page has moved since it first showed: Chrome's own record of it.
COUNT_MOVES = """
window.moved = 0;
new PerformanceObserver((list) => {
  for (const move of list.getEntries()) window.moved += move.value;
}).observe({ type: "layout-shift", buffered: true });
"""


class BillPage:
    """A bill's page open in the browser: its ways out, the PDFs it asked for, what it shared."""

    def __init__(self, page, card):
        self.page, self.asked = page, []
        self.outside = page.locator(".paper-bar__actions")
        self.menu = page.locator(".paper-bar__menu")
        self.share = page.get_by_role("button", name="Share")
        self.settle = page.get_by_role("button", name="Settle bill")
        self.failed = page.locator(".paper-share-failed")
        page.on(
            "request", lambda request: self.asked.append(request) if self.is_pdf(request) else None
        )
        page.goto(reverse("billing:bill", args=[card.pk]))

    @staticmethod
    def is_pdf(request):
        return request.url.endswith("/bill/pdf/")

    def ready(self):
        """Share is busy until the PDF is here: the first one of the server is slower, as it loads
        WeasyPrint and the fonts."""
        expect(self.share).not_to_have_attribute("aria-busy", "true", timeout=20_000)

    def press_share(self):
        self.share.click()
        self.ready()

    def shared(self):
        """Each share so far: its files, each as its name, its kind and whether it holds any."""
        return self.page.evaluate("window.shared")


@pytest.mark.only_browser("chromium")
def test_print_7_8_26_a_computer_shares_the_pdf_itself_made_at_the_click(
    page, sign_in, share_sheet, office, workshop
):
    card = JobCardFactory(workshop=workshop, car__plate="KL07EF4321", labour=Decimal("3000"))
    sign_in(page.context, office)
    bill = BillPage(page, card)

    # Share and Download PDF side by side, in one row with Settle bill, and Open PDF in the menu.
    download = bill.outside.get_by_role("link", name="Download PDF")
    expect(bill.share).to_be_visible()
    expect(download).to_be_visible()
    assert bill.share.bounding_box()["y"] == bill.settle.bounding_box()["y"]
    bill.menu.locator("summary").click()
    expect(bill.menu.get_by_role("link", name="Open PDF")).to_be_visible()
    expect(bill.menu.get_by_role("link", name="Download PDF")).to_be_hidden()
    bill.menu.locator("summary").click()
    # A bill opened only to be read makes no PDF.
    assert not bill.asked

    # The file itself, alone, named after the car and the job card (PRINT-4).
    bill.press_share()
    ((name, kind, has_content),) = bill.shared()[0]
    assert name.endswith(f" KL07EF4321 {card.number}.pdf")
    assert (kind, has_content) == ("application/pdf", True)
    assert len(bill.asked) == 1

    # Each press asks again, so a bill that changed since is never sent as it was; a second press
    # while the PDF comes, as a double click makes, asks for nothing more.
    held = []
    page.route(PDF, lambda route: held.append(route))
    bill.share.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    expect(bill.share).to_have_attribute("aria-busy", "true")
    for route in held:
        route.continue_()
    page.unroute(PDF)
    bill.ready()
    assert (len(bill.asked), len(bill.shared())) == (2, 2)

    # A share that fails, as when its PDF came too late for the click, says so and stays on the
    # page, and the next press shares that same file at once.
    address = page.url
    page.evaluate("window.shareFails = true")
    bill.press_share()
    expect(bill.failed).to_have_text("This device could not share the bill. Please try again.")
    page.evaluate("window.shareFails = false")
    bill.press_share()
    expect(bill.failed).to_be_empty()
    assert (len(bill.asked), len(bill.shared())) == (3, 3)

    # So does a PDF the server could not make.
    page.route(PDF, lambda route: route.fulfill(status=500, content_type="text/html", body="Sorry"))
    bill.press_share()
    expect(bill.failed).to_have_text("This device could not share the bill. Please try again.")
    page.unroute(PDF)
    assert page.url == address

    # Share stays busy until the list of apps opens, so nobody presses twice.
    page.evaluate("window.shareOpensSlowly = true")
    bill.share.click()
    expect(page.locator("html")).to_have_attribute("data-share", "opening", timeout=20_000)
    expect(bill.share).to_have_attribute("aria-busy", "true")
    page.evaluate("window.openShare()")
    expect(bill.share).not_to_have_attribute("aria-busy", "true")

    # Download PDF saves the same file, under the same name.
    with page.expect_download() as saved:
        download.click()
    assert saved.value.suggested_filename == name

    # Changed on another device since the page opened: the file has the name its PDF has now.
    card.plate = "KL07EF9999"
    card.save()
    page.evaluate("window.shareOpensSlowly = false")
    bill.press_share()
    ((name, *_),) = bill.shared()[-1]
    assert name.endswith(f" KL07EF9999 {card.number}.pdf")


@pytest.mark.only_browser("chromium")
def test_print_8_and_sign_39_a_press_once_signed_out_leads_to_sign_in_and_sends_nothing_again(
    page, sign_in, share_sheet, office, workshop
):
    sign_in(page.context, office)
    bill = BillPage(page, JobCardFactory(workshop=workshop, labour=Decimal("3000")))
    # A page that answers a settle, refused because nothing was typed.
    bill.settle.click()
    page.get_by_role("button", name="Continue").click()
    box = page.get_by_role("dialog", name="Settle bill")
    box.get_by_role("button", name="Settle bill").click()
    expect(box.get_by_role("alert")).to_be_visible()
    box.get_by_role("button", name="Close").click()
    address = urlsplit(page.url).path

    page.context.clear_cookies()
    bill.share.click()

    # The whole page goes to Sign in, and back here after. A settle sent again would say there that
    # it was not saved (SIGN-38).
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    assert parse_qs(urlsplit(page.url).query) == {"next": [address]}
    expect(page.get_by_text("was not saved")).to_have_count(0)


@pytest.mark.only_browser("chromium")
def test_print_8_and_shop_74_the_ways_out_have_their_places_before_a_paper_shows(
    page, sign_in, share_sheet, office, workshop
):
    """The script that places them is slow here, and the page still never moves under a finger."""

    def slowly(route):
        page.wait_for_timeout(300)
        route.continue_()

    page.route("**/js/paper.js", slowly)
    page.add_init_script(COUNT_MOVES)
    sign_in(page.context, office)
    card = JobCardFactory(workshop=workshop, labour=Decimal("3000"))
    part = ShopPartFactory(workshop=workshop)

    for address in (
        reverse("billing:bill", args=[card.pk]),
        reverse("suppliers:statement", args=[part.shop.pk]),
    ):
        page.goto(address)
        expect(page.get_by_role("button", name="Share")).to_be_visible()
        page.wait_for_timeout(300)
        assert page.evaluate("window.moved") == 0, address


@pytest.mark.only_browser("webkit")
def test_print_7_8_26_a_phone_has_the_pdf_ready_before_the_tap(
    page, sign_in, share_sheet, office, workshop
):
    card = JobCardFactory(workshop=workshop, car__plate="KL07EF4321", labour=Decimal("3000"))
    sign_in(page.context, office)
    bill = BillPage(page, card)

    # Share is there at once, alone, busy until its PDF has arrived; the menu has the rest.
    out = bill.outside.get_by_role("link", name="Download PDF")
    open_pdf = bill.menu.get_by_role("link", name="Open PDF")
    row = bill.menu.get_by_role("link", name="Download PDF")
    expect(bill.share).to_be_visible()
    expect(out).to_be_hidden()
    bill.menu.locator("summary").click()
    for way in (open_pdf, row):
        expect(way).to_be_visible()
    bill.menu.locator("summary").click()
    bill.ready()
    # One row under the bill's state and the three dots: Office has no WhatsApp, so Share and
    # Settle bill fit side by side, equally.
    shared_box, settle_box = bill.share.bounding_box(), bill.settle.bounding_box()
    assert shared_box["y"] == settle_box["y"]
    assert round(shared_box["width"]) == round(settle_box["width"])
    dots = bill.menu.locator("summary").bounding_box()
    assert dots["y"] + dots["height"] <= shared_box["y"]

    # The tap shares the file itself, and asks the server for nothing.
    bill.share.click()
    ((name, kind, has_content),) = bill.shared()[0]
    assert name.endswith(f" KL07EF4321 {card.number}.pdf")
    assert (kind, has_content) == ("application/pdf", True)
    assert len(bill.asked) == 1

    # A share that fails says so and stays on the page: an app installed on an iPhone would have
    # no way back from the PDF.
    address = page.url
    page.evaluate("window.shareFails = true")
    bill.share.click()
    expect(bill.failed).to_have_text("This device could not share the bill. Please try again.")
    assert (page.url, len(bill.asked)) == (address, 1)

    # A page left open past five minutes asks again, so an old bill is never sent.
    page.evaluate(LATER)
    page.evaluate("window.shareFails = false")
    bill.press_share()
    assert (len(bill.asked), len(bill.shared())) == (2, 2)

    # A PDF that did not come as the page opened, as on a bad network: the bar stays as it is, and
    # the tap asks for it again.
    page.route(PDF, lambda route: route.abort())
    page.reload()
    bill.ready()
    expect(bill.share).to_be_visible()
    expect(out).to_be_hidden()
    page.unroute(PDF)
    bill.press_share()
    assert len(bill.shared()) == 1

    # In an app installed on an iPhone, nothing opens the PDF itself: Share only (PRINT-26).
    page.add_init_script('Object.defineProperty(navigator, "standalone", {value: true});')
    page.reload()
    expect(bill.share).to_be_visible()
    bill.menu.locator("summary").click()
    expect(bill.menu.get_by_role("link", name="Job card")).to_be_visible()
    for way in (out, open_pdf, row):
        expect(way).to_be_hidden()
    bill.ready()


def test_print_7_8_26_a_browser_with_no_share_list_has_download_pdf_in_its_place(
    page, sign_in, office, workshop
):
    page.add_init_script(NO_SHARE_LIST)
    sign_in(page.context, office)
    bill = BillPage(page, JobCardFactory(workshop=workshop, labour=Decimal("3000")))

    expect(bill.outside.get_by_role("link", name="Download PDF")).to_be_visible()
    expect(bill.share).to_be_hidden()
    bill.menu.locator("summary").click()
    expect(bill.menu.get_by_role("link", name="Open PDF")).to_be_visible()
    expect(bill.menu.get_by_role("link", name="Download PDF")).to_be_hidden()
    assert not bill.asked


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
