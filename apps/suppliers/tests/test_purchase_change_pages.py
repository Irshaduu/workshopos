"""The wiring of a purchase's change and its delete, of a stock shop's purchase history, and of the
way from a product's page to the purchase its goods came with (apps/suppliers/purchase_views.py,
apps/suppliers/views.py). The rules themselves are tested at their service and selector; New
purchase in test_purchase_pages.py.

Who may open each page, and another workshop's records: tests/test_permissions.py.
"""

import re
import uuid
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from django.urls import reverse
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.audit.selectors import figures_after, figures_before
from apps.core.tests.page_reader import notices_of
from apps.inventory.models import Product
from apps.inventory.selectors import shelf_of
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.suppliers.models import Purchase
from apps.suppliers.selectors import HISTORY_PAGE_SIZE
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    PurchaseLineFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    a_row_in,
    ago,
    as_sent,
    branch_of,
    change,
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


@pytest.fixture
def purchase(member, shop, oil):
    """10 litres for 10,000, with a GST of 1,800, on bill 4521."""
    return save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800", number="4521"))


def page_of(shop):
    return reverse("suppliers:stock_shop", kwargs={"key": shop.pk})


def change_address(purchase, key=None, **asked):
    keys = {"key": purchase.pk, "change_key": key or uuid.uuid7()}
    query = urlencode({"back": purchase.shop_id} | asked)
    return f"{reverse('suppliers:change_purchase', kwargs=keys)}?{query}"


def line_box(purchase, box, index=0):
    """The name of a saved line's box on its purchase's page."""
    return f"{box}-{saved_lines(purchase)[index].pk}"


def retyped(office, purchase, key=None, **boxes):
    """Opens a purchase's change, types over these boxes, and sends the page. `quantity` and
    `amount` are its first line's."""
    address, sent = as_sent(office.get(change_address(purchase, key)))
    for box in ("quantity", "amount"):
        if box in boxes:
            sent[line_box(purchase, box)] = boxes.pop(box)
    return office.post(address, sent | boxes)


def answered(office, page, **answers):
    """Sends the page again with its card's own button, and these answers."""
    address, sent = as_sent(page)
    return office.post(address, sent | {"answered": "1"} | answers)


def number_of(product):
    return shelf_of(product.workshop, branch_of(product.workshop), product).number


# The change opens, and saves only what this person changed (STOCK-28, STOCK-57).


def test_stock_57_the_change_opens_with_every_figure_as_it_is_saved(office, purchase):
    response = office.get(change_address(purchase))

    _address, sent = as_sent(response)
    assert (sent["bill_number"], sent["bill_date"], sent["total"]) == ("4521", "", "11800")
    assert sent["came_on"] == purchase.came_on.isoformat()
    assert sent[line_box(purchase, "quantity")] == "10"
    assert sent[line_box(purchase, "amount")] == "10000"
    page = words_of(content(response))
    assert "Change the purchase Wrong shop? Delete it, then type it at the right one." in page
    assert "GST 18%: 1,800." in page
    assert "1 line Rs 10,000" in page
    assert "Delete this purchase" in page
    # Its own bill is in what is to pay already, so nothing is said of before it (STOCK-60).
    assert "before this bill" not in page


def test_stock_28_the_bills_number_and_its_date_need_no_reason(office, shop, purchase):
    answer = retyped(office, purchase, bill_number="4522", bill_date=ago(1).isoformat())

    purchase.refresh_from_db()
    assert (purchase.bill_number, purchase.bill_date) == ("4522", ago(1))
    assert answer.url == f"{page_of(shop)}#purchase-{purchase.pk}"
    assert notices_of(answer) == ["Purchase of 11,800 from Malabar Lubes updated."]
    assert not Change.objects.exists()


def test_stock_28_a_change_of_money_asks_why_and_keeps_it(office, purchase, oil):
    refused = retyped(office, purchase, quantity="12", amount="12000", total="14160")

    assert "Type why it changes." in words_of(content(refused))
    # The box shows itself by this mark, because a box nobody needs stays away.
    assert "data-moves" in refused.text
    assert number_of(oil) == 10

    address, sent = as_sent(refused)
    answer = office.post(address, sent | {"reason": "Two more came in the same box"})

    purchase.refresh_from_db()
    assert (purchase.total, purchase.gst, number_of(oil)) == (D("14160"), D("2160"), 12)
    assert notices_of(answer)[-1] == "Purchase of 14,160 from Malabar Lubes updated."
    assert Change.objects.get().reason == "Two more came in the same box"


def test_stock_28_why_is_asked_only_once_something_of_it_is_money_or_goods(office, purchase):
    _address, sent = as_sent(office.get(change_address(purchase)))
    ask = change_address(purchase, do="read")

    number = office.post(ask, sent | {"bill_number": "9"}, headers=FROM_HTMX)
    total = office.post(ask, sent | {"total": "11900"}, headers=FROM_HTMX)

    assert ("data-moves" in number.text, "data-moves" in total.text) == (False, True)
    assert 'id="why-needed"' in number.text


