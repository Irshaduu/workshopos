"""The printed bill (docs/rules/printed-bill.md): the PDF, its name, what it may read, the
paper, and the bill page's ways out. Who may open the PDF is in tests/test_permissions.py,
and that a longer bill makes no more queries in tests/test_query_counts.py.

Each PDF takes about half a second, so only a few tests make one.
"""

import datetime
import gc
import io
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as date_format
from PIL import Image

from apps.billing.pdf import (
    LOGO_ADDRESS,
    PDF_ORIGIN,
    _fonts,
    bill_document,
    own_files_only,
    render_bill_pdf,
    static_file,
)
from apps.billing.selectors import FILE_NAME_LENGTH, bill_sheet, file_name
from apps.jobs.services import cancel_job_card
from apps.jobs.tests.factories import JobLineFactory
from apps.vehicles.models import Colour
from apps.vehicles.tests.factories import CustomerFactory
from apps.workshops.logo import logo_from_file
from apps.workshops.selectors import logo_of
from apps.workshops.tests.factories import LetterheadFactory

pytestmark = pytest.mark.django_db

#: Millimetres in one of WeasyPrint's CSS pixels (96 to the inch).
MM = 25.4 / 96


def context_of(place, card):
    """What the bill's page gives its PDF (apps/billing/views.py)."""
    sheet = bill_sheet(place.workshop, card.branch, card)
    return {"card": card, "sheet": sheet, "file_name": file_name(sheet, card)}


def request_of(place):
    request = RequestFactory().get("/")
    request.user = place.by
    request.workshop = place.workshop
    request.branch = place.branch
    return request


def document_of(place, card):
    """The bill's PDF laid out in pages, and written, so it knows the fonts it used."""
    document = bill_document(request_of(place), context_of(place, card))
    document.write_pdf()
    return document


def tags_on(page):
    """Every element that has a box on this page of a PDF."""
    return {getattr(box, "element_tag", None) for box in page._page_box.descendants()}


def sheet_of(html):
    """Only the bill as it prints, without the page around it."""
    return html[html.index('<article class="sheet"') : html.index("</article>")]


# ---------- The PDF ----------


def test_print_1_a_preview_and_a_settled_bill_are_each_one_a4_page_in_the_bills_font(office):
    preview = office.card()
    settled = office.card()
    office.settle(settled)

    for card in (preview, settled):
        document = document_of(office, card)

        assert len(document.pages) == 1
        page = document.pages[0]
        assert (round(page.width * MM), round(page.height * MM)) == (210, 297)
        # Every letter, the rupee sign included, is drawn in the font inside the file, so no
        # device puts in a font of its own.
        assert {font.family for font in document.fonts.values()} == {"Bill Sans"}


def test_print_1_the_kept_fonts_take_their_folder_away_when_let_go(office):
    render_bill_pdf(request_of(office), context_of(office, office.card()))
    folder = Path(_fonts()._folder)
    assert folder.is_dir()

    # What the end of the process does (pdf.py, atexit).
    _fonts.cache_clear()
    gc.collect()

    assert not folder.exists()


def test_print_3_a_previews_pdf_is_made_again_from_the_card_as_it_is_now(office):
    card = office.card(mileage=45230)
    first = render_bill_pdf(request_of(office), context_of(office, card))

    card.mileage = 46120
    card.save(update_fields=["mileage"])
    again = render_bill_pdf(request_of(office), context_of(office, card))

    assert first.startswith(b"%PDF-")
    assert again != first


def test_print_20_a_long_bill_goes_on_to_a_second_page_with_its_headings_again(office):
    card = office.card()
    for number in range(40):
        JobLineFactory(workshop=office.workshop, job_card=card, text=f"Job {number}", done=True)

    document = document_of(office, card)

    assert len(document.pages) == 2
    assert "thead" in tags_on(document.pages[1])


# ---------- What the PDF may read (PRINT-6) ----------


