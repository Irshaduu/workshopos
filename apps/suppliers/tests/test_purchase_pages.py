"""The wiring of New purchase (apps/suppliers/purchase_views.py): the page, what a send answers
with, the one card that asks, and what the page asks for as a bill is typed. The rules themselves
are tested at their service and check; a purchase's change, its delete and the history in
test_purchase_change_pages.py.

Who may open each page, and a shop of another workshop: tests/test_permissions.py. Enter, leaving,
the search and the cards in a real browser: tests/e2e/test_purchases.py.
"""

import json
import re
import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.inventory.forms import StockSearchForm
from apps.inventory.models import Product, StockMovement, Unit
from apps.inventory.selectors import shelf_of
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.suppliers.models import Purchase
from apps.suppliers.selectors import FOUND_MOST
from apps.suppliers.services import delete_purchase
from apps.suppliers.tests.factories import ShopFactory, ShopPaymentFactory
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    a_row_in,
    ago,
    as_sent,
    branch_of,
    content,
    counted,
    fill,
    part_of,
    question_in,
    save,
    save_answered,
    saved_lines,
    words_of,
)
from apps.workshops.tests.factories import WorkshopFactory

pytestmark = pytest.mark.django_db

FROM_HTMX = {"HX-Request": "true"}
D = Decimal


@pytest.fixture
def member():
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def office(client, member):
    client.force_login(member.user)
    return client


@pytest.fixture
def shop(member):
    return ShopFactory(workshop=member.workshop, stock=True, name="Malabar Lubes")


@pytest.fixture
def oil(member):
    category = CategoryFactory(workshop=member.workshop, name="Engine oil")
    return ProductFactory(workshop=member.workshop, category=category, name="5W-30 Castrol Edge")


@pytest.fixture
def grease(member):
    category = CategoryFactory(workshop=member.workshop, name="Grease")
    return ProductFactory(workshop=member.workshop, category=category, name="Mobil XHP 222")


def new_address(shop, key=None, **query):
    keys = {"key": shop.pk, "new_key": key or uuid.uuid7()}
    asked = "?" + "&".join(f"{name}={value}" for name, value in query.items()) if query else ""
    return reverse("suppliers:new_purchase", kwargs=keys) + asked


def page_of(shop):
    return reverse("suppliers:stock_shop", kwargs={"key": shop.pk})


def typed(office, shop, *lines, total, key=None, **boxes):
    """Opens New purchase, types these lines and the bill's total as a person does, and sends the
    page. It answers with the page's answer, and with what was sent."""
    address, sent = as_sent(office.get(new_address(shop, key)))
    for product, quantity, amount in lines:
        sent = fill(sent, product, quantity, amount)
    sent |= {"total": total} | boxes
    return office.post(address, sent), sent


def answered(office, page, **answers):
    """Sends the page again with its card's own button, and these answers."""
    address, sent = as_sent(page)
    return office.post(address, sent | {"answered": "1"} | answers)


def number_of(product):
    return shelf_of(product.workshop, branch_of(product.workshop), product).number


# The page (STOCK-19, STOCK-20, STOCK-22, STOCK-23).


def test_stock_22_it_lists_what_this_shop_brings_with_every_box_empty(
    office, member, shop, oil, grease
):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800"))
    other = ShopFactory(workshop=member.workshop, stock=True)
    save(member, other, a_bill(a_line(grease, "2", "900")))

    response = office.get(new_address(shop))

    page = content(response)
    rows = part_of(page, 'id="purchase-rows"', "</table>")
    assert ("5W-30 Castrol Edge" in words_of(rows), "Mobil" in words_of(rows)) == (True, False)
    # What each column wants, in the paper's own words, and beside the boxes what one cost last.
    assert (
        "Product Total quantity 2 cans of 5 litres is 10 Total before GST Taxable value or Amount "
        "Price for one with GST"
    ) in words_of(rows)
    assert "last bill was 1,180" in words_of(rows)
    assert (
        "Bought here in the last 12 months. Fill only what is on the bill: an empty row is not "
        "saved. Not in the list? Find it under the list ."
    ) in words_of(page)
    assert "Another product" in words_of(page)
    assert words_of(part_of(page, 'id="lines-typed"', "</span>")).endswith("0 typed")
    assert "No product typed yet" in words_of(page)
    _address, sent = as_sent(response)
    boxes = [value for name, value in sent.items() if name.startswith(("quantity-", "amount-"))]
    assert boxes == ["", ""]
    assert sent["came_on"] == timezone.localdate().isoformat()


def test_stock_4_a_rows_box_says_the_units_own_word_beside_every_number(
    office, member, shop, oil, grease
):
    """Decided 2026-12-23: one word for each unit in a box, as on a count."""
    save(member, shop, a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "900")))
    Product.objects.filter(pk=grease.pk).update(unit=Unit.KILOGRAM)

    page, _sent = typed(office, shop, (oil, "20", ""), (grease, "1", ""), total="")

    rows = part_of(content(page), 'id="purchase-rows"', "</table>")
    said = re.findall(r'class="figure-box__unit" aria-hidden="true">([^<]*)<', rows)
    assert sorted(said) == ["kg", "litre"]


def test_stock_22_a_shops_first_bill_says_to_find_each_product(office, shop, oil):
    """On the go-live day every shop is like this. The words stay while rows are added."""
    first = (
        "Nothing was bought here in the last 12 months. Find each product of the bill below: it "
        "gets a row here, and next time it is in the list. "
    )
    opened = content(office.get(new_address(shop)))
    refused, _sent = typed(office, shop, (oil, "4", ""), total="900")

    for page in (opened, content(refused)):
        assert first in words_of(page)
        assert "Bought here in the last 12 months." not in words_of(page)
        assert "Find a product" in words_of(page)
    # No row, so the page's styles show no bare head (long-row.css).
    assert "<tbody" not in opened


def test_stock_22_a_shop_whose_products_are_all_turned_off_is_told_nothing_untrue(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "10000")))
    Product.objects.filter(pk=oil.pk).update(is_active=False)

    page = words_of(content(office.get(new_address(shop))))

    assert "Find each product of the bill below: it gets a row here" in page
    assert "Nothing was bought here" not in page


def test_stock_20_it_tells_office_to_get_the_bill_first(office, shop):
    page = words_of(content(office.get(new_address(shop))))

    assert "Type it from the shop's bill. If the bill has not come, get it first." in page
    assert "Total on the bill This bill only, without an old balance or a payment." in page
    assert "Not priced" not in page


