"""The wiring of the Spare shops list and a shop's page (apps/suppliers/views.py). The rules
themselves are tested at their service and selector.

Who may open each page, and a shop of another workshop: tests/test_permissions.py. The cards
over the page and the menu in a real browser: tests/e2e/test_spare_shops.py.
"""

import re
import uuid

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory
from apps.suppliers.models import Shop
from apps.suppliers.tests.factories import ShopFactory

pytestmark = pytest.mark.django_db

LIST = "/spare-shops/"


@pytest.fixture
def office(client):
    member = MembershipFactory(role=Role.OFFICE)
    client.force_login(member.user)
    return member


def a_shop(member, **values):
    return ShopFactory(workshop=member.workshop, **values)


def shops(member):
    return Shop.objects.for_workshop(member.workshop)


def new_address(key=None):
    return reverse("suppliers:new_shop", kwargs={"key": key or uuid.uuid7()})


def address(name, shop):
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk})


def content(response):
    """The page itself, with no bar, menu or sidebar round it."""
    html = response.text
    return html[html.index('<main class="app-main">') : html.index("</main>")]


def part(html, start, end):
    """One part of a page, from its start to its own end."""
    begin = html.index(start)
    return html[begin : html.index(end, begin)]


def edited(shop, **typed):
    """What Edit shop's card sends: each box, beside the value its card opened with."""
    opened = {"name": shop.name, "phone": shop.phone, "address": shop.address}
    return {f"initial-{box}": value for box, value in opened.items()} | opened | typed


# The list.


def test_shop_15_the_list_shows_how_many_shops_and_a_card_for_each(client, office):
    euro = a_shop(office, name="Euro Spares", phone="9000000003", address="Mavoor Road")
    a_shop(office, name="Bosch Kochi")

    html = content(client.get(LIST))

    assert "2 shops</p>" in html
    assert html.index("Bosch Kochi</a>") < html.index("Euro Spares</a>")
    card = part(html, f'<a href="{address("shop", euro)}">Euro Spares</a>', "</article>")
    assert "9000000003" in card
    assert "Mavoor Road" in card


def test_shop_15_one_shop_is_counted_as_one(client, office):
    a_shop(office)

    assert "1 shop</p>" in content(client.get(LIST))


def test_shop_15_a_shop_with_no_phone_and_no_address_shows_only_its_name(client, office):
    a_shop(office)

    assert "shop-lines" not in content(client.get(LIST))


def test_shop_13_the_turned_off_shops_come_last_closed_under_their_count(client, office):
    a_shop(office, name="Euro Spares")
    a_shop(office, name="City Electricals", phone="9000000004", is_active=False)
    a_shop(office, name="Old Highway", is_active=False)

    html = content(client.get(LIST))

    # They are not in the count, and their own count is on the closed part's line.
    assert "1 shop</p>" in html
    closed = part(html, '<details class="turned-off">', "</details>")
    assert html.index("Euro Spares</a>") < html.index(closed)
    assert 'Turned-off shops <span class="title-count num">2</span>' in closed
    assert closed.index("City Electricals</a>") < closed.index("Old Highway</a>")
    assert closed.count('<span class="badge">Turned off</span>') == 2
    assert "9000000004" not in closed
    # The menu's row leads into the closed part, so a browser opens it.
    assert 'href="#turned-off-shops"' in html
    assert 'id="turned-off-shops"' in closed


def test_shop_13_with_no_turned_off_shop_there_is_no_row_and_no_part_for_them(client, office):
    a_shop(office)

    html = content(client.get(LIST))

    assert "Turned-off shops" not in html
    assert "card-menu__line" not in html


def test_shop_17_a_list_with_no_shop_says_so_with_new_shop(client, office):
    html = content(client.get(LIST))

    assert "No spare shops yet" in html
    assert "top-block" not in html
    assert html.count('data-dialog-open="new-shop"') == 1


def test_shop_17_a_list_with_only_turned_off_shops_says_so_and_shows_them(client, office):
    a_shop(office, name="Old Highway", is_active=False)

    html = content(client.get(LIST))

    assert "No spare shop is turned on" in html
    assert "Turn one on below, or add a new one." in html
    assert "Old Highway</a>" in html