def test_print_6_the_pdf_reads_our_own_stylesheets_and_fonts():
    for name in ("css/tokens.css", "billing/sheet.css", "fonts/bill/regular.woff2"):
        assert static_file(f"{PDF_ORIGIN}/static/{name}").is_file()


@pytest.mark.parametrize(
    "address",
    [
        "file:///C:/Windows/win.ini",
        "file:///etc/passwd",
        "https://example.com/static/css/tokens.css",
        "http://pdf.invalid.example.com/static/css/tokens.css",
        "data:text/css,body{color:red}",
        f"{PDF_ORIGIN}/static/../config/settings/base.py",
        f"{PDF_ORIGIN}/static/css/..%2F..%2Fmanage.py",
        f"{PDF_ORIGIN}/static/css\\..\\..\\manage.css",
        f"{PDF_ORIGIN}/static/js/busy.js",
        f"{PDF_ORIGIN}/static/css/no-such-file.css",
        f"{PDF_ORIGIN}/static/css/tokens.css?x=1",
        f"{PDF_ORIGIN}/media/tokens.css",
        f"{PDF_ORIGIN}/admin/",
    ],
)
def test_print_6_the_pdf_refuses_every_other_address(address):
    assert static_file(address) is None
    with pytest.raises(ValueError):
        own_files_only().fetch(address)


def test_print_6_a_job_typed_as_an_image_makes_the_server_fetch_nothing(office):
    card = office.card()
    JobLineFactory(
        workshop=office.workshop,
        job_card=card,
        text='<img src="https://example.com/x.png"><link rel="stylesheet" href="file:///etc/x">',
        done=True,
    )

    # A fetch the fetcher refuses would stop the PDF (fail_on_errors): this one is made.
    assert render_bill_pdf(request_of(office), context_of(office, card)).startswith(b"%PDF-")


# ---------- Its name (PRINT-4) ----------


def named(brand="BMW", car_model="520d", plate="KL10AA1000", bill_number=None, card="JC-0027"):
    """The PDF's name for a sheet like this: settled when it has a bill number."""
    bill = SimpleNamespace(number=bill_number) if bill_number else None
    sheet = SimpleNamespace(
        brand=brand, car_model=car_model, plate=plate, bill=bill, settled=bill is not None
    )
    return file_name(sheet, SimpleNamespace(number=card))


def test_print_4_a_pdf_is_named_after_the_car_and_the_bills_number():
    assert named(bill_number="INV-26-27-0045") == "BMW 520d KL10AA1000 INV-26-27-0045"


def test_print_4_a_previews_pdf_takes_its_job_cards_number():
    assert named() == "BMW 520d KL10AA1000 JC-0027"


@pytest.mark.parametrize(
    ("brand", "car_model", "expected"),
    [
        # Brackets and a slash taken out, not replaced (v1's owners' test, 2026-10-09).
        ("Mercedes-Benz", "C-Class (W205)", "Mercedes-Benz C-Class W205 KL10AA1000 JC-0027"),
        ("Audi", "A/4", "Audi A4 KL10AA1000 JC-0027"),
        # An accent dropped from its letter, and a typed dash read as the plain one.
        ("Škoda", "Octavia", "Skoda Octavia KL10AA1000 JC-0027"),
        ("Mercedes\u2013Benz", "GLE", "Mercedes-Benz GLE KL10AA1000 JC-0027"),
        ("  BMW  ", " X5   M ", "BMW X5 M KL10AA1000 JC-0027"),
    ],
)
def test_print_4_only_letters_digits_spaces_and_dashes_reach_the_name(brand, car_model, expected):
    assert named(brand=brand, car_model=car_model) == expected


def test_print_4_a_missing_part_is_left_out_and_bill_is_the_last_word():
    assert named(plate="") == "BMW 520d JC-0027"
    assert named(brand="", car_model="", plate="") == "JC-0027"
    assert named(brand="", car_model="", plate="", card="") == "Bill"


