"""The wiring of a shop's figures and history, of Parts in hand, and of a part's cards
(apps/suppliers/views.py). The rules themselves are tested at their service and selector.

Who may open each page, and a part of another workshop or branch: tests/test_permissions.py. The
cards over the page, the sum as it is typed and the box for a reason in a real browser:
tests/e2e/test_spare_shops.py.
"""

import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.suppliers.models import Shop, ShopPart
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory

pytestmark = pytest.mark.django_db

HAND = "/parts-in-hand/"
LIST = "/spare-shops/"
FROM_HTMX = {"HX-Request": "true"}


def signed_in(client, role):
    member = MembershipFactory(role=role)
    client.force_login(member.user)
    return member


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


@pytest.fixture
def floor(client):
    return signed_in(client, Role.FLOOR)


def a_shop(member, name="Bosch Kochi", **values):
    return ShopFactory(workshop=member.workshop, name=name, **values)


def a_part(shop, price="1000", **values):
    price = None if price is None else Decimal(price)
    return ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=price, **values)


def parts(member):
    return ShopPart.objects.for_workshop(member.workshop)


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def page_of(shop):
    return reverse("suppliers:shop", kwargs={"key": shop.pk})


def add_address(key=None):
    return reverse("suppliers:add_part", kwargs={"key": key or uuid.uuid7()})


def card_address(name, part, key=None, query=""):
    keys = {"key": part.pk, "change_key": key or uuid.uuid7()}
    return reverse(f"suppliers:{name}", kwargs=keys) + query


def typed(shop, /, **values):
    """What Add a part sends, Office's, with the price left empty."""
    right = {
        "shop": str(shop.pk),
        "name": "Wiper blades",
        "ordered_for": "BMW X5",
        "quantity": "1",
        "shop_price": "",
        "ordered_on": ago(0).isoformat(),
        "received_on": ago(0).isoformat(),
    }
    return right | values


def card_of(part, **values):
    """What a part's card sends: each box, beside the value its card opened with."""
    opened = {
        "name": part.name,
        "ordered_for": part.ordered_for,
        "quantity": str(part.quantity),
        "shop_price": "" if part.shop_price is None else str(part.shop_price),
        "ordered_on": part.ordered_on.isoformat(),
        "received_on": part.received_on.isoformat() if part.received_on else "",
    }
    return {f"initial-{box}": value for box, value in opened.items()} | opened | values


def content(response):
    """The page itself, with no bar, menu or sidebar round it."""
    html = response.text
    return html[html.index('<main class="app-main">') : html.index("</main>")]


def part_of(html, start, end):
    """One part of a page, from its start to its own end."""
    begin = html.index(start)
    return html[begin : html.index(end, begin)]


def row_of(html, part):
    """A part's row as a person reads it: the words of each cell, without its icons."""
    row = part_of(html, f'<tr id="part-{part.pk}">', "</tr>")
    words = re.sub(r"<[^>]+>", "|", re.sub(r"<svg.*?</svg>", "", row, flags=re.DOTALL))
    return [cell for word in words.split("|") if (cell := word.strip())]


def card_in(html):
    """The part's card on a page."""
    end = html.index('id="asked-dialog"')
    begin = html.rindex("<dialog", 0, end)
    return html[begin : html.index("</dialog>", begin)]


def tag(html, start):
    """One tag of a page, like a box's, from its start to its end."""
    return part_of(html, start, ">")


# A shop's figures.


def test_shop_44_a_shops_page_shows_its_figures_for_all_time(client, office):
    shop = a_shop(office)
    a_part(shop, "12450", quantity=2, ordered_on=ago(700), received_on=None)
    a_part(shop, "0.50")
    a_part(shop, None)

    tiles = part_of(content(client.get(page_of(shop))), '<dl class="tiles">', "</dl>")

    assert re.findall(r"<dt>([^<]+)</dt>", tiles) == [
        "Items",
        "Total purchased",
        "Total paid",
        "To pay",
    ]
    assert '<dd class="num">3</dd>' in tiles
    assert tiles.count("&#8377; 24,900.50") == 2
    assert "tile--owed" in tiles


def test_shop_41_a_shop_with_nothing_to_pay_says_so(client, office):
    shop = a_shop(office)
    a_part(shop, "0")

    tiles = part_of(content(client.get(page_of(shop))), '<dl class="tiles">', "</dl>")

    assert "Nothing to pay</span>" in tiles
    assert "tile--done" in tiles
    assert "tile--owed" not in tiles


def test_shop_15_the_list_shows_what_is_to_pay_to_each_shop_and_to_all_of_them(client, office):
    bosch = a_shop(office)
    a_part(bosch, "11075", quantity=2)
    a_part(bosch, None)
    a_part(bosch, None)
    a_part(a_shop(office, "Euro Spares"), "8400", ordered_on=ago(1), received_on=None)
    a_shop(office, "Kerala Lubes")

    html = content(client.get(LIST))

    head = part_of(html, '<dl class="tiles">', "</dl>")
    assert "&#8377; 30,550<" in head
    assert "to 2 shops" in head
    cards = re.findall(r'<article class="shop-card.*?</article>', html, flags=re.DOTALL)
    bosch, euro, lubes = cards
    assert "&#8377; 22,150</span>" in bosch
    assert "2 parts not priced" in bosch
    assert '<dt>Items</dt><dd class="num">3</dd>' in bosch
    assert "&#8377; 8,400</span>" in euro
    assert "not priced" not in euro
    assert "Nothing bought yet" in lubes
    assert "Nothing to pay</span>" in lubes


