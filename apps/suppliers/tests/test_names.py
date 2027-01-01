"""The names that a part's box offers, and the mark of a part with a word that nobody knows
(apps/suppliers/names_selectors.py, names_views.py, docs/rules/names.md). Which names fit is tested
in apps/core/tests/test_ready_names.py, and the ready list in apps/inventory/tests/."""

import re
import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.suppliers.names_selectors import part_to_check, parts_offered
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


def bought(workshop, name, times=2, **values):
    ShopPartFactory.create_batch(times, workshop=workshop, name=name, **values)


def parts(workshop, typed):
    return [one.name for one in parts_offered(workshop, typed)]


def test_name_2_a_part_is_offered_once_it_was_bought_twice(workshop):
    bought(workshop, "Bodykit lip", times=1)
    assert parts(workshop, "bodykit") == []

    bought(workshop, "bodykit lip", times=1, branch=BranchFactory(workshop=workshop))
    assert parts(workshop, "bodykit") == ["Bodykit lip"]
    # Never another workshop's (NAME-5).
    assert parts(WorkshopFactory(), "bodykit") == []


def test_name_3_what_was_bought_most_in_the_last_12_months_comes_first(workshop):
    long_ago = timezone.localdate() - timedelta(days=366)
    bought(workshop, "Brake hose", times=4, ordered_on=long_ago)
    bought(workshop, "Rear brake pad", times=2)
    bought(workshop, "Front brake pad", times=3)

    assert parts(workshop, "brake")[:5] == [
        "Front brake pad",
        "Rear brake pad",
        "Brake hose",
        # Then the ready list's.
        "Brake pad",
        "Brake disc",
    ]


def test_name_20_a_parts_word_is_known_once_two_parts_have_it(workshop):
    assert part_to_check(workshop, "Bodykit lip")
    assert not part_to_check(workshop, "Front brake pads, set of 4")

    bought(workshop, "Bodykit clip", times=1)
    bought(workshop, "Front bodykit", times=1)
    assert not part_to_check(workshop, "Bodykit lip")


# ---------------------------------------------------------------------------------------
# The pages
# ---------------------------------------------------------------------------------------


@pytest.fixture
def office(client):
    member = MembershipFactory(role=Role.OFFICE)
    client.force_login(member.user)
    return member


def box_of(html, box_id):
    """A part's box, with what stands with it: its mark and its list of names."""
    return re.search(rf'<input[^>]*id="{box_id}".*?role="listbox"[^>]*>', html, re.S)[0]


def mark_of(box):
    return re.search(r'class="marked-box__mark"[^>]*>([^<]*)<', box)[1]


def test_name_1_add_a_part_and_a_parts_card_offer_names(client, office):
    shop = ShopFactory(workshop=office.workshop)
    part = ShopPartFactory(workshop=office.workshop, shop=shop, name="Frnt brak pad")

    add = client.get(reverse("suppliers:parts_in_hand")).text
    card = client.get(
        reverse("suppliers:change_part", kwargs={"key": part.pk, "change_key": uuid.uuid7()}),
        {"from": "shop"},
    ).text

    for html, box_id in ((add, "add-name"), (card, "part-name")):
        box = box_of(html, box_id)
        assert 'hx-get="/shop-parts/names/"' in box
        assert 'hx-get="/shop-parts/spelling/"' in box
        # It opens only while someone types (NAME-22).
        assert "all-names" not in box
        assert "/static/js/name-list.js" in html
    # The saved name has its mark as the card opens, and a new part's empty box none (NAME-20).
    assert mark_of(box_of(card, "part-name")) == "Check spelling"
    assert mark_of(box_of(add, "add-name")) == ""


def test_name_1_a_shops_page_can_open_the_list_on_a_parts_card(client, office):
    shop = ShopFactory(workshop=office.workshop)

    html = client.get(reverse("suppliers:shop", kwargs={"key": shop.pk})).text

    assert "/static/js/name-list.js" in html


def test_name_20_a_refused_part_has_its_mark(client, office):
    ShopFactory(workshop=office.workshop)

    response = client.post(
        reverse("suppliers:add_part", kwargs={"key": uuid.uuid7()}), {"name": "Frnt brak pad"}
    )

    assert "Choose the shop." in response.text
    assert mark_of(box_of(response.text, "add-name")) == "Check spelling"


def test_the_pages_answer_with_the_names_and_with_the_mark(client, office):
    names = client.get(reverse("suppliers:part_names"), {"name": "heater pl"}).text
    assert re.findall(r'data-name="([^"]*)"', names) == ["Glow plug"]
    assert "also called heater plug" in names

    for typed, answer in (("Frnt brak pad", "Check spelling"), ("Glow plug", "")):
        page = client.get(reverse("suppliers:part_spelling"), {"name": typed})
        assert page.text.strip() == answer