def test_print_4_a_long_name_is_cut_in_the_car_never_in_the_number():
    name = named(brand="A" * 200, bill_number="INV-26-27-0045")

    assert len(name) == FILE_NAME_LENGTH
    assert name.endswith(" INV-26-27-0045")


# ---------- The paper ----------


def test_print_2_21_the_page_and_the_pdf_read_one_sheet_that_prints_its_colours(client, office):
    client.force_login(office.by)
    card = office.card()
    page = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text
    pdf = render_to_string(
        "billing/bill_pdf.html", context_of(office, card), request=request_of(office)
    )
    sheet_css = finders.find("billing/sheet.css")

    for html in (page, pdf):
        assert "billing/sheet.css" in html
        assert '<article class="sheet"' in html
    with open(sheet_css, encoding="utf-8") as file:
        assert "print-color-adjust: exact" in file.read()


def test_print_21_the_paper_takes_no_colour_from_the_screens():
    """So a bill prints as it did before, whatever the app's look becomes: each colour of the
    sheet is one of the bill's own tokens, or white."""
    sheet = Path(finders.find("billing/sheet.css")).read_text(encoding="utf-8")
    white = {"--color-surface", "--color-text-on-strong"}

    used = set(re.findall(r"--color-[\w-]+", sheet)) - white

    assert used, "The sheet names no colour: check how it is read."
    assert {name for name in used if not name.startswith("--color-bill-")} == set()


def test_print_12_15_a_preview_and_a_settled_bill_are_both_titled_bill(client, office):
    client.force_login(office.by)
    preview = office.card()
    discounted = office.card(labour="43000")
    office.settle(discounted, cash="40000")
    in_full = office.card(labour="43000")
    office.settle(in_full, cash="43000")

    sheets = {
        name: sheet_of(client.get(reverse("billing:bill", kwargs={"key": card.pk})).text)
        for name, card in (("preview", preview), ("discounted", discounted), ("in full", in_full))
    }

    for sheet in sheets.values():
        assert ">BILL<" in sheet
    # Discount only when there is one, then Net; a preview has neither (SETTLE-7).
    assert "DISCOUNT" in sheets["discounted"] and "NET" in sheets["discounted"]
    assert "DISCOUNT" not in sheets["in full"] and "NET" in sheets["in full"]
    assert "DISCOUNT" not in sheets["preview"] and "NET" not in sheets["preview"]


def test_print_13_a_preview_prints_today_and_its_job_card_never_a_bill_number(client, office):
    client.force_login(office.by)
    card = office.card(number="JC-0027")

    sheet = sheet_of(client.get(reverse("billing:bill", kwargs={"key": card.pk})).text)

    today = date_format(timezone.localdate(), "j-M-Y")
    assert f"DATE: {today}" in sheet
    assert "JOB CARD: JC-0027" in sheet
    assert "#:" not in sheet
    assert "PREVIEW" not in sheet.upper()


def test_print_13_14_a_settled_bill_prints_its_date_paid_as_the_workshops_bill_does(client, owner):
    client.force_login(owner.by)
    card = owner.card(number="JC-0027", admitted_date=datetime.date(2026, 10, 1))
    owner.settle(card, paid_on=datetime.date(2026, 10, 5))

    sheet = sheet_of(client.get(reverse("billing:bill", kwargs={"key": card.pk})).text)

    assert "DATE: 5-Oct-2026" in sheet
    assert "#: INV-26-27-0001" in sheet
    assert "JOB CARD: JC-0027" in sheet


