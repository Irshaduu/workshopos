"""A day a person types, whatever it is for: a car's, a part's, a bill's or a payment's."""

import datetime

from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _

DAY_IN_THE_FUTURE = _("This day is in the future. Check the year.")
DAY_LONG_PAST = _("This day is long past. Check the year.")
#: The first year a typed day may be in. A paper prints 18/12/26, and a date box takes that year as
#: it is typed, as 0026.
FIRST_YEAR = 2000

#: What the chip of a money day sends beside its box: the day its page called Today
#: (components/date_chip.html, CHANGE-20).
PAGE_TODAY = "page_today"


def wrong_day(day, today=None):
    """What is wrong with a typed day, in plain words; None when nothing is. One in the future,
    India time, is refused and never moved to today, and so is one in a year nobody meant: each is
    a mistyped year far more often than a plan."""
    if day > (today or timezone.localdate()):
        return DAY_IN_THE_FUTURE
    if day.year < FIRST_YEAR:
        return DAY_LONG_PAST
    return None


def short_day(day):
    """A day inside a sentence, as short as it stays clear: 19 Dec, and 19 Dec 2025 when it is of
    another year than this one, or a year typed wrong would not show (docs/DESIGN.md)."""
    is_this_year = day.year == timezone.localdate().year
    return date_format(day, "MONTH_DAY_FORMAT" if is_this_year else "DATE_FORMAT")


def page_today(data):
    """The day the page that sent this called Today (CHANGE-20); None when the send does not say,
    or says something that is no day."""
    try:
        return parse_date(data.get(PAGE_TODAY) or "")
    except ValueError:
        return None


def is_an_old_today(day, data):
    """Whether this day is only what an old page called Today: it was made on an earlier day, and
    left open past midnight. Then nobody chose that day (CHANGE-20)."""
    then = page_today(data)
    return isinstance(day, datetime.date) and day == then and then < timezone.localdate()