def test_with_nothing_changed_the_page_says_so(office, shop, purchase):
    answer = retyped(office, purchase)

    assert answer.url == f"{page_of(shop)}#purchase-{purchase.pk}"
    assert notices_of(answer) == ["Nothing changed, so nothing was saved."]


def test_stock_57_a_wrong_product_is_put_right_with_two_rows(office, purchase, oil, grease):
    address, sent = as_sent(office.get(change_address(purchase)))
    sent[line_box(purchase, "quantity")] = ""

    sent = fill(sent, grease, "10", "10000") | {"reason": "It was grease, not oil"}
    office.post(address, sent)

    assert [line.product for line in saved_lines(purchase)] == [grease]
    assert (number_of(oil), number_of(grease)) == (0, 10)


def test_stock_57_the_last_line_is_never_taken_off(office, purchase, oil):
    page = retyped(office, purchase, quantity="", reason="It was never bought")

    said = "A purchase keeps at least one product. To take off its last one, delete it."
    assert said in words_of(content(page))
    assert number_of(oil) == 10


def test_stock_5_goods_of_a_turned_off_product_do_not_move(office, purchase, oil):
    oil.is_active = False
    oil.save()

    page = retyped(office, purchase, quantity="9", reason="One less came")

    row = a_row_in(content(page))
    assert "5W-30 Castrol Edge is turned off. Turn it on first, on its own page." in words_of(row)


def test_stock_48_fewer_goods_after_a_count_say_the_shelf_stays(office, member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), came_on=ago(5)))
    counted(oil, "7", days_ago=2)

    page = retyped(
        office, purchase, quantity="8", amount="8000", total="8000", reason="Two given back"
    )

    said = (
        f"5W-30 Castrol Edge was counted on {date_format(ago(2))}, after these goods came, so the "
        "shelf still says 7 litres. If goods went back to the shop after that day, count it again."
    )
    assert said in words_of(question_in(content(page)))

    answered(office, page)

    assert (saved_lines(purchase)[0].quantity, number_of(oil)) == (8, 7)


def test_stock_36_a_change_that_makes_two_of_one_bill_says_to_delete_one(
    office, member, shop, oil, grease, purchase
):
    other = save(member, shop, a_bill(a_line(grease, "2", "900"), number="77"))

    page = retyped(office, other, bill_number="4521")
    assert "This bill may be here already" in words_of(question_in(content(page)))
    answer = answered(office, page, twin="same")

    assert answer.url == f"{page_of(shop)}#purchase-{purchase.pk}"
    assert notices_of(answer) == [
        "Nothing was saved. This bill is here twice, so delete one of the two."
    ]
    other.refresh_from_db()
    assert other.bill_number == "77"


# Someone else was first (STOCK-29, SHOP-12, SHOP-82).


def test_stock_29_a_page_opened_before_someone_elses_change_opens_again_with_it(
    office, member, purchase
):
    address, sent = as_sent(office.get(change_address(purchase)))
    change(member, purchase, {"total"}, a_bill(total="10000"), reason="No GST on this one")

    page = office.post(address, sent | {"total": "11000", "reason": "A credit of 800"})

    said = "This purchase changed after the page opened. Here it is as it is now: check it, then"
    assert said in words_of(content(page))
    again, boxes = as_sent(page)
    assert (boxes["total"], boxes["reason"]) == ("10000", "A credit of 800")
    # Under a new key, because the old one may have kept a change.
    assert again != address
    purchase.refresh_from_db()
    assert purchase.total == D("10000")

    office.post(again, boxes | {"bill_number": "4523"})
    purchase.refresh_from_db()
    assert purchase.bill_number == "4523"


def test_stock_29_a_page_that_comes_back_still_knows_what_it_opened_with(
    office, member, shop, oil, purchase
):
    """Someone else changed the money first, and this page came back for a slip of its own. Its next
    send is still refused, so nobody's change is undone."""
    address, sent = as_sent(office.get(change_address(purchase)))
    key = saved_lines(purchase)[0].pk
    change(member, purchase, {"lines"}, a_bill(a_line(oil, "11", "10000", key)), reason="Counted")
    sent |= {line_box(purchase, "amount"): "9,0x", "total": "10620", "reason": "A slip"}
    page = office.post(address, sent)

    address, sent = as_sent(page)
    office.post(address, sent | {line_box(purchase, "amount"): "9000"})

    (line,) = saved_lines(purchase)
    assert (line.quantity, line.amount) == (11, D("10000"))


def test_stock_29_a_change_sent_twice_is_kept_once_and_answers_the_same(office, purchase):
    key = uuid.uuid7()
    address, sent = as_sent(office.get(change_address(purchase, key)))
    sent |= {"total": "10000", "reason": "No GST on this one"}

    answers = [office.post(address, sent) for _tap in range(2)]

    assert answers[0].url == answers[1].url
    assert Change.objects.count() == 1