def test_shop_15_with_nothing_to_pay_to_any_shop_the_list_says_so(client, office):
    a_part(a_shop(office), None)

    head = part_of(content(client.get(LIST)), '<dl class="tiles">', "</dl>")

    assert "Nothing to pay</span>" in head
    assert "1 part not priced" in content(client.get(LIST))


def test_shop_17_the_list_has_a_button_to_parts_in_hand(client, office):
    assert f'<a class="btn" href="{HAND}" aria-label="Parts in hand">' in client.get(LIST).text


# The purchase history.


def test_shop_46_the_history_shows_each_part_with_its_price_and_its_amount(client, office):
    shop = a_shop(office)
    priced = a_part(
        shop, "1450", name="Spark plugs", quantity=4, ordered_for="Audi A4", ordered_on=ago(1)
    )
    coming = a_part(shop, None, name="Wiper blades", received_on=None)

    html = content(client.get(page_of(shop) + "?period=all_time"))

    assert row_of(html, coming) == ["1", "Wiper blades", "1", "On the way", "Not priced"]
    assert row_of(html, priced) == [
        "2",
        "Audi A4",
        "Spark plugs",
        "4",
        "1,450",
        "&#8377; 5,800",
        date_format(priced.received_on),
        "Not paid",
    ]
    assert 'title-count--card num">2</span>' in html
    # On a phone the row of Record a payment and this table swipe sideways, each with its bar.
    assert html.count("data-long-bar") == 2


def test_shop_28_the_switch_and_the_period_live_in_the_address_and_keep_each_other(client, office):
    shop = a_shop(office)
    a_part(shop)

    html = content(client.get(page_of(shop) + "?by=received&period=last_year"))

    switch = part_of(html, '<nav class="view-switch"', "</nav>")
    assert f'href="{page_of(shop)}?period=last_year">Ordered</a>' in switch
    received = f'href="{page_of(shop)}?period=last_year&amp;by=received" aria-current="true"'
    assert received in switch
    menu = part_of(html, 'id="history-period-menu"', "Custom range")
    assert f'href="{page_of(shop)}?period=this_month&amp;by=received"' in menu
    # Custom range's form keeps the switch too.
    assert '<input type="hidden" name="by" value="received">' in html


def test_shop_28_a_column_shows_the_day_the_history_is_not_seen_by(client, office):
    shop = a_shop(office)
    a_part(shop)

    def headings(query):
        head = part_of(content(client.get(page_of(shop) + query)), "<thead>", "</thead>")
        return re.findall(r"<th[^>]*>([^<]+)</th>", head)

    assert headings("")[-2:] == ["Received", "Status"]
    assert headings("?by=received")[-2:] == ["Ordered", "Status"]


@pytest.mark.parametrize("query", ["?by=shop&period=soon&page=x", "?by=&page=-2"])
def test_period_9_an_address_the_page_cannot_read_shows_what_it_opens_on(client, office, query):
    shop = a_shop(office)
    a_part(shop)

    history = client.get(page_of(shop) + query).context["history"]

    assert (history.asked.query, history.count) == ("", 1)


def test_shop_46_a_period_with_no_part_says_so_and_offers_all_time(client, office):
    shop = a_shop(office)
    a_part(shop)

    by_ordered = content(client.get(page_of(shop) + "?period=last_year"))
    by_received = content(client.get(page_of(shop) + "?period=last_year&by=received"))

    assert "No parts ordered last year." in by_ordered
    assert f'href="{page_of(shop)}?period=all_time"' in by_ordered
    assert "No parts received last year." in by_received
    assert f'href="{page_of(shop)}?period=all_time&amp;by=received">Show all time' in by_received


def test_a_shop_with_nothing_bought_has_no_history_and_no_period(client, office):
    html = content(client.get(page_of(a_shop(office))))

    assert "Nothing bought yet" in html
    assert "Purchase history" not in html
    assert 'class="period"' not in html


def test_shop_46_a_long_history_has_pages_that_keep_the_period(client, office):
    shop = a_shop(office)
    ShopPartFactory.create_batch(46, workshop=shop.workshop, shop=shop)

    first = content(client.get(page_of(shop) + "?period=all_time"))
    second = content(client.get(page_of(shop) + "?period=all_time&page=2"))

    assert "Page 1 of 2" in first
    assert f'list-pages__next" href="{page_of(shop)}?period=all_time&amp;page=2"' in first
    assert "list-pages__prev" not in first
    assert "Page 2 of 2" in second
    assert f'list-pages__prev" href="{page_of(shop)}?period=all_time"' in second


def test_shop_12_a_turned_off_shops_history_shows_with_no_pencil(client, office):
    shop = a_shop(office, is_active=False)
    part = a_part(shop, None)

    html = content(client.get(page_of(shop)))

    assert part.name in html
    assert "cell-edit" not in html


# Turn off.


def test_shop_10_turn_off_with_something_to_pay_says_how_much_and_changes_nothing(client, office):
    shop = a_shop(office)
    a_part(shop, "22150")
    address = reverse("suppliers:turn_off_shop", kwargs={"key": shop.pk})

    shown = content(client.get(page_of(shop)))
    refused = content(client.post(address))

    # The menu's row opens the answer. Sent by hand, or from an old page, the server gives it.
    assert 'data-dialog-open="still-to-pay"' in shown
    assert 'form="shop-turn"' not in shown
    words = "There is still 22,150 to pay to this shop. Pay it first, then turn it off."
    assert words in shown
    assert not tag(shown, 'id="still-to-pay"').endswith(" open")
    assert tag(refused, 'id="still-to-pay"').endswith(" open")
    assert words in refused
    shop.refresh_from_db()
    assert shop.is_active


