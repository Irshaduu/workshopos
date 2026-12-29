"""A purchase of stock in a real browser (docs/rules/stock.md): a bill typed from box to box with
the server's figures under it, a product found and one that is new, the one card that asks before it
is saved, a change with its reason and its figures put right, a delete, leaving a bill half typed,
and the whole of it with no script. The rules themselves are tested at their services; the pages'
wiring, in apps/suppliers/tests/test_purchase_pages.py and test_purchase_change_pages.py."""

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
    return row_of(page, name).get_by_label(f"Quantity of {name}")


def amount_of(page, name):
    return row_of(page, name).get_by_label(f"Amount on the bill {name}")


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

    # On a phone the amount comes only once its quantity is typed, and Enter finds it there.
    if page.viewport_size["width"] < 768:
        expect(amount).to_be_hidden()
    quantity.click()
    page.keyboard.type("20")
    expect(amount).to_be_visible()
    page.keyboard.press("Enter")
    expect(amount).to_be_focused()
    page.keyboard.type("25000")
    page.keyboard.press("Enter")
    expect(quantity_of(page, "5W-30 Castrol Edge")).to_be_focused()

    # The server works out the price of one, the sum, and the GST from the total alone.
    expect(row_of(page, "0W-40 Mobil 1")).to_contain_text("1,250")
    expect(page.locator("#bill-sum")).to_contain_text("₹ 25,000")
    page.get_by_label("Total on the bill").fill("29500")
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
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, office)
        page = context.new_page()
        new_purchase(page, shop, scripts=False)

        page.get_by_label("Find a product").fill("castrol")
        page.get_by_role("button", name="Find").click()
        page.locator("#products-found").get_by_role("button", name="5W-30 Castrol Edge").click()
        quantity_of(page, "5W-30 Castrol Edge").fill("10")
        amount_of(page, "5W-30 Castrol Edge").fill("10000")
        page.get_by_label("Total on the bill").fill("10500")
        page.get_by_role("button", name="Save purchase").click()

        card = page.get_by_role("dialog", name="Before it is saved")
        expect(card.get_by_text("500 more. Why?")).to_be_visible()
        card.get_by_label("Another charge, like transport").check()
        card.get_by_role("button", name="Save purchase").click()

        expect(page.get_by_text("Purchase of 10,500 from Malabar Lubes saved.")).to_be_visible()
        assert Purchase.objects.get().other_charge == D("500")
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
