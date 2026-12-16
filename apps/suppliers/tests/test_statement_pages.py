"""A shop's statement as it prints, its PDF, and its page (docs/rules/shops.md, SHOP-72 to SHOP-88).
What it holds, line by line, is tested at its selector: test_statement.py. What any paper's PDF may
read: apps/core/tests/test_pdf.py. Who may open the two addresses: tests/test_permissions.py. Share
on a phone: tests/e2e/test_spare_shops.py.

The paper is read as the page and the PDF both make it, from one template. A PDF takes about half a
second, so only the tests of its pages make one.
"""

import datetime
import re
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.pdf import pdf_document
from apps.core.periods import Period, chosen_period
from apps.suppliers import selectors
from apps.suppliers.selectors import (
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    statement_file_name,
    statement_of,
)
from apps.suppliers.services import add_cash_purchase
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.workshops.models import Branch
from apps.workshops.tests.factories import LetterheadFactory, WorkshopFactory

pytestmark = pytest.mark.django_db

#: Millimetres in one of WeasyPrint's CSS pixels (96 to the inch).
MM = 25.4 / 96
#: The period of the lab's own paper, and the moment it was made.
FIRST, LAST = datetime.date(2026, 12, 1), datetime.date(2026, 12, 15)
MADE_AT = datetime.datetime(2026, 12, 15, 15, 5, tzinfo=timezone.get_default_timezone())


@pytest.fixture
def workshop():
    return WorkshopFactory(name="Workshop A")


@pytest.fixture
def office(client, workshop):
    member = MembershipFactory(workshop=workshop, role=Role.OFFICE)
    client.force_login(member.user)
    return member


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, name="Bosch Car Service Kochi")


def december(day):
    return FIRST.replace(day=day)


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def bought(shop, name, price, on, **values):
    price = None if price is None else Decimal(price)
    values = {"name": name, "shop_price": price, "ordered_on": on} | values
    return ShopPartFactory(workshop=shop.workshop, shop=shop, **values)


def paid(shop, amount, on, **values):
    values |= {"amount": Decimal(amount), "paid_on": on}
    return ShopPaymentFactory(workshop=shop.workshop, shop=shop, **values)


def let_off(shop, amount, on, **values):
    values |= {"amount": Decimal(amount), "given_on": on}
    return ShopDiscountFactory(workshop=shop.workshop, shop=shop, **values)


def statement(shop, first=FIRST, last=LAST, period=Period.CUSTOM):
    """The shop's statement, made on the lab's own day."""
    branch = Branch.objects.for_workshop(shop.workshop).first()
    chosen = chosen_period(
        period,
        timezone.localdate(MADE_AT),
        offered=SHOP_PERIODS,
        first_period=SHOP_FIRST_PERIOD,
        first=first,
        last=last,
    )
    return statement_of(shop.workshop, branch, shop, chosen, now=MADE_AT)


def request_of(shop):
    request = RequestFactory().get("/")
    request.workshop = shop.workshop
    return request


def paper_of(made):
    """The paper, as its page shows it and its PDF is made from it (PRINT-2)."""
    return render_to_string(
        "suppliers/_statement.html", {"statement": made}, request=request_of(made.shop)
    )


def document_of(made):
    """The statement's PDF laid out in pages, and written, so it knows the fonts it used."""
    context = {"statement": made, "file_name": statement_file_name(made)}
    document = pdf_document(request_of(made.shop), "suppliers/statement_pdf.html", context)
    document.write_pdf()
    return document


def words_of(html):
    """What a part of a page says, as a person reads it."""
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL))
    return " ".join(unescape(plain).split())


def rows_of(html):
    """The paper's lines, each as the words of its cells, an empty cell as nothing."""
    body = html[html.index("<tbody>") : html.index("</tbody>")]
    return [
        [words_of(cell) for cell in re.findall(r"<td.*?</td>", row, flags=re.DOTALL)]
        for row in re.findall(r"<tr.*?</tr>", body, flags=re.DOTALL)
    ]


