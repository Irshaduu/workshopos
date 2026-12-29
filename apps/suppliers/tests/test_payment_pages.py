"""The wiring of Record a payment, its question, the payments' card and their deletes
(apps/suppliers/views.py). The rules themselves are tested at their service and selector.

Who may open each page, and a payment of another workshop or branch: tests/test_permissions.py. The
question and a delete over the page in a real browser: tests/e2e/test_spare_shops.py.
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
from apps.core.tests.page_reader import FormReader, notices_of
from apps.suppliers import services
from apps.suppliers.models import Shop, ShopDiscount, ShopPart, ShopPayment
from apps.suppliers.services import TypedPay
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.workshops.models import Branch

pytestmark = pytest.mark.django_db

LIST = "/spare-shops/"
FROM_HTMX = {"HX-Request": "true"}
OFFICES_WINDOW = "Typed 30 hours ago. Office can change money only within 24 hours. Ask an owner."


def signed_in(client, role, **more):
    member = MembershipFactory(role=role, **more)
    client.force_login(member.user)
    return member


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


@pytest.fixture
def shop(office):
    """A shop with 22,150 to pay."""
    shop = ShopFactory(workshop=office.workshop, name="Kochi Spares")
    ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=Decimal("22150"))
    return shop


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def paid(shop, amount="1000", **values):
    return ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal(amount), **values)


def let_off(shop, amount="100", **values):
    return ShopDiscountFactory(workshop=shop.workshop, shop=shop, amount=Decimal(amount), **values)


def page_of(shop):
    return reverse("suppliers:shop", kwargs={"key": shop.pk})


def payments_of(shop):
    return reverse("suppliers:payments", kwargs={"key": shop.pk})


def pay_address(shop, key=None):
    return reverse("suppliers:pay_shop", kwargs={"key": shop.pk, "new_key": key or uuid.uuid7()})


def delete_address(record, key=None):
    name = "delete_payment" if isinstance(record, ShopPayment) else "delete_discount"
    keys = {"key": record.pk, "change_key": key or uuid.uuid7()}
    return reverse(f"suppliers:{name}", kwargs=keys)


def typed(amount="", discount="", **values):
    """What Record a payment sends, today in cash with no note unless told."""
    right = {
        "paid_on": ago(0).isoformat(),
        "amount": amount,
        "discount": discount,
        "method": "cash",
        "note": "",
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


def question_in(html):
    """Pay's question on a page."""
    begin = html.rindex("<dialog", 0, html.index('id="pay-question"'))
    return html[begin : html.index("</dialog>", begin)]


def card_in(html):
    """The card that was asked for, on its page or alone."""
    begin = html.rindex("<dialog", 0, html.index('id="asked-dialog"'))
    return html[begin : html.index("</dialog>", begin)]


def pay_row(html):
    """The address Record a payment sends to, and the boxes it sends, as the page holds them."""
    row = part_of(html, '<section class="card pay', "</section>")
    action = re.search(r'<form action="([^"]+)"', row)[1].replace("&amp;", "&")
    return action, row


def let_off_with(payment, amount, **values):
    """The discount saved with a payment: under its key, on its day."""
    return let_off(payment.shop, amount, id=payment.pk, given_on=payment.paid_on, **values)


def yes_of(html):
    """What the question's own button sends: its address and its boxes, with all it said of the
    account."""
    card = question_in(html)
    action = re.search(r'<form action="([^"]+)"', card)[1].replace("&amp;", "&")
    reader = FormReader("question")
    reader.feed(card.replace("<form ", '<form id="question" '))
    return action, {**reader.sent, **reader.pressed}


def paid_on_the_page(client, shop, *what, address=None, **more):
    """Pays a shop as a person does: the row's send, then the question's Yes."""
    return client.post(
        *yes_of(client.post(address or pay_address(shop), typed(*what, **more)).text)
    )


def records(shop):
    """What is saved for a shop: its payments' and its discounts' amounts, the last typed last."""
    return (
        [one.amount for one in ShopPayment.objects.filter(shop=shop).order_by("typed_at")],
        [one.amount for one in ShopDiscount.objects.filter(shop=shop).order_by("typed_at")],
    )


# Record a payment, as the page shows it.


def test_shop_50_the_row_opens_on_today_in_cash_with_every_box_empty(client, office, shop):
    action, row = pay_row(content(client.get(page_of(shop) + "?period=all_time")))

    seen = re.sub(r"<div [^>]* hidden>.*?</div>", "", row, flags=re.DOTALL)
    assert re.findall(r'<label class="pay__label"[^>]*>([^<]+)</label>', seen) == [
        "Amount",
        "Method",
        "Note (optional)",
    ]
    assert re.findall(r'<option value="([^"]+)"( selected)?>([^<]+)</option>', row) == [
        ("cash", " selected", "Cash"),
        ("upi", "", "UPI"),
        ("card", "", "Card"),
        ("bank_transfer", "", "Bank transfer"),
    ]
    assert ">Today</span>" in row
    assert 'class="pay__name">Kochi Spares</span>' in row
    # Its address holds the new payment's key, and the page it comes back to.
    assert re.fullmatch(rf"{page_of(shop)}pay/[0-9a-f-]{{36}}/\?period=all_time", action)


def test_shop_53_the_day_box_offers_office_its_three_days_and_an_owner_any(client, office, shop):
    def day_box():
        _action, row = pay_row(content(client.get(page_of(shop))))
        return part_of(row, '<input type="date"', ">")

    offices = day_box()
    signed_in(client, Role.OWNER, workshop=shop.workshop)
    owners = day_box()

    assert f'min="{ago(3).isoformat()}"' in offices
    assert f'max="{ago(0).isoformat()}"' in offices
    assert "min=" not in owners
    assert 'aria-label="The day it was paid"' in owners