def test_stock_19_a_purchase_is_saved_and_the_shops_page_opens_at_it(office, member, shop, oil):
    key = uuid.uuid7()

    answer, _sent = typed(
        office,
        shop,
        (oil, "10", "10000"),
        total="11800",
        key=key,
        bill_number="4521",
        bill_date=ago(2).isoformat(),
        came_on=ago(0).isoformat(),
    )

    purchase = Purchase.objects.get(pk=key)
    assert answer.url == f"{page_of(shop)}#purchase-{key}"
    day = date_format(ago(0))
    assert notices_of(answer) == [
        f"Purchase of 11,800 from Malabar Lubes saved. The goods came on {day}."
    ]
    assert (purchase.total, purchase.gst, purchase.bill_number) == (D("11800"), D("1800"), "4521")
    assert (purchase.came_on, purchase.bill_date) == (ago(0), ago(2))
    assert purchase.typed_by == member.user
    assert [(line.product, line.quantity) for line in saved_lines(purchase)] == [(oil, 10)]
    assert number_of(oil) == 10


def test_stock_22_only_the_rows_filled_are_saved(office, member, shop, oil, grease):
    save(member, shop, a_bill(a_line(oil), a_line(grease)))
    key = uuid.uuid7()

    typed(office, shop, (grease, "2", "900"), total="900", key=key)

    lines = saved_lines(Purchase.objects.get(pk=key))
    assert [(line.product, line.quantity, line.amount) for line in lines] == [(grease, 2, 900)]


def test_stock_22_one_product_may_stand_on_two_rows(office, shop, oil):
    key = uuid.uuid7()

    typed(office, shop, (oil, "4", "4000"), (oil, "1", "1100"), total="5100", key=key)

    lines = saved_lines(Purchase.objects.get(pk=key))
    assert [(line.quantity, line.amount) for line in lines] == [(4, 4000), (1, 1100)]


def test_shop_38_every_answer_keeps_the_period_the_shops_page_was_left_on(office, shop, oil):
    response = office.get(new_address(shop, period="all_time"))
    address, sent = as_sent(response)

    assert f'href="{page_of(shop)}?period=all_time"' in content(response)
    answer = office.post(address, fill(sent, oil, "1", "900") | {"total": "900"})

    assert answer.url.startswith(f"{page_of(shop)}?period=all_time#purchase-")


def test_stock_17_a_new_purchase_of_another_year_is_shown_for_all_time(office, shop, oil):
    """December's bill typed in January: a page of this year alone would not show it."""
    key = uuid.uuid7()
    last_year = {"came_on": ago(800).isoformat()}

    first, sent = typed(office, shop, (oil, "10", "10000"), total="11800", key=key, **last_year)
    a_double_tap = office.post(new_address(shop, key), sent)
    after_back = office.get(new_address(shop, key))

    for answer in (first, a_double_tap, after_back):
        assert answer.url == f"{page_of(shop)}?period=all_time#purchase-{key}"
    assert f'id="purchase-{key}"' in content(office.get(first.url))


# What is refused, in plain words beside its box.


@pytest.mark.parametrize(
    ("lines", "boxes", "said"),
    [
        ([("10", "")], {"total": "900"}, "Type its amount. 0 is free goods."),
        ([("", "900")], {"total": "900"}, "Type how many came."),
        ([], {"total": "900"}, "Type the quantity and the amount of each product on the bill."),
        ([("10", "900")], {"total": ""}, "Type the total of the bill."),
        (
            [("10", "0")],
            {"total": "900"},
            "Every product here is free, so the total is 0. If one is not, type its amount.",
        ),
        ([("1", "900")], {"total": "900", "came_on": ""}, "Type the day the goods came."),
        (
            [("1", "900.555")],
            {"total": "900"},
            "An amount has at most 10 digits before the point and 2 after.",
        ),
    ],
)
def test_stock_22_a_refused_bill_says_why_and_keeps_what_was_typed(
    office, shop, oil, lines, boxes, said
):
    page, sent = typed(office, shop, *((oil, *line) for line in lines), **boxes)

    assert page.status_code == 200
    assert said in words_of(content(page))
    assert not Purchase.objects.exists()
    _address, again = as_sent(page)
    kept = {name: value for name, value in sent.items() if name != "csrfmiddlewaretoken"}
    assert {name: again[name] for name in kept} == kept


def test_stock_4_half_a_piece_is_refused_beside_its_box(office, member, shop):
    battery = ProductFactory(workshop=member.workshop, unit=Unit.PIECE)

    page, _sent = typed(office, shop, (battery, "1.5", "9000"), total="9000")

    row = a_row_in(content(page))
    assert 'data-wrong="many">A piece is a whole number, like 4.' in row
    assert not Purchase.objects.exists()


@pytest.mark.parametrize("box", ["came_on", "bill_date"])
def test_stock_27_no_day_of_a_bill_is_in_the_future(office, shop, oil, box):
    tomorrow = ago(-1).isoformat()

    page, _sent = typed(office, shop, (oil, "1", "900"), total="900", **{box: tomorrow})

    error = part_of(content(page), f'id="purchase-{box}_error"', "</p>")
    assert "in the future" in error
    assert not Purchase.objects.exists()


def test_stock_5_a_product_turned_off_meanwhile_says_so_beside_its_box(office, shop, oil):
    address, sent = as_sent(office.get(new_address(shop)))
    oil.is_active = False
    oil.save()

    page = office.post(address, fill(sent, oil, "1", "900") | {"total": "900"})

    said = "5W-30 Castrol Edge is turned off. Turn it on first, on its own page."
    assert said in words_of(a_row_in(content(page)))
    assert not Purchase.objects.exists()


def test_stock_5_what_is_said_of_a_turned_off_product_stays_while_the_rest_is_typed(
    office, shop, oil
):
    page = office.get(new_address(shop))
    _address, sent = as_sent(page)
    Product.objects.filter(pk=oil.pk).update(is_active=False)

    boxes = fill(sent, oil, "1", "900") | {"total": "9"}
    answer = office.post(ask_of(page, 'id="purchase-rows"'), boxes, headers=FROM_HTMX)

    assert "5W-30 Castrol Edge is turned off." in words_of(answer.text)


def test_a_row_for_another_workshops_product_is_none_of_this_page(office, shop):
    theirs = ProductFactory(workshop=WorkshopFactory(), name="Not ours")

    page, _sent = typed(office, shop, (theirs, "1", "900"), total="900")

    assert "Not ours" not in page.text
    assert not Purchase.objects.exists()


# The card that asks (STOCK-11, STOCK-24, STOCK-36, STOCK-37).


def test_stock_24_a_bill_that_says_more_asks_why_and_keeps_the_answer(office, shop, oil):
    key = uuid.uuid7()
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500", key=key)

    card = words_of(question_in(content(page)))
    assert "The products come to 10,000. The bill says 10,500: 500 more. Why?" in card
    assert "Another charge, like transport Kept with this purchase: 500." in card
    assert "GST on these products" in card
    assert "18% of them is 1,800. Empty when the bill adds none." in card
    assert not Purchase.objects.exists()

    answer = answered(office, page, why="charge")

    purchase = Purchase.objects.get(pk=key)
    assert answer.url == f"{page_of(shop)}#purchase-{key}"
    assert (purchase.total, purchase.other_charge, purchase.gst) == (D("10500"), D("500"), 0)


