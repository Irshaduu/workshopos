"""The discount audit (docs/rules/paid-bills.md, PAID-13 to PAID-21): its rules at the selector,
then the page's wiring. Who may open it is in tests/test_permissions.py (PAID-16)."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.billing.models import LARGE_DISCOUNT_LINE, BillingSettings
from apps.billing.selectors import (
    BILLS_PAGE_SIZE,
    DISCOUNT_AUDIT_PERIODS,
    billing_settings,
    discount_audit_for,
    discount_share,
    is_large_discount,
)
from apps.billing.tests.factories import BillFactory, BillingSettingsFactory
from apps.core.periods import Period, chosen_period
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

#: A Wednesday. India time, as every money date is.
TODAY = date(2026, 11, 18)
AUDIT = "/discount-audit/"


def at(day, hour=10):
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.get_current_timezone())


def bill_of(place, discount, total="43000", **more):
    """A bill of this place's branch worth `total`, settled today with this discount."""
    more.setdefault("date", TODAY)
    more.setdefault("settled_at", at(more["date"]))
    return BillFactory(
        workshop=place.workshop,
        branch=place.branch,
        job_card__labour=Decimal(total),
        discount=Decimal(discount),
        **more,
    )


def period(name, **days):
    return chosen_period(
        name, TODAY, offered=DISCOUNT_AUDIT_PERIODS, first_period=Period.THIS_YEAR, **days
    )


def audit_of(place, chosen=None, page=1):
    return discount_audit_for(place.workshop, place.branch, chosen=chosen, page=page, today=TODAY)


def listed(place, chosen=None, page=1):
    return [row.bill for row in audit_of(place, chosen, page).rows]


# A large discount (PAID-13, PAID-14).


def test_paid_13_14_only_the_bills_with_a_discount_above_the_line(owner):
    above = bill_of(owner, "3500.01")
    bill_of(owner, "3500")
    bill_of(owner, "3000")
    bill_of(owner, "0")

    assert listed(owner) == [above]


def test_paid_14_is_large_discount_and_the_audit_agree_at_the_line(owner):
    assert is_large_discount(owner.workshop, Decimal("3500")) is False
    assert is_large_discount(owner.workshop, Decimal("3500.01")) is True
    bill_of(owner, "3500")
    above = bill_of(owner, "3500.01")

    assert listed(owner) == [above]


def test_paid_14_a_big_share_of_a_small_bill_under_the_line_is_not_listed(owner):
    # 3,000 off 5,000 is 60%, and still under the line: v1's owner chose money, not a share.
    bill_of(owner, "3000", total="5000")

    assert listed(owner) == []


# The workshop's own line (PAID-15).


def test_paid_15_a_workshop_that_never_chose_has_3500_and_reading_writes_nothing(owner):
    settings = billing_settings(owner.workshop)

    assert settings.large_discount_line == LARGE_DISCOUNT_LINE == Decimal("3500")
    assert settings._state.adding
    assert not BillingSettings.objects.for_workshop(owner.workshop).exists()


def test_paid_15_a_workshop_lists_by_its_own_line(owner):
    BillingSettingsFactory(workshop=owner.workshop, large_discount_line=Decimal("1000"))
    over_its_line = bill_of(owner, "1500")

    assert listed(owner) == [over_its_line]
    assert is_large_discount(owner.workshop, Decimal("1500")) is True


def test_paid_15_a_changed_line_changes_what_is_listed_never_a_bill(owner):
    settings = BillingSettingsFactory(workshop=owner.workshop, large_discount_line=Decimal("5000"))
    bill = bill_of(owner, "4000")
    assert listed(owner) == []

    settings.large_discount_line = Decimal("3500")
    settings.save()

    assert listed(owner) == [bill]
    bill.refresh_from_db()
    assert bill.discount == Decimal("4000")


def test_paid_15_another_workshops_line_is_its_own(owner):
    BillingSettingsFactory(large_discount_line=Decimal("100"))

    assert billing_settings(owner.workshop).large_discount_line == Decimal("3500")


# The period and the order (PAID-17, PAID-18).


def test_paid_17_this_year_first_on_the_date_paid(owner):
    this_year = bill_of(owner, "5000", date=date(2026, 1, 1))
    last_year = bill_of(owner, "5000", date=date(2025, 12, 31), settled_at=at(date(2026, 1, 2)))

    audit = audit_of(owner)

    assert audit.chosen.period == Period.THIS_YEAR
    assert [row.bill for row in audit.rows] == [this_year]
    assert listed(owner, period(Period.LAST_YEAR)) == [last_year]


def test_paid_17_a_custom_range(owner):
    in_range = bill_of(owner, "5000", date=date(2026, 11, 2))
    bill_of(owner, "5000", date=date(2026, 10, 31))

    chosen = period(Period.CUSTOM, first=date(2026, 11, 1), last=date(2026, 11, 30))

    assert listed(owner, chosen) == [in_range]


def test_paid_18_newest_first_by_the_date_paid_then_the_moment_settled(owner):
    older = bill_of(owner, "5000", date=TODAY - timedelta(days=3), settled_at=at(TODAY, hour=15))
    first = bill_of(owner, "5000", settled_at=at(TODAY, hour=9))
    later = bill_of(owner, "5000", settled_at=at(TODAY, hour=11))

    assert listed(owner) == [later, first, older]


def test_paid_18_45_to_a_page(owner):
    for _ in range(BILLS_PAGE_SIZE + 1):
        bill_of(owner, "5000")

    assert (len(listed(owner)), len(listed(owner, page=2))) == (45, 1)


def test_paid_19_the_count_is_the_periods_large_discounts(owner):
    bill_of(owner, "5000")
    bill_of(owner, "5000")
    bill_of(owner, "100")
    bill_of(owner, "5000", date=date(2025, 6, 1))

    assert audit_of(owner).count == 2