def test_shop_3_the_list_shows_only_this_workshops_shops(client, office):
    a_shop(office, name="Ours")
    ShopFactory(name="Theirs")
    ShopFactory(name="Theirs Too", is_active=False)

    html = client.get(LIST).text

    assert "Ours" in html
    assert "Theirs" not in html


def test_shop_6_each_opening_of_the_list_gives_a_new_key(client, office):
    first = client.get(LIST).context["new_key"]
    second = client.get(LIST).context["new_key"]

    assert first != second
    assert first.version == 7


def test_a_name_can_never_write_into_a_page(client, office):
    typed = '"><script>alert(1)</script>'
    escaped = "&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"

    page = client.post(new_address(), {"name": typed, "address": typed}, follow=True).text
    listed = client.get(LIST).text

    assert shops(office).get().name == typed
    for html in (page, listed):
        assert "<script>alert" not in html
        assert escaped in html
    assert f"<title>{escaped} | WorkshopOS</title>" in page
    assert f'aria-label="More for {escaped}"' in page


# New shop.


def test_shop_6_new_shop_saves_it_once_turned_on_and_opens_its_page(client, office):
    key = uuid.uuid7()
    typed = {"name": "Kochi Spares", "phone": "9000000002", "address": "MG Road, Kochi"}

    response = client.post(new_address(key), typed, follow=True)

    shop = shops(office).get()
    assert (shop.pk, shop.is_active) == (key, True)
    assert response.redirect_chain == [(address("shop", shop), 302)]
    assert "Kochi Spares added." in response.text
    assert 'data-sound-tag="success"' in response.text


def test_shop_6_a_double_tap_adds_one_shop_and_gets_the_same_answer(client, office):
    key = uuid.uuid7()
    client.post(new_address(key), {"name": "Kochi Spares"})

    repeat = client.post(new_address(key), {"name": "kochi  spares"}, follow=True)

    shop = shops(office).get()
    assert repeat.redirect_chain == [(address("shop", shop), 302)]
    assert "Kochi Spares added." in repeat.text
    assert "already added" not in repeat.text


def test_shop_6_another_name_from_an_old_card_is_not_saved_and_the_list_says_so(client, office):
    # A page brought back by Back still holds the key it already used.
    key = uuid.uuid7()
    client.post(new_address(key), {"name": "Kochi Spares"})
    client.get(LIST)

    repeat = client.post(new_address(key), {"name": " Euro  Spares"}, follow=True)

    assert shops(office).get().name == "Kochi Spares"
    assert repeat.redirect_chain == [(LIST, 302)]
    assert "This form already added Kochi Spares, so Euro Spares was not saved." in repeat.text
    assert 'data-sound-tag="warning"' in repeat.text


def test_shop_6_another_phone_from_an_old_card_is_not_saved_and_the_shops_page_says_so(
    client, office
):
    # Back, the phone put right, and the same card sent again: the shop is saved already.
    key = uuid.uuid7()
    client.post(new_address(key), {"name": "Kochi Spares", "phone": "9000000002"})
    client.get(LIST)

    repeat = client.post(
        new_address(key), {"name": "Kochi Spares", "phone": "9000000003"}, follow=True
    )

    shop = shops(office).get()
    assert shop.phone == "9000000002"
    assert repeat.redirect_chain == [(address("shop", shop), 302)]
    assert (
        "This form already added Kochi Spares, so what you changed in it was not saved. "
        "Use Edit shop." in repeat.text
    )
    assert "Kochi Spares added." not in repeat.text


def test_shop_6_a_key_that_is_not_a_uuid7_is_not_found(client, office):
    assert client.post(new_address(uuid.uuid4()), {"name": "Kochi Spares"}).status_code == 404
    assert not shops(office).exists()


def test_shop_8_a_taken_name_opens_the_card_again_with_why_and_what_was_typed(client, office):
    a_shop(office, name="Kochi Spares", is_active=False)
    key = uuid.uuid7()

    response = client.post(new_address(key), {"name": "kochi spares", "phone": "9000000002"})

    assert response.status_code == 200
    assert shops(office).count() == 1
    card = part(content(response), 'id="new-shop"', "</dialog>")
    assert card.startswith('id="new-shop" aria-labelledby="new-shop-title" open>')
    assert (
        '<p class="field__error" id="id_name_error">A shop with this name is already on the list. '
        "If it is turned off, turn it on again.</p>" in card
    )
    name = part(card, '<input type="text" name="name"', ">")
    assert 'value="kochi spares"' in name
    assert 'aria-invalid="true"' in name
    assert 'aria-describedby="id_name_error"' in name
    assert " autofocus" in name
    assert 'value="9000000002"' in card
    # The same key, so the next send is still the same new shop.
    assert f'action="{new_address(key)}"' in card