def notes_of(html):
    return [words_of(note) for note in re.findall(r'<p class="statement-note">.*?</p>', html)]


def sheet_in(page):
    """Only the paper of a whole page."""
    return page[page.index('<article class="sheet"') : page.index("</article>")]


def page_address(shop, query=""):
    return reverse("suppliers:statement", kwargs={"key": shop.pk}) + query


def pdf_address(shop, query=""):
    return reverse("suppliers:statement_pdf", kwargs={"key": shop.pk}) + query


def shop_address(shop, query=""):
    return reverse("suppliers:shop", kwargs={"key": shop.pk}) + query


THE_LABS_PERIOD = "?period=custom&from=2026-12-01&to=2026-12-15"


# ---------- The paper ----------


def test_shop_72_the_paper_says_every_line_and_nothing_else(shop):
    bought(shop, "Clutch kit", "48475", datetime.date(2026, 11, 3))
    paid(shop, "25000", datetime.date(2026, 11, 20))
    bought(shop, "Rear shock absorber", "4200", december(4), quantity=2, received_on=december(6))
    paid(shop, "15000", december(6), method="upi")
    bought(shop, "Engine oil 5W-30, litres", "850.50", december(10), quantity=Decimal("6.5"))
    bought(shop, "Hose clip, given free", "0", december(11))
    paid(shop, "22000", december(13))
    let_off(shop, "150", december(13))
    bought(shop, "Cabin air filter", None, december(14))
    bought(shop, "Wiper blades, front pair", None, december(14), quantity=3, received_on=None)

    paper = paper_of(statement(shop))

    # Every word of it, so nothing that is not in this list can ever print (SHOP-80).
    assert words_of(paper[: paper.index("<tbody>")]) == (
        "Bosch Car Service Kochi 1-Dec-2026 to 15-Dec-2026, 5 parts Statement "
        "DATE ordered or paid RECEIVED DETAILS PURCHASED PAID DISCOUNT TO PAY"
    )
    assert rows_of(paper) == [
        ["30-Nov-2026", "", "To pay before this period", "", "", "", "23,475.00"],
        [
            "4-Dec-2026",
            "6-Dec-2026",
            "Rear shock absorber 2 x 4,200.00",
            "8,400.00",
            "",
            "",
            "31,875.00",
        ],
        ["6-Dec-2026", "", "Payment, UPI", "", "15,000.00", "", "16,875.00"],
        [
            "10-Dec-2026",
            "10-Dec-2026",
            "Engine oil 5W-30, litres 6.5 x 850.50",
            "5,528.25",
            "",
            "",
            "22,403.25",
        ],
        [
            "11-Dec-2026",
            "11-Dec-2026",
            "Hose clip, given free 1 x 0.00",
            "0.00",
            "",
            "",
            "22,403.25",
        ],
        ["13-Dec-2026", "", "Payment, Cash", "", "22,000.00", "", "403.25"],
        ["13-Dec-2026", "", "Discount", "", "", "150.00", "253.25"],
        [
            "14-Dec-2026",
            "14-Dec-2026",
            "Cabin air filter Quantity 1",
            "Not priced",
            "",
            "",
            "253.25",
        ],
        [
            "14-Dec-2026",
            "Not received",
            "Wiper blades, front pair Quantity 3",
            "Not priced",
            "",
            "",
            "253.25",
        ],
        [
            "15-Dec-2026",
            "",
            "To pay by Workshop A",
            "13,928.25",
            "37,000.00",
            "150.00",
            "253.25",
        ],
    ]
    assert words_of(paper[paper.index("</tbody>") :]) == (
        "A part not priced adds nothing until its price is known. "
        "Made by Workshop A on 15-Dec-2026 at 3:05 PM."
    )