@pytest.mark.parametrize(("already", "light"), [(None, True), ("22150", False), ("25000", False)])
def test_shop_50_and_51_it_is_always_there_and_its_light_moves_only_while_money_is_to_pay(
    client, office, shop, already, light
):
    if already:
        paid(shop, already)

    _action, row = pay_row(content(client.get(page_of(shop))))

    assert ("pay__light" in row) is light
    assert "Payments cover the oldest parts first." in row


def test_shop_12_a_turned_off_shop_has_no_record_a_payment(client, office):
    shop = ShopFactory(workshop=office.workshop, is_active=False)

    html = content(client.get(page_of(shop)))

    assert "Record a payment" not in html
    assert "Turned off. Turn it on first, to pay it or change anything on it." in html


# The question.


def test_shop_52_pay_asks_first_and_saves_nothing(client, office, shop):
    response = client.post(pay_address(shop), typed("22000", "150", note="Weekly"))

    assert response.status_code == 200
    card = question_in(response.text)
    assert card.startswith('<dialog class="confirm confirm--success')
    assert re.search(r"<dialog[^>]* open>", card)
    assert words_of(card) == (
        "Pay Rs 22,000 to Kochi Spares? By Cash, and a discount of Rs 150. Nothing is left to pay "
        "after this. Cancel Pay"
    )
    # Behind it the row keeps what was typed.
    _action, row = pay_row(content(response))
    assert 'name="amount" value="22000"' in row
    assert records(shop) == ([], [])


def test_shop_52_its_pay_sends_what_it_shows_and_saves_it(client, office, shop):
    address = pay_address(shop) + "?period=all_time&by=received"
    action, sent = yes_of(client.post(address, typed("22000", "150", note="Weekly")).text)

    # All that the question said of the account: nothing left, here or there, every part priced, and
    # no like payment.
    assert (action, sent["seen"]) == (address, "0.00 0.00 0 none")
    response = client.post(action, sent)

    assert response.url == page_of(shop) + "?period=all_time&by=received"
    assert notices_of(response) == ["22,000 paid to Kochi Spares, with a discount of 150."]
    assert records(shop) == ([22000], [150])
    assert ShopPayment.objects.get().note == "Weekly"


@pytest.mark.parametrize(
    ("amount", "discount", "title", "notice"),
    [
        ("100.50", "", "Pay Rs 100.50 to Kochi Spares? By UPI.", "100.50 paid to Kochi Spares."),
        (
            "",
            "150",
            "Save a discount of Rs 150 from Kochi Spares?",
            "A discount of 150 from Kochi Spares saved.",
        ),
    ],
)
def test_shop_56_a_payment_or_a_discount_alone_asks_and_says_its_own_words(
    client, office, shop, amount, discount, title, notice
):
    html = client.post(pay_address(shop), typed(amount, discount, method="upi")).text

    assert words_of(question_in(html)).startswith(title)
    action, sent = yes_of(html)
    assert notices_of(client.post(action, sent)) == [notice]


def test_shop_52_another_day_shows_in_amber_and_today_is_not_said(client, office, shop):
    today = question_in(client.post(pay_address(shop), typed("100")).text)
    back_dated = question_in(
        client.post(pay_address(shop), typed("100", paid_on=ago(2).isoformat())).text
    )

    assert "Dated" not in today
    assert f'<p class="confirm__warn">Dated {date_format(ago(2))}</p>' in back_dated


@pytest.mark.parametrize(
    ("already", "words"),
    [
        (
            None,
            "This is 2,850 more than the 22,150 to pay. The shop will then owe you 2,850, as an "
            "advance.",
        ),
        (
            "22150",
            "Nothing is to pay to this shop now. It will then owe you 25,000, as an advance.",
        ),
        (
            "23000",
            "Nothing is to pay to this shop, and it holds an advance of 850 already. It will then "
            "owe you 25,850.",
        ),
    ],
)
def test_shop_52_more_than_what_is_to_pay_says_the_advance_it_leaves(
    client, office, shop, already, words
):
    if already:
        paid(shop, already)

    html = client.post(pay_address(shop), typed("25000")).text

    card = question_in(html)
    assert card.startswith('<dialog class="confirm confirm--warning')
    assert words in words_of(card)
    assert "not priced" not in card
    action, sent = yes_of(html)
    assert client.post(action, sent).status_code == 302
    assert records(shop)[0][-1] == 25000


def test_shop_52_an_advance_names_the_parts_not_priced_yet_which_may_be_why(client, office, shop):
    for _ in range(2):
        ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=None)

    above = question_in(client.post(pay_address(shop), typed("25000")).text)
    below = question_in(client.post(pay_address(shop), typed("2000")).text)

    assert "2 parts are not priced yet, so more may be to pay." in above
    # Below it they stand with what is left, because the shop's own book has them (SHOP-89).
    assert "20,150 is left to pay after this, and 2 parts not priced yet." in words_of(below)


def test_shop_52_a_balance_that_moved_since_the_question_is_asked_again(client, office, shop):
    action, sent = yes_of(client.post(pay_address(shop), typed("22000")).text)
    # Someone else paid the shop while the question was open.
    paid(shop, "20000")

    response = client.post(action, sent)

    assert response.status_code == 200
    card = question_in(response.text)
    assert "Something changed at this shop while you were paying, so check it again." in card
    assert "This is 19,850 more than the 2,150 to pay." in card
    assert records(shop)[0] == [20000]
    # This question spoke of all that, so its Pay saves it.
    action, sent = yes_of(response.text)
    assert client.post(action, sent).status_code == 302
    assert sorted(records(shop)[0]) == [20000, 22000]