def test_shop_8_an_empty_name_is_refused_beside_its_box(client, office):
    html = content(client.post(new_address(), {"name": " ", "address": "Kottakkal"}))

    assert '<p class="field__error" id="id_name_error">Type a name.</p>' in html
    assert 'value="Kottakkal"' in html
    assert not shops(office).exists()


def test_sign_38_a_get_on_new_shop_shows_the_list_with_its_card_open(client, office):
    key = uuid.uuid7()

    card = part(content(client.get(new_address(key))), 'id="new-shop"', "</dialog>")

    assert card.startswith('id="new-shop" aria-labelledby="new-shop-title" open>')
    assert f'action="{new_address(key)}"' in card
    assert "field__error" not in card
    assert not shops(office).exists()


def test_sign_38_a_get_on_a_key_already_saved_opens_that_shop(client, office):
    shop = a_shop(office)

    assert client.get(new_address(shop.pk)).url == address("shop", shop)


def test_the_list_opens_with_its_card_closed(client, office):
    assert " open>" not in part(content(client.get(LIST)), 'id="new-shop"', "</dialog>")


# A shop's page.


def test_shop_48_a_shops_page_has_its_name_its_phone_and_its_menu(client, office):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002", address="MG Road, Kochi")

    html = content(client.get(address("shop", shop)))

    assert '<h1 class="top-block__name" id="shop-name">Kochi Spares</h1>' in html
    assert "9000000002" in html
    assert "MG Road, Kochi" in html
    menu = part(html, '<details class="card-menu">', "</details>")
    assert "Edit shop" in menu
    assert "Turn off" in menu
    assert "Turn on" not in menu
    assert f'<form id="shop-turn" action="{address("turn_off_shop", shop)}" method="post">' in html
    assert '<a class="back" href="/spare-shops/">Spare shops</a>' in html


def test_shop_12_a_turned_off_shops_page_opens_says_so_and_holds_only_turn_on(client, office):
    shop = a_shop(office, name="Old Highway", is_active=False)

    html = content(client.get(address("shop", shop)))

    assert "Turned off. Turn it on first, to pay it or change anything on it." in html
    assert "Old Highway</h1>" in html
    menu = part(html, '<details class="card-menu">', "</details>")
    assert "Turn on" in menu
    assert "Edit shop" not in html
    assert "Turn off" not in menu
    assert f'<form id="shop-turn" action="{address("turn_on_shop", shop)}" method="post">' in html


def test_role_37_the_menu_lights_spare_shops_on_the_list_and_on_a_shops_page(client, office):
    for page in (LIST, address("shop", a_shop(office))):
        html = client.get(page).text
        assert '<a class="menu-link" href="/spare-shops/" aria-current="page">' in html


# Edit shop.


def test_shop_7_edit_saves_what_was_changed_and_says_so(client, office):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002")

    response = client.post(
        address("edit_shop", shop), edited(shop, name="Kochi Auto Spares"), follow=True
    )

    shop.refresh_from_db()
    assert (shop.name, shop.phone) == ("Kochi Auto Spares", "9000000002")
    assert response.redirect_chain == [(address("shop", shop), 302)]
    assert "Kochi Auto Spares updated." in response.text


def test_shop_7_a_card_opened_before_another_save_does_not_undo_it(client, office):
    shop = a_shop(office, name="Kochi Sparse", phone="9000000002")
    opened = edited(shop, phone="9000000003")
    Shop.objects.filter(pk=shop.pk).update(name="Kochi Spares")

    client.post(address("edit_shop", shop), opened)

    shop.refresh_from_db()
    assert (shop.name, shop.phone) == ("Kochi Spares", "9000000003")


