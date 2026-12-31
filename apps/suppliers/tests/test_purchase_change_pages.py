"""The wiring of a purchase's change with its question about a count, of its delete, of a stock
shop's purchase history, and of the way from a product's page to the purchase its goods came with
(apps/suppliers/purchase_views.py, apps/suppliers/views.py). The rules themselves are tested at
their service and selector; New purchase in test_purchase_pages.py.

Who may open each page, and another workshop's records: tests/test_permissions.py.
"""

import re
import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.audit.selectors import figures_after, figures_before
from apps.core.days import short_day
from apps.core.tests.page_reader import notices_of
from apps.inventory.models import Product, StockMovement
from apps.inventory.selectors import shelf_of, start_of
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.suppliers.models import Purchase
from apps.suppliers.purchase_check import typed_as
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
    MATCHES_AT_18,
    a_bill,
    a_line,
    a_row_in,
    ago,
    as_sent,
    box_in,
    branch_of,
    change,
    content,
    counted,
    counts_in,
    fill,
    is_calm,
    its_question,
    needs_in,
    part_of,
    said_of,
    save,
    save_answered,
    saved_lines,
    says_in,
    shows_boxes,
    starts_at,
    tick_in,
    under_the_date,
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


def sent_again(office, page, **boxes):
    """Sends a page that came back, with these boxes and answers over what it holds."""
    address, sent = as_sent(page)
    return office.post(address, sent | boxes)


def read(office, page, purchase, **boxes):
    """What the page's script gets as these boxes are typed on a purchase's change."""
    _address, sent = as_sent(page)
    return office.post(change_address(purchase, do="read"), sent | boxes, headers=FROM_HTMX)


def day_and_month(days):
    """As the page says it: with its year too when that is not this one, as in January."""
    return short_day(ago(days))


def number_of(product):
    return shelf_of(product.workshop, branch_of(product.workshop), product).number


# The change opens, and saves only what this person changed (STOCK-28, STOCK-57).


def test_stock_57_the_change_opens_with_every_figure_as_it_is_saved(office, purchase):
    response = office.get(change_address(purchase))

    _address, sent = as_sent(response)
    dated = purchase.bill_date.isoformat()
    assert (sent["bill_number"], sent["bill_date"], sent["total"]) == ("4521", dated, "11800")
    assert sent[line_box(purchase, "quantity")] == "10"
    assert sent[line_box(purchase, "amount")] == "10000"
    page = words_of(content(response))
    assert (
        "Change the purchase Wrong shop? Delete it, then type it at the right one. Goods given "
        "back? Change them here only when no later bill takes them off."
    ) in page
    assert says_in(response.text) == MATCHES_AT_18
    # Each figure that a purchase keeps can be put right here, also one that it does not have.
    assert shows_boxes(response.text) and is_calm(response.text)
    assert [box_in(response.text, box) for box in ("charge", "discount", "gst")] == ["", "", "1800"]
    assert "1 product, before GST Rs 10,000" in page
    assert "Delete this purchase" in page
    # Its own bill is in what is to pay already, so nothing is said of before it (STOCK-60).
    assert "before this bill" not in page


def test_stock_26_a_change_speaks_only_of_a_date_that_is_new(office, member, shop, oil):
    """An old bill opens with no word about its date, and a date typed now says how far back."""
    old = save(member, shop, a_bill(a_line(oil), bill_date=ago(200)))
    page = office.get(change_address(old))

    assert under_the_date(page.text) == ""
    assert "months back" not in read(office, page, old, bill_number="7").text
    typed = read(office, page, old, bill_date=ago(336).isoformat())
    assert "This date is 11 months back. Check the year." in words_of(typed.text)


def test_stock_28_the_bills_number_needs_no_reason(office, shop, purchase):
    answer = retyped(office, purchase, bill_number="4522")

    purchase.refresh_from_db()
    assert purchase.bill_number == "4522"
    assert answer.url == f"{page_of(shop)}#purchase-{purchase.pk}"
    assert notices_of(answer) == ["Purchase of 11,800 from Malabar Lubes updated."]
    assert not Change.objects.exists()


def test_stock_28_another_date_asks_why_and_is_kept(office, member, shop, oil):
    """The date is the money's day and the goods' too, so it changes as an amount does."""
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(9)))
    refused = retyped(office, purchase, bill_date=ago(5).isoformat())

    assert "Type why it changes." in words_of(content(refused))
    assert needs_in(refused.text) == "Not saved yet. One thing above needs you."
    assert starts_at(refused.text) == "purchase-reason"
    purchase.refresh_from_db()
    assert purchase.bill_date == ago(9)

    answer = sent_again(office, refused, reason="The bill is of another day")

    purchase.refresh_from_db()
    assert purchase.bill_date == ago(5)
    assert notices_of(answer) == ["Purchase of 10,000 from Malabar Lubes updated."]
    kept = Change.objects.get()
    assert (figures_before(kept), figures_after(kept)) == (
        {"bill_date": ago(9)},
        {"bill_date": ago(5)},
    )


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

    def asks_why(**typed):
        answer = office.post(ask, sent | typed, headers=FROM_HTMX)
        assert 'id="why-needed"' in answer.text
        return "data-moves" in answer.text

    assert not asks_why(bill_number="9")
    assert asks_why(total="11900")
    assert asks_why(bill_date=ago(1).isoformat())