def test_stock_29_a_change_with_a_row_put_in_the_middle_is_answered_the_same_when_sent_again(
    office, member, shop, oil, grease
):
    """One oil in a second can size: the search puts its row right under the first (STOCK-22), and
    the purchase keeps it after its other lines."""
    bill = a_bill(a_line(oil, "16", "10000"), a_line(grease, "2", "900"), total="12862")
    purchase = save(member, shop, bill)
    address, sent = as_sent(office.get(change_address(purchase)))
    first, new = saved_lines(purchase)[0].pk, uuid.uuid7()
    row = {f"row-{new}": str(oil.pk), f"quantity-{new}": "8", f"amount-{new}": "5000"}
    place = list(sent).index(f"row-{first}") + 1
    boxes = [*sent.items()]
    sent = dict([*boxes[:place], *row.items(), *boxes[place:]])
    sent |= {"total": "18762", "reason": "A second can"}

    answers = [office.post(address, sent) for _tap in range(2)]

    assert answers[0].status_code == answers[1].status_code == 302
    assert answers[0].url == answers[1].url
    assert [line.quantity for line in saved_lines(purchase)] == [16, 2, 8]
    assert Change.objects.count() == 1


def test_stock_29_a_change_sent_again_after_its_product_was_turned_off_is_answered_the_same(
    office, purchase, oil
):
    address, sent = as_sent(office.get(change_address(purchase)))
    sent |= {line_box(purchase, "quantity"): "9", "reason": "One less came"}
    first = office.post(address, sent)
    Product.objects.filter(pk=oil.pk).update(is_active=False)

    again = office.post(address, sent)

    assert (first.status_code, again.status_code) == (302, 302)
    assert first.url == again.url


def test_stock_5_a_line_that_cannot_move_still_counts_in_what_the_page_says(
    office, member, shop, oil, grease
):
    """Its product is turned off, and the day is changed: its words stand under it, and the sum
    under the lines is still that of the paper."""
    bill = a_bill(a_line(oil), a_line(grease, "2", "900"), total="12862")
    purchase = save(member, shop, bill)
    Product.objects.filter(pk=oil.pk).update(is_active=False)
    page = office.get(change_address(purchase))
    address, sent = as_sent(page)
    sent |= {"came_on": ago(2).isoformat(), "reason": "Another day"}
    ask = re.search(r'id="purchase-rows"[^>]* hx-post="([^"]+)"', page.text)[1]

    typed = office.post(ask.replace("&amp;", "&"), sent, headers=FROM_HTMX)
    refused = office.post(address, sent)

    for answer in (typed, refused):
        assert "5W-30 Castrol Edge is turned off." in words_of(answer.text)
        assert "2 lines Rs 10,900" in words_of(answer.text)
        assert "GST 18%: 1,962." in words_of(answer.text)


def test_stock_29_back_to_a_change_that_was_saved_opens_under_a_new_key(office, purchase):
    key = uuid.uuid7()
    retyped(office, purchase, key, total="10000", reason="No GST on this one")

    page = office.get(change_address(purchase, key))

    address, sent = as_sent(page)
    assert str(key) not in address
    assert sent["total"] == "10000"


def test_shop_82_a_purchase_deleted_meanwhile_says_who_deleted_it(office, member, shop, purchase):
    address, sent = as_sent(office.get(change_address(purchase)))
    opened = change_address(purchase)
    reason = {"reason": "Typed at the wrong shop"}
    office.post(delete_address(purchase), reason)

    asked, sent_late = office.get(opened), office.post(address, sent | {"total": "1"})

    who = member.user.shown_name()
    label = "Malabar Lubes, bill 4521, 11,800"
    assert f"{label} is deleted already, by {who}" in notices_of(asked)[-1]
    assert f"{label} was deleted by {who}" in notices_of(sent_late)[-1]
    assert urlsplit(asked.url).path == page_of(shop)


def test_shop_12_nothing_of_a_turned_off_shops_purchase_changes(office, shop, purchase):
    address, sent = as_sent(office.get(change_address(purchase)))
    shop.is_active = False
    shop.save()

    opened = office.get(change_address(purchase))
    answer = office.post(address, sent | {"total": "1", "reason": "Slip"})

    assert (opened.url, answer.url) == (page_of(shop), page_of(shop))
    purchase.refresh_from_db()
    assert purchase.total == D("11800")


# The figures under the lines, put right (STOCK-28).


def test_stock_28_put_it_right_opens_the_question_again_on_what_was_kept(office, purchase):
    page = retyped(office, purchase, reopened="1")

    card = question_in(content(page))
    assert "Nothing is left to explain." in words_of(card)
    assert 'name="gst" value="1800"' in card
    # Why it changes is asked on the card, in a box of its own: the page's cannot be reached.
    assert 'name="card_reason"' in card
    assert 'name="reason"' not in card


