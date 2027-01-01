"""What a box offers from a ready list and from a workshop's own names, and which words nobody knows
(apps/core/ready_names.py, docs/rules/names.md). The real lists have tests of their own, in the apps
they stand in."""

from dataclasses import replace

import pytest

from apps.core.names import SLIPS, WAYS
from apps.core.ready_names import (
    CORNERS,
    ENDS,
    FACES,
    LEVELS,
    MOST_NAMES,
    NameOffered,
    ReadyList,
    names_offered,
    ready,
    words_not_known,
    words_of,
)

USUAL = (
    ready("Engine oil", "motor oil"),
    ready("Oil filter"),
    ready("Cabin filter", "AC filter", "pollen filter"),
    ready("Brake pad", sides=ENDS),
    ready("Wheel bearing", "hub bearing", sides=CORNERS),
)
OTHERS = (
    ready("Oil pan", "oil sump"),
    ready("Drive shaft", "axle", sides=CORNERS),
    ready("CV boot", "axle boot", sides=(*CORNERS, *FACES)),
    ready("ABS sensor", sides=CORNERS),
    ready("Control arm", sides=(*CORNERS, *LEVELS)),
    ready("O-ring", sides=ENDS),
    ready("Radiator"),
    ready("Fuse"),
    ready("Dashboard trim", sides=ENDS),
)
PARTS = ReadyList(USUAL, OTHERS)


def to_replace(parts):
    return [replace(part, work="replacement", work_words="replaced change") for part in parts]


JOBS = ReadyList([*to_replace(USUAL), ready("Periodic service")], to_replace(OTHERS))


def offered(typed, used=(), ready_list=PARTS):
    return [one.name for one in names_offered(typed, used, ready_list)]


@pytest.mark.parametrize("typed", ["", "  ", "-"])
def test_name_22_nothing_is_offered_while_nothing_is_typed(typed):
    assert offered(typed, used=["Oil filter"]) == []


def test_name_1_eight_names_at_most_and_the_workshops_own_come_first():
    used = [f"Oil seal {letter}" for letter in "abcdefghij"]

    assert offered("oil", used[:2]) == [*used[:2], "Engine oil", "Oil filter", "Oil pan"]
    assert offered("oil", used) == used[:MOST_NAMES]
    assert MOST_NAMES == 8


def test_name_3_of_the_ready_names_the_usual_ones_come_first():
    """Also one that has the typed word and does not start with it: oil asks for engine oil. A
    letter alone is no word, so an f asks for a fuse before a filter."""
    assert offered("oil") == ["Engine oil", "Oil filter", "Oil pan"]
    assert offered("f") == ["Fuse", "Oil filter", "Cabin filter"]


def test_name_3_a_name_typed_in_full_comes_before_those_that_only_start_with_it():
    parts = ReadyList(
        [ready("Fuel filter")], [ready("Fuel pump"), ready("Fuel tank"), ready("Fuel")]
    )

    # After a usual one: who types engine hardly wants a whole engine.
    assert offered("fuel", ready_list=parts) == ["Fuel filter", "Fuel", "Fuel pump", "Fuel tank"]
    # Another name typed in full is one too: an axle is the drive shaft, before the axle boot.
    assert offered("axle") == ["Drive shaft", "CV boot"]


def test_name_3_a_word_that_only_says_what_is_done_comes_last():
    """Nearly every job ends in replacement, and who types an r wants a radiator or a rear brake."""
    used = ["Engine oil replacement", "Rear brake pad replacement"]

    names = offered("r", used, JOBS)

    assert names[:2] == ["Rear brake pad replacement", "Engine oil replacement"]
    assert names[2] == "Radiator replacement"
    assert offered("oil change", ready_list=JOBS)[:2] == [
        "Engine oil replacement",
        "Oil filter replacement",
    ]


def test_name_4_a_name_is_offered_once_in_the_ready_lists_spelling():
    used = ["ENGINE OIL", "front brake pad", "Vanos Solenoid", "bodykit", "iDrive knob"]

    assert offered("engine", used) == ["Engine oil"]
    assert offered("front brake", used) == ["Front brake pad"]
    # Not on the list: as it was typed, but for a capital at its start when it has none.
    assert offered("vanos", used) == ["Vanos Solenoid"]
    assert offered("body", used) == ["Bodykit"]
    assert offered("idrive", used) == ["iDrive knob"]


def test_name_15_another_word_for_a_part_finds_it_and_is_said():
    assert names_offered("pollen f", [], PARTS) == [NameOffered("Cabin filter", "pollen filter")]
    assert names_offered("cabin", [], PARTS) == [NameOffered("Cabin filter")]
    # A job says the part's other name alone.
    assert names_offered("ac filter change", [], JOBS) == [
        NameOffered("Cabin filter replacement", "AC filter")
    ]


