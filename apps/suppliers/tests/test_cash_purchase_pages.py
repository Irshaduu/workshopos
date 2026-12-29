"""The wiring of Cash purchase (docs/rules/shops.md, SHOP-66 to SHOP-71): its place on the Spare
shops list, its page, and Paid by on Add a part and on a part's card. The rules themselves are
tested in test_cash_purchase.py. Who may open each page: tests/test_permissions.py. Paid by as a
price is typed, in a real browser: tests/e2e/test_spare_shops.py."""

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
from apps.core.tests.page_reader import FormReader, notices_of
from apps.suppliers.models import Shop, ShopPart, ShopPayment
from apps.suppliers.services import add_cash_purchase
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory, ShopPaymentFactory

pytestmark = pytest.mark.django_db

LIST = "/spare-shops/"
HAND = "/parts-in-hand/"
MAKE = "/spare-shops/cash-purchase/"
FROM_HTMX = {"HX-Request": "true"}
HELP = "For parts paid on the spot at any shop. A part with a price is paid when it is saved."


def signed_in(client, role, **more):
    member = MembershipFactory(role=role, **more)
    client.force_login(member.user)
    return member


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


@pytest.fixture
def cash(office):
    return add_cash_purchase(office.workshop)


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def day(days):
    return date_format(ago(days))


def a_part(shop, price="180", **values):
    price = None if price is None else Decimal(price)
    return ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=price, **values)


def page_of(shop):
    return reverse("suppliers:shop", kwargs={"key": shop.pk})


def add_address(key=None):
    return reverse("suppliers:add_part", kwargs={"key": key or uuid.uuid7()})


def card_address(name, record, key=None):
    return reverse(
        f"suppliers:{name}", kwargs={"key": record.pk, "change_key": key or uuid.uuid7()}
    )


def typed(shop, /, **values):
    """What Add a part sends once the workshop has Cash purchase, with the price left empty."""
    right = {
        "shop": str(shop.pk),
        "name": "Headlight bulb",
        "ordered_for": "",
        "quantity": "1",
        "shop_price": "",
        "method": "cash",
        "ordered_on": ago(0).isoformat(),
        "received_on": ago(0).isoformat(),
    }
    return right | values


def content(response):
    """The page itself, with no bar, menu or sidebar round it."""
    html = response.text
    return html[html.index('<main class="app-main">') : html.index("</main>")]


def part_of(html, start, end):
    """One part of a page, from its start to its own end."""
    begin = html.index(start)
    return html[begin : html.index(end, begin)]


def words_of(html):
    """What a part of a page says, as a person reads it, without its icons."""
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL))
    return " ".join(plain.replace("&#8377;", "Rs").replace("&#x27;", "'").split())


def card_in(html):
    """The card that was asked for, on a page or alone."""
    end = html.index('id="asked-dialog"')
    begin = html.rindex("<dialog", 0, end)
    return html[begin : html.index("</dialog>", begin)]


def sent_by(html):
    """What a part's card would send as it came."""
    reader = FormReader("card")
    reader.feed(card_in(html).replace("<form ", '<form id="card" ', 1))
    return reader.sent


# The list.


def test_shop_68_one_tap_on_the_list_makes_it_and_opens_its_page(client, office):
    ShopFactory(workshop=office.workshop, name="Kochi Spares")
    offered = words_of(part_of(content(client.get(LIST)), "shops-word", "</section>"))
    assert offered.endswith(f"Paid on the spot Cash purchase {HELP} Add Cash purchase")

    made = client.post(MAKE)

    cash = Shop.objects.get(is_cash_purchase=True)
    assert (made.url, notices_of(made)) == (page_of(cash), ["Cash purchase added."])
    client.get(made.url)
    again = client.post(MAKE)
    assert (again.url, notices_of(again)) == (made.url, ["Cash purchase added."])
    assert "Add Cash purchase" not in client.get(LIST).text


def test_sign_38_a_get_on_its_address_shows_the_list_and_makes_nothing(client, office):
    response = client.get(MAKE)

    assert response.status_code == 200
    assert "Add Cash purchase" in content(response)
    assert not Shop.objects.exists()


