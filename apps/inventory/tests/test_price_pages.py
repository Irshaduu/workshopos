"""The prices on the stock's pages (docs/rules/stock.md): a product's cost, its selling price and
what is left on each one, the mark Cost went up with its two ways on, what a count found in rupees,
and who sees which of them. The rules themselves are tested at their selectors and services
(test_costs.py, test_prices.py); the card that opens at its box, in tests/e2e/test_stock.py.
"""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory, UserFactory
from apps.core.tests.page_reader import notices_of
from apps.inventory.models import Product, Unit
from apps.inventory.tests.factories import StockMovementFactory
from apps.inventory.tests.test_pages import (
    LIST,
    a_product,
    address,
    card_of,
    content,
    edited,
    new_address,
    part_of,
    row_of,
    signed_in,
    typed,
    words_of,
)

pytestmark = pytest.mark.django_db

D = Decimal
COUNT_HISTORY = "/stock/count-history/"
COST_WENT_UP = f"{LIST}?show=cost-went-up"


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


def days_ago(days):
    return timezone.now() - timedelta(days=days)


def came_in(product, ago, cost, quantity=10):
    return StockMovementFactory(
        workshop=product.workshop,
        product=product,
        quantity=quantity,
        cost=cost,
        happened_at=days_ago(ago),
    )


def counted(product, number, said, reason="Spilled"):
    return StockMovementFactory(
        workshop=product.workshop,
        product=product,
        counted=True,
        quantity=D(number),
        said=D(said),
        reason=reason,
    )


def priced(member, price=1500, *, ago=30, **more):
    """A product with a selling price that Ravi typed so many days ago."""
    ravi = UserFactory(first_name="Ravi")
    return a_product(
        member,
        selling_price=price,
        selling_price_typed_by=ravi,
        selling_price_typed_at=days_ago(ago),
        **more,
    )


def risen(member, **more):
    """One that cost 1,000 as its price was typed, and 1,180 and 1,200 on the last two purchases."""
    product = priced(member, **more)
    came_in(product, 40, 10000)
    came_in(product, 20, 11800)
    came_in(product, 10, 12000)
    return product


def tiles_of(html):
    """Each tile of a product's page, as a person reads it."""
    tiles = part_of(html, '<dl class="tiles">', "</dl>")
    return [words_of(tile) for tile in re.split(r'(?=<div class="tile)', tiles)[1:]]


def rupees(words):
    return words.replace("&#8377;", "Rs")


# The tiles (STOCK-51).


def test_stock_51_the_page_shows_the_cost_the_selling_price_and_what_is_left(client, office):
    oil = priced(office, number=0)
    came_in(oil, 5, 2400, quantity=2)
    came_in(oil, 4, 5000, quantity=5)

    html = content(client.get(address("product", oil)))

    assert [rupees(tile) for tile in tiles_of(html)] == [
        "On the shelf 7 litres",
        "Cost Rs 1,057.14 average paid per litre",
        "Selling price Rs 1,500 per litre",
        "Profit Rs 442.86 per litre 42% on the cost",
    ]
    typed_on = date_format(timezone.localdate(days_ago(30)))
    note = words_of(part_of(html, '<p class="tiles-note">', "</p>"))
    assert note == f"Selling price typed by Ravi on {typed_on} ."


def test_stock_51_sold_below_its_cost_the_page_says_loss(client, office):
    oil = priced(office, 900)
    came_in(oil, 5, 10000)

    html = content(client.get(address("product", oil)))

    assert rupees(tiles_of(html)[-1]) == "Loss Rs 100 per litre 10% under the cost"
    assert '<div class="tile tile--owed"><dt>Loss' in html


def test_stock_42_and_51_with_no_cost_or_no_price_the_page_shows_what_there_is(client, office):
    counted_only = priced(office, name="Grease")
    counted(counted_only, 4, 0, "The first count")
    unpriced = a_product(office, number=10)

    html = content(client.get(address("product", counted_only)))
    assert tiles_of(html)[1] == "Cost Not known no price paid yet"
    assert len(tiles_of(html)) == 3

    html = content(client.get(address("product", unpriced)))
    assert rupees(tiles_of(html)[1]) == "Cost Rs 100 average paid per litre"
    assert tiles_of(html)[2:] == ["Selling price Not typed"]
    # Nobody typed one, so nothing says who.
    assert "tiles-note" not in html