def test_shop_10_with_nothing_to_pay_turn_off_asks_nothing(client, office):
    html = content(client.get(page_of(a_shop(office))))

    assert "still-to-pay" not in html
    assert 'form="shop-turn"' in html


# Parts in hand.


def test_shop_35_and_36_parts_in_hand_shows_each_shops_parts_and_the_total(client, office):
    shop = a_shop(office)
    priced = a_part(shop, "690", name="Oil filter", quantity=3, ordered_for="BMW 520d")
    a_part(shop, None, name="Horn")
    a_part(shop, None, name="Relay")

    html = content(client.get(HAND))

    assert "Total &#8377; 2,070" in html
    assert "2 not priced</span>." in html
    # In the page's head, and on the shop's card.
    assert html.count("3 parts</span>") == 2
    assert f'<a href="{page_of(shop)}">Bosch Kochi</a>' in html
    cells = row_of(html, priced)
    assert cells[:5] == ["Oil filter", "For BMW 520d", "3", "690", "&#8377; 2,070"]
    # On a phone the table swipes sideways, with a bar.
    assert html.count("data-long-bar") == 1


def test_shop_36_the_line_says_only_what_there_is(client, office):
    empty = content(client.get(HAND))
    assert "No parts in hand" in empty
    assert "Total" not in empty

    a_part(a_shop(office), "690")

    html = content(client.get(HAND))
    assert "Total &#8377; 690." in html
    assert "not priced" not in html
    assert "1 part</span>" in html


def test_shop_14_a_turned_off_shops_parts_still_show_marked_and_change_nothing(client, office):
    shop = a_shop(office, is_active=False)
    a_part(shop, None, name="Horn")

    card = part_of(content(client.get(HAND)), '<section class="panel"', "</section>")

    assert '<span class="badge">Turned off</span>' in card
    assert "Horn" in card
    assert "Turn the shop on first" in card
    assert "cell-edit" not in card


def test_shop_38_each_part_has_its_pencil_and_its_bin(client, office):
    part = a_part(a_shop(office), name="Horn")

    html = content(client.get(HAND))

    for word, address in (("Change", "change"), ("Delete", "delete")):
        link = tag(html, f'href="/shop-parts/{part.pk}/{address}/')
        assert f'aria-label="{word} Horn" data-card-link' in link


def test_shop_32_floors_page_holds_no_price_not_even_in_its_code(client, floor):
    shop = a_shop(floor)
    a_part(shop, "123456.78", name="Oil filter", quantity=2, ordered_for="BMW 520d")
    a_part(shop, None, name="Horn")

    response = client.get(HAND)
    html = response.text

    assert "Oil filter" in html
    assert "For BMW 520d" in html
    for marked in ("123456", "1,23,456", "246913", "2,46,913", "&#8377;", "₹"):
        assert marked not in html
    for word in ("Price", "price", "Amount", "Not priced", "Total"):
        assert word not in content(response), word
    # No door to a shop's page, no pencil, no bin, no sum, and not even the script behind them.
    for door in (LIST, "cell-edit", "/change/", "/delete/", "/shop-parts/sum/", "asked-card"):
        assert door not in html
    # What its page asks the server is only the names of a part, and how one is spelled (NAME-1).
    assert set(re.findall(r'hx-get="([^"]*)"', html)) == {
        "/shop-parts/names/",
        "/shop-parts/spelling/",
    }


# Add a part.


def test_shop_37_office_adds_a_part_and_comes_back_to_parts_in_hand(client, office):
    shop = a_shop(office)
    key = uuid.uuid7()

    response = client.post(add_address(key), typed(shop, shop_price="850"), follow=True)

    part = parts(office).get()
    assert (part.pk, part.shop, part.shop_price, part.typed_by) == (key, shop, 850, office.user)
    assert response.redirect_chain == [(HAND, 302)]
    assert "Wiper blades added to Bosch Kochi." in response.text
    assert "Inform the office" not in response.text
    # Nothing to fix, so the add card is closed again.
    assert '<details class="add-card">' in response.text


def test_shop_32_floor_adds_a_part_with_no_price_whatever_it_sends(client, floor):
    shop = a_shop(floor)

    response = client.post(add_address(), typed(shop, shop_price="850"), follow=True)

    assert parts(floor).get().shop_price is None
    assert "Wiper blades added. Inform the office after adding." in response.text


def test_shop_33_a_double_tap_adds_one_part_and_gets_the_same_answer(client, office):
    shop = a_shop(office)
    key = uuid.uuid7()
    client.post(add_address(key), typed(shop))

    repeat = client.post(add_address(key), typed(shop, name=" Wiper  blades "), follow=True)

    assert parts(office).count() == 1
    assert "Wiper blades added to Bosch Kochi." in repeat.text
    assert "already added" not in repeat.text