@pytest.mark.parametrize("seen", ["", "soon", "NaN", "0.00", "22050.00 0.00 0 soon"])
def test_shop_52_a_send_that_does_not_say_what_it_saw_is_asked_again(client, office, shop, seen):
    response = client.post(pay_address(shop), typed("100", seen=seen))

    assert response.status_code == 200
    assert "Pay &#8377; 100 to Kochi Spares?" in question_in(response.text)
    assert records(shop) == ([], [])


def test_shop_52_and_90_the_same_payment_someone_else_saved_meanwhile_is_named(
    client, office, shop
):
    """Office's question is open when an owner saves the same 10,000 on the phone. Without this it
    was saved again in silence, and the page said 2,150 to pay where 12,150 is right."""
    owner = MembershipFactory(owner=True, workshop=office.workshop, user__first_name="Ravi")
    action, sent = yes_of(client.post(pay_address(shop), typed("10000")).text)
    paid(shop, "10000", typed_by=owner.user)

    card = question_in(client.post(action, sent).text)

    assert "Something changed at this shop while you were paying, so check it again." in card
    assert "Ravi already saved 10,000 for this shop today." in card
    assert "<strong>2,150</strong> is left to pay after this." in card
    assert records(shop) == ([10000], [])


# Refusals.


@pytest.mark.parametrize(
    ("sent", "words"),
    [
        (typed(), "Type the amount paid, or a discount."),
        (typed("0"), "Amount: Type an amount above zero."),
        (typed("2,950"), "Amount: Type the amount in numbers, like 2950.50, with no commas."),
        (
            typed("22000", "151"),
            "Discount: The amount and the discount come to 22,151, more than the 22,150 to pay. "
            "Lower one of them. If both are right, save the discount first, then the amount.",
        ),
        (typed("100", paid_on=""), "Day: Pick the day it was paid."),
        (typed("100", paid_on="2999-01-01"), "Day: This day is in the future. Check the year."),
    ],
)
def test_shop_50_a_refused_payment_says_why_under_the_row_and_keeps_what_was_typed(
    client, office, shop, sent, words
):
    response = client.post(pay_address(shop), sent)

    assert response.status_code == 200
    assert 'id="pay-question"' not in response.text
    _action, row = pay_row(content(response))
    assert words in words_of(row)
    if sent["amount"]:
        assert f'name="amount" value="{sent["amount"]}"' in row
    assert records(shop) == ([], [])


def test_shop_50_a_refused_box_takes_the_keyboard_and_names_its_problem(client, office, shop):
    response = client.post(pay_address(shop), typed("22000", "151"))

    _action, row = pay_row(content(response))
    box = part_of(row, '<input type="text" name="discount"', ">")
    assert "autofocus" in box
    assert 'aria-describedby="pay-discount_error"' in box
    assert '<p class="field__error" id="pay-discount_error">' in row


def test_shop_56_a_refused_discount_comes_back_with_its_box_open_and_the_line_says_no_figure(
    client, office, shop
):
    """The line under the row never counts a figure that was refused: 150 would not be left."""
    _action, row = pay_row(content(client.post(pay_address(shop), typed("22000", "151"))))

    assert '<div class="pay__amount-field" data-pay-discount>' in row
    line = part_of(row, '<p class="pay__left-words"', "</p>")
    assert words_of(line).endswith("22,150 to pay.")
    assert "data-add-discount" not in row


# Add a discount.


def test_shop_56_the_discounts_box_waits_in_its_place_until_it_is_asked_for(client, office, shop):
    _action, row = pay_row(content(client.get(page_of(shop))))

    # In the row right after the amount, and not seen.
    assert (
        row.index('name="amount"')
        < row.index("data-pay-discount hidden")
        < row.index('name="discount"')
    )
    assert row.index('name="discount"') < row.index('name="method"')
    button = part_of(row, '<button class="btn btn--small"', "</button>")
    assert button.endswith("Add a discount")
    # Enter in a box presses the form's first button, and that is Pay.
    assert row.index('<button class="btn btn--primary"') < row.index("data-add-discount")


def test_shop_56_with_no_script_add_a_discount_brings_the_row_back_with_the_box_open(
    client, office, shop
):
    sent = typed("22000", note="Weekly", method="upi") | {"add_discount": "1"}

    response = client.post(pay_address(shop), sent)

    assert response.status_code == 200
    assert 'id="pay-question"' not in response.text
    _action, row = pay_row(content(response))
    assert '<div class="pay__amount-field" data-pay-discount>' in row
    assert "autofocus" in part_of(row, '<input type="text" name="discount"', ">")
    # All that was typed is there, and the line counts it.
    assert 'name="amount" value="22000"' in row
    assert 'name="note" value="Weekly"' in row
    assert '<option value="upi" selected>' in row
    assert "After this, <strong>150</strong> is left." in row
    assert "field__error" not in row
    assert records(shop) == ([], [])


@pytest.mark.parametrize(
    ("amount", "discount", "says"),
    [("", "150", "Save discount"), ("22000", "150", "Pay"), ("22000", "", "Pay")],
)
def test_shop_56_the_button_says_save_discount_while_only_a_discount_is_typed(
    client, office, shop, amount, discount, says
):
    _action, row = pay_row(content(client.post(pay_address(shop), typed(amount, discount))))

    button = part_of(row, '<button class="btn btn--primary"', "</button>")
    seen = [
        word
        for hidden, word in re.findall(r"<span [^>]*?( hidden)?>([^<]+)<", button)
        if not hidden
    ]
    assert seen == [says]


def test_shop_57_a_discount_too_big_by_the_time_of_yes_is_refused_beside_its_box(
    client, office, shop
):
    action, sent = yes_of(client.post(pay_address(shop), typed("22000", "150")).text)
    paid(shop, "100")

    response = client.post(action, sent)

    _action, row = pay_row(content(response))
    assert "more than the 22,050 to pay. Lower one of them." in row
    assert 'id="pay-question"' not in response.text
    assert records(shop) == ([100], [])