def test_stock_28_the_figures_are_put_right_with_their_reason(office, purchase):
    page = retyped(office, purchase, reopened="1")
    # It was transport, not GST: with the box emptied, the bill says 1,800 more than its products.
    asked = answered(office, page, gst="", card_reason="It was transport")
    card = words_of(question_in(content(asked)))
    assert "The products come to 10,000. The bill says 11,800: 1,800 more. Why?" in card

    refused = answered(office, asked, why="charge", card_reason="")
    card = question_in(content(refused))
    assert 'id="purchase-card_reason_error"' in card
    assert "Type why it changes." in words_of(card)
    assert 'value="charge" checked' in card

    answer = answered(office, refused, card_reason="It was transport")

    purchase.refresh_from_db()
    assert (purchase.total, purchase.gst, purchase.other_charge) == (D("11800"), 0, D("1800"))
    assert notices_of(answer)[-1] == "Purchase of 11,800 from Malabar Lubes updated."
    assert Change.objects.get().reason == "It was transport"


def test_stock_28_the_same_answer_again_changes_nothing_and_says_so(office, purchase):
    page = retyped(office, purchase, reopened="1")

    answer = answered(office, page)

    assert notices_of(answer)[-1] == "Nothing changed, so nothing was saved."
    assert not Change.objects.exists()


def test_stock_37_a_card_that_was_closed_leaves_the_figures_alone(office, purchase):
    address, sent = as_sent(retyped(office, purchase, reopened="1"))

    # The card was closed, and the page's own button sent the page.
    answer = office.post(address, sent | {"gst": ""})

    assert notices_of(answer)[-1] == "Nothing changed, so nothing was saved."


def test_stock_28_only_figures_under_the_lines_can_be_put_right(
    office, member, shop, oil, purchase
):
    other = ShopFactory(workshop=member.workshop, stock=True)
    plain = save(member, other, a_bill(a_line(oil, "1", "900")))

    assert 'name="reopened"' in office.get(change_address(purchase)).text
    assert 'name="reopened"' not in office.get(change_address(plain)).text


def test_stock_59_a_purchase_saved_with_no_gst_is_marked_and_can_be_put_right(
    office, member, shop, oil, purchase
):
    """The total before GST may have been typed, on a bill whose shop adds it."""
    plain = save(member, shop, a_bill(a_line(oil, "1", "900"), came_on=ago(30)))

    page = office.get(change_address(plain))

    assert "No GST is added here. The last bill had it." in words_of(content(page))
    assert 'name="reopened"' in page.text


# Its delete (STOCK-28, STOCK-48).


def delete_address(purchase, key=None, **asked):
    keys = {"key": purchase.pk, "change_key": key or uuid.uuid7()}
    query = urlencode({"back": purchase.shop_id} | asked)
    return f"{reverse('suppliers:delete_purchase', kwargs=keys)}?{query}"


def card_in(html):
    begin = html.rindex("<dialog", 0, html.index('id="asked-dialog"'))
    return html[begin : html.index("</dialog>", begin)]


def test_stock_28_the_question_says_what_goes_and_what_is_left(office, purchase):
    card = words_of(card_in(office.get(delete_address(purchase)).text))

    day = date_format(purchase.came_on)
    assert f"Delete this purchase? {day}, bill 4521, 11,800." in card
    assert "Nothing will then be to pay to Malabar Lubes." in card
    assert "The shelf will then say: 5W-30 Castrol Edge 0 litres" in card
    assert "count them again" not in card
    assert "The delete is kept in the change history." in card
    # Alone for the page's script, over the purchase's own page.
    alone = office.get(delete_address(purchase), headers=FROM_HTMX)
    assert "<html" not in alone.text


def test_stock_28_a_purchase_is_deleted_with_its_goods_and_its_reason(office, shop, oil, purchase):
    address = delete_address(purchase, period="all_time")
    refused = office.post(address, {"reason": "  "})
    assert "Type why this purchase is deleted." in words_of(card_in(refused.text))
    assert Purchase.objects.exists()

    answer = office.post(address, {"reason": "Typed at the wrong shop"})

    assert answer.url == f"{page_of(shop)}?period=all_time"
    said = notices_of(answer)[-1]
    assert said.startswith("Deleted, and kept in the change history:")
    assert "4521" in said
    assert not Purchase.objects.exists()
    assert number_of(oil) == 0


def test_stock_28_a_delete_sent_twice_is_kept_once(office, purchase):
    address = delete_address(purchase)

    answers = [office.post(address, {"reason": "Typed twice"}) for _tap in range(2)]

    assert answers[0].url == answers[1].url
    assert Change.objects.count() == 1


def test_stock_48_a_delete_after_a_count_says_which_shelf_stays(office, member, shop, oil, grease):
    bill = a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "900"), came_on=ago(5))
    purchase = save(member, shop, bill)
    counted(oil, "7", days_ago=2)

    card = words_of(card_in(office.get(delete_address(purchase)).text))

    held = f"Counted on {date_format(ago(2))}, after these goods came, so it stays."
    said = f"The shelf will then say: 5W-30 Castrol Edge {held} 7 litres Mobil XHP 222 0 litres"
    assert said in card
    assert "If goods went back to the shop after a count, count them again." in card