@pytest.mark.parametrize(
    ("changed", "words"),
    [
        (
            {"name": "Horn"},
            "This form already added Wiper blades, so Horn was not saved. Add Horn again.",
        ),
        (
            {"quantity": "4"},
            "This form already added Wiper blades, so what you changed in it was not saved.",
        ),
        (
            {"quantity": "four"},
            "This form already added Wiper blades, so what you changed in it was not saved.",
        ),
        # A price nobody can read is not an empty one.
        (
            {"shop_price": "2,950"},
            "This form already added Wiper blades, so what you changed in it was not saved.",
        ),
    ],
)
def test_shop_33_an_old_form_sent_again_says_what_was_not_saved(client, office, changed, words):
    shop = a_shop(office)
    key = uuid.uuid7()
    client.post(add_address(key), typed(shop))
    client.get(HAND)

    repeat = client.post(add_address(key), typed(shop, **changed), follow=True)

    part = parts(office).get()
    assert (part.name, part.quantity) == ("Wiper blades", 1)
    assert repeat.redirect_chain == [(HAND, 302)]
    assert words in repeat.text


def test_shop_33_an_old_form_sent_again_with_another_shop_is_never_answered_as_added(
    client, office
):
    key = uuid.uuid7()
    client.post(add_address(key), typed(a_shop(office)))
    client.get(HAND)

    repeat = client.post(add_address(key), typed(a_shop(office, "Kochi Spares")), follow=True)

    assert parts(office).get().shop.name == "Bosch Kochi"
    assert "so what you changed in it was not saved." in repeat.text


def test_shop_33_floor_sending_again_after_office_priced_the_part_gets_the_same_answer(
    client, floor
):
    shop = a_shop(floor)
    key = uuid.uuid7()
    client.post(add_address(key), typed(shop))
    parts(floor).update(shop_price=Decimal("850"))

    repeat = client.post(add_address(key), typed(shop), follow=True)

    assert "Wiper blades added." in repeat.text
    assert "already added" not in repeat.text


def test_shop_33_a_repeat_after_the_shop_was_turned_off_gets_the_same_answer(client, office):
    shop = a_shop(office)
    key = uuid.uuid7()
    client.post(add_address(key), typed(shop))
    Shop.objects.filter(pk=shop.pk).update(is_active=False)

    repeat = client.post(add_address(key), typed(shop), follow=True)

    assert "Wiper blades added to Bosch Kochi." in repeat.text
    assert "already added" not in repeat.text


def test_shop_33_a_form_whose_part_was_deleted_since_comes_again_under_a_new_key(client, office):
    shop = a_shop(office)
    key = uuid.uuid7()
    client.post(add_address(key), typed(shop))
    client.post(card_address("delete_part", parts(office).get()), {"reason": "Typed twice"})

    html = content(client.post(add_address(key), typed(shop, name="Horn")))

    assert "This form was used already, so nothing was saved. Check it, then save it again." in html
    assert 'value="Horn"' in tag(html, '<input type="text" name="name"')
    fresh = re.search(r'action="(/parts-in-hand/add/[^"]+)"', html)[1]
    assert fresh != add_address(key)
    client.post(fresh, typed(shop, name="Horn"))
    assert parts(office).get().name == "Horn"


def test_shop_37_a_refused_part_opens_the_card_again_with_why_under_the_row(client, office):
    shop = a_shop(office)
    key = uuid.uuid7()

    response = client.post(
        add_address(key), typed(shop, name="", quantity="two", shop_price="3400")
    )

    assert response.status_code == 200
    assert not parts(office).exists()
    card = part_of(content(response), '<details class="add-card"', "</details>")
    assert card.startswith('<details class="add-card" open>')
    assert '<p class="field__error" id="add-name_error">Part: Type the part.</p>' in card
    assert (
        '<p class="field__error" id="add-quantity_error">Quantity: Type the quantity in numbers, '
        "like 4 or 6.5.</p>" in card
    )
    # The first box with an error takes the keyboard, and a screen reader hears why.
    name = tag(card, '<input type="text" name="name"')
    quantity = tag(card, '<input type="text" name="quantity"')
    assert " autofocus" in name
    assert 'aria-describedby="add-name_error add-name-mark"' in name
    assert " autofocus" not in quantity
    assert 'value="two"' in quantity
    assert 'value="3400"' in card
    assert f'<option value="{shop.pk}" selected>Bosch Kochi</option>' in card
    # The same key, so the next send is still the same new part.
    assert f'action="{add_address(key)}"' in card


def test_shop_14_a_shop_turned_off_while_the_form_was_open_is_refused_beside_its_box(
    client, office, monkeypatch
):
    # The form read the shop turned on, and then the service, which locks it, refused.
    shop = a_shop(office, is_active=False)
    with monkeypatch.context() as patch:
        patch.setattr(
            "apps.suppliers.forms.shops_to_choose",
            lambda workshop: Shop.objects.for_workshop(workshop),
        )
        response = client.post(add_address(), typed(shop))

    assert not parts(office).exists()
    assert "Shop: This shop can no longer be chosen. Choose another.</p>" in response.text


def test_shop_37_only_shops_turned_on_are_offered_and_with_none_the_card_says_so(client, office):
    a_shop(office, "Old Highway", is_active=False)

    html = content(client.get(HAND))

    assert "No spare shop is turned on, so there is none to choose." in html
    assert f'<a href="{LIST}">Open Spare shops</a>' in html
    assert "<select" not in html

    a_shop(office, "Euro Spares")

    html = content(client.get(HAND))
    assert "Euro Spares</option>" in html
    assert "Old Highway</option>" not in html


def test_shop_37_floor_with_no_shop_to_choose_is_told_to_ask_the_office(client, floor):
    html = content(client.get(HAND))

    assert "Ask the office to add one." in html
    assert LIST not in html