def test_stock_24_a_bill_that_says_less_offers_its_own_answers(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="9500")

    card = words_of(question_in(content(page)))
    assert "The products come to 10,000. The bill says 9,500: 500 less. Why?" in card
    kept = "Kept with this purchase: 500. Not for goods given back."
    assert f"A discount or a credit on the bill {kept}" in card
    assert "Goods given back to the shop are taken off Put them right on the purchase" in card
    assert "Another charge" not in card


@pytest.mark.parametrize(
    ("total", "why", "to_do"),
    [
        ("10500", "car", "Now type the parts for a car in Spare shops: 500."),
        (
            "9500",
            "back",
            "Now change the purchase the goods given back came with: fewer of them, and 500 less "
            "in its total.",
        ),
    ],
)
def test_stock_24_an_answer_that_leaves_something_to_do_says_it(
    office, shop, oil, total, why, to_do
):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total=total)

    answer = answered(office, page, why=why)

    # Either way this purchase is owed for its own products alone.
    assert Purchase.objects.get().total == D("10000")
    said = notices_of(answer)
    assert said[0].startswith("Purchase of 10,000 from Malabar Lubes saved.")
    assert said[1:] == [to_do]


def test_stock_24_something_typed_wrong_saves_nothing_and_keeps_the_page(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500")

    again = answered(office, page, why="wrong")

    assert not Purchase.objects.exists()
    assert 'id="ask"' not in again.text
    assert notices_of(again) == ["Nothing is saved yet. Check each amount and the total."]
    _address, kept = as_sent(again)
    amount = next(value for name, value in kept.items() if name.startswith("amount-"))
    assert (kept["total"], amount) == ("10500", "10000")


def test_stock_24_a_gst_the_bill_prints_is_typed_on_the_card(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="12800")

    # 28% of 10,000 explains it all, so no answer is needed beside it.
    asked = answered(office, page, gst="2800")
    assert "Nothing is left to explain." in words_of(question_in(content(asked)))
    answered(office, asked)

    purchase = Purchase.objects.get()
    assert (purchase.total, purchase.gst, purchase.other_charge) == (D("12800"), D("2800"), 0)


def test_stock_24_a_gst_above_the_products_is_a_slip_and_saves_nothing(office, shop, oil):
    """It would go into what each litre cost: 50,000 on 1,000 of oil."""
    page, _sent = typed(office, shop, (oil, "10", "1000"), total="1500")

    again = answered(office, page, gst="50000", why="discount")

    card = question_in(again.text)
    assert "This is more than the products themselves, 1,000. Type only their GST." in card
    assert 'name="gst" value="50000"' in card
    assert not Purchase.objects.exists()


def test_stock_37_something_typed_wrong_closes_the_card_whatever_the_gst_says(office, shop, oil):
    """1,000 of oil typed as 100, so its true GST of 180 is above it: just when a person goes back
    to check, and that answer saves nothing and needs no other."""
    page, _sent = typed(office, shop, (oil, "10", "100"), total="1180")

    back = answered(office, page, gst="180", why="wrong")

    assert "Nothing is saved yet. Check each amount and the total." in " ".join(notices_of(back))
    assert not Purchase.objects.exists()


def test_stock_24_a_gst_as_big_as_the_products_is_taken(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "1000"), total="2500")

    # The card asks again about what the new GST leaves, and then it is saved.
    asked = answered(office, page, gst="1000", why="charge")
    answered(office, asked, why="charge")

    assert Purchase.objects.get().gst == D("1000")


def test_stock_22_the_product_search_reads_no_more_than_the_stock_lists_does(office, shop, oil):
    longest = StockSearchForm.longest
    asked = {"do": "find", "find": "castrol " + "x" * 5000}

    found = office.get(new_address(shop), asked, headers=FROM_HTMX).text

    assert "x" * (longest - len("castrol ")) in found
    assert "x" * longest not in found


def test_stock_24_the_gst_box_emptied_says_the_bill_adds_none(office, member, shop, oil):
    """The question starts with the usual GST when this shop's last bill had it (STOCK-24)."""
    save(member, shop, a_bill(a_line(oil, "1", "1000"), total="1180", came_on=ago(9)))
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500")
    card = question_in(content(page))
    assert 'name="gst" value="1800"' in card
    assert "The bill says 10,500: 1,300 less. Why?" in words_of(card)

    asked = answered(office, page, gst="")
    assert "The bill says 10,500: 500 more. Why?" in words_of(question_in(content(asked)))
    answered(office, asked, why="charge")

    purchase = Purchase.objects.get(total=D("10500"))
    assert (purchase.gst, purchase.other_charge) == (0, D("500"))


def test_stock_24_a_gst_nobody_can_read_brings_the_card_back_with_its_words(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="12800")

    again = answered(office, page, gst="28 percent", why="charge")

    card = question_in(content(again))
    assert 'id="purchase-gst_error"' in card
    assert 'value="28 percent"' in card
    # Its help is there each time the card comes.
    assert "18% of them is 1,800. Empty when the bill adds none." in words_of(card)
    assert not Purchase.objects.exists()


