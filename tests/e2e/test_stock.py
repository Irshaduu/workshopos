"""The Stock list, a product's page and the count in a real browser (docs/rules/stock.md): the cards
over the page, a new product's boxes that follow its unit, Enter on a card that asks, the new
product's row, the search as it is typed, the way to the turned-off products, the card of a product
whose cost went up, its price changed at its own box, and the line that says what a count would
change. The rules themselves are tested at their services; the pages' wiring, in
apps/inventory/tests/ (test_pages.py, test_price_pages.py and test_count_pages.py)."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.inventory.models import MovementKind, Product, StockMovement, Unit
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory

STOCK = re.compile(r"/stock/$")


@pytest.fixture
def shelf(workshop):
    """Eight categories, each with two products, 10 of each: enough to scroll on any screen."""
    made = {}
    for number in range(1, 9):
        category = CategoryFactory(workshop=workshop, name=f"Category {number}")
        for brand in ("Bosch", "Mann"):
            name = f"{brand} {number}"
            made[name] = ProductFactory(workshop=workshop, category=category, name=name)
            StockMovementFactory(workshop=workshop, product=made[name], quantity=10)
    return made


def counted(workshop):
    """What was counted, by the product's name."""
    counts = StockMovement.objects.filter(workshop=workshop, kind=MovementKind.COUNTED)
    return {count.product.name: (count.quantity, count.reason) for count in counts}


def test_stock_3_and_6_a_product_is_added_on_a_card_and_its_row_is_lit(
    page, sign_in, office, workshop, shelf
):
    sign_in(page.context, office)
    page.goto(reverse("inventory:stock_list"))
    card = page.get_by_role("dialog", name="New product")

    # The card opens over the list, ready for the category, and the menu closes.
    page.get_by_label("More for the stock").click()
    page.get_by_role("link", name="New product").click()
    expect(card).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    expect(card.get_by_label("Category")).to_be_focused()
    expect(page.get_by_role("link", name="New product")).to_be_hidden()

    # A name that only looks like another product's comes back with its question, over the page
    # (STOCK-3).
    card.get_by_label("Category").fill("category 8")
    card.get_by_label("Name").fill("BOSCH-1")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    asks = card.get_by_text("Bosch 1 is already there, in Category 1.")
    assert card.evaluate("dialog => dialog.matches(':modal')")
    # It stands at the end of a tall card, and still it is in view at once, with both its answers.
    expect(asks).to_be_in_viewport(ratio=1)
    expect(card.get_by_role("button", name="No, it is another product")).to_be_in_viewport(ratio=1)

    # Enter in a box asks again, and never answers.
    card.get_by_label("Usually kept").fill("30")
    with page.expect_navigation():
        card.get_by_label("Usually kept").press("Enter")
    expect(asks).to_be_visible()
    expect(card.get_by_label("Usually kept")).to_have_value("30")
    assert not Product.objects.filter(name="BOSCH-1").exists()
    card.get_by_role("button", name="No, it is another product").click()
    expect(page.get_by_text("BOSCH-1 added.")).to_be_visible()

    # Back on the list, at its row, with its category's name in view over it.
    added = Product.objects.get(name="BOSCH-1", category__name="Category 8")
    row = page.locator(f"#product-{added.pk}")
    expect(row).to_be_in_viewport()
    assert row.evaluate("row => row.matches(':target')")
    expect(page.get_by_role("heading", name="Category 8")).to_be_in_viewport()


def test_stock_3_the_question_is_in_view_when_the_card_script_comes_late(
    page, sign_in, office, workshop, shelf
):
    """On a slow network the browser gives the question the keyboard before dialog.js opens its card
    over the page: the card still opens with the question and both its answers in view."""
    sign_in(page.context, office)
    page.goto(reverse("inventory:stock_list"))
    page.get_by_label("More for the stock").click()
    page.get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    card.get_by_label("Category").fill("category 8")
    card.get_by_label("Name").fill("BOSCH-1")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")

    held = []
    page.route("**/js/dialog.js", lambda route: held.append(route))
    card.get_by_role("button", name="Add product").click(no_wait_after=True)
    page.wait_for_function("() => document.activeElement.matches('.notice')")
    assert not card.evaluate("dialog => dialog.matches(':modal')")
    held.pop().continue_()

    asks = card.get_by_text("Bosch 1 is already there, in Category 1.")
    page.wait_for_function("() => document.querySelector('.form-dialog:modal')")
    expect(asks).to_be_in_viewport(ratio=1)
    expect(card.get_by_role("button", name="No, it is another product")).to_be_in_viewport(ratio=1)