def test_stock_42_free_goods_cost_0_and_no_percent_of_it_is_said(client, office):
    oil = priced(office)
    came_in(oil, 5, 0)

    html = content(client.get(address("product", oil)))

    assert rupees(tiles_of(html)[1]).startswith("Cost Rs 0 ")
    assert rupees(tiles_of(html)[3]) == "Profit Rs 1,500 per litre"
    move = part_of(html, '<ol class="moves">', "</ol>")
    assert '<span class="move__under">Free</span>' in move
    # A cost under half a paisa is no gift.
    came_in(oil, 4, D("0.01"), quantity=10)
    assert "Paid 0 per litre" in content(client.get(address("product", oil)))


def test_stock_4_and_51_every_price_says_the_products_own_unit(client, office):
    hose = priced(office, 120, name="Vacuum hose 4 mm", category="Hose", unit=Unit.METRE)
    came_in(hose, 5, 800)

    words = words_of(content(client.get(address("product", hose))))

    assert "average paid per metre" in words
    assert "Paid 80 per metre" in words
    assert "per unit" not in words


# Cost went up (STOCK-52).


def test_stock_52_the_page_says_why_the_cost_went_up_with_two_ways_on(client, office):
    oil = risen(office)

    html = content(client.get(address("product", oil)))

    notice = part_of(html, '<div class="notice notice--warning cost-went-up">', "</form>")
    # Paid, because cost is only the average, in the tile over it (STOCK-51).
    assert words_of(notice) == (
        "You paid 1,180 and 1,200 per litre on the last 2 purchases. It was 1,000 when the selling "
        "price 1,500 was typed. Change the price Keep 1,500"
    )
    # Change the price opens the product's card at its box, and works with no script too.
    assert f'href="{address("edit_product", oil)}" data-dialog-open="edit-product"' in notice
    box = re.search(r'data-dialog-focus="([^"]+)"', notice)[1]
    assert f'id="{box}"' in card_of(html, "edit-product")


def test_stock_52_two_purchases_at_one_price_are_one_figure(client, office):
    oil = priced(office)
    for ago, cost in ((40, 10000), (20, 12000), (10, 12000)):
        came_in(oil, ago, cost)

    words = words_of(content(client.get(address("product", oil))))

    assert "You paid 1,200 per litre on the last 2 purchases. It was 1,000 when" in words


def test_stock_52_with_no_purchase_before_the_price_the_page_says_what_it_compares_with(
    client, office
):
    """A new product gets its selling price before its first purchase is saved, so nothing had cost
    1,000 yet when that price was typed."""
    oil = priced(office)
    for ago, cost in ((25, 10000), (20, 12000), (10, 12000)):
        came_in(oil, ago, cost)

    words = words_of(content(client.get(address("product", oil))))

    assert (
        "You paid 1,200 per litre on the last 2 purchases. It was 1,000 on the first purchase "
        "after the selling price 1,500 was typed."
    ) in words
    assert "It was 1,000 when" not in words


def test_stock_52_keep_takes_the_mark_away_and_says_the_price_stays(client, office):
    oil = risen(office)
    seen = keep_button_of(client, oil)

    answer = client.post(address("keep_selling_price", oil), {"seen": seen})

    assert answer.url == address("product", oil)
    assert notices_of(answer) == ["The selling price of 5W-30 Castrol Edge stays 1,500."]
    assert "cost-went-up" not in content(client.get(answer.url))
    oil.refresh_from_db()
    assert oil.selling_price_typed_by == office.user
    # A double tap says the same.
    again = client.post(address("keep_selling_price", oil), {"seen": seen})
    assert notices_of(again)[-1] == notices_of(answer)[0]


def keep_button_of(client, product):
    """What the button Keep sends."""
    html = content(client.get(address("product", product)))
    return re.search(r'name="seen" value="([^"]+)">Keep 1,500</button>', html)[1]


def test_stock_52_keep_after_one_more_purchase_saves_nothing_and_shows_the_new_figures(
    client, office
):
    oil = risen(office)
    seen = keep_button_of(client, oil)
    came_in(oil, 2, 14000)

    answer = client.post(address("keep_selling_price", oil), {"seen": seen}, follow=True)

    words = words_of(answer.text)
    assert "Nothing was saved, because its prices moved meanwhile. Look at them again." in words
    assert "You paid 1,200 and 1,400 per litre on the last 2 purchases." in words


def test_stock_52_keep_says_the_price_someone_else_typed_meanwhile(client, office):
    """The mark is gone with the old price, so there is nothing to keep, and the words are true."""
    oil = risen(office)
    seen = keep_button_of(client, oil)
    client.post(address("edit_product", oil), edited(oil, selling_price="1700"))

    answer = client.post(address("keep_selling_price", oil), {"seen": seen})

    assert notices_of(answer)[-1] == "The selling price of 5W-30 Castrol Edge stays 1,700."