def test_shop_17_it_stands_under_paid_on_the_spot_after_the_shops(client, office, cash):
    ShopFactory(workshop=office.workshop, name="Kochi Spares")
    ShopFactory(workshop=office.workshop, name="Old Highway", is_active=False)
    a_part(cash, "180")
    a_part(cash, None)
    ShopPaymentFactory(workshop=cash.workshop, shop=cash, amount=Decimal("180"))

    html = content(client.get(LIST))

    # It is no shop of theirs, so it is in no count of them.
    assert "1 shop" in words_of(part_of(html, "top-block__count", "</p>"))
    assert html.index("Kochi Spares") < html.index("Paid on the spot") < html.index("Old Highway")
    shown = words_of(part_of(html, f'<a href="{page_of(cash)}"', "</article>"))
    assert shown == (
        f"Cash purchase {HELP} 1 part not priced Nothing to pay Purchased Rs 180 Paid Rs 180 "
        "Items 2"
    )


def test_shop_68_a_workshop_with_no_shop_yet_is_offered_it_too(client, office):
    html = content(client.get(LIST))

    assert "No spare shops yet" in html
    assert "Add Cash purchase" in html


# Its page.


def test_shop_67_its_page_has_its_line_of_help_and_nothing_that_changes_it(client, office, cash):
    a_part(cash, "180")

    html = content(client.get(page_of(cash)))

    head = words_of(part_of(html, '<section class="top-block"', '<dl class="tiles"'))
    assert head.endswith(f"Cash purchase {HELP} Payments (0)")
    for gone in ("Edit shop", "Turn off", "card-menu", "edit-shop", "shop-turn"):
        assert gone not in html


def test_shop_71_its_page_has_no_record_a_payment_and_its_address_is_not_found(
    client, office, cash
):
    address = reverse("suppliers:pay_shop", kwargs={"key": cash.pk, "new_key": uuid.uuid7()})

    assert "Record a payment" not in content(client.get(page_of(cash)))
    assert client.get(address).status_code == 404
    assert client.post(address, {"amount": "5"}).status_code == 404


def test_shop_67_its_page_says_where_a_part_is_added_while_it_has_none(client, office, cash):
    empty = part_of(content(client.get(page_of(cash))), '<div class="empty">', "</div>")

    assert words_of(empty) == (
        "Nothing bought yet The parts bought from this shop will show here. Add one on Parts in "
        "hand. Parts in hand"
    )
    assert f'href="{HAND}"' in empty


@pytest.mark.parametrize("name", ["edit_shop", "turn_off_shop", "turn_on_shop"])
def test_shop_67_edit_and_turn_off_do_not_exist_for_it(client, office, cash, name):
    address = reverse(f"suppliers:{name}", kwargs={"key": cash.pk})

    assert client.get(address).status_code == 404
    assert client.post(address, {"name": "Other"}).status_code == 404
    cash.refresh_from_db()
    assert (cash.name, cash.is_active) == ("Cash purchase", True)


def test_shop_67_new_shop_refuses_its_name_beside_the_box(client, office):
    address = reverse("suppliers:new_shop", kwargs={"key": uuid.uuid7()})

    html = client.post(address, {"name": "cash purchase", "phone": "", "address": ""}).text

    assert words_of(part_of(html, 'id="id_name_error"', "</p>")).endswith(
        "Cash purchase is the name of a ready-made shop, for what is paid on the spot. "
        "Give this shop another name."
    )
    assert not Shop.objects.exists()


# Add a part.


def test_shop_69_add_a_part_offers_it_last_and_asks_how_the_part_was_paid(client, office, cash):
    ShopFactory(workshop=office.workshop, name="Star Spares")

    html = content(client.get(HAND))

    shops = words_of(part_of(html, 'id="add-shop"', "</select>"))
    assert shops.endswith("Choose Star Spares Cash purchase, paid on the spot")
    # The mark that the page's script shows Paid by for.
    assert re.findall(r"<option([^>]*)>Cash purchase", html) == [
        f' value="{cash.pk}" data-paid-on-the-spot'
    ]
    asked = part_of(html, "data-paid-by", "</select>")
    assert words_of(asked).endswith("Paid by Cash UPI Card Bank transfer")
    assert '<option value="cash" selected>' in asked
    assert "At Cash purchase, a part with a price is saved as paid." in html


