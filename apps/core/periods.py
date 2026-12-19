"""The period filter (docs/rules/period.md): the one way a list shows the records of a stretch of
days, for every page that filters by date. A date tool with no business rule, so pages on every
floor use it: Paid bills and the discount audit first, the Cashbook and the shop pages later.

A page reads its period from its address with PeriodForm (apps/core/forms.py), which answers with
a Chosen: the period, its first and last day, and what its button and its menu show.
"""

import calendar
import datetime
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db import models
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _

#: The names a period takes in a page's address, the same on every page (PERIOD-13).
PERIOD = "period"
FROM = "from"
TO = "to"
#: How a custom range's dates are read from an address, as the browser's date box sends them;
#: they are written with date.isoformat(), which pads every year to four digits on every server.
ADDRESS_DATE = "%Y-%m-%d"


class Period(models.TextChoices):
    """The periods, in the menu's order (PERIOD-1)."""

    TODAY = "today", _("Today")
    THIS_WEEK = "this_week", _("This week")
    THIS_MONTH = "this_month", _("This month")
    THIS_YEAR = "this_year", _("This year")
    LAST_WEEK = "last_week", _("Last week")
    LAST_MONTH = "last_month", _("Last month")
    LAST_YEAR = "last_year", _("Last year")
    CUSTOM = "custom", _("Custom range")
    ALL_TIME = "all_time", _("All time")


#: The menu's groups, with a thin line between them (PERIOD-1).
GROUPS = (
    (Period.TODAY,),
    (Period.THIS_WEEK, Period.THIS_MONTH, Period.THIS_YEAR),
    (Period.LAST_WEEK, Period.LAST_MONTH, Period.LAST_YEAR),
    (Period.CUSTOM,),
    (Period.ALL_TIME,),
)

#: A period inside a sentence, like "No bills paid this week". Each is its own text, never a
#: name made small, so a translation can say it its own way.
IN_A_SENTENCE = {
    Period.TODAY: _("today"),
    Period.THIS_WEEK: _("this week"),
    Period.THIS_MONTH: _("this month"),
    Period.THIS_YEAR: _("this year"),
    Period.LAST_WEEK: _("last week"),
    Period.LAST_MONTH: _("last month"),
    Period.LAST_YEAR: _("last year"),
    Period.ALL_TIME: _("ever"),
}


def _month_end(day):
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def financial_year_of(day):
    """The year a financial year starts in, for a day in it: 1 April to 31 March, as Indian
    tax counts a year (SETTLE-28, SETTLE-30). 31 March 2027 is in 2026's year."""
    return day.year if day.month >= 4 else day.year - 1


def financial_year_days(year):
    """The first and the last day of the financial year that starts in `year`, so a date
    box and the server keep one rule (SETTLE-44)."""
    return datetime.date(year, 4, 1), datetime.date(year + 1, 3, 31)


def days_of(period, today, first=None, last=None):
    """A period's first and last day, both counted, from India's today (PERIOD-3); None and None
    for All time (PERIOD-7). A week runs Monday to Sunday (PERIOD-4); a month and a year follow
    the calendar (PERIOD-5). Custom range takes its two dates, the earlier as the first
    (PERIOD-8)."""
    if period == Period.TODAY:
        return today, today
    if period in (Period.THIS_WEEK, Period.LAST_WEEK):
        monday = today - datetime.timedelta(days=today.weekday())
        if period == Period.LAST_WEEK:
            monday -= datetime.timedelta(days=7)
        return monday, monday + datetime.timedelta(days=6)
    if period == Period.THIS_MONTH:
        return today.replace(day=1), _month_end(today)
    if period == Period.LAST_MONTH:
        end = today.replace(day=1) - datetime.timedelta(days=1)
        return end.replace(day=1), end
    if period in (Period.THIS_YEAR, Period.LAST_YEAR):
        year = today.year - 1 if period == Period.LAST_YEAR else today.year
        return datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    if period == Period.CUSTOM:
        return min(first, last), max(first, last)
    return None, None