def test_stock_5_goods_of_a_turned_off_product_are_not_deleted(office, shop, oil, purchase):
    oil.is_active = False
    oil.save()

    # Said before its reason is asked, and again to a card that was open already.
    for answer in (
        office.get(delete_address(purchase)),
        office.post(delete_address(purchase), {"reason": "Typed twice"}),
    ):
        assert answer.url == page_of(shop)
        assert notices_of(answer)[-1] == (
            "Nothing was deleted. 5W-30 Castrol Edge is turned off. Turn it on first, on its own "
            "page."
        )
    assert Purchase.objects.exists()


# The purchase history on the shop's page (STOCK-17).


def history_in(response):
    return part_of(content(response), 'id="history-title"', "</section>")


def test_stock_17_a_purchase_is_one_row_that_opens_on_its_goods(office, member, shop, oil, grease):
    saved = save_answered(
        member,
        shop,
        a_bill(
            a_line(oil, "10", "10000"),
            a_line(oil, "1", "0"),
            a_line(grease, "3", "1000"),
            total="13230.40",
            number="4521",
            dated=ago(4),
            came_on=ago(3),
        ),
        gst=D("1980"),
        why="charge",
    )

    history = history_in(office.get(f"{page_of(shop)}?period=all_time"))

    said = words_of(history)
    assert f"{date_format(ago(3))} Bill 4521, 2 products Not paid Rs 13,230.40" in said
    assert "5W-30 Castrol Edge 10 litres, 1,000 per unit Rs 10,000" in said
    assert "5W-30 Castrol Edge 1 litre Free" in said
    assert "Mobil XHP 222 3 litres, 333.33 per unit Rs 1,000" in said
    assert "GST Rs 1,980 Other charge Rs 250.40" in said
    assert f"The bill is of {date_format(ago(4))}. Typed by {member.user.shown_name()}," in said
    assert f'id="purchase-{saved.pk}"' in history
    assert f"/purchases/{saved.pk}/change/" in history
    assert reverse("inventory:product", kwargs={"key": oil.pk}) in history


def test_stock_49_a_discount_and_a_round_off_stand_under_the_lines_with_a_minus(
    office, member, shop, oil
):
    save_answered(member, shop, a_bill(a_line(oil, "10", "10000"), total="9500"), why="discount")
    rounded_off = a_bill(a_line(oil, "1", "1000.40"), total="1000", came_on=ago(90))
    save(member, shop, rounded_off)

    said = words_of(history_in(office.get(f"{page_of(shop)}?period=all_time")))

    assert "Discount Rs -500" in said
    assert "Round off Rs -0.40" in said
    assert "GST" not in said


def test_shop_45_it_shows_the_purchases_of_its_period_by_the_day_their_goods_came(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil), number="NEW-1"))
    save(member, shop, a_bill(a_line(oil), number="OLD-1", came_on=ago(800)))

    this_year = words_of(history_in(office.get(page_of(shop))))
    all_time = words_of(history_in(office.get(f"{page_of(shop)}?period=all_time")))

    assert ("NEW-1" in this_year, "OLD-1" in this_year) == (True, False)
    assert all_time.index("NEW-1") < all_time.index("OLD-1")


def test_a_period_with_no_purchase_offers_all_time(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil), came_on=ago(800)))

    history = history_in(office.get(page_of(shop)))

    assert "No purchases" in words_of(history)
    assert f'href="{page_of(shop)}?period=all_time"' in history


def test_stock_17_a_shop_with_nothing_bought_says_what_will_show_there(office, shop):
    page = office.get(page_of(shop))

    said = words_of(content(page))
    assert "Nothing bought yet Each bill you type from this shop will show here" in said
    assert "/new-purchase/" in content(page)


def test_stock_17_its_page_counts_its_products_and_not_its_bills(
    office, member, shop, oil, grease, purchase
):
    save(member, shop, a_bill(a_line(oil), a_line(grease), came_on=ago(40)))

    assert "Products 2 Total purchased Rs 31,800" in words_of(content(office.get(page_of(shop))))
    listed = words_of(content(office.get(reverse("suppliers:stock_shops"))))
    assert "Products 2" in listed


def test_stock_62_each_kind_of_shop_says_what_its_payments_cover_first(
    office, member, shop, purchase
):
    spare = ShopFactory(workshop=member.workshop)
    ShopPartFactory(workshop=member.workshop, shop=spare)

    its_page = words_of(content(office.get(page_of(shop))))
    spare_page = words_of(content(office.get(reverse("suppliers:shop", kwargs={"key": spare.pk}))))

    assert "Payments cover the oldest purchases first." in its_page
    assert "Payments cover the oldest parts first." in spare_page
    assert ("oldest parts" in its_page, "oldest purchases" in spare_page) == (False, False)


