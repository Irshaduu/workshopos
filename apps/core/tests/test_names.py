"""Which names fit what a person types (apps/core/names.py, docs/rules/names.md)."""

import itertools

import pytest

from apps.core.names import names_that_fit

CATEGORIES = [
    "Air filter",
    "Brake fluid",
    "Brake pad",
    "Dashboard trim",
    "Engine oil",
    "O ring",
    "Oil filter",
    "Oil seal 5W-30",
]
CARS = ["520d", "BMW", "C220d", "CR-V", "Mercedes-Benz", "X5"]


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        pytest.param("e", ["Engine oil"], id="one letter"),
        pytest.param("oil", ["Engine oil", "Oil filter", "Oil seal 5W-30"], id="any of its words"),
        pytest.param("FILTER oi", ["Oil filter"], id="every word, in any order and capitals"),
        pytest.param("  brake   p ", ["Brake pad"], id="spaces count for nothing"),
        pytest.param("il", [], id="never the middle of a word"),
        pytest.param("oil brake", [], id="not one word of two"),
        pytest.param("o-ring", ["O ring"], id="a sign is a space"),
        pytest.param("5w30", ["Oil seal 5W-30"], id="and no sign at all is the same"),
        pytest.param("5w 30", ["Oil seal 5W-30"], id="or a space for it"),
    ],
)
def test_name_3_a_name_fits_when_each_typed_word_starts_one_of_its_words(typed, found):
    assert names_that_fit(typed, CATEGORIES) == found


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        pytest.param("benz", ["Mercedes-Benz"], id="after a sign"),
        pytest.param("mercedesbenz", ["Mercedes-Benz"], id="with its sign left out"),
        pytest.param("crv", ["CR-V"], id="another one"),
        pytest.param("220", ["C220d"], id="at a figure inside a word"),
        pytest.param("20", [], id="never in the middle of a figure"),
        pytest.param("c 220 d", ["C220d"], id="with spaces it does not have"),
    ],
)
def test_name_3_a_word_starts_after_a_sign_and_at_a_figure(typed, found):
    assert names_that_fit(typed, CARS) == found


@pytest.mark.parametrize("typed", ["", "   ", "-", "\u200b"])
def test_name_3_with_nothing_typed_every_name_fits(typed):
    assert names_that_fit(typed, CATEGORIES) == CATEGORIES


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        pytest.param("engine oils", "Engine oil", id="one letter too many"),
        pytest.param("engne", "Engine oil", id="one missing"),
        pytest.param("emgine", "Engine oil", id="another one"),
        pytest.param("enigne oil", "Engine oil", id="two that changed places"),
        pytest.param("brakepad", "Brake pad", id="a space too few"),
        pytest.param("brakpad", "Brake pad", id="and a letter with it"),
        pytest.param("dash board", "Dashboard trim", id="a space too many"),
        pytest.param("ori", "O ring", id="a space too few in a short word"),
    ],
)
def test_name_17_a_small_slip_still_finds_the_name(typed, found):
    assert names_that_fit(typed, CATEGORIES) == [found]


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param("ttmmcc", id="letters that mean nothing"),
        pytest.param("engnie olis", id="two slips in two words, one of them two letters off"),
        pytest.param("oix", id="a short word"),
        pytest.param("engine pad", id="a word of another name"),
    ],
)
def test_name_17_more_than_a_small_slip_finds_nothing(typed):
    assert names_that_fit(typed, [name for name in CATEGORIES if name != "Oil filter"]) == []


@pytest.mark.parametrize(
    ("typed", "name"), [("wd40", "WD 40"), ("r134a", "Gas R 134a"), ("h7b", "H7 bulb")]
)
def test_name_17_a_space_too_few_beside_a_figure_still_finds_the_name(typed, name):
    assert names_that_fit(typed, ["WD 40", "Gas R 134a", "H7 bulb"]) == [name]


@pytest.mark.parametrize("typed", ["530d", "x6", "c200d"])
def test_name_17_a_figure_is_never_a_slip(typed):
    """530d is another car than 520d, so it is never offered in its place."""
    assert names_that_fit(typed, CARS) == []


def test_name_17_a_word_that_runs_over_a_space_is_a_slip_too():
    """So it hides no nearer name: oils is oil with a letter too many, before it is oil seal."""
    assert names_that_fit("oils", ["Engine oil", "Oil seal"]) == ["Engine oil", "Oil seal"]


def test_name_17_a_slip_brings_nothing_beside_a_name_that_fits():
    assert names_that_fit("seal", ["Seat", "Seal"]) == ["Seal"]
    assert names_that_fit("sealx", ["Seat", "Seal"]) == ["Seal"]


def test_name_3_the_names_keep_the_order_they_come_in():
    names = ["Oil seal", "Engine oil", "Oil filter"]
    assert names_that_fit("oil", names) == names
    assert names_that_fit("oil", reversed(names)) == names[::-1]


def test_a_name_in_malayalam_is_found_by_its_own_letters():
    # Engine oil and brake, as they are written in Malayalam. A vowel sign belongs to its letter, so
    # no word starts at one.
    oil = "\u0d0e\u0d1e\u0d4d\u0d1a\u0d3f\u0d7b \u0d13\u0d2f\u0d3f\u0d7d"
    brake = "\u0d2c\u0d4d\u0d30\u0d47\u0d15\u0d4d\u0d15\u0d4d"
    assert names_that_fit("\u0d13\u0d2f", [brake, oil]) == [oil]
    assert names_that_fit("\u0d2c\u0d4d\u0d30", [brake, oil]) == [brake]
    assert names_that_fit("\u0d1a\u0d3f", [brake, oil]) == []


def test_name_17_every_single_slip_in_a_word_finds_it():
    """Each letter of a word taken out, doubled, changed or moved one place on, one at a time."""
    word = "radiator"
    places = range(len(word))
    slips = {word[:at] + word[at + 1 :] for at in places}
    slips |= {word[:at] + "q" + word[at:] for at in (*places, len(word))}
    slips |= {word[:at] + "q" + word[at + 1 :] for at in places}
    slips |= {
        word[:at] + word[at + 1] + word[at] + word[at + 2 :]
        for at, _next in itertools.pairwise(places)
    }

    missed = [slip for slip in sorted(slips) if names_that_fit(slip, ["Radiator hose"]) == []]

    assert len(slips) > 30
    assert missed == []