@pytest.mark.parametrize(
    ("period", "first", "last", "words"),
    [
        (Period.CUSTOM, FIRST, LAST, "1-Dec-2026 to 15-Dec-2026, 1 part"),
        (Period.CUSTOM, LAST, LAST, "15-Dec-2026, no parts"),
        (Period.ALL_TIME, None, None, "Up to 15-Dec-2026, 1 part"),
        (Period.THIS_YEAR, None, None, "1-Jan-2026 to 15-Dec-2026, 1 part"),
    ],
)
def test_shop_72_its_head_says_the_days_and_how_many_parts(shop, period, first, last, words):
    bought(shop, "Clutch kit", "48475", december(3))

    paper = paper_of(statement(shop, first, last, period))

    assert words_of(re.search(r'<p class="statement-days">.*?</p>', paper)[0]) == words


def test_shop_72_all_time_has_no_line_before_it(shop):
    bought(shop, "Clutch kit", "48475", december(3))

    rows = rows_of(paper_of(statement(shop, None, None, Period.ALL_TIME)))

    assert [row[2] for row in rows] == ["Clutch kit 1 x 48,475.00", "To pay by Workshop A"]


def test_shop_84_an_advance_says_so_under_its_figure_and_never_with_a_minus(shop):
    paid(shop, "2850", datetime.date(2026, 11, 28))
    bought(shop, "Control arm", "7150", december(3))
    paid(shop, "8000", december(9), method="bank_transfer")

    paper = paper_of(statement(shop))

    rows = rows_of(paper)
    assert [row[-1] for row in rows] == [
        "2,850.00 Advance",
        "4,300.00",
        "3,700.00 Advance",
        "3,700.00 Advance",
    ]
    assert (rows[0][2], rows[-1][2]) == (
        "Advance before this period",
        "Advance paid by Workshop A",
    )
    assert not re.search(r"-\d[\d,]*\.\d\d", words_of(paper))


def test_shop_84_at_zero_it_reads_nothing_to_pay_and_names_nobody(shop):
    bought(shop, "Water pump", "8650", december(5))
    paid(shop, "8500", december(5))
    let_off(shop, "150", december(5))

    rows = rows_of(paper_of(statement(shop)))

    assert rows[0][2:] == ["Nothing to pay before this period", "", "", "", "0.00"]
    assert rows[-1][2:] == ["Nothing to pay", "8,650.00", "8,500.00", "150.00", "0.00"]


def test_shop_84_it_says_which_earlier_parts_may_make_the_shops_figure_higher(shop):
    earlier = datetime.date(2026, 11, 20)
    bought(shop, "Clutch kit", "48475", earlier)
    bought(shop, "Gearbox mount", None, earlier)

    one = paper_of(statement(shop))
    bought(shop, "Gearbox mount, rear", None, earlier)
    two = paper_of(statement(shop))

    assert rows_of(one)[0][2] == "To pay before this period 1 part not priced"
    assert rows_of(two)[0][2] == "To pay before this period 2 parts not priced"
    # Said under the table too, though this period lists no part.
    assert notes_of(one)[0] == "A part not priced adds nothing until its price is known."


def test_shop_84_with_every_part_priced_it_has_no_word_about_it(shop):
    bought(shop, "Clutch kit", "48475", december(3))

    assert notes_of(paper_of(statement(shop))) == ["Made by Workshop A on 15-Dec-2026 at 3:05 PM."]


