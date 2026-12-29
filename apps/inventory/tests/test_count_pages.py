"""The wiring of the count's pages (apps/inventory/views.py): the card that counts one product,
Count stock, and Count history. What a count saves is tested at its service.

Who may open each page, and a product of another workshop: tests/test_permissions.py. Enter, the
round button and the line as a number is typed in a real browser: tests/e2e/test_stock.py.
"""

import re
import uuid
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.core.tests.page_reader import FormReader, notices_of
from apps.inventory import services, views
from apps.inventory.models import MovementKind, StockMovement, Unit
from apps.inventory.selectors import PRODUCTS_TO_A_PAGE
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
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

LIST = "/stock/"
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


def box(product):
    return f"counted-{product.pk}"


# The card that counts one product.


def count_address(product, key=None):
    keys = {"key": product.pk, "count_key": key or uuid.uuid7()}
    return reverse("inventory:count_product", kwargs=keys)


def counted(product, number, said="10.00", reason=""):
    return {box(product): number, f"said-{product.pk}": said, "reason": reason}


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
    words = words_of(card)
    assert "A count changes the numbers. Is a purchase or a part not typed yet?" in words
    assert "Do not count to put a number right while a bill is missing." in words
    assert "The owners see every difference." in words
    assert "The system says 10 litres ." in words
    # What the page said goes with the send (STOCK-12).
    assert f'name="said-{oil.pk}" value="10.00"' in card


def test_stock_4_a_box_says_the_units_own_word_beside_every_number(client, oil):
    """Decided 2026-12-23: litre, never litres, so it is the word the product's card has."""
    pages = (
        client.get(count_address(oil)),
        client.post(count_address(oil), counted(oil, "8.5")),
        client.get(many_address(uuid.uuid7())),
    )

    for page in pages:
        said = re.findall(r'class="figure-box__unit" aria-hidden="true">([^<]*)<', content(page))
        assert said == ["litre"]


def test_stock_9_a_count_that_differs_comes_back_with_its_line_and_asks_why(client, office, oil):
    key = uuid.uuid7()

    html = content(client.post(count_address(oil, key), counted(oil, "8.5")))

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
    sent = counted(oil, "8.5", reason="Spilled while filling")

    answer = client.post(count_address(oil), sent)

    (kept,) = counts(office)
    assert (kept.product, kept.quantity, kept.said) == (oil, Decimal("8.5"), 10)
    assert (kept.reason, kept.typed_by) == ("Spilled while filling", office.user)
    assert answer.url == address("product", oil)
    assert notices_of(answer) == ["5W-30 Castrol Edge counted: 8.5 litres."]


def test_stock_9_a_count_that_agrees_needs_no_reason(client, office, oil):
    client.post(count_address(oil), counted(oil, "10"))

    assert counts(office).get().reason == ""


def test_stock_12_a_double_tap_counts_once_with_the_same_answer(client, office, oil):
    key, sent = uuid.uuid7(), counted(oil, "8", reason="Spilled")
    first = client.post(count_address(oil, key), sent)

    again = client.post(count_address(oil, key), sent)

    assert counts(office).count() == 1
    assert (again.url, notices_of(again)) == (first.url, notices_of(first) * 2)


def test_stock_12_an_old_card_sent_again_says_nothing_was_saved(client, office, oil):
    """A page brought back by Back, whose key has saved a count already."""
    key = uuid.uuid7()
    client.post(count_address(oil, key), counted(oil, "8", reason="Spilled"))

    again = client.post(count_address(oil, key), counted(oil, "7", said="8", reason="Spilled"))

    assert counts(office).count() == 1
    assert notices_of(again)[-1].startswith(USED)
    assert again.url == address("product", oil)
    # Its address has no card any more either.
    assert client.get(count_address(oil, key)).url == address("product", oil)


