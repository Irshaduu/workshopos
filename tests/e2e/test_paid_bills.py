"""Paid bills in a real browser (docs/rules/paid-bills.md, docs/rules/period.md): the period
menu, a <details> that works with no script (PERIOD-12), its Custom range (PERIOD-8), the search
as it is typed inside the period (PERIOD-15), a period chosen keeping the search (PERIOD-14), and
Search all time (PERIOD-16). The rules themselves are tested at their selectors."""

import re
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.billing.tests.factories import BillFactory
from apps.core.periods import range_words


def a_bill(workshop, plate, paid_on):
    """A settled bill of the workshop's first branch, for a car with this plate."""
    return BillFactory(
        workshop=workshop,
        date=paid_on,
        job_card__car__plate=plate,
        job_card__labour=Decimal("43000"),
        discount=Decimal("3000"),
    )


def address_ends(query):
    """The page's address, with exactly this query after it."""
    return re.compile(rf"^https?://[^/]+/paid-bills/{re.escape(query)}$")


def test_period_14_15_the_search_keeps_the_period_and_a_period_keeps_the_search(
    page, sign_in, owner, workshop
):
    today = timezone.localdate()
    a_bill(workshop, "KL07AB1234", today)
    a_bill(workshop, "KL07CD5678", today - timedelta(days=40))
    sign_in(page.context, owner)
    page.goto(reverse("billing:paid_bills"))
    cards = page.locator(".bill-card")
    box = page.get_by_role("searchbox", name="Search the paid bills")
    expect(cards).to_have_count(1)

    # Today's bill is found as the search is typed, inside Today.
    box.press_sequentially("kl07")
    expect(page).to_have_url(address_ends("?search=kl07"))
    expect(cards).to_have_count(1)

    # All time keeps the search, and finds the older bill too.
    page.locator(".period__button").click()
    page.get_by_role("link", name="All time").click()
    expect(page).to_have_url(address_ends("?period=all_time&search=kl07"))
    expect(cards).to_have_count(2)
    expect(box).to_have_value("kl07")

    # The search as it is typed keeps All time. Typed key by key, as a person types, once the
    # page has loaded: Safari's engine sent no search after a fill() the moment the page came,
    # before htmx was ready (Playwright 1.65.2), which no person is quick enough to do.
    page.wait_for_load_state("load")
    box.press("End")
    box.press_sequentially("cd")
    expect(page).to_have_url(address_ends("?period=all_time&search=kl07cd"))
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("KL07CD5678")
    expect(page.locator("#bills-found")).to_have_text("1 bill found")


def test_period_8_custom_range_shows_the_bills_of_its_two_dates(page, sign_in, owner, workshop):
    today = timezone.localdate()
    a_bill(workshop, "KL07AB1234", today)
    a_bill(workshop, "KL07CD5678", today - timedelta(days=40))
    first, last = today - timedelta(days=45), today - timedelta(days=35)
    sign_in(page.context, owner)
    page.goto(reverse("billing:paid_bills"))

    page.locator(".period__button").click()
    page.locator(".period__custom > summary").click()
    page.get_by_label("From").fill(first.isoformat())
    page.get_by_label("To").fill(last.isoformat())
    page.get_by_role("button", name="Apply").click()

    expect(page).to_have_url(
        address_ends(f"?period=custom&from={first.isoformat()}&to={last.isoformat()}")
    )
    cards = page.locator(".bill-card")
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("KL07CD5678")
    # Its button names the range, as short as it stays clear (PERIOD-10).
    expect(page.locator(".period__button")).to_contain_text(range_words(first, last))


def test_period_16_a_search_that_finds_nothing_offers_all_time(page, sign_in, owner, workshop):
    a_bill(workshop, "KL07CD5678", timezone.localdate() - timedelta(days=40))
    a_bill(workshop, "KL07AB1234", timezone.localdate())
    sign_in(page.context, owner)
    page.goto(reverse("billing:paid_bills") + "?search=kl07cd")
    expect(page.locator(".empty__title")).to_have_text("No paid bill matches")

    page.get_by_role("link", name="Search all time").click()

    expect(page).to_have_url(address_ends("?period=all_time&search=kl07cd"))
    expect(page.locator(".bill-card")).to_have_count(1)
    expect(page.locator(".bill-card")).to_contain_text("KL07CD5678")