# Saving once.


def test_shop_54_a_double_tap_on_yes_saves_once_with_the_same_answer(client, office, shop):
    action, sent = yes_of(client.post(pay_address(shop), typed("22000", "150")).text)

    first = client.post(action, sent)
    notices = notices_of(first)
    client.get(first.url)
    again = client.post(action, sent)

    assert (again.url, notices_of(again)) == (first.url, notices)
    assert records(shop) == ([22000], [150])


#: What an old page says, on the shop's page for all time, so Payments holds its payment whatever
#: its day.
NOTHING_MORE = (
    "Nothing was saved, because this page had already saved a payment. Look in Payments, then type "
    "it again if it is not there."
)


def test_shop_54_the_rows_own_send_after_it_was_saved_never_says_paid_again(client, office, shop):
    # A second 22,000 of that day, typed on an old page, must not look as if it was saved.
    address = pay_address(shop)
    client.get(paid_on_the_page(client, shop, "22000", address=address).url)

    response = client.post(address, typed("22000"))

    assert (response.url, notices_of(response)) == (
        page_of(shop) + "?period=all_time",
        [NOTHING_MORE],
    )
    assert records(shop) == ([22000], [])


@pytest.mark.parametrize("other", [{"amount": "2200"}, {"method": "upi"}, {"amount": "2,200"}])
def test_shop_54_an_old_page_with_something_else_in_it_says_nothing_was_saved(
    client, office, shop, other
):
    address = pay_address(shop)
    client.get(paid_on_the_page(client, shop, "22000", address=address).url)

    response = client.post(address, {**typed("22000", seen="0"), **other})

    assert (response.url, notices_of(response)) == (
        page_of(shop) + "?period=all_time",
        [NOTHING_MORE],
    )
    assert records(shop) == ([22000], [])


@pytest.mark.parametrize("seen", [{}, {"seen": "0"}])
def test_shop_54_an_old_page_whose_payment_was_deleted_since_saves_nothing(
    client, office, shop, seen
):
    key = uuid.uuid7()
    client.get(paid_on_the_page(client, shop, "22000", address=pay_address(shop, key)).url)
    payment = ShopPayment.objects.get()
    client.get(client.post(delete_address(payment), {"reason": "Not paid"}).url)

    response = client.post(pay_address(shop, key), typed("22000", **seen))

    assert notices_of(response) == [NOTHING_MORE]
    assert records(shop) == ([], [])


def test_sign_38_a_get_on_pay_shows_the_shops_page_and_saves_nothing(client, office, shop):
    key = uuid.uuid7()

    response = client.get(pay_address(shop, key))

    assert response.status_code == 200
    action, _row = pay_row(content(response))
    assert action == pay_address(shop, key)
    # Once it is saved, its address goes to the page.
    paid(shop, "100", id=key)
    assert client.get(pay_address(shop, key)).url == page_of(shop)


def test_shop_12_a_shop_turned_off_while_the_question_was_open_is_not_paid(
    client, office, shop, monkeypatch
):
    action, sent = yes_of(client.post(pay_address(shop), typed("22000")).text)
    Shop.objects.update(is_active=False)

    first = client.post(action, sent)
    # And at the very moment of the save.
    monkeypatch.setattr("apps.suppliers.views.shop_of", lambda *_args, **_only: shop)
    second = client.post(action, sent)

    for response in (first, second):
        assert response.url == page_of(shop)
    assert notices_of(first)[-1] == "Nothing was saved, because Kochi Spares is turned off."
    assert records(shop) == ([], [])


# After the save.


@pytest.mark.parametrize(
    ("days", "query", "comes_back_to"),
    [
        # In the page's period it stays as it was left.
        (0, "?period=today", "?period=today"),
        (2, "?period=all_time", "?period=all_time"),
        # Outside it, Payments would say (0), and the payment would be typed again.
        (2, "?period=today", "?period=all_time"),
        (2, "?period=today&by=received", "?period=all_time&by=received"),
    ],
)
def test_shop_54_a_payment_outside_the_pages_period_shows_for_all_time(
    client, office, shop, days, query, comes_back_to
):
    address = pay_address(shop) + query

    response = paid_on_the_page(client, shop, "100", address=address, paid_on=ago(days).isoformat())

    assert response.url == page_of(shop) + comes_back_to
    assert "Payments (1)" in client.get(response.url).text


# The figures.


def tiles_of(html):
    return part_of(html, '<dl class="tiles">', "</dl>")


def test_shop_44_total_paid_is_green_with_the_discount_under_it(client, office, shop):
    paid(shop, "22000", paid_on=ago(700))
    let_off(shop, "50.50")

    tiles = tiles_of(content(client.get(page_of(shop))))

    assert "Total paid Rs 22,000 + 50.50 discount" in words_of(tiles)
    assert '<div class="tile tile--paid"><dt>Total paid</dt>' in tiles
    assert "To pay Rs 99.50" in words_of(tiles)


def test_shop_44_and_55_a_discount_alone_is_nothing_paid(client, office, shop):
    let_off(shop, "100")

    tiles = tiles_of(content(client.get(page_of(shop))))

    assert '<div class="tile"><dt>Total paid</dt>' in tiles
    assert "Total paid Rs 0 + 100 discount" in words_of(tiles)


def test_shop_44_with_nothing_paid_yet_total_paid_is_a_plain_figure(client, office, shop):
    tiles = tiles_of(content(client.get(page_of(shop))))

    assert '<div class="tile"><dt>Total paid</dt><dd class="num">&#8377; 0</dd></div>' in tiles
    assert "discount" not in tiles


