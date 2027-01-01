"""Paid bills (docs/rules/paid-bills.md): its rules at the selector, then the page's wiring. Who
may open it is in tests/test_permissions.py; the period's own days in
apps/core/tests/test_periods.py."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import EDIT_WINDOW_HOURS_MOST
from apps.billing.selectors import (
    BILLS_PAGE_SIZE,
    OFFICE_PAID_BILLS_DAYS,
    discount_audit_for,
    paid_bills_for,
)
from apps.billing.tests.factories import BillFactory, PaymentFactory
from apps.core.money import PaymentMethod
from apps.core.periods import Period, chosen_period
from apps.core.tests.page_reader import FormReader
from apps.jobs.models import JobCardStatus
from apps.jobs.services import end_as_no_charge
from apps.jobs.tests.factories import JobCardFactory
from apps.vehicles.tests.factories import CarFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

#: A Wednesday. India time, as every money date is.
TODAY = date(2026, 11, 18)
LIST = "/paid-bills/"


def at(day, hour=10, minute=0):
    """A moment on that day, India time."""
    return datetime(
        day.year, day.month, day.day, hour, minute, tzinfo=timezone.get_current_timezone()
    )


def bill_of(place, **more):
    """A settled bill of this place's branch, paid and settled today unless told."""
    more.setdefault("date", TODAY)
    more.setdefault("settled_at", at(more["date"]))
    return BillFactory(workshop=place.workshop, branch=place.branch, **more)


def period(name, **days):
    return chosen_period(
        name, TODAY, offered=tuple(Period.values), first_period=Period.TODAY, **days
    )


def listing_of(place, chosen=None, search="", page=1):
    return paid_bills_for(
        place.workshop, place.branch, place.by, chosen=chosen, search=search, page=page, today=TODAY
    )


def listed(place, chosen=None, search="", page=1):
    return [row.bill for row in listing_of(place, chosen, search, page).rows]


# Office's 7 days (PAID-4).


def test_paid_4_office_sees_the_bills_settled_in_the_last_7_days(office):
    seventh_day = bill_of(office, settled_at=at(TODAY - timedelta(days=7)))
    eighth_day = bill_of(office, settled_at=at(TODAY - timedelta(days=8)))

    assert listed(office) == [seventh_day]
    assert eighth_day not in listed(office)


def test_paid_4_the_7_days_are_counted_in_india_time(office):
    # 00:30 in India is still the evening before in UTC.
    first_minutes = bill_of(office, settled_at=at(TODAY - timedelta(days=7), hour=0, minute=30))
    the_night_before = bill_of(office, settled_at=at(TODAY - timedelta(days=8), hour=23, minute=30))

    assert first_minutes in listed(office)
    assert the_night_before not in listed(office)


def test_paid_4_office_sees_at_least_the_longest_edit_window(db):
    # A workshop may choose up to EDIT_WINDOW_HOURS_MOST; Office must still find every bill it
    # may change, settled at any moment of the first day of the list (CHANGE-9).
    assert timedelta(days=OFFICE_PAID_BILLS_DAYS) >= timedelta(hours=EDIT_WINDOW_HOURS_MOST)


def test_paid_4_a_bill_dated_far_back_but_settled_today_is_on_offices_list(office):
    # An owner may date money any day (CHANGE-16), and Office may still change the bill
    # today (CHANGE-10), so it must find it.
    back_dated = bill_of(office, date=TODAY - timedelta(days=40), settled_at=at(TODAY))

    assert listed(office) == [back_dated]


def test_paid_4_office_is_kept_to_its_7_days_whatever_period_is_asked(office):
    old = bill_of(
        office, date=TODAY - timedelta(days=30), settled_at=at(TODAY - timedelta(days=30))
    )

    listing = listing_of(office, chosen=period(Period.ALL_TIME))

    assert old not in [row.bill for row in listing.rows]
    assert (listing.chosen, listing.count) == (None, 0)


def test_paid_4_office_gets_no_figures(office):
    bill_of(office)

    assert listing_of(office).figures is None


# The owners' period (PAID-5).


def test_paid_5_owners_open_on_today(owner):
    today = bill_of(owner)
    yesterday = bill_of(owner, date=TODAY - timedelta(days=1))

    listing = listing_of(owner)

    assert listing.chosen.period == Period.TODAY
    assert [row.bill for row in listing.rows] == [today]
    assert yesterday not in listed(owner)


