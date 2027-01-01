"""The names that the Category box of a product's card offers (apps/inventory/names_selectors.py,
names_views.py, docs/rules/names.md). Which names fit is tested in apps/core/tests/, the ready list
in test_ready_parts.py, and the list under the box in a real browser in tests/e2e/test_names.py."""

import re

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.inventory.names_selectors import categories_offered
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.workshops.tests.factories import WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


def in_categories(workshop, *names):
    for name in names:
        category = CategoryFactory(workshop=workshop, name=name)
        ProductFactory(workshop=workshop, category=category)


def rows(workshop, typed):
    """Each row as a person sees it: a plus before a name that would be a new category, the other
    name that found it after it, and the row of the word itself in its own words."""
    return [
        f"New category: {row.name}"
        if row.is_typed
        else f"{'+ ' if row.is_new else ''}{row.name}{f' ({row.also})' if row.also else ''}"
        for row in categories_offered(workshop, typed).rows
    ]


# ---------------------------------------------------------------------------------------
# The workshop's own, and a word that is new (NAME-25, NAME-26)
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("nothing", ["", "   "])
def test_name_25_with_nothing_typed_every_category_is_offered_from_a_to_z(workshop, nothing):
    """Only those: a ready name is for someone who types."""
    in_categories(workshop, "Engine oil", "coolant", "Air filter", "Bulb", "Fuse", "Grease")
    CategoryFactory(workshop=workshop, name="Nothing in it")
    ProductFactory(category__name="Another workshop's")

    own = ["Air filter", "Bulb", "coolant", "Engine oil", "Fuse", "Grease"]
    assert rows(workshop, nothing) == own


def test_name_25_a_typed_word_leaves_every_category_that_fits(workshop):
    in_categories(workshop, "Gear oil", "Oil filter", "Engine oil", "Brake oil", "Oil pan", "Fuse")

    own = ["Brake oil", "Engine oil", "Gear oil", "Oil filter", "Oil pan"]
    assert rows(workshop, "oi") == [*own, "New category: oi"]
    assert rows(workshop, "FILTER oil")[0] == "Oil filter"


@pytest.mark.parametrize("typed", ["Engine oil", " ENGINE   oil ", "engine oil\u200b"])
def test_name_26_a_category_that_is_there_is_no_new_one(workshop, typed):
    """Nor is a ready name offered under it: who typed it in full has what they want."""
    in_categories(workshop, "Engine Oil")

    assert rows(workshop, typed) == ["Engine Oil"]


@pytest.mark.parametrize(
    ("typed", "offered"),
    [
        pytest.param(
            "Engine  oils ", ["Engine oil", "New category: Engine oils"], id="a near name first"
        ),
        pytest.param("Consumables", ["New category: Consumables"], id="nothing like it"),
        pytest.param(
            "-", ["Engine oil", "New category: -"], id="a sign alone, which the save would keep"
        ),
    ],
)
def test_name_26_any_other_word_is_said_to_be_a_new_category(workshop, typed, offered):
    """A slip asks for no ready name while it finds one of the workshop's own (NAME-17)."""
    in_categories(workshop, "Engine oil")

    assert rows(workshop, typed) == offered


def test_name_26_a_category_nobody_can_see_is_a_new_one_too(workshop):
    """With no product it shows nowhere, and takes the spelling typed when it is used again
    (STOCK-2); and another workshop's is none of ours."""
    CategoryFactory(workshop=workshop, name="CONSUMABLES")
    in_categories(WorkshopFactory(), "Extras")

    assert rows(workshop, "Consumables") == ["New category: Consumables"]
    assert rows(workshop, "Extras") == ["New category: Extras"]


# ---------------------------------------------------------------------------------------
# The ready names under them (NAME-27)
# ---------------------------------------------------------------------------------------


def test_name_27_a_new_workshop_is_offered_the_ready_names_what_a_shelf_holds_first(workshop):
    """Four at most, and the word itself last. An engine mount is among the usual parts, and an
    engine block is no thing for a shelf."""
    assert rows(workshop, "eng") == [
        "+ Engine oil",
        "+ Engine mount",
        "+ Engine flush",
        "+ Engine oil additive",
        "New category: eng",
    ]
    assert rows(workshop, "c")[:4] == [
        "+ Cabin filter",
        "+ Coolant",
        "+ Contact cleaner",
        "+ Copper washer",
    ]
    # A tap alone offers none: nobody can read hundreds of names.
    assert rows(workshop, "") == []


def test_name_27_they_fill_the_list_under_the_workshops_own(workshop):
    in_categories(workshop, "Oil Filter", "Engine Oil")

    assert rows(workshop, "oil") == [
        "Engine Oil",
        "Oil Filter",
        "+ AC compressor oil",
        "+ Engine oil additive",
        "New category: oil",
    ]

    in_categories(workshop, "Gear oil", "Brake oil")
    own = ["Brake oil", "Engine Oil", "Gear oil", "Oil Filter"]
    assert rows(workshop, "oil") == [*own, "New category: oil"]