def test_shop_41_an_advance_shows_as_one_in_place_of_to_pay(client, office, shop):
    paid(shop, "25000")

    tiles = tiles_of(content(client.get(page_of(shop))))

    assert '<div class="tile tile--main"><dt>Advance</dt>' in tiles
    assert "Advance Rs 2,850" in words_of(tiles)
    assert "To pay" not in tiles


@pytest.mark.parametrize(
    ("already", "says"),
    [
        (None, "To pay Rs 22,150 2 parts not priced"),
        ("22150", "To pay Nothing to pay 2 parts not priced"),
        ("25000", "Advance Rs 2,850 2 parts not priced"),
    ],
)
def test_shop_44_the_parts_not_priced_stand_under_what_is_to_pay_and_under_nothing_to_pay(
    client, office, shop, already, says
):
    """A green Nothing to pay alone would say that the shop is paid, while two parts are owed
    too."""
    if already:
        paid(shop, already)
    priced = words_of(tiles_of(content(client.get(page_of(shop)))))
    for _ in range(2):
        ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=None)

    tiles = words_of(tiles_of(content(client.get(page_of(shop)))))

    assert tiles.endswith(says)
    assert "not priced" not in priced


def test_shop_15_a_shops_card_shows_what_was_paid_and_its_advance(client, office, shop):
    paid(shop, "25000")
    let_off(shop, "100")
    ShopFactory(workshop=office.workshop, name="Nothing Yet")

    html = content(client.get(LIST))

    cards = [words_of(card) for card in re.findall(r"<article.*?</article>", html, re.DOTALL)]
    assert cards == [
        "Kochi Spares Rs 2,950 Advance Purchased Rs 22,150 Paid Rs 25,000 + 100 discount Items 1",
        "Nothing Yet Nothing bought yet Nothing to pay Purchased Rs 0 Paid Rs 0 Items 0",
    ]
    assert html.count('<dd class="num paid-figure">') == 1


def test_shop_15_the_top_block_shows_what_the_shops_with_an_advance_hold(client, office, shop):
    before = tiles_of(content(client.get(LIST)))
    other = ShopFactory(workshop=office.workshop)
    paid(other, "2850")

    after = tiles_of(content(client.get(LIST)))

    assert "Advance" not in before
    assert words_of(after) == "Advance Rs 2,850 with 1 shop To pay Rs 22,150 to 1 shop"


def test_shop_63_each_part_of_the_history_has_its_paid_mark(client, office, shop):
    common = {"workshop": shop.workshop, "shop": shop}
    ShopPartFactory(name="Old", shop_price=Decimal("1000"), ordered_on=ago(3), **common)
    ShopPartFactory(name="Free", shop_price=Decimal("0"), ordered_on=ago(2), **common)
    ShopPartFactory(name="Not priced", shop_price=None, ordered_on=ago(1), **common)
    paid(shop, "21000.50")

    html = content(client.get(page_of(shop) + "?period=all_time"))

    rows = re.findall(r'<tr id="part-.*?</tr>', html, re.DOTALL)
    marks = [words_of(row[row.rindex("<td>") :]) for row in rows]
    assert marks == ["Part paid, Rs 2,149.50 left", "Not priced", "Free", "Paid"]


def test_shop_64_each_mark_has_its_word_its_sign_and_v1s_colour(client, office, shop):
    common = {"workshop": shop.workshop, "shop": shop}
    ShopPartFactory(name="Old", shop_price=Decimal("1000"), ordered_on=ago(3), **common)
    ShopPartFactory(name="Free", shop_price=Decimal("0"), ordered_on=ago(2), **common)
    ShopPartFactory(name="Not priced", shop_price=None, ordered_on=ago(1), **common)
    ShopPartFactory(name="New", shop_price=Decimal("500"), ordered_on=ago(0), **common)
    paid(shop, "21000")

    html = content(client.get(page_of(shop) + "?period=all_time"))

    def mark(word):
        """The tone and the sign of the mark that says this."""
        sign = r'(?:<svg[^>]*><use href="[^"#]*#([a-z-]+)"></use></svg>)?'
        return re.search(rf'<span class="([^"]+)">{sign}{word}', html).groups()

    assert mark("Not paid") == ("badge badge--danger badge--icon", "circle")
    assert mark("Part paid") == ("badge badge--warning badge--icon", "chart-pie")
    assert mark("Paid<") == ("badge badge--success badge--icon", "circle-check")
    assert mark("Not priced") == ("badge", None)
    assert mark("Free") == ("paid-mark--free", None)
    # How they are worked out stands under Record a payment.
    foot = part_of(html, '<p class="pay__foot">', "</p>")
    assert words_of(foot) == "Payments cover the oldest parts first."


def test_shop_45_a_shop_paid_before_anything_was_bought_has_its_period(client, office):
    shop = ShopFactory(workshop=office.workshop)
    paid(shop)

    html = content(client.get(page_of(shop)))

    assert 'id="history-period-menu"' in html
    assert "Nothing bought yet" in html


# The payments' card.


def test_shop_47_the_button_counts_the_periods_payments_and_discounts(client, office, shop):
    # A payment with its discount is one, and a discount saved alone is one.
    let_off_with(paid(shop), "50")
    let_off(shop)
    paid(shop, paid_on=ago(800))

    def button(query=""):
        html = content(client.get(page_of(shop) + query))
        return part_of(html, f'<a class="btn btn--small" href="{payments_of(shop)}', "</a>")

    assert button().endswith("Payments (2)")
    assert button("?period=all_time").endswith("Payments (3)")
    assert f'hx-get="{payments_of(shop)}?period=all_time"' in button("?period=all_time")