def test_paid_5_the_period_reads_the_date_paid_never_the_moment_settled(owner):
    # Paid on Saturday, typed on Monday: Saturday's, as its bill is dated (SETTLE-22).
    saturday = TODAY - timedelta(days=4)
    typed_today = bill_of(owner, date=saturday, settled_at=at(TODAY))

    assert listed(owner, period(Period.TODAY)) == []
    assert listed(owner, period(Period.CUSTOM, first=saturday, last=saturday)) == [typed_today]


def test_paid_5_owners_see_every_bill_in_all_time(owner):
    long_ago = TODAY - timedelta(days=400)
    old = bill_of(owner, date=long_ago, settled_at=at(long_ago))

    assert listed(owner, period(Period.ALL_TIME)) == [old]


# The order and the pages (PAID-6).


def test_paid_6_newest_first_by_the_date_paid_then_the_moment_settled(owner):
    yesterday = bill_of(owner, date=TODAY - timedelta(days=1), settled_at=at(TODAY, hour=12))
    today_first = bill_of(owner, settled_at=at(TODAY, hour=9))
    today_later = bill_of(owner, settled_at=at(TODAY, hour=11))

    assert listed(owner, period(Period.THIS_WEEK)) == [today_later, today_first, yesterday]


def test_paid_6_45_to_a_page(owner):
    for _ in range(BILLS_PAGE_SIZE + 1):
        bill_of(owner)

    first, second = listing_of(owner), listing_of(owner, page=2)

    assert (BILLS_PAGE_SIZE, len(first.rows), first.pages) == (45, 45, 2)
    assert len(second.rows) == 1


@pytest.mark.parametrize(("asked", "shown"), [("two", 1), ("0", 1), ("9", 2), (None, 1)])
def test_paid_6_a_page_not_a_number_is_the_first_and_one_past_the_end_the_last(owner, asked, shown):
    for _ in range(BILLS_PAGE_SIZE + 1):
        bill_of(owner)

    assert listing_of(owner, page=asked).page == shown


# The count and the owners' figures (PAID-7, PAID-8).


def test_paid_7_the_count_is_the_periods_whatever_the_search(owner):
    bill_of(owner, brand="Audi")
    bill_of(owner, brand="BMW")
    bill_of(owner, date=TODAY - timedelta(days=1))

    listing = listing_of(owner, search="audi")

    assert (listing.count, listing.found) == (2, 1)


def test_paid_8_the_figures_add_up_the_periods_bills_whatever_the_search(owner):
    bill_of(owner, job_card__labour=Decimal("43000"), discount=Decimal("3000"), brand="Audi")
    bill_of(owner, job_card__labour=Decimal("8750.50"), discount=Decimal("250.50"))
    bill_of(owner, date=TODAY - timedelta(days=1), job_card__labour=Decimal("99999"))

    figures = listing_of(owner, search="audi").figures

    assert (figures.total, figures.discount, figures.net) == (
        Decimal("51750.50"),
        Decimal("3250.50"),
        Decimal("48500.00"),
    )


def test_nocharge_14_a_no_charge_card_is_never_a_paid_bill_or_in_the_figures(owner):
    """No charge is never a debt and never a discount: it keeps no amount, so it is on no list
    of bills (NOCHARGE-14)."""
    bill = bill_of(owner, job_card__labour=Decimal("43000"), discount=Decimal("5000"))
    free = JobCardFactory(workshop=owner.workshop, branch=owner.branch, labour=Decimal("0"))
    end_as_no_charge(owner.workshop, owner.branch, free.pk, owner.by, "Free check")

    listing = listing_of(owner, period(Period.ALL_TIME))
    audit = discount_audit_for(owner.workshop, owner.branch, today=TODAY)

    assert [row.bill for row in listing.rows] == [bill]
    assert (listing.figures.total, listing.figures.discount) == (
        Decimal("43000"),
        Decimal("5000"),
    )
    assert [row.bill for row in audit.rows] == [bill]


def test_paid_8_the_figures_equal_the_rows_of_every_page(owner):
    """The invariant: two ways of adding the same bills agree, across both pages."""
    for number in range(BILLS_PAGE_SIZE + 5):
        bill_of(
            owner,
            job_card__labour=Decimal("1000") + number,
            discount=Decimal(number % 7) + Decimal("0.25"),
        )
    rows = listing_of(owner).rows + listing_of(owner, page=2).rows

    figures = listing_of(owner).figures

    assert len(rows) == BILLS_PAGE_SIZE + 5
    assert figures.total == sum(row.bill.total for row in rows)
    assert figures.net == sum(row.bill.net for row in rows)
    assert figures.discount == sum(row.bill.discount for row in rows)