def test_sign_38_a_get_on_add_shows_parts_in_hand_with_its_card_open(client, office):
    a_shop(office)
    key = uuid.uuid7()

    html = content(client.get(add_address(key)))

    assert '<details class="add-card" open>' in html
    assert f'action="{add_address(key)}"' in html
    assert "field__error" not in html


def test_sign_38_a_get_on_a_key_already_saved_goes_to_parts_in_hand(client, office):
    part = a_part(a_shop(office))

    assert client.get(add_address(part.pk)).url == HAND


# A part's card.


def test_shop_38_the_pencil_opens_the_card_alone_for_htmx_and_with_its_page_with_no_script(
    client, office
):
    part = a_part(a_shop(office), "4200", name="Shock absorber", quantity=2)
    address = card_address("change_part", part)

    alone = client.get(address, headers=FROM_HTMX).text
    whole = client.get(address).text

    assert alone.strip().startswith("<dialog")
    assert not tag(alone, "<dialog").endswith(" open")
    assert "<h1" in whole
    assert tag(card_in(whole), "<dialog").endswith(" open")
    for card in (card_in(alone), card_in(whole)):
        assert "From <strong>Bosch Kochi</strong>." in card
        assert f'action="{address}"' in card
        assert "2 x 4,200 = &#8377; 8,400</p>" in card
        assert 'name="initial-shop_price" value="4200"' in card
        assert "Why does the amount change?" in card
        assert "Delete this part" in card


def test_shop_29_only_the_price_has_a_rupee_sign_whatever_page_is_behind_the_card(client, office):
    """A shop's page holds figures of its own, which once gave every box on it the sign."""
    part = a_part(a_shop(office), "850")
    from_the_shop = card_address("change_part", part, query=f"?back={part.shop_id}")
    answers = (
        client.get(from_the_shop, headers=FROM_HTMX),
        client.get(from_the_shop),
        client.get(card_address("change_part", part)),
    )

    for card in (card_in(answer.text) for answer in answers):
        assert card.count("figure-box__sign") == 1
        price = part_of(card, '<label class="figure-box" for="part-shop_price">', "</label>")
        assert "&#8377;" in price
        assert 'name="shop_price"' in price
    shops_page = content(client.get(page_of(part.shop)))
    assert "figure-box" not in part_of(shops_page, 'id="edit-shop"', "</dialog>")


def test_shop_22_the_price_says_per_unit_and_with_gst_wherever_it_is_typed(client, office):
    """Decided 2026-12-18: typed without its GST, what is to pay is less than the shop says. The
    line is told with its box to a person who cannot see it, on the part's card and on Add a part,
    whose row has no room for it."""
    card = client.get(card_address("change_part", a_part(a_shop(office))), headers=FROM_HTMX).text
    add = part_of(content(client.get(add_address())), '<details class="add-card"', "</details>")

    for html, box, line in (
        (card, "part-shop_price", "With GST, as you pay it."),
        (add, "add-shop_price", "Type the shop price with GST, as you pay it."),
    ):
        label = part_of(html, f'<label class="field__label" for="{box}">', "</label>")
        assert re.sub(r"<[^>]+>", "", label).split() == ["Shop", "price", "per", "unit"]
        assert html.count(f'id="{box}_helptext"') == 1
        assert f'id="{box}_helptext">{line}<' in html
        assert f'aria-describedby="{box}_helptext"' in tag(
            html, '<input type="text" name="shop_price"'
        )
        # It is the only price on the card, so nothing else says it.
        assert html.count("per unit</span>") == 1


def test_shop_22_a_refused_price_names_its_box_by_its_short_name(client, office):
    sent = typed(a_shop(office), shop_price="2,95")

    html = content(client.post(add_address(), sent))

    words = part_of(html, 'id="add-shop_price_error">', "</p>")
    assert words.endswith("Shop price: Type it in numbers, like 10600 or 10,600.50.")


def test_change_7_a_part_not_priced_yet_is_asked_no_reason(client, office):
    part = a_part(a_shop(office), None)

    card = client.get(card_address("change_part", part), headers=FROM_HTMX).text

    assert "Why does the amount change?" not in card
    assert "Not priced</p>" in card


@pytest.mark.parametrize("from_the_shop", [True, False])
def test_shop_38_a_save_comes_back_to_the_page_it_opened_over_at_the_parts_row(
    client, office, from_the_shop
):
    shop = a_shop(office)
    part = a_part(shop, None, name="Horn")
    query = f"?back={shop.pk}&period=all_time&by=received" if from_the_shop else ""

    response = client.post(
        card_address("change_part", part, query=query), card_of(part, shop_price="350")
    )

    part.refresh_from_db()
    assert part.shop_price == 350
    behind = f"{page_of(shop)}?period=all_time&by=received" if from_the_shop else HAND
    assert response.url == f"{behind}#part-{part.pk}"
    assert "Horn updated." in client.get(behind).text


def test_shop_38_a_part_whose_new_day_is_on_another_page_is_followed_there(client, office):
    shop = a_shop(office)
    for days in range(1, 47):
        a_part(shop, ordered_on=ago(days))
    part = a_part(shop, ordered_on=ago(0))
    address = card_address("change_part", part, query=f"?back={shop.pk}&period=all_time")

    response = client.post(address, card_of(part, ordered_on=ago(100).isoformat()))

    assert response.url == f"{page_of(shop)}?period=all_time&page=2#part-{part.pk}"
    assert f'<tr id="part-{part.pk}">' in client.get(response.url).text