def test_print_16_the_paper_never_prints_the_phone_vin_chassis_code_colour_or_note(client, office):
    client.force_login(office.by)
    card = office.card(
        customer=CustomerFactory(workshop=office.workshop, contact_number="9000000001"),
        car__vin="WBA8E9C50GK999999",
        car__chassis_code="G30",
        car__colour=Colour.SILVER,
        note="Customer is a friend of the owner",
    )

    sheet = sheet_of(client.get(reverse("billing:bill", kwargs={"key": card.pk})).text)

    for kept_back in ("9000000001", "WBA8E9C50GK999999", "G30", "Silver", "friend of the owner"):
        assert kept_back not in sheet


# ---------- The bill page's ways out ----------


def test_print_7_8_10_a_preview_and_a_settled_bill_both_offer_the_pdf_and_share(client, office):
    client.force_login(office.by)
    preview = office.card(number="JC-0027")
    settled = office.card(number="JC-0028")
    office.settle(settled)

    for card, name in ((preview, "JC-0027"), (settled, "INV-26-27-0001")):
        html = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text
        pdf = reverse("billing:bill_pdf", kwargs={"key": card.pk})

        assert f'href="{pdf}" target="_blank" data-pdf-link' in html
        # Share waits, hidden, for the page's script to find a device that can share a file,
        # with an empty line for a share that fails (PRINT-8).
        assert f'data-share-pdf="{pdf}"' in html
        assert f"{name}.pdf" in html
        assert '<p class="bill-share-failed" role="status" data-share-failed=' in html


def menu_of(html):
    """Only the bill's menu, behind its three dots."""
    start = html.index('<details class="card-menu bill-bar__menu">')
    return html[start : html.index("</details>", start)]


def test_print_7_26_the_bills_menu_has_the_job_card_open_pdf_and_download_pdf(client, office):
    client.force_login(office.by)
    card = office.card(number="JC-0027")

    html = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text
    menu = menu_of(html)
    pdf = reverse("billing:bill_pdf", kwargs={"key": card.pk})

    assert f'href="{reverse("jobs:edit", kwargs={"key": card.pk})}"' in menu
    # Open PDF waits, hidden, for Share to take PDF's place on a phone (PRINT-7).
    assert f'href="{pdf}" target="_blank" data-pdf-row data-open-pdf hidden' in menu
    # Download PDF saves the file under its own name (PRINT-26).
    assert (
        f'href="{pdf}" download="{context_of(office, card)["file_name"]}.pdf" data-pdf-row' in menu
    )
    # Office cannot change a preview's payments: no such row (ROLE-12).
    assert "Change payments" not in menu


def test_settle_38_change_payments_is_a_row_of_the_menu_that_opens_its_box(client, owner):
    client.force_login(owner.by)
    card = owner.card()
    owner.settle(card)

    html = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text
    menu = menu_of(html)
    row = re.search(
        r'<a class="card-menu__item" href="([^"]+)" data-dialog-open="change-box">', menu
    )

    # The row, never a button outside the menu; its address sends the page with the box open,
    # for a browser with no script (docs/DESIGN.md).
    assert row
    assert html.count('data-dialog-open="change-box"') == 1
    sent_open = client.get(row[1]).text
    assert re.search(
        r'<dialog class="form-dialog bill-settle" id="change-box"[^>]* data-open-now', sent_open
    )
    assert not re.search(r'id="change-box"[^>]* data-open-now', html)


def test_print_7_the_pdf_opens_in_the_browser_named_after_the_car(client, office):
    client.force_login(office.by)
    card = office.card(number="JC-0027")

    answer = client.get(reverse("billing:bill_pdf", kwargs={"key": card.pk}))

    assert answer.status_code == 200
    assert answer["Content-Type"] == "application/pdf"
    assert answer["Content-Disposition"] == (
        f'inline; filename="{context_of(office, card)["file_name"]}.pdf"'
    )
    assert answer.content.startswith(b"%PDF-")


def test_print_5_a_cancelled_card_has_no_pdf(client, office):
    client.force_login(office.by)
    card = office.card()
    cancel_job_card(office.workshop, office.branch, card.pk, office.by, reason="Customer left")

    assert client.get(reverse("billing:bill_pdf", kwargs={"key": card.pk})).status_code == 404


