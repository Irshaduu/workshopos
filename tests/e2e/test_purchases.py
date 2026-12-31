"""A purchase of stock in a real browser (docs/rules/stock.md): a bill typed from box to box with
the server's figures under it, what it asks at its own places, the last bill's amount filled in with
a press, a row half typed, a product found and one that is new, the rows swiped sideways on a phone,
what else the bill prints under its total, a change with its reason, a delete, leaving a bill half
typed, and the whole of it with no script. The rules themselves are tested at their services; the
pages' wiring, in apps/suppliers/tests/test_purchase_pages.py and test_purchase_change_pages.py; how
a row is swiped, in tests/js/long-row.test.js."""

import re
import uuid
from contextlib import contextmanager
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.accounts.models import Membership
from apps.audit.models import Change
from apps.inventory.models import Product
from apps.inventory.selectors import shelf_of
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.suppliers.models import Purchase
from apps.suppliers.tests.factories import ShopFactory
from apps.suppliers.tests.purchases import (
    CHECK_FIRST,
    MATCHES_AT_18,
    a_bill,
    a_line,
    ago,
    counted,
    save,
    saved_lines,
)

D = Decimal


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, stock=True, name="Malabar Lubes")


@pytest.fixture
def products(workshop):
    made = {}
    for category, name in (
        ("Engine oil", "5W-30 Castrol Edge"),
        ("Engine oil", "0W-40 Mobil 1"),
        ("Coolant", "BMW blue"),
    ):
        made[name] = ProductFactory(
            workshop=workshop,
            category=CategoryFactory(workshop=workshop, name=f"{category} {len(made)}"),
            name=name,
        )
    return made


@pytest.fixture
def bought(office, shop, products):
    """The shop's last bill: 10 litres of one oil and 4 of the other, with their GST under them."""
    member = Membership.objects.get(user=office)
    oil, mobil = products["5W-30 Castrol Edge"], products["0W-40 Mobil 1"]
    bill = a_bill(
        a_line(oil, "10", "10000"),
        a_line(mobil, "4", "4800"),
        total="17464",
        number="KL/4489",
        bill_date=ago(9),
    )
    return save(member, shop, bill)


def ready(page):
    """Waits until the page's own script and htmx are there, as they are long before a person types.
    htmx sets a page up in the moment after it has loaded."""
    page.wait_for_load_state()
    page.locator("[data-htmx-powered]").first.wait_for(state="attached")


def new_purchase(page, shop, scripts=True, dated=None):
    """New purchase, opened from the shop's own page, with the date of its bill typed when it is
    given."""
    page.goto(reverse("suppliers:stock_shop", kwargs={"key": shop.pk}))
    page.get_by_role("link", name="New purchase").first.click()
    expect(page.get_by_role("heading", name="New purchase", level=1)).to_be_visible()
    if scripts:
        ready(page)
    if dated is not None:
        page.get_by_label("Bill date").fill(dated.isoformat())


def change_of(page, purchase):
    """A purchase's change, as its shop's page opens it."""
    keys = {"key": purchase.pk, "change_key": uuid.uuid7()}
    page.goto(reverse("suppliers:change_purchase", kwargs=keys) + f"?back={purchase.shop_id}")
    ready(page)


@contextmanager
def on_its_way(page, address):
    """Holds what the page itself asks at an address while the block runs, as on a slow network, and
    waits for the first one at `wait()`. Then each goes on, in its order."""
    held = []
    page.route(address, lambda route: held.append(route))

    def wait():
        # Playwright hands over a held ask only while it is waiting.
        for _ in range(100):
            if held:
                return
            page.wait_for_timeout(50)
        pytest.fail(f"Nothing was asked at {address}")

    yield wait
    for route in held:
        route.continue_()
    page.unroute(address)


def row_of(page, name):
    return page.locator(".line", has_text=name).last


def quantity_of(page, name):
    return row_of(page, name).get_by_label(f"Total quantity of {name}")


def amount_of(page, name):
    return row_of(page, name).get_by_label(f"Total before GST for {name}")


def total_of(page):
    return page.get_by_label("Total to pay on this bill")


def says_of(page):
    """What the page says of the bill's total, under it."""
    return page.locator("#bill-says")


def under_the_total(page):
    """The boxes for what else a bill prints: a group of its own while they show."""
    return page.get_by_role("group", name="What else the bill prints")


def save_of(page):
    return page.get_by_role("button", name="Save purchase")


def comes_whole_into_its_row(part):
    """Whether this part of a row shows whole beside the pinned number, with nothing cut, once every
    move of the row is over: ours, and the engine's own that may come after it."""
    part.page.wait_for_timeout(1100)
    return is_whole_in_its_row(part)


def is_whole_in_its_row(part):
    """Whether this part of a row shows whole beside the pinned number, with nothing cut."""
    return part.evaluate(
        """part => {
            const rows = part.closest(".long__scroll").getBoundingClientRect();
            const number = part.closest(".line").querySelector(".long__index").offsetWidth;
            const box = part.getBoundingClientRect();
            return box.left >= rows.left + number - 1 && box.right <= rows.right + 1;
        }"""
    )


def test_stock_22_23_and_55_a_bill_is_typed_from_box_to_box_with_its_figures_under_it(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    quantity = quantity_of(page, "0W-40 Mobil 1")
    amount = amount_of(page, "0W-40 Mobil 1")

    # The bill's own date, from the paper: the box guesses none (STOCK-26).
    yesterday = ago(1).isoformat()
    bill_date = page.get_by_label("Bill date")
    expect(bill_date).to_have_value("")
    bill_date.fill(yesterday)

    # The figures are typed as the bill prints them, and Enter goes from one to the next.
    quantity.click()
    page.keyboard.type("20.000")
    page.keyboard.press("Enter")
    expect(amount).to_be_focused()
    page.keyboard.type("25,000.00")
    page.keyboard.press("Enter")
    expect(quantity_of(page, "5W-30 Castrol Edge")).to_be_focused()

    # The server works out the price for one, with GST as on the last bill, before the total says
    # it; then the sum, and the GST from the total alone.
    said = row_of(page, "0W-40 Mobil 1").locator(".line__per")
    expect(said).to_have_text(re.compile(r"1,475 per litre\s*last bill was 1,416"))
    expect(page.locator("#bill-sum")).to_contain_text("₹ 25,000")
    total_of(page).fill("29,500.00")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(page.locator("#bill-before")).to_contain_text("To pay before this bill: 17,464.")
    assert Purchase.objects.count() == 1

    # Enter in the last box goes to the button, and the button saves.
    page.keyboard.press("Enter")
    save_button = page.get_by_role("button", name="Save purchase")
    expect(save_button).to_be_focused()
    save_button.click()

    # The shop's page opens at the purchase: its row is open, lit and in view (STOCK-17).
    expect(page.get_by_text("Purchase of 29,500 from Malabar Lubes saved.")).to_be_visible()
    purchase = Purchase.objects.exclude(pk=bought.pk).get()
    opened = page.locator(f"#purchase-{purchase.pk}")
    expect(opened).to_be_visible()
    expect(opened).to_be_in_viewport()
    expect(opened).to_contain_text(re.compile(r"0W-40 Mobil 1\s*20 litres\s*₹ 25,000"))
    assert (purchase.total, purchase.gst) == (D("29500"), D("4500"))
    assert purchase.bill_date.isoformat() == yesterday


# What a bill has to ask, at its own places (STOCK-11, STOCK-26, STOCK-36, STOCK-37, STOCK-64).


def asked_of_a_count(page, words):
    """The question of a count with these words in its title: Did these 16 come before that?"""
    return page.get_by_role("group", name=words)


def colour_of(part):
    return part.evaluate("part => getComputedStyle(part).backgroundColor")


def test_stock_11_and_37_a_count_asks_under_its_row_and_is_calm_once_it_is_answered(
    page, sign_in, office, shop, products, bought
):
    oil = products["5W-30 Castrol Edge"]
    counted(oil, "20", days_ago=2)
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(4))
    quantity, amount = quantity_of(page, oil.name), amount_of(page, oil.name)

    # It comes as the quantity is typed, before its amount.
    quantity.fill("16")
    asks = asked_of_a_count(page, "20 litres. Did these 16 come before that?")
    expect(asks).to_be_visible()
    asking = colour_of(asks)
    after = asks.get_by_label("No, after it")
    expect(asks).to_contain_text("The shelf will say 36 litres.")

    # The page asks the server again with the answer, and it stays picked while the bill goes on.
    after.check()
    assert colour_of(asks) != asking
    amount.fill("16000")
    expect(row_of(page, oil.name).locator(".line__per")).to_contain_text("1,180 per litre")
    expect(after).to_be_checked()

    # Of another quantity it is another question, with nothing picked.
    quantity.fill("18")
    asks = asked_of_a_count(page, "20 litres. Did these 18 come before that?")
    expect(asks).to_be_visible()
    expect(asks.get_by_role("radio", checked=True)).to_have_count(0)
    assert colour_of(asks) == asking

    # Sent like that nothing is saved: the page comes back to the question, and says how many.
    total_of(page).fill("18880")
    page.get_by_role("button", name="Save purchase").click()
    left = page.locator("#save-says")
    expect(left).to_have_text("Not saved yet. One thing above needs you.")
    expect(asks).to_be_focused()
    expect(asks).to_be_in_viewport(ratio=1)
    ready(page)
    assert Purchase.objects.count() == 1
    asks.get_by_label("Yes, before it").check()
    expect(left).to_have_text("")
    page.get_by_role("button", name="Save purchase").click()

    # The purchase stands far under its notice, so the page opens at that: it is the one that asks
    # for something.
    said = "Purchase of 18,880 from Malabar Lubes saved. 5W-30 Castrol Edge stays at 20 litres, as"
    expect(page.get_by_text(said)).to_be_in_viewport(ratio=1)