def test_stock_37_why_is_no_longer_missing_once_it_is_typed_or_needed(office, purchase):
    refused = retyped(office, purchase, total="11800.50")
    assert "Type why it changes." in why_says(refused)

    # As it is typed, and also when the total is put back and nothing asks why any more.
    for boxes in ({"reason": "Read wrong"}, {"total": "11800"}):
        answer = read(office, refused, purchase, **boxes)
        assert (why_says(answer), needs_in(answer.text)) == ("", "")
    assert "Type why it changes." in why_says(read(office, refused, purchase, reason="  "))


def why_says(answer):
    return words_of(part_of(answer.text, 'id="why-says"', "</div>"))


def test_stock_17_a_date_put_into_another_year_comes_back_to_a_page_that_shows_it(
    office, shop, purchase
):
    answer = retyped(office, purchase, bill_date=ago(800).isoformat(), reason="A wrong year")

    assert answer.url == f"{page_of(shop)}?period=all_time#purchase-{purchase.pk}"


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


@pytest.mark.parametrize(
    "away",
    [
        pytest.param({"quantity": ""}, id="the quantity is typed again"),
        pytest.param({"bill_date": "0002-12-20"}, id="the year is typed again"),
        pytest.param({"bill_date": ""}, id="the date is emptied"),
    ],
)
def test_stock_37_an_answer_waits_while_its_question_is_away(office, oil, in_the_count, away):
    """The person picked that the goods came after the count, then looks at the paper with a box
    empty. Without its answer the question came back calm with the old one, and the save said that
    the number stays."""
    page = office.get(change_address(in_the_count))
    address, sent = as_sent(page)
    sent |= {f"count-{oil.pk}": "after"}
    box = line_box(in_the_count, "quantity")
    away = {box if name == "quantity" else name: value for name, value in away.items()}
    ask = change_address(in_the_count, do="read")

    empty = office.post(ask, sent | away, headers=FROM_HTMX).text

    assert counts_in(empty) == {}
    # The question is gone, and its answer stays in its place as hidden boxes.
    asks = part_of(empty, 'id="asks-', "</div>")
    boxes = dict(re.findall(r'type="hidden" name="(count-[^"]+)" value="([^"]*)"', asks))
    assert boxes[f"count-{oil.pk}"] == "after"
    sent = {name: value for name, value in sent.items() if not name.startswith("count-")} | boxes
    back = office.post(ask, sent | {box: "15"}, headers=FROM_HTMX).text
    assert list(counts_in(back).values()) == ["after"]
    office.post(address, sent | {box: "15", "reason": "They came late"})
    assert number_of(oil) == 35


def test_stock_5_a_date_and_a_turned_off_product_are_said_together(office, member, shop, oil):
    """What the page says as it is typed, and when it comes back for something else."""
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(9)))
    Product.objects.update(is_active=False)
    page = office.get(change_address(purchase))
    earlier = {"bill_date": ago(12).isoformat()}
    said = "5W-30 Castrol Edge is turned off. Turn it on first, on its own page."

    typed = read(office, page, purchase, **earlier)
    refused = sent_again(office, page, **earlier)

    assert said in words_of(typed.text)
    assert said in words_of(a_row_in(content(refused)))
    assert needs_in(refused.text) == "Not saved yet. 2 things above need you."
    again = read(office, refused, purchase)
    assert needs_in(again.text) == needs_in(refused.text)


def test_stock_5_another_answer_about_a_turned_off_products_count_says_so_as_it_is_picked(
    office, oil, in_the_count
):
    Product.objects.update(is_active=False)
    page = office.get(change_address(in_the_count))
    other = {f"count-{oil.pk}": "after"}
    said = "5W-30 Castrol Edge is turned off. Turn it on first, on its own page."
    assert said not in words_of(page.text)

    for answer in (read(office, page, in_the_count, **other), sent_again(office, page, **other)):
        assert said in words_of(answer.text)
    # With why it changes too, nothing moves.
    page = sent_again(office, page, reason="They came late", **other)
    assert (said in words_of(page.text), number_of(oil)) == (True, 20)


def test_stock_48_fewer_goods_after_a_count_are_saved_and_say_that_the_number_stays(
    office, member, shop, oil
):
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), bill_date=ago(5)))
    counted(oil, "7", days_ago=2)

    fewer = {"quantity": "8", "amount": "8000", "total": "8000"}
    answer = retyped(office, purchase, reason="Two given back", **fewer)

    stays = (
        "from Malabar Lubes updated. 5W-30 Castrol Edge stays at 7 litres, because the count of "
        f"{day_and_month(2)} had these goods in it. "
    )
    again = "If goods went back to the shop after that, count it again."
    assert notices_of(answer) == [f"Purchase of 8,000 {stays}{again}"]
    assert (saved_lines(purchase)[0].quantity, number_of(oil)) == (8, 7)

    # More of them may have come after that count: the shop brought five more, and printed its bill
    # again.
    more = {"quantity": "13", "amount": "13000", "total": "13000"}
    answer = retyped(office, purchase, reason="Five more came", **more)
    again = "If some came after that, count it again."
    assert notices_of(answer)[-1] == f"Purchase of 13,000 {stays}{again}"
    assert number_of(oil) == 7