def test_stock_62_each_purchase_shows_its_paid_mark_on_its_closed_row(office, member, shop):
    for total, days in (("0", 9), ("61832", 8), ("26196", 5), ("34008", 1)):
        PurchaseFactory(
            workshop=member.workshop,
            shop=shop,
            total=Decimal(total),
            gst=Decimal("0"),
            came_on=ago(days),
        )
    ShopPaymentFactory(workshop=member.workshop, shop=shop, amount=Decimal("62000"))
    ShopDiscountFactory(workshop=member.workshop, shop=shop, amount=Decimal("332"))

    # All time, because early in January some of these days are last year's.
    page = history_in(office.get(f"{page_of(shop)}?period=all_time"))
    rows = re.findall(r'<summary class="purchase__row">.*?</summary>', page, flags=re.DOTALL)

    assert [words_of(row).partition(" products ")[2] for row in rows] == [
        "Not paid Rs 34,008",
        "Part paid, Rs 25,696 left Rs 26,196",
        "Paid Rs 61,832",
        "Free Rs 0",
    ]
    # A word with its own sign, never a colour alone (SHOP-64).
    assert [re.findall(r"#(circle[\w-]*|chart-pie)", row) for row in rows] == [
        ["circle"],
        ["chart-pie"],
        ["circle-check"],
        [],
    ]


def test_shop_12_a_turned_off_shop_offers_no_purchase_and_no_change(office, shop, purchase):
    shop.is_active = False
    shop.save()

    page = content(office.get(page_of(shop)))

    assert ("/new-purchase/" in page, "/change/" in page) == (False, False)
    assert "Bill 4521" in words_of(page)


def test_stock_17_a_save_comes_back_to_the_page_of_the_history_that_holds_it(
    office, member, shop, oil
):
    # The first one typed of a day stands last.
    older = save(member, shop, a_bill(a_line(oil)))
    PurchaseFactory.create_batch(HISTORY_PAGE_SIZE, workshop=member.workshop, shop=shop)

    answer = retyped(office, older, bill_number="77")

    assert answer.url == f"{page_of(shop)}?page=2#purchase-{older.pk}"
    assert "Bill 77" in words_of(history_in(office.get(answer.url.partition("#")[0])))


# From a product's page to the purchase its goods came with (STOCK-13).


def open_address(purchase):
    return reverse("suppliers:purchase", kwargs={"key": purchase.pk})


def test_stock_13_a_row_that_came_in_names_its_shop_and_opens_its_purchase(
    office, member, shop, oil, purchase
):
    address = reverse("inventory:product", kwargs={"key": oil.pk})

    page = content(office.get(address))

    assert f'href="{open_address(purchase)}"' in page
    assert "Malabar Lubes" in words_of(page)
    assert office.get(open_address(purchase)).url == f"{page_of(shop)}#purchase-{purchase.pk}"

    # Floor sees the goods, and never the shop (STOCK-34).
    floor = MembershipFactory(workshop=member.workshop, role=Role.FLOOR)
    office.force_login(floor.user)
    page = content(office.get(address))
    assert "Malabar Lubes" not in page
    assert open_address(purchase) not in page


def test_stock_13_a_purchase_of_another_year_opens_under_all_time(office, member, shop, oil):
    old = save(member, shop, a_bill(a_line(oil), came_on=ago(800)))

    answer = office.get(open_address(old))

    assert parse_qs(urlsplit(answer.url).query) == {"period": ["all_time"]}
    assert urlsplit(answer.url).fragment == f"purchase-{old.pk}"


def test_stock_34_the_purchase_card_of_goods_has_its_line_once(office, member, oil):
    """The factory's purchase, with one line, opens like one that was typed."""
    line = PurchaseLineFactory(workshop=member.workshop, movement__product=oil)

    page = office.get(change_address(line.purchase))

    assert page.status_code == 200
    assert content(page).count('<tbody class="long__row line"') == 1


# What the review of 2026-12-18 found.


def test_stock_29_a_change_that_took_a_line_off_is_answered_the_same_when_it_is_sent_again(
    office, member, shop, oil, grease
):
    """The answer of the first send was lost on the way, and the browser sends it again."""
    bill = a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "900"), total="10900")
    purchase = save(member, shop, bill)
    key = uuid.uuid7()
    address, sent = as_sent(office.get(change_address(purchase, key)))
    sent[line_box(purchase, "quantity", 1)] = ""
    sent |= {"total": "10000", "reason": "The grease never came"}

    answers = [office.post(address, sent) for _tap in range(2)]

    assert [answer.status_code for answer in answers] == [302, 302]
    assert answers[0].url == answers[1].url
    assert [line.product for line in saved_lines(purchase)] == [oil]
    assert Change.objects.count() == 1


def test_stock_29_a_number_is_saved_though_someone_else_took_a_line_off(
    office, member, shop, oil, grease
):
    purchase = save(member, shop, a_bill(a_line(oil), a_line(grease, "2", "900")))
    address, sent = as_sent(office.get(change_address(purchase)))
    first = saved_lines(purchase)[0]
    fewer = a_bill(a_line(oil, key=first.pk))
    change(member, purchase, {"lines", "total"}, fewer, reason="The grease never came")

    answer = office.post(address, sent | {"bill_number": "4522"})

    assert notices_of(answer)[-1] == "Purchase of 10,000 from Malabar Lubes updated."
    purchase.refresh_from_db()
    assert purchase.bill_number == "4522"
    assert len(saved_lines(purchase)) == 1


