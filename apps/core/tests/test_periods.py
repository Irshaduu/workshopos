"""The period filter's days, words and address (docs/rules/period.md). A page's wiring, like the
search inside its period and the menu with no script, is tested with its page."""

import datetime
from unittest import mock

import pytest
from django.http import QueryDict
from django.utils import timezone

from apps.core.forms import PeriodForm
from apps.core.periods import Period, chosen_period, days_of, range_words

#: A Saturday: Monday 7 Dec to Sunday 13 Dec is its week.
SATURDAY = datetime.date(2026, 12, 12)
EVERY_PERIOD = tuple(Period.values)
ADDRESS = "/paid-bills/"


def read(address_query="", offered=EVERY_PERIOD, first_period=Period.TODAY, today=SATURDAY):
    """The period a page offering these periods reads from this address."""
    form = PeriodForm(QueryDict(address_query), offered=offered, first_period=first_period)
    return form.chosen(today=today)


def day(month, date, year=2026):
    return datetime.date(year, month, date)


def test_period_1_the_menu_has_every_period_in_four_groups_and_all_time_last():
    menu = read().menu(ADDRESS)

    assert [[row.words for row in group] for group in menu] == [
        ["Today"],
        ["This week", "This month", "This year"],
        ["Last week", "Last month", "Last year"],
        ["Custom range"],
        ["All time"],
    ]


def test_period_2_a_page_offers_its_own_periods_and_opens_on_its_first():
    audit = (Period.THIS_YEAR, Period.LAST_YEAR, Period.CUSTOM)

    chosen = read(offered=audit, first_period=Period.THIS_YEAR)

    assert chosen.period == Period.THIS_YEAR
    # A group left with no period of the page is left out.
    assert [[row.words for row in group] for group in chosen.menu(ADDRESS)] == [
        ["This year"],
        ["Last year"],
        ["Custom range"],
    ]


def test_period_3_the_days_are_indias():
    # 19:00 in London on the 12th is 00:30 on the 13th in India.
    the_13th_in_india = datetime.datetime(2026, 12, 12, 19, 0, tzinfo=datetime.UTC)

    with mock.patch("django.utils.timezone.now", return_value=the_13th_in_india):
        chosen = PeriodForm(QueryDict(""), offered=EVERY_PERIOD, first_period=Period.TODAY).chosen()

    assert timezone.get_current_timezone_name() == "Asia/Kolkata"
    assert (chosen.first, chosen.last) == (day(12, 13), day(12, 13))


def test_period_3_a_period_counts_its_first_and_its_last_day():
    assert days_of(Period.TODAY, SATURDAY) == (SATURDAY, SATURDAY)


@pytest.mark.parametrize(
    ("today", "this_week", "last_week"),
    [
        (day(12, 12), (day(12, 7), day(12, 13)), (day(11, 30), day(12, 6))),
        # A Monday starts its own week, and a Sunday ends it.
        (day(12, 7), (day(12, 7), day(12, 13)), (day(11, 30), day(12, 6))),
        (day(12, 13), (day(12, 7), day(12, 13)), (day(11, 30), day(12, 6))),
        # A week across the new year.
        (day(1, 1, 2027), (day(12, 28), day(1, 3, 2027)), (day(12, 21), day(12, 27))),
    ],
)
def test_period_4_a_week_runs_from_monday_to_sunday(today, this_week, last_week):
    assert days_of(Period.THIS_WEEK, today) == this_week
    assert days_of(Period.LAST_WEEK, today) == last_week


def test_period_5_a_month_and_a_year_follow_the_calendar():
    assert days_of(Period.THIS_MONTH, SATURDAY) == (day(12, 1), day(12, 31))
    assert days_of(Period.LAST_MONTH, SATURDAY) == (day(11, 1), day(11, 30))
    assert days_of(Period.THIS_YEAR, SATURDAY) == (day(1, 1), day(12, 31))
    assert days_of(Period.LAST_YEAR, SATURDAY) == (day(1, 1, 2025), day(12, 31, 2025))


def test_period_5_last_month_and_last_year_from_new_years_day():
    new_year = day(1, 1, 2027)

    assert days_of(Period.LAST_MONTH, new_year) == (day(12, 1), day(12, 31))
    assert days_of(Period.LAST_YEAR, new_year) == (day(1, 1), day(12, 31))


def test_period_5_february_of_a_leap_year_has_29_days():
    assert days_of(Period.LAST_MONTH, day(3, 15, 2028)) == (day(2, 1, 2028), day(2, 29, 2028))
    assert days_of(Period.THIS_MONTH, day(2, 10, 2027)) == (day(2, 1, 2027), day(2, 28, 2027))


def test_period_7_all_time_has_no_first_and_no_last_day():
    chosen = read("period=all_time")

    assert (chosen.period, chosen.first, chosen.last) == (Period.ALL_TIME, None, None)


def test_period_8_custom_range_counts_both_its_dates():
    chosen = read("period=custom&from=2026-12-01&to=2026-12-12")

    assert (chosen.period, chosen.first, chosen.last) == (Period.CUSTOM, day(12, 1), day(12, 12))


def test_period_8_a_from_after_the_to_is_read_the_other_way_round():
    chosen = read("period=custom&from=2026-12-12&to=2026-12-01")

    assert (chosen.first, chosen.last) == (day(12, 1), day(12, 12))