def test_print_9_whatsapp_opens_the_customers_chat_for_an_owner_with_a_mobile(client, owner):
    client.force_login(owner.by)
    card = owner.card(
        customer=CustomerFactory(workshop=owner.workshop, contact_number="9000000001")
    )

    html = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text

    assert 'href="https://wa.me/919000000001" target="_blank" rel="noopener noreferrer"' in html


def test_print_9_office_and_a_number_that_is_not_a_mobile_get_no_whatsapp(client, office, owner):
    client.force_login(office.by)
    card = office.card(
        customer=CustomerFactory(workshop=office.workshop, contact_number="9000000001")
    )
    assert "wa.me" not in client.get(reverse("billing:bill", kwargs={"key": card.pk})).text

    client.force_login(owner.by)
    landline = owner.card(
        customer=CustomerFactory(workshop=owner.workshop, contact_number="04800000000")
    )
    no_number = owner.card()
    for card in (landline, no_number):
        assert "wa.me" not in client.get(reverse("billing:bill", kwargs={"key": card.pk})).text


# ---------- The letterhead (PRINT-17 to PRINT-19) ----------


def kept_logo(size):
    """A logo as the Workshop profile keeps it, from a picture made here."""
    buffer = io.BytesIO()
    Image.new("RGBA", size, (35, 38, 43, 255)).save(buffer, "PNG")
    return logo_from_file(SimpleUploadedFile("logo.png", buffer.getvalue()))


def letterhead_of(place, logo_size=None, **more):
    """A saved version of the place's letterhead, with a logo of this size when one is named."""
    if logo_size is not None:
        logo = kept_logo(logo_size)
        more |= {
            "logo": logo.data,
            "logo_kind": logo.kind,
            "logo_width": logo.width,
            "logo_height": logo.height,
        }
    return LetterheadFactory(workshop=place.workshop, branch=place.branch, **more)


def bill_page_sheet(client, place, card):
    client.force_login(place.by)
    return sheet_of(client.get(reverse("billing:bill", kwargs={"key": card.pk})).text)


def document_with_letterhead(place, card):
    """The bill's PDF laid out as its address makes it: with the letterhead's logo, read from
    the database and given to the fetcher (apps/billing/views.py)."""
    sheet = bill_sheet(place.workshop, card.branch, card)
    logo = None
    context = {"card": card, "sheet": sheet, "file_name": file_name(sheet, card), "logo_src": ""}
    if sheet.letterhead is not None and sheet.letterhead.has_logo:
        logo = logo_of(place.workshop, card.branch, sheet.letterhead.pk)
        context["logo_src"] = LOGO_ADDRESS
    return bill_document(request_of(place), context, logo)


def logo_boxes(document):
    """The logo's size on each page, in millimetres."""
    from weasyprint.formatting_structure import boxes

    return [
        (round(box.width * MM, 2), round(box.height * MM, 2))
        for page in document.pages
        for box in page._page_box.descendants()
        if isinstance(box, boxes.ReplacedBox)
    ]


def test_print_17_the_bill_prints_the_letterhead_and_its_foot(client, office):
    letterhead_of(office)

    sheet = bill_page_sheet(client, office, office.card())

    assert f'<p class="sheet-name">{office.workshop.name}</p>' in sheet
    assert "<span>1 Example Road, Sample Nagar</span>" in sheet
    assert "<span>Malappuram, Kerala 676000</span>" in sheet
    assert "<span>Phone: +91 90000 00001</span>" in sheet
    assert "<span>office@example.com</span>" in sheet
    assert (
        "Should you have any enquiries concerning this bill please contact:"
        "<span>Anil KP, +91 90000 00002</span>"
    ) in sheet


