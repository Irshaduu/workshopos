"""What the forms of many apps share (apps/core/forms.py)."""

import re
from datetime import timedelta

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.formats import date_format

from apps.core.days import page_today
from apps.core.forms import (
    OpensOnToday,
    WordsField,
    names_box,
    point_at_the_problem,
    refuse,
    text_box,
)
from apps.core.money import MoneyFormField
from apps.core.quantity import QuantityFormField


class Boxes(forms.Form):
    name = WordsField(max_length=10)
    quantity = forms.IntegerField()
    day = forms.DateField(widget=forms.DateInput(attrs={"autofocus": True}))


def sent(**typed):
    form = Boxes({"name": "Horn", "quantity": "2", "day": "2026-12-18"} | typed)
    form.is_valid()
    return form


def box_with_the_keyboard(form):
    return [name for name in form.fields if " autofocus" in str(form[name])]


def test_words_are_read_as_they_are_kept():
    form = sent(name="  Front   horn ")

    assert form.cleaned_data["name"] == "Front horn"


def test_a_box_changed_only_by_its_spaces_is_no_change():
    """ADR-0030: a save holds only what this person changed."""
    box = WordsField(initial="Front horn", show_hidden_initial=True)

    assert not box.has_changed("Front horn", " Front  horn ")
    assert box.has_changed("Front horn", "Front Horn")


def test_a_card_has_no_suggestions_from_the_browser():
    html = text_box(spellcheck="false").render("name", "")

    assert 'class="field__input"' in html
    assert 'autocomplete="off"' in html
    assert 'spellcheck="false"' in html


def test_name_1_a_box_that_offers_names_brings_its_list_and_asks_its_page():
    """The box asks as it is typed, and the list itself for all the names. A newer ask of either
    stops an older one of both, so no late answer stands under another word."""

    class Named(forms.Form):
        name = WordsField(widget=names_box("inventory:category_names", spellcheck="false"))

    page = 'hx-get="/stock/category-names/"'
    for form, names in ((Named(), "id_name-names"), (Named(auto_id="edit-%s"), "edit-name-names")):
        box, names_list = re.findall(r"<(?:input|div)[^>]*>", str(form["name"]))

        assert 'autocomplete="off" spellcheck="false"' in box
        for said in ('role="combobox"', 'aria-expanded="false"', f'aria-controls="{names}"', page):
            assert said in box
        assert f'hx-target="#{names}"' in box
        assert f'hx-sync="#{names}:replace"' in box
        assert f'id="{names}" role="listbox"' in names_list
        # Its own target, because a card that comes when it is asked for hands one down.
        for said in ('popover="manual"', page, 'hx-trigger="all-names"', 'hx-target="this"'):
            assert said in names_list
        assert 'hx-sync="this:replace"' in names_list


def test_name_22_a_box_with_too_many_names_opens_only_while_someone_types():
    """Its list has no ask of its own, which is the one that a tap sends."""

    class Named(forms.Form):
        name = WordsField(widget=names_box("jobs:job_names", shows_all=False))

    box, names_list = re.findall(r"<(?:input|div)[^>]*>", str(Named()["name"]))

    assert 'hx-get="/job-cards/job-names/"' in box
    assert "hx-" not in names_list


def test_name_20_the_mark_asks_when_its_box_was_changed_and_left_and_the_box_says_it():
    class Named(forms.Form):
        name = WordsField(
            help_text="As on the box.",
            widget=names_box("jobs:job_names", shows_all=False, spelling="jobs:job_spelling"),
        )

    form = Named({"name": ""})
    form.is_valid()

    def mark():
        return re.search(
            r'<span class="marked-box__mark"[^>]*>(.*?)</span>', str(form["name"]), re.S
        )

    assert 'hx-get="/job-cards/job-spelling/" hx-trigger="change from:#id_name"' in mark()[0]
    assert 'hx-include="#id_name"' in mark()[0]
    # Heard with the box, after its hint and its error.
    described_by = 'aria-describedby="id_name_helptext id_name_error id_name-mark"'
    assert described_by in str(form["name"])
    assert mark()[1] == ""

    form.fields["name"].widget.to_check = True
    assert mark()[1] == "Check spelling"


def test_a_box_where_nobody_may_type_is_a_plain_one():
    class Named(forms.Form):
        name = WordsField(
            widget=names_box("jobs:job_names", shows_all=False, spelling="jobs:job_spelling")
        )

    form = Named()
    form.fields["name"].widget.offers_names = False

    assert str(form["name"]) == str(
        type("Plain", (forms.Form,), {"name": WordsField(widget=text_box())})()["name"]
    )


