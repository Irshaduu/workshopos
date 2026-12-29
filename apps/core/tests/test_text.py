"""Tidying what a person typed (apps/core/text.py). Staff names: apps/staff/tests/test_forms.py."""

import pytest

from apps.core.text import letters_and_digits, tidy_name, tidy_spaces


@pytest.mark.parametrize(
    ("typed", "saved"),
    [
        ("  Oil   leak ", "Oil leak"),
        ("Oil leak", "Oil leak"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_spaces_at_the_ends_and_double_spaces_go(typed, saved):
    assert tidy_spaces(typed) == saved


def test_an_empty_name_stays_empty():
    assert tidy_name("   ") == ""


@pytest.mark.parametrize("typed", ["5W30", "5w-30", "5W 30", " 5W\u201130 ", "5w_30", "5W/30."])
def test_one_grade_is_one_whatever_the_signs_and_the_spaces_in_it(typed):
    """A person means one oil by all of these, and each shop's bill prints its own (STOCK-3)."""
    assert letters_and_digits(typed) == "5w30"


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param("5W-30", "5W-40", id="another grade"),
        pytest.param("5W-30", "0W-30", id="another one at its start"),
        pytest.param("Caf\u00e9", "Cafe", id="an accent is part of its letter"),
        # Two words that share their consonants: ki and ku. Their vowel signs tell them apart.
        pytest.param("\u0d15\u0d3f", "\u0d15\u0d41", id="a Malayalam vowel sign too"),
    ],
)
def test_two_things_are_never_made_one(one, other):
    assert letters_and_digits(one) != letters_and_digits(other)


def test_a_letter_stored_in_two_parts_is_the_same_letter():
    assert letters_and_digits("cafe\u0301") == letters_and_digits("CAF\u00c9") != ""


@pytest.mark.parametrize("typed", ["", "  ", "-", "\u200b", "+ / ."])
def test_a_text_with_no_letter_and_no_digit_is_nothing(typed):
    assert letters_and_digits(typed) == ""