def test_shop_47_it_lists_each_with_its_day_its_note_and_who_typed_it(client, office, shop):
    paid(shop, "15000", method="upi", paid_on=ago(2), typed_by=office.user)
    now = timezone.now()
    common = {"typed_by": office.user, "note": "Weekly collection"}
    let_off_with(paid(shop, "22000", typed_at=now, **common), "150.50", typed_at=now, **common)
    let_off(shop, "150", typed_by=office.user, typed_at=now - timedelta(minutes=1))
    who = office.user.shown_name()
    today, then = date_format(ago(0)), date_format(ago(2))

    all_time = payments_of(shop) + "?period=all_time"
    card = card_in(client.get(all_time, headers=FROM_HTMX).text)

    rows = [words_of(row) for row in re.findall(r'<li class="money-row">.*?</li>', card, re.DOTALL)]
    assert rows == [
        f"Rs 22,000 Cash, and 150.50 discount {today} Weekly collection By {who} Delete",
        f"Rs 150 Discount {today} By {who} Delete",
        f"Rs 15,000 UPI {then} By {who} Delete",
    ]
    assert "Kochi Spares, All time" in card


def test_shop_47_it_comes_alone_for_htmx_and_with_its_page_with_no_script(client, office, shop):
    paid(shop)

    alone = client.get(payments_of(shop) + "?period=all_time", headers=FROM_HTMX)
    whole = client.get(payments_of(shop) + "?period=all_time")

    assert "app-main" not in alone.text
    assert " open" not in part_of(card_in(alone.text), "<dialog", ">")
    assert " open" in part_of(card_in(whole.text), "<dialog", ">")
    assert "Kochi Spares</h1>" in whole.text
    close = part_of(card_in(whole.text), 'class="form-dialog__close"', ">")
    assert f'href="{page_of(shop)}?period=all_time"' in close


@pytest.mark.parametrize("back", ["", "over the shop's page"])
def test_shop_38_with_no_script_a_card_stands_before_the_page_it_is_over(
    client, office, shop, back
):
    """At the end of a long page nobody would see it, and the tap would seem to do nothing."""
    payment = paid(shop, "100")
    part = ShopPart.objects.get()
    keys = {"key": part.pk, "change_key": uuid.uuid7()}
    query = f"?back={shop.pk}" if back else ""

    pages = [
        content(client.get(reverse("suppliers:change_part", kwargs=keys) + query)),
        content(client.get(reverse("suppliers:delete_part", kwargs=keys) + query)),
        content(client.get(delete_address(payment) + query)),
        content(client.get(payments_of(shop))),
    ]

    for html in pages:
        assert html.index('id="asked-dialog"') < html.index("<h1")


def test_shop_47_each_delete_opens_its_own_question_and_comes_back_to_the_page(
    client, office, shop
):
    payment, discount, with_one = paid(shop), let_off(shop), paid(shop, "700")
    let_off_with(with_one, "50")

    card = card_in(client.get(payments_of(shop) + "?period=all_time", headers=FROM_HTMX).text)

    for record, what in (
        (payment, "Cash 1,000"),
        (discount, "Discount 100"),
        (with_one, "Cash 700, and 50 discount"),
    ):
        kind = "shop-discounts" if record is discount else "shop-payments"
        link = part_of(card, f'href="/{kind}/{record.pk}/delete/', ">")
        assert f"?back={shop.pk}&amp;period=all_time" in link
        assert f'aria-label="Delete {what}"' in link
    # One Delete for each entry: the discount saved with a payment has none of its own.
    assert card.count("/delete/") == 2 * 3


def test_shop_61_office_sees_why_in_place_of_an_old_ones_delete(client, office, shop):
    paid(shop, typed_at=timezone.now() - timedelta(hours=30))

    offices = card_in(client.get(payments_of(shop), headers=FROM_HTMX).text)
    signed_in(client, Role.OWNER, workshop=shop.workshop)
    owners = card_in(client.get(payments_of(shop), headers=FROM_HTMX).text)

    assert f'<p class="money-row__refusal">{OFFICES_WINDOW}</p>' in offices
    assert "/delete/" not in offices
    assert "/delete/" in owners


def test_change_21_office_sees_why_a_payment_of_long_ago_has_no_delete(client, office, shop):
    """An owner typed it today for a day 10 days back, so the edit window alone would let Office
    delete it, and nobody at the desk could type it again."""
    payment = paid(shop, paid_on=ago(10))
    why = f"Dated {date_format(ago(10))}. Office can type or delete money only up to 3 days back."
    all_time = payments_of(shop) + "?period=all_time"

    offices = card_in(client.get(all_time, headers=FROM_HTMX).text)
    typed_by_hand = client.post(delete_address(payment) + f"?back={shop.pk}", {"reason": "X"})

    assert f'<p class="money-row__refusal">{why} Ask an owner.</p>' in offices
    assert "/delete/" not in offices
    assert notices_of(typed_by_hand) == [f"Nothing was deleted. {why} Ask an owner."]
    assert records(shop) == ([1000], [])
    signed_in(client, Role.OWNER, workshop=shop.workshop)
    assert "/delete/" in card_in(client.get(all_time, headers=FROM_HTMX).text)


def test_shop_12_a_turned_off_shops_payments_still_show_with_no_delete(client, office, shop):
    paid(shop)
    Shop.objects.update(is_active=False)

    card = card_in(client.get(payments_of(shop), headers=FROM_HTMX).text)

    assert "&#8377; 1,000" in card
    assert "Delete" not in card


def test_shop_47_a_period_with_none_says_so_and_offers_all_time(client, office, shop):
    paid(shop, paid_on=ago(800))

    this_year = card_in(client.get(payments_of(shop), headers=FROM_HTMX).text)
    ever = client.get(payments_of(ShopFactory(workshop=office.workshop)) + "?period=all_time").text

    assert words_of(this_year).endswith("No payments this year. Show all time")
    assert f'<a href="{payments_of(shop)}?period=all_time">Show all time</a>' in this_year
    assert "No payments ever." in card_in(ever)
    assert "Show all time" not in card_in(ever)