def test_shop_80_the_paper_never_holds_what_is_the_workshops_own(workshop):
    """Each thing SHOP-80 names that a shop's records can hold today, filled with a marked value.
    What a car brings, like its plate, its customer and their price, comes with Parts on the job
    card, and joins this list there."""
    typist = MembershipFactory(workshop=workshop, user__username="marked-typist").user
    shop = ShopFactory(
        workshop=workshop, name="Kochi Spares", phone="9000000077", address="Marked Road"
    )
    LetterheadFactory(
        workshop=workshop,
        logo=b"\x89PNG marked",
        logo_kind="png",
        logo_width=10,
        logo_height=10,
        address="Marked Street",
        phone="+91 90000 00088",
        email="marked@example.com",
        contact_name="Marked Manager",
        contact_phone="+91 90000 00099",
    )
    mine = {"typed_by": typist}
    bought(shop, "Clutch kit", "48475", december(3), ordered_for="Marked BMW X5 KL07AB1234", **mine)
    paid(shop, "25000", december(4), note="Marked note, Ramesh", **mine)
    let_off(shop, "150", december(4), note="Marked reason", **mine)
    made = statement(shop)
    context = {"statement": made, "file_name": statement_file_name(made)}

    printed = render_to_string(
        "suppliers/statement_pdf.html", context, request=request_of(shop)
    ).lower()

    assert "clutch kit" in printed
    assert "kochi spares" in printed
    for kept_back in (
        "marked",
        "kl07ab1234",
        "ramesh",
        "9000000077",
        "90000 00088",
        "90000 00099",
        "<img",
        typist.shown_name().lower(),
    ):
        assert kept_back not in printed, kept_back


# ---------- Its PDF ----------


def lines_on(page):
    """The table rows of one page of a PDF, each with its class, in their order."""
    rows = {}
    for box in page._page_box.descendants():
        if getattr(box, "element_tag", None) == "tr" and box.element is not None:
            rows.setdefault(id(box.element), (box.element, box.element.get("class", "")))
    return list(rows.values())


def text_on(page):
    """Every word drawn on one page of a PDF, its margins too."""
    from weasyprint.formatting_structure import boxes

    return " ".join(
        box.text for box in page._page_box.descendants() if isinstance(box, boxes.TextBox)
    )


def a_long_statement(shop, lines):
    """One with this many lines, each a payment of what was bought before, so each takes one line
    of the paper."""
    bought(shop, "Gearbox", "900000", datetime.date(2026, 11, 3))
    for number in range(lines):
        paid(shop, "100", december(1 + number % 15))
    return statement(shop)


def test_shop_74_the_pdf_is_a4_in_the_bills_font(shop):
    bought(shop, "Clutch kit", None, december(3), received_on=None)

    document = document_of(statement(shop))

    assert len(document.pages) == 1
    page = document.pages[0]
    assert (round(page.width * MM), round(page.height * MM)) == (210, 297)
    assert {font.family for font in document.fonts.values()} == {"Bill Sans"}
    # One page needs no number, and its head names the shop already.
    assert "1 / 1" not in text_on(page)


def test_shop_85_a_long_statement_repeats_its_headings_and_names_the_shop_on_each_page(shop):
    document = document_of(a_long_statement(shop, 80))

    first, second, third = (text_on(page) for page in document.pages)
    assert "2 / 3" in second
    assert "3 / 3" in third
    assert "1 / 3" not in first
    for later in (second, third):
        assert "PURCHASED" in later
        assert later.count(shop.name) == 1
    # Every line prints once: no row is lost or split between two pages.
    lines = [line for page in document.pages for line in lines_on(page)]
    assert sum(css == "" for _element, css in lines) == 80 + len(document.pages)
    assert sum("statement-edge" in css for _element, css in lines) == 2


@pytest.mark.parametrize("name", ["Kochi Spares " * 11, "W" * 150], ids=["words", "one word"])
def test_shop_85_the_longest_shop_name_leaves_the_pages_number_whole(shop, name):
    shop.name = name

    page = document_of(a_long_statement(shop, 40)).pages[1]

    head = {
        box.at_keyword: [line for line in box.descendants() if type(line).__name__ == "LineBox"]
        for box in page._page_box.children
        if getattr(box, "at_keyword", "") in ("@top-left", "@top-right")
    }
    assert len(head["@top-right"]) == 1
    # Inside the paper's margins: 12 mm at the left and at the right, and off no edge.
    for line in [*head["@top-left"], *head["@top-right"]]:
        assert line.position_x * MM >= 11.9
        assert (line.position_x + line.width) * MM <= 198.1
        assert line.position_y >= 0


