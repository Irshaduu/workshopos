"""A purchase of stock in a real browser (docs/rules/stock.md): a bill typed from box to box with
the server's figures under it, the last bill's amount filled in with a press, a row half typed, a
product found and one that is new, the rows swiped sideways on a phone, the one card that asks
before it is saved, a change with its reason and its figures put right, a delete, leaving a bill
half typed, and the whole of it with no script. The rules themselves are tested at their services;
the pages' wiring, in apps/suppliers/tests/test_purchase_pages.py and test_purchase_change_pages.py;
how a row is swiped, in tests/js/long-row.test.js."""

import re
import uuid
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.accounts.models import Membership
from apps.audit.models import Change
from apps.inventory.models import Product
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.suppliers.models import Purchase
from apps.suppliers.tests.factories import ShopFactory
from apps.suppliers.tests.purchases import a_bill, a_line, save, saved_lines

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
        came_on=timezone.localdate() - timedelta(days=9),
    )
    return save(member, shop, bill)


def ready(page):
    """Waits until the page's own script and htmx are there, as they are long before a person types.
    htmx sets a page up in the moment after it has loaded."""
    page.wait_for_load_state()
    page.locator("[data-htmx-powered]").first.wait_for(state="attached")


def new_purchase(page, shop, scripts=True):
    """New purchase, opened from the shop's own page."""
    page.goto(reverse("suppliers:stock_shop", kwargs={"key": shop.pk}))
    page.get_by_role("link", name="New purchase").first.click()
    expect(page.get_by_role("heading", name="New purchase", level=1)).to_be_visible()
    if scripts:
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

    # The bill's date gives the day the goods came, which opened on today (STOCK-27).
    yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
    page.get_by_label("Bill date (optional)").fill(yesterday)
    expect(page.get_by_label("Came on")).to_have_value(yesterday)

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
    page.get_by_label("Total on the bill").fill("29,500.00")
    expect(page.locator("#bill-says")).to_have_text(re.compile(r"GST 18%: 4,500\."))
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
    expect(opened).to_contain_text("20 litres, 1,250 per unit")
    assert (purchase.total, purchase.gst) == (D("29500"), D("4500"))
    assert purchase.came_on.isoformat() == yesterday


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
    expect(page.get_by_label("Total on the bill")).to_have_value("")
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
    new_purchase(page, shop)
    name = "0W-40 Mobil 1"
    needs = page.get_by_text("Type its amount. 0 is free goods.")
    edge = "box => getComputedStyle(box.closest('.figure-box')).borderTopColor"
    plain = amount_of(page, "5W-30 Castrol Edge").evaluate(edge)

    # Nobody is told off while typing in the row.
    quantity_of(page, name).fill("4")
    expect(needs).to_have_count(1)
    expect(needs).to_be_hidden()

    total = page.get_by_label("Total on the bill")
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
    new_purchase(page, shop)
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
    page.get_by_label("Total on the bill").fill("5664")
    page.get_by_role("button", name="Save purchase").click()
    empty = quantity_of(page, other)
    expect(empty).to_be_focused()
    ready(page)
    expect(empty).to_have_attribute("aria-invalid", "true")
    red = empty.evaluate(edge)
    amount_of(page, other).fill("")
    page.get_by_label("Total on the bill").focus()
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
    new_purchase(phone, shop)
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
    phone.get_by_label("Total on the bill").fill("400")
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
    page.get_by_label("Bill number (optional)").fill("KL/4521")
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
    assert card.evaluate("dialog => dialog.matches(':modal')")
    expect(card.get_by_label("Name")).to_have_value("Shell Rimula")
    card.get_by_label("Category").fill("   ")
    # The card came just now, and its boxes follow the unit all the same (STOCK-1).
    card.get_by_label("Unit", exact=True).select_option("litre")
    expect(card.locator(".figure-box__unit")).to_have_text(["litre", "per litre"])
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    expect(card.get_by_text("Type a category.")).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    card.get_by_label("Category").fill("Truck oil")
    card.get_by_role("button", name="Add product").click()

    # The card goes, its row is there with the keyboard in it, and all that was typed stays.
    expect(card).to_have_count(0)
    expect(quantity_of(page, "Shell Rimula")).to_be_focused()
    page.keyboard.type("2")
    expect(page.get_by_label("Bill number (optional)")).to_have_value("KL/4521")
    expect(quantity_of(page, "BMW blue")).to_have_value("5")
    assert Product.objects.get(name="Shell Rimula").category.name == "Truck oil"

    # A card's own send is no leaving: the page still asks before it goes.
    page.locator(".back").click()
    asks = page.get_by_role("dialog", name="Not saved yet")
    expect(asks).to_be_visible()
    asks.get_by_role("button", name="Stay here").click()
    expect(quantity_of(page, "Shell Rimula")).to_have_value("2")