# A row (PAID-20) and other branches (PAID-23).


@pytest.mark.parametrize(
    ("discount", "total", "share"),
    [
        ("6500", "118500", 5),  # 5.485%
        ("4250.50", "64250.50", 7),  # 6.616%
        ("4000", "6000", 67),  # 66.67%
        ("5200", "52000", 10),
        ("150", "1000", 15),  # 15.0%
        ("125", "1000", 13),  # 12.5% rounds half up
        ("4", "1000", None),  # 0.4% reads under 1%
        ("5", "1000", 1),  # 0.5% rounds half up to 1%
    ],
)
def test_paid_20_the_share_of_the_total_in_whole_percent_rounded_half_up(discount, total, share):
    assert discount_share(Decimal(discount), Decimal(total)) == share


def test_paid_20_each_row_has_its_total_net_share_and_who_settled_it(owner):
    by = UserFactory(first_name="Priya", last_name="")
    bill_of(owner, "4000", total="6000", settled_by=by)

    (row,) = audit_of(owner).rows

    assert (row.bill.total, row.bill.net) == (Decimal("6000.00"), Decimal("2000.00"))
    assert row.share == 67
    assert row.bill.settled_by.shown_name() == "Priya"


def test_paid_23_a_bill_of_another_branch_or_workshop_is_never_listed_or_counted(owner):
    there = BranchFactory(workshop=owner.workshop)
    BillFactory(workshop=owner.workshop, branch=there, date=TODAY, discount=Decimal("9000"))
    BillFactory(date=TODAY, discount=Decimal("9000"))

    audit = audit_of(owner)

    assert (audit.rows, audit.count) == ([], 0)


# The page's wiring.


@pytest.fixture
def signed_in(client):
    def sign_in(place):
        client.force_login(place.by)
        return client

    return sign_in


def test_paid_19_20_the_page_reads_its_line_count_shares_and_who_settled(signed_in, owner):
    by = UserFactory(first_name="Priya", last_name="")
    BillFactory(
        workshop=owner.workshop,
        branch=owner.branch,
        job_card__labour=Decimal("6000"),
        discount=Decimal("4000"),
        settled_by=by,
    )
    BillFactory(
        workshop=owner.workshop,
        branch=owner.branch,
        job_card__labour=Decimal("800000"),
        discount=Decimal("3600"),
    )

    html = signed_in(owner).get(AUDIT).text

    assert "Discounts above &#8377; 3,500" in html
    assert 'Discount audit <span class="title-count num">2</span>' in html
    assert '<span class="bill-card__share num">67%</span>' in html
    assert '<span class="bill-card__share num">under 1%</span>' in html
    assert "Settled by Priya" in html


def test_paid_17_its_menu_offers_this_year_last_year_and_custom_range(signed_in, owner):
    html = signed_in(owner).get(AUDIT).text

    rows = [word for word in ("Today", "This week", "This month", "All time") if word in html]
    assert rows == []
    assert f'<a class="period__row" href="{AUDIT}" aria-current="true">' in html
    assert f'<a class="period__row" href="{AUDIT}?period=last_year">' in html
    assert "Custom range" in html


def test_paid_21_an_empty_audit_says_so_with_its_line_and_period(signed_in, owner):
    assert "No discount above &#8377; 3,500 this year" in signed_in(owner).get(AUDIT).text
    html = signed_in(owner).get(AUDIT, {"period": "last_year"}).text
    assert "No discount above &#8377; 3,500 last year" in html


def test_paid_11_20_a_rows_bill_goes_back_to_the_audit_as_it_was_left(signed_in, owner):
    card = owner.card()
    owner.settle(card, cash="30000")
    client = signed_in(owner)

    audit = client.get(AUDIT).text
    bill_address = reverse("billing:bill", kwargs={"key": card.pk})
    assert f'href="{bill_address}?back=discount_audit"' in audit

    bill = client.get(bill_address, {"back": "discount_audit", "period": "last_year"}).text
    assert f'<a class="back" href="{AUDIT}?period=last_year">Discount audit</a>' in bill


def test_paid_16_office_is_never_sent_back_to_the_audit(signed_in, office):
    card = office.card()
    office.settle(card, cash="30000")

    html = (
        signed_in(office)
        .get(reverse("billing:bill", kwargs={"key": card.pk}), {"back": "discount_audit"})
        .text
    )

    assert "/discount-audit/" not in html
    assert '<a class="back" href="/paid-bills/">Paid bills</a>' in html


def test_paid_24_the_audit_reads_no_payments_it_never_shows(owner, django_assert_num_queries):
    bill_of(owner, "5000")

    # The line, the count, the paginator's count and the rows: never the payments.
    with django_assert_num_queries(4):
        audit = audit_of(owner)

    assert audit.rows[0].payments == []


def test_paid_26_the_audit_never_lists_a_cancelled_bill(owner):
    kept = bill_of(owner, discount="5000")
    bill_of(
        owner,
        discount="9000",
        cancelled_at=at(TODAY, 11),
        cancelled_by=owner.by,
        cancel_reason="Settled the wrong car",
    )

    assert listed(owner) == [kept]
    assert audit_of(owner).count == 1


def test_paid_26_a_large_discount_cancelled_leaves_the_audit_and_its_new_bill_is_judged(owner):
    card = owner.card(labour="43000")
    owner.settle(card, cash="30000")
    owner.cancel(card)
    card.refresh_from_db()

    again = owner.settle(card, cash="42000")

    assert discount_audit_for(owner.workshop, owner.branch).rows == []
    assert again.discount == Decimal("1000.00")