@pytest.mark.parametrize(
    "address_query",
    [
        "period=custom&from=2026-12-01",
        "period=custom&to=2026-12-12",
        "period=custom",
        "period=custom&from=1st&to=2026-12-12",
        "period=custom&from=2026-13-01&to=2026-12-12",
    ],
)
def test_period_8_custom_range_needs_both_its_dates(address_query):
    assert read(address_query).period == Period.TODAY


@pytest.mark.parametrize(
    "address_query",
    ["period=yesterday", "period=", "period=TODAY", "period=this_month&period=nonsense"],
)
def test_period_9_a_period_the_page_cannot_read_shows_its_first(address_query):
    assert read(address_query, first_period=Period.THIS_MONTH).period == Period.THIS_MONTH


def test_period_9_a_period_the_page_does_not_offer_shows_its_first():
    audit = (Period.THIS_YEAR, Period.LAST_YEAR, Period.CUSTOM)

    assert read("period=today", offered=audit, first_period=Period.THIS_YEAR).period == (
        Period.THIS_YEAR
    )


@pytest.mark.parametrize(
    ("first", "last", "words"),
    [
        (day(12, 12), day(12, 12), "12 Dec 2026"),
        (day(12, 1), day(12, 12), "1 to 12 Dec 2026"),
        (day(11, 1), day(12, 12), "1 Nov to 12 Dec 2026"),
        (day(12, 1, 2025), day(1, 12), "1 Dec 2025 to 12 Jan 2026"),
    ],
)
def test_period_10_a_custom_range_reads_as_short_as_it_stays_clear(first, last, words):
    assert range_words(first, last) == words


def test_period_10_the_button_names_the_period():
    assert read("period=last_month").label == "Last month"
    assert read("period=custom&from=2026-12-01&to=2026-12-12").label == "1 to 12 Dec 2026"


def test_period_11_the_menu_marks_the_period_chosen_custom_range_too():
    for chosen_now, query in (
        (Period.LAST_WEEK, "period=last_week"),
        (Period.CUSTOM, "period=custom&from=2026-12-01&to=2026-12-12"),
    ):
        rows = [row for group in read(query).menu(ADDRESS) for row in group]

        assert [row.period for row in rows if row.chosen] == [chosen_now]


def test_period_11_custom_ranges_boxes_hold_its_dates():
    chosen = read("period=custom&from=2026-12-01&to=2026-12-12")

    assert (chosen.from_box, chosen.to_box) == ("2026-12-01", "2026-12-12")
    assert (read().from_box, read().to_box) == ("", "")


def test_period_13_the_first_period_keeps_a_bare_address():
    assert read().keys == {}
    assert read().query == ""
    assert read("period=this_month").query == "?period=this_month"
    assert read("period=this_month").keys == {"period": "this_month"}
    assert read("period=custom&from=2026-12-12&to=2026-12-01").keys == {
        "period": "custom",
        "from": "2026-12-01",
        "to": "2026-12-12",
    }


def test_period_14_choosing_a_period_keeps_the_search_and_goes_back_to_the_first_page():
    menu = read("period=last_week").menu(ADDRESS, keep={"search": "kl07 bmw"})
    address_of = {row.period: row.address for group in menu for row in group}

    assert address_of[Period.TODAY] == "/paid-bills/?search=kl07+bmw"
    assert address_of[Period.THIS_MONTH] == "/paid-bills/?period=this_month&search=kl07+bmw"
    assert "page" not in address_of[Period.ALL_TIME]


def test_period_14_with_no_search_the_first_periods_row_is_the_bare_address():
    menu = read("period=last_week").menu(ADDRESS, keep={"search": ""})

    assert menu[0][0].address == ADDRESS


def test_a_period_in_a_sentence():
    assert str(read("period=this_week").in_a_sentence) == "this week"
    assert read("period=custom&from=2026-12-01&to=2026-12-12").in_a_sentence == (
        "from 1 to 12 Dec 2026"
    )
    assert read("period=custom&from=2026-12-12&to=2026-12-12").in_a_sentence == ("on 12 Dec 2026")


def test_chosen_period_works_out_its_days_from_today():
    chosen = chosen_period(
        Period.THIS_MONTH, SATURDAY, offered=EVERY_PERIOD, first_period=Period.TODAY
    )

    assert (chosen.first, chosen.last) == (day(12, 1), day(12, 31))


def test_period_13_a_custom_ranges_dates_keep_four_digit_years_on_every_server():
    # glibc's strftime writes year 1 as "1", which the form then cannot read (the review,
    # 2026-12-12); isoformat() pads it everywhere.
    chosen = read("period=custom&from=0001-01-01&to=0001-01-31")

    assert chosen.keys == {"period": "custom", "from": "0001-01-01", "to": "0001-01-31"}
    assert (chosen.from_box, chosen.to_box) == ("0001-01-01", "0001-01-31")
    assert read("period=custom&from=0001-01-01&to=0001-01-31").first == datetime.date(1, 1, 1)


def test_period_9_a_stray_date_never_spoils_another_period():
    assert read("period=this_month&from=abc&to=xyz").period == Period.THIS_MONTH