def test_paid_8_an_empty_period_has_figures_of_0(owner):
    figures = listing_of(owner).figures

    assert (figures.total, figures.discount, figures.net) == (0, 0, 0)


# The search (PAID-9).


def card_with(place, **more):
    return JobCardFactory(workshop=place.workshop, branch=place.branch, **more)


@pytest.mark.parametrize(
    "typed",
    [
        "INV-26-27-0045",
        "27-0045",
        "JC-0027",
        "kl 07 ab-1234",
        "kl07ab",
        "arun",
        "MERCEDES",
        "gle",
        "w205",
        "WDD2050",
    ],
)
def test_paid_9_the_search_finds_a_bill_by_each_of_its_words(owner, typed):
    car = CarFactory(workshop=owner.workshop, chassis_code="W205", vin="WDD2050421R123456")
    card = card_with(owner, car=car, plate="KL07AB1234", number="JC-0027")
    found = bill_of(
        owner,
        job_card=card,
        number="INV-26-27-0045",
        customer_name="Arun Kumar",
        brand="Mercedes-Benz",
        car_model="GLE 450",
    )
    # Another bill, every word of its own: none of the words above is in it.
    other_car = CarFactory(workshop=owner.workshop, plate="KL00ZZ0001", chassis_code="F30")
    bill_of(
        owner,
        job_card=card_with(owner, car=other_car, plate="KL00ZZ0001", number="JC-0001"),
        number="INV-26-27-0001",
        customer_name="Meera Nair",
        brand="BMW",
        car_model="320d",
    )

    assert listed(owner, search=typed) == [found]


def test_paid_9_every_typed_word_must_be_found(owner):
    audi = bill_of(owner, brand="Audi", customer_name="Meera Nair")
    bill_of(owner, brand="Audi", customer_name="Joseph Thomas")

    assert listed(owner, search="nair audi") == [audi]
    assert listed(owner, search="audi bmw") == []


def test_paid_9_the_search_looks_inside_the_period(owner):
    bill_of(owner, date=TODAY - timedelta(days=1), brand="Audi")

    assert listed(owner, period(Period.TODAY), search="audi") == []
    assert len(listed(owner, period(Period.THIS_WEEK), search="audi")) == 1


def test_paid_9_with_no_settled_bill_at_all_there_is_nothing_to_search(owner, office):
    assert listing_of(owner).any_bill is False
    bill_of(owner, date=TODAY - timedelta(days=30))

    assert listing_of(owner).any_bill is True
    # Office's 7 days are its "at all".
    old = bill_of(office, settled_at=at(TODAY - timedelta(days=30)))
    assert old and listing_of(office).any_bill is False


def test_period_16_nothing_found_offers_all_time_to_owners(owner, office):
    bill_of(owner)
    bill_of(office)

    assert listing_of(owner, search="nothing").offers_all_time is True
    assert listing_of(owner, period(Period.ALL_TIME), search="nothing").offers_all_time is False
    assert listing_of(office, search="nothing").offers_all_time is False


# A row (PAID-10) and other branches (PAID-23).


def test_paid_10_each_row_has_its_total_net_and_payments_in_the_boxs_order(owner):
    bill = bill_of(owner, job_card__labour=Decimal("43000"), discount=Decimal("3000"))
    PaymentFactory(workshop=owner.workshop, bill=bill, method=PaymentMethod.UPI, amount="20000")
    PaymentFactory(workshop=owner.workshop, bill=bill, method=PaymentMethod.CASH, amount="20000")

    (row,) = listing_of(owner).rows

    assert (row.bill.total, row.bill.net) == (Decimal("43000.00"), Decimal("40000.00"))
    assert [payment.method for payment in row.payments] == ["cash", "upi"]


def test_paid_23_a_bill_of_another_branch_or_workshop_is_never_listed_counted_or_added(owner):
    there = BranchFactory(workshop=owner.workshop)
    BillFactory(workshop=owner.workshop, branch=there, date=TODAY, job_card__labour=Decimal("500"))
    BillFactory(date=TODAY, job_card__labour=Decimal("700"))

    listing = listing_of(owner, period(Period.ALL_TIME))

    assert (listing.rows, listing.count, listing.figures.total, listing.any_bill) == (
        [],
        0,
        0,
        False,
    )


# The page's wiring.