def test_stock_52_keep_with_no_selling_price_any_more_says_nothing(client, office):
    oil = risen(office)
    seen = keep_button_of(client, oil)
    client.post(address("edit_product", oil), edited(oil, selling_price=""))
    client.get(address("product", oil))

    answer = client.post(address("keep_selling_price", oil), {"seen": seen})

    assert answer.url == address("product", oil)
    assert notices_of(answer) == []


def test_stock_5_keep_on_a_product_turned_off_meanwhile_saves_nothing(client, office):
    oil = priced(office, is_active=False)

    answer = client.post(address("keep_selling_price", oil), {"seen": ""})

    words = "Nothing was saved, because 5W-30 Castrol Edge is turned off."
    assert notices_of(answer) == [words]


def test_sign_38_a_get_of_the_keeping_address_shows_the_page(client, office):
    oil = risen(office)

    assert client.get(address("keep_selling_price", oil)).status_code == 200

    oil.refresh_from_db()
    assert oil.selling_price_typed_by != office.user


def test_stock_53_the_stock_list_marks_a_product_whose_cost_went_up(client, office):
    oil = risen(office, usually_kept=20)
    a_product(office, "0W-20 Mobil 1", number=15)

    everything = content(client.get(LIST))
    assert "Cost went up</span>" in row_of(everything, oil)
    assert everything.count("Cost went up</span>") == 1
    chip = 'href="/stock/?show=cost-went-up">Cost went up <span class="chips__count '
    assert f'{chip}chips__count--waits num">1</span>' in everything

    html = content(client.get(COST_WENT_UP))
    # What to do comes first.
    note = (
        "Check the selling price of these. You paid more for each on its last 2 purchases, and its "
        "selling price is still the same. Open one to change it or keep it. The biggest rise is "
        "first."
    )
    assert note in words_of(html)
    assert html.count('<li class="cost-card"') == 1
    card = words_of(row_of(html, oil))
    assert "5W-30 Castrol Edge Engine oil" in card
    money = "You paid 1,000 per litre. Now 1,200, 20% more . You still sell it at 1,500 per litre."
    assert card.endswith(money)
    assert "0W-20 Mobil 1" not in html


def test_stock_53_an_old_price_that_shows_as_0_says_no_percent(client, office):
    """Under half a paisa: a list never fails over one product nobody could price better."""
    oil = priced(office)
    for ago, cost in ((40, "0.01"), (20, 10000), (10, 10000)):
        came_in(oil, ago, D(cost))

    card = words_of(row_of(content(client.get(COST_WENT_UP)), oil))

    assert "You paid 0 per litre. Now 1,000. You still sell it at 1,500 per litre." in card


# Typing the selling price (STOCK-50).


def test_stock_50_office_types_the_selling_price_on_a_products_card(client, office):
    client.post(new_address(), typed(selling_price="1184.25"))
    oil = Product.objects.get(workshop=office.workshop)
    assert (oil.selling_price, oil.selling_price_typed_by) == (D("1184.25"), office.user)

    client.post(address("edit_product", oil), edited(oil, selling_price="1250"))
    oil.refresh_from_db()
    assert oil.selling_price == 1250

    client.post(address("edit_product", oil), edited(oil, selling_price=""))
    oil.refresh_from_db()
    assert (oil.selling_price, oil.selling_price_typed_by) == (None, None)


def test_stock_50_a_wrong_price_comes_back_beside_its_box(client, office):
    html = content(client.post(new_address(), typed(selling_price="0")))

    words = "Type an amount above zero, or leave it empty."
    assert f'id="product-selling_price_error">{words}' in card_of(html, "new-product")


def test_stock_50_the_box_says_it_is_for_one_litre_and_not_for_the_can(client, office):
    oil = a_product(office, number=3)

    card = words_of(card_of(content(client.get(address("edit_product", oil))), "edit-product"))

    assert (
        "Selling price &#8377; per litre What a customer usually pays for 1 litre, not for" in card
    )


# What a count found, in rupees (STOCK-9, STOCK-43, STOCK-56).


def test_stock_9_the_line_under_a_counts_box_says_what_it_is_worth(client, office):
    oil = a_product(office)
    came_in(oil, 5, 10000)

    line = client.get(address("count_difference", oil), {"counted": "8.5"}).text

    assert "1.5 litres less than the system says, worth 1,500." in line