def test_shop_69_paid_by_is_only_for_a_role_that_prices_where_there_is_cash_purchase(client):
    office = signed_in(client, Role.OFFICE)
    ShopFactory(workshop=office.workshop)
    assert "data-paid-by" not in content(client.get(HAND))

    add_cash_purchase(office.workshop)
    assert "data-paid-by" in content(client.get(HAND))

    signed_in(client, Role.FLOOR, workshop=office.workshop)
    floors = content(client.get(HAND))
    assert "Cash purchase, paid on the spot" in floors
    assert "data-paid-by" not in floors
    assert "saved as paid" not in floors


def test_shop_69_a_part_added_there_is_paid_and_the_page_says_so(client, office, cash):
    key = uuid.uuid7()
    sent = typed(cash, shop_price="180", method="upi", ordered_on=ago(2).isoformat())

    first = client.post(add_address(key), sent)
    words = notices_of(first)
    client.get(first.url)
    again = client.post(add_address(key), sent)

    payment = ShopPayment.objects.get()
    assert (payment.pk, payment.amount, payment.method) == (key, 180, "upi")
    assert words == [
        f"Headlight bulb added to Cash purchase, and its payment of 180 saved, dated {day(2)}."
    ]
    # A double tap gets the same answer.
    assert (again.url, notices_of(again)) == (first.url, words) == (HAND, words)


def test_shop_69_a_part_added_there_with_no_price_says_nothing_of_a_payment(client, office, cash):
    added = client.post(add_address(), typed(cash))

    assert notices_of(added) == ["Headlight bulb added to Cash purchase."]
    assert not ShopPayment.objects.exists()


def test_shop_69_a_form_opened_before_there_was_cash_purchase_pays_in_cash(client, office, cash):
    sent = typed(cash, shop_price="180")
    del sent["method"]

    client.post(add_address(), sent)

    assert ShopPayment.objects.get().method == "cash"


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FLOOR])
def test_shop_70_an_old_day_there_is_refused_beside_ordered_with_no_price_too(client, cash, role):
    # Its day is the payment's day, whoever types the price later.
    signed_in(client, role, workshop=cash.workshop)
    sent = typed(cash, ordered_on=ago(4).isoformat())
    if role == Role.FLOOR:
        del sent["shop_price"], sent["method"]

    html = content(client.post(add_address(), sent))

    assert "Ordered: Office can date money only up to 3 days back" in html
    assert not ShopPart.objects.exists()


def test_shop_70_office_never_passes_the_limit_by_moving_the_day_first(client, office, cash):
    owner = MembershipFactory(owner=True, workshop=cash.workshop)
    part = a_part(cash, None, typed_by=owner.user, received_on=None)
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"ordered_on": ago(200).isoformat()}

    card = card_in(client.post(address, sent).text)

    assert "Office can date money only up to 3 days back" in card
    part.refresh_from_db()
    assert part.ordered_on == ago(0)


def test_shop_69_a_used_form_with_another_way_to_pay_is_never_answered_as_saved(
    client, office, cash
):
    key = uuid.uuid7()
    sent = typed(cash, shop_price="180")
    client.get(client.post(add_address(key), sent).url)

    other = client.post(add_address(key), sent | {"method": "upi"})

    assert notices_of(other) == [
        "This form already added Headlight bulb, so what you changed in it was not saved."
    ]
    assert ShopPayment.objects.get().method == "cash"