def test_stock_37_a_card_with_no_answer_comes_again_and_says_so(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500")
    assert "Nothing is saved yet. Answer each question here." not in words_of(content(page))

    again = answered(office, page)

    card = words_of(question_in(content(again)))
    assert "Nothing is saved yet. Answer each question here." in card
    assert not Purchase.objects.exists()


def test_stock_37_what_a_closed_card_still_holds_answers_nothing(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500")
    address, sent = as_sent(page)

    # The card was closed with an answer chosen and a GST half typed, and the page's own button
    # sent the page.
    again = office.post(address, sent | {"why": "charge", "gst": "18 percent"})

    card = question_in(content(again))
    assert "Nothing is saved yet" not in words_of(card)
    assert "18 percent" not in card
    assert not Purchase.objects.exists()


def test_stock_36_one_bill_is_never_saved_twice_unless_it_is_said_to_be_another(
    office, member, shop, oil, grease
):
    older = save(member, shop, a_bill(a_line(oil, "10", "10000"), number="4521"))
    page, _sent = typed(office, shop, (grease, "2", "10000"), total="10000", bill_number="4521")

    card = words_of(question_in(content(page)))
    assert "This bill may be here already" in card
    assert f"{date_format(ago(0))}, bill 4521 , Rs 10,000" in card
    assert "5W-30 Castrol Edge 10 litres" in card
    assert f"Typed by {member.user.shown_name()}," in card

    answer = answered(office, page, twin="same")
    assert answer.url == f"{page_of(shop)}#purchase-{older.pk}"
    assert notices_of(answer) == [
        "Nothing was saved, because it is here already: bill 4521, 10,000."
    ]
    assert Purchase.objects.count() == 1

    answered(office, page, twin="other")
    assert Purchase.objects.count() == 2


def test_stock_36_a_bill_the_shop_changed_opens_the_older_one_to_change_it(
    office, member, shop, oil
):
    older = save(member, shop, a_bill(a_line(oil, "10", "10000"), number="4521"))
    page, _sent = typed(office, shop, (oil, "9", "9000"), total="9000", bill_number="4521")
    assert "The shop changed this bill." in words_of(question_in(content(page)))

    answer = answered(office, page, twin="changed")

    assert f"/purchases/{older.pk}/change/" in answer.url
    assert notices_of(answer) == [
        "Nothing was saved here. This is bill 4521 as it is saved: change it as the new paper says."
    ]
    assert office.get(answer.url).status_code == 200
    assert Purchase.objects.count() == 1


def test_stock_11_goods_of_a_counted_day_ask_whether_they_are_in_the_count(office, shop, oil):
    counted(oil, "12", days_ago=0, hour=0)
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10000")

    card = words_of(question_in(content(page)))
    assert "5W-30 Castrol Edge was counted that day" in card
    assert "Did these goods come before the count or after it?" in card

    answered(office, page, came="after")

    assert number_of(oil) == 22


def test_stock_27_a_count_since_is_told_with_what_the_shelf_will_say(office, shop, oil):
    counted(oil, "12", days_ago=1)
    page, _sent = typed(
        office, shop, (oil, "10", "10000"), total="10000", came_on=ago(3).isoformat()
    )

    said = (
        f"5W-30 Castrol Edge was counted on {date_format(ago(1))}, after these goods came, so the "
        "shelf will then say 12 litres."
    )
    assert said in words_of(question_in(content(page)))

    answered(office, page)

    assert Purchase.objects.count() == 1
    assert number_of(oil) == 12


# Saved once (STOCK-29).


def test_stock_29_a_double_tap_saves_one_and_answers_both_the_same(office, shop, oil):
    key = uuid.uuid7()
    first, sent = typed(office, shop, (oil, "10", "10000"), total="11800", key=key)

    second = office.post(new_address(shop, key), sent)

    assert second.url == first.url
    assert notices_of(second)[-1] == notices_of(first)[0]
    assert (Purchase.objects.count(), number_of(oil)) == (1, 10)


def test_stock_29_an_old_page_sent_again_with_something_else_saves_nothing(office, shop, oil):
    key = uuid.uuid7()
    _first, sent = typed(office, shop, (oil, "10", "10000"), total="11800", key=key)

    answer = office.post(new_address(shop, key), sent | {"total": "10000"})

    assert answer.url == f"{page_of(shop)}?period=all_time"
    assert notices_of(answer)[-1] == (
        "Nothing was saved, because this page had already saved a purchase. Look for it here, "
        "then type this one on New purchase again if it is not there."
    )
    assert Purchase.objects.get().total == D("11800")


def test_stock_29_a_page_whose_purchase_was_deleted_since_never_saves_it_again(
    office, member, shop, oil
):
    key = uuid.uuid7()
    _first, sent = typed(office, shop, (oil, "10", "10000"), total="11800", key=key)
    branch = branch_of(member.workshop)
    delete_purchase(member.workshop, branch, key, uuid.uuid7(), member.user, reason="Typed twice")

    answer = office.post(new_address(shop, key), sent)

    assert "this page had already saved a purchase" in notices_of(answer)[-1]
    assert not Purchase.objects.exists()


def test_stock_29_back_to_a_page_that_saved_opens_the_purchase(office, shop, oil):
    key = uuid.uuid7()
    typed(office, shop, (oil, "10", "10000"), total="11800", key=key)

    assert office.get(new_address(shop, key)).url == f"{page_of(shop)}#purchase-{key}"


def test_stock_29_the_key_of_another_shops_purchase_is_not_found(office, member, shop, oil):
    key = uuid.uuid7()
    typed(office, shop, (oil, "10", "10000"), total="11800", key=key)
    other = ShopFactory(workshop=member.workshop, stock=True)

    assert office.get(new_address(other, key)).status_code == 404
    assert office.post(new_address(other, key), {}).status_code == 404


def test_shop_12_a_turned_off_shop_takes_no_purchase(office, shop, oil):
    address, sent = as_sent(office.get(new_address(shop)))
    shop.is_active = False
    shop.save()

    opened = office.get(new_address(shop))
    answer = office.post(address, fill(sent, oil, "1", "900") | {"total": "900"})

    assert (opened.url, answer.url) == (page_of(shop), page_of(shop))
    assert notices_of(opened) == [
        "Malabar Lubes is turned off. Turn it on first, to change anything on it."
    ]
    assert "Nothing was saved, because Malabar Lubes is turned off." in notices_of(answer)
    assert not Purchase.objects.exists()


# As the bill is typed (STOCK-23, STOCK-24, STOCK-59, STOCK-60). Nothing of it saves.


def ask_of(response, part):
    """The address a part of the page asks its own ask at, as its htmx attribute holds it."""
    found = re.search(rf'{part}[^>]* hx-(?:get|post)="([^"]+)"', response.text)
    return found[1].replace("&amp;", "&")


def read(office, shop, *lines, total="", **boxes):
    """What the page's script gets as these boxes are typed."""
    page = office.get(new_address(shop))
    _address, sent = as_sent(page)
    for product, quantity, amount in lines:
        sent = fill(sent, product, quantity, amount)
    ask = ask_of(page, 'id="purchase-rows"')
    return office.post(ask, sent | {"total": total} | boxes, headers=FROM_HTMX)


def said_in(answer, box):
    """What one part of the answer says, by its id."""
    mark = answer.text.index(f'id="{box}"')
    tag = answer.text[answer.text.rindex("<", 0, mark) + 1 : mark].strip()
    start = answer.text.index(">", mark) + 1
    return words_of(answer.text[start : answer.text.index(f"</{tag}>", start)])


def row_says(answer, product):
    """What the answer says beside the boxes of this product's first row."""
    rows = dict(answer.wsgi_request.POST.items())
    row = next(
        name[4:] for name, key in rows.items() if name[:4] == "row-" and key == str(product.pk)
    )
    return said_in(answer, f"per-{row}")


def test_stock_23_the_server_works_out_each_price_and_the_sum_as_they_are_typed(
    office, member, shop, oil, grease
):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800"))
    ProductFactory(workshop=member.workshop)

    answer = read(office, shop, (oil, "4", "4,200.00"), (grease, "3.000", "1000"), total="6136")

    assert "<html" not in answer.text
    # With GST, as on the product's own page, and the last bill's beside it, 5% away.
    assert row_says(answer, oil) == "1,239 per litre last bill was 1,180"
    # Never bought before: with nothing to compare with, it asks about the number.
    assert row_says(answer, grease) == "393.33 per litre 3 litres, not 3 cans?"
    assert said_in(answer, "lines-typed") == "2 typed"
    assert said_in(answer, "bill-sum") == "2 lines Rs 5,200"
    assert said_in(answer, "bill-says") == "GST 18%: 936."
    assert Purchase.objects.count() == 1


def test_stock_23_the_same_price_as_the_last_bill_says_it_once(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800"))

    # Before the total is typed too, as this shop's last bill had GST.
    answer = read(office, shop, (oil, "4", "4000"))

    assert row_says(answer, oil) == "1,180 per litre"


def test_stock_23_one_litre_is_asked_about_in_its_own_words(office, shop, oil):
    assert (
        row_says(read(office, shop, (oil, "1", "900")), oil)
        == "1,062 per litre 1 litre, not 1 can?"
    )


def test_stock_63_an_empty_amount_is_offered_the_last_bills(office, member, shop, oil, grease):
    save(member, shop, a_bill(a_line(oil, "32", "20603.39"), total="24312"))
    save(
        member,
        ShopFactory(workshop=member.workshop, stock=True),
        a_bill(a_line(grease, "2", "900")),
    )

    answer = read(office, shop, (oil, "16", ""), (grease, "4", ""))

    assert 'data-fill="10,301.70"' in answer.text
    offered = "Fill 10,301.70 for 5W-30 Castrol Edge, at the last bill's price last bill was 759.75"
    assert row_says(answer, oil) == offered
    # Another shop brought this one, so this shop's bill says nothing of it.
    assert row_says(answer, grease) == "last bill was 450"
    # The bill's total is never offered: it finds an amount that was filled in without reading.
    assert answer.text.count("data-fill") == 1
    # An amount nobody can read yet is no empty one.
    assert "data-fill" not in read(office, shop, (oil, "16", "10,3")).text


def test_stock_63_half_a_piece_is_offered_nothing(office, member, shop):
    battery = ProductFactory(workshop=member.workshop, unit=Unit.PIECE)
    save(member, shop, a_bill(a_line(battery, "2", "9000")))

    assert 'data-fill="4,500.00"' in read(office, shop, (battery, "1", "")).text
    assert "data-fill" not in read(office, shop, (battery, "0.5", "")).text


def test_stock_23_a_price_far_from_the_last_one_has_a_mark_and_never_stops_a_save(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "10000")))

    # The rate, typed as the line's amount.
    answer = read(office, shop, (oil, "10", "1000"), total="1000")

    assert "line__price--far" in answer.text
    assert row_says(answer, oil) == "Far from the last price: 100 per litre? last bill was 1,000"
    typed(office, shop, (oil, "10", "1000"), total="1000")
    assert Purchase.objects.count() == 2


@pytest.mark.parametrize(
    ("total", "says"),
    [
        ("11800", "GST 18%: 1,800."),
        ("11800.40", "GST 18%: 1,800. Round off: 0.40."),
        ("9999.60", "Round off: -0.40."),
        ("10000", ""),
        ("10500", "500 more."),
        ("9500", "500 less."),
        ("", ""),
        ("about 11,800", ""),
    ],
)
def test_stock_59_the_line_under_the_total_says_what_the_bill_has_besides(
    office, shop, oil, total, says
):
    answer = read(office, shop, (oil, "10", "10000"), total=total)

    assert said_in(answer, "bill-says") == says


def test_stock_59_a_bill_with_no_gst_after_one_that_had_it_is_marked(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800", came_on=ago(2)))

    answer = read(office, shop, (oil, "4", "4000"), total="4000")

    assert said_in(answer, "bill-says") == "No GST is added here. The last bill had it."
    assert "bill-foot__mark" in answer.text


def test_stock_60_what_was_to_pay_before_this_bill_follows_the_day_the_goods_came(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), came_on=ago(5)))
    ShopPaymentFactory(workshop=member.workshop, shop=shop, amount=D("4000"), paid_on=ago(1))

    said = [
        said_in(read(office, shop, **day), "bill-before")
        for day in (
            {},
            {"came_on": ago(3).isoformat()},
            {"came_on": ago(9).isoformat()},
        )
    ]

    assert said == [
        "To pay before this bill: 6,000.",
        "To pay before this bill: 10,000.",
        "Nothing to pay before this bill.",
    ]
    assert "To pay before this bill: 6,000." in words_of(content(office.get(new_address(shop))))


