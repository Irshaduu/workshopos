"""The wiring of the Stock list and of a product's page (apps/inventory/views.py). The rules
themselves are tested at their service and selector; the count's pages in test_count_pages.py.

Who may open each page, and a product of another workshop: tests/test_permissions.py. The cards over
the page and the search as it is typed in a real browser: tests/e2e/test_stock.py.
"""

import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.inventory.models import Category, Product, StockMovement, Unit
from apps.inventory.selectors import PRODUCTS_TO_A_PAGE
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

LIST = "/stock/"
CHANGE_CATEGORY = "/stock/change-category/"
NAMES = "/stock/category-names/"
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


def a_product(member, name="5W-30 Castrol Edge", category="Engine oil", number=0, **values):
    """A product of this workshop, with so many of it on the shelf."""
    common = {"workshop": member.workshop}
    found = Category.objects.filter(name=category, **common).first()
    product = ProductFactory(
        name=name, category=found or CategoryFactory(name=category, **common), **common, **values
    )
    if number:
        used = number < 0
        StockMovementFactory(product=product, quantity=abs(Decimal(number)), used=used, **common)
    return product


def products(member):
    return Product.objects.for_workshop(member.workshop)


def new_address(key=None):
    return reverse("inventory:new_product", kwargs={"key": key or uuid.uuid7()})


def address(name, product):
    return reverse(f"inventory:{name}", kwargs={"key": product.pk})


def typed(**values):
    """What New product's card sends."""
    right = {
        "category": "Engine oil",
        "name": "5W-30 Castrol Edge",
        "unit": "litre",
        "usually_kept": "60",
        "selling_price": "",
    }
    return right | values