def test_shop_32_floors_repeat_after_office_priced_the_part_never_reads_its_price(client, cash):
    # Floor changed nothing, so it is told what it was told the first time, with no amount in it.
    signed_in(client, Role.FLOOR, workshop=cash.workshop)
    key = uuid.uuid7()
    sent = typed(cash)
    del sent["shop_price"], sent["method"]
    first = client.post(add_address(key), sent)
    words = notices_of(first)
    client.get(first.url)
    part = ShopPart.objects.get()
    ShopPart.objects.update(shop_price=Decimal("180"))
    ShopPaymentFactory(workshop=cash.workshop, shop=cash, part=part, amount=Decimal("180"))

    again = client.post(add_address(key), sent)

    assert words == ["Headlight bulb added. Inform the office after adding."]
    assert (again.url, notices_of(again)) == (first.url, words)


def test_shop_69_at_another_shop_the_way_to_pay_means_nothing(client, office, cash):
    shop = ShopFactory(workshop=office.workshop, name="Star Spares")
    key = uuid.uuid7()

    client.get(client.post(add_address(key), typed(shop, shop_price="180")).url)
    again = client.post(add_address(key), typed(shop, shop_price="180", method="upi"))

    assert notices_of(again) == ["Headlight bulb added to Star Spares."]
    assert not ShopPayment.objects.exists()


def test_shop_70_a_day_office_may_not_date_money_on_is_refused_beside_ordered(client, office, cash):
    sent = typed(cash, shop_price="180", ordered_on=ago(4).isoformat())

    html = content(client.post(add_address(), sent))

    wrong = words_of(part_of(html, '<p class="field__error" id="add-ordered_on_error">', "</p>"))
    assert wrong == (
        f"Ordered: Office can date money only up to 3 days back: {day(3)} at the earliest. Ask an "
        "owner to record an older one."
    )
    assert not ShopPart.objects.exists()


# A part's card.


def test_shop_69_the_card_of_a_part_not_priced_there_asks_how_it_was_paid(client, office, cash):
    part = a_part(cash, None)

    card = card_in(client.get(card_address("change_part", part), headers=FROM_HTMX).text)

    asked = words_of(part_of(card, "data-paid-by", "</p>"))
    assert asked.endswith(
        "Paid by Cash UPI Card Bank transfer Saved as paid on the day it was ordered."
    )


@pytest.mark.parametrize("price", ["0", "180"])
def test_shop_69_only_a_part_there_is_asked_how_it_is_paid(client, office, cash, price):
    # A free part too, because a price typed later pays it, and a paid one, to put it right.
    there, elsewhere = a_part(cash, price), a_part(ShopFactory(workshop=office.workshop), price)
    if price == "180":
        ShopPaymentFactory(workshop=cash.workshop, shop=cash, part=there, amount=Decimal("180"))

    cards = [
        card_in(client.get(card_address("change_part", part), headers=FROM_HTMX).text)
        for part in (there, elsewhere)
    ]

    assert ["data-paid-by" in card for card in cards] == [True, False]


def paid_part(cash, price="180", hours=1, **values):
    """A part paid on the spot, whose price was typed this many hours ago."""
    part = a_part(cash, price, **values)
    ShopPaymentFactory(
        workshop=cash.workshop,
        shop=cash,
        part=part,
        amount=Decimal(price),
        paid_on=part.ordered_on,
        method="upi",
        typed_at=timezone.now() - timedelta(hours=hours),
    )
    return part


def test_shop_71_the_card_of_a_paid_part_says_its_payment_and_that_it_follows(client, office, cash):
    part = paid_part(cash, ordered_on=ago(2))

    html = client.get(card_address("change_part", part), headers=FROM_HTMX).text

    card = card_in(html)
    assert words_of(part_of(card, '<p class="form-fixed">', "</p>")) == (
        f"From Cash purchase , paid 180 by UPI on {day(2)}. A new price changes what was paid. "
        "Wrong shop or day? Delete it, then add it again."
    )
    assert "Why does it change?" in card
    assert words_of(part_of(card, 'id="part-reason_helptext"', "</p>")).endswith(
        "Kept in the change history, with what was paid before and after."
    )
    # Its day has no box, as its shop has none (SHOP-29). Paid by shows how it was paid.
    sent = sent_by(html)
    assert sent.keys() >= {"name", "quantity", "shop_price", "received_on", "reason"}
    assert "ordered_on" not in sent
    assert (sent["method"], sent["initial-method"]) == ("upi", "upi")