def test_shop_47_a_long_list_has_pages_that_keep_the_page_behind(client, office, shop):
    for days in range(17):
        paid(shop, paid_on=ago(days))
    address = payments_of(shop) + "?period=all_time"

    first = card_in(client.get(address, headers=FROM_HTMX).text)
    second = card_in(client.get(address + "&payments_page=2", headers=FROM_HTMX).text)

    assert "Page 1 of 2" in first
    assert "Previous" not in first
    assert f'hx-get="{payments_of(shop)}?period=all_time&amp;payments_page=2"' in first
    assert second.count('<li class="money-row">') == 2
    assert "Page 2 of 2" in second
    assert "Next" not in second


def test_shop_78_a_read_only_role_sees_the_payments_with_nothing_that_saves(
    client, office, shop, monkeypatch
):
    monkeypatch.setitem(PERMISSIONS, "suppliers.pay_shop", frozenset({Role.OWNER}))
    payment = paid(shop)

    html = content(client.get(payments_of(shop)))

    assert "&#8377; 1,000" in card_in(html)
    assert "Delete" not in card_in(html)
    assert "Record a payment" not in html
    assert client.post(pay_address(shop), typed("1", seen="0")).status_code == 403
    assert client.post(delete_address(payment), {"reason": "X"}).status_code == 403
    assert records(shop) == ([1000], [])


# Deleting.


def test_shop_62_the_question_says_what_goes_and_what_will_then_be_to_pay(client, office, shop):
    day = ago(2)
    payment = paid(shop, "22000", method="bank_transfer", paid_on=day)
    discount = let_off(shop, "150.50", given_on=day)

    asked = [
        words_of(card_in(client.get(delete_address(record), headers=FROM_HTMX).text))
        for record in (payment, discount)
    ]

    assert asked == [
        f"Delete this payment? 22,000 by Bank transfer on {date_format(day)}. What is to pay to "
        "Kochi Spares will then be 21,999.50. The delete is kept in the change history. Why is it "
        "deleted? Keep it Delete",
        f"Delete this discount? A discount of 150.50 on {date_format(day)}. What is to pay to "
        "Kochi Spares will then be 150. The delete is kept in the change history. Why is it "
        "deleted? Keep it Delete",
    ]


def test_shop_60_and_62_a_payments_question_says_its_discount_goes_too(client, office):
    shop = ShopFactory(workshop=office.workshop, name="Malabar Oils")
    ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=Decimal("47000"))
    payment = paid(shop, "25000")
    let_off_with(payment, "500")
    address = delete_address(payment) + f"?back={shop.pk}"

    card = card_in(client.get(address, headers=FROM_HTMX).text)

    assert words_of(card).startswith(
        f"Delete this payment? 25,000 by Cash, and its discount of 500 , on {date_format(ago(0))}. "
        "What is to pay to Malabar Oils will then be 47,000. The delete is kept"
    )
    assert "<strong>and its discount of 500</strong>" in card
    for _tap in range(2):
        response = client.post(address, {"reason": "20,000 was paid"})
        assert notices_of(response) == [
            "Deleted with its discount of 500, and kept in the change history: Malabar Oils, Cash "
            "25,000."
        ]
        client.get(response.url)
    assert records(shop) == ([], [])
    assert Change.objects.count() == 1


@pytest.mark.parametrize("method", ["get", "post"])
def test_shop_60_the_discount_of_a_payment_has_no_delete_of_its_own(client, office, shop, method):
    discount = let_off_with(paid(shop), "150")

    response = getattr(client, method)(delete_address(discount), {"reason": "X"})

    assert response.status_code == 404
    assert records(shop) == ([1000], [150])


@pytest.mark.parametrize(
    ("was_paid", "then"),
    [
        # Every part is paid, so the shop owes the deleted one back.
        ("26350", "Kochi Spares will then owe you 4,200, as an advance."),
        # Only the rest was paid.
        ("22150", "Nothing will then be to pay to Kochi Spares."),
        ("20000", "What is to pay to Kochi Spares will then be 2,150."),
    ],
)
def test_shop_31_the_delete_of_a_part_already_paid_says_the_advance_it_leaves(
    client, office, shop, was_paid, then
):
    part = ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=Decimal("4200"))
    paid(shop, was_paid)
    address = reverse("suppliers:delete_part", kwargs={"key": part.pk, "change_key": uuid.uuid7()})

    asked = words_of(card_in(client.get(address, headers=FROM_HTMX).text))

    assert f"{then} The delete is kept in the change history." in asked


def test_shop_62_a_delete_is_kept_and_goes_back_to_the_page_as_it_was(client, office, shop):
    payment, discount = paid(shop, "22000", note="Weekly"), let_off(shop, "150")
    back = f"?back={shop.pk}&period=all_time"

    first = client.post(delete_address(payment) + back, {"reason": "Typed twice"})
    first_notices = notices_of(first)
    client.get(first.url)
    second = client.post(delete_address(discount) + back, {"reason": "Not given"})

    assert first.url == second.url == page_of(shop) + "?period=all_time"
    assert first_notices == [
        "Deleted, and kept in the change history: Kochi Spares, Cash 22,000, Weekly."
    ]
    assert notices_of(second) == [
        "Deleted, and kept in the change history: Kochi Spares, Discount 150."
    ]
    assert records(shop) == ([], [])
    assert Change.objects.count() == 2


