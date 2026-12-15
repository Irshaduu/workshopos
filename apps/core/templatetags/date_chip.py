"""The chip of the day money moved, for every box that has one: the settle box, Change payments and
Record a payment (templates/components/date_chip.html, docs/DESIGN.md, the payment row)."""

import datetime

from django import template
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format

register = template.Library()


@register.inclusion_tag("components/date_chip.html")
def date_chip(box):
    """A date box as a chip, with what it says as the page opens: Today, the day in the box, or
    that a day is to be picked. static/js/date-chip.js keeps the words with the box as it changes,
    so it gets today, India time, because the last day a box offers may be another; and each
    month's short word as a date shows it, like Sep, so the chip reads as every other date on the
    page."""
    return {
        "box": box,
        "day": _day_in(box),
        "today": timezone.localdate(),
        "months": "|".join(
            date_format(datetime.date(2026, month, 1), "M") for month in range(1, 13)
        ),
    }


def _day_in(box):
    """The day a box holds, as it opened or as it was typed; None when it holds none."""
    value = box.value()
    if isinstance(value, datetime.date):
        return value
    try:
        return parse_date(value or "")
    except ValueError:
        # Written as a day, and no such day, like 31 June.
        return None