@pytest.fixture
def signed_in(client):
    def sign_in(place):
        client.force_login(place.by)
        return client

    return sign_in


def test_paid_10_11_each_row_opens_its_bill_carrying_the_lists_keys(signed_in, owner):
    card = owner.card(plate="KL10AA1000", car__plate="KL10AA1000")
    bill = owner.settle(card, cash="20000", upi="20000")

    html = signed_in(owner).get(LIST, {"period": "this_month", "search": "kl10", "page": "1"}).text

    bill_address = reverse("billing:bill", kwargs={"key": card.pk})
    assert f'href="{bill_address}?back=paid_bills&amp;period=this_month&amp;search=kl10"' in html
    for shown in (bill.number, "KL10AA1000", "Total <span", "&#8377; 43,000", "&#8377; 40,000"):
        assert shown in html
    assert "Cash, UPI" in html


def test_paid_4_office_reads_its_7_days_with_no_period_and_no_figures(signed_in, office, owner):
    office.settle(office.card())
    owner.settle(owner.card())

    office_page = signed_in(office).get(LIST).text
    owner_page = signed_in(owner).get(LIST).text

    assert "Settled in the last 7 days" in office_page
    assert 'class="period"' not in office_page and "bills-figures" not in office_page
    assert "Settled in the last" not in owner_page
    assert 'class="period"' in owner_page and "bills-figures" in owner_page


def test_paid_8_owners_read_the_periods_figures(signed_in, owner):
    owner.settle(owner.card(labour="43000"), cash="40000")

    html = signed_in(owner).get(LIST).text

    for figure in ("&#8377; 43,000", "&#8377; 3,000", "&#8377; 40,000"):
        assert f'<dd class="num">{figure}</dd>' in html


def test_paid_12_an_empty_list_says_so(signed_in, office, owner):
    assert "No bills settled in the last 7 days" in signed_in(office).get(LIST).text
    owner_page = signed_in(owner).get(LIST).text
    assert "No paid bills yet" in owner_page
    # With no settled bill at all, there is no search and no period (PAID-9).
    assert "search__input" not in owner_page and 'class="period"' not in owner_page


def test_paid_12_a_period_with_no_bill_says_so_in_its_words(signed_in, owner):
    long_ago = timezone.localdate() - timedelta(days=40)
    owner.settle(owner.card(admitted_date=long_ago), paid_on=long_ago)

    html = signed_in(owner).get(LIST).text

    assert "No bills paid today" in html
    assert "search__input" in html and 'class="period"' in html


def test_paid_12_nothing_found_offers_all_time_and_clear_the_search(signed_in, owner, office):
    owner.settle(owner.card())
    office.settle(office.card())

    owner_page = signed_in(owner).get(LIST, {"search": "nothing", "period": "this_week"}).text
    office_page = signed_in(office).get(LIST, {"search": "nothing"}).text

    assert "No paid bill matches" in owner_page
    assert "Only the bills paid this week were searched." in owner_page
    assert f'href="{LIST}?period=all_time&amp;search=nothing">Search all time' in owner_page
    assert f'href="{LIST}?period=this_week">Clear the search' in owner_page
    assert "Search all time" not in office_page
    assert f'href="{LIST}">Clear the search' in office_page


def test_paid_9_the_search_as_it_is_typed_gets_only_the_list_and_a_tidy_address(signed_in, owner):
    owner.settle(owner.card(plate="KL07AB1234", car__plate="KL07AB1234"))

    response = signed_in(owner).get(
        LIST, {"search": "kl07", "period": "this_week"}, headers={"HX-Request": "true"}
    )

    assert response["HX-Replace-Url"] == f"{LIST}?period=this_week&search=kl07"
    html = response.text
    assert "<h1" not in html and "bills-figures" not in html
    assert '<p id="bills-found" hx-swap-oob="innerHTML">1 bill found</p>' in html
    # The period's rows come again, each keeping the new search (PERIOD-14).
    assert '<div id="bills-period-menu" hx-swap-oob="innerHTML">' in html
    assert f'href="{LIST}?period=this_month&amp;search=kl07"' in html


def test_paid_9_htmx_asking_for_a_page_again_after_back_gets_the_whole_page(signed_in, owner):
    headers = {"HX-Request": "true", "HX-History-Restore-Request": "true"}

    html = signed_in(owner).get(LIST, headers=headers).text

    assert "<h1" in html