def test_shop_85_its_last_line_never_stands_alone_at_the_top_of_a_page(shop):
    made = a_long_statement(shop, 40)
    pages = []

    # Around the length that fills one page, where the last line falls to the next.
    for lines in range(30, 36):
        document = document_of(replace(made, lines=made.lines[:lines]))
        pages.append(len(document.pages))
        on_its_page = [css for _element, css in lines_on(document.pages[-1])]
        assert "statement-end" in on_its_page[-1]
        # The headings, at least one line, and the last line.
        assert len(on_its_page) >= 3, f"With {lines} lines its last line stands alone."

    assert set(pages) == {1, 2}, f"The lengths tried no longer reach a page's end: {pages}"


def test_shop_85_a_crore_with_its_paise_stays_on_one_line_inside_its_column(shop):
    bought(shop, "Engine, complete", "11248650.55", december(2))
    paid(shop, "10000000.25", december(8))
    let_off(shop, "248650.55", december(8))

    page = document_of(statement(shop)).pages[0]

    cells = [
        box
        for box in page._page_box.descendants()
        if getattr(box, "element_tag", None) == "td"
        and box.element is not None
        and box.element.get("class") == "statement-money"
    ]
    measured = 0
    for cell in cells:
        for line in (child for child in cell.descendants() if hasattr(child, "text")):
            measured += 1
            assert line.position_x >= cell.content_box_x() - 0.01, line.text
            assert line.width <= cell.width + 0.01, line.text
    assert measured >= 10
    assert "1,12,48,650.55" in text_on(page)


def test_shop_74_the_pdfs_address_answers_with_it_named_after_the_shop(client, office, shop):
    bought(shop, "Clutch kit", "48475", december(3))

    answer = client.get(pdf_address(shop, THE_LABS_PERIOD))

    assert answer.status_code == 200
    assert answer["Content-Type"] == "application/pdf"
    assert answer["Content-Disposition"] == (
        'inline; filename="Bosch Car Service Kochi Statement 1-Dec-2026 to 15-Dec-2026.pdf"'
    )
    assert answer.content.startswith(b"%PDF-")


# ---------- Its page ----------


def test_shop_86_the_shops_page_opens_it_for_the_period_shown_and_it_goes_back_there(
    client, office, shop
):
    for days in range(60):
        bought(shop, "Oil filter", "850", ago(days % 20))
    as_left = "?period=all_time&by=received&page=2"

    shops_page = client.get(shop_address(shop, as_left)).text
    link = re.search(
        r'<a class="btn btn--small" href="([^"]+)">(?:(?!</a>).)*Statement</a>', shops_page
    )
    page = client.get(unescape(link[1])).text

    assert unescape(link[1]) == page_address(shop, as_left)
    assert (
        f'<a class="back" href="{shop_address(shop)}?period=all_time&amp;by=received&amp;page=2"'
        in page
    )
    assert "Up to" in sheet_in(page)
    # The day the history is seen by is not the paper's, so its PDF is not asked for it.
    assert f'href="{pdf_address(shop)}?period=all_time" target="_blank" data-pdf-link' in page


def test_shop_86_its_own_period_filter_keeps_the_way_back(client, office, shop):
    bought(shop, "Oil filter", "850", ago(0))

    page = client.get(page_address(shop, "?by=received&page=3")).text
    month = re.search(
        r'<a class="period__row" href="([^"]+)"[^>]*>(?:(?!</a>).)*This month</a>', page
    )
    of_the_month = client.get(unescape(month[1])).text

    # Another period starts at the first page of the history again (PERIOD-14).
    assert unescape(month[1]) == page_address(shop, "?period=this_month&by=received")
    assert (
        f'<a class="back" href="{shop_address(shop)}?period=this_month&amp;by=received"'
        in of_the_month
    )


