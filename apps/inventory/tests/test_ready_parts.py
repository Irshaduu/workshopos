"""The ready list of parts as it is written (apps/inventory/ready_parts.py, docs/rules/names.md)."""

from apps.core.ready_names import SIDES, names_offered
from apps.core.text import kept_as_typed
from apps.inventory.known_words import PLAIN_WORDS
from apps.inventory.ready_parts import READY_CATEGORIES, READY_PARTS

NAMES = [part.name for part in READY_PARTS.names]
SMALL = [name.lower() for name in NAMES]


def test_name_15_no_part_is_twice_on_the_list_and_no_other_name_is_a_part():
    """Another word may find two parts, and then both show, but it is never a part itself."""
    assert len(NAMES) > 300
    assert sorted({name for name in SMALL if SMALL.count(name) > 1}) == []
    others = {other.lower() for part in READY_PARTS.names for other in part.also}
    assert sorted(others & set(SMALL)) == []


def test_a_part_is_written_as_a_bill_prints_it():
    """One capital at its start, and no side that the list knows it can have."""
    wrong = [
        part.name
        for part in READY_PARTS.names
        if part.name != kept_as_typed(part.name)
        or not part.name[0].isupper()
        or part.name.split()[0].lower() in part.sides
        or not set(part.sides) <= set(SIDES)
    ]
    assert wrong == []


def test_every_part_is_offered_when_its_name_is_typed_in_full():
    """So none is on the list for nothing, hidden behind eight others."""
    hidden = [
        name
        for name in NAMES
        if name not in [one.name for one in names_offered(name, [], READY_PARTS)]
    ]
    assert hidden == []


def test_name_15_and_16_what_people_say_finds_the_part():
    def first(typed):
        return names_offered(typed, [], READY_PARTS)[0].name

    for typed, name in {
        "pollen filter": "Cabin filter",
        "ac filter": "Cabin filter",
        "self motor": "Starter motor",
        "dynamo": "Alternator",
        "heater plug": "Glow plug",
        "link rod": "Stabilizer link",
        "balance rod": "Stabilizer bar",
        "engine mounting": "Engine mount",
        "front left axle": "Front left drive shaft",
        "oil sump": "Oil pan",
        "dicky shock": "Boot strut",
        "differential oil front": "Front differential oil",
        "oil": "Engine oil",
    }.items():
        assert first(typed) == name, typed


def test_name_27_a_category_has_the_same_names_what_a_shelf_holds_first():
    """Each once, so a product and a part are called one thing."""
    categories = [part.name for part in READY_CATEGORIES.names]
    assert sorted(categories) == sorted(NAMES)

    def offered(typed, ready_list):
        return [one.name for one in names_offered(typed, [], ready_list)][:4]

    assert offered("eng", READY_CATEGORIES) == [
        "Engine oil",
        "Engine mount",
        "Engine flush",
        "Engine oil additive",
    ]
    assert "Engine flush" not in offered("eng", READY_PARTS)


def test_name_20_the_known_words_hold_no_slip():
    """A break pad is a slip for a brake pad, and its mark is the reason for the mark."""
    assert not PLAIN_WORDS & {"break", "breaks", "breaking", "disk", "bake", "pat", "baring"}