def test_shop_33_back_to_a_card_that_was_saved_goes_to_the_parts_row(client, office):
    """Its key has kept its change, so it opens no card: the row's pencil has a new key."""
    part = a_part(a_shop(office), "4200")
    address = card_address("change_part", part)
    client.post(address, card_of(part, shop_price="4700", reason="Typed wrong"))

    assert client.get(address).url == f"{HAND}#part-{part.pk}"
    assert client.get(address, headers=FROM_HTMX)["HX-Redirect"] == f"{HAND}#part-{part.pk}"
    other = a_part(part.shop)
    key = Change.objects.get().pk
    assert client.get(card_address("change_part", other, key)).status_code == 404


def test_shop_33_another_price_from_a_saved_card_is_shown_again_with_a_new_key(client, office):
    part = a_part(a_shop(office), "4200")
    key = uuid.uuid7()
    address = card_address("change_part", part, key)
    client.post(address, card_of(part, shop_price="4700", reason="Typed wrong"))
    part.refresh_from_db()

    again = card_of(part, shop_price="4800", reason="Read it again")
    card = card_in(content(client.post(address, again)))

    assert "This part changed after the card opened." in card
    assert 'value="Read it again"' in card
    send_to = re.search(r'<form class="form-dialog__form" action="([^"]+)"', card).group(1)
    assert str(key) not in send_to
    client.post(send_to, again)
    part.refresh_from_db()
    assert (part.shop_price, Change.objects.count()) == (4800, 2)


def test_a_refusal_on_a_box_the_send_has_not_is_said_under_the_card(client, office):
    part = a_part(a_shop(office), "100000")
    address = card_address("change_part", part)
    sent = card_of(part, quantity="999999.99", reason="Sent by hand")
    del sent["shop_price"], sent["initial-shop_price"]

    response = client.post(address, sent)

    assert response.status_code == 200
    assert "This part changed after the card opened." in card_in(response.text)


def test_shop_33_an_old_card_with_a_box_put_back_after_its_first_price_is_shown_again(
    client, office
):
    # A first price keeps no change, so nothing says that this card was saved.
    part = a_part(a_shop(office), None, name="Horn")
    address = card_address("change_part", part)
    sent = card_of(part, shop_price="240", name="Horn, left")
    client.get(client.post(address, sent).url)

    for back in ({"shop_price": ""}, {"name": "Horn"}):
        response = client.post(address, sent | back)
        assert "This part changed after the card opened." in card_in(response.text)

    part.refresh_from_db()
    assert (part.name, part.shop_price) == ("Horn, left", 240)


@pytest.mark.parametrize(
    "again",
    [{"reason": "Read it again"}, {"shop_price": "690"}, {"shop_price": "690", "name": "Z"}],
)
def test_shop_33_a_saved_card_with_another_reason_or_its_price_put_back_is_shown_again(
    client, office, again
):
    part = a_part(a_shop(office), "690", name="Horn")
    address = card_address("change_part", part)
    sent = card_of(part, shop_price="700", reason="The bill says so")
    client.get(client.post(address, sent).url)

    response = client.post(address, sent | again)

    card = card_in(response.text)
    assert "This part changed after the card opened." in card
    assert f'action="{address}"' not in card
    part.refresh_from_db()
    assert (part.shop_price, part.name) == (700, "Horn")


def test_shop_38_the_pencils_on_a_shops_page_name_it_with_its_period_and_the_page_that_shows(
    client, office
):
    shop = a_shop(office)
    part = a_part(shop)

    # Page 9 is past the end, so the page that really shows is the first.
    html = content(client.get(page_of(shop) + "?by=received&period=all_time&page=9"))

    address = re.search(rf'hx-get="(/shop-parts/{part.pk}/change/[^"]+)"', html)[1]
    assert address.endswith(f"?back={shop.pk}&amp;period=all_time&amp;by=received")
    # The same address works with no script.
    assert f'href="{address}"' in html


@pytest.mark.parametrize("back", ["", "?back=soon", f"?back={uuid.uuid7()}", "?back=//evil.test"])
def test_shop_38_a_card_from_nowhere_goes_back_to_parts_in_hand(client, office, back):
    part = a_part(a_shop(office))

    response = client.post(card_address("change_part", part, query=back), card_of(part, name="A"))

    assert response.url == f"{HAND}#part-{part.pk}"


def test_shop_38_another_workshops_shop_is_never_gone_back_to(client, office):
    part = a_part(a_shop(office))
    theirs = ShopFactory(name="Theirs")

    html = client.get(card_address("change_part", part, query=f"?back={theirs.pk}")).text

    assert "Parts in hand</h1>" in html
    assert "Theirs" not in html


def test_shop_30_a_new_amount_with_no_reason_opens_the_card_again_asking_for_it(client, office):
    part = a_part(a_shop(office), "4200")
    key = uuid.uuid7()

    response = client.post(
        card_address("change_part", part, key), card_of(part, shop_price="4700", name="Typed")
    )

    card = card_in(content(response))
    assert 'id="part-reason_error">Type why the amount changes.</p>' in card
    assert " autofocus" in tag(card, '<input type="text" name="reason"')
    assert 'value="4700"' in tag(card, '<input type="text" name="shop_price"')
    assert 'value="4200' in tag(card, '<input type="hidden" name="initial-shop_price"')
    assert 'value="Typed"' in card
    # The same key, so the next send is still the same change.
    assert f'action="{card_address("change_part", part, key)}"' in card
    part.refresh_from_db()
    assert part.shop_price == 4200


