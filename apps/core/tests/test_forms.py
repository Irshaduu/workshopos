"""What the forms of many apps share (apps/core/forms.py)."""

import pytest
from django import forms
from django.core.exceptions import ValidationError

from apps.core.forms import WordsField, point_at_the_problem, refuse, text_box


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