def test_stock_23_two_figures_in_each_others_box_turn_amber(office, member, shop, oil):
    """10,000 litres for 10 rupees: what one costs rounds to 0, and that is no free goods."""
    save(member, shop, a_bill(a_line(oil, "10", "10000")))

    answer = read(office, shop, (oil, "10,000", "10"))

    assert row_says(answer, oil) == "Far from the last price: 0 per litre? last bill was 1,000"


def test_stock_60_an_advance_before_this_bill_is_said_too(office, member, shop):
    ShopPaymentFactory(workshop=member.workshop, shop=shop, amount=D("4000"))

    assert said_in(read(office, shop), "bill-before") == "Advance before this bill: 4,000."


def test_stock_22_an_amount_of_0_says_free_in_a_word(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil, "10", "10000")))

    answer = read(office, shop, (oil, "1", "0"), (oil, "4", "4000"), total="4000")

    # It is no price, so the last one is not said beside it.
    assert row_says(answer, oil) == "Free goods"
    assert "line__price--far" not in answer.text


@pytest.mark.parametrize(
    ("quantity", "amount", "wrong", "said"),
    [
        ("4", "", "amount", "Type its amount. 0 is free goods."),
        ("", "900", "many", "Type how many came."),
        ("4", "2,95", "amount", "Type it in numbers, like 10600 or 10,600.50."),
        ("4 cans", "900", "many", "Type the quantity in numbers, like 4 or 6.5."),
        ("16.005", "900", "many", "A quantity has at most 6 digits before the point and 2 after."),
    ],
)
def test_stock_22_a_row_half_typed_says_what_it_needs_as_it_is_typed(
    office, shop, oil, quantity, amount, wrong, said
):
    answer = read(office, shop, (oil, quantity, amount), total="900")

    assert "per litre" not in words_of(answer.text)
    assert said_in(answer, "bill-sum") == "No product typed yet"
    # Out of sight until the person has left the row (purchases.css).
    waits = f'<p class="field__error line__waits" data-wrong="{wrong}">{said}</p>'
    assert waits in answer.text
    refused, _sent = typed(office, shop, (oil, quantity, amount), total="900")
    # Sent, it shows at once, in the same place, and the wrong box names it for a screen reader.
    row = a_row_in(refused.text)
    assert f'<p class="field__error" data-wrong="{wrong}">{said}</p>' in row
    box = re.search(r'<input[^>]*aria-invalid="true"[^>]*>', row)[0]
    place = re.search(r'aria-describedby="([^"]+)"', box)[1]
    assert said in words_of(part_of(row, f'id="{place}"', "</div>"))


def test_stock_22_a_row_that_is_right_or_empty_says_nothing_is_wrong(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil, "10", "10000")))

    answer = read(office, shop, (oil, "4", "4000"), (oil, "", ""), total="4000")

    assert "data-wrong" not in answer.text