def test_period_12_13_every_period_is_a_link_and_custom_range_a_form_keeping_the_search(
    signed_in, owner
):
    owner.settle(owner.card())

    html = signed_in(owner).get(LIST, {"search": "kl", "period": "last_week"}).text

    assert f'<a class="period__row" href="{LIST}?search=kl">' in html
    assert (
        f'<a class="period__row" href="{LIST}?period=last_week&amp;search=kl" aria-current="true">'
        in html
    )
    assert f'<form class="period__form" action="{LIST}" method="get">' in html
    assert '<input type="hidden" name="search" value="kl">' in html
    # The search keeps the period, with no script too.
    assert '<input type="hidden" name="period" value="last_week">' in html


def test_period_12_the_search_asks_with_its_forms_period_keys(signed_in, owner):
    owner.settle(owner.card())

    html = signed_in(owner).get(LIST).text

    assert 'hx-include="closest form"' in html


def test_period_9_a_period_the_page_cannot_read_shows_today(signed_in, owner):
    owner.settle(owner.card())

    html = signed_in(owner).get(LIST, {"period": "custom", "from": "nonsense"}).text

    assert '<span class="sr-only">Period: </span>Today' in html


# The bill page's back control (PAID-11).


def test_paid_11_a_bills_back_control_returns_to_paid_bills_as_it_was_left(signed_in, owner):
    card = owner.card()
    owner.settle(card)
    keys = {"back": "paid_bills", "period": "this_month", "search": "kl", "page": "2"}

    html = signed_in(owner).get(reverse("billing:bill", kwargs={"key": card.pk}), keys).text

    back = (
        f'<a class="back" href="{LIST}?period=this_month&amp;search=kl&amp;page=2">Paid bills</a>'
    )
    assert back in html


@pytest.mark.parametrize(
    "keys",
    [
        {"back": "https://example.com/"},
        {"back": "staff_list"},
        {"back": "paid_bills", "period": "next_year"},
        {"back": "paid_bills", "next": "https://example.com/"},
        {"back": "paid_bills", "page": "two"},
    ],
)
def test_paid_11_only_paid_bills_own_keys_are_ever_carried(signed_in, owner, keys):
    card = owner.card()
    owner.settle(card)

    html = signed_in(owner).get(reverse("billing:bill", kwargs={"key": card.pk}), keys).text

    assert f'<a class="back" href="{LIST}">Paid bills</a>' in html
    assert "example.com" not in html


def test_paid_11_change_payments_keeps_the_lists_keys(signed_in, office):
    card = office.card()
    office.settle(card)
    keys = {"back": "paid_bills", "search": "kl"}
    client = signed_in(office)

    html = client.get(reverse("billing:bill", kwargs={"key": card.pk}), keys).text

    assert "?back=paid_bills&amp;search=kl" in html.split('id="change-form"')[1].split(">")[0]


def test_paid_11_change_payments_comes_back_to_the_bill_still_going_back_to_the_list(
    signed_in, office
):
    card = office.card()
    office.settle(card, cash="40000")
    client = signed_in(office)
    bill_address = reverse("billing:bill", kwargs={"key": card.pk})
    html = client.get(bill_address, {"back": "paid_bills", "search": "kl"}).text
    action = unescape(re.search(r'id="change-form" method="post" action="([^"]+)"', html)[1])
    reader = FormReader("change-form")
    reader.feed(html)

    # Paid in full, so the change saves with no check first.
    sent = {**reader.sent, **reader.pressed, "reason": "Part was UPI", "upi": "3000"}
    response = client.post(action, sent)

    assert response.status_code == 302
    assert response["Location"] == f"{bill_address}?back=paid_bills&search=kl"


def test_paid_11_a_bill_not_settled_never_goes_back_to_paid_bills(signed_in, office):
    preview = office.card()

    html = (
        signed_in(office)
        .get(reverse("billing:bill", kwargs={"key": preview.pk}), {"back": "paid_bills"})
        .text
    )

    edit = reverse("jobs:edit", kwargs={"key": preview.pk})
    assert f'<a class="back" href="{edit}">{preview.number}</a>' in html


def test_paid_11_a_settled_bills_page_with_no_list_goes_back_to_paid_bills(signed_in, office):
    card = office.card()
    office.settle(card)

    html = signed_in(office).get(reverse("billing:bill", kwargs={"key": card.pk})).text

    assert f'<a class="back" href="{LIST}">Paid bills</a>' in html