def test_shop_71_a_wrong_way_to_pay_is_put_right_on_the_card_and_kept_with_why(
    client, office, cash
):
    # Priced today, on a day Office could no longer date money: a delete would be a dead end.
    part = paid_part(cash, name="Headlight bulb", ordered_on=ago(10))
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"method": "cash"}

    refused = card_in(client.post(address, sent).text)
    assert "Type why it changes." in refused
    saved = client.post(address, sent | {"reason": "It was cash"})

    words = ["Headlight bulb updated, and its payment is now 180 by Cash."]
    assert notices_of(saved) == words
    client.get(saved.url)
    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.method, payment.paid_on) == (180, "cash", ago(10))
    kept = Change.objects.get()
    assert kept.reason == "It was cash"
    assert [(one["figure"], one["before"], one["after"]) for one in kept.figures] == [
        ("upi", "180.00", None),
        ("cash", None, "180.00"),
    ]
    # A second tap gets the same answer, and another way typed on the old page is never "saved".
    again = client.post(address, sent | {"reason": "It was cash"})
    assert notices_of(again) == words
    client.get(again.url)
    other = client.post(address, sent | {"reason": "It was cash", "method": "card"})
    assert "This part changed after the card opened." in card_in(other.text)
    assert ShopPayment.objects.get().method == "cash"


def test_shop_26_received_before_the_day_of_a_paid_part_is_refused_beside_its_box(
    client, office, cash
):
    # Its card has no box for the ordered day, so only the service can tell.
    part = paid_part(cash, ordered_on=ago(1))
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"received_on": ago(2).isoformat()}

    card = card_in(client.post(address, sent).text)

    assert "Received is before Ordered. Fix one of the two days." in part_of(
        card, 'name="received_on"', "</div>"
    )


def test_shop_71_past_the_window_office_reads_why_in_place_of_the_money_boxes(client, office, cash):
    part = paid_part(cash, hours=30, name="Wiper relay")
    address = card_address("change_part", part)

    html = client.get(address, headers=FROM_HTMX).text

    card, sent = card_in(html), sent_by(html)
    assert words_of(part_of(card, '<p class="form-fixed">', "</p>")) == (
        f"From Cash purchase , paid 180 by UPI on {day(0)}. Its price was typed 30 hours ago. "
        "Office can change money only within 24 hours. Ask an owner."
    )
    assert "Delete this part" not in card
    assert sent.keys() - {"csrfmiddlewaretoken"} == {
        box for name in ("name", "ordered_for", "received_on") for box in (name, f"initial-{name}")
    }
    # What is no money can still be put right.
    client.post(address, sent | {"name": "Wiper motor relay"})
    part.refresh_from_db()
    assert (part.name, part.shop_price) == ("Wiper motor relay", 180)


@pytest.mark.parametrize("price", ["180", None], ids=["priced", "not priced"])
def test_change_21_of_a_day_office_may_not_date_the_card_says_why_in_place_of_delete(
    client, office, cash, price
):
    """Its price stays open, because a new one keeps the day. Its delete is an owner's, so nothing
    on the card says to delete it either."""
    part = a_part(cash, price, ordered_on=ago(10), received_on=ago(10))
    if price:
        paid = {"workshop": cash.workshop, "shop": cash, "paid_on": ago(10)}
        ShopPaymentFactory(part=part, amount=Decimal(price), **paid)

    card = card_in(client.get(card_address("change_part", part), headers=FROM_HTMX).text)

    said = words_of(card)
    assert said.endswith(
        f"Save Dated {day(10)}. Office can type or delete money only up to 3 days back. Ask an "
        "owner."
    )
    assert "Delete" not in said
    assert 'name="shop_price"' in card