def test_stock_11_a_new_question_takes_no_press_that_was_on_its_way_to_something_else(
    page, sign_in, office, shop, products, bought
):
    """It pushes the next row down, just where a finger is about to come down. Half a second later
    its answers can be pressed."""
    counted(products["0W-40 Mobil 1"], "20", days_ago=2)
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(4))
    page.evaluate(
        """() => {
            new MutationObserver(() => {
                const answer = document.querySelector(".ask-here__ways > *");
                window.asCame ??= answer ? getComputedStyle(answer).pointerEvents : null;
            }).observe(document.body, { childList: true, subtree: true });
        }"""
    )

    quantity_of(page, "0W-40 Mobil 1").fill("16")

    asks = asked_of_a_count(page, "20 litres. Did these 16 come before that?")
    expect(asks).to_be_visible()
    assert page.evaluate("window.asCame") == "none"
    asks.get_by_text("Yes, before it").click()
    expect(asks.get_by_label("Yes, before it")).to_be_checked()


def test_stock_11_another_question_takes_the_keyboard_with_the_place_of_the_old_one(
    page, sign_in, office, shop, products, bought
):
    """On a slow network the old question is answered before the new one comes."""
    oil = products["5W-30 Castrol Edge"]
    counted(oil, "20", days_ago=2)
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(4))
    quantity_of(page, oil.name).fill("16")
    old = asked_of_a_count(page, "Did these 16 come before that?").get_by_role("radio").first
    expect(old).to_be_visible()

    with on_its_way(page, "**do=read**") as wait:
        quantity_of(page, oil.name).fill("18")
        wait()
        old.focus()

    expect(asked_of_a_count(page, "Did these 18 come before that?")).to_be_focused()


def test_stock_37_an_answer_is_there_again_once_its_quantity_or_the_date_is_typed_again(
    page, sign_in, office, shop, products, bought
):
    """The question goes while a box is empty, and the answer that was picked waits for it."""
    oil = products["5W-30 Castrol Edge"]
    counted(oil, "20", days_ago=2)
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(4))
    quantity, bill_date = quantity_of(page, oil.name), page.get_by_label("Bill date")
    quantity.fill("16")
    asks = asked_of_a_count(page, "20 litres. Did these 16 come before that?")
    after = asks.get_by_label("No, after it")
    after.check()

    for box, typed_again in ((quantity, "16"), (bill_date, ago(5).isoformat())):
        box.fill("")
        expect(asks).to_have_count(0)
        box.fill(typed_again)
        expect(after).to_be_checked()

    amount_of(page, oil.name).fill("16000")
    total_of(page).fill("18880")
    page.get_by_role("button", name="Save purchase").click()
    expect(page.get_by_text("5W-30 Castrol Edge is 36 litres now.")).to_be_visible()


def test_stock_55_enter_on_an_answer_goes_to_the_next_box_and_never_saves(
    page, sign_in, office, shop, products, bought
):
    """In a form Enter on a radio or a tick presses the first button, which is Save. In Safari's
    engine a mouse that picks one leaves the keyboard on the question round it."""
    counted(products["0W-40 Mobil 1"], "20", days_ago=2)
    sign_in(page.context, office)
    # The older bill's own day, because a number is looked for in one financial year.
    new_purchase(page, shop, dated=ago(9))
    page.get_by_label("Bill number").fill("kl 4489")
    tick = page.get_by_label("It is another bill")
    tick.focus()
    page.keyboard.press("Enter")
    expect(quantity_of(page, "0W-40 Mobil 1")).to_be_focused()
    page.get_by_text("It is another bill").click()
    expect(tick).to_be_checked()
    page.keyboard.press("Enter")
    expect(quantity_of(page, "0W-40 Mobil 1")).to_be_focused()

    page.keyboard.type("6")
    asks = asked_of_a_count(page, "Did these 6 come before that?")
    answer = asks.get_by_label("Yes, before it")
    answer.focus()
    page.keyboard.press("Enter")
    expect(quantity_of(page, "5W-30 Castrol Edge")).to_be_focused()
    asks.get_by_text("Yes, before it").click()
    expect(answer).to_be_checked()
    page.keyboard.press("Enter")

    expect(quantity_of(page, "5W-30 Castrol Edge")).to_be_focused()
    expect(page.get_by_role("heading", name="New purchase", level=1)).to_be_visible()
    assert Purchase.objects.count() == 1


def test_stock_36_a_bill_that_is_here_already_is_said_as_its_number_is_typed(
    page, sign_in, office, shop, products
):
    oil, mobil = products["5W-30 Castrol Edge"], products["0W-40 Mobil 1"]
    # Of today, so its number is of this financial year on every day of it.
    older = a_bill(
        a_line(oil, "10", "10000"),
        a_line(mobil, "4", "4800"),
        total="17464",
        number="KL/4489",
        bill_date=ago(0),
    )
    save(Membership.objects.get(user=office), shop, older)
    sign_in(page.context, office)
    new_purchase(page, shop)

    # Before the date, and before any product: nothing is typed for nothing.
    page.get_by_label("Bill number").fill("kl 4489")
    asks = page.get_by_role("group", name="Bill KL/4489 is here already.")
    expect(asks).to_contain_text("17,464, 5W-30 Castrol Edge 10 litres, 0W-40 Mobil 1 4 litres.")
    asking = colour_of(asks)

    # It is another bill: calm, and the tick stays while the bill goes on.
    asks.get_by_label("It is another bill").check()
    assert colour_of(asks) != asking
    page.get_by_label("Bill date").fill(ago(0).isoformat())
    quantity_of(page, "0W-40 Mobil 1").fill("4")
    amount_of(page, "0W-40 Mobil 1").fill("4800")
    total_of(page).fill("5664")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(asks.get_by_label("It is another bill")).to_be_checked()

    # Open that one leaves this page, so it asks first, and then shows the older bill.
    asks.get_by_role("link", name="Open that one").click()
    leave = page.get_by_role("dialog", name="Not saved yet")
    leave.get_by_role("button", name="Stay here").click()
    page.get_by_role("button", name="Save purchase").click()
    # Nothing more to say, so the shop's page opens at the purchase itself.
    expect(page.locator(".purchase:has(:target)")).to_be_in_viewport()
    expect(page.get_by_text("Purchase of 5,664 from Malabar Lubes saved.")).to_be_visible()

    # Of two with that number the newest one is shown, as its own paper has it.
    new_purchase(page, shop)
    page.get_by_label("Bill number").fill("KL/4489")
    newest = page.get_by_role("group", name="Bill kl 4489 is here already.")
    newest.get_by_role("link", name="Open that one").click()
    leave.get_by_role("button", name="Leave without saving").click()
    key = Purchase.objects.get(total=D("5664")).pk
    expect(page.locator(f"#purchase-{key}")).to_be_visible()


def test_stock_27_back_to_new_purchase_never_brings_the_day_of_the_paper_before(
    page, sign_in, office, shop, products, bought
):
    """A browser fills in again what a page held, and the next bill would be saved on that day with
    no word."""
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(9))
    page.get_by_label("Bill number").fill("KL/4489")
    asks = page.get_by_role("group", name="Bill KL/4489 is here already.")
    asks.get_by_role("link", name="Open that one").click()
    leave = page.get_by_role("dialog", name="Not saved yet")
    leave.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", name="Malabar Lubes", level=1)).to_be_visible()

    page.go_back()

    expect(page.get_by_role("heading", name="New purchase", level=1)).to_be_visible()
    ready(page)
    expect(page.get_by_label("Bill date")).to_have_value("")
    expect(page.get_by_label("Bill number")).to_have_value("")

    # Nor an answer that was left: a change opens again with the one that is saved.
    counted(products["5W-30 Castrol Edge"], "20", days_ago=2)
    change_of(page, bought)
    asks = asked_of_a_count(page, "20 litres. Did these 10 come before that?")
    asks.get_by_text("No, after it").click()
    page.locator(".back").click()
    leave.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", name="Malabar Lubes", level=1)).to_be_visible()

    page.go_back()

    expect(asks.get_by_label("Yes, before it")).to_be_checked()
    expect(page.get_by_label("Why does it change?")).to_be_hidden()


def test_stock_36_a_box_in_use_never_moves_when_a_question_comes_above_it(
    phone, shop, products, bought
):
    """The bill's total finds an older one, and that is said at the page's top (STOCK-36), while the
    person types at its foot."""
    new_purchase(phone, shop, dated=ago(9))
    total = total_of(phone)
    total.tap()
    place = "box => Math.round(box.getBoundingClientRect().top)"
    phone.keyboard.type("1746")
    phone.wait_for_timeout(700)
    before = total.evaluate(place)

    phone.keyboard.type("4")
    asks = phone.get_by_role("group", name="A bill with this date and this total is here already.")
    expect(asks).to_be_attached()
    phone.wait_for_timeout(300)
    assert abs(total.evaluate(place) - before) <= 1

    phone.keyboard.press("Backspace")
    expect(asks).to_have_count(0)
    phone.wait_for_timeout(300)
    assert abs(total.evaluate(place) - before) <= 1


def test_stock_36_a_press_on_the_button_is_never_lost_to_an_answer(
    page, sign_in, office, shop, products, bought
):
    """What the server says comes above the button, just as a mouse presses it."""
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(9))
    quantity_of(page, "0W-40 Mobil 1").fill("4")
    amount_of(page, "0W-40 Mobil 1").fill("4800")
    save_button = page.get_by_role("button", name="Save purchase")
    with on_its_way(page, "**do=read**") as wait:
        total_of(page).fill("17464")
        wait()
        save_button.hover()
        page.mouse.down()
    asks = page.get_by_role("group", name="A bill with this date and this total is here already.")
    expect(asks).to_be_attached()
    page.mouse.up()

    # That total is not what the products make either, so the boxes opened over the button too.
    expect(page.locator("#save-says")).to_have_text("Not saved yet. 2 things above need you.")
    expect(asks).to_be_focused()


