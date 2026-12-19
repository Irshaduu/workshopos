"""A day a person types, whatever it is for: a car's, a part's, a bill's or a payment's."""

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

DAY_IN_THE_FUTURE = _("This day is in the future. Check the year.")
DAY_LONG_PAST = _("This day is long past. Check the year.")
#: The first year a typed day may be in. A paper prints 18/12/26, and a date box takes that year as
#: it is typed, as 0026.
FIRST_YEAR = 2000


def wrong_day(day, today=None):
    """What is wrong with a typed day, in plain words; None when nothing is. One in the future,
    India time, is refused and never moved to today, and so is one in a year nobody meant: each is
    a mistyped year far more often than a plan."""
    if day > (today or timezone.localdate()):
        return DAY_IN_THE_FUTURE
    if day.year < FIRST_YEAR:
        return DAY_LONG_PAST
    return None