def test_shop_71_a_price_sent_after_the_window_passed_says_why_and_is_never_lost_in_silence(
    client, office, cash
):
    part = paid_part(cash)
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"shop_price": "150", "reason": "The paper"}
    ShopPayment.objects.update(typed_at=timezone.now() - timedelta(hours=30))

    response = client.post(address, sent)

    assert notices_of(response) == [
        "Nothing was saved. Its price was typed 30 hours ago. Office can change money only within "
        "24 hours. Ask an owner."
    ]
    part.refresh_from_db()
    assert part.shop_price == 180


def test_shop_71_a_day_typed_on_a_card_opened_before_the_part_was_paid_is_never_lost(
    client, office, cash
):
    part = a_part(cash, None)
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"ordered_on": ago(1).isoformat()}
    ShopPart.objects.update(shop_price=Decimal("180"))
    ShopPaymentFactory(workshop=cash.workshop, shop=cash, part=part, amount=Decimal("180"))

    card = card_in(client.post(address, sent).text)

    assert "This part changed after the card opened." in card
    assert "paid 180 by Cash" in words_of(card)


@pytest.mark.parametrize(
    ("price", "words", "left"),
    [
        ("150", "Headlight bulb updated, and its payment is now 150 by UPI.", [150]),
        ("", "Headlight bulb updated, and its payment is deleted.", []),
    ],
)
def test_shop_71_a_new_price_says_what_it_did_to_the_payment_for_a_double_tap_too(
    client, office, cash, price, words, left
):
    part = paid_part(cash, name="Headlight bulb")
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"shop_price": price, "reason": "The paper"}

    first = client.post(address, sent)
    notices = notices_of(first)
    client.get(first.url)
    again = client.post(address, sent)

    assert notices == notices_of(again) == [words]
    assert [payment.amount for payment in ShopPayment.objects.all()] == left


def test_shop_69_paid_by_alone_changes_nothing_while_there_is_no_price(client, office, cash):
    address = card_address("change_part", a_part(cash, None))
    sent = sent_by(client.get(address).text) | {"method": "upi"}

    assert notices_of(client.post(address, sent)) == ["Nothing changed, so nothing was saved."]


def test_shop_71_a_free_part_with_its_price_emptied_never_says_a_payment_is_deleted(
    client, office, cash
):
    part = a_part(cash, "0", name="Fuse")
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"shop_price": "", "reason": "Not known yet"}

    assert notices_of(client.post(address, sent)) == ["Fuse updated."]


@pytest.mark.parametrize("price", [None, "180"])
def test_shop_33_an_old_card_with_one_box_put_back_is_never_answered_as_saved(
    client, office, cash, price
):
    part = a_part(cash, None, name="Relay") if price is None else paid_part(cash, name="Relay")
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text)
    sent |= {"shop_price": "150", "quantity": "2", "name": "Wiper relay"}
    if price is not None:
        sent["reason"] = "The paper"
    client.get(client.post(address, sent).url)

    # What the card opened with, typed back: the send looks as if nobody touched that box.
    for back in ({"quantity": "1"}, {"name": "Relay"}):
        assert "This part changed after the card opened." in client.post(address, sent | back).text

    part.refresh_from_db()
    assert (part.name, part.quantity, part.shop_price) == ("Wiper relay", 2, 150)
    assert ShopPayment.objects.get().amount == 300


def test_shop_33_back_to_a_card_that_typed_a_first_price_goes_to_the_parts_row(
    client, office, cash
):
    # A first price keeps no change, so the card's key is known by the payment it saved.
    part = a_part(cash, None)
    address = card_address("change_part", part)
    client.get(client.post(address, sent_by(client.get(address).text) | {"shop_price": "240"}).url)

    again = client.get(address)

    assert (again.status_code, again.url) == (302, f"{HAND}#part-{part.pk}")