def test_stock_56_count_history_says_what_each_difference_was_worth(client, office):
    oil = a_product(office)
    came_in(oil, 5, 10000)
    counted(oil, 8, 10)

    (row,) = part_of(content(client.get(COUNT_HISTORY)), '<ol class="moves">', "</ol>").split(
        "</li>"
    )[:-1]

    assert rupees(words_of(row)).endswith("-2 Rs 2,000")


def test_stock_56_a_count_whose_gap_a_late_bill_filled_says_what_the_system_says_now(
    client, office
):
    oil = a_product(office)
    came_in(oil, 5, 10000)
    counted(oil, 12, 10, "Found")
    came_in(oil, 3, 2000, quantity=2)

    (row,) = part_of(content(client.get(COUNT_HISTORY)), '<ol class="moves">', "</ol>").split(
        "</li>"
    )[:-1]

    said = "12 litres counted, the system said 10. It says 12 now. Found."
    assert said in words_of(row)
    assert rupees(words_of(row)).endswith("0 Rs 0")


def count_row_of(client, product):
    """The newest count in a product's history, as a person reads it, from its number on."""
    html = content(client.get(address("product", product)))
    moves = part_of(html, '<ol class="moves">', "</ol>")
    rows = [words_of(move) for move in moves.split("</li>")]
    return next(row[row.index("Counted") :] for row in rows if "Counted" in row)


@pytest.mark.parametrize(
    ("came_late", "words"),
    [
        pytest.param(0, "2 litres less than the system said, worth 2,000.", id="as it was counted"),
        pytest.param(
            3,
            "5 litres less than the system says now, worth 5,000. It said 10 then.",
            id="a bill typed since",
        ),
    ],
)
def test_stock_13_a_counts_row_never_says_a_number_the_system_did_not_say(
    client, office, came_late, words
):
    """A bill typed after the count, for a day before it, changes what the count differs by."""
    oil = a_product(office)
    came_in(oil, 5, 10000)
    counted(oil, 8, 10)
    if came_late:
        came_in(oil, 3, came_late * 1000, quantity=came_late)

    assert count_row_of(client, oil).startswith(f"Counted 8 litres {words} Spilled.")


def test_stock_13_a_count_whose_gap_a_late_bill_filled_says_both(client, office):
    oil = a_product(office)
    came_in(oil, 5, 10000)
    counted(oil, 12, 10, "Found")
    came_in(oil, 3, 2000, quantity=2)

    words = "As the system says now. It said 10 then. Found."
    assert count_row_of(client, oil).startswith(f"Counted 12 litres {words}")


def test_stock_42_a_count_says_worth_0_for_free_goods_and_nothing_while_not_known(client, office):
    """So an owner can tell what cost nothing from what has no price paid yet."""
    free, never_bought = a_product(office), a_product(office, "Grease")
    came_in(free, 5, 0)
    counted(free, 8, 10)
    counted(never_bought, 4, 0, "The first count")

    said = count_row_of(client, free)
    assert said.startswith("Counted 8 litres 2 litres less than the system said, worth 0.")
    said = count_row_of(client, never_bought)
    assert said.startswith("Counted 4 litres 4 litres more than the system said. The first count.")

    def line(product, number):
        asked = {"counted": number}
        return words_of(client.get(address("count_difference", product), asked).text)

    assert line(free, "7") == "1 litre less than the system says, worth 0."
    assert line(never_bought, "3") == "1 litre less than the system says."
    html = content(client.get(COUNT_HISTORY))
    rows = part_of(html, '<ol class="moves">', "</ol>").split("</li>")[:-1]
    assert [rupees(words_of(row)).rpartition(" ")[2] for row in rows] == ["+4", "0"]


# Who sees what (STOCK-34, ROLE-16).

#: What each permission shows on a product's page with a cost that went up, a count and goods.
EVERY_PRICE = {
    "the cost's tile": "<dt>Cost</dt>",
    "the selling price's tile": "<dt>Selling price</dt>",
    "who typed it": "tiles-note",
    "what is left": "<dt>Profit</dt>",
    "why the cost went up": "cost-went-up",
    "what goods cost": "Paid 1,200 per litre",
    "what a count is worth": "worth",
    "a rupee sign": "&#8377;",
}


def shown_on(html):
    return {what for what, word in EVERY_PRICE.items() if word in html}


@pytest.fixture
def product_with_every_price(office):
    oil = risen(office)
    counted(oil, 29, 30)
    return oil


