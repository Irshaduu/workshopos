"""The wiring of the count's pages (apps/inventory/views.py): the card that counts a product, and
Count history. What a count saves is tested at its service.

Who may open each page, and a product of another workshop: tests/test_permissions.py. The line as a
number is typed, in a real browser: tests/e2e/test_stock.py.
"""

import re
import uuid
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.core.tests.page_reader import notices_of
from apps.inventory.models import MovementKind, StockMovement
from apps.inventory.tests.factories import StockMovementFactory
from apps.inventory.tests.test_pages import (
    a_product,
    address,
    card_of,
    content,
    is_open,
    part_of,
    signed_in,
    words_of,
)

pytestmark = pytest.mark.django_db

HISTORY = "/stock/count-history/"
MOVED = "Its number moved while you were counting. Count it again."
USED = "Nothing was saved, because this page had already saved a count."


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


@pytest.fixture
def oil(office):
    return a_product(office, number=10)


def counts(member):
    return StockMovement.objects.filter(workshop=member.workshop, kind=MovementKind.COUNTED)


def used(product, quantity):
    return StockMovementFactory(
        used=True, workshop=product.workshop, product=product, quantity=quantity
    )


# The card that counts a product.


def count_address(product, key=None):
    keys = {"key": product.pk, "count_key": key or uuid.uuid7()}
    return reverse("inventory:count_product", kwargs=keys)


def counted(number, said="10.00", reason=""):
    return {"counted": number, "said": said, "reason": reason}


def test_stock_58_a_count_is_a_row_of_the_three_dots_in_amber_after_a_line(client, oil):
    html = content(client.get(address("product", oil)))

    menu = part_of(html, '<div class="card-menu__list">', "</details>")
    assert re.findall(r"</svg>([^<]+)</|(card-menu__line)", menu) == [
        ("Edit product", ""),
        ("", "card-menu__line"),
        ("Count", ""),
        ("Turn off", ""),
    ]
    assert menu.count("card-menu__warn") == 2


def test_stock_58_the_card_warns_and_says_what_the_system_says(client, oil):
    html = content(client.get(count_address(oil)))

    card = card_of(html, "count-product")
    assert is_open(html, "count-product")
    warning = part_of(card, '<div class="notice notice--warning count-warning">', '<p class="form-')
    assert words_of(warning) == (
        "Use this only as the last step, when the shelf and the system do not match. "
        "First check the shop's bills and this product's history. If a purchase is missing or "
        "wrong, fix it there. Then its money is right too. "
        "Count only what nothing explains, like what the workshop used itself, a spill, "
        "something missing, or goods given back to a shop. "
        "Your number replaces the system's. The owners see every difference."
    )
    assert "The system says 10 litres ." in words_of(card)
    # What the page said goes with the send (STOCK-12).
    assert 'name="said" value="10.00"' in card


def test_stock_4_a_box_says_the_units_own_word_beside_every_number(client, oil):
    """Decided 2026-12-23: litre, never litres, so it is the word the product's card has."""
    for page in (
        client.get(count_address(oil)),
        client.post(count_address(oil), counted("8.5")),
    ):
        card = card_of(content(page), "count-product")
        said = re.findall(r'class="figure-box__unit" aria-hidden="true">([^<]*)<', card)
        assert said == ["litre"]


def test_stock_9_a_count_that_differs_comes_back_with_its_line_and_asks_why(client, office, oil):
    key = uuid.uuid7()

    html = content(client.post(count_address(oil, key), counted("8.5")))

    card = card_of(html, "count-product")
    assert is_open(html, "count-product")
    assert f'action="{count_address(oil, key)}"' in card
    line = "1.5 litres less than the system says, worth 150."
    assert f"<span data-differs>{line}</span>" in card
    assert "Type why the count is different." in card
    assert 'value="8.5"' in card
    assert re.findall(r'name="(\w+)"[^>]* autofocus', card) == ["reason"]
    assert not counts(office).exists()


def test_stock_9_a_count_is_saved_with_its_reason(client, office, oil):
    sent = counted("8.5", reason="Spilled while filling")

    answer = client.post(count_address(oil), sent)

    (kept,) = counts(office)
    assert (kept.product, kept.quantity, kept.said) == (oil, Decimal("8.5"), 10)
    assert (kept.reason, kept.typed_by) == ("Spilled while filling", office.user)
    assert answer.url == address("product", oil)
    assert notices_of(answer) == ["5W-30 Castrol Edge counted: 8.5 litres."]