def test_stock_1_and_50_the_boxes_follow_the_unit_as_it_is_chosen(
    page, sign_in, office, workshop, shelf
):
    sign_in(page.context, office)
    page.goto(reverse("inventory:stock_list"))
    page.get_by_label("More for the stock").click()
    page.get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    unit, chips = card.get_by_label("Unit", exact=True), card.locator(".figure-box__unit")
    help_text = card.locator("#product-selling_price_helptext")

    # Nothing says a unit until one is chosen, and the list opens on Choose.
    expect(unit).to_have_value("")
    for chip in chips.all():
        expect(chip).to_be_hidden()
    expect(help_text).to_contain_text("What a customer usually pays for one.")

    for value, one, per_unit, says in (
        ("litre", "litre", "per litre", "for 1 litre, not for the whole can."),
        ("kilogram", "kg", "per kg", "for 1 kg."),
        ("piece", "piece", "per piece", "for 1 piece, often the MRP."),
    ):
        unit.select_option(value)
        expect(chips).to_have_text([one, per_unit])
        expect(help_text).to_contain_text(f"What a customer usually pays {says} Leave it empty")
        for chip in chips.all():
            expect(chip).to_be_visible()

    # Choose again takes them away.
    unit.select_option("")
    for chip in chips.all():
        expect(chip).to_be_hidden()

    # A card brought back by Back says the unit its list came back with.
    unit.select_option("metre")
    page.goto(reverse("inventory:count_history"))
    page.go_back()
    opened = page.locator("#new-product")
    chosen = opened.locator("select").evaluate("list => list.selectedOptions[0].text")
    said = opened.locator(".figure-box__unit").first.evaluate("chip => chip.textContent")
    assert said == ("" if chosen == "Choose" else chosen)


def test_stock_53_the_search_finds_as_it_is_typed_with_no_page_load(
    page, sign_in, floor, workshop, shelf
):
    sign_in(page.context, floor)
    page.goto(reverse("inventory:stock_list"))
    rows = page.locator(".stock-row")
    expect(rows).to_have_count(16)
    page.evaluate("window.kept = true")

    box = page.get_by_role("searchbox", name="Search the stock")
    box.press_sequentially("mann-7")

    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("Mann 7")
    expect(page.locator("#stock-found")).to_have_text("1 product found")
    expect(page).to_have_url(re.compile(r"/stock/\?search=mann-7$"))
    assert page.evaluate("window.kept === true")
    expect(box).to_be_focused()

    box.fill("")
    expect(rows).to_have_count(16)
    expect(page).to_have_url(STOCK)

    # A tap anywhere on a row opens its product.
    rows.filter(has_text="Bosch 2").click(position={"x": 5, "y": 5})
    expect(page.get_by_role("heading", name="Bosch 2", level=1)).to_be_visible()


def test_stock_5_a_product_turned_off_is_found_again_under_turned_off_products(
    page, sign_in, office, workshop, shelf
):
    empty = ProductFactory(workshop=workshop, name="Old wiper", category=shelf["Mann 8"].category)
    sign_in(page.context, office)
    page.goto(reverse("inventory:product", kwargs={"key": empty.pk}))
    page.get_by_label("More for Old wiper").click()
    page.get_by_role("button", name="Turn off").click()
    expect(page.get_by_text("Old wiper turned off.")).to_be_visible()

    # On the list it waits in the closed part. The menu's row opens that part, and its own menu
    # closes, because no new page comes.
    page.locator(".back").click()
    expect(page).to_have_url(STOCK)
    off = page.locator(".turned-off .stock-row", has_text="Old wiper")
    expect(off).to_be_hidden()
    page.get_by_label("More for the stock").click()
    row = page.get_by_role("link", name="Turned-off products")
    row.click()
    expect(off).to_be_visible()
    expect(off).to_be_in_viewport()
    expect(row).to_be_hidden()