def test_stock_23_a_change_opens_on_its_lines_with_what_one_of_each_cost(
    office, member, shop, oil, grease
):
    """As its bill has them, with GST, beside the last other bill's."""
    save(member, shop, a_bill(a_line(oil, "10", "9000"), total="10620", came_on=ago(9)))
    bill = a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "0"), total="11800")
    purchase = save(member, shop, bill)

    page = content(office.get(change_address(purchase)))

    said = words_of(part_of(page, 'id="purchase-rows"', "</table>"))
    assert "1,180 per litre last bill was 1,062" in said
    assert "Free goods" in said
    # Its rows are its own lines, so nothing says that they were bought here lately.
    assert "in the last 12 months" not in words_of(page)
    assert "Another product" in words_of(page)


def test_stock_63_a_product_put_on_a_change_is_offered_what_its_last_bill_makes(
    office, member, shop, oil, grease
):
    save(member, shop, a_bill(a_line(grease, "2", "900"), total="1062", came_on=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800"))
    page = office.get(change_address(purchase))
    _address, sent = as_sent(page)
    ask = re.search(r'id="purchase-rows"[^>]* hx-post="([^"]+)"', page.text)[1]

    answer = office.post(ask.replace("&amp;", "&"), fill(sent, grease, "4", ""), headers=FROM_HTMX)

    assert 'data-fill="1,800.00"' in answer.text


def test_stock_23_a_row_put_on_a_change_never_calls_that_purchase_the_last_bill(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "9000"), total="10620", came_on=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil, "10", "20000"), total="23600"))
    page = office.get(change_address(purchase))
    _address, sent = as_sent(page)
    ask = change_address(purchase, do="add")

    answer = office.post(ask, sent | {"add": oil.pk}, headers=FROM_HTMX)

    assert "last bill was 1,062" in words_of(a_row_in(answer.text))

    # New product's card finds the same oil under another spelling, and its yes gives the same row.
    found = office.get(change_address(purchase, do="find", find="nothing"), headers=FROM_HTMX)
    card = re.search(r'hx-get="([^"]+/new-product/[^"]+)"', found.text)[1].replace("&amp;", "&")
    boxes = {"category": "Engine oil", "name": oil.name, "unit": "litre", "usually_kept": "20"}
    asked = office.post(card, boxes, headers=FROM_HTMX)
    address = re.search(r'<form[^>]* hx-post="([^"]+)"', asked.text)[1].replace("&amp;", "&")
    use = office.post(address, sent | boxes | {"use": oil.pk}, headers=FROM_HTMX)
    assert "last bill was 1,062" in words_of(a_row_in(use.text))


def test_shop_82_a_figure_typed_on_a_deleted_purchase_goes_back_to_its_own_shop(
    office, shop, purchase
):
    """The page's script asks for the figures, and is told that the purchase is gone."""
    page = office.get(change_address(purchase, period="all_time"))
    _address, sent = as_sent(page)
    ask = re.search(r'id="purchase-rows"[^>]* hx-post="([^"]+)"', page.text)[1]
    ask = ask.replace("&amp;", "&")
    office.post(delete_address(purchase), {"reason": "Typed at the wrong shop"})

    answer = office.post(ask, sent | {"total": "1"}, headers=FROM_HTMX)

    assert answer["HX-Redirect"] == f"{page_of(shop)}?period=all_time"


def test_stock_37_a_reason_on_a_closed_card_is_not_the_reason_of_the_next_change(office, purchase):
    address, sent = as_sent(retyped(office, purchase, reopened="1"))
    sent[line_box(purchase, "quantity")] = "9"

    refused = office.post(address, sent | {"card_reason": "It was transport, not GST"})

    assert "Type why it changes." in words_of(content(refused))
    assert not Change.objects.exists()


def test_stock_27_a_day_after_a_count_says_the_goods_are_added_to_it(office, member, shop, oil):
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), came_on=ago(9)))
    counted(oil, "12", days_ago=6)

    page = retyped(office, purchase, came_on=ago(5).isoformat(), reason="The bill says so")

    said = (
        f"5W-30 Castrol Edge was counted on {date_format(ago(6))} with these goods in it. Now they "
        "come after that count, so the shelf will then say 22 litres."
    )
    assert said in words_of(question_in(content(page)))
    answered(office, page)
    assert number_of(oil) == 22


def test_stock_59_a_change_that_drops_the_gst_says_this_bill_had_it(office, purchase):
    _address, sent = as_sent(office.get(change_address(purchase)))

    answer = office.post(
        change_address(purchase, do="read"), sent | {"total": "10000"}, headers=FROM_HTMX
    )

    assert "No GST is added here. This bill had it before." in words_of(answer.text)


# What the check of those fixes found, the same night.