def test_shop_7_a_save_that_changed_nothing_says_so(client, office):
    shop = a_shop(office)

    response = client.post(address("edit_shop", shop), edited(shop), follow=True)

    assert "Nothing changed, so nothing was saved." in response.text
    assert "updated." not in response.text


def test_shop_7_the_card_holds_each_box_and_the_value_it_opened_with(client, office):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002")

    card = part(content(client.get(address("shop", shop))), 'id="edit-shop"', "</dialog>")

    assert card.startswith('id="edit-shop" aria-labelledby="edit-shop-title">')
    assert f'action="{address("edit_shop", shop)}"' in card
    for box, value in (("name", "Kochi Spares"), ("phone", "9000000002")):
        assert f'value="{value}"' in part(card, f'<input type="text" name="{box}"', ">")
        assert f'value="{value}"' in part(card, f'<input type="hidden" name="initial-{box}"', ">")


def test_shop_8_a_refused_edit_opens_its_card_again_and_the_page_keeps_the_saved_name(
    client, office
):
    a_shop(office, name="Euro Spares")
    shop = a_shop(office, name="Kochi Spares")

    html = content(
        client.post(
            address("edit_shop", shop), edited(shop, name="euro spares", phone="9000000002")
        )
    )

    shop.refresh_from_db()
    assert (shop.name, shop.phone) == ("Kochi Spares", "")
    card = part(html, 'id="edit-shop"', "</dialog>")
    assert card.startswith('id="edit-shop" aria-labelledby="edit-shop-title" open>')
    assert "already on the list" in card
    assert 'value="euro spares"' in part(card, '<input type="text" name="name"', ">")
    # It still says what the card opened with, so the next send changes only what was changed.
    assert 'value="Kochi Spares"' in part(card, '<input type="hidden" name="initial-name"', ">")
    assert 'value="9000000002"' in card
    assert '<h1 class="top-block__name" id="shop-name">Kochi Spares</h1>' in html


def test_sign_38_a_get_on_edit_shows_the_page_with_its_card_open(client, office):
    shop = a_shop(office)

    html = content(client.get(address("edit_shop", shop)))

    assert 'id="edit-shop" aria-labelledby="edit-shop-title" open>' in html


@pytest.mark.parametrize("is_active", [True, False])
def test_shop_12_only_a_shop_turned_on_says_where_a_part_is_added(client, office, is_active):
    shop = a_shop(office, is_active=is_active)

    html = content(client.get(address("shop", shop)))

    assert "The parts bought from this shop will show here." in html
    assert ("Add one on Parts in hand." in html) is is_active


@pytest.mark.parametrize("typed", ["New Name", ""])
def test_shop_12_an_edit_of_a_turned_off_shop_saves_nothing_and_says_so(client, office, typed):
    # Said first, whatever else is wrong in the card: the page has no Edit shop to show it in.
    shop = a_shop(office, name="Old Highway", is_active=False)

    response = client.post(address("edit_shop", shop), edited(shop, name=typed), follow=True)

    assert response.redirect_chain == [(address("shop", shop), 302)]
    assert "Nothing was saved, because Old Highway is turned off." in response.text
    shop.refresh_from_db()
    assert shop.name == "Old Highway"


def test_shop_12_a_shop_turned_off_while_an_edit_was_on_its_way_says_the_same(
    client, office, monkeypatch
):
    # The page read the shop turned on, and then the service, which locks it, refused.
    shop = a_shop(office, name="Old Highway", is_active=False)
    read_before = Shop(id=shop.pk, workshop=office.workshop, name="Old Highway")
    with monkeypatch.context() as patch:
        patch.setattr("apps.suppliers.views.shop_of", lambda workshop, key, **only: read_before)
        response = client.post(address("edit_shop", shop), edited(shop, name="New Name"))

    assert response.url == address("shop", shop)
    page = client.get(response.url).text
    assert "Nothing was saved, because Old Highway is turned off." in page
    shop.refresh_from_db()
    assert shop.name == "Old Highway"


# Turn off and Turn on.


def test_shop_9_and_11_turn_off_asks_nothing_keeps_the_shop_and_stays_on_its_page(client, office):
    shop = a_shop(office, name="Kochi Spares")

    response = client.post(address("turn_off_shop", shop), follow=True)

    shop.refresh_from_db()
    assert shop.is_active is False
    assert response.redirect_chain == [(address("shop", shop), 302)]
    assert "Kochi Spares turned off." in response.text
    # So Turn on is right there.
    assert address("turn_on_shop", shop) in response.text