def test_stock_48_the_notice_of_a_change_names_each_product(office, member, shop, oil, grease):
    """Fewer of the oil, one more row of the grease, and both were counted since. So was the
    coolant, that nobody changes, so nothing is said of it."""
    coolant = ProductFactory(workshop=member.workshop, name="Coolant")
    lines = a_line(oil, "10", "10000"), a_line(grease, "2", "900"), a_line(coolant, "5", "900")
    purchase = save(member, shop, a_bill(*lines, bill_date=ago(5)))
    for product, found in ((oil, "7"), (grease, "2"), (coolant, "5")):
        counted(product, found, days_ago=2)
    address, sent = as_sent(office.get(change_address(purchase)))
    sent = fill(sent, grease, "1", "450")
    sent[line_box(purchase, "quantity")] = "8"

    answer = office.post(address, sent | {"total": "12250", "reason": "The shop's own bill"})

    count = f"because the count of {day_and_month(2)} had these goods in it."
    assert notices_of(answer) == [
        "Purchase of 12,250 from Malabar Lubes updated. "
        f"5W-30 Castrol Edge stays at 7 litres, {count} If goods went back to the shop after that, "
        f"count it again. {grease.name} stays at 2 litres, {count} If some came after "
        "that, count it again."
    ]
    assert (number_of(oil), number_of(grease)) == (7, 2)


def test_stock_48_a_line_taken_off_after_a_count_says_it_to_a_second_send_too(
    office, member, shop, oil, grease
):
    bill = a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "900"), bill_date=ago(5))
    purchase = save(member, shop, bill)
    counted(grease, "2", days_ago=2)
    address, sent = as_sent(office.get(change_address(purchase)))
    sent[line_box(purchase, "quantity", 1)] = ""
    sent |= {"total": "10000", "reason": "The grease went back"}

    answers = [office.post(address, sent) for _tap in range(2)]

    said = (
        "Purchase of 10,000 from Malabar Lubes updated. Mobil XHP 222 stays at 2 litres, because "
        f"the count of {day_and_month(2)} had these goods in it. If goods went back to the shop "
        "after that, count it again."
    )
    assert [notices_of(answer)[-1] for answer in answers] == [said, said]
    assert (len(saved_lines(purchase)), number_of(grease), number_of(oil)) == (1, 2, 10)


def test_stock_36_a_change_that_makes_two_of_one_bill_says_to_delete_one(
    office, member, shop, oil, grease, purchase
):
    other = save(member, shop, a_bill(a_line(grease, "2", "900"), number="77"))

    page = retyped(office, other, bill_number="4521")

    said = under_the_date(page.text)
    assert said.startswith("Bill 4521 is here already.")
    assert said.endswith("If the two are one bill, delete one of them.")
    assert needs_in(page.text) == "Not saved yet. One thing above needs you."
    other.refresh_from_db()
    assert other.bill_number == "77"

    sent_again(office, page, another_bill=str(purchase.pk))

    other.refresh_from_db()
    assert other.bill_number == "4521"
    # A change of something else is asked nothing about it any more.
    answer = retyped(office, other, amount="950", total="950", reason="Read wrong")
    assert notices_of(answer)[-1] == "Purchase of 950 from Malabar Lubes updated."


# What a count asks on a change (STOCK-64).


@pytest.fixture
def in_the_count(member, shop, oil):
    """16 litres on a bill of 9 days ago, among the 20 that were counted 7 days ago."""
    purchase = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(9)))
    counted(oil, "20", days_ago=7)
    return purchase


def test_stock_64_a_change_shows_the_question_calm_with_the_answer_its_goods_have(
    office, member, oil, in_the_count
):
    title = f"Counted on {day_and_month(7)}, 12:00 PM: 20 litres. Did these 16 come before that?"

    page = office.get(change_address(in_the_count))

    assert counts_in(page.text) == {title: "before"}
    said = words_of(part_of(page.text, 'id="asks-', "</td>"))
    assert said == (
        f"{title} Yes, before it The shelf stays 20 litres. "
        "No, after it The shelf will say 36 litres."
    )
    # Nothing is asked of a person who came for something else: with another quantity it stays calm.
    fewer = {line_box(in_the_count, "quantity"): "12"}
    said = counts_in(read(office, page, in_the_count, **fewer).text)
    assert said == {title.replace("16", "12"): "before"}
    assert notices_of(retyped(office, in_the_count))[-1] == "Nothing changed, so nothing was saved."


def test_stock_64_an_old_purchase_opens_with_no_question_under_its_rows(
    office, member, shop, oil, purchase
):
    """It was typed before the shelf was counted, so nobody was asked. Fewer of its goods still say
    after the save that the number stays (STOCK-48)."""
    long_ago = timezone.now() - timedelta(days=30)
    Purchase.objects.update(typed_at=long_ago, bill_date=ago(30))
    StockMovement.objects.update(typed_at=long_ago, happened_at=start_of(ago(30)))
    counted(oil, "7", days_ago=0, hour=0)

    page = office.get(change_address(purchase))

    assert counts_in(page.text) == {}
    fewer = {"quantity": "8", "amount": "8000", "total": "9440"}
    answer = retyped(office, purchase, reason="Two given back", **fewer)
    assert "5W-30 Castrol Edge stays at 7 litres, because the count" in notices_of(answer)[-1]