def test_stock_24_the_change_of_a_bill_with_parts_for_a_car_opens_on_the_papers_total(
    office, member, shop, oil
):
    paper = a_bill(a_line(oil, "10", "10000"), total="14160")
    purchase = save_answered(member, shop, paper, gst=D("1800"), why="car")

    page = office.get(change_address(purchase))

    _address, sent = as_sent(page)
    assert (D(sent["total"]), D(sent["initial-total"])) == (14160, 14160)
    assert "GST 18%: 1,800. Parts for a car: 2,360." in words_of(content(page))
    # A number alone changes nothing of the money.
    answer = retyped(office, purchase, bill_number="4521")
    assert notices_of(answer)[-1] == "Purchase of 11,800 from Malabar Lubes updated."
    purchase.refresh_from_db()
    assert (purchase.total, purchase.bill_total) == (D("11800"), D("14160"))


def test_stock_36_a_change_that_finds_the_older_print_says_the_bill_is_here_twice(
    office, member, shop, oil
):
    """The new print was saved as a purchase of its own, with no number. Its number, typed on it
    later, finds the older print, and one of the two has to go."""
    older = save(member, shop, a_bill(a_line(oil), total="11800", number="4521"))
    paper = a_bill(a_line(oil), total="12980")
    newer = save_answered(member, shop, paper, gst=D("1800"), why="charge")
    page = retyped(office, newer, bill_number="4521")
    card = words_of(question_in(content(page)))
    assert "The bill is here twice then, so delete one of the two." in card

    answer = answered(office, page, twin="changed")

    assert answer.url.endswith(f"#purchase-{older.pk}")
    said = "Nothing was saved. This bill is here twice, so delete one of the two."
    assert notices_of(answer)[-1] == said
    newer.refresh_from_db()
    assert newer.bill_number == ""


def test_stock_5_a_turned_off_products_goods_are_refused_beside_their_box_with_no_question(
    office, member, shop, oil
):
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), came_on=ago(9)))
    counted(oil, "0", days_ago=4)
    Product.objects.filter(pk=oil.pk).update(is_active=False)

    page = retyped(office, purchase, quantity="8", reason="2 never came")

    assert 'id="ask"' not in page.text
    assert "turned off" in words_of(content(page))


@pytest.fixture
def with_car_parts(member, shop, oil):
    """A purchase whose paper of 14,160 had 2,360 of parts for a car on it."""
    paper = a_bill(a_line(oil, "10", "10000"), total="14160")
    return save_answered(member, shop, paper, gst=D("1800"), why="car")


def test_stock_24_a_change_of_the_parts_for_a_car_says_what_they_were_and_are(
    office, with_car_parts
):
    """They are typed in Spare shops by then, so nothing says to type them again."""
    key = uuid.uuid7()
    page = retyped(office, with_car_parts, key, total="14260", reason="Read wrong")

    answers = [answered(office, page, why="car") for _tap in range(2)]

    said = (
        "The parts for a car on this bill were 2,360, and are 2,460 now. Check them in Spare shops."
    )
    assert [notices_of(answer)[-1] for answer in answers] == [said, said]


def test_stock_24_parts_for_a_car_that_were_none_are_checked_in_spare_shops(office, with_car_parts):
    page = retyped(office, with_car_parts, reopened="1")

    answer = answered(office, page, why="charge", card_reason="It was transport")

    said = "The parts for a car on this bill were 2,360, and are 0 now. Check them in Spare shops."
    assert notices_of(answer)[-1] == said


def test_stock_24_a_change_of_the_goods_given_back_says_what_they_were_and_are(
    office, member, shop, oil
):
    paper = a_bill(a_line(oil, "10", "10000"), total="9500")
    purchase = save_answered(member, shop, paper, gst=D("0"), why="back")
    page = retyped(office, purchase, total="9400", reason="Read wrong")

    answer = answered(office, page, why="back")

    said = (
        "The goods given back on this bill were 500, and are 600 now. Check the purchase they came "
        "with."
    )
    assert notices_of(answer)[-1] == said
    # What is owed for these goods stays, so this is all that moved.
    kept = Change.objects.get()
    assert (figures_before(kept), figures_after(kept)) == ({"given_back": 500}, {"given_back": 600})


def test_stock_24_a_change_of_anything_else_says_nothing_of_the_parts_for_a_car(
    office, with_car_parts
):
    answer = retyped(office, with_car_parts, bill_number="4521")

    assert notices_of(answer) == ["Purchase of 11,800 from Malabar Lubes updated."]


def test_stock_24_a_delete_names_what_its_bill_has_somewhere_else(
    office, member, shop, oil, with_car_parts
):
    card = words_of(office.get(delete_address(with_car_parts)).text)
    assert "Its bill has parts for a car too, 2,360. Check them in Spare shops." in card

    paper = a_bill(a_line(oil, "9", "9000"), total="8500", came_on=ago(1))
    less = save_answered(member, shop, paper, gst=D("0"), why="back")
    card = words_of(office.get(delete_address(less)).text)
    assert "Its bill takes off 500 for goods given back. Check the purchase they came with." in card