def test_shop_62_a_delete_with_no_reason_asks_again(client, office, shop):
    payment = paid(shop)

    response = client.post(delete_address(payment), {"reason": " "})

    assert "Type why this payment is deleted." in card_in(response.text)
    assert records(shop) == ([1000], [])


def test_shop_62_a_delete_sent_twice_gets_the_same_answer(client, office, shop):
    payment = paid(shop)
    address = delete_address(payment) + f"?back={shop.pk}"

    first = client.post(address, {"reason": "Typed twice"})
    notices = notices_of(first)
    client.get(first.url)
    again = client.post(address, {"reason": "Typed twice"})

    assert (again.url, notices_of(again)) == (first.url, notices)
    assert Change.objects.count() == 1


def test_shop_82_a_payment_someone_else_deleted_says_who_and_when(client, office, shop):
    payment = paid(shop)
    address = delete_address(payment) + f"?back={shop.pk}"
    owner = MembershipFactory(owner=True, workshop=office.workshop)
    services.delete_payment(
        office.workshop,
        Branch.objects.for_workshop(office.workshop).first(),
        payment.pk,
        uuid.uuid7(),
        owner.user,
        reason="The wrong shop",
    )

    sent = client.post(address, {"reason": "Typed twice"})

    (notice,) = notices_of(sent)
    assert sent.url == page_of(shop)
    assert notice.startswith(
        f"Kochi Spares, Cash 1,000 was deleted by {owner.user.shown_name()} on"
    )
    assert notice.endswith(", so nothing was saved.")


@pytest.mark.parametrize("method", ["get", "post"])
def test_shop_61_office_past_the_window_is_told_why_before_anything_is_asked(
    client, office, shop, method
):
    discount = let_off(shop, typed_at=timezone.now() - timedelta(hours=30))
    address = delete_address(discount) + f"?back={shop.pk}"

    response = getattr(client, method)(address, {"reason": "X"} if method == "post" else None)

    assert response.url == page_of(shop)
    assert notices_of(response) == [f"Nothing was deleted. {OFFICES_WINDOW}"]
    assert records(shop) == ([], [100])


def test_shop_12_a_turned_off_shops_payment_is_not_deleted_and_the_page_says_so(
    client, office, shop
):
    payment = paid(shop)
    Shop.objects.update(is_active=False)

    response = client.post(delete_address(payment) + f"?back={shop.pk}", {"reason": "X"})

    assert notices_of(response) == ["Nothing was saved, because Kochi Spares is turned off."]
    assert records(shop) == ([1000], [])


def test_words_a_person_typed_can_never_write_into_a_page(client, office):
    evil = "<script>alert(1)</script>"
    shop = ShopFactory(workshop=office.workshop, name=evil)
    payment = paid(shop, note=evil)

    pages = [
        client.get(payments_of(shop)).text,
        client.get(delete_address(payment)).text,
        client.post(pay_address(shop), typed("5", note=evil)).text,
    ]

    for html in pages:
        assert evil not in html
        assert "&lt;script&gt;" in html


def test_the_form_hands_over_what_was_typed(client, office, shop, monkeypatch):
    # The service is given every box, so none is lost between the page and the save.
    given = {}

    def catch(*_args, seen):
        given["typed"], given["seen"] = _args[-1], seen
        raise services.PayMoved

    monkeypatch.setattr("apps.suppliers.services.pay_shop", catch)
    sent = typed("5", "4.5", method="card", note=" a  b ", paid_on=ago(1).isoformat(), seen="All")

    client.post(pay_address(shop), sent)

    assert given == {
        "typed": TypedPay(ago(1), Decimal("5.00"), Decimal("4.50"), "card", "a b"),
        "seen": "All",
    }


# A page left open past midnight (CHANGE-20).


def test_change_20_a_row_left_open_past_midnight_asks_nothing_and_comes_back_at_today(
    client, office, shop
):
    yesterday = ago(1).isoformat()

    response = client.post(
        pay_address(shop), typed("22000", paid_on=yesterday, page_today=yesterday)
    )

    assert 'id="pay-question"' not in response.text
    _action, row = pay_row(content(response))
    assert "Day: This page was opened on" in words_of(row)
    assert f'name="paid_on" value="{ago(0).isoformat()}"' in row
    assert 'name="amount" value="22000"' in row
    assert records(shop) == ([], [])


def test_change_20_a_question_left_open_past_midnight_saves_nothing(client, office, shop):
    """The question named no day, because it was that day's own. Its Yes sends the day it was asked
    on, so in the morning it is not that day's money in silence."""
    action, sent = yes_of(client.post(pay_address(shop), typed("22000")).text)
    assert sent["page_today"] == ago(0).isoformat()
    yesterday = ago(1).isoformat()

    response = client.post(action, sent | {"paid_on": yesterday, "page_today": yesterday})

    assert "Day: This page was opened on" in words_of(content(response))
    assert records(shop) == ([], [])


def test_shop_54_a_repeat_sent_the_next_day_gets_the_same_notice(client, office, shop):
    """Its day is saved already, so nobody is asked about it (CHANGE-20)."""
    yesterday = ago(1).isoformat()
    page = client.post(pay_address(shop), typed("22000", paid_on=yesterday)).text
    action, sent = yes_of(page)
    first = client.post(action, sent)
    client.get(first.url)

    again = client.post(action, sent | {"page_today": yesterday})

    assert notices_of(again) == notices_of(first) == ["22,000 paid to Kochi Spares."]
    assert records(shop) == ([22000], [])


def test_change_20_yesterday_picked_on_purpose_is_asked_and_saved(client, office, shop):
    page = client.post(pay_address(shop), typed("22000", paid_on=ago(1).isoformat())).text
    assert f"Dated {date_format(ago(1))}" in words_of(question_in(page))

    client.post(*yes_of(page))

    assert ShopPayment.objects.get().paid_on == ago(1)
