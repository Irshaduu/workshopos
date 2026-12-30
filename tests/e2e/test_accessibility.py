"""Every page, measured at a phone's, a tablet's and a laptop's width (docs/DESIGN.md,
Accessibility): text and field edges with enough contrast, every tap at least 44 pixels,
no sideways scroll, no figure and no button's words broken over two lines, and no figure past
its tile's edge; and once for each page, no id used twice, so each label names its own box, and
no quiet box in sand off a white card, where it would not show. The measures are
tests/e2e/accessibility.js. Chrome's engine here is a laptop with a mouse, so from 1,232 pixels
wide it measures the sidebar too (ROLE-40).

It finds the pages by itself, from the permission matrix: every page a visitor may open, as
that visitor, with a record of their own workshop for a page with a key. A page that shows
rows is measured with a few of them, made the way the query count test makes them, because
a row brings controls of its own. So a new page is measured with no new line here. The
browser has a share list, as the office laptop's own has, so a printed paper's bar is measured
with all its buttons (PRINT-8). The menu is on every page and shows only after a tap, so it is
opened once for each role, on a phone (ROLE-43). What else shows only after a tap, like a card
over the page, is still measured by hand.

Chrome's engine only: contrast and sizes do not change with the engine, and the time of the
browser step is limited (ADR-0035). One test for each visitor, because the browser tests
empty every table after each test, and that is slow.
"""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.urls import reverse
from test_permissions import FLOOR, MATRIX, NOT_A_PAGE, OFFICE, OWNER, SIGNED_OUT, address_of
from test_query_counts import FEW, WITH_ROWS

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.workshops.tests.factories import WorkshopFactory

MEASURES = Path(__file__).with_name("accessibility.js")
#: Where the page loads the measures from: an address of the test server, answered by the
#: test, so the page's own rules for scripts let it in (CONTRIBUTING.md).
MEASURES_ADDRESS = "/accessibility-measures.js"

#: A phone, a big phone, a tablet, the narrowest window with the sidebar, where the page
#: beside it is narrowest (ROLE-40), and the office laptop (docs/DESIGN.md, Accessibility).
WIDTHS = (320, 375, 768, 1232, 1280)
PHONES = (320, 375)
HEIGHT = 800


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


@pytest.fixture
def found_by(page):
    """Asks the measures what is wrong on the page open now."""
    page.route(
        f"**{MEASURES_ADDRESS}",
        lambda route: route.fulfill(path=MEASURES, content_type="text/javascript"),
    )
    # The look with no motion, as a person can ask for it.
    page.emulate_media(reduced_motion="reduce")
    return lambda measure: page.evaluate(
        f"async () => (await import('{MEASURES_ADDRESS}')).{measure}()"
    )


@pytest.mark.only_browser("chromium")
def test_a_page_on_a_machine_too_busy_to_draw_is_measured_after_its_changes(
    page, sign_in, found_by
):
    member = account_of(OFFICE)
    sign_in(page.context, member.user)
    page.goto(address_of("inventory:count_history", member.workshop))
    for width in (375, 768):
        page.set_viewport_size({"width": width, "height": HEIGHT})
        # Nothing moves on, as when nothing is drawn. The room for the bar over the page's back
        # control is then still a phone's, where the bar stands at the foot.
        page.evaluate("() => document.getAnimations().forEach((change) => change.pause())")
        assert found_by("findings") == []


@pytest.mark.only_browser("chromium")
@pytest.mark.parametrize("visitor", [SIGNED_OUT, OWNER, OFFICE, FLOOR])
def test_every_page_at_every_width(page, sign_in, share_sheet, found_by, visitor):
    member = account_of(visitor)
    if member is not None:
        sign_in(page.context, member.user)
    workshop = member.workshop if member is not None else WorkshopFactory()
    problems = []
    for address, answer in pages_for(visitor, member, workshop):
        response = page.goto(address)
        assert response.status == answer, f"{address} answered {response.status}"
        assert urlsplit(page.url).path == urlsplit(address).path, f"{address} went to {page.url}"
        for measure in ("idFindings", "sandFindings"):
            problems += [f"{address}: {finding}" for finding in found_by(measure)]
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": HEIGHT})
            problems += [f"{address} at {width}: {finding}" for finding in found_by("findings")]

    if member is not None:
        # Parts in hand is in every role's menu, so one row is lit, as on any page of it.
        page.goto(reverse("suppliers:parts_in_hand"))
        for width in PHONES:
            page.set_viewport_size({"width": width, "height": HEIGHT})
            page.locator('[aria-controls="app-menu"]').click()
            problems += [f"the menu at {width}: {finding}" for finding in found_by("findings")]
            page.keyboard.press("Escape")

    assert not problems, f"{len(problems)} found:\n" + "\n".join(problems)