def test_stock_12_a_number_that_moved_meanwhile_is_counted_again(client, office, oil):
    used(oil, 2)

    html = content(client.post(count_address(oil), counted(oil, "9", reason="Spilled")))

    card = card_of(html, "count-product")
    assert is_open(html, "count-product")
    assert MOVED in card
    assert "The system says 8 litres ." in words_of(card)
    assert f'name="said-{oil.pk}" value="8.00"' in card
    assert 'value="9"' not in card
    assert not counts(office).exists()


def test_stock_5_a_product_turned_off_meanwhile_is_not_counted(client, office):
    oil = a_product(office)
    client.post(address("turn_off_product", oil))

    answers = (
        client.post(count_address(oil), counted(oil, "3", said="0", reason="Found")),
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
    html = content(client.post(count_address(oil), counted(oil, number)))

    assert f'<p class="field__error" id="count-counted-{oil.pk}_error">{words}</p>' in html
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
    answer = client.get(address("count_difference", oil), {box(oil): number})

    assert words_of(answer.text) == words
    # Only a count that differs is asked why (stock.css reads this mark).
    assert ("data-differs" in answer.text) is (number in ("8", "11"))


# Count stock.


def many_address(key=None):
    return reverse("inventory:count_stock", kwargs={"key": key or uuid.uuid7()})


def sent_by(response, form, **typed):
    """What a browser would send for a form of this page, with what is typed into it."""
    reader = FormReader(form)
    reader.feed(response.text)
    assert reader.sent, f"The page has no {form}."
    return reader.sent | typed


def test_stock_9_count_stock_is_the_stock_list_with_a_box_in_each_row(client, office, oil):
    off = a_product(office, "Old wiper", "Wiper blade", is_active=False)

    page = client.get(many_address())

    html = content(page)
    assert "A count changes the numbers." in html
    assert '<h2 class="shelf__name" id="category-1">Engine oil</h2>' in html
    assert "The system says 10</span>" in html
    assert off.name not in html
    assert sent_by(page, "count-form").keys() == {
        "csrfmiddlewaretoken",
        f"said-{oil.pk}",
        box(oil),
    }
    # Nothing is saved from here: a send is answered with one look first.
    assert "See what changes" in html
    assert "Save count" not in html


def test_stock_9_a_send_is_answered_with_one_look_at_what_changes(client, office, oil):
    filters = a_product(office, "Mann HU 816 x", "Oil filter", number=2, unit=Unit.PIECE)
    same = a_product(office, "Blue ready mix", "Coolant", number=5)
    a_product(office, "Sonax", "Washer fluid")
    key = uuid.uuid7()
    sent = sent_by(client.get(many_address(key)), "count-form")

    page = client.post(
        many_address(key), sent | {box(oil): "8.5", box(filters): "4", box(same): "5"}
    )

    html = content(page)
    look = card_of(html, "count-look")
    assert is_open(html, "count-look")
    assert [words_of(row) for row in re.findall(r"<li>(.*?)</li>", look)] == [
        "5W-30 Castrol Edge 1.5 litres less 8.5 litres counted, the system says 10 worth 150",
        "Mann HU 816 x 2 pieces more 4 pieces counted, the system says 2 worth 1,000",
    ]
    assert "1 product is as the system says." in look
    assert "There is more than the system says. Is a purchase not typed yet?" in look
    assert re.findall(r'name="(\w+)"[^>]* autofocus', look) == ["reason"]
    assert not counts(office).exists()

    # Its own button sends the same boxes, with the reason, and only those are saved.
    sent = sent_by(page, "look-form", seen="1", reason="Used in the workshop")
    answer = client.post(many_address(key), sent)

    assert answer.url == LIST
    assert notices_of(answer) == ["3 products counted. 2 were not what the system said."]
    assert {(count.product.name, count.quantity, count.reason) for count in counts(office)} == {
        ("5W-30 Castrol Edge", Decimal("8.5"), "Used in the workshop"),
        ("Mann HU 816 x", 4, "Used in the workshop"),
        ("Blue ready mix", 5, ""),
    }


def test_stock_9_a_look_with_less_only_does_not_speak_of_a_purchase(client, oil):
    page = client.post(many_address(), {box(oil): "8", f"said-{oil.pk}": "10.00"})

    assert "There is more than the system says." not in page.text


def test_stock_9_a_count_where_all_agree_asks_nothing_more(client, office, oil):
    key = uuid.uuid7()
    page = client.post(many_address(key), {box(oil): "10", f"said-{oil.pk}": "10.00"})

    look = card_of(content(page), "count-look")
    assert "1 product is as the system says." in look
    assert "reason" not in look
    assert " autofocus>Save count</button>" in look

    answer = client.post(many_address(key), sent_by(page, "look-form", seen="1"))
    assert notices_of(answer) == ["1 product counted."]


def test_stock_9_the_look_comes_back_until_the_reason_is_typed(client, office, oil):
    key = uuid.uuid7()
    page = client.post(many_address(key), {box(oil): "8", f"said-{oil.pk}": "10.00"})

    html = content(client.post(many_address(key), sent_by(page, "look-form", seen="1")))

    assert is_open(html, "count-look")
    assert "Type why the count is different." in card_of(html, "count-look")
    assert not counts(office).exists()


def test_stock_12_only_the_product_that_moved_comes_back_empty(client, office, oil):
    other = a_product(office, "0W-20 Mobil 1", number=5)
    key = uuid.uuid7()
    sent = sent_by(client.get(many_address(key)), "count-form") | {box(oil): "9", box(other): "4"}
    used(oil, 2)

    page = client.post(many_address(key), sent)

    html = content(page)
    assert 'id="count-look"' not in html
    assert f'id="count-counted-{oil.pk}_error">{MOVED}</p>' in html
    again = sent_by(page, "count-form")
    assert (again[box(oil)], again[f"said-{oil.pk}"]) == ("", "8.00")
    assert (again[box(other)], again[f"said-{other.pk}"]) == ("4", "5.00")
    # Counted again, the two are saved together.
    page = client.post(many_address(key), again | {box(oil): "7"})
    client.post(many_address(key), sent_by(page, "look-form", seen="1", reason="Spilled"))
    assert {count.quantity for count in counts(office)} == {7, 4}


def test_stock_12_a_number_that_moves_in_the_moment_of_the_save_comes_back_too(
    client, office, oil, monkeypatch
):
    """The page read the number, then a part was taken, and only the service sees it."""

    def a_part_is_taken_first(*args, **kwargs):
        used(oil, 2)
        return services.count_stock(*args, **kwargs)

    monkeypatch.setattr(
        views,
        "_save_count",
        lambda request, key, form, typed: a_part_is_taken_first(
            request.workshop, request.branch, key, request.user, typed, reason="Spilled"
        ),
    )
    sent = {box(oil): "9", f"said-{oil.pk}": "10.00", "seen": "1", "reason": "Spilled"}

    html = content(client.post(many_address(), sent))

    assert MOVED in html
    assert "The system says 8</span>" in html
    assert not counts(office).exists()


def test_stock_5_a_product_turned_off_meanwhile_says_so_in_its_row(client, office):
    oil = a_product(office)
    client.post(address("turn_off_product", oil))

    html = content(client.post(many_address(), {box(oil): "3", f"said-{oil.pk}": "0.00"}))

    assert "It is turned off now, so it cannot be counted." in html
    assert 'id="count-look"' not in html


def test_stock_9_a_send_with_nothing_typed_says_so(client, office, oil):
    html = content(client.post(many_address(), {box(oil): "", f"said-{oil.pk}": "10.00"}))

    assert "Type how many are really there, for one product or more." in html
    assert not counts(office).exists()


def test_stock_9_a_wrong_box_keeps_the_others_and_takes_the_keyboard(client, office, oil):
    other = a_product(office, "0W-20 Mobil 1", number=5)
    sent = sent_by(client.get(many_address()), "count-form")

    page = client.post(many_address(), sent | {box(other): "4", box(oil): "nine"})

    html = content(page)
    assert sent_by(page, "count-form")[box(other)] == "4"
    assert re.findall(r'name="([^"]+)"[^>]* autofocus', html) == [box(oil)]
    assert 'aria-invalid="true"' in html


def test_stock_12_a_double_tap_on_the_look_counts_once(client, office, oil):
    key = uuid.uuid7()
    page = client.post(many_address(key), {box(oil): "8", f"said-{oil.pk}": "10.00"})
    sent = sent_by(page, "look-form", seen="1", reason="Spilled")

    first, again = (client.post(many_address(key), sent) for _ in range(2))

    assert counts(office).count() == 1
    assert again.url == first.url == LIST
    assert notices_of(again) == ["1 product counted. 1 was not what the system said."] * 2


def test_stock_12_an_old_page_sent_again_says_nothing_was_saved(client, office, oil):
    key = uuid.uuid7()
    sent = {box(oil): "8", f"said-{oil.pk}": "10.00", "seen": "1", "reason": "Spilled"}
    client.post(many_address(key), sent)

    again = client.post(many_address(key), sent | {box(oil): "7"})

    assert counts(office).count() == 1
    assert (again.url, notices_of(again)[-1].startswith(USED)) == (LIST, True)


def test_stock_12_a_page_opened_again_after_its_count_gets_a_new_key(client, oil):
    """A send from it would be refused, because its key is used."""
    key = uuid.uuid7()
    sent = {box(oil): "10", f"said-{oil.pk}": "10.00", "seen": "1"}
    client.post(many_address(key), sent)

    answer = client.get(many_address(key))

    assert answer.status_code == 302
    assert answer.url != many_address(key)
    assert client.get(answer.url).status_code == 200


def test_stock_9_another_workshops_product_is_no_row_of_the_page(client, office, oil):
    theirs = ProductFactory(name="Theirs")
    sent = {box(theirs): "3", f"said-{theirs.pk}": "0.00", "seen": "1", "reason": "Why"}

    html = content(client.post(many_address(), sent))

    assert "Theirs" not in html
    assert not StockMovement.objects.filter(product=theirs).exists()


def test_stock_9_count_stock_has_the_lists_own_pages(client, office):
    ProductFactory.create_batch(
        PRODUCTS_TO_A_PAGE + 1,
        workshop=office.workshop,
        category=CategoryFactory(workshop=office.workshop),
    )
    key = uuid.uuid7()

    html = content(client.get(many_address(key)))

    assert html.count('<li class="stock-row') == 100
    assert f'<a class="btn list-pages__next" href="{many_address(key)}?page=2">' in html


def test_count_stock_with_no_product_says_so(client, office):
    html = content(client.get(many_address()))

    assert "Nothing to count" in html
    assert "A count changes the numbers." not in html


# Count history.


def test_stock_56_count_history_says_who_found_what_and_why(client, office, oil):
    common = {"workshop": office.workshop, "product": oil, "typed_by": office.user, "counted": True}
    StockMovementFactory(quantity=8, said=10, reason="Spilled while filling", **common)
    StockMovementFactory(quantity=8, **common)

    html = content(client.get(HISTORY))

    (row,) = re.findall(r'<li class="move">(.*?)</li>', html, flags=re.DOTALL)
    who = office.user.shown_name()
    assert words_of(row).split(" ", 3)[3] == (
        f"5W-30 Castrol Edge 8 litres counted, the system said 10. Spilled while filling. {who} -2"
        " &#8377; 200"
    )
    assert f'<a class="move__what" href="{address("product", oil)}">' in row
    assert '<span class="title-count num">1 count</span>' in html


def test_stock_56_with_no_count_that_differed_it_says_so(client, office):
    assert "No count has differed" in content(client.get(HISTORY))