def range_words(first, last):
    """A custom range's two dates in the default date style, as short as they stay clear
    (PERIOD-10): one day reads 12 Dec 2026, one month 1 to 12 Dec 2026, one year 1 Nov to 12 Dec
    2026, and two years both in full."""
    if first == last:
        return date_format(last)
    if (first.year, first.month) == (last.year, last.month):
        start = str(first.day)
    elif first.year == last.year:
        start = date_format(first, "MONTH_DAY_FORMAT")
    else:
        start = date_format(first)
    return _("%(first)s to %(last)s") % {"first": start, "last": date_format(last)}


@dataclass(frozen=True)
class MenuRow:
    """One period of a page's menu: its words, the address that chooses it, keeping the list's
    other keys (PERIOD-14), and whether it is the one chosen, for its tick (PERIOD-11)."""

    period: str
    words: str
    address: str
    chosen: bool


@dataclass(frozen=True)
class Chosen:
    """The period a list shows, as its page read it from the address (PERIOD-9).

    `offered` are the page's periods in the menu's order, and `first_period` the one it opens
    on (PERIOD-2). `first` and `last` are its days, both None for All time.
    """

    period: str
    first: datetime.date | None
    last: datetime.date | None
    offered: tuple
    first_period: str

    @property
    def is_custom(self):
        return self.period == Period.CUSTOM

    @property
    def label(self):
        """What its button says (PERIOD-10)."""
        if self.is_custom:
            return range_words(self.first, self.last)
        return Period(self.period).label

    @property
    def in_a_sentence(self):
        """The period inside a sentence, like "No bills paid this week": "from 1 to 12 Dec 2026"
        for a custom range, "on 12 Dec 2026" for one day."""
        if not self.is_custom:
            return IN_A_SENTENCE[self.period]
        if self.first == self.last:
            return _("on %(day)s") % {"day": date_format(self.last)}
        return _("from %(range)s") % {"range": range_words(self.first, self.last)}

    @property
    def keys(self):
        """The period's keys in the address, none for the page's first period, so that page
        keeps a bare address (PERIOD-13)."""
        if self.period == self.first_period:
            return {}
        if self.is_custom:
            return {
                PERIOD: self.period,
                FROM: self.first.isoformat(),
                TO: self.last.isoformat(),
            }
        return {PERIOD: self.period}

    @property
    def query(self):
        """The same keys as the end of an address, for a page that asks for nothing else."""
        return f"?{urlencode(self.keys)}" if self.keys else ""

    def menu(self, address, keep=None):
        """The page's menu: its groups of periods, each row an address that keeps the list's
        other keys, like its search, and goes back to the first page (PERIOD-14). A group left
        with no period of the page is left out."""
        keep = {key: value for key, value in (keep or {}).items() if value}
        groups = []
        for group in GROUPS:
            rows = []
            for period in group:
                if period not in self.offered:
                    continue
                keys = {} if period == self.first_period else {PERIOD: period}
                query = urlencode(keys | keep)
                rows.append(
                    MenuRow(
                        period=period,
                        words=Period(period).label,
                        address=f"{address}?{query}" if query else address,
                        chosen=period == self.period,
                    )
                )
            if rows:
                groups.append(rows)
        return groups

    @property
    def from_box(self):
        """Custom range's From box, as the date box takes it: the range's first day, or empty."""
        return self.first.isoformat() if self.is_custom else ""

    @property
    def to_box(self):
        return self.last.isoformat() if self.is_custom else ""


def chosen_period(period, today, *, offered, first_period, first=None, last=None):
    """The Chosen for a period a page offers, its days worked out from India's today."""
    start, end = days_of(period, today, first, last)
    return Chosen(
        period=period,
        first=start,
        last=end,
        offered=tuple(offered),
        first_period=first_period,
    )