def test_shop_69_its_first_price_saves_its_payment_once_and_the_page_says_so(client, office, cash):
    part = a_part(cash, None, name="Wiper relay", ordered_on=ago(1))
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text) | {"shop_price": "240", "method": "bank_transfer"}

    first = client.post(address, sent)
    words = notices_of(first)
    client.get(first.url)
    again = client.post(address, sent)

    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.method, payment.paid_on) == (240, "bank_transfer", ago(1))
    assert words == [f"Wiper relay updated, and its payment of 240 saved, dated {day(1)}."]
    assert notices_of(again) == words


def test_shop_70_a_day_office_may_not_date_is_refused_beside_ordered_on_the_card(
    client, office, cash
):
    part = a_part(cash, None, received_on=None)
    address = card_address("change_part", part)
    sent = sent_by(client.get(address).text)

    html = client.post(address, sent | {"shop_price": "240", "ordered_on": ago(9).isoformat()}).text

    assert "Office can date money only up to 3 days back" in part_of(
        html, 'id="part-ordered_on_error"', "</p>"
    )
    part.refresh_from_db()
    assert part.shop_price is None
    assert not ShopPayment.objects.exists()


# Deleting a part there.


def test_shop_71_the_delete_of_a_paid_part_says_that_its_payment_goes_with_it(client, office, cash):
    paid, free = paid_part(cash, name="Bulb"), a_part(cash, "0", name="Fuse")
    paid_part(cash, "45", name="Horn")

    def asked(part):
        card = card_in(client.get(card_address("delete_part", part), headers=FROM_HTMX).text)
        return words_of(part_of(card, '<p class="confirm__text">', "</p>"))

    assert asked(paid) == (
        f"Bulb: 1 x 180, ordered {day(0)}. Its payment of 180 by UPI is deleted with it. The "
        "delete is kept in the change history."
    )
    assert asked(free) == (
        f"Fuse: quantity 1, free, ordered {day(0)}. What is to pay stays the same. The delete is "
        "kept in the change history."
    )


def test_shop_71_a_paid_parts_delete_names_its_payment_and_keeps_how_and_when_it_was_paid(
    client, office, cash
):
    part = paid_part(cash, name="Bulb", ordered_on=ago(1))
    address = card_address("delete_part", part)

    for _tap in range(2):
        response = client.post(address, {"reason": "Given back"})
        assert notices_of(response) == [
            "Deleted with its payment of 180 by UPI, and kept in the change history: Bulb, Cash "
            "purchase."
        ]
        client.get(response.url)

    kept = Change.objects.get()
    assert [(one["figure"], one["before"]) for one in kept.figures] == [
        ("ordered_on", ago(1).isoformat()),
        ("amount", "180.00"),
        ("paid_on", ago(1).isoformat()),
        ("upi", "180.00"),
    ]


def test_shop_71_past_the_window_office_is_told_why_before_anything_is_asked(client, office, cash):
    part = paid_part(cash, hours=30)

    response = client.get(card_address("delete_part", part))

    assert notices_of(response) == [
        "Nothing was deleted. Its price was typed 30 hours ago. Office can change money only "
        "within 24 hours. Ask an owner."
    ]


def test_shop_71_the_payments_there_have_no_delete_of_their_own(client, office, cash):
    paid_part(cash, name="Bulb")
    payment = ShopPayment.objects.get()

    card = card_in(client.get(reverse("suppliers:payments", kwargs={"key": cash.pk})).text)

    assert "Paid with its part. Change or delete the part instead." in card
    assert "btn--danger-outline" not in card
    refused = client.get(card_address("delete_payment", payment))
    assert notices_of(refused) == [
        "Nothing was deleted. Paid with its part. Change or delete the part instead."
    ]


# Everywhere.


def test_shop_34_its_parts_show_on_parts_in_hand_as_any_shops(client, office, cash):
    a_part(cash, None, name="Wiper relay")

    html = content(client.get(HAND))

    card = part_of(html, f'aria-labelledby="in-hand-{cash.pk}"', "</section>")
    assert words_of(card).startswith('aria-labelledby="in-hand-')
    assert "Wiper relay" in card
    assert "#hand-coins" in part_of(card, "<h2", "</h2>")


