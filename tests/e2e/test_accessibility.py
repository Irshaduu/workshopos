"""Every page, measured at a phone's, a tablet's and a laptop's width (docs/DESIGN.md,
Accessibility): text and field edges with enough contrast, every tap at least 44 pixels,
and no sideways scroll. The measures are tests/e2e/accessibility.js.

It finds the pages by itself, from the permission matrix: every page a visitor may open, as
that visitor, with a record of their own workshop for a page with a key. A page that shows
rows is measured with a few of them, made the way the query count test makes them, because
a row brings controls of its own. So a new page is measured with no new line here. What
shows only after a tap, like a card over the page, is still measured by hand.

Chrome's engine only: contrast and sizes do not change with the engine, and the time of the
browser step is limited (ADR-0035). One test for each visitor, because the browser tests
empty every table after each test, and that is slow.
"""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.urls import reverse
from test_permissions import FLOOR, MATRIX, OFFICE, OWNER, SIGNED_OUT, address_of
from test_query_counts import FEW, WITH_ROWS

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.workshops.tests.factories import WorkshopFactory

MEASURES = Path(__file__).with_name("accessibility.js")
#: Where the page loads the measures from: an address of the test server, answered by the
#: test, so the page's own rules for scripts let it in (CONTRIBUTING.md).
MEASURES_ADDRESS = "/accessibility-measures.js"

#: A phone, a big phone, a tablet and the office laptop (docs/DESIGN.md, Accessibility).
WIDTHS = (320, 375, 768, 1280)
HEIGHT = 800

#: Addresses of the matrix that answer 200 but are not a page, and why.
NOT_A_PAGE = {
    "jobs:known_plate": "a part of the job card's page, for the plate lookup (KNOWN-19)",
}


def pages_for(visitor, member, workshop):
    """The visitor's pages, each with the answer it must give: the matrix's pages they may
    open, a page that shows rows with a few of them, then the state pages they can meet."""
    pages = []
    for name in sorted(MATRIX):
        if MATRIX[name][visitor] != 200 or name in NOT_A_PAGE:
            continue
        if name in WITH_ROWS:
            address, add_row = WITH_ROWS[name](member)
            for _ in range(FEW):
                add_row()
        else:
            address = address_of(name, workshop)
        pages.append((address, 200))
    if visitor in (SIGNED_OUT, OWNER):
        pages.append(("/no-such-page/", 404))
    if visitor == FLOOR:
        pages.append((reverse("staff:list"), 403))
    return pages


def account_of(visitor):
    """A member of a new workshop, as each role signs in; None when signed out."""
    if visitor == SIGNED_OUT:
        return None
    if visitor == OWNER:
        return MembershipFactory(owner=True)
    return MembershipFactory(role=Role(visitor))


def test_what_is_not_a_page_names_real_addresses():
    """A renamed address must not leave a stale line that hides nothing."""
    assert set(NOT_A_PAGE) <= set(MATRIX)


@pytest.mark.only_browser("chromium")
@pytest.mark.parametrize("visitor", [SIGNED_OUT, OWNER, OFFICE, FLOOR])
def test_every_page_at_every_width(page, sign_in, visitor):
    member = account_of(visitor)
    if member is not None:
        sign_in(page.context, member.user)
    workshop = member.workshop if member is not None else WorkshopFactory()
    page.route(
        f"**{MEASURES_ADDRESS}",
        lambda route: route.fulfill(path=MEASURES, content_type="text/javascript"),
    )
    # The look with no motion, so nothing is measured half-way through a change.
    page.emulate_media(reduced_motion="reduce")

    problems = []
    for address, answer in pages_for(visitor, member, workshop):
        response = page.goto(address)
        assert response.status == answer, f"{address} answered {response.status}"
        assert urlsplit(page.url).path == urlsplit(address).path, f"{address} went to {page.url}"
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": HEIGHT})
            found = page.evaluate(f"async () => (await import('{MEASURES_ADDRESS}')).findings()")
            problems += [f"{address} at {width}: {finding}" for finding in found]

    assert not problems, f"{len(problems)} found:\n" + "\n".join(problems)