@pytest.mark.parametrize(
    ("name", "names"),
    [
        pytest.param("CABIN filter", ("Cabin filter", "AC filter", "pollen filter"), id="all"),
        pytest.param("Fuse", ("Fuse",), id="no other name"),
        pytest.param("Front brake pad", ("Front brake pad",), id="with a side"),
        pytest.param("Gloves", ("Gloves",), id="not on the list"),
    ],
)
def test_name_15_every_name_for_one_thing(name, names):
    assert PARTS.names_of(name) == names


@pytest.mark.parametrize(
    ("typed", "names"),
    [
        pytest.param("front right wheel b", ["Front right wheel bearing"], id="before the name"),
        pytest.param("wheel bearing right front", ["Front right wheel bearing"], id="after it"),
        pytest.param("lower control", ["Lower control arm"], id="a level"),
        pytest.param("inner front left cv", ["Front left inner CV boot"], id="in one order"),
        pytest.param("front abs", ["Front ABS sensor"], id="capitals of a short name stay"),
        pytest.param("rear o ring", ["Rear O-ring"], id="and of a single letter"),
        pytest.param("lh wheel", ["Left wheel bearing"], id="another word for a side"),
        pytest.param("back brake", ["Rear brake pad"], id="and one more"),
        pytest.param("front axle", ["Front drive shaft", "Front CV boot"], id="by another name"),
        pytest.param("wheel bearing r", ["Rear wheel bearing", "Right wheel bearing"], id="two"),
        pytest.param("left brake pad", [], id="a side it does not have"),
        pytest.param("front rear brake pad", [], id="never both of two"),
        pytest.param("b wheel", ["Wheel bearing"], id="a b is not back"),
    ],
)
def test_name_16_a_side_that_is_typed_is_kept_in_the_name(typed, names):
    assert offered(typed) == names


def test_name_16_a_word_typed_again_and_again_says_nothing_new():
    """Each r may mean two sides, so a box full of them would ask for 2 to the power of 40 names."""
    assert offered("wheel bearing" + " r" * 40) == ["Rear wheel bearing", "Right wheel bearing"]


def test_name_16_a_side_alone_asks_for_the_usual_parts_that_have_it():
    assert offered("front")[:3] == ["Front brake pad", "Front wheel bearing", "Front drive shaft"]
    assert offered("front left")[0] == "Front left wheel bearing"
    # Only once it is typed in full.
    assert offered("fron") == []


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        pytest.param("frnt brak pad", "Front brake pad", id="in a side and in the name"),
        pytest.param("front dash board", "Front dashboard trim", id="a space too many"),
        pytest.param("brakepads", "Brake pad", id="a space too few and an s"),
        pytest.param("engine oils", "Engine oil", id="a letter too many"),
    ],
)
def test_name_17_a_small_slip_still_finds_the_name(typed, name):
    assert offered(typed)[0] == name


def test_name_17_a_slip_brings_nothing_beside_a_name_that_fits():
    assert offered("seal", used=["Oil seal"], ready_list=ReadyList([], [ready("Seat")])) == [
        "Oil seal"
    ]


def test_name_17_a_box_may_leave_out_what_only_a_slip_finds():
    assert names_offered("engine oils", [], PARTS, WAYS[:SLIPS]) == []
    assert names_offered("engine oi", [], PARTS, WAYS[:SLIPS]) == [NameOffered("Engine oil")]


def test_name_18_a_job_is_a_parts_name_with_what_is_done_to_it():
    assert offered("front brake p", ready_list=JOBS) == ["Front brake pad replacement"]
    assert offered("brake pad replaced", ready_list=JOBS) == ["Brake pad replacement"]
    assert offered("periodic", ready_list=JOBS) == ["Periodic service"]


KNOWN = PARTS.words | words_of(["leak remove battery partial"])


@pytest.mark.parametrize(
    ("name", "words"),
    [
        pytest.param("Frnt brak pad", ["frnt", "brak"], id="two slips"),
        pytest.param("TTMMCC", ["ttmmcc"], id="letters that mean nothing"),
        pytest.param("Bra", ["bra"], id="an unfinished word"),
        pytest.param("BRAKE Pad", [], id="capitals are nothing"),
        pytest.param("Pollen filter", [], id="a word of another name"),
        pytest.param("Brake pads, batteries", [], id="a plural"),
        pytest.param("Leaked, leaking, removing, partially", [], id="other forms"),
        pytest.param("Oil 5W30 X2 N57", [], id="a word with a figure"),
        pytest.param("O ring & pad", [], id="a letter and a sign"),
        pytest.param("\u0d13\u0d2f\u0d3f\u0d7d pad", [], id="a word in Malayalam"),
    ],
)
def test_name_20_which_words_nobody_knows(name, words):
    assert words_not_known(name, KNOWN) == words