def test_stock_64_the_other_answer_moves_the_goods_asks_why_and_is_kept(office, oil, in_the_count):
    page = office.get(change_address(in_the_count))
    other = {f"count-{oil.pk}": "after"}
    assert "data-moves" not in read(office, page, in_the_count).text
    assert "data-moves" in read(office, page, in_the_count, **other).text

    refused = sent_again(office, page, **other)

    assert starts_at(refused.text) == "purchase-reason"
    assert list(counts_in(refused.text).values()) == ["after"]
    assert number_of(oil) == 20

    answer = sent_again(office, refused, reason="They came in the evening")

    # What the answer did, as the page said it would.
    assert notices_of(answer) == [
        "Purchase of 10,000 from Malabar Lubes updated. 5W-30 Castrol Edge is 36 litres now."
    ]
    assert number_of(oil) == 36
    kept = Change.objects.get()
    ((figure, was),), (now,) = figures_before(kept).items(), figures_after(kept).values()
    assert (figure.name, was, now) == ("counted_on", ago(7), None)


@pytest.mark.parametrize(
    ("answer", "quantity", "said"),
    [
        ("before", "14", "is 20 litres now."),
        ("before", "18", "is 20 litres now."),
        ("after", "14", ""),
    ],
)
def test_stock_48_a_number_that_moved_is_never_said_to_stay(
    office, member, shop, oil, answer, quantity, said
):
    """The answer is put right, and the quantity too. The shelf goes from 36 to 20."""
    counted(oil, "20", days_ago=7)
    late = a_bill(a_line(oil, "16", "10000"), bill_date=ago(9))
    purchase = save_answered(member, shop, late, came="after")

    page = office.get(change_address(purchase))
    boxes = {f"count-{oil.pk}": answer, line_box(purchase, "quantity"): quantity}
    saved = sent_again(office, page, reason="A slip", **boxes)

    updated = "Purchase of 10,000 from Malabar Lubes updated."
    assert notices_of(saved) == [f"{updated} 5W-30 Castrol Edge {said}" if said else updated]
    assert number_of(oil) == (20 if answer == "before" else 34)


def test_stock_48_one_row_off_and_the_other_put_after_the_count_moves_the_number(
    office, member, shop, oil
):
    """10 and 6 of one oil were in the count of 20. The 6 were never on the bill, and its date is
    after that count."""
    bill = a_bill(a_line(oil, "10", "10000"), a_line(oil, "6", "6000"), bill_date=ago(9))
    purchase = save(member, shop, bill)
    counted(oil, "20", days_ago=7)
    page = office.get(change_address(purchase))
    boxes = {line_box(purchase, "quantity", 1): "", "bill_date": ago(3).isoformat()}
    page = sent_again(office, page, total="10000", reason="Read wrong", **boxes)

    saved = sent_again(office, page, **{f"count-{oil.pk}": "after"})

    said = "Purchase of 10,000 from Malabar Lubes updated. 5W-30 Castrol Edge is 30 litres now."
    assert notices_of(saved) == [said]


def test_stock_48_a_number_that_an_answer_moved_is_said_when_its_row_is_another_too(
    office, member, shop, oil
):
    """The one litre stood after its count of 16. Its row is emptied, and in a new one 10 were
    counted."""
    counted(oil, "16", days_ago=7)
    one = a_bill(a_line(oil, "1", "900"), bill_date=ago(9))
    purchase = save_answered(member, shop, one, came="after")
    address, sent = as_sent(office.get(change_address(purchase)))
    sent[line_box(purchase, "quantity")] = ""
    sent = fill(sent, oil, "10", "9000") | {"total": "9000", "reason": "Read wrong"}

    saved = office.post(address, sent | {f"count-{oil.pk}": "before"})

    said = "Purchase of 9,000 from Malabar Lubes updated. 5W-30 Castrol Edge is 16 litres now."
    assert notices_of(saved) == [said]
    assert number_of(oil) == 16


@pytest.mark.parametrize(
    ("answer", "says", "number"),
    [
        ("after", "is 6 litres now.", 6),
        ("before", "stays at 2 litres, as it was counted.", 2),
    ],
)
def test_stock_48_the_notice_says_it_of_a_product_put_on_a_change(
    office, member, shop, oil, grease, answer, says, number
):
    """The coolant was put on it too. Its last count is older than the bill, so nobody is asked, and
    nothing is said of it."""
    coolant = ProductFactory(workshop=member.workshop, name="Coolant")
    purchase = save(member, shop, a_bill(a_line(oil), bill_date=ago(5)))
    counted(grease, "2", days_ago=2)
    counted(coolant, "1", days_ago=9)
    address, sent = as_sent(office.get(change_address(purchase)))
    sent = fill(fill(sent, grease, "4", "2000"), coolant, "5", "900")
    page = office.post(address, sent | {"total": "12900", "reason": "They were forgotten"})

    saved = sent_again(office, page, **{f"count-{grease.pk}": answer})

    updated = "Purchase of 12,900 from Malabar Lubes updated."
    assert notices_of(saved) == [f"{updated} {grease.name} {says}"]
    assert (number_of(grease), number_of(coolant)) == (number, 6)