@pytest.mark.parametrize(
    "days", ["from=0001-01-01&to=0001-01-31", "from=0001-01-01&to=9999-12-31", "from=9999-12-31"]
)
def test_shop_86_any_days_a_date_box_takes_make_a_page_and_a_pdf(client, office, shop, days):
    bought(shop, "Oil filter", "850", ago(0))

    for address in (page_address, pdf_address):
        assert client.get(address(shop, f"?period=custom&{days}")).status_code == 200


def test_print_7_8_26_it_leaves_as_a_bill_does(client, office, shop):
    bought(shop, "Clutch kit", "48475", december(3))

    page = client.get(page_address(shop, THE_LABS_PERIOD)).text
    pdf = pdf_address(shop, THE_LABS_PERIOD).replace("&", "&amp;")
    name = "Bosch Car Service Kochi Statement 1-Dec-2026 to 15-Dec-2026.pdf"

    assert f'href="{pdf}" target="_blank" data-pdf-link' in page
    assert f'data-share-pdf="{pdf}" data-share-name="{name}" hidden' in page
    assert f'href="{pdf}" target="_blank" data-pdf-row data-open-pdf hidden' in page
    assert f'href="{pdf}" download="{name}" data-pdf-row' in page
    assert 'data-share-failed="This phone could not share the statement. Please try again."' in page


def test_shop_75_a_turned_off_shop_still_has_its_statement(client, office, shop):
    bought(shop, "Clutch kit", "48475", ago(3))
    paid(shop, "48475", ago(2))
    shop.is_active = False
    shop.save()

    assert page_address(shop) in client.get(shop_address(shop)).text
    page = client.get(page_address(shop))
    assert page.status_code == 200
    assert "Nothing to pay" in sheet_in(page.text)
    assert client.get(pdf_address(shop)).content.startswith(b"%PDF-")


def test_shop_86_a_shop_paid_before_anything_was_bought_has_one_too(client, office, shop):
    assert page_address(shop) not in client.get(shop_address(shop)).text

    paid(shop, "5000", ago(0))
    shops_page = client.get(shop_address(shop)).text

    assert "Nothing bought yet" in shops_page
    assert page_address(shop) in shops_page
    rows = rows_of(sheet_in(client.get(page_address(shop)).text) + "</article>")
    assert rows[-1][2:] == [
        "Advance paid by Workshop A",
        "0.00",
        "5,000.00",
        "0.00",
        "5,000.00 Advance",
    ]


def test_shop_87_cash_purchase_has_none(client, office, workshop):
    cash = add_cash_purchase(workshop)
    bought(cash, "Bulb", "180", ago(1))

    shops_page = client.get(shop_address(cash)).text

    assert "Purchase history" in shops_page
    assert "Statement" not in shops_page
    for address in (page_address(cash), pdf_address(cash)):
        assert client.get(address).status_code == 404


def test_shop_88_a_period_too_long_says_what_to_do_and_makes_no_pdf(
    client, office, shop, monkeypatch
):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 2)
    for days in range(3):
        bought(shop, "Oil filter", "850", ago(days))

    page = client.get(page_address(shop, "?period=all_time")).text
    pdf = client.get(pdf_address(shop, "?period=all_time"))

    assert "Too long for one statement" in page
    assert "One statement holds 1,000 lines" in page
    assert '<article class="sheet"' not in page
    for way in ("data-pdf-link", "data-share-pdf", "data-pdf-row"):
        assert way not in page
    # The period can still be changed there, and the PDF's address leads to the same words.
    assert 'class="period"' in page
    assert (pdf.status_code, pdf.url) == (302, page_address(shop, "?period=all_time"))