def test_shop_30_a_change_with_its_reason_is_kept_once_for_a_double_tap(client, office):
    part = a_part(a_shop(office), "4200", name="Shock absorber")
    address = card_address("change_part", part)
    send = card_of(part, shop_price="4700", reason="The shop's bill says so")

    client.post(address, send)
    repeat = client.post(address, send, follow=True)

    change = Change.objects.get()
    assert (change.reason, change.by) == ("The shop's bill says so", office.user)
    assert "Shock absorber updated." in repeat.text
    assert "This part changed after" not in repeat.text


def test_shop_82_a_price_someone_else_changed_first_is_shown_again_as_it_is_now(client, office):
    part = a_part(a_shop(office), "4200")
    opened = card_of(part, shop_price="4500", reason="Read it wrong", name="Typed too")
    parts(office).update(shop_price=Decimal("4700"))

    card = card_in(content(client.post(card_address("change_part", part), opened)))

    assert "This part changed after the card opened." in card
    assert 'value="4700"' in tag(card, '<input type="text" name="shop_price"')
    assert 'value="4700"' in tag(card, '<input type="hidden" name="initial-shop_price"')
    assert 'value="Read it wrong"' in card
    assert "Typed too" not in card
    part.refresh_from_db()
    assert (part.shop_price, Change.objects.count()) == (4700, 0)


def test_shop_82_a_card_changes_only_what_its_person_changed(client, office):
    part = a_part(a_shop(office), None, name="Wiper")
    opened = card_of(part, ordered_for="Audi Q7")
    parts(office).update(name="Wiper blades")

    client.post(card_address("change_part", part), opened)

    part.refresh_from_db()
    assert (part.name, part.ordered_for) == ("Wiper blades", "Audi Q7")


def test_shop_82_a_save_that_changed_nothing_says_so_and_goes_back_to_the_row(client, office):
    part = a_part(a_shop(office))

    response = client.post(card_address("change_part", part), card_of(part))

    assert response.url.endswith(f"#part-{part.pk}")
    assert "Nothing changed, so nothing was saved." in client.get(HAND).text


def test_shop_29_a_card_never_changes_the_parts_shop(client, office):
    shop, other = a_shop(office), a_shop(office, "Euro Spares")
    part = a_part(shop, None)

    client.post(card_address("change_part", part), card_of(part, shop=str(other.pk), name="Horn"))

    part.refresh_from_db()
    assert (part.shop, part.name) == (shop, "Horn")


def test_shop_26_wrong_days_are_refused_beside_their_boxes(client, office):
    part = a_part(a_shop(office), None)

    response = client.post(
        card_address("change_part", part),
        card_of(part, ordered_on=ago(1).isoformat(), received_on=ago(3).isoformat()),
    )

    assert 'id="part-received_on_error">Received is before Ordered.' in response.text


# Delete.


def test_shop_31_the_bins_card_says_what_goes_and_what_will_then_be_to_pay(client, office):
    shop = a_shop(office)
    a_part(shop, "500")
    priced = a_part(shop, "690", name="Oil filter", quantity=3)
    not_priced = a_part(shop, None, name="Horn")
    free = a_part(shop, "0", name="Bulb")

    def words(part):
        html = client.get(card_address("delete_part", part), headers=FROM_HTMX).text
        return part_of(html, '<p class="confirm__text">', "</p>")

    assert "Oil filter: 3 x 690, ordered" in words(priced)
    assert "What is to pay to Bosch Kochi will then be 500." in words(priced)
    assert "Horn: quantity 1, not priced, ordered" in words(not_priced)
    assert "Bulb: quantity 1, free, ordered" in words(free)
    for part in (not_priced, free):
        assert "What is to pay stays the same." in words(part)


def test_shop_31_a_delete_is_kept_and_goes_back_to_its_page(client, office):
    shop = a_shop(office)
    part = a_part(shop, "690", name="Oil filter")
    query = f"?back={shop.pk}&period=all_time"

    response = client.post(
        card_address("delete_part", part, query=query), {"reason": "Given back"}, follow=True
    )

    assert not parts(office).exists()
    assert Change.objects.get().deleted
    assert response.redirect_chain == [(f"{page_of(shop)}?period=all_time", 302)]
    assert "Deleted, and kept in the change history: Oil filter, Bosch Kochi." in response.text


def test_shop_31_a_delete_with_no_reason_asks_again(client, office):
    part = a_part(a_shop(office))
    key = uuid.uuid7()

    response = client.post(card_address("delete_part", part, key), {"reason": " "})

    card = card_in(content(response))
    assert 'id="delete-reason_error">Type why this part is deleted.</p>' in card
    assert f'action="{card_address("delete_part", part, key)}"' in card
    assert parts(office).get() == part


def test_shop_33_a_delete_sent_twice_gets_the_same_answer(client, office):
    part = a_part(a_shop(office), name="Horn")
    address = card_address("delete_part", part)
    client.post(address, {"reason": "Given back"})
    client.get(HAND)

    repeat = client.post(address, {"reason": "Given back"}, follow=True)

    assert Change.objects.count() == 1
    assert "Deleted, and kept in the change history: Horn, Bosch Kochi." in repeat.text


# A card that is out of date.


@pytest.mark.parametrize("from_htmx", [True, False])
@pytest.mark.parametrize("name", ["change_part", "delete_part"])
def test_shop_82_a_card_asked_for_after_its_part_was_deleted_says_who_and_when(
    client, office, name, from_htmx
):
    part = a_part(a_shop(office), name="Horn")
    client.post(card_address("delete_part", part), {"reason": "Given back"})
    client.get(HAND)

    response = client.get(card_address(name, part), headers=FROM_HTMX if from_htmx else None)

    # htmx sends the whole page there, never a part of it.
    where = response.headers["HX-Redirect"] if from_htmx else response.url
    assert where == HAND
    who = office.user.shown_name()
    assert f"Horn, Bosch Kochi is deleted already, by {who} on" in client.get(HAND).text