def test_role_16_floor_is_sent_no_price_on_any_stock_page(client, office, product_with_every_price):
    """Not one figure, on the list, its chips, the product's page and the line of a count."""
    oil = product_with_every_price
    assert shown_on(content(client.get(address("product", oil)))) == set(EVERY_PRICE)

    client.force_login(MembershipFactory(workshop=office.workshop, role=Role.FLOOR).user)
    pages = [
        client.get(address("product", oil)).text,
        client.get(LIST).text,
        client.get(COST_WENT_UP).text,
        client.get(f"{LIST}?search=castrol", headers={"HX-Request": "true"}).text,
        client.get(address("count_difference", oil), {"counted": "8"}).text,
    ]

    for html in pages:
        assert shown_on(html) == set()
        for figure in ("1,500", "1,000", "1,180", "1,200", "Cost", "Selling", "Paid", "per litre"):
            assert figure not in html
    # The words of a count stand without their rupees.
    assert "Counted 29 litres 1 litre less than the system said. Spilled." in words_of(pages[0])
    assert words_of(pages[-1]) == "21 litres less than the system says."


def test_stock_34_the_cost_and_the_selling_price_are_two_permissions(
    client, office, product_with_every_price, monkeypatch
):
    """With What Office sees, shop prices are hidden from Office and it still sells: so it sees the
    selling price, and nothing that tells what a product costs."""
    oil = product_with_every_price
    monkeypatch.setitem(PERMISSIONS, "inventory.see_cost", frozenset({Role.OWNER}))

    page = content(client.get(address("product", oil)))
    assert shown_on(page) - {"a rupee sign"} == {"the selling price's tile", "who typed it"}
    assert "Cost went up" not in client.get(LIST).text
    assert "&#8377;" not in content(client.get(COUNT_HISTORY))
    assert "worth" not in client.get(address("count_difference", oil), {"counted": "8"}).text

    monkeypatch.setitem(PERMISSIONS, "inventory.see_cost", frozenset({Role.OFFICE}))
    # A price a role may not see it may not type either (ROLE-13).
    for price in ("see_selling_price", "save_selling_price"):
        monkeypatch.setitem(PERMISSIONS, f"inventory.{price}", frozenset({Role.OWNER}))
    page = content(client.get(address("product", oil)))
    assert shown_on(page) - {"a rupee sign"} == {
        "the cost's tile",
        "what goods cost",
        "what a count is worth",
    }
    assert "Cost went up" not in client.get(LIST).text


def test_stock_50_a_role_that_may_not_type_the_price_has_no_box_and_no_way_on(
    client, office, product_with_every_price, monkeypatch
):
    """A store keeper who adds products, and prices none, gets a card with no box for it, and the
    mark with no button. A price sent by hand changes nothing (ROLE-13)."""
    oil = product_with_every_price
    monkeypatch.setitem(PERMISSIONS, "inventory.save_selling_price", frozenset({Role.OWNER}))

    html = content(client.get(address("product", oil)))
    assert "It was 1,000 when the selling price 1,500 was typed." in html
    assert "Change the price" not in html
    assert "Keep 1,500" not in html
    assert "selling_price" not in card_of(html, "edit-product")

    client.post(address("edit_product", oil), edited(oil, name="5W-30", selling_price="1"))
    client.post(new_address(), typed(name="0W-20", selling_price="1"))
    prices = Product.objects.filter(workshop=office.workshop).values_list("name", "selling_price")
    assert dict(prices) == {"5W-30": 1500, "0W-20": None}
    assert client.post(address("keep_selling_price", oil)).status_code == 403


def test_stock_52_keep_is_for_a_role_that_types_the_price_and_sees_what_it_says(
    client, office, product_with_every_price, monkeypatch
):
    """It is no change of the product's card, so it needs no right to one. Its figures are what the
    goods cost, so a role that sees no cost has no mark and no way to send it."""
    oil = product_with_every_price
    seen = keep_button_of(client, oil)
    monkeypatch.setitem(PERMISSIONS, "inventory.save_product", frozenset({Role.OWNER}))

    html = content(client.get(address("product", oil)))
    assert "Change the price" not in html
    assert keep_button_of(client, oil) == seen

    monkeypatch.setitem(PERMISSIONS, "inventory.see_cost", frozenset({Role.OWNER}))
    refused = client.post(address("keep_selling_price", oil), {"seen": seen})
    assert refused.status_code == 403
    oil.refresh_from_db()
    assert oil.selling_price_typed_by != office.user


def test_stock_34_a_role_that_types_the_selling_price_sees_it_too():
    """Its box opens on the price, and Keep's answer says it."""
    assert PERMISSIONS["inventory.save_selling_price"] <= PERMISSIONS["inventory.see_selling_price"]