@pytest.mark.parametrize(
    ("own", "typed", "found"),
    [
        pytest.param("Cabin Filter", "pollen", "Cabin Filter (pollen filter)", id="the list's own"),
        pytest.param("AC filter", "cabin", "AC filter (cabin filter)", id="another name for it"),
        pytest.param("AC filter", "dust f", "AC filter (dust filter)", id="two other names"),
        pytest.param("Brake oil", "brake fluid", "Brake oil (brake fluid)", id="typed in full"),
        pytest.param("Pollen filters", "cabin", "Pollen filters (cabin filter)", id="a plural"),
        pytest.param("Sway bar", "stab", "Sway bar (stabilizer bar)", id="a less usual part"),
        pytest.param("Shocker", "shock a", "Shocker (shock absorber)", id="one word of it"),
        pytest.param("ATF", "gearbox oil", "ATF (gearbox oil)", id="a short name of capitals"),
        pytest.param("Refrigerant", "ac gas", "Refrigerant (AC gas)", id="whose capitals stay"),
    ],
)
def test_name_27_a_thing_that_has_a_category_is_found_by_its_other_names(
    workshop, own, typed, found
):
    """And is never offered as a new one, or one thing would stand twice in the Stock list."""
    in_categories(workshop, own)

    offered = categories_offered(workshop, typed)

    assert rows(workshop, typed)[0] == found
    assert [row.name for row in offered.there] == [own]
    names = {row.name.lower() for row in offered.ready}
    assert not names & {"cabin filter", "brake fluid", "stabilizer bar", "shock absorber"}
    assert not names & {"transmission fluid", "ac gas"}
    # The word itself is no category, and still says so.
    assert offered.typed.name == typed


@pytest.mark.parametrize(
    ("own", "typed", "twice"),
    [
        pytest.param("Brake Pads", "brake p", "Brake pad", id="an s"),
        pytest.param("Bushes", "bus", "Bush", id="an es"),
        pytest.param("BATTERIES", "batt", "Battery", id="an ies"),
        pytest.param("Spark-plug", "spark", "Spark plug", id="a sign"),
        pytest.param("O ring", "ring", "O-ring", id="a space"),
    ],
)
def test_name_27_the_same_name_written_otherwise_is_no_new_one(workshop, own, typed, twice):
    in_categories(workshop, own)

    offered = categories_offered(workshop, typed)

    assert [row.name for row in offered.there] == [own]
    assert twice not in [row.name for row in offered.ready]


def test_name_27_a_near_name_of_the_workshop_is_never_hidden_by_a_ready_one(workshop):
    """Its own, spelled wrong, comes first, with the right one under it."""
    in_categories(workshop, "Coolent")

    assert rows(workshop, "coolant")[:2] == ["Coolent", "New category: Coolant"]


def test_name_27_a_ready_name_typed_in_full_says_that_it_is_new_in_its_own_place(workshop):
    """Once, and as the ready list spells it: a tap takes the capital that a bill wants."""
    assert rows(workshop, "grease") == ["New category: Grease", "+ Brake grease"]
    # By another name it is another word, which the save would keep.
    assert rows(workshop, "pollen filter") == [
        "+ Cabin filter (pollen filter)",
        "New category: pollen filter",
    ]


def test_name_27_a_slip_still_finds_a_ready_name_where_the_workshop_has_none(workshop):
    in_categories(workshop, "Engine oil")

    offered = rows(workshop, "battry")

    assert (offered[0], offered[-1]) == ("+ Battery", "New category: battry")


# ---------------------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------------------


@pytest.fixture
def office(client):
    member = MembershipFactory(role=Role.OFFICE)
    client.force_login(member.user)
    return member


def answer(client, **typed):
    return client.get(reverse("inventory:category_names"), typed).text


def rows_of(html):
    """Each row of the list: what a screen reader says of it, whether it has the plus, and the name
    that a tap on it puts in the box."""
    found = re.findall(r"<button[^>]*>.*?</button>", html, re.DOTALL)
    assert all('type="button" role="option"' in row for row in found)
    return [
        (
            " ".join(re.sub(r"<[^>]+>", " ", row).split()),
            "#plus" in row and "name-list__new" in row,
            re.search(r'data-name="([^"]*)"', row)[1],
        )
        for row in found
    ]


def said_of(html):
    return re.search(r'data-says="([^"]*)"', html)[1]


def test_the_box_is_answered_with_all_the_categories_and_then_with_those_that_fit(client, office):
    in_categories(office.workshop, "Engine oil", "Oil filter")

    everything = answer(client)
    assert rows_of(everything) == [
        ("Engine oil", False, "Engine oil"),
        ("Oil filter", False, "Oil filter"),
    ]
    assert said_of(everything) == "2 categories"

    a_new_one = answer(client, category=" Engine  oils")
    assert rows_of(a_new_one) == [
        ("Engine oil", False, "Engine oil"),
        ("New category: Engine oils", True, "Engine oils"),
    ]
    assert said_of(a_new_one) == "1 category. New category: Engine oils"


def test_name_27_each_ready_name_has_the_plus_and_says_what_a_tap_makes(client, office):
    in_categories(office.workshop, "AC filter")

    html = answer(client, category="cabin")

    assert rows_of(html) == [
        ("AC filter also called cabin filter", False, "AC filter"),
        ("New category: Interior light also called cabin light", True, "Interior light"),
        ("New category: cabin", True, "cabin"),
    ]
    assert said_of(html) == "1 category. 1 name for a new one. New category: cabin"
    assert said_of(answer(client, category="eng")).startswith("0 categories. 4 names for a new one")
    # Only the word itself goes as soon as more is typed (static/js/name-list.js).
    assert re.findall(r'data-name="([^"]*)" data-typed', html) == ["cabin"]


def test_name_26_a_typed_word_is_never_html(client, office):
    html = answer(client, category='"><b>Oil</b>')

    assert "<b>" not in html
    assert 'data-name="&quot;&gt;&lt;b&gt;Oil&lt;/b&gt;"' in html


def test_no_more_is_read_than_a_category_takes(client, office):
    """A box full of one letter would be compared with every ready name, word by word."""
    html = answer(client, category="r " * 5_000)

    assert len(re.search(r'data-name="(r [^"]*)"', html)[1]) < 100
