"""The chip of the day money moved, as the server draws it (apps/core/templatetags/date_chip.py,
docs/DESIGN.md, the payment row). Its words as the box changes: tests/js/date-chip.test.js."""

import re
from datetime import timedelta

import pytest
from django import forms
from django.template import Context, Template
from django.utils import timezone
from django.utils.formats import date_format

from apps.core.forms import OpensOnToday


class DayForm(OpensOnToday, forms.Form):
    paid_on = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )


def chip(form):
    return Template("{% load date_chip %}{% date_chip form.paid_on %}").render(
        Context({"form": form})
    )


def words(html):
    """What the chip says."""
    return re.search(r"<span data-date-words[^>]*>([^<]*)</span>", html)[1]


def test_a_box_that_opens_on_today_says_today():
    html = chip(DayForm())

    assert words(html) == "Today"
    assert "pay__date--back-dated" not in html
    assert f'data-today-iso="{timezone.localdate().isoformat()}"' in html
    assert f'<input type="date" name="paid_on" value="{timezone.localdate().isoformat()}"' in html


def test_another_day_shows_as_every_date_does_and_in_amber():
    day = timezone.localdate() - timedelta(days=2)

    html = chip(DayForm({"paid_on": day.isoformat()}))

    assert words(html) == date_format(day)
    assert 'class="pay__date pay__date--back-dated"' in html


@pytest.mark.parametrize("typed", ["", "not a day", "2026-06-31"])
def test_a_box_with_no_day_asks_for_one(typed):
    html = chip(DayForm({"paid_on": typed}))

    assert words(html) == "Pick the day"
    assert "pay__date--back-dated" not in html


def test_the_script_gets_the_months_as_a_date_shows_them():
    months = re.search(r'data-months="([^"]+)"', chip(DayForm()))[1].split("|")

    assert len(months) == 12
    # Sep, as Django writes it, never the browser's own Sept.
    assert (months[0], months[8], months[11]) == ("Jan", "Sep", "Dec")


def test_change_20_the_chip_sends_the_day_its_page_calls_today():
    html = chip(DayForm({"paid_on": "2026-06-04"}))

    today = timezone.localdate().isoformat()
    assert f'<input type="hidden" name="page_today" value="{today}">' in html


def test_change_20_a_form_that_would_not_read_it_never_gets_the_chip():
    """A page with a money day that forgot the rule would file money under the wrong day."""

    class PlainForm(forms.Form):
        paid_on = forms.DateField()

    with pytest.raises(TypeError, match="PlainForm has a money day, so it needs OpensOnToday"):
        chip(PlainForm())