def test_stock_29_an_answer_that_nobody_touched_is_not_this_persons(office, member, in_the_count):
    """Two people open one change. The other one puts the answer right, and this one types only the
    bill's number: it is saved, and the answer stays as it was put right (ADR-0030)."""
    (line,) = saved_lines(in_the_count)
    address, sent = as_sent(office.get(change_address(in_the_count)))
    question = its_question(member, in_the_count, line.product)
    itself = typed_as(in_the_count, [line])
    change(member, in_the_count, set(), itself, said_of(question, "after"))

    answer = office.post(address, sent | {"bill_number": "4521"})

    assert notices_of(answer)[-1] == "Purchase of 10,000 from Malabar Lubes updated."
    in_the_count.refresh_from_db()
    assert (in_the_count.bill_number, number_of(line.product)) == ("4521", 36)


def test_stock_29_an_answer_put_right_after_someone_elses_date_is_refused_whole(
    office, member, oil, in_the_count
):
    """The page showed a bill of 9 days ago. Someone else dates it after the count, with its goods
    in it. This person's answer was about another purchase than the one that is there now."""
    address, sent = as_sent(office.get(change_address(in_the_count)))
    itself = typed_as(in_the_count, saved_lines(in_the_count))
    later = replace(itself, bill_date=ago(3))
    question = its_question(member, in_the_count, oil, later)
    change(member, in_the_count, {"bill_date"}, later, said_of(question, "before"))

    page = office.post(address, sent | {f"count-{oil.pk}": "after", "reason": "They came late"})

    said = "This purchase changed after the page opened. Here it is as it is now: check it, then"
    assert said in words_of(content(page))
    assert (as_sent(page)[1]["reason"], number_of(oil)) == ("They came late", 20)


@pytest.mark.parametrize(("answer", "number"), [("before", 20), ("after", 36)])
def test_stock_64_a_date_put_right_over_a_count_is_asked_again(
    office, oil, in_the_count, answer, number
):
    """A bill of the 19th whose goods were in the count of the 21st is put right to the 22nd. The
    count found them, so they are never added to it unasked."""
    title = f"Counted on {day_and_month(7)}, 12:00 PM: 20 litres. Did these 16 come before that?"
    page = office.get(change_address(in_the_count))
    later = {"bill_date": ago(6).isoformat()}
    assert counts_in(read(office, page, in_the_count, **later).text) == {title: None}

    asked = sent_again(office, page, reason="The bill is of the 22nd", **later)

    assert counts_in(asked.text) == {title: None}
    assert needs_in(asked.text) == "Not saved yet. One thing above needs you."
    assert starts_at(asked.text).startswith(f"count-{oil.pk}-")
    in_the_count.refresh_from_db()
    assert (in_the_count.bill_date, number_of(oil)) == (ago(9), 20)

    sent_again(office, asked, **{f"count-{oil.pk}": answer})

    in_the_count.refresh_from_db()
    assert (in_the_count.bill_date, number_of(oil)) == (ago(6), number)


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
    sent |= {"bill_date": ago(2).isoformat(), "reason": "Another day"}
    ask = re.search(r'id="purchase-rows"[^>]* hx-post="([^"]+)"', page.text)[1]

    typed = office.post(ask.replace("&amp;", "&"), sent, headers=FROM_HTMX)
    refused = office.post(address, sent)

    for answer in (typed, refused):
        assert "5W-30 Castrol Edge is turned off." in words_of(answer.text)
        assert "2 products, before GST Rs 10,900" in words_of(answer.text)
        assert says_in(answer.text) == MATCHES_AT_18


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


# What the bill has under its lines, put right in its own boxes (STOCK-28).


@pytest.fixture
def with_transport(member, shop, oil):
    """10 litres for 10,000, with 250 of transport and a credit of 1,180, and 18% on the oil."""
    paper = a_bill(a_line(oil), total="10870", charge="250", discount="1180", number="4522")
    return save(member, shop, paper)


def test_stock_28_what_the_bill_has_stands_open_with_what_it_holds(office, with_transport):
    page = office.get(change_address(with_transport)).text

    assert shows_boxes(page)
    held = [box_in(page, box) for box in ("charge", "discount", "gst", "gst_own")]
    assert held == ["250", "1180", "1800", "1800"]
    assert says_in(page) == MATCHES_AT_18


def test_stock_28_a_figure_that_was_put_back_is_no_change(office, purchase):
    """Its total was typed wrong, parts for a car were ticked for what that left, and the total was
    put back. The tick waits out of sight, and says nothing of this bill."""
    page = office.get(change_address(purchase))
    waits = {"car_parts_kept": "2360.00"}

    answer = read(office, page, purchase, **waits)
    assert "data-moves" not in answer.text
    assert notices_of(retyped(office, purchase, **waits)) == [
        "Nothing changed, so nothing was saved."
    ]
    # So is the page's own GST, typed over it.
    answer = read(office, page, purchase, gst="1,800.00")
    assert "data-moves" not in answer.text
    assert notices_of(retyped(office, purchase, gst="1,800.00")) == [
        "Nothing changed, so nothing was saved."
    ]