def test_stock_24_the_cards_words_follow_the_gst_as_it_is_typed(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="13000")
    _address, sent = as_sent(page)
    ask = ask_of(page, 'class="field ask__gst"')

    answer = office.post(ask, sent | {"gst": "2800"}, headers=FROM_HTMX)

    said = "The products and their GST come to 12,800. The bill says 13,000: 200 more. Why?"
    assert said in words_of(answer.text)
    assert "Kept with this purchase: 200." in words_of(answer.text)
    # The card has a new mark of what it says, so an answer to its old words never counts.
    assert 'name="asked"' in answer.text
    assert sent["asked"] not in answer.text
    # A GST nobody can read yet leaves the card as it is.
    half = office.post(ask, sent | {"gst": "28x"}, headers=FROM_HTMX)
    assert (half.status_code, half.content) == (204, b"")


# The search for another product (STOCK-22).


def find(office, shop, words):
    asked = {"do": "find", "find": words}
    return office.get(new_address(shop), asked, headers=FROM_HTMX)


def add(office, shop, product, rows):
    """What the page's script gets for a product that was found, on a page with these rows."""
    sent = rows | {"add": product.pk, "total": "9", "bill_number": "77"}
    return office.post(new_address(shop, do="add"), sent, headers=FROM_HTMX)


def ready_box(answer):
    """The box the answer gives the keyboard to, by its id (suppliers/purchase.js)."""
    return json.loads(answer.headers["HX-Trigger"])["row-ready"]["target"].removeprefix("#")


def test_stock_22_the_search_finds_by_name_and_category_and_offers_a_new_product(
    office, shop, oil, grease
):
    by_name, by_category = find(office, shop, "castrol"), find(office, shop, "grease")

    assert words_of(by_name.text) == "5W-30 Castrol Edge Engine oil New product"
    assert words_of(by_category.text) == "Mobil XHP 222 Grease New product"
    assert words_of(find(office, shop, "nothing like it").text) == "No product matches. New product"
    assert find(office, shop, "").text.strip() == ""


@pytest.mark.parametrize("spelled", ["5W30", "5w-30", "5W 30"])
def test_stock_53_one_oil_is_found_as_any_shops_bill_prints_it(office, shop, oil, grease, spelled):
    assert words_of(find(office, shop, spelled).text) == "5W-30 Castrol Edge Engine oil New product"


def test_stock_22_the_search_says_when_more_match_than_it_shows(office, member, shop, oil):
    for number in range(FOUND_MOST - 1):
        ProductFactory(workshop=member.workshop, category=oil.category, name=f"Oil {number}")
    more = "More match. Type more of the name."
    assert more not in find(office, shop, "engine").text

    ProductFactory(workshop=member.workshop, category=oil.category, name="Oil one more")

    found = find(office, shop, "engine").text
    assert found.count('name="add"') == FOUND_MOST
    # Before New product, so nobody adds an oil that is there.
    assert words_of(found).endswith(f"{more} New product")


def test_stock_22_a_dash_alone_looks_for_nothing(office, shop, oil):
    assert find(office, shop, "-").text.strip() == ""


def test_stock_5_a_turned_off_product_is_not_found(office, shop, oil):
    oil.is_active = False
    oil.save()

    assert "No product matches." in words_of(find(office, shop, "castrol").text)


def test_stock_22_a_found_product_gets_a_row_with_its_last_price(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil, "10", "10000")))

    answer = add(office, shop, oil, {})

    assert "<html" not in answer.text
    # The first row of the page, so it goes into the table itself.
    assert '<hx-partial hx-target="#purchase-rows" hx-swap="beforeend">' in answer.text
    row = a_row_in(answer.text)
    assert f'value="{oil.pk}"' in row
    assert "5W-30 Castrol Edge Engine oil" in words_of(row)
    assert "last bill was 1,000" in words_of(row)
    # Its quantity then has the keyboard.
    assert ready_box(answer) in row


def test_stock_22_a_product_found_again_has_the_keyboard_in_its_empty_row(
    office, shop, oil, grease
):
    """One oil is one row until it is typed. The row is not drawn again, because someone may type
    in it while the answer is on its way."""
    first, second = uuid.uuid7(), uuid.uuid7()
    rows = {f"row-{first}": oil.pk, f"quantity-{first}": "", f"amount-{first}": ""}
    rows |= {f"row-{second}": grease.pk, f"quantity-{second}": "2", f"amount-{second}": "900"}

    answer = add(office, shop, oil, rows)

    assert "hx-partial" not in answer.text
    assert ready_box(answer) == f"purchase-quantity-{first}"


def test_stock_22_a_product_whose_row_is_typed_gets_one_more_right_under_it(
    office, shop, oil, grease
):
    first, second = uuid.uuid7(), uuid.uuid7()
    rows = {f"row-{first}": oil.pk, f"quantity-{first}": "16", f"amount-{first}": "10301.69"}
    rows |= {f"row-{second}": grease.pk, f"quantity-{second}": "", f"amount-{second}": ""}

    answer = add(office, shop, oil, rows)

    assert f'<hx-partial hx-target="#row-{first}" hx-swap="afterend">' in answer.text
    assert ready_box(answer) in a_row_in(answer.text)


@pytest.mark.parametrize("key", ["", "not-a-key", uuid.uuid7()])
def test_a_row_for_no_product_is_not_found(office, shop, key):
    answer = office.post(new_address(shop, do="add"), {"add": key}, headers=FROM_HTMX)

    assert answer.status_code == 404


def test_a_row_for_another_workshops_product_is_not_found(office, shop):
    assert add(office, shop, ProductFactory(), {}).status_code == 404


def test_stock_22_with_no_script_the_page_comes_back_whole_with_what_it_found(office, shop, oil):
    address, sent = as_sent(office.get(new_address(shop, period="all_time")))
    sent |= {"total": "9", "bill_number": "77"}

    found = office.post(f"{address}&do=find", sent | {"find": "castrol"})

    listed = part_of(content(found), 'id="products-found"', "</ul>")
    assert "5W-30 Castrol Edge" in words_of(listed)
    # Looking for a product judges nothing, like the products that are not typed yet.
    assert "field__error" not in content(found)
    _address, kept = as_sent(found)
    assert (kept["total"], kept["bill_number"], kept["find"]) == ("9", "77", "castrol")

    added = office.post(f"{address}&do=add", kept | {"add": str(oil.pk)})

    _address, rows = as_sent(added)
    assert [value for name, value in rows.items() if name.startswith("row-")] == [str(oil.pk)]
    assert (rows["total"], rows["bill_number"]) == ("9", "77")
    assert not Purchase.objects.exists()
    assert re.findall(r'name="(quantity)-[^>]* autofocus', content(added)) == ["quantity"]

    # Found again while its row is empty, that row is the one; once it is typed, one more.
    again = office.post(f"{address}&do=add", rows | {"add": str(oil.pk)})
    assert as_sent(again)[1].keys() == rows.keys()
    typed_in = fill(rows, oil, "16", "900")
    twice = as_sent(office.post(f"{address}&do=add", typed_in | {"add": str(oil.pk)}))[1]
    assert [value for name, value in twice.items() if name.startswith("row-")] == [str(oil.pk)] * 2
    assert list(twice.values()).count("16") == 1