def edited(product, **values):
    """What Edit product's card sends: each box, beside the value its card opened with."""
    opened = {
        "category": product.category.name,
        "name": product.name,
        "unit": product.unit,
        "usually_kept": f"{Decimal(product.usually_kept).normalize():f}",
        "selling_price": "" if product.selling_price is None else f"{product.selling_price:f}",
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


def words_of(html):
    """The words a person reads in a part of a page, without its icons."""
    html = re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def row_of(html, product):
    return part_of(html, f'id="product-{product.pk}"', "</li>")


def card_of(html, card):
    """A card over the page, whole."""
    end = html.index(f'id="{card}"')
    begin = html.rindex("<dialog", 0, end)
    return html[begin : html.index("</dialog>", begin)]


def is_open(html, card):
    return " open>" in card_of(html, card).split("\n")[0]


# The Stock list.


def test_stock_53_each_category_has_its_card_with_a_row_for_each_product(client, office):
    oil = a_product(office, number=15, usually_kept=20)
    a_product(office, "Mann HU 816 x", "Oil filter", number=1, unit=Unit.PIECE, usually_kept=4)

    html = content(client.get(LIST))

    assert 'Stock <span class="title-count num">2</span>' in html
    assert re.findall(r'<h2 class="shelf__name"[^>]*>([^<]+)</h2>', html) == [
        "Engine oil",
        "Oil filter",
    ]
    row = row_of(html, oil)
    assert words_of(row).endswith("> 5W-30 Castrol Edge 15 usually 20 litres")
    assert f'href="{address("product", oil)}"' in row
    # Filled from the left by how full the shelf is, by an attribute the strict CSP lets through.
    assert '<rect width="75" height="1">' in row


@pytest.mark.parametrize(
    ("number", "says", "colour"),
    [(1, "Low", "low"), (0, "None left", "none"), (-2, "Below zero", "below"), (12, "", "")],
)
def test_stock_53_what_a_number_says_is_a_word_never_only_a_colour(
    client, office, number, says, colour
):
    oil = a_product(office, number=number, usually_kept=20)

    row = row_of(content(client.get(LIST)), oil)

    assert ('class="badge' in row) is bool(says)
    assert says in row
    marks = re.findall(r"stock-row--(\w+)", content(client.get(LIST)))
    assert marks == ([colour] if colour else [])


def test_stock_14_low_stock_is_a_chip_with_its_count(client, office):
    a_product(office, "Full", number=20)
    low = a_product(office, "Emptier", number=1)

    html = content(client.get(f"{LIST}?show=low"))

    assert '<a class="chips__one" href="/stock/">All <span' in html
    assert '<a class="chips__one" href="/stock/?show=low" aria-current="true">Low stock' in html
    assert "A quarter or less of what you usually keep, the emptiest first." in html
    assert "Full" not in html
    # One list, so its category stands under its name.
    assert '<span class="stock-row__under">Engine oil</span>' in row_of(html, low)


def test_stock_14_with_nothing_low_the_chip_says_so(client, office):
    a_product(office, number=20)

    assert "Nothing is low" in content(client.get(f"{LIST}?show=low"))


def test_stock_8_below_zero_says_what_to_do_to_who_can_do_it(client, office):
    a_product(office, number=-2)

    shown = words_of(content(client.get(f"{LIST}?show=below")))
    client.force_login(MembershipFactory(workshop=office.workshop).user)
    on_the_floor = words_of(content(client.get(f"{LIST}?show=below")))

    advice = "More was used than was typed in. Is a bill not typed yet? Get it and type it. "
    advice += "If no bill is missing, count it. Do not order by this number."
    assert advice in shown
    assert "More was used than was typed in. Tell the office." in on_the_floor


def test_stock_53_a_chip_with_something_waiting_has_its_count_in_a_bubble(client, office):
    a_product(office, "Emptier", number=1)

    html = content(client.get(LIST))

    waiting = '<span class="chips__count chips__count--waits num">1</span>'
    assert f"Low stock {waiting}" in html
    assert 'All <span class="chips__count num">1</span>' in html


def test_stock_53_the_search_finds_a_product_or_its_category(client, office):
    a_product(office)
    a_product(office, "Mann HU 816 x", "Oil filter")
    a_product(office, "Sonax", "Washer fluid")

    html = content(client.get(f"{LIST}?search=oil"))

    assert 'value="oil"' in html
    assert "2 products found" in html
    assert "Mann HU 816 x" in html
    assert "Sonax" not in html


def test_stock_53_a_search_that_finds_nothing_says_so(client, office):
    a_product(office)

    html = content(client.get(f"{LIST}?search=nothing"))

    assert "No product matches" in html
    assert '<a class="btn" href="/stock/">Clear the search</a>' in html


def test_stock_53_the_search_as_it_is_typed_gets_only_the_list(client, office):
    a_product(office)

    answer = client.get(f"{LIST}?search=castrol&show=low", headers=FROM_HTMX)

    assert "<h1" not in answer.text
    assert "5W-30 Castrol Edge" in answer.text
    assert '<p id="stock-found" hx-swap-oob="innerHTML">1 product found</p>' in answer.text
    # The address becomes the search's own, so Back and a reload come back to it.
    assert answer["HX-Replace-Url"] == "/stock/?search=castrol"


def test_stock_5_the_turned_off_products_come_last_closed_under_their_count(client, office):
    a_product(office)
    off = a_product(office, "Old wiper", "Wiper blade", is_active=False)

    html = content(client.get(LIST))

    closed = part_of(html, '<details class="turned-off">', "</details>")
    assert words_of(closed).startswith("Turned-off products 1 Old wiper Wiper blade Turned off")
    assert address("product", off) in closed
    # The menu's row leads into the closed part, so a browser opens it, after a search too.
    assert 'href="/stock/#turned-off-products"' in html
    assert 'id="turned-off-products"' in closed
    # In no count, and in no chip.
    assert 'Stock <span class="title-count num">1</span>' in html


def test_stock_5_with_none_turned_off_there_is_no_row_and_no_part_for_them(client, office):
    a_product(office)

    assert "Turned-off products" not in content(client.get(LIST))


def test_stock_34_floor_sees_the_list_and_only_looks(client, floor):
    a_product(floor, number=3)
    a_product(floor, "Old wiper", is_active=False)

    html = content(client.get(LIST))

    assert "5W-30 Castrol Edge" in html
    for only_for_the_office in ("card-menu", "<dialog", "Old wiper", "New product", "Count"):
        assert only_for_the_office not in html


def test_stock_34_each_row_of_the_menu_asks_for_its_own_permission(client, floor, monkeypatch):
    """A role added later that looks at the counts, and saves no product, gets just its own row
    (ROLE-5)."""
    a_product(floor)
    monkeypatch.setitem(PERMISSIONS, "inventory.see_count_history", frozenset({Role.FLOOR}))

    html = content(client.get(LIST))

    menu = part_of(html, '<div class="card-menu__list">', "</details>")
    assert words_of(menu) == "Count history"


def test_stock_53_the_menus_rows_in_their_order(client, office):
    a_product(office)
    a_product(office, "Old wiper", is_active=False)

    html = content(client.get(LIST))

    menu = part_of(html, '<div class="card-menu__list">', "</details>")
    # Nothing here counts: that is on a product's own page (STOCK-9).
    assert re.findall(r"</svg>([^<]+)</a>", menu) == [
        "New product",
        "Change a category",
        "Turned-off products",
        "Count history",
    ]


@pytest.mark.parametrize(
    ("role", "words"),
    [
        (Role.OFFICE, "Add what you keep on the shelf, like oil and filters."),
        (Role.FLOOR, "The office adds what the workshop keeps on its shelf."),
    ],
)
def test_a_list_with_no_product_says_so(client, role, words):
    signed_in(client, role)

    html = content(client.get(LIST))

    assert "No products yet" in html
    assert words in html
    # There is nothing to search or to filter.
    for nothing_to_do in ("search__input", "chips__one"):
        assert nothing_to_do not in html


def test_a_list_with_only_turned_off_products_says_so(client, office):
    a_product(office, is_active=False)

    assert "No product is turned on" in content(client.get(LIST))


def test_stock_53_a_hundred_products_to_a_page(client, office):
    ProductFactory.create_batch(
        PRODUCTS_TO_A_PAGE + 1,
        workshop=office.workshop,
        category=CategoryFactory(workshop=office.workshop),
    )

    first, last = (content(client.get(LIST + query)) for query in ("", "?page=2"))

    assert (first.count('<li class="stock-row'), last.count('<li class="stock-row')) == (100, 1)
    assert "Page 1 of 2" in first
    assert '<a class="btn list-pages__next" href="/stock/?page=2">' in first
    assert '<a class="btn list-pages__prev" href="/stock/">' in last


def test_stock_1_and_7_only_this_workshops_products_with_this_branchs_numbers(client, office):
    oil = a_product(office, number=3)
    there = BranchFactory(workshop=office.workshop)
    StockMovementFactory(workshop=office.workshop, branch=there, product=oil, quantity=50)
    ProductFactory(name="Theirs")

    html = content(client.get(LIST))

    assert "Theirs" not in html
    assert '<span class="stock-row__number num">3</span>' in row_of(html, oil)


def test_a_name_can_never_write_into_a_page(client, office):
    name = '"><script>alert(1)</script>'
    escaped = "&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"

    listed = client.post(new_address(), typed(name=name, category=name), follow=True).text
    product = products(office).get()
    page = client.get(address("product", product)).text

    assert (product.name, product.category.name) == (name, name)
    for html in (listed, page):
        assert "<script>alert" not in html
        assert escaped in html


# New product.


def test_stock_6_new_product_saves_it_and_goes_back_to_its_row(client, office):
    key = uuid.uuid7()

    answer = client.post(new_address(key), typed())

    product = products(office).get()
    assert (product.pk, product.name, product.category.name) == (key, typed()["name"], "Engine oil")
    assert (product.unit, product.usually_kept) == (Unit.LITRE, 60)
    assert answer.url == f"/stock/#product-{key}"
    assert notices_of(answer) == ["5W-30 Castrol Edge added."]


def test_stock_6_a_new_product_past_the_first_page_is_found_on_its_own(client, office):
    ProductFactory.create_batch(
        PRODUCTS_TO_A_PAGE,
        workshop=office.workshop,
        category=CategoryFactory(workshop=office.workshop, name="Bulbs"),
    )
    key = uuid.uuid7()

    assert client.post(new_address(key), typed()).url == f"/stock/?page=2#product-{key}"


def test_stock_6_a_double_tap_adds_one_product_and_gets_the_same_answer(client, office):
    key = uuid.uuid7()
    first = client.post(new_address(key), typed())

    again = client.post(new_address(key), typed(category="ENGINE  oil"))

    assert products(office).count() == 1
    assert (again.url, notices_of(again)) == (first.url, notices_of(first) * 2)


@pytest.mark.parametrize(
    ("values", "words", "to_the_page"),
    [
        (
            {"name": "0W-20 Mobil 1"},
            "This form already added 5W-30 Castrol Edge, so 0W-20 Mobil 1 was not saved. "
            "Add 0W-20 Mobil 1 again.",
            False,
        ),
        (
            {"usually_kept": "40"},
            "This form already added 5W-30 Castrol Edge, so what you changed in it was not saved.",
            True,
        ),
    ],
)
def test_stock_6_an_old_card_sent_again_says_it_was_not_saved(
    client, office, values, words, to_the_page
):
    """A page brought back by Back, whose key has saved a product already."""
    key = uuid.uuid7()
    client.post(new_address(key), typed())
    client.get(LIST)

    again = client.post(new_address(key), typed(**values))

    product = products(office).get()
    assert product.usually_kept == 60
    assert notices_of(again) == [words]
    assert again.url == (address("product", product) if to_the_page else LIST)


def test_sign_38_a_get_of_the_saving_address_opens_the_card_or_the_saved_product(client, office):
    key = uuid.uuid7()

    html = content(client.get(new_address(key)))
    assert is_open(html, "new-product")
    assert f'action="{new_address(key)}"' in card_of(html, "new-product")

    client.post(new_address(key), typed())
    assert client.get(new_address(key)).url == address("product", products(office).get())


def test_stock_6_a_refused_card_opens_again_with_what_was_typed(client, office):
    key = uuid.uuid7()

    answer = client.post(new_address(key), typed(unit="piece", usually_kept="2.5"))

    html = content(answer)
    card = card_of(html, "new-product")
    assert answer.status_code == 200
    assert is_open(html, "new-product")
    assert not is_open(html, "change-category")
    assert "A piece is a whole number, like 4." in card
    assert 'value="5W-30 Castrol Edge"' in card
    # The first wrong box takes the keyboard.
    assert re.findall(r'name="(\w+)"[^>]* autofocus', card) == ["usually_kept"]
    assert not products(office).exists()


def boxes_say(card):
    """What the chips beside Usually kept and Selling price say, and the selling price's help. A
    chip that is hidden says nothing."""
    chips = re.findall(r'class="figure-box__unit" aria-hidden="true"( hidden)?>([^<]*)<', card)
    help_text = part_of(card, 'id="product-selling_price_helptext"', "</p>")
    return [words for hidden, words in chips if not hidden], words_of(help_text).split("> ", 1)[-1]


def test_stock_1_a_new_products_unit_is_chosen_and_the_boxes_beside_it_say_it(client, office):
    empty = "Leave it empty if customers do not pay for it, like grease."

    html = content(client.get(LIST))
    card = card_of(html, "new-product")
    assert boxes_say(card) == ([], f"What a customer usually pays for one. {empty}")
    # The page's script then follows the list (inventory/unit.js).
    assert "inventory/unit.js" in client.get(LIST).text
    assert '<select name="unit" class="field__input" data-says-unit required' in card

    # With no script the server says it, once a unit was sent.
    card = card_of(content(client.post(new_address(), typed(name=""))), "new-product")
    litre = "What a customer usually pays for 1 litre, not for the whole can."
    assert boxes_say(card) == (["litre", "per litre"], f"{litre} {empty}")


def test_stock_1_a_product_is_not_saved_until_its_unit_is_chosen(client, office):
    html = content(client.post(new_address(), typed(unit="")))

    card = card_of(html, "new-product")
    assert is_open(html, "new-product")
    assert '<p class="field__error" id="product-unit_error">Choose its unit.</p>' in card
    assert re.findall(r'name="(\w+)"[^>]* autofocus', card) == ["unit"]
    assert not products(office).exists()


def test_stock_3_another_spelling_asks_in_its_own_category_and_enter_asks_again(client, office):
    """One shop's own bills print one oil as 5W30 and as 5W-30."""
    oil = a_product(office)
    key, boxes = uuid.uuid7(), typed(name="5W30 Castrol Edge")

    card = card_of(content(client.post(new_address(key), boxes)), "new-product")

    words = "5W-30 Castrol Edge is already there, in Engine oil. Is it the same product?"
    assert words in words_of(card)
    assert f'href="{address("product", oil)}">Yes, open that one</a>' in card
    # Enter in a box presses the form's first submit button, which is no answer.
    first, *_rest, last = re.findall(r'<button[^>]*type="submit"[^>]*>', card)
    assert 'class="enter-first"' in first
    assert "name=" not in first
    assert f'name="another" value="{oil.pk}"' in last
    # The question has the keyboard, so it is in view at the end of the card, and no box has it.
    assert re.findall(r"<(\w+)[^>]* autofocus", card) == ["div"]
    assert products(office).count() == 1

    client.post(new_address(key), boxes | {"another": str(oil.pk)})
    assert products(office).get(pk=key).name == "5W30 Castrol Edge"


def test_stock_3_a_taken_name_says_so_beside_its_box(client, office):
    a_product(office, is_active=False)

    html = content(client.post(new_address(), typed(name="5w-30 castrol EDGE")))

    card = card_of(html, "new-product")
    error = '<p class="field__error" id="product-name_error">This category already has a product'
    assert error in card
    assert "Is it the same product?" not in card


def test_stock_3_a_name_in_another_category_asks_and_each_answer_works(client, office):
    other = a_product(office, "Bosch", "Wiper blade", is_active=False)
    key, boxes = uuid.uuid7(), typed(name="bosch", category="Spark plug")

    card = card_of(content(client.post(new_address(key), boxes)), "new-product")

    assert "Bosch is already there, in Wiper blade. Is it the same product? It is turned off." in (
        words_of(card)
    )
    assert f'href="{address("product", other)}">Yes, open that one</a>' in card
    assert "Add product" not in card
    assert not Category.objects.filter(name="Spark plug").exists()

    assert f'name="another" value="{other.pk}">No, it is another product</button>' in card
    client.post(new_address(key), boxes | {"another": str(other.pk)})
    assert products(office).get(pk=key).category.name == "Spark plug"


# What the Category box offers.


def rows_offered(response):
    """Each row of the list: what it says, and the name that a tap on it puts in the box."""
    rows = re.findall(r"<button[^>]*>.*?</button>", response.text, re.DOTALL)
    assert all('type="button" role="option"' in row for row in rows)
    return [(words_of(row), re.search(r'data-name="([^"]*)"', row)[1]) for row in rows]


def test_name_25_and_26_the_box_is_answered_with_the_categories_and_what_is_new(client, office):
    a_product(office)
    a_product(office, "Mann HU 816 x", "Oil filter")

    everything = client.get(NAMES, headers=FROM_HTMX)
    assert rows_offered(everything) == [("Engine oil", "Engine oil"), ("Oil filter", "Oil filter")]
    assert 'data-says="2 categories"' in everything.text

    a_new_one = client.get(NAMES, {"category": " Engine  oils"}, headers=FROM_HTMX)
    assert rows_offered(a_new_one) == [
        ("Engine oil", "Engine oil"),
        ("New category: Engine oils", "Engine oils"),
    ]
    assert 'data-says="1 category. New category: Engine oils"' in a_new_one.text


def test_name_26_a_typed_word_is_never_html(client, office):
    answer = client.get(NAMES, {"category": '"><b>Oil</b>'}, headers=FROM_HTMX)

    assert "<b>" not in answer.text
    assert 'data-name="&quot;&gt;&lt;b&gt;Oil&lt;/b&gt;"' in answer.text


@pytest.mark.parametrize("card", ["new-product", "edit-product"])
def test_name_25_each_card_has_the_box_with_its_list_and_their_script(client, office, card):
    product = a_product(office)
    address_of_it = LIST if card == "new-product" else address("product", product)

    html = client.get(address_of_it).text

    box = re.search(r'<input[^>]*name="category"[^>]*>', card_of(html, card))[0]
    names = re.search(r'aria-controls="([^"]+)"', box)[1]
    assert f'id="{names}" role="listbox"' in card_of(html, card)
    for script in ("vendor/htmx/htmx.min.js", "js/name-list.js"):
        assert f'src="/static/{script}"' in html
    # Its names come only once they are asked for.
    assert 'role="option"' not in html


def test_name_25_a_first_product_has_them_too(client, office):
    """An empty Stock list has no search, which brings htmx on a full one."""
    assert 'src="/static/vendor/htmx/htmx.min.js"' in client.get(LIST).text


# Change a category.


def test_stock_2_a_category_gets_a_new_name_for_every_product(client, office):
    oil = a_product(office)
    a_product(office, "0W-20 Mobil 1")

    answer = client.post(CHANGE_CATEGORY, {"category": oil.category.pk, "name": "Motor oil"})

    assert (answer.url, notices_of(answer)) == (LIST, ["2 products are in Motor oil now."])
    assert {product.category.name for product in products(office)} == {"Motor oil"}


def test_stock_2_a_name_that_is_there_asks_before_the_products_move(client, office):
    typo = a_product(office, "0W-20 Mobil 1", "Engin oil")
    oil = a_product(office)
    boxes = {"category": typo.category.pk, "name": "engine oil"}

    html = content(client.post(CHANGE_CATEGORY, boxes))

    card = card_of(html, "change-category")
    assert is_open(html, "change-category")
    assert not is_open(html, "new-product")
    assert "Engine oil is already there. Move 1 product to it?" in words_of(card)
    assert f'name="into" value="{oil.category.pk}">Yes, move them</button>' in card
    # Enter in a box asks again, and never moves them.
    assert 'class="enter-first"' in re.findall(r'<button[^>]*type="submit"[^>]*>', card)[0]

    answer = client.post(CHANGE_CATEGORY, boxes | {"into": str(oil.category.pk)})
    assert notices_of(answer)[-1] == "1 product is in Engine oil now."
    typo.refresh_from_db()
    assert typo.category == oil.category


def test_stock_2_a_refused_move_says_why_beside_the_name(client, office):
    typo = a_product(office, category="Engin oil")
    a_product(office)

    html = content(
        client.post(
            CHANGE_CATEGORY,
            {"category": typo.category.pk, "name": "Engine oil", "into": "not a key"},
        )
    )
    assert "Move 1 product to it?" in html
    into = products(office).exclude(pk=typo.pk).get().category.pk
    html = content(
        client.post(
            CHANGE_CATEGORY, {"category": typo.category.pk, "name": "Engine oil", "into": into}
        )
    )

    words = "Both categories have 5W-30 Castrol Edge. Change one name first, then move them."
    assert f'id="category-name_error">{words}' in html


def test_sign_38_a_get_of_change_a_category_opens_its_card(client, office):
    assert is_open(content(client.get(CHANGE_CATEGORY)), "change-category")


# A product's page.


def test_stock_13_a_products_page_shows_its_number_and_all_that_moved_it(client, office):
    oil = a_product(office, usually_kept=60)
    common = {"workshop": office.workshop, "product": oil, "typed_by": office.user}
    now = timezone.now()
    StockMovementFactory(quantity=50, happened_at=now - timedelta(days=3), **common)
    StockMovementFactory(used=True, quantity=6, happened_at=now - timedelta(days=2), **common)
    StockMovementFactory(
        counted=True, quantity=43, said=44, reason="Spilled", happened_at=now, **common
    )

    html = content(client.get(address("product", oil)))

    assert "Engine oil, usually 60 litres" in html
    tile = part_of(html, '<div class="tile tile--main', "</div>")
    assert words_of(tile) == "On the shelf 43 litres"
    assert "tile--low" not in tile
    moves = part_of(html, '<ol class="moves">', "</ol>").split("</li>")[:-1]
    who = office.user.shown_name()
    said = [words_of(move).split(" ", 3) for move in moves]
    assert [words for *_day, words in said] == [
        f"by {who} Counted 43 litres 1 litre less than the system said, worth 20. Spilled. -1 then "
        "43",
        "Used -6 then 44",
        "Came in Paid 20 per litre +50 then 50",
    ]
    # Who counted stands with the day.
    assert said[0][2].endswith(",")


@pytest.mark.parametrize(
    ("number", "unit_line", "colour"),
    [
        (2, "litres, low", "tile--low"),
        (1, "litre, low", "tile--low"),
        (0, "litres", "tile--none"),
        (-2, "litres, below zero", "tile--low"),
    ],
)
def test_stock_8_and_14_the_number_says_what_it_means(client, office, number, unit_line, colour):
    oil = a_product(office, number=number)

    html = content(client.get(address("product", oil)))

    tile = part_of(html, '<div class="tile tile--main', "</div>")
    assert words_of(tile) == f"On the shelf {number} {unit_line}"
    assert colour in tile


@pytest.mark.parametrize(
    ("role", "number", "words"),
    [
        (Role.OFFICE, 0, "None left. Is a bill not typed yet? Get it and type it."),
        (Role.FLOOR, 0, "None left. If some are there, tell the office."),
        (Role.OFFICE, -2, "If no bill is missing, count it. Do not order by this number."),
        (Role.FLOOR, -2, "More was used than was typed in. Tell the office."),
    ],
)
def test_stock_8_at_zero_or_below_it_the_page_says_what_to_do(client, role, number, words):
    member = signed_in(client, role)
    oil = a_product(member, number=number)

    assert words in words_of(content(client.get(address("product", oil))))


def test_stock_13_a_product_nothing_moved_says_so(client, office):
    assert "Nothing has moved yet" in content(client.get(address("product", a_product(office))))


def test_stock_34_floor_sees_a_products_page_and_changes_nothing(client, floor):
    oil = a_product(floor, number=3)

    html = content(client.get(address("product", oil)))

    assert "Came in" in html
    for only_for_the_office in ("card-menu", "<dialog", "<form", "htmx"):
        assert only_for_the_office not in html


def test_stock_5_a_turned_off_products_page_only_looks_and_turns_it_on(client, office):
    oil = a_product(office, is_active=False)

    html = content(client.get(address("product", oil)))

    assert "Turned off. Turn it on first, to change it or count it." in html
    assert "<dialog" not in html
    menu = part_of(html, '<div class="card-menu__list">', "</details>")
    assert words_of(menu) == "Turn on"
    assert f'action="{address("turn_on_product", oil)}"' in html
    # Nobody buys it any more, so 0 is no alarm.
    assert "tile--none" not in html
    assert "None left" not in html


# Edit product, Turn off and Turn on.


def test_stock_54_edit_product_saves_only_what_this_person_changed(client, office):
    oil = a_product(office, usually_kept=20)
    sent = edited(oil, name="5W-30 Castrol")
    products(office).update(usually_kept=40)

    answer = client.post(address("edit_product", oil), sent)

    assert (answer.url, notices_of(answer)) == (
        address("product", oil),
        ["5W-30 Castrol updated."],
    )
    oil.refresh_from_db()
    assert (oil.name, oil.usually_kept) == ("5W-30 Castrol", 40)


def test_stock_54_a_card_with_nothing_changed_says_so(client, office):
    oil = a_product(office)

    answer = client.post(address("edit_product", oil), edited(oil))

    assert notices_of(answer) == ["Nothing changed, so nothing was saved."]


def test_stock_54_a_refused_change_opens_its_card_again(client, office):
    oil = a_product(office)

    html = content(client.post(address("edit_product", oil), edited(oil, usually_kept="0")))

    assert is_open(html, "edit-product")
    assert not is_open(html, "count-product")
    assert "Type a quantity above zero." in card_of(html, "edit-product")


def test_stock_3_a_changed_name_asks_about_another_category(client, office):
    other = a_product(office, "Bosch", "Wiper blade")
    oil = a_product(office)
    sent = edited(oil, name="Bosch")

    card = card_of(content(client.post(address("edit_product", oil), sent)), "edit-product")
    assert "Bosch is already there, in Wiper blade. Is it the same product?" in words_of(card)

    client.post(address("edit_product", oil), sent | {"another": str(other.pk)})
    oil.refresh_from_db()
    assert oil.name == "Bosch"


def test_stock_4_the_unit_of_a_product_that_has_moved_is_a_word(client, office):
    still, moved = a_product(office), a_product(office, "0W-20", number=3)

    assert '<select name="unit"' in content(client.get(address("edit_product", still)))
    html = content(client.get(address("edit_product", moved)))
    assert '<select name="unit"' not in html
    assert '<p class="fixed-unit">litre</p>' in html


def test_stock_4_a_unit_changed_on_a_card_open_while_the_product_moved_is_refused(client, office):
    """Never dropped in silence, as if it was saved."""
    oil = a_product(office)
    sent = edited(oil, unit="piece")
    StockMovementFactory(workshop=office.workshop, product=oil)

    html = content(client.post(address("edit_product", oil), sent))

    words = "Its unit is fixed now, because its stock has moved."
    assert f'id="edit-unit_error">{words}' in html
    # With its unit as it was, the same card saves the rest.
    client.post(address("edit_product", oil), edited(oil, name="5W-30"))
    oil.refresh_from_db()
    assert (oil.name, oil.unit) == ("5W-30", Unit.LITRE)


def test_stock_5_a_card_open_while_the_product_was_turned_off_saves_nothing(client, office):
    oil = a_product(office)
    sent = edited(oil, name="Other")
    client.post(address("turn_off_product", oil))

    answer = client.post(address("edit_product", oil), sent)

    words = "Nothing was saved, because 5W-30 Castrol Edge is turned off."
    assert notices_of(answer)[-1] == words
    oil.refresh_from_db()
    assert (oil.name, oil.is_active) == ("5W-30 Castrol Edge", False)


def test_stock_5_a_product_is_turned_off_at_zero_and_on_again(client, office):
    oil = a_product(office)

    off = client.post(address("turn_off_product", oil))
    oil.refresh_from_db()
    assert (oil.is_active, notices_of(off)[-1]) == (False, "5W-30 Castrol Edge turned off.")

    on = client.post(address("turn_on_product", oil))
    oil.refresh_from_db()
    assert (oil.is_active, notices_of(on)[-1]) == (True, "5W-30 Castrol Edge turned on.")


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (
            3,
            "On the shelf there are still 3 litres. Use them up, then turn it off. If none is "
            "really there, count it.",
        ),
        (-2, "Its number is below zero, so a bill is not typed yet or a count is wrong."),
    ],
)
def test_stock_5_a_product_that_is_not_at_zero_stays_on_and_says_why(client, office, number, words):
    oil = a_product(office, number=number)

    # The menu's row opens the words already on the page, and the server says the same.
    shown = content(client.get(address("product", oil)))
    assert words in words_of(card_of(shown, "not-turned-off"))
    assert 'data-dialog-open="not-turned-off"' in shown
    html = content(client.post(address("turn_off_product", oil)))
    assert is_open(html, "not-turned-off")
    assert words in words_of(card_of(html, "not-turned-off"))
    oil.refresh_from_db()
    assert oil.is_active


def test_stock_5_another_branchs_shelf_keeps_it_on_and_is_named(client, office):
    oil = a_product(office)
    there = BranchFactory(workshop=office.workshop, name="Calicut")
    StockMovementFactory(workshop=office.workshop, branch=there, product=oil, quantity=4)

    html = content(client.post(address("turn_off_product", oil)))

    words = "In Calicut there are still 4 litres. It is turned off for every branch together"
    assert words in words_of(card_of(html, "not-turned-off"))


@pytest.mark.parametrize("name", ["turn_off_product", "turn_on_product"])
def test_sign_38_a_get_of_the_turning_addresses_changes_nothing(client, office, name):
    oil = a_product(office, is_active=name == "turn_off_product")

    assert client.get(address(name, oil)).status_code == 200

    was = oil.is_active
    oil.refresh_from_db()
    assert oil.is_active is was
    assert not StockMovement.objects.exists()
