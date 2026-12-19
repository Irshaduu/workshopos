"""A day a person types (apps/core/days.py)."""

from datetime import date

import pytest

from apps.core import days
from apps.core.days import DAY_IN_THE_FUTURE, DAY_LONG_PAST, wrong_day

TODAY = date(2026, 12, 18)


@pytest.mark.parametrize(
    ("day", "problem"),
    [
        (TODAY, None),
        (date(2000, 1, 1), None),
        (date(2026, 12, 19), DAY_IN_THE_FUTURE),
        (date(2062, 12, 18), DAY_IN_THE_FUTURE),
        (date(1999, 12, 31), DAY_LONG_PAST),
        # As a date box sends a year typed with two digits, and the first day there is.
        (date(26, 12, 18), DAY_LONG_PAST),
        (date(1, 1, 1), DAY_LONG_PAST),
    ],
)
def test_a_typed_day_is_never_in_the_future_or_in_a_year_nobody_meant(day, problem):
    assert wrong_day(day, TODAY) == problem


def test_today_is_today_in_india(monkeypatch):
    monkeypatch.setattr(days.timezone, "localdate", lambda: TODAY)

    assert wrong_day(TODAY) is None
    assert wrong_day(date(2026, 12, 19)) == DAY_IN_THE_FUTURE