def test_stock_26_and_37_a_wrong_date_or_total_is_said_once_its_box_is_left(
    page, sign_in, office, shop, products, bought
):
    """A date box says each digit of a year as it comes: 0002, 0020, 0202, and only then 2026. A
    total with its comma, like 17,464, is wrong until its last digit."""
    sign_in(page.context, office)
    new_purchase(page, shop)
    bill_date = page.get_by_label("Bill date")

    bill_date.fill("0026-12-20")
    wrong = page.get_by_text("Check the year.")
    expect(wrong).to_have_count(1)
    expect(wrong).to_be_hidden()
    plain = bill_date.evaluate("box => getComputedStyle(box).borderTopColor")
    quantity_of(page, "0W-40 Mobil 1").focus()
    expect(wrong).to_be_visible()
    assert bill_date.evaluate("box => getComputedStyle(box).borderTopColor") != plain

    # A year that may be wrong is said at once, and stops nothing.
    bill_date.fill(ago(338).isoformat())
    expect(page.get_by_text("This date is 11 months back. Check the year.")).to_be_visible()

    total_of(page).fill("17,46")
    unread = page.locator("#total-says .field__error")
    expect(unread).to_have_count(1)
    expect(unread).to_be_hidden()
    quantity_of(page, "0W-40 Mobil 1").focus()
    expect(unread).to_be_visible()

    # They are about what the box held: with its last digits typed they never show, however late the
    # next answer comes, and an answer that says it is right takes them away.
    total = total_of(page)
    with on_its_way(page, "**do=read**") as wait:
        total.fill("17,464")
        wait()
        quantity_of(page, "0W-40 Mobil 1").focus()
        expect(unread).to_have_count(1)
        expect(unread).to_be_hidden()
    expect(unread).to_have_count(0)

    # The words move all that is under them, so they wait for a press that is on something there.
    bill_date.fill("0026-12-20")
    expect(wrong).to_have_count(1)
    offer = row_of(page, "0W-40 Mobil 1").get_by_role("button", name="Fill")
    quantity_of(page, "0W-40 Mobil 1").fill("4")
    expect(offer).to_be_visible()
    bill_date.focus()
    offer.click()
    expect(amount_of(page, "0W-40 Mobil 1")).to_have_value("4,800.00")
    expect(wrong).to_be_visible()

    # A page that came back for its date says that it is missing, and is as patient with a new one.
    bill_date.fill("")
    page.get_by_role("button", name="Save purchase").click()
    missing = page.get_by_text("Type the bill's date.")
    expect(missing).to_be_visible()
    expect(bill_date).to_be_focused()
    ready(page)
    bill_date.fill("0202-12-20")
    expect(missing).to_have_count(0)
    expect(wrong).to_have_count(1)
    expect(wrong).to_be_hidden()


def test_stock_37_a_double_click_reaches_its_box_with_a_wrong_date_above_it(
    page, sign_in, office, shop, products, bought
):
    """The date's words come once the press is over, and push that box down. A figure typed over it
    would then go nowhere. On Windows Safari's engine has no date box, only a plain one, so the one
    of a Mac and an iPhone is tried on GitHub alone."""
    sign_in(page.context, office)
    page.clock.install()
    new_purchase(page, shop)
    amount = amount_of(page, "0W-40 Mobil 1")
    amount.fill("5423.73")
    page.get_by_label("Bill date").fill("0026-12-20")
    wrong = page.get_by_text("Check the year.")
    expect(wrong).to_have_count(1)

    # As a slow hand does it. The page's own time stands still, but for the moment between the two,
    # so a busy machine never makes that moment longer.
    amount.hover()
    page.clock.pause_at(page.evaluate("Date.now()") + 1000)
    page.mouse.down()
    page.mouse.up()
    page.clock.run_for(400)
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    page.keyboard.type("6100")

    expect(amount).to_have_value("6100")
    expect(wrong).to_be_hidden()
    page.clock.run_for(500)
    expect(wrong).to_be_visible()


def test_stock_22_a_double_click_reaches_its_box_in_a_row_that_the_windows_foot_cuts(
    page, sign_in, office, shop, products, bought
):
    """The first press gives the box the keyboard. A page that brought the row whole into view then
    would take the box away from under the second one."""
    sign_in(page.context, office)
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.install()
    new_purchase(page, shop)
    amount = amount_of(page, "0W-40 Mobil 1")
    amount.fill("5423.73")
    page.get_by_label("Bill number").focus()
    expect(page.get_by_text("Type how many came.")).to_be_visible()
    page.evaluate("scrollTo(0, 0)")
    place = amount.bounding_box()
    page.set_viewport_size({"width": 1280, "height": int(place["y"] + place["height"]) + 4})

    page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
    page.clock.pause_at(page.evaluate("Date.now()") + 1000)
    page.mouse.down()
    page.mouse.up()
    page.clock.run_for(400)
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    page.keyboard.type("6100")

    expect(amount).to_have_value("6100")


@pytest.mark.only_browser("chromium")
def test_stock_37_a_right_hand_press_on_a_mac_keeps_no_words_back(
    page, sign_in, office, shop, products, bought
):
    """Its menu opens, and the browser never says that the button was let go."""
    sign_in(page.context, office)
    new_purchase(page, shop)
    bill_date = page.get_by_label("Bill date")
    bill_date.fill("0026-12-20")
    wrong = page.get_by_text("Check the year.")
    expect(wrong).to_have_count(1)
    for kind in ("pointerdown", "mousedown", "contextmenu"):
        bill_date.dispatch_event(kind, {"button": 2, "bubbles": True})

    bill_date.focus()
    page.keyboard.press("Enter")

    expect(wrong).to_be_visible()


def test_stock_37_a_page_that_came_back_never_pulls_back_a_person_who_goes_on(
    page, sign_in, office, shop, products, bought
):
    """It starts at the total, and is looked at again some moments after. By then the person is at
    the rows."""
    sign_in(page.context, office)
    page.set_viewport_size({"width": 1280, "height": 420})
    page.clock.install()
    new_purchase(page, shop, dated=ago(0))
    quantity_of(page, "0W-40 Mobil 1").fill("4")
    amount_of(page, "0W-40 Mobil 1").fill("4800")

    # The page's own time stands still while the engine itself brings the box into view, which takes
    # as long as the machine needs.
    page.clock.pause_at(page.evaluate("Date.now()") + 1000)
    page.get_by_role("button", name="Save purchase").click()
    expect(page.get_by_text("Type the total of the bill.")).to_be_attached()
    expect(total_of(page)).to_be_focused()
    page.wait_for_function("scrollY > 0")
    page.wait_for_timeout(500)
    page.evaluate(
        """() => {
            document.body.dispatchEvent(new WheelEvent("wheel", { bubbles: true }));
            scrollTo(0, 0);
        }"""
    )
    page.clock.run_for(1000)

    assert page.evaluate("scrollY") == 0