def test_a_figures_box_says_rupees_for_money_and_the_unit_its_page_names():
    """Both are only seen: a screen reader hears what the figure is from the box's label."""

    class Figures(forms.Form):
        price = MoneyFormField()
        quantity = QuantityFormField()

    def said(box, **more):
        html = render_to_string("components/figure_box.html", {"field": Figures()[box], **more})
        assert f'<label class="figure-box" for="id_{box}">' in html
        return re.findall(
            r'<span class="figure-box__(\w+)" aria-hidden="true">([^<]*)</span>', html
        )

    assert said("price") == [("sign", "&#8377;")]
    assert said("quantity") == []
    assert said("quantity", unit="litre") == [("unit", "litre")]


def test_a_refusal_shows_beside_its_box_or_for_the_whole_form_with_no_such_box():
    form = sent()
    # As when a part was paid while its card was open: the card has no box for its day any more.
    del form.fields["day"]

    refuse(form, ValidationError({"name": ["Taken."], "day": ["Too old."]}))
    refuse(form, ValidationError("Nothing typed."))

    assert form.errors["name"] == ["Taken."]
    assert form.non_field_errors() == ["Too old.", "Nothing typed."]


@pytest.mark.parametrize(
    ("typed", "box"),
    [
        ({"quantity": "two"}, "quantity"),
        ({"quantity": "two", "name": ""}, "name"),
        # None is wrong, so the box that had the keyboard keeps it.
        ({}, "day"),
    ],
)
def test_the_first_box_with_an_error_takes_the_keyboard(typed, box):
    form = sent(**typed)

    point_at_the_problem(form)

    assert box_with_the_keyboard(form) == [box]


class PaidForm(OpensOnToday, forms.Form):
    paid_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    amount = forms.CharField()


def paid_form(paid_on, page_today, amount="500"):
    """The form as a page sends it, each day given as how many days ago it was."""
    today = timezone.localdate()
    data = QueryDict(mutable=True)
    data["paid_on"] = (today - timedelta(days=paid_on)).isoformat()
    data["amount"] = amount
    if page_today is not None:
        data["page_today"] = (today - timedelta(days=page_today)).isoformat()
    return PaidForm(data)


def test_change_20_what_a_page_of_yesterday_called_today_is_refused_and_the_box_is_at_today():
    form = paid_form(paid_on=1, page_today=1)

    assert not form.is_valid()
    today = timezone.localdate()
    assert form.errors == {
        "paid_on": [
            f"This page was opened on {date_format(today - timedelta(days=1))}. Today is "
            f"{date_format(today)}. Check the day, then go on."
        ]
    }
    # Everything else stays as it was typed.
    assert form["paid_on"].value() == today.isoformat()
    assert form["amount"].value() == "500"


@pytest.mark.parametrize(
    ("paid_on", "page_today"),
    [
        pytest.param(0, 0, id="today, on a page of today"),
        pytest.param(1, 0, id="yesterday, chosen on a page of today"),
        pytest.param(2, 1, id="another day, chosen on a page of yesterday"),
        pytest.param(0, 1, id="today, chosen on a page of yesterday"),
        pytest.param(1, None, id="a send that does not say its page's day"),
    ],
)
def test_change_20_a_day_somebody_chose_is_never_asked_about(paid_on, page_today):
    form = paid_form(paid_on, page_today)

    assert form.is_valid()
    assert form.cleaned_data["paid_on"] == timezone.localdate() - timedelta(days=paid_on)


def test_change_20_a_day_that_is_saved_already_is_never_asked_about():
    """A change's own day, or a repeat's, sent again the next day."""
    form = paid_form(paid_on=1, page_today=1)
    form.saved_days = (timezone.localdate() - timedelta(days=1),)

    assert form.is_valid()


def test_change_20_the_box_never_comes_back_at_a_day_it_does_not_take():
    """A change keeps its bill's financial year, so on 1 April its last day is 31 March."""
    form = paid_form(paid_on=1, page_today=1)
    form.latest = timezone.localdate() - timedelta(days=1)

    assert not form.is_valid()
    assert form["paid_on"].value() == form.latest.isoformat()


@pytest.mark.parametrize("sent", ["", "yesterday", "2026-06-31"])
def test_change_20_a_page_day_that_is_no_day_says_nothing(sent):
    assert page_today({"page_today": sent}) is None