# New product, from a purchase (STOCK-6, STOCK-22).


def product_address(shop, key=None):
    keys = {"key": shop.pk, "new_key": key or uuid.uuid7()}
    return reverse("suppliers:new_product_of_purchase", kwargs=keys)


def product_boxes(**values):
    right = {
        "category": "Engine oil",
        "name": "0W-20 Mobil 1",
        "unit": "litre",
        "usually_kept": "20",
        "selling_price": "1250",
    }
    return right | values


def test_stock_22_a_product_not_found_is_added_on_a_card_and_gets_its_row(office, member, shop):
    card = office.get(product_address(shop), {"find": "  0W-20   Mobil 1 "}, headers=FROM_HTMX)
    assert "<html" not in card.text
    assert 'value="0W-20 Mobil 1"' in card.text

    key = uuid.uuid7()
    for _tap in range(2):
        answer = office.post(product_address(shop, key), product_boxes(), headers=FROM_HTMX)

    product = Product.objects.get()
    assert (product.pk, product.name) == (key, "0W-20 Mobil 1")
    # The card has every box of the Stock list's, the selling price too (STOCK-50).
    assert (product.selling_price, product.selling_price_typed_by) == (1250, member.user)
    assert f'value="{product.pk}"' in answer.text
    # The card goes, and only then its row has the keyboard: nothing behind an open card takes it.
    assert '<div id="asked-card" hx-swap-oob="innerHTML"></div>' in answer.text
    assert ready_box(answer) in a_row_in(answer.text)
    assert not StockMovement.objects.exists()


def test_stock_1_the_card_comes_back_with_what_is_wrong(office, shop):
    answer = office.post(product_address(shop), product_boxes(name=""), headers=FROM_HTMX)

    assert 'id="product-name_error"' in answer.text
    assert 'value="Engine oil"' in answer.text
    assert not Product.objects.exists()


def test_stock_1_the_card_asks_for_its_unit_and_says_the_one_chosen(office, shop):
    """The page has the script that follows the list, because the card comes only when it is asked
    for."""
    assert "inventory/unit.js" in office.get(new_address(shop)).text
    card = office.get(product_address(shop), headers=FROM_HTMX).text
    assert "data-says-unit" in card
    assert card.count('class="figure-box__unit" aria-hidden="true" hidden') == 2

    answer = office.post(product_address(shop), product_boxes(unit=""), headers=FROM_HTMX)
    assert 'id="product-unit_error">Choose its unit.' in answer.text
    assert not Product.objects.exists()

    answer = office.post(product_address(shop), product_boxes(name=""), headers=FROM_HTMX)
    assert "What a customer usually pays for 1 litre, not for the whole can." in answer.text


def test_stock_3_another_spelling_of_an_oil_asks_and_enter_never_answers(office, shop, oil):
    typed_again = product_boxes(name="5W30 Castrol Edge")

    asked = office.post(product_address(shop), typed_again, headers=FROM_HTMX)

    assert "5W-30 Castrol Edge is already there, in Engine oil." in words_of(asked.text)
    assert 'class="enter-first"' in re.findall(r'<button[^>]*type="submit"[^>]*>', asked.text)[0]
    assert re.findall(r"<(\w+)[^>]* autofocus", asked.text) == ["div"]
    assert Product.objects.count() == 1


def test_stock_3_a_name_another_category_has_asks_and_a_yes_gives_that_product_the_row(
    office, shop, grease
):
    typed_again = product_boxes(category="Coolant", name="Mobil XHP 222")
    asked = office.post(product_address(shop), typed_again, headers=FROM_HTMX)
    assert "is already there, in Grease. Is it the same product?" in words_of(asked.text)
    assert Product.objects.count() == 1

    use = office.post(product_address(shop), typed_again | {"use": grease.pk}, headers=FROM_HTMX)
    assert f'value="{grease.pk}"' in use.text
    assert Product.objects.count() == 1

    # The card sends the page's rows too, so a row that waits for this product is the one.
    assert 'hx-include="#purchase-rows input"' in asked.text
    row = uuid.uuid7()
    rows = {f"row-{row}": grease.pk, f"quantity-{row}": "", f"amount-{row}": ""}
    there = office.post(
        product_address(shop), typed_again | rows | {"use": grease.pk}, headers=FROM_HTMX
    )
    assert "hx-partial" not in there.text
    assert ready_box(there) == f"purchase-quantity-{row}"

    another = typed_again | {"another": grease.pk}
    answer = office.post(product_address(shop), another, headers=FROM_HTMX)
    product = Product.objects.exclude(pk=grease.pk).get()
    assert f'value="{product.pk}"' in answer.text


def test_stock_5_a_turned_off_product_of_that_name_is_opened_and_not_put_on_the_bill(
    office, shop, grease
):
    grease.is_active = False
    grease.save()

    typed_again = product_boxes(category="Coolant", name=grease.name)
    answer = office.post(product_address(shop), typed_again, headers=FROM_HTMX)

    assert "It is turned off." in words_of(answer.text)
    assert reverse("inventory:product", kwargs={"key": grease.pk}) in answer.text
    assert 'name="use"' not in answer.text


# What the review of 2026-12-18 found.


def test_stock_29_back_to_the_page_of_a_deleted_purchase_opens_one_that_can_be_saved(
    office, member, shop, oil
):
    """Its key is used for ever, so a whole bill typed under it would be lost."""
    key = uuid.uuid7()
    typed(office, shop, (oil, "10", "10000"), total="11800", key=key)
    branch = branch_of(member.workshop)
    delete_purchase(member.workshop, branch, key, uuid.uuid7(), member.user, reason="Wrong shop")

    address, sent = as_sent(office.get(new_address(shop, key)))
    assert str(key) not in address
    office.post(address, fill(sent, oil, "9", "9000") | {"total": "9000"})

    assert Purchase.objects.get().total == D("9000")


@pytest.mark.parametrize("twin", ["same", "changed"])
def test_stock_36_do_not_save_it_saves_nothing_when_the_older_bill_is_gone_meanwhile(
    office, member, shop, oil, twin
):
    older = save(member, shop, a_bill(a_line(oil, "10", "10000"), number="4521"))
    page, _sent = typed(office, shop, (oil, "9", "9000"), total="9000", bill_number="4521")
    branch = branch_of(member.workshop)
    delete_purchase(
        member.workshop, branch, older.pk, uuid.uuid7(), member.user, reason="Wrong shop"
    )

    again = answered(office, page, twin=twin)

    assert not Purchase.objects.exists()
    assert 'id="ask"' not in again.text
    said = (
        "Nothing was saved. The older bill is not here as it was, so check this one, then save it."
    )
    assert notices_of(again) == [said]
    _address, kept = as_sent(again)
    assert (kept["total"], kept["bill_number"]) == ("9000", "4521")