def test_stock_65_an_old_balance_is_named_on_a_change_too(office, member, shop, oil, purchase):
    """What was to pay before it, without this purchase itself."""
    save(member, shop, a_bill(a_line(oil, "4", "3389.83"), total="4000", bill_date=ago(9)))
    page = office.get(change_address(purchase))

    for boxes in ({"total": "15800"}, {"total": "15800", "charge": "4000"}):
        answer = read(office, page, purchase, **boxes)
        assert "That is the old balance." in says_in(answer.text)
    assert "before this bill" not in words_of(answer.text)


def test_stock_28_a_figure_under_the_lines_is_put_right_with_its_reason(office, with_transport):
    """The credit was 1,100, and the total with it 80 more."""
    refused = retyped(office, with_transport, discount="1100")
    assert says_in(refused.text).endswith("This total is 73 more.")
    assert needs_in(refused.text) == "Not saved yet. 2 things above need you."
    assert starts_at(refused.text) == "bill-left"

    page = sent_again(office, refused, total="10950")
    assert needs_in(page.text) == "Not saved yet. One thing above needs you."
    assert starts_at(page.text) == "purchase-reason"
    answer = sent_again(office, page, reason="Read twice")

    with_transport.refresh_from_db()
    assert (with_transport.total, with_transport.discount) == (D("10950"), 1100)
    assert notices_of(answer)[-1] == "Purchase of 10,950 from Malabar Lubes updated."
    kept = Change.objects.get()
    assert (figures_before(kept), figures_after(kept)) == (
        {"total": 10870, "discount": 1180},
        {"total": 10950, "discount": 1100},
    )


def test_stock_28_a_page_sent_as_it_opened_changes_nothing_whatever_stands_in_its_boxes(
    office, member, shop, oil, with_transport
):
    typed_by_hand = a_bill(a_line(oil), total="12800", gst="2800", bill_date=ago(3))
    car = a_bill(a_line(oil), total="14160", car_parts="2360", bill_date=ago(4))

    for purchase in (with_transport, *(save(member, shop, one) for one in (typed_by_hand, car))):
        answer = retyped(office, purchase)
        assert notices_of(answer)[-1] == "Nothing changed, so nothing was saved."
    assert not Change.objects.exists()


def test_stock_59_a_gst_typed_by_hand_opens_as_it_was_typed(office, member, shop, oil):
    paper = a_bill(a_line(oil), total="12800", gst="2800")
    purchase = save(member, shop, paper)

    page = office.get(change_address(purchase)).text

    assert shows_boxes(page)
    assert (box_in(page, "gst"), box_in(page, "gst_own")) == ("2800", "1800")
    assert says_in(page) == "Matches the bill. GST is added: 2,800 ."
    # An amount put right leaves it as it is: it is the paper's (STOCK-59).
    answer = read(office, office.get(change_address(purchase)), purchase, total="13980")
    assert says_in(answer.text) == "The products with GST are 12,800 . This total is 1,180 more."


def test_stock_59_the_gst_that_the_page_opened_with_is_kept_when_it_is_typed_again(
    office, purchase
):
    """An amount was read wrong, and the paper's GST was not: the page works out another one then,
    and the person types the paper's over it."""
    page = office.get(change_address(purchase))
    boxes = {line_box(purchase, "amount"): "12000", "total": "13800"}
    own = read(office, page, purchase, **boxes)
    assert says_in(own.text) == "The products with GST are 14,160 . This total is 360 less."

    boxes |= {"gst": "1800", "gst_own": "2160", "reason": "Read wrong"}
    said = read(office, page, purchase, **boxes)
    assert says_in(said.text) == "Matches the bill. GST is added: 1,800 ."
    sent_again(office, page, **boxes)

    purchase.refresh_from_db()
    assert (purchase.total, purchase.gst) == (D("13800"), D("1800"))


def test_stock_59_a_gst_written_as_the_paper_has_it_is_typed_whatever_the_page_has(
    office, purchase
):
    """1,800.00 was typed over the page's own 1800 first, and then the amount was put right."""
    page = office.get(change_address(purchase))
    boxes = {line_box(purchase, "amount"): "12000", "total": "13800", "gst": "1,800.00"}
    assert says_in(read(office, page, purchase, **boxes).text).startswith("Matches the bill.")

    sent_again(office, page, **boxes, reason="Read wrong")

    purchase.refresh_from_db()
    assert (purchase.total, purchase.gst) == (D("13800"), D("1800"))


def test_stock_59_a_purchase_saved_with_no_gst_is_marked(office, member, shop, oil, purchase):
    """The total before GST may have been typed, on a bill whose shop adds it."""
    plain = save(member, shop, a_bill(a_line(oil, "1", "900"), bill_date=ago(30)))

    page = office.get(change_address(plain))

    assert says_in(page.text).startswith("No GST is added. The last bill had it. Type each amount")


def test_stock_29_a_change_of_what_stands_under_the_lines_is_kept_once(office, with_transport):
    address, sent = as_sent(office.get(change_address(with_transport)))
    sent |= {"charge": "430", "total": "11050", "reason": "Read wrong"}

    first, again = (office.post(address, sent) for _tap in range(2))

    assert (first.status_code, first.url) == (302, again.url)
    assert notices_of(first)[-1] == "Purchase of 11,050 from Malabar Lubes updated."
    assert Change.objects.count() == 1