def test_stock_52_one_whose_cost_went_up_is_opened_and_its_price_changed_at_its_box(
    page, sign_in, office, workshop, shelf
):
    oil = shelf["Bosch 1"]
    Product.objects.filter(pk=oil.pk).update(
        selling_price=1500,
        selling_price_typed_by=office,
        selling_price_typed_at=timezone.now() - timedelta(days=9),
    )
    for days, cost in ((30, 10000), (5, 12000), (2, 12100)):
        StockMovementFactory(
            workshop=workshop,
            product=oil,
            quantity=10,
            cost=cost,
            happened_at=timezone.now() - timedelta(days=days),
        )
    # Its 10 of the shelf came at a price of their own, long before.
    StockMovement.objects.filter(product=oil, cost=1000).update(
        happened_at=timezone.now() - timedelta(days=90)
    )
    sign_in(page.context, office)
    page.goto(f"{reverse('inventory:stock_list')}?show=cost-went-up")
    card = page.locator(".cost-card")
    said = "You paid 1,000 per litre. Now 1,210, 21% more. You still sell it at 1,500 per litre."
    expect(card.locator(".cost-card__money")).to_have_text(said)
    # A tap on its last line opens it too, not only one on its name.
    last_line = card.locator(".cost-card__still").bounding_box()
    page.mouse.click(last_line["x"] + 5, last_line["y"] + last_line["height"] / 2)
    paid = "You paid 1,200 and 1,210 per litre on the last 2 purchases."
    expect(page.get_by_text(paid)).to_be_visible()

    # Its card opens over the page with the keyboard in the price's box, not at its first one.
    page.get_by_role("link", name="Change the price").click()
    card = page.get_by_role("dialog", name="Edit product")
    assert card.evaluate("dialog => dialog.matches(':modal')")
    box = card.get_by_label("Selling price")
    expect(box).to_be_focused()
    box.fill("1800")
    card.get_by_role("button", name="Save").click()

    expect(page.get_by_text("Bosch 1 updated.")).to_be_visible()
    expect(page.locator(".cost-went-up")).to_have_count(0)
    expect(page.locator(".tiles")).to_contain_text("1,800")


def test_stock_9_one_product_is_counted_on_its_card(page, sign_in, office, workshop, shelf):
    oil = shelf["Bosch 1"]
    sign_in(page.context, office)
    page.goto(reverse("inventory:product", kwargs={"key": oil.pk}))
    page.get_by_label("More for Bosch 1").click()
    page.get_by_role("link", name="Count", exact=True).click()
    card = page.get_by_role("dialog", name="Count Bosch 1")
    box, why = card.get_by_label("How many are really there?"), card.get_by_label("Why is the")

    expect(box).to_be_focused()
    expect(why).to_be_hidden()

    # The server says what the number would change as it is typed, and only then asks why.
    box.press_sequentially("8.5")
    expect(card.get_by_text("1.5 litres less than the system says, worth 150.")).to_be_visible()
    expect(why).to_be_visible()
    # Now at its tallest, and on a phone too it ends inside the screen, so its button is whole.
    assert card.evaluate("dialog => dialog.getBoundingClientRect().bottom <= window.innerHeight")
    box.fill("10")
    expect(card.get_by_text("As the system says.")).to_be_visible()
    expect(why).to_be_hidden()

    box.fill("8.5")
    expect(why).to_be_visible()
    why.fill("Spilled while filling")
    card.get_by_role("button", name="Save count").click()
    expect(page.get_by_text("Bosch 1 counted: 8.5 litres.")).to_be_visible()
    expect(page.locator(".tile--main")).to_contain_text("8.5")
    assert counted(workshop) == {"Bosch 1": (8.5, "Spilled while filling")}


def test_stock_9_with_no_script_a_product_is_counted_all_the_same(
    browser, browser_context_args, sign_in, office, workshop
):
    filters = ProductFactory(
        workshop=workshop, name="Mann HU 816 x", unit=Unit.PIECE, usually_kept=10
    )
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, office)
        page = context.new_page()
        page.goto(reverse("inventory:product", kwargs={"key": filters.pk}))
        page.get_by_label("More for Mann HU 816 x").click()
        page.get_by_role("link", name="Count", exact=True).click()

        # The first send says what would change, and only then asks why.
        page.get_by_label("How many are really there?").fill("6")
        expect(page.get_by_label("Why is the count different?")).to_be_hidden()
        page.get_by_role("button", name="Save count").click()
        expect(page.get_by_text("6 pieces more than the system says.")).to_be_visible()
        page.get_by_label("Why is the count different?").fill("The first count")
        page.get_by_role("button", name="Save count").click()

        expect(page.get_by_text("Mann HU 816 x counted: 6 pieces.")).to_be_visible()
        assert counted(workshop) == {filters.name: (6, "The first count")}
    finally:
        context.close()