def test_stock_37_the_same_bill_is_said_only_of_the_one_the_card_showed(office, member, shop, oil):
    older = save(member, shop, a_bill(a_line(oil, "10", "10000"), number="4521"))
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10000", bill_number="4521")
    Purchase.objects.filter(pk=older.pk).update(total=D("12000"), bill_total=D("12000"))

    again = answered(office, page, twin="same")

    # It is asked again, of the bill as it is now.
    card = words_of(question_in(content(again)))
    assert "Rs 12,000" in card
    assert "The shop changed this bill." in card


def test_stock_36_the_same_bill_opens_in_a_period_that_shows_it(office, member, shop, oil):
    """The shop's page was left on a period that does not hold the older bill."""
    older = save(member, shop, a_bill(a_line(oil), number="4521", came_on=ago(40)))
    address, sent = as_sent(office.get(new_address(shop, period="today")))
    page = office.post(
        address, fill(sent, oil, "10", "10000") | {"total": "10000"} | {"bill_number": "4521"}
    )

    answer = answered(office, page, twin="same")

    assert answer.url == f"{page_of(shop)}?period=all_time#purchase-{older.pk}"


def test_stock_37_typing_the_gst_never_takes_an_answer_for_a_count_the_card_did_not_show(
    office, shop, oil
):
    page, _sent = typed(
        office, shop, (oil, "10", "10000"), total="13000", came_on=ago(1).isoformat()
    )
    address, sent = as_sent(page)
    counted(oil, "12", days_ago=0, hour=0)

    drawn = office.post(
        ask_of(page, 'class="field ask__gst"'), sent | {"gst": "2800"}, headers=FROM_HTMX
    )
    token = re.search(r'name="asked" value="([^"]+)"', drawn.text)[1]
    card = {"answered": "1", "asked": token, "gst": "2800", "why": "charge"}
    again = office.post(address, sent | card)

    assert not Purchase.objects.exists()
    assert "the shelf will then say 12 litres" in words_of(question_in(content(again)))


def test_stock_11_goods_of_a_day_with_two_counts_are_asked_when_they_came(
    office, member, shop, oil, grease
):
    counted(oil, "20", days_ago=1, hour=10)
    counted(grease, "5", days_ago=1, hour=16)
    page, _sent = typed(
        office,
        shop,
        (oil, "10", "10000"),
        (grease, "2", "900"),
        total="10900",
        came_on=ago(1).isoformat(),
    )

    card = words_of(question_in(content(page)))
    assert "at different times. When did the goods come?" in card
    assert "5W-30 Castrol Edge, 10:00 AM Mobil XHP 222, 4:00 PM" in card
    between = "They are added to what was counted at 10:00 AM or earlier."
    assert f"After 10:00 AM and before 4:00 PM {between}" in card

    answered(office, page, came="after-1")

    assert (number_of(oil), number_of(grease)) == (30, 5)


def test_stock_6_a_used_card_never_answers_for_another_product(office, shop):
    """The first send was saved, and its answer was lost on the way. The name is corrected, and the
    card is sent again."""
    key = uuid.uuid7()
    office.post(product_address(shop, key), product_boxes(), headers=FROM_HTMX)

    again = office.post(
        product_address(shop, key), product_boxes(name="Shell Rimula"), headers=FROM_HTMX
    )

    said = "This form was used already, so nothing was saved. Check it, then save it again."
    assert said in words_of(again.text)
    assert "hx-partial" not in again.text
    assert Product.objects.count() == 1
    # Under a new key, with what was typed.
    address = re.search(r'hx-post="([^"]+)"', again.text)[1]
    assert str(key) not in address
    answer = office.post(address, product_boxes(name="Shell Rimula"), headers=FROM_HTMX)
    assert f'value="{Product.objects.get(name="Shell Rimula").pk}"' in answer.text


def test_stock_6_a_card_asked_for_under_a_used_key_gets_a_new_one(office, shop):
    """The same link, opened in a tab of its own, saved its product first."""
    key = uuid.uuid7()
    office.post(product_address(shop, key), product_boxes(), headers=FROM_HTMX)

    card = office.get(product_address(shop, key), headers=FROM_HTMX)

    assert str(key) not in re.search(r'hx-post="([^"]+)"', card.text)[1]


# What the check of those fixes found, the same night.


def picked(card):
    """What stands picked on the card, as a browser shows it."""
    return re.findall(r'name="(\w+)" value="([^"]+)" checked', card)


def test_stock_37_a_card_about_another_count_has_nothing_picked(office, shop, oil):
    """After the count was picked for the one at 10. A colleague counts again at 11, with the goods
    in it, so a second tap must not answer for that one."""
    counted(oil, "20", days_ago=1, hour=10)
    page, _sent = typed(
        office, shop, (oil, "10", "10000"), total="10000", came_on=ago(1).isoformat()
    )
    unanswered = answered(office, page, came="")
    counted(oil, "30", days_ago=1, hour=11)

    again = answered(office, unanswered, came="after")

    card = question_in(content(again))
    assert "11:00 AM" in words_of(card)
    assert picked(card) == []
    assert number_of(oil) == 30


def test_stock_37_a_card_that_says_the_same_keeps_what_was_picked(office, shop, oil):
    counted(oil, "20", days_ago=1)
    day = ago(1).isoformat()
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500", came_on=day)

    again = answered(office, page, came="after")

    assert picked(question_in(content(again))) == [("came", "after")]


def test_stock_37_a_card_about_another_bill_has_nothing_picked(office, member, shop, oil):
    """It is another bill was picked for the older one. A colleague saves this paper meanwhile."""
    save(member, shop, a_bill(a_line(oil), number="", came_on=ago(40)))
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10000")
    save_answered(member, shop, a_bill(a_line(oil)), twin="other")

    again = answered(office, page, twin="other")

    assert Purchase.objects.count() == 2
    assert picked(question_in(content(again))) == []


def test_stock_37_a_card_that_misses_one_answer_keeps_the_others(office, member, shop, oil):
    save_answered(member, shop, a_bill(a_line(oil), total="12500", number="4521"), why="charge")
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="10500", bill_number="4521")

    again = answered(office, page, twin="other")

    assert picked(question_in(content(again))) == [("twin", "other")]


def test_stock_24_a_bill_with_parts_for_a_car_says_so_on_the_shops_page(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="12360")

    answer = answered(office, page, why="car")

    words = words_of(content(office.get(answer.url.partition("#")[0])))
    assert "Rs 10,000" in words
    said = "The bill says 12,360, with 2,360 for parts for a car, which belong in Spare shops."
    assert said in words


def test_stock_24_a_bill_less_goods_given_back_says_so_on_the_shops_page(office, shop, oil):
    page, _sent = typed(office, shop, (oil, "10", "10000"), total="9500")

    answer = answered(office, page, why="back")

    said = "The bill says 9,500, because it takes off 500 for goods given back."
    assert said in words_of(content(office.get(answer.url.partition("#")[0])))