def test_stock_9_a_count_that_agrees_needs_no_reason(client, office, oil):
    client.post(count_address(oil), counted("10"))

    assert counts(office).get().reason == ""


def test_stock_12_a_double_tap_counts_once_with_the_same_answer(client, office, oil):
    key, sent = uuid.uuid7(), counted("8", reason="Spilled")
    first = client.post(count_address(oil, key), sent)

    again = client.post(count_address(oil, key), sent)

    assert counts(office).count() == 1
    assert (again.url, notices_of(again)) == (first.url, notices_of(first) * 2)


def test_stock_12_an_old_card_sent_again_says_nothing_was_saved(client, office, oil):
    """A page brought back by Back, whose key has saved a count already."""
    key = uuid.uuid7()
    client.post(count_address(oil, key), counted("8", reason="Spilled"))

    again = client.post(count_address(oil, key), counted("7", said="8", reason="Spilled"))

    assert counts(office).count() == 1
    assert notices_of(again)[-1].startswith(USED)
    assert again.url == address("product", oil)
    # Its address has no card any more either.
    assert client.get(count_address(oil, key)).url == address("product", oil)


def test_stock_12_a_number_that_moved_meanwhile_is_counted_again(client, office, oil):
    used(oil, 2)

    key = uuid.uuid7()

    html = content(client.post(count_address(oil, key), counted("9", reason="Spilled")))

    card = card_of(html, "count-product")
    assert is_open(html, "count-product")
    assert f'id="count-counted_error">{MOVED}</p>' in card
    assert "The system says 8 litres ." in words_of(card)
    assert 'name="said" value="8.00"' in card
    assert 'value="9"' not in card
    # Why stays as it was typed, and the next send has a key of its own.
    assert 'value="Spilled"' in card
    assert str(key) not in card
    assert not counts(office).exists()


def test_stock_5_a_product_turned_off_meanwhile_is_not_counted(client, office):
    oil = a_product(office)
    client.post(address("turn_off_product", oil))

    answers = (
        client.post(count_address(oil), counted("3", said="0", reason="Found")),
        client.get(count_address(oil)),
    )

    for answer in answers:
        assert answer.url == address("product", oil)
        assert notices_of(answer)[-1].startswith("Nothing was saved, because 5W-30 Castrol Edge is")
    assert not counts(office).exists()


@pytest.mark.parametrize(
    ("number", "words"),
    [
        ("", "Type how many are really there."),
        ("ten", "Type the quantity in numbers, like 4 or 6.5."),
        ("-1", "A quantity cannot be below zero."),
    ],
)
def test_stock_9_a_number_that_cannot_be_read_is_refused_beside_its_box(
    client, office, oil, number, words
):
    html = content(client.post(count_address(oil), counted(number)))

    assert f'<p class="field__error" id="count-counted_error">{words}</p>' in html
    assert not counts(office).exists()


@pytest.mark.parametrize(
    ("number", "words"),
    [
        ("8", "2 litres less than the system says, worth 200."),
        (
            "11",
            "1 litre more than the system says, worth 100. Is a purchase not typed yet? Type that "
            "first.",
        ),
        ("10", "As the system says."),
        ("", ""),
        ("ten", ""),
    ],
)
def test_stock_9_the_line_says_what_the_number_typed_would_change(client, oil, number, words):
    answer = client.get(address("count_difference", oil), {"counted": number})

    assert words_of(answer.text) == words
    # Only a count that differs is asked why (stock.css reads this mark).
    assert ("data-differs" in answer.text) is (number in ("8", "11"))


# Count history.


def test_stock_56_count_history_says_who_found_what_and_why(client, office, oil):
    common = {"workshop": office.workshop, "product": oil, "typed_by": office.user, "counted": True}
    StockMovementFactory(quantity=8, said=10, reason="Spilled while filling", **common)
    StockMovementFactory(quantity=8, **common)

    html = content(client.get(HISTORY))

    (row,) = re.findall(r'<li class="move">(.*?)</li>', html, flags=re.DOTALL)
    who = office.user.shown_name()
    # Who counted stands with the day, as on the product's own page.
    assert words_of(row).split(", ", 1)[1] == (
        f"by {who} 5W-30 Castrol Edge 8 litres counted, the system said 10. Spilled while filling. "
        "-2 &#8377; 200"
    )
    assert f'<a class="move__what" href="{address("product", oil)}">' in row
    assert '<span class="title-count num">1 count</span>' in html


def test_stock_56_with_no_count_that_differed_it_says_so(client, office):
    assert "No count has differed" in content(client.get(HISTORY))