def test_shop_67_every_page_shows_a_shop_by_its_shown_name(client, office, cash, monkeypatch):
    """Cash purchase reads in each person's own language, so no page may write the stored name."""
    monkeypatch.setattr(Shop, "shown_name", lambda shop: f"SHOWN {shop.name}")
    shop = ShopFactory(workshop=office.workshop, name="Zed Spares")
    ShopFactory(workshop=office.workshop, name="Zed Motors", is_active=False)
    part = a_part(shop, "22150")
    payment = ShopPaymentFactory(workshop=office.workshop, shop=shop, amount=Decimal("5"))
    paying = {
        "paid_on": ago(0).isoformat(),
        "amount": "5",
        "discount": "",
        "method": "cash",
        "note": "",
    }
    pay = reverse("suppliers:pay_shop", kwargs={"key": shop.pk, "new_key": uuid.uuid7()})
    back = f"?back={shop.pk}"

    pages = [
        client.get(LIST),
        client.get(HAND),
        client.get(page_of(shop)),
        client.get(reverse("suppliers:payments", kwargs={"key": shop.pk})),
        client.get(card_address("change_part", part) + back),
        client.get(card_address("delete_part", part) + back),
        client.get(card_address("delete_payment", payment) + back),
        client.post(pay, paying),
        client.post(pay, paying | {"seen": "0"}, follow=True),
    ]

    for page in pages:
        # The whole page, the title of the tab too. Edit shop's box holds the stored name, to type
        # over, and Cash purchase has no Edit.
        html = page.text.replace('value="Zed Spares"', "")
        stored = re.findall(r".{0,200}(?<!SHOWN )Zed \w+.{0,80}", html)
        assert not stored, f"{page.request['PATH_INFO']} shows a stored name."
        assert "SHOWN Zed" in html


def test_shop_78_a_role_that_only_sees_is_never_offered_to_make_it(client, office, monkeypatch):
    monkeypatch.setitem(PERMISSIONS, "suppliers.save_shop", frozenset({Role.OWNER}))

    assert "Cash purchase" not in content(client.get(LIST))
    assert client.post(MAKE).status_code == 403
    add_cash_purchase(office.workshop)
    assert "Cash purchase" in content(client.get(LIST))


def test_shop_70_a_row_left_open_past_midnight_pays_nothing_under_the_day_before(client, cash):
    """At Cash purchase the ordered day is the payment's day, and Parts in hand stays open
    (CHANGE-20). Both days come back at today, with everything else as it was typed."""
    old = {"ordered_on": ago(1).isoformat(), "received_on": ago(1).isoformat()}

    page = client.post(
        add_address(), typed(cash, shop_price="150", **old, page_today=ago(1).isoformat())
    )

    assert f"Ordered: This page was opened on {day(1)}. Today is {day(0)}." in content(page)
    today = ago(0).isoformat()
    for box in ("ordered_on", "received_on"):
        assert re.search(rf'name="{box}" value="{today}"', page.text)
    assert f'<input type="hidden" name="page_today" value="{today}">' in page.text
    assert not ShopPart.objects.exists()
    assert not ShopPayment.objects.exists()


def test_shop_33_a_repeat_sent_the_next_day_gets_the_same_notice(client, cash):
    """Saved in the evening, its answer lost, and sent again in the morning: its two days are saved
    already, so nobody is asked about them (CHANGE-20)."""
    key, yesterday = uuid.uuid7(), ago(1).isoformat()
    sent = typed(cash, shop_price="150", ordered_on=yesterday, received_on=yesterday)
    first = client.post(add_address(key), sent)
    client.get(first.url)

    again = client.post(add_address(key), sent | {"page_today": yesterday})

    assert notices_of(again) == notices_of(first)
    assert ShopPayment.objects.count() == 1


def test_shop_70_yesterday_picked_on_purpose_is_saved(client, cash):
    yesterday = ago(1).isoformat()

    client.post(
        add_address(),
        typed(cash, shop_price="150", ordered_on=yesterday, page_today=ago(0).isoformat()),
    )

    assert ShopPayment.objects.get().paid_on == ago(1)