@pytest.mark.parametrize("name", ["change_part", "delete_part"])
def test_shop_82_a_card_sent_after_its_part_was_deleted_saves_nothing_and_says_so(
    client, office, name
):
    part = a_part(a_shop(office), name="Horn")
    send = card_of(part, shop_price="5", reason="Late")
    client.post(card_address("delete_part", part), {"reason": "Given back"})
    client.get(HAND)

    page = client.post(card_address(name, part), send, follow=True).text

    assert "Horn, Bosch Kochi was deleted by" in page
    assert ", so nothing was saved." in page
    assert Change.objects.count() == 1


def test_shop_82_a_part_deleted_while_its_save_was_on_its_way_says_the_same(
    client, office, monkeypatch
):
    # The page read the part, and then the service, which locks it, found it gone.
    part = a_part(a_shop(office), None, name="Horn")
    send = card_of(part, shop_price="5")
    client.post(card_address("delete_part", part), {"reason": "Given back"})
    client.get(HAND)
    with monkeypatch.context() as patch:
        patch.setattr("apps.suppliers.views.saved_part", lambda *asked: part)
        response = client.post(card_address("change_part", part), send)

    assert response.url == HAND
    assert "was deleted by" in client.get(HAND).text


@pytest.mark.parametrize("name", ["change_part", "delete_part"])
def test_shop_12_a_card_of_a_turned_off_shop_saves_nothing_and_says_so(client, office, name):
    shop = a_shop(office, "Old Highway", is_active=False)
    part = a_part(shop, None, name="Horn")
    address = card_address(name, part, query=f"?back={shop.pk}")

    asked = client.get(address, follow=True)
    sent = client.post(address, card_of(part, name="Changed", reason="Late"), follow=True)

    assert asked.redirect_chain == [(page_of(shop), 302)]
    assert "Old Highway is turned off. Turn it on first" in asked.text
    assert "Nothing was saved, because Old Highway is turned off." in sent.text
    assert parts(office).get().name == "Horn"


# The sum.


@pytest.mark.parametrize(
    ("quantity", "price", "words"),
    [
        ("4", "3400", "4 x 3,400 = &#8377; 13,600"),
        ("6.5", "850.25", "6.5 x 850.25 = &#8377; 5,526.63"),
        ("1", "0", "1 x 0 = &#8377; 0"),
        ("4", "", "Not priced"),
        ("999999", "99999999", "This quantity and price come to too much. Check both."),
        ("four", "3400", ""),
        # As a bill prints them, and a comma that groups nothing (ADR-0047).
        ("4.000", "3,400", "4 x 3,400 = &#8377; 13,600"),
        ("4", "34,00", ""),
        ("", "3400", ""),
    ],
)
def test_shop_24_the_sum_is_the_servers_as_it_is_typed(client, office, quantity, price, words):
    answer = client.get("/shop-parts/sum/", {"quantity": quantity, "shop_price": price})

    assert answer.text == words


def test_shop_24_an_ask_with_no_price_at_all_answers_nothing(client, office):
    assert client.get("/shop-parts/sum/", {"quantity": "4"}).text == ""


# What each role is offered.


def test_shop_78_a_read_only_role_sees_the_money_with_nothing_that_saves(
    client, office, monkeypatch
):
    for permission in ("save_shop", "save_shop_price", "save_part_in_hand", "pay_shop"):
        monkeypatch.setitem(PERMISSIONS, f"suppliers.{permission}", frozenset({Role.OWNER}))
    shop = a_shop(office)
    part = a_part(shop, "690")

    for page in (LIST, page_of(shop), HAND):
        html = content(client.get(page))
        assert "690" in html
        # The period's Custom range only shows, so it is no form that saves.
        assert 'method="post"' not in html
        assert "cell-edit" not in html
        assert "Add a part" not in html
    assert client.post(add_address(), typed(shop)).status_code == 403
    assert client.post(card_address("change_part", part), card_of(part)).status_code == 403
    assert client.post(card_address("delete_part", part), {"reason": "X"}).status_code == 403


def test_shop_79_office_with_no_shop_prices_gets_floors_page_and_floors_form(
    client, office, monkeypatch
):
    # As What Office sees will let an owner make it.
    for permission in ("see_shops", "save_shop", "save_shop_price"):
        monkeypatch.setitem(PERMISSIONS, f"suppliers.{permission}", frozenset({Role.OWNER}))
    shop = a_shop(office)
    a_part(shop, "98765.25")

    html = content(client.get(HAND))
    client.post(add_address(), typed(shop, name="Horn", shop_price="5"))

    # Too many figures for a key in an address to hold them by luck.
    assert "98765" not in html and "98,765" not in html
    assert "shop_price" not in html
    assert parts(office).get(name="Horn").shop_price is None


def test_words_a_person_typed_can_never_write_into_a_page(client, office):
    wild = '"><script>alert(1)</script>'
    shop = a_shop(office, wild)
    part = a_part(shop, "5", name=wild, ordered_for=wild)

    pages = [LIST, HAND, page_of(shop)]
    pages += [card_address(name, part) for name in ("change_part", "delete_part")]
    for page in pages:
        assert "<script>alert" not in client.get(page).text