def test_shop_11_a_double_tap_on_turn_off_ends_turned_off(client, office):
    shop = a_shop(office)

    client.post(address("turn_off_shop", shop))
    client.post(address("turn_off_shop", shop))

    shop.refresh_from_db()
    assert shop.is_active is False


def test_shop_9_turn_on_brings_it_back(client, office):
    shop = a_shop(office, name="Kochi Spares", is_active=False)

    response = client.post(address("turn_on_shop", shop), follow=True)

    shop.refresh_from_db()
    assert shop.is_active is True
    assert "Kochi Spares turned on." in response.text


@pytest.mark.parametrize(("name", "is_active"), [("turn_off_shop", True), ("turn_on_shop", False)])
def test_sign_38_a_get_on_turn_off_or_on_shows_the_page_and_changes_nothing(
    client, office, name, is_active
):
    shop = a_shop(office, is_active=is_active)

    response = client.get(address(name, shop))

    assert response.status_code == 200
    assert f"{shop.name}</h1>" in response.text
    shop.refresh_from_db()
    assert shop.is_active is is_active


# What each role is offered.


@pytest.fixture
def read_only(monkeypatch):
    """Office as a read-only role added later would be: it may see the shops, and not save."""
    for permission in ("save_shop", "pay_shop"):
        monkeypatch.setitem(PERMISSIONS, f"suppliers.{permission}", frozenset({Role.OWNER}))


def test_shop_78_a_read_only_role_sees_the_pages_with_nothing_that_saves(client, office, read_only):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002")
    off = a_shop(office, name="Old Highway", is_active=False)

    for page in (LIST, address("shop", shop), address("shop", off)):
        html = content(client.get(page))
        assert "<form" not in html
        assert "<dialog" not in html
        assert re.search(r"New shop|Edit shop|Turn off\b|Turn on</button>", html) is None
    # The list's menu still leads to the turned-off shops.
    assert 'href="#turned-off-shops"' in client.get(LIST).text


def test_shop_78_a_read_only_role_with_no_shop_is_offered_no_new_shop(client, office, read_only):
    html = content(client.get(LIST))

    assert "No spare shops yet" in html
    assert "New shop" not in html


def test_shop_78_a_read_only_role_is_refused_if_it_sends_one_by_hand(client, office, read_only):
    shop = a_shop(office, name="Kochi Spares")

    assert client.post(new_address(), {"name": "By Hand"}).status_code == 403
    assert client.post(address("edit_shop", shop), {"name": "By Hand"}).status_code == 403
    assert client.post(address("turn_off_shop", shop)).status_code == 403

    shop.refresh_from_db()
    assert (shop.name, shop.is_active) == ("Kochi Spares", True)
    assert shops(office).count() == 1


@pytest.fixture
def no_phones(monkeypatch):
    """Office as What Office sees will let an owner make it: with no shop's phone (SHOP-79)."""
    monkeypatch.setitem(PERMISSIONS, "suppliers.see_shop_phone", frozenset({Role.OWNER}))


def test_shop_77_a_role_that_may_not_see_a_phone_finds_none_on_any_page(client, office, no_phones):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002", address="MG Road, Kochi")
    a_shop(office, name="Only A Phone", phone="9000000003")

    pages = [LIST, new_address(), address("shop", shop), address("edit_shop", shop)]
    for page in pages:
        html = client.get(page).text
        assert "900000000" not in html
        assert 'name="phone"' not in html
        assert 'name="initial-phone"' not in html
    assert "MG Road, Kochi" in client.get(LIST).text


def test_shop_77_a_phone_such_a_role_sends_by_hand_is_never_saved(client, office, no_phones):
    shop = a_shop(office, name="Kochi Spares", phone="9000000002")

    client.post(new_address(), {"name": "By Hand", "phone": "9000000009"})
    client.post(address("edit_shop", shop), edited(shop, address="Kottakkal", phone="9000000009"))

    shop.refresh_from_db()
    assert (shop.phone, shop.address) == ("9000000002", "Kottakkal")
    assert shops(office).get(name="By Hand").phone == ""