def test_stock_29_a_change_that_was_saved_says_so_whatever_is_wrong_on_it_now(office, purchase):
    """Its answer was lost on the way."""
    address, sent = as_sent(office.get(change_address(purchase)))
    sent |= {"total": "11000", "discount": "800", "reason": "Read wrong"}
    assert office.post(address, sent).status_code == 302

    again = office.post(address, sent | {"gst": "18 percent"})

    assert "This purchase changed after the page opened." in words_of(content(again))
    assert Change.objects.count() == 1


# Its delete (STOCK-28, STOCK-48).


def delete_address(purchase, key=None, **asked):
    keys = {"key": purchase.pk, "change_key": key or uuid.uuid7()}
    query = urlencode({"back": purchase.shop_id} | asked)
    return f"{reverse('suppliers:delete_purchase', kwargs=keys)}?{query}"


def card_in(html):
    begin = html.rindex("<dialog", 0, html.index('id="asked-dialog"'))
    return html[begin : html.index("</dialog>", begin)]


def test_stock_28_the_question_says_what_goes_and_what_is_left(office, member, shop, oil):
    bill = a_bill(a_line(oil), total="11800", number="4521", bill_date=ago(3))
    purchase = save(member, shop, bill)

    card = words_of(card_in(office.get(delete_address(purchase)).text))

    day = date_format(ago(3))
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
    bill = a_bill(a_line(oil, "10", "10000"), a_line(grease, "2", "900"), bill_date=ago(5))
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
    lines = a_line(oil, "10", "10000"), a_line(oil, "1", "0"), a_line(grease, "3", "1000")
    figures = {"total": "13230.40", "charge": "250.40", "gst": "1980"}
    saved = save(member, shop, a_bill(*lines, number="4521", bill_date=ago(3), **figures))

    history = history_in(office.get(f"{page_of(shop)}?period=all_time"))

    said = words_of(history)
    assert f"{date_format(ago(3))} Bill 4521, 2 products Not paid Rs 13,230.40" in said
    # As the paper has them, with no price for one: that is said with GST, where it is compared.
    assert (
        "5W-30 Castrol Edge 10 litres Rs 10,000 5W-30 Castrol Edge 1 litre Free Mobil XHP 222 "
        "3 litres Rs 1,000 GST Rs 1,980 Other charge Rs 250.40 "
        f"Typed by {member.user.shown_name()},"
    ) in said
    assert f'id="purchase-{saved.pk}"' in history
    assert f"/purchases/{saved.pk}/change/" in history
    assert reverse("inventory:product", kwargs={"key": oil.pk}) in history


def test_stock_49_a_discount_and_a_round_off_stand_under_the_lines_with_a_minus(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "10000"), total="9500", discount="500"))
    rounded_off = a_bill(a_line(oil, "1", "1000.40"), total="1000", bill_date=ago(90))
    save(member, shop, rounded_off)

    said = words_of(history_in(office.get(f"{page_of(shop)}?period=all_time")))

    assert "Discount Rs -500" in said
    assert "Round off Rs -0.40" in said
    assert "GST" not in said


def test_shop_45_it_shows_the_purchases_of_its_period_by_their_bills_date(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil), number="NEW-1"))
    save(member, shop, a_bill(a_line(oil), number="OLD-1", bill_date=ago(800)))

    this_year = words_of(history_in(office.get(page_of(shop))))
    all_time = words_of(history_in(office.get(f"{page_of(shop)}?period=all_time")))

    assert ("NEW-1" in this_year, "OLD-1" in this_year) == (True, False)
    assert all_time.index("NEW-1") < all_time.index("OLD-1")


def test_a_period_with_no_purchase_offers_all_time(office, member, shop, oil):
    save(member, shop, a_bill(a_line(oil), bill_date=ago(800)))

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
    save(member, shop, a_bill(a_line(oil), a_line(grease), bill_date=ago(40)))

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
            bill_date=ago(days),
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

    # Goods that came after a count stand on its day, so their row says the bill's own date too.
    counted(oil, "20", days_ago=1)
    late = a_bill(a_line(oil, "16", "10000"), bill_date=ago(4))
    save_answered(member, shop, late, came="after")
    said = f"Malabar Lubes, bill of {day_and_month(4)}"
    assert said in words_of(content(office.get(address)))

    # Floor sees the goods, and never the shop (STOCK-34).
    floor = MembershipFactory(workshop=member.workshop, role=Role.FLOOR)
    office.force_login(floor.user)
    page = content(office.get(address))
    assert "Malabar Lubes" not in page
    assert open_address(purchase) not in page


def test_stock_13_a_purchase_of_another_year_opens_under_all_time(office, member, shop, oil):
    old = save(member, shop, a_bill(a_line(oil), bill_date=ago(800)))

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
    save(member, shop, a_bill(a_line(oil, "10", "9000"), total="10620", bill_date=ago(9)))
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
    save(member, shop, a_bill(a_line(grease, "2", "900"), total="1062", bill_date=ago(9)))
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), total="11800"))
    page = office.get(change_address(purchase))
    _address, sent = as_sent(page)
    ask = re.search(r'id="purchase-rows"[^>]* hx-post="([^"]+)"', page.text)[1]

    answer = office.post(ask.replace("&amp;", "&"), fill(sent, grease, "4", ""), headers=FROM_HTMX)

    assert 'data-fill="1,800.00"' in answer.text