def test_stock_24_and_37_one_card_asks_and_its_answer_saves(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    # The widest card in both engines: Safari once kept a question's words on one line there.
    page.set_viewport_size({"width": 1280, "height": 720})
    new_purchase(page, shop)
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    page.get_by_label("Total on the bill").fill("13000")
    expect(page.locator("#bill-says")).to_contain_text("1,200 more.")
    page.get_by_role("button", name="Save purchase").click()

    card = page.get_by_role("dialog", name="Before it is saved")
    expect(card).to_be_visible()
    ready(page)
    assert card.evaluate("dialog => dialog.matches(':modal')")
    assert card.evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
    words = card.locator("#left-words")
    said = "The products and their GST come to 11,800. The bill says 13,000: 1,200 more. Why?"
    expect(words).to_have_text(said)

    # Its words follow the GST as it is typed, and an answer is kept while they do.
    card.get_by_label("GST on these products").fill("2800")
    expect(words).to_contain_text("The bill says 13,000: 200 more. Why?")
    card.get_by_label("Another charge, like transport").check()

    # Closed, nothing is saved and the page has everything. Its own button asks again.
    card.get_by_role("button", name="Close").click()
    expect(card).to_be_hidden()
    expect(amount_of(page, "5W-30 Castrol Edge")).to_have_value("10000")
    assert Purchase.objects.count() == 1
    page.get_by_role("button", name="Save purchase").click()
    expect(card).to_be_visible()
    ready(page)
    expect(words).to_contain_text("The bill says 13,000: 1,200 more. Why?")
    card.get_by_label("GST on these products").fill("2800")
    expect(words).to_contain_text("The bill says 13,000: 200 more. Why?")
    card.get_by_label("Another charge, like transport").check()
    card.get_by_role("button", name="Save purchase").click()

    expect(page.get_by_text("Purchase of 13,000 from Malabar Lubes saved.")).to_be_visible()
    purchase = Purchase.objects.exclude(pk=bought.pk).get()
    assert (purchase.gst, purchase.other_charge) == (D("2800"), D("200"))


def test_stock_28_a_purchase_is_changed_with_its_reason_and_its_figures_put_right(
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

    # The bill's number asks nothing; a quantity asks why, as it is typed.
    page.get_by_label("Bill number (optional)").fill("KL/4490")
    quantity_of(page, "5W-30 Castrol Edge").fill("9")
    expect(why).to_be_visible()
    why.fill("One can came broken")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Purchase of 17,464 from Malabar Lubes updated.")).to_be_visible()
    assert saved_lines(bought)[0].quantity == 9
    assert Change.objects.get().reason == "One can came broken"

    # Put it right opens the question again on what was kept, and asks why on the same card.
    page.get_by_role("link", name="Change", exact=True).click()
    page.get_by_role("button", name="Put it right").click()
    card = page.get_by_role("dialog", name="Before it is saved")
    expect(card).to_be_visible()
    ready(page)
    expect(card.get_by_text("Nothing is left to explain.")).to_be_visible()
    card.get_by_label("GST on these products").fill("")
    expect(card.locator("#left-words")).to_contain_text("2,664 more. Why?")
    card.get_by_label("Another charge, like transport").check()
    card.get_by_label("Why does it change?").fill("It was transport, not GST")
    card.get_by_role("button", name="Save", exact=True).click()

    expect(page.get_by_text("Purchase of 17,464 from Malabar Lubes updated.")).to_be_visible()
    bought.refresh_from_db()
    assert (bought.gst, bought.other_charge) == (0, D("2664"))


def test_stock_28_a_purchase_is_deleted_from_its_own_page(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    keys = {"key": bought.pk, "change_key": uuid.uuid7()}
    page.goto(reverse("suppliers:change_purchase", kwargs=keys) + f"?back={shop.pk}")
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

    new_purchase(page, shop)
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    page.get_by_label("Total on the bill").fill("13000")
    page.get_by_role("button", name="Save purchase").click()
    card = page.get_by_role("dialog", name="Before it is saved")
    card.get_by_role("button", name="Close").click()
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
    """The shop brought one of the products once, more than 12 months ago, so none is listed."""
    member = Membership.objects.get(user=office)
    old = timezone.localdate() - timedelta(days=400)
    line = a_line(products["5W-30 Castrol Edge"], "10", "9000")
    save(member, shop, a_bill(line, total="9000", came_on=old))
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, office)
        page = context.new_page()
        new_purchase(page, shop, scripts=False)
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
        page.get_by_label("Total on the bill").fill("10500")
        page.get_by_role("button", name="Save purchase").click()

        card = page.get_by_role("dialog", name="Before it is saved")
        expect(card.get_by_text("500 more. Why?")).to_be_visible()
        card.get_by_label("Another charge, like transport").check()
        card.get_by_role("button", name="Save purchase").click()

        expect(page.get_by_text("Purchase of 10,500 from Malabar Lubes saved.")).to_be_visible()
        assert Purchase.objects.get(total=D("10500")).other_charge == D("500")
    finally:
        context.close()


def test_stock_29_a_double_tap_saves_one_purchase(
    page, sign_in, office, shop, products, bought, send_twice
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    page.get_by_label("Total on the bill").fill("11800")
    expect(page.locator("#bill-says")).to_contain_text("GST 18%: 1,800.")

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


def test_stock_28_a_new_day_alone_asks_why_as_it_is_typed(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    keys = {"key": bought.pk, "change_key": uuid.uuid7()}
    page.goto(reverse("suppliers:change_purchase", kwargs=keys) + f"?back={shop.pk}")
    ready(page)
    why = page.get_by_label("Why does it change?")
    expect(why).to_be_hidden()

    earlier = (timezone.localdate() - timedelta(days=12)).isoformat()
    page.get_by_label("Came on").fill(earlier)

    expect(why).to_be_visible()


def test_stock_24_an_answer_picked_while_its_words_are_on_their_way_stays_picked(
    page, sign_in, office, shop, products, bought
):
    sign_in(page.context, office)
    new_purchase(page, shop)
    quantity_of(page, "5W-30 Castrol Edge").fill("10")
    amount_of(page, "5W-30 Castrol Edge").fill("10000")
    page.get_by_label("Total on the bill").fill("13000")
    page.get_by_role("button", name="Save purchase").click()
    card = page.get_by_role("dialog", name="Before it is saved")
    expect(card).to_be_visible()
    ready(page)

    with on_its_way(page, "**do=left**") as wait:
        card.get_by_label("GST on these products").fill("2800")
        wait()
        card.get_by_label("Another charge, like transport").check()

    expect(card.locator("#left-words")).to_contain_text("The bill says 13,000: 200 more. Why?")
    expect(card.get_by_label("Another charge, like transport")).to_be_checked()