def test_print_17_a_logo_prints_in_the_names_place(client, office):
    version = letterhead_of(office, logo_size=(1320, 300))

    sheet = bill_page_sheet(client, office, office.card())

    address = reverse("billing:logo", args=[version.pk])
    assert f'<img class="sheet-logo" src="{address}" alt="{office.workshop.name}"' in sheet
    assert 'width="800" height="182"' in sheet
    assert "sheet-name" not in sheet


def test_print_17_each_part_prints_only_when_it_is_filled(client, office):
    letterhead_of(office, address="", email="", contact_name="", contact_phone="")

    sheet = bill_page_sheet(client, office, office.card())

    assert "<span>Phone: +91 90000 00001</span>" in sheet
    assert "office@example.com" not in sheet
    assert "sheet-foot" not in sheet


def test_print_17_a_branch_with_no_letterhead_prints_the_name_and_no_foot(client, office):
    sheet = bill_page_sheet(client, office, office.card())

    assert f'<p class="sheet-name">{office.workshop.name}</p>' in sheet
    assert "sheet-address" not in sheet
    assert "sheet-foot" not in sheet


def test_print_19_a_settled_bill_keeps_the_letterhead_it_was_settled_with(client, office):
    letterhead_of(office, saved_at=timezone.now() - datetime.timedelta(minutes=10))
    settled = office.card()
    office.settle(settled)
    later = office.bill_of(settled).settled_at + datetime.timedelta(seconds=1)
    letterhead_of(office, phone="+91 90000 00009", saved_at=later)

    assert "+91 90000 00001" in bill_page_sheet(client, office, settled)
    assert "+91 90000 00009" not in bill_page_sheet(client, office, settled)
    assert "+91 90000 00009" in bill_page_sheet(client, office, office.card())


def test_print_19_a_bill_settled_before_the_first_letterhead_prints_the_name(client, office):
    settled = office.card()
    office.settle(settled)
    later = office.bill_of(settled).settled_at + datetime.timedelta(seconds=1)
    letterhead_of(office, saved_at=later)

    sheet = bill_page_sheet(client, office, settled)

    assert f'<p class="sheet-name">{office.workshop.name}</p>' in sheet
    assert "sheet-address" not in sheet


@pytest.mark.parametrize(
    ("logo_size", "printed"),
    [((1320, 300), (56.0, 12.74)), ((600, 600), (20.0, 20.0))],
    ids=["wide", "square"],
)
def test_print_18_the_logo_prints_at_most_56_by_20_mm_on_one_page(office, logo_size, printed):
    letterhead_of(office, logo_size=logo_size)
    settled = office.card()
    office.settle(settled)

    document = document_with_letterhead(office, settled)

    assert len(document.pages) == 1
    assert logo_boxes(document) == [printed]


def test_print_6_the_fetcher_gives_the_logo_only_when_it_has_one():
    with pytest.raises(ValueError):
        own_files_only().fetch(LOGO_ADDRESS)

    response = own_files_only((b"\x89PNG", "png")).fetch(LOGO_ADDRESS)

    assert response.read() == b"\x89PNG"
    assert response.content_type == "image/png"
    with pytest.raises(ValueError):
        own_files_only((b"\x89PNG", "png")).fetch(f"{LOGO_ADDRESS}?x=1")


def test_print_6_the_pdfs_address_prints_the_logo_from_the_database(client, office):
    letterhead_of(office, logo_size=(1320, 300))
    client.force_login(office.by)

    response = client.get(reverse("billing:bill_pdf", kwargs={"key": office.card().pk}))

    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert b"/Subtype /Image" in response.content


def test_print_6_profile_8_making_a_pdf_leaves_pillow_refusing_a_cut_picture(office):
    from PIL import ImageFile

    ImageFile.LOAD_TRUNCATED_IMAGES = True
    render_bill_pdf(request_of(office), context_of(office, office.card()))

    assert ImageFile.LOAD_TRUNCATED_IMAGES is False