def test_stock_23_a_row_put_on_a_change_never_calls_that_purchase_the_last_bill(
    office, member, shop, oil
):
    save(member, shop, a_bill(a_line(oil, "10", "9000"), total="10620", bill_date=ago(9)))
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


def test_stock_22_the_search_on_a_change_works_beside_a_gst_that_cannot_be_read(
    office, purchase, oil
):
    """With no script the whole page is sent for it, and nothing on it is judged yet."""
    _address, sent = as_sent(office.get(change_address(purchase)))

    for do in ("find", "add"):
        boxes = {"find": "castrol", "add": oil.pk, "gst": "1800/-"}
        page = office.post(change_address(purchase, do=do), sent | boxes)
        assert (page.status_code, box_in(page.text, "gst")) == (200, "1800/-")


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


def test_stock_59_a_change_that_drops_the_gst_says_this_bill_had_it(office, purchase):
    _address, sent = as_sent(office.get(change_address(purchase)))

    answer = office.post(
        change_address(purchase, do="read"), sent | {"total": "10000"}, headers=FROM_HTMX
    )

    assert says_in(answer.text).startswith("No GST is added. This bill had it before. Type each")


# What the check of those fixes found, the same night.


def test_stock_24_the_change_of_a_bill_with_parts_for_a_car_opens_on_the_papers_total(
    office, member, shop, oil
):
    paper = a_bill(a_line(oil, "10", "10000"), total="14160", car_parts="2360")
    purchase = save(member, shop, paper)

    page = office.get(change_address(purchase))

    _address, sent = as_sent(page)
    assert (D(sent["total"]), D(sent["initial-total"])) == (14160, 14160)
    assert (tick_in(page.text), sent["initial-car_parts"]) == (("2360.00", True), "2360.00")
    assert says_in(page.text).endswith("Parts for a car: 2,360 , which belong in Spare shops.")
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
    newer = save(member, shop, a_bill(a_line(oil), total="12980", charge="1000"))
    page = retyped(office, newer, bill_number="4521")

    said = under_the_date(page.text)
    assert said.startswith("Bill 4521 is here already.")
    assert said.endswith("If the two are one bill, delete one of them.")
    # Its way to the older one opens it on the shop's page, where Change has its delete.
    assert reverse("suppliers:purchase", kwargs={"key": older.pk}) in content(page)
    newer.refresh_from_db()
    assert newer.bill_number == ""


def test_stock_5_a_turned_off_products_goods_are_refused_beside_their_box_with_no_question(
    office, member, shop, oil
):
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), bill_date=ago(9)))
    counted(oil, "0", days_ago=4)
    Product.objects.filter(pk=oil.pk).update(is_active=False)

    page = retyped(office, purchase, quantity="8", reason="2 never came")

    assert "turned off" in words_of(content(page))
    assert needs_in(page.text) == "Not saved yet. One thing above needs you."


@pytest.fixture
def with_car_parts(member, shop, oil):
    """A purchase whose paper of 14,160 had 2,360 of parts for a car on it."""
    paper = a_bill(a_line(oil, "10", "10000"), total="14160", car_parts="2360")
    return save(member, shop, paper)


def test_stock_24_a_change_of_the_parts_for_a_car_says_what_they_were_and_are(
    office, with_car_parts
):
    """They stand in Spare shops by then, so what they were is said too, to find them there."""
    key = uuid.uuid7()
    page = retyped(office, with_car_parts, key, total="14260", reason="Read wrong")
    # The tick was for 2,360, so it is asked for again.
    assert tick_in(page.text) == ("2460.00", False)

    answers = [sent_again(office, page, car_parts="2460.00") for _tap in range(2)]

    said = (
        "The parts for a car on this bill were 2,360, and are 2,460 now. Check them in Spare shops."
    )
    assert [notices_of(answer)[-1] for answer in answers] == [said, said]


def test_stock_28_a_tick_set_before_the_reason_is_typed_is_saved_with_it(office, with_car_parts):
    page = sent_again(office, retyped(office, with_car_parts, total="14260"), car_parts="2460.00")
    assert starts_at(page.text) == "purchase-reason"

    sent_again(office, page, reason="Read wrong")

    with_car_parts.refresh_from_db()
    assert (with_car_parts.total, with_car_parts.bill_total) == (11800, 14260)


def test_stock_24_parts_for_a_car_that_were_none_are_checked_in_spare_shops(office, with_car_parts):
    # Transport of 2,000 with its GST, which is 2,360: the tick then has nothing left to say.
    answer = retyped(office, with_car_parts, charge="2000", reason="It was transport")

    said = "The parts for a car on this bill were 2,360, and are 0 now. Check them in Spare shops."
    assert notices_of(answer)[-1] == said


def test_stock_24_a_change_of_anything_else_says_nothing_of_the_parts_for_a_car(
    office, with_car_parts
):
    answer = retyped(office, with_car_parts, bill_number="4521")

    assert notices_of(answer) == ["Purchase of 11,800 from Malabar Lubes updated."]


def test_stock_24_a_delete_names_what_its_bill_has_somewhere_else(office, with_car_parts):
    card = words_of(office.get(delete_address(with_car_parts)).text)

    assert "Its bill has parts for a car too, 2,360. Check them in Spare shops." in card
