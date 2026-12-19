"""What the tests of a statement share, a spare shop's and a stock shop's (docs/rules/shops.md,
docs/rules/stock.md): what was paid, making one for the lab's own days, and reading the paper and
its PDF as a person does."""

import datetime
import re
from decimal import Decimal
from html import unescape

from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import timezone

from apps.core.pdf import pdf_document
from apps.core.periods import Period, chosen_period
from apps.suppliers.selectors import (
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    statement_file_name,
    statement_of,
)
from apps.suppliers.tests.factories import ShopDiscountFactory, ShopPaymentFactory
from apps.workshops.models import Branch

#: Millimetres in one of WeasyPrint's CSS pixels (96 to the inch).
MM = 25.4 / 96
#: The period of the lab's own paper, and the moment it was made.
FIRST, LAST = datetime.date(2026, 12, 1), datetime.date(2026, 12, 15)
MADE_AT = datetime.datetime(2026, 12, 15, 15, 5, tzinfo=timezone.get_default_timezone())


def december(day):
    return FIRST.replace(day=day)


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


def sheet_in(page):
    """Only the paper of a whole page."""
    return page[page.index('<article class="sheet"') : page.index("</article>")]


def notes_of(html):
    return [words_of(note) for note in re.findall(r'<p class="statement-note">.*?</p>', html)]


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