def test_paid_9_the_clear_button_comes_right_after_the_box_so_it_hides_while_it_is_empty(
    signed_in, owner
):
    """components.css hides the clear button only right after an empty box, so the period's
    hidden keys must never stand between them (found on the local data, 2026-12-12)."""
    owner.settle(owner.card())

    html = signed_in(owner).get(LIST, {"period": "this_week"}).text

    box_and_after = html.split('class="search__input"')[1].split(">", 1)[1].lstrip()
    assert box_and_after.startswith('<a class="search__clear"')


# A cancelled bill keeps its row and counts in nothing (PAID-25, SETTLE-58, SETTLE-65).


def cancelled_bill_of(place, paid="40000", discount="3000", **more):
    """A bill of this place's branch, settled today and then cancelled, paid in cash. Its job
    card is back on the Completed list."""
    more.setdefault("job_card__status", JobCardStatus.COMPLETED)
    bill = bill_of(
        place,
        total=Decimal(paid) + Decimal(discount),
        discount=Decimal(discount),
        cancelled_at=at(TODAY, hour=11),
        cancelled_by=place.by,
        cancel_reason="Settled the wrong car",
        **more,
    )
    PaymentFactory(workshop=place.workshop, bill=bill, amount=Decimal(paid))
    return bill


def test_paid_25_a_cancelled_bill_keeps_its_row_but_counts_in_nothing(owner):
    kept = bill_of(owner, job_card__labour=Decimal("43000"), discount=Decimal("3000"))
    PaymentFactory(workshop=owner.workshop, bill=kept, amount=Decimal("40000"))
    gone = cancelled_bill_of(owner, paid="30000", discount="13000")

    listing = listing_of(owner)

    assert {row.bill for row in listing.rows} == {kept, gone}
    assert listing.count == 1
    assert (listing.figures.total, listing.figures.discount, listing.figures.net) == (
        Decimal("43000"),
        Decimal("3000"),
        Decimal("40000"),
    )


def test_paid_25_a_cancelled_rows_total_is_its_own_not_its_cards(owner):
    cancelled_bill_of(owner, paid="30000", discount="13000", job_card__labour=Decimal("99999"))

    (row,) = listing_of(owner).rows

    assert (row.bill.total, row.bill.net) == (Decimal("43000.00"), Decimal("30000.00"))


def test_paid_25_the_search_finds_a_cancelled_bill_by_its_number(owner):
    gone = cancelled_bill_of(owner, number="INV-26-27-0045")
    bill_of(owner, number="INV-26-27-0046")

    assert listed(owner, search="0045") == [gone]


def test_paid_25_a_list_of_only_cancelled_bills_still_shows_them(office):
    gone = cancelled_bill_of(office)

    listing = listing_of(office)

    assert listing.any_bill
    assert [row.bill for row in listing.rows] == [gone]
    assert listing.count == 0


def test_paid_25_a_cancelled_row_says_cancelled_and_opens_its_line(signed_in, owner):
    card = owner.card(labour="43000")
    first = owner.settle(card, cash="40000")
    owner.cancel(card, reason="Settled the wrong car")

    html = signed_in(owner).get(LIST).text

    assert "bill-card--cancelled" in html
    assert '<span class="badge badge--danger">Cancelled</span>' in html
    assert f"#cancelled-{first.number}" in html
    # Out of the figures: nothing counts (PAID-8).
    assert html.count('<dd class="num">&#8377; 0</dd>') == 3


def test_paid_25_a_cancelled_bill_is_shown_and_found_by_the_plate_it_printed(owner):
    # After its cancel the job card moved to another car, with another plate (KNOWN-14).
    gone = cancelled_bill_of(owner, plate="KL01AA1111", job_card__plate="KL02BB2222")

    assert listed(owner, search="KL01 AA 1111") == [gone]
    assert listed(owner, search="KL02BB2222") == []


def test_paid_11_a_change_that_changes_nothing_still_goes_back_to_the_list(signed_in, office):
    card = office.card()
    office.settle(card, cash="40000")
    client = signed_in(office)
    bill_address = reverse("billing:bill", kwargs={"key": card.pk})
    html = client.get(bill_address, {"back": "paid_bills", "search": "kl"}).text
    action = unescape(re.search(r'id="change-form" method="post" action="([^"]+)"', html)[1])
    reader = FormReader("change-form")
    reader.feed(html)

    response = client.post(action, {**reader.sent, **reader.pressed})

    assert response.status_code == 302
    assert response["Location"] == f"{bill_address}?back=paid_bills&search=kl"