def test_stock_37_the_page_says_how_many_things_are_left_and_counts_them_down(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    left = page.locator("#save-says")
    edge = "box => getComputedStyle(box).borderTopColor"
    bill_date = page.get_by_label("Bill date")
    plain = bill_date.evaluate(edge)

    page.get_by_role("button", name="Save purchase").click()
    expect(left).to_have_text("Not saved yet. 3 things above need you.")
    expect(bill_date).to_be_focused()
    ready(page)
    assert bill_date.evaluate(edge) != plain
    expect(page.get_by_text("Type at least one product.")).to_be_visible()

    bill_date.fill(ago(0).isoformat())
    expect(left).to_have_text("Not saved yet. 2 things above need you.")
    assert bill_date.evaluate(edge) == plain
    quantity_of(page, "0W-40 Mobil 1").fill("4")
    amount_of(page, "0W-40 Mobil 1").fill("4800")
    expect(left).to_have_text("Not saved yet. One thing above needs you.")
    expect(page.get_by_text("Type at least one product.")).to_have_count(0)
    total_of(page).fill("5664")
    expect(left).to_have_text("")
    page.get_by_role("button", name="Save purchase").click()
    expect(page.get_by_text("Purchase of 5,664 from Malabar Lubes saved.")).to_be_visible()


def test_stock_64_a_changed_date_or_answer_moves_the_goods_only_as_the_person_says(
    page, sign_in, office, shop, products, browser_asked
):
    member, oil = Membership.objects.get(user=office), products["5W-30 Castrol Edge"]
    late = save(member, shop, a_bill(a_line(oil, "16", "10000"), bill_date=ago(9)))
    counted(oil, "20", days_ago=7)
    sign_in(page.context, office)
    change_of(page, late)
    why = page.get_by_label("Why does it change?")
    asks = asked_of_a_count(page, "20 litres. Did these 16 come before that?")
    counted_in, after = (asks.get_by_role("radio").nth(place) for place in (0, 1))

    # Calm, with the answer its goods have. Another one asks why, and leaving asks first.
    expect(counted_in).to_be_checked()
    calm = colour_of(asks)
    expect(why).to_be_hidden()
    after.check()
    expect(why).to_be_visible()
    page.locator(".back").click()
    leave = page.get_by_role("dialog", name="Not saved yet")
    leave.get_by_role("button", name="Stay here").click()
    counted_in.check()
    expect(why).to_be_hidden()

    # The bill's date is put right to a day after the count: it is asked again, and a yes leaves
    # the number as it is.
    page.get_by_label("Bill date").fill(ago(6).isoformat())
    expect(asks.get_by_role("radio", checked=True)).to_have_count(0)
    assert colour_of(asks) != calm
    counted_in.check()
    why.fill("The bill is of another day")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Purchase of 10,000 from Malabar Lubes updated.")).to_be_visible()
    late.refresh_from_db()
    assert (late.bill_date, shelf_of(shop.workshop, late.branch, oil).number) == (ago(6), 20)
    assert browser_asked == []


def test_stock_11_on_a_phone_a_question_is_held_in_view_while_its_row_is_swiped(
    phone, shop, products, bought
):
    oil = products["5W-30 Castrol Edge"]
    counted(oil, "20", days_ago=2)
    new_purchase(phone, shop, dated=ago(4))
    quantity_of(phone, oil.name).tap()
    phone.keyboard.type("16")
    asks = asked_of_a_count(phone, "Did these 16 come before that?")
    expect(asks).to_be_visible()
    phone.keyboard.press("Enter")
    expect(amount_of(phone, oil.name)).to_be_focused()
    phone.wait_for_function("() => document.querySelector('.long__scroll').scrollLeft > 100")

    # The row is at its amount now, and the question stands whole all the same.
    assert comes_whole_into_its_row(asks)
    asks.get_by_text("No, after it").tap()
    expect(asks.get_by_role("radio").nth(1)).to_be_checked()
    # An answer never swipes the row back to its product.
    phone.wait_for_timeout(600)
    assert phone.evaluate("document.querySelector('.long__scroll').scrollLeft") > 100
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_stock_11_on_a_phone_with_text_twice_as_big_a_question_shows_whole(
    phone, shop, products, bought
):
    oil = products["5W-30 Castrol Edge"]
    counted(oil, "20", days_ago=2)
    phone.set_viewport_size({"width": 375, "height": 740})
    # The older bill's own day, because a number is looked for in one financial year.
    new_purchase(phone, shop, dated=ago(9))
    phone.get_by_label("Bill number").fill("KL/4489")
    here_already = phone.get_by_role("group", name="Bill KL/4489 is here already.")
    expect(here_already).to_be_visible()
    quantity_of(phone, oil.name).fill("16")
    asks = asked_of_a_count(phone, "Did these 16 come before that?")
    expect(asks).to_be_visible()

    phone.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")

    is_cut = """part => {
        const { right } = part.getBoundingClientRect();
        return [...part.querySelectorAll("span, small, p, a")].some(
            (words) => words.getBoundingClientRect().right > right + 1);
    }"""
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for width in (375, 320):
        phone.set_viewport_size({"width": width, "height": 740})
        assert not asks.evaluate(is_cut), width
        assert not here_already.evaluate(is_cut), width


def test_stock_37_on_a_phone_a_page_comes_back_to_what_it_needs_clear_of_the_bar(
    phone, office, shop, products, bought
):
    """Safari's engine brings a box just into the screen, and there the bar lies over it."""
    is_clear = """box => {
        const bar = document.querySelector(".tab-bar").getBoundingClientRect();
        const words = document.querySelector("#total-says .field__error, #why-says .field__error");
        return [box, words ?? box].every((part) => part.getBoundingClientRect().bottom <= bar.top);
    }"""
    is_on_top = """part => {
        const { left, top, bottom } = part.getBoundingClientRect();
        return [top + 2, bottom - 2].every(
            (y) => part.contains(document.elementFromPoint(left + 20, y)));
    }"""
    # A shop's first bill with no product yet starts at the search.
    first = ShopFactory(workshop=shop.workshop, stock=True, name="Kochi Oils")
    phone.set_viewport_size({"width": 375, "height": 667})
    new_purchase(phone, first, dated=ago(0))
    total_of(phone).fill("900")
    phone.get_by_role("button", name="Save purchase").tap()
    search = phone.get_by_label("Find a product")
    expect(phone.get_by_text("Type at least one product.")).to_be_visible()
    expect(search).to_be_focused()
    phone.wait_for_timeout(1000)
    assert search.evaluate(is_clear)

    new_purchase(phone, shop, dated=ago(0))
    quantity_of(phone, "0W-40 Mobil 1").fill("4")
    amount_of(phone, "0W-40 Mobil 1").fill("4800")
    phone.get_by_role("button", name="Save purchase").tap()
    total = total_of(phone)
    expect(phone.get_by_text("Type the total of the bill.")).to_be_visible()
    expect(total).to_be_focused()
    ready(phone)
    phone.wait_for_timeout(1000)
    assert total.evaluate(is_clear)

    # A total that says another figure comes back to the boxes under it, with its words in view, on
    # the smallest iPhone too, where the boxes are taller than the screen.
    phone.set_viewport_size({"width": 320, "height": 568})
    total.fill("6000")
    expect(under_the_total(phone)).to_be_visible()
    save_of(phone).tap()
    expect(phone.get_by_text("Not saved yet. One thing above needs you.")).to_be_attached()
    expect(under_the_total(phone)).to_be_focused()
    ready(phone)
    phone.wait_for_timeout(1000)
    for part in (says_of(phone).locator("p"), phone.locator("#purchase-charge")):
        assert part.evaluate(is_on_top)
    phone.set_viewport_size({"width": 375, "height": 667})

    # With the old balance in it, it is the total that is typed again: what to type stands in view,
    # and the figure is picked, so the new one goes in its place.
    total.fill("23128")
    words = says_of(phone).get_by_text("Type this bill's total alone: 5,664.")
    expect(words).to_be_visible()
    with phone.expect_navigation():
        save_of(phone).tap()
    expect(total).to_be_focused()
    ready(phone)
    phone.wait_for_timeout(1000)
    assert words.evaluate(is_on_top)
    phone.keyboard.type("5664")
    expect(total).to_have_value("5664")

    change_of(phone, bought)
    quantity_of(phone, "0W-40 Mobil 1").fill("3")
    why = phone.get_by_label("Why does it change?")
    expect(why).to_be_visible()
    phone.get_by_role("button", name="Save", exact=True).tap()
    expect(phone.get_by_text("Type why it changes.")).to_be_visible()
    expect(why).to_be_focused()
    ready(phone)
    phone.wait_for_timeout(1000)
    assert why.evaluate(is_clear)


@pytest.mark.only_browser("webkit")
def test_stock_37_a_figure_to_type_again_is_picked_though_the_script_is_ready_first(
    phone, office, shop, products, bought
):
    """Safari's engine runs the page's script while its styles are on their way. The box gets the
    keyboard after that, with the caret at the figure's start: 5664 was typed as 566423128."""
    new_purchase(phone, shop, dated=ago(0))
    quantity_of(phone, "0W-40 Mobil 1").fill("4")
    amount_of(phone, "0W-40 Mobil 1").fill("4800")
    total = total_of(phone)
    total.fill("23128")
    expect(says_of(phone)).to_contain_text("That is the old balance.")

    with on_its_way(phone, "**/suppliers/purchases.css") as wait:
        save_of(phone).tap()
        wait()
        expect(phone.locator(".lines.is-ready")).to_be_attached()

    expect(total).to_be_focused()
    is_picked = "() => document.activeElement.selectionEnd > document.activeElement.selectionStart"
    phone.wait_for_function(is_picked, timeout=5000)
    phone.keyboard.type("5664")
    expect(total).to_have_value("5664")


def test_stock_63_a_press_fills_in_the_last_bills_amount_and_never_an_old_one(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    quantity, amount = quantity_of(page, "0W-40 Mobil 1"), amount_of(page, "0W-40 Mobil 1")
    offer = row_of(page, "0W-40 Mobil 1").get_by_role("button", name="Fill")
    expect(offer).to_have_count(0)
    # An empty row says its last price only while it is in use.
    last = row_of(page, "0W-40 Mobil 1").get_by_text("last bill was")
    expect(last).to_be_hidden()
    quantity.focus()
    expect(last).to_be_visible()

    quantity.fill("6")
    its_name = "Fill 7,200.00 for 0W-40 Mobil 1, at the last bill's price"
    expect(offer).to_have_accessible_name(its_name)
    expect(amount).to_have_value("")

    # Its quantity changes, and the answer is slow: what was offered for the old one goes out of
    # sight, and a press on it before that does nothing.
    with on_its_way(page, "**do=read**") as wait:
        quantity.fill("5")
        offer.dispatch_event("click")
        wait()
        expect(offer).to_be_hidden()
        assert amount.input_value() == ""
    expect(offer).to_contain_text("6,000.00")

    # An error is no answer: what was offered for the old quantity stays out of sight.
    page.route("**do=read**", lambda route: route.fulfill(status=502), times=1)
    with page.expect_response(lambda answer: answer.status == 502):
        quantity.fill("8")
    expect(offer).to_be_hidden()
    quantity.fill("5")
    expect(offer).to_be_visible()

    # Tab never stops at a button that goes as something is typed.
    amount.focus()
    page.keyboard.type("0")
    page.keyboard.press("Tab")
    other = quantity_of(page, "5W-30 Castrol Edge")
    expect(other).to_be_focused()
    amount.fill("")
    expect(offer).to_be_visible()

    # An answer that comes while the finger is on the button leaves it there.
    with on_its_way(page, "**do=read**") as wait:
        other.fill("1")
        wait()
        # On a phone the row is brought to the box in use for a moment. A finger that swipes it ends
        # that, and this scroll is none.
        page.wait_for_timeout(700)
        offer.hover()
        page.mouse.down()
    expect(row_of(page, "5W-30 Castrol Edge").get_by_role("button", name="Fill")).to_be_visible()
    page.mouse.up()
    expect(amount).to_have_value("6,000.00")
    expect(amount).to_be_focused()
    expect(offer).to_have_count(0)
    expect(row_of(page, "0W-40 Mobil 1").locator(".line__per")).to_have_text("1,416 per litre")
    # The bill's total is typed from the paper, so it finds an amount filled in without reading.
    expect(total_of(page)).to_have_value("")
    # Another figure is typed over it, as over any box that Enter brings.
    page.keyboard.type("5900")
    expect(amount).to_have_value("5900")

    # With the keyboard in a row half typed, what it needs comes only when the press that leaves it
    # is over. Else it would move this button away from under the finger.
    amount.fill("")
    expect(page.get_by_text("Type its amount. 0 is free goods.")).to_have_count(2)
    below = row_of(page, "5W-30 Castrol Edge").get_by_role("button", name="Fill")
    below.click(delay=80)
    castrol = amount_of(page, "5W-30 Castrol Edge")
    expect(castrol).to_have_value("1,000.00")


@pytest.mark.only_browser("chromium")
def test_stock_63_a_button_that_the_windows_foot_cuts_is_pressed_all_the_same(
    page, sign_in, office, shop, products, bought
):
    """With a mouse, which gives a button the keyboard as it is pressed: the page never moves to it
    then, or the mouse would be let go on something else."""
    sign_in(page.context, office)
    new_purchase(page, shop)
    quantity_of(page, "0W-40 Mobil 1").fill("6")
    fill = row_of(page, "0W-40 Mobil 1").get_by_role("button", name="Fill")
    expect(fill).to_be_visible()
    place = fill.bounding_box()
    page.set_viewport_size({"width": 1280, "height": int(place["y"]) + 12})

    page.mouse.move(place["x"] + 20, place["y"] + 6)
    page.mouse.down()
    page.wait_for_timeout(120)
    page.mouse.up()

    expect(amount_of(page, "0W-40 Mobil 1")).to_have_value("7,200.00")


def test_stock_22_a_row_half_typed_says_what_it_needs_once_it_is_left(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(0))
    name = "0W-40 Mobil 1"
    needs = page.get_by_text("Type its amount. 0 is free goods.")
    edge = "box => getComputedStyle(box.closest('.figure-box')).borderTopColor"
    plain = amount_of(page, "5W-30 Castrol Edge").evaluate(edge)

    # Nobody is told off while typing in the row.
    quantity_of(page, name).fill("4")
    expect(needs).to_have_count(1)
    expect(needs).to_be_hidden()

    total = total_of(page)
    total.focus()
    expect(needs).to_be_visible()
    red = amount_of(page, name).evaluate(edge)
    assert red not in (plain, quantity_of(page, name).evaluate(edge))
    amount_of(page, name).focus()
    expect(needs).to_be_hidden()
    # The other way round it is the quantity that is marked.
    quantity_of(page, name).fill("")
    amount_of(page, name).fill("4800")
    total.focus()
    expect(page.get_by_text("Type how many came.")).to_be_visible()
    assert quantity_of(page, name).evaluate(edge) == red
    quantity_of(page, name).fill("4")
    amount_of(page, name).fill("")

    # Sent, it says so at once, with the keyboard in the box. A figure there takes both away.
    total.fill("5664")
    page.get_by_role("button", name="Save purchase").click()
    expect(amount_of(page, name)).to_be_focused()
    ready(page)
    expect(needs).to_be_visible()
    assert amount_of(page, name).evaluate(edge) == red
    page.keyboard.type("4800")
    expect(needs).to_have_count(0)
    assert amount_of(page, name).evaluate(edge) != red


def test_stock_22_what_a_row_needs_goes_with_the_figures_it_was_about(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(0))
    name, other = "0W-40 Mobil 1", "5W-30 Castrol Edge"
    quantity, amount = quantity_of(page, name), amount_of(page, name)
    edge = "box => getComputedStyle(box.closest('.figure-box')).borderTopColor"

    # Its quantity was read alone, while the person looked at the paper. Then the row is full, and
    # it is left before the next answer is here.
    quantity.fill("4")
    needs = page.get_by_text("Type its amount. 0 is free goods.")
    expect(needs).to_have_count(1)
    with on_its_way(page, "**do=read**") as wait:
        amount.focus()
        page.keyboard.type("4800")
        page.keyboard.press("Enter")
        expect(quantity_of(page, other)).to_be_focused()
        expect(needs).to_be_hidden()
        assert amount.evaluate(edge) == quantity.evaluate(edge)
        wait()
    expect(needs).to_have_count(0)

    # An amount typed in the wrong row, and sent. Taken out again it leaves nothing red behind.
    amount_of(page, other).fill("900")
    total_of(page).fill("5664")
    page.get_by_role("button", name="Save purchase").click()
    empty = quantity_of(page, other)
    expect(empty).to_be_focused()
    ready(page)
    expect(empty).to_have_attribute("aria-invalid", "true")
    red = empty.evaluate(edge)
    amount_of(page, other).fill("")
    total_of(page).focus()
    expect(page.get_by_text("Type how many came.")).to_have_count(0)
    expect(empty).not_to_have_attribute("aria-invalid", "true")
    assert empty.evaluate(edge) != red


@pytest.fixture
def phone(browser, browser_name, browser_context_args, playwright, sign_in, office):
    """A page on a phone's touch screen, signed in, in either engine."""
    device = playwright.devices["iPhone 17" if browser_name == "webkit" else "Pixel 7"]
    context = browser.new_context(**browser_context_args | device)
    sign_in(context, office)
    yield context.new_page()
    context.close()


def test_stock_22_on_a_phone_the_rows_swipe_and_the_box_in_use_shows_whole(
    phone, shop, products, bought
):
    new_purchase(phone, shop)
    quantity, amount = quantity_of(phone, "0W-40 Mobil 1"), amount_of(phone, "0W-40 Mobil 1")
    name = row_of(phone, "0W-40 Mobil 1").locator(".line__name")
    chip = row_of(phone, "5W-30 Castrol Edge").locator(".long__chip")
    said = row_of(phone, "0W-40 Mobil 1").locator(".line__per > div")
    bar, mark = phone.locator(".long__bar"), phone.locator(".long__thumb")
    place = "mark => mark.getBoundingClientRect().left"

    # The bar says that there is more, and the page itself never moves sideways.
    expect(bar).to_be_visible()
    at_the_start = mark.evaluate(place)
    expect(chip).to_have_css("opacity", "0")
    quantity.tap()
    phone.keyboard.type("6")
    assert is_whole_in_its_row(quantity)
    assert is_whole_in_its_row(name)

    # The figures of a usual bill show whole in their boxes.
    is_cut = "box => box.scrollWidth > box.clientWidth"
    quantity.fill("16.000")
    amount.fill("20,603.39")
    assert not (quantity.evaluate(is_cut) or amount.evaluate(is_cut))
    amount.fill("")
    quantity.fill("6")

    # An amount comes with the price it makes, and then each row's name stands on a chip.
    phone.keyboard.press("Enter")
    expect(amount).to_be_focused()
    expect(said).to_contain_text("Fill")
    phone.wait_for_function("() => document.querySelector('.long__scroll').scrollLeft > 100")
    expect(chip).to_have_css("opacity", "1")
    expect(chip).to_have_text("5W-30 Castrol Edge")
    phone.keyboard.type("7,200.00")
    expect(said).to_contain_text("1,416 per litre")
    assert comes_whole_into_its_row(amount)
    assert is_whole_in_its_row(said.locator(".line__price"))
    assert mark.evaluate(place) > at_the_start
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    # The next row starts at its product again.
    phone.keyboard.press("Enter")
    expect(quantity_of(phone, "5W-30 Castrol Edge")).to_be_focused()
    assert comes_whole_into_its_row(quantity_of(phone, "5W-30 Castrol Edge"))
    assert is_whole_in_its_row(row_of(phone, "5W-30 Castrol Edge").locator(".line__name"))

    # A row that is swiped by hand stays where the person put it.
    rows = phone.locator(".long__scroll")
    amount = amount_of(phone, "5W-30 Castrol Edge")
    phone.keyboard.press("Enter")
    expect(amount).to_be_focused()
    # Safari's engine makes a move of its own some moments after ours. It never has the last word.
    phone.wait_for_timeout(150)
    rows.evaluate("rows => { rows.scrollLeft = 0; }")
    assert comes_whole_into_its_row(amount)
    rows.dispatch_event("pointerdown")
    rows.evaluate("rows => { rows.scrollLeft = 0; }")
    # A row that changes its size, as when an answer comes, is no reason to move it back.
    name.evaluate("name => { name.style.paddingBottom = '9px'; }")
    phone.wait_for_timeout(300)
    assert rows.evaluate("rows => rows.scrollLeft") == 0


def test_stock_55_on_a_phone_the_box_in_use_is_never_under_the_bar(phone, office, shop, workshop):
    """The bar holds on to the screen's foot, and a long list goes on under it."""
    member = Membership.objects.get(user=office)
    category = CategoryFactory(workshop=workshop, name="Engine oil")
    oils = [
        ProductFactory(workshop=workshop, category=category, name=f"Oil {number:02d}")
        for number in range(12)
    ]
    # A long part number has no room in its column, and still takes none from the boxes beside it.
    part_number = "HU7020Z/A2711800009/A2711840025"
    filters = ProductFactory(workshop=workshop, category=category, name=part_number)
    lines = [a_line(filters, "1", "1000"), *(a_line(oil, "4", "4000") for oil in oils)]
    save(member, shop, a_bill(*lines, total="57820"))
    new_purchase(phone, shop, dated=ago(0))
    assert is_whole_in_its_row(quantity_of(phone, part_number))
    # The list goes on under the screen's foot, and the bar stands there all the same.
    expect(phone.locator(".long__bar")).to_be_in_viewport(ratio=1)

    quantity_of(phone, "Oil 00").tap()
    for number in range(11):
        phone.keyboard.press("Enter")
        phone.keyboard.press("Enter")
        box = quantity_of(phone, f"Oil {number + 1:02d}")
        expect(box).to_be_focused()
        assert phone.evaluate(
            """box => {
                const bar = document.querySelector(".long__bar").getBoundingClientRect();
                return box.getBoundingClientRect().bottom <= bar.top;
            }""",
            box.element_handle(),
        ), f"row {number + 2}"

    # A bill that is refused comes back to the wrong box, with its words clear of the bar too.
    quantity_of(phone, "Oil 11").fill("4")
    total_of(phone).fill("400")
    phone.get_by_role("button", name="Save purchase").tap()
    expect(amount_of(phone, "Oil 11")).to_be_focused()
    ready(phone)
    phone.wait_for_timeout(500)
    assert phone.evaluate(
        """words => words.getBoundingClientRect().bottom <=
            document.querySelector(".long__bar").getBoundingClientRect().top""",
        row_of(phone, "Oil 11").locator(".long__words").element_handle(),
    )


def test_stock_22_a_product_found_again_has_its_own_row_or_one_more_under_it(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    # The way to the search from the line over the rows: a place on this page, so nothing asks.
    page.get_by_role("link", name="Find it under the list").click()
    search = page.get_by_label("Another product")
    expect(search).to_be_focused()
    names = page.locator(".line__name")
    mobil = page.locator("#products-found").get_by_role("button", name="0W-40 Mobil 1")
    expect(names).to_have_text(["0W-40 Mobil 1", "5W-30 Castrol Edge"])

    # Its row is there and empty, so the keyboard goes to it.
    search.press_sequentially("0w40")
    mobil.click()
    expect(quantity_of(page, "0W-40 Mobil 1")).to_be_focused()
    expect(search).to_have_value("")
    expect(names).to_have_count(2)
    page.keyboard.type("16")

    # Once it is typed, one more comes right under it, as a bill lists one oil in two can sizes.
    search.press_sequentially("0w40")
    mobil.click()
    expect(names).to_have_text(["0W-40 Mobil 1", "0W-40 Mobil 1", "5W-30 Castrol Edge"])
    second = page.locator(".line").nth(1).locator(".field__input").first
    expect(second).to_be_focused()

    # On a slow network the person goes on typing, and the row that comes then leaves the keyboard
    # with them, in the middle of a number.
    castrol = amount_of(page, "5W-30 Castrol Edge")
    search.press_sequentially("0w40")
    with on_its_way(page, "**do=add**") as wait:
        mobil.click()
        wait()
        castrol.focus()
        page.keyboard.type("54")
    expect(search).to_have_value("")
    page.keyboard.type("23.73")
    expect(castrol).to_have_value("5423.73")
    castrol.fill("")

    # Or at the next name in the search, whose list stays too.
    search.press_sequentially("0w40")
    with on_its_way(page, "**do=add**") as wait:
        mobil.click()
        wait()
        search.fill("castrol")
        found = page.locator("#products-found").get_by_role("button", name="5W-30 Castrol Edge")
        expect(found).to_be_visible()
    page.wait_for_timeout(500)
    expect(found).to_be_visible()
    expect(search).to_be_focused()
    expect(search).to_have_value("castrol")
    search.fill("")

    # A search's answer that comes after a product was picked never brings its list back.
    search.press_sequentially("0w4")
    expect(mobil).to_be_visible()
    with on_its_way(page, "**do=find**") as wait:
        search.press_sequentially("0")
        wait()
        mobil.click()
        expect(second).to_be_focused()
    page.wait_for_timeout(500)
    expect(mobil).to_have_count(0)

    # New product, of an oil that is there under another spelling: a yes goes to that empty row.
    search.press_sequentially("0w 40 mobil-1")
    page.locator("#products-found").get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    card.get_by_label("Category").fill("Engine oil 0")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    card.get_by_role("button", name="Yes, use that one").click()
    expect(card).to_have_count(0)
    expect(second).to_be_focused()
    expect(names).to_have_count(3)
    assert Product.objects.count() == 3


def test_stock_22_a_product_is_found_and_a_new_one_is_added_with_nothing_typed_lost(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    page.get_by_label("Bill number").fill("KL/4521")
    search = page.get_by_label("Another product")

    # Found as it is typed; Enter goes to it, and its row takes the keyboard.
    search.press_sequentially("bmw")
    found = page.locator("#products-found").get_by_role("button", name="BMW blue")
    expect(found).to_be_visible()
    search.press("Enter")
    expect(found).to_be_focused()
    page.keyboard.press("Enter")
    expect(quantity_of(page, "BMW blue")).to_be_focused()
    expect(search).to_have_value("")
    expect(found).to_have_count(0)
    page.keyboard.type("5")

    # One that is not there is added on a card over the page, with the Stock list's own boxes.
    search.press_sequentially("Shell Rimula")
    expect(page.get_by_text("No product matches.")).to_be_visible()
    page.locator("#products-found").get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    expect(card).to_be_visible()
    expect(card.and_(page.locator(":modal"))).to_be_visible()
    expect(card.get_by_label("Name")).to_have_value("Shell Rimula")
    card.get_by_label("Category").fill("   ")
    # The card came just now, and its boxes follow the unit all the same (STOCK-1).
    card.get_by_label("Unit", exact=True).select_option("litre")
    expect(card.locator(".figure-box__unit")).to_have_text(["litre", "per litre"])
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    expect(card.get_by_text("Type a category.")).to_be_visible()
    expect(card.and_(page.locator(":modal"))).to_be_visible()
    card.get_by_label("Category").fill("Truck oil")
    card.get_by_role("button", name="Add product").click()

    # The card goes, its row is there with the keyboard in it, and all that was typed stays.
    expect(card).to_have_count(0)
    expect(quantity_of(page, "Shell Rimula")).to_be_focused()
    page.keyboard.type("2")
    expect(page.get_by_label("Bill number")).to_have_value("KL/4521")
    expect(quantity_of(page, "BMW blue")).to_have_value("5")
    assert Product.objects.get(name="Shell Rimula").category.name == "Truck oil"

    # A card's own send is no leaving: the page still asks before it goes.
    page.locator(".back").click()
    asks = page.get_by_role("dialog", name="Not saved yet")
    expect(asks).to_be_visible()
    asks.get_by_role("button", name="Stay here").click()
    expect(quantity_of(page, "Shell Rimula")).to_have_value("2")


# What else a bill prints under its products, in the boxes under its total (STOCK-24, STOCK-59).


def ten_litres(page, shop):
    """New purchase, with one line of 10,000 typed, at a shop whose bills have GST under them."""
    new_purchase(page, shop, dated=ago(0))
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")


def test_stock_24_and_59_what_else_a_bill_prints_is_typed_under_its_total(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    charge = boxes.get_by_label("Transport or another charge")
    gst = boxes.get_by_label("GST on these products")

    # A usual bill never shows them.
    total.fill("11800")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(boxes).to_have_count(0)

    # Another total opens them, with the GST that the page works out in its own box.
    total.fill("12095")
    expect(says_of(page)).to_have_text("The products with GST are 11,800. This total is 295 more.")
    expect(boxes).to_be_visible()
    expect(gst).to_have_value("1800")
    asking = colour_of(boxes)

    # The transport is typed as the bill prints it, and what is typed while an answer comes stays.
    total.press("Enter")
    expect(charge).to_be_focused()
    with on_its_way(page, "**do=read**") as wait:
        page.keyboard.type("2")
        wait()
        page.keyboard.type("5")
    page.keyboard.type("0")
    expect(charge).to_have_value("250")
    # The page finds the GST on it, and is calm.
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(gst).to_have_value("1845")
    assert colour_of(boxes) != asking

    # Enter goes on to the other two, and then to the button.
    for box in (boxes.get_by_label("Discount"), gst, save_of(page)):
        page.keyboard.press("Enter")
        expect(box).to_be_focused()
    save_of(page).click()
    expect(page.get_by_text("Purchase of 12,095 from Malabar Lubes saved.")).to_be_visible()
    purchase = Purchase.objects.exclude(pk=bought.pk).get()
    assert (purchase.gst, purchase.other_charge) == (D("1845"), D("250"))


def test_stock_59_the_pages_own_gst_never_comes_under_a_hand_and_a_typed_one_stays(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    gst = boxes.get_by_label("GST on these products")
    total.fill("12095")
    expect(gst).to_have_value("1800")

    # It is worked out again while a person is in its box, so it comes as they leave.
    with on_its_way(page, "**do=read**") as wait:
        boxes.get_by_label("Transport or another charge").fill("250")
        wait()
        gst.focus()
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(gst).to_have_value("1800")
    total.focus()
    expect(gst).to_have_value("1845")

    # The one on the paper counts from then on, whatever the rest says.
    gst.fill("1,900.00")
    said = "The products with GST and the charge are 12,150. This total is 55 less."
    expect(says_of(page)).to_have_text(said)
    total.fill("12150")
    expect(says_of(page)).to_have_text("Matches the bill. GST is added: 1,900.")
    expect(gst).to_have_value("1,900.00")

    # Also one that is the figure the page itself had once.
    amount_of(page, "5W-30 Castrol Edge").fill("15000")
    expect(says_of(page)).to_contain_text("The products with GST and the charge are 17,150.")
    gst.fill("1845")
    total.fill("17095")
    expect(says_of(page)).to_have_text("Matches the bill. GST is added: 1,845.")
    expect(gst).to_have_value("1845")


def test_stock_59_the_pages_very_figure_typed_from_the_paper_stays_too(
    page, sign_in, office, shop, products, bought
):
    """A product was forgotten, and the page then works out another GST."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    gst = boxes.get_by_label("GST on these products")
    charge = boxes.get_by_label("Transport or another charge")

    # One typed where the page has none, and taken out again, leaves it to the page.
    total.fill("12000")
    charge.fill("250")
    total.fill("10250")
    expect(gst).to_have_value("")
    gst.fill("18")
    gst.fill("")
    total.fill("12095")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)

    charge.fill("")
    total.fill("16800")
    expect(gst).to_have_value("1800")
    gst.fill("1800")

    quantity_of(page, "0W-40 Mobil 1").fill("4")
    amount_of(page, "0W-40 Mobil 1").fill("5000")

    expect(says_of(page)).to_have_text("Matches the bill. GST is added: 1,800.")
    expect(gst).to_have_value("1800")


def test_stock_24_enter_goes_on_at_the_discount_when_the_total_says_less(
    page, sign_in, office, shop, products, bought
):
    """From the total, and from the boxes that a page came back for."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    discount = under_the_total(page).get_by_label("Discount")
    total_of(page).fill("10620")
    expect(says_of(page)).to_contain_text("This total is 1,180 less.")
    total_of(page).press("Enter")
    expect(discount).to_be_focused()

    save_of(page).click()
    boxes = under_the_total(page)
    expect(boxes).to_be_focused()
    # A screen reader hears there what is left, and what to check first.
    heard = f"The products with GST are 11,800. This total is 1,180 less. {CHECK_FIRST}"
    expect(boxes).to_have_accessible_description(heard)
    ready(page)
    page.keyboard.press("Enter")
    expect(discount).to_be_focused()


def test_stock_65_the_boxes_stay_shut_while_the_total_itself_holds_the_old_balance(
    page, sign_in, office, shop, products, bought
):
    """Two presses of Enter would type it as a charge, and save it twice."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    total = total_of(page)
    total.fill("29264")
    expect(says_of(page)).to_contain_text("That is the old balance. Type this bill's total alone")
    expect(under_the_total(page)).to_have_count(0)

    total.press("Enter")
    expect(save_of(page)).to_be_focused()
    save_of(page).press("Enter")

    expect(page.get_by_text("Not saved yet. One thing above needs you.")).to_be_visible()
    expect(total).to_be_focused()
    ready(page)
    total.fill("11800")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    save_of(page).click()
    expect(page.get_by_text("Purchase of 11,800 from Malabar Lubes saved.")).to_be_visible()


def test_stock_24_the_boxes_stay_while_a_person_is_at_one_and_the_button_never_moves_away(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    discount = boxes.get_by_label("Discount")
    total.fill("10620")
    discount.fill("1,180.00")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)

    # The bill's own total was before that discount, so its box is emptied again.
    total.fill("11800")
    expect(says_of(page)).to_have_text(
        "This total matches without the discount. Empty its box, or type the total after the "
        "discount."
    )
    discount.fill("")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(discount).to_be_focused()
    expect(discount).to_be_visible()

    # They go once the box is left. The button that leaves it stands under them, and is pressed. On
    # a window that holds the whole page it would move, where one scrolled to its end keeps it.
    page.set_viewport_size({"width": 1280, "height": 1600})
    save_of(page).click(delay=80)
    expect(page.get_by_text("Purchase of 11,800 from Malabar Lubes saved.")).to_be_visible()


def test_stock_24_the_boxes_go_once_they_are_left_with_nothing_in_them(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    total.fill("12000")
    expect(boxes).to_be_visible()
    with on_its_way(page, "**do=read**") as wait:
        total.fill("11800")
        wait()
        boxes.get_by_label("Discount").focus()
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    expect(boxes).to_be_visible()

    total.focus()

    expect(boxes).to_have_count(0)


def test_stock_37_what_the_page_says_of_an_older_total_goes_and_a_failed_ask_goes_again(
    page, sign_in, office, shop, products, bought
):
    """A green line would call another bill right, for as long as the answer is on its way."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    total, says = total_of(page), says_of(page)
    total.fill("11800")
    expect(says).to_have_text(MATCHES_AT_18)

    # Also of the same total, once a row holds another amount.
    amount = amount_of(page, "5W-30 Castrol Edge")
    with on_its_way(page, "**do=read**") as wait:
        amount.fill("10900")
        wait()
        expect(says.locator("p")).to_be_hidden()
    expect(says).to_contain_text("This total is 1,062 less.")
    # So does what to check first, or it would stand under a bill that adds up.
    first = under_the_total(page).get_by_text(CHECK_FIRST)
    expect(first).to_be_visible()
    with on_its_way(page, "**do=read**") as wait:
        amount.fill("10000")
        wait()
        expect(first).to_be_hidden()
    expect(says).to_have_text(MATCHES_AT_18)

    with on_its_way(page, "**do=read**") as wait:
        total.fill("12000")
        wait()
        expect(says.locator("p")).to_be_hidden()
    expect(says).to_have_text("The products with GST are 11,800. This total is 200 more.")
    expect(says.locator("p")).to_be_visible()

    # On a weak network, and while the server starts again.
    page.route("**do=read**", lambda route: route.abort(), times=1)
    total.fill("12100")
    expect(says).to_contain_text("This total is 300 more.", timeout=15_000)
    page.route("**do=read**", lambda route: route.fulfill(status=502), times=1)
    total.fill("12200")
    expect(says).to_contain_text("This total is 400 more.", timeout=15_000)

    # So does one for the date, which nothing on the page marks as old.
    page.get_by_label("Bill date").fill(ago(338).isoformat())
    long_ago = page.get_by_text("This date is 11 months back.")
    expect(long_ago).to_be_visible()
    page.route("**do=read**", lambda route: route.abort(), times=1)
    page.get_by_label("Bill date").fill(ago(0).isoformat())
    expect(long_ago).to_have_count(0, timeout=15_000)


def test_stock_37_a_row_typed_before_the_page_is_ready_is_asked_about_then(
    page, sign_in, office, shop, products, bought
):
    """On a slow phone the boxes show some seconds before htmx has come."""
    sign_in(page.context, office)
    held = []
    page.route("**/htmx.min.js", lambda route: held.append(route))
    keys = {"key": shop.pk, "new_key": uuid.uuid7()}
    page.goto(reverse("suppliers:new_purchase", kwargs=keys), wait_until="commit")
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    held.pop().continue_()

    said = row_of(page, "5W-30 Castrol Edge").locator(".line__per")
    expect(said).to_contain_text("1,180 per litre")


def test_stock_37_a_wrong_figure_under_the_total_is_said_once_its_box_is_left(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes = under_the_total(page)
    total_of(page).fill("10620")
    discount = boxes.get_by_label("Discount")
    edge = """box => getComputedStyle(box.closest(".figure-box")).borderTopColor"""

    discount.fill("1,18")
    wrong = page.locator("#discount-says .field__error")
    expect(wrong).to_have_count(1)
    expect(wrong).to_be_hidden()
    charge = boxes.get_by_label("Transport or another charge")
    plain = charge.evaluate(edge)
    charge.focus()
    expect(wrong).to_be_visible()
    assert discount.evaluate(edge) != plain
    # The next answer leaves those words as they are, or a screen reader would read them again.
    said = wrong.element_handle()
    page.get_by_label("Bill date").fill(ago(338).isoformat())
    expect(page.get_by_text("This date is 11 months back.")).to_be_visible()
    assert said.evaluate("words => words.isConnected")

    discount.fill("1,180")
    expect(wrong).to_have_count(0)
    expect(says_of(page)).to_have_text(MATCHES_AT_18)


def test_stock_37_the_boxes_take_no_press_that_was_on_its_way_to_the_button(
    page, sign_in, office, shop, products, bought
):
    """They open just where it stood, and the tick among them would save parts for a car."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    page.evaluate(
        """() => document.addEventListener("htmx:after:swap", () => {
            const parts = [...document.querySelectorAll(".bill-left__two, #left-car .choice")];
            if (parts.length === 2) {
                window.asCame ??= parts.map((part) => getComputedStyle(part).pointerEvents).join();
            }
        })"""
    )

    total_of(page).fill("14160")

    boxes = under_the_total(page)
    expect(boxes).to_be_visible()
    assert page.evaluate("window.asCame") == "none,none"
    # Half a second later they can be pressed.
    boxes.get_by_text("Parts for a car, on the same bill").click()
    expect(boxes.get_by_role("checkbox")).to_be_checked()


def test_stock_24_and_37_a_tick_is_for_its_amount_alone_and_waits_for_it(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes, total = under_the_total(page), total_of(page)
    words = boxes.get_by_text("Parts for a car, on the same bill")
    tick = boxes.get_by_role("checkbox")
    total.fill("14160")
    expect(boxes).to_contain_text("Not owed here. They belong in Spare shops: 2,360.")
    words.click()
    expect(tick).to_be_checked()
    said = f"{MATCHES_AT_18} Parts for a car: 2,360, which belong in Spare shops."
    expect(says_of(page)).to_have_text(said)
    # In sight, and not only there: the answer is about this tick too.
    expect(page.locator(".bill-foot")).not_to_have_class(re.compile("is-old"))

    # The tick for another amount takes the place of the one that has the keyboard.
    with on_its_way(page, "**do=read**") as wait:
        total.fill("14000")
        wait()
        tick.focus()
    expect(boxes).to_contain_text("Not owed here. They belong in Spare shops: 2,200.")
    expect(tick).to_be_focused()
    expect(tick).not_to_be_checked()
    total.fill("14160")
    expect(tick).to_be_checked()

    # A press on it is never lost to an answer that comes meanwhile.
    words.click()
    expect(tick).not_to_be_checked()
    long_ago = page.get_by_text("This date is 11 months back.")
    with on_its_way(page, "**do=read**") as wait:
        page.get_by_label("Bill date").fill(ago(338).isoformat())
        wait()
        words.hover()
        page.mouse.down()
    expect(long_ago).to_be_attached()
    page.mouse.up()
    expect(tick).to_be_checked()
    expect(says_of(page)).to_have_text(said)
    page.get_by_label("Bill date").fill(ago(0).isoformat())
    expect(long_ago).to_have_count(0)

    # Picked with a mouse it leaves the keyboard on the group in Safari's engine, and Enter goes on
    # from the tick all the same, never back to a box above it.
    words.click()
    expect(tick).not_to_be_checked()
    words.click()
    expect(tick).to_be_checked()
    page.keyboard.press("Enter")
    expect(save_of(page)).to_be_focused()

    save_of(page).click()
    expect(page.get_by_text("Purchase of 11,800 from Malabar Lubes saved.")).to_be_visible()
    purchase = Purchase.objects.exclude(pk=bought.pk).get()
    assert (purchase.total, purchase.bill_total) == (D("11800"), D("14160"))


def test_stock_37_the_tick_stays_under_the_finger_while_the_line_over_it_comes_and_goes(
    page, sign_in, office, shop, products, bought
):
    """Safari's engine gives the keyboard to the boxes as the tick is pressed, and never to it."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    boxes = under_the_total(page)
    words = boxes.get_by_text("Parts for a car, on the same bill")
    first = boxes.get_by_text(CHECK_FIRST)

    def an_answer_is_in():
        # All of it, with the scroll that holds the page still, or this test scrolls in between.
        expect(page.locator(".bill-foot")).not_to_have_class(re.compile("is-old"))

    total_of(page).fill("14160")
    expect(first).to_be_visible()
    an_answer_is_in()
    # In their first half second the boxes take no press, and each new try would scroll the page.
    expect(boxes.locator(".choice")).to_have_css("pointer-events", "auto")
    words.scroll_into_view_if_needed()
    place = "words => Math.round(words.getBoundingClientRect().top)"
    stood = words.evaluate(place)

    for is_set in (True, False, True):
        words.click()
        expect(first).to_have_count(0 if is_set else 1)
        an_answer_is_in()
        expect(boxes.get_by_role("checkbox")).to_be_checked(checked=is_set)
        assert abs(words.evaluate(place) - stood) <= 1, is_set


def test_stock_28_a_purchase_is_changed_with_its_reason_and_what_its_bill_prints_put_right(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    # For all time: nine days ago can be last year, and the page opens on this year.
    page.goto(reverse("suppliers:stock_shop", kwargs={"key": shop.pk}) + "?period=all_time")
    page.locator(".purchase__row").click()
    page.get_by_role("link", name="Change", exact=True).click()
    expect(page.get_by_role("heading", name="Change the purchase", level=1)).to_be_visible()
    ready(page)
    why = page.get_by_label("Why does it change?")
    expect(why).to_be_hidden()
    # What a bill may have under its lines stands open here, also when it had none of it.
    expect(under_the_total(page)).to_be_visible()

    # The bill's number asks nothing; a quantity asks why, as it is typed.
    page.get_by_label("Bill number").fill("KL/4490")
    quantity_of(page, "5W-30 Castrol Edge").fill("9")
    expect(why).to_be_visible()
    why.fill("One can came broken")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Purchase of 17,464 from Malabar Lubes updated.")).to_be_visible()
    assert saved_lines(bought)[0].quantity == 9
    assert Change.objects.get().reason == "One can came broken"

    # What else the bill prints stands open with what was kept, and is put right in its own box.
    line = a_line(products["5W-30 Castrol Edge"], "10", "10000")
    more = a_bill(line, total="10915", charge="250", discount="1000", number="KL/4512")
    kept = save(Membership.objects.get(user=office), shop, more)
    assert kept.gst == D("1665")
    change_of(page, kept)
    boxes = under_the_total(page)
    expect(boxes.get_by_label("Transport or another charge")).to_have_value("250")
    expect(boxes.get_by_label("Discount")).to_have_value("1000")
    expect(boxes.get_by_label("GST on these products")).to_have_value("1665")
    boxes.get_by_label("Discount").fill("1180")
    # That much comes off after the GST, as a credit note does.
    expect(boxes.get_by_label("GST on these products")).to_have_value("1845")
    expect(why).to_be_visible()
    why.fill("It is a credit note")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Purchase of 10,915 from Malabar Lubes updated.")).to_be_visible()
    kept.refresh_from_db()
    assert (kept.other_charge, kept.discount, kept.gst) == (D("250"), D("1180"), D("1845"))


def test_stock_22_a_found_product_whose_ask_failed_says_so_and_loses_nothing(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    page.get_by_label("Bill number").fill("KL/4521")
    page.get_by_label("Another product").press_sequentially("bmw")
    found = page.locator("#products-found").get_by_role("button", name="BMW blue")
    notice = page.locator("#not-sent")

    page.route("**do=add**", lambda route: route.abort(), times=1)
    found.click()
    expect(notice).to_contain_text("No internet, or it is too slow.")
    page.route("**do=add**", lambda route: route.fulfill(status=403), times=1)
    found.click()
    expect(notice).to_contain_text("Something went wrong on our side. Nothing you typed was lost.")
    assert page.get_by_label("Bill number").input_value() == "KL/4521"

    found.click()
    expect(quantity_of(page, "BMW blue")).to_be_focused()
    expect(notice).to_be_hidden()

    # It says so too when the next name was typed meanwhile, and the button is gone.
    search, held = page.get_by_label("Another product"), []
    page.route("**do=add**", lambda route: held.append(route), times=1)
    search.press_sequentially("bmw")
    found.click()
    search.fill("castrol")
    expect(page.locator("#products-found")).to_contain_text("5W-30 Castrol Edge")
    expect(found).to_have_count(0)
    held.pop().abort()
    expect(notice).to_contain_text("No internet, or it is too slow.")


def test_stock_22_a_save_that_stops_a_found_products_ask_says_nothing_wrong(
    page, sign_in, office, shop, products, bought
):
    """Safari's engine stops it as the page is sent, and htmx calls that a failure."""
    sign_in(page.context, office)
    ten_litres(page, shop)
    total_of(page).fill("11800")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)
    # Its answer never comes, and whether the notice was ever shown outlives the page.
    page.route("**do=add**", lambda route: None)
    page.evaluate(
        """() => {
            const notice = document.getElementById("not-sent");
            const look = () => notice.hidden || sessionStorage.setItem("shown", "yes");
            new MutationObserver(look).observe(notice, { attributes: true });
        }"""
    )
    page.get_by_label("Another product").press_sequentially("bmw")
    page.locator("#products-found").get_by_role("button", name="BMW blue").click()

    save_of(page).click()

    expect(page.get_by_text("Purchase of 11,800 from Malabar Lubes saved.")).to_be_visible()
    assert page.evaluate("sessionStorage.getItem('shown')") is None


def test_stock_28_a_purchase_is_deleted_from_its_own_page(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    change_of(page, bought)
    opened_at = page.url

    page.get_by_role("link", name="Delete this purchase").click()
    card = page.get_by_role("dialog", name="Delete this purchase?")
    expect(card).to_be_visible()
    assert page.url == opened_at
    expect(card.get_by_text("Nothing will then be to pay to Malabar Lubes.")).to_be_visible()
    expect(card.locator(".goods__one")).to_have_count(2)
    card.get_by_label("Why is it deleted?").fill("Typed at the wrong shop")
    card.get_by_role("button", name="Delete", exact=True).click()

    expect(page.get_by_text("Deleted, and kept in the change history")).to_be_visible()
    expect(page.get_by_text("Nothing bought yet")).to_be_visible()
    assert not Purchase.objects.exists()


def test_stock_55_a_page_that_came_back_with_what_was_typed_asks_before_it_goes(
    page, sign_in, office, shop, products, bought, browser_asked
):
    sign_in(page.context, office)
    asks = page.get_by_role("dialog", name="Not saved yet")

    # As it opened there is nothing to lose.
    new_purchase(page, shop)
    page.locator(".back").click()
    expect(page.get_by_role("heading", name="Malabar Lubes", level=1)).to_be_visible()

    new_purchase(page, shop, dated=ago(0))
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    total_of(page).fill("13000")
    save_of(page).click()
    expect(page.get_by_text("Not saved yet. One thing above needs you.")).to_be_visible()
    ready(page)
    page.locator(".back").click()
    asks.get_by_role("button", name="Stay here").click()
    expect(amount_of(page, "5W-30 Castrol Edge")).to_have_value("10000")

    # Asked once: the browser asks nothing more.
    page.locator(".back").click()
    asks.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", name="Malabar Lubes", level=1)).to_be_visible()
    assert browser_asked == []


def test_stock_22_a_new_product_with_no_internet_says_not_saved_on_its_card(
    page, sign_in, office, shop, products
):
    """htmx sends this card, and says nothing by itself when its send fails."""
    sign_in(page.context, office)
    new_purchase(page, shop)
    page.get_by_label("Find a product").press_sequentially("Shell Rimula")
    page.locator("#products-found").get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    card.get_by_label("Category").fill("Truck oil")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")

    page.context.set_offline(True)
    card.get_by_role("button", name="Add product").click()
    expect(card.locator("#not-sent")).to_contain_text("Nothing you typed was lost.")
    expect(card.get_by_label("Category")).to_have_value("Truck oil")

    page.context.set_offline(False)
    card.get_by_role("button", name="Add product").click()
    expect(card).to_have_count(0)
    assert Product.objects.get(name="Shell Rimula").category.name == "Truck oil"


def test_stock_22_with_no_script_a_bill_is_typed_found_and_answered_all_the_same(
    browser, browser_context_args, sign_in, office, shop, products
):
    """The shop brought one of the products once, more than 12 months ago, so none is listed. It was
    counted yesterday, after the day of this bill."""
    member = Membership.objects.get(user=office)
    oil = products["5W-30 Castrol Edge"]
    save(member, shop, a_bill(a_line(oil, "10", "9000"), total="9000", bill_date=ago(400)))
    counted(oil, "12", days_ago=1)
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, office)
        page = context.new_page()
        new_purchase(page, shop, scripts=False, dated=ago(3))
        # No head stands bare over an empty list.
        expect(page.locator(".lines__table")).to_be_hidden()

        page.get_by_label("Find a product").fill("castrol")
        page.get_by_role("button", name="Find").click()
        page.locator("#products-found").get_by_role("button", name="5W-30 Castrol Edge").click()
        expect(quantity_of(page, "5W-30 Castrol Edge")).to_be_focused()
        quantity_of(page, "5W-30 Castrol Edge").fill("10")
        page.get_by_role("button", name="Find").click()
        # Only the script can fill an amount in, so nothing is offered that a press would not do.
        expect(row_of(page, "5W-30 Castrol Edge")).to_contain_text("last bill was 900")
        expect(page.get_by_role("button", name="Fill")).to_be_hidden()
        amount_of(page, "5W-30 Castrol Edge").fill("10000")
        total_of(page).fill("10700")
        # The page asks everything at its own place, and comes back to the first of it.
        asks = page.get_by_role("group", name="Did these 10 come before that?")
        expect(asks).to_be_visible()
        expect(under_the_total(page)).to_have_count(0)
        save_of(page).click()
        expect(page.get_by_text("Not saved yet. 2 things above need you.")).to_be_visible()
        expect(asks).to_be_focused()
        asks.get_by_label("Yes, before it").check()
        said = "The products are 10,000. This total is 700 more."
        expect(says_of(page)).to_have_text(said)
        under_the_total(page).get_by_label("Transport or another charge").fill("700")
        save_of(page).click()

        expect(page.get_by_text("Purchase of 10,700 from Malabar Lubes saved.")).to_be_visible()
        expect(page.get_by_text("stays at 12 litres, as it was counted.")).to_be_visible()
        assert Purchase.objects.get(total=D("10700")).other_charge == D("700")
    finally:
        context.close()


def test_stock_29_a_double_tap_saves_one_purchase(
    page, sign_in, office, shop, products, bought, send_twice
):
    sign_in(page.context, office)
    new_purchase(page, shop, dated=ago(0))
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    total_of(page).fill("11800")
    expect(says_of(page)).to_have_text(MATCHES_AT_18)

    send_twice(page, page.get_by_role("button", name="Save purchase"), "**/new-purchase/**")

    expect(page.get_by_text("Purchase of 11,800 from Malabar Lubes saved.")).to_be_visible()
    assert Purchase.objects.count() == 2


def test_stock_22_the_same_word_finds_again_and_a_double_tap_adds_one_row(
    page, sign_in, office, shop, products
):
    """One oil in two can sizes is looked for twice. On a slow network a product is tapped twice."""
    sign_in(page.context, office)
    new_purchase(page, shop)
    search = page.get_by_label("Find a product")
    found = page.locator("#products-found").get_by_role("button", name="5W-30 Castrol Edge")

    for rows in (1, 2):
        search.press_sequentially("castrol")
        expect(found).to_be_visible()
        with on_its_way(page, "**do=add**") as wait:
            found.click()
            wait()
            found.click()
        # The first answer took the list away. A second ask would go right after it.
        expect(found).to_have_count(0)
        page.wait_for_timeout(300)
        expect(page.locator(".line")).to_have_count(rows)
        page.keyboard.type("4")


def test_stock_28_a_new_date_alone_asks_why_as_it_is_typed(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    change_of(page, bought)
    why = page.get_by_label("Why does it change?")
    expect(why).to_be_hidden()

    page.get_by_label("Bill date").fill(ago(12).isoformat())

    expect(why).to_be_visible()
