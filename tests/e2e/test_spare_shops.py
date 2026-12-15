"""The Spare shops list, a shop's page and Parts in hand in a real browser (docs/rules/shops.md):
the cards over the page, a part's card that comes from the server alone, its sum as it is typed, and
the way to the turned-off shops, which are closed until asked for. The rules themselves are tested
at their services; the pages' wiring, in apps/suppliers/tests/test_pages.py and
test_part_pages.py."""

import re
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.audit.models import Change
from apps.suppliers.models import Shop, ShopPart
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory


def test_shop_6_to_8_a_shop_is_added_then_changed_on_cards_over_the_page(
    page, sign_in, office, workshop
):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:spare_shops"))
    card = page.get_by_role("dialog", name="New shop")

    # New shop opens over the list, ready for the name, and its menu closes.
    page.get_by_label("More for the shops").click()
    page.get_by_role("link", name="New shop").click()
    expect(card).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    expect(card.get_by_label("Name")).to_be_focused()
    expect(page.get_by_role("link", name="New shop")).to_be_hidden()

    # A taken name opens the card again, over the page, with what was typed (SHOP-8).
    card.get_by_label("Name").fill("kochi spares")
    card.get_by_label("Phone (optional)").fill("9000000003")
    card.get_by_role("button", name="Add shop").click()
    expect(card.get_by_text("A shop with this name is already on the list.")).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    expect(card.get_by_label("Phone (optional)")).to_have_value("9000000003")

    card.get_by_label("Name").fill("Euro Spares")
    card.get_by_role("button", name="Add shop").click()
    expect(page.get_by_text("Euro Spares added.")).to_be_visible()
    expect(page.get_by_role("heading", name="Euro Spares", level=1)).to_be_visible()

    # Edit shop, on the new shop's own page.
    page.get_by_label("More for Euro Spares").click()
    page.get_by_role("link", name="Edit shop").click()
    edit = page.get_by_role("dialog", name="Edit shop")
    edit.get_by_label("Name").fill("Euro Spares Calicut")
    edit.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Euro Spares Calicut", level=1)).to_be_visible()
    assert Shop.objects.get(name="Euro Spares Calicut").phone == "9000000003"


def test_shop_11_and_13_a_shop_turned_off_is_found_again_under_turned_off_shops(
    page, sign_in, office, workshop
):
    for name in ("Kochi Spares", "Old Highway"):
        ShopFactory(workshop=workshop, name=name)
    sign_in(page.context, office)
    page.goto(reverse("suppliers:spare_shops"))

    # A tap anywhere on a card opens its shop (SHOP-17).
    page.locator(".shop-card", has_text="Old Highway").click(position={"x": 5, "y": 5})
    page.get_by_label("More for Old Highway").click()
    page.get_by_role("button", name="Turn off").click()
    expect(page.get_by_text("Old Highway turned off.")).to_be_visible()

    # On the list it waits in the closed part. The menu's row opens that part, and its own menu
    # closes, because no new page comes.
    page.locator(".back").click()
    expect(page).to_have_url(re.compile(r"/spare-shops/$"))
    off = page.locator(".shop-card--off", has_text="Old Highway")
    expect(off).to_be_hidden()
    page.get_by_label("More for the shops").click()
    row = page.get_by_role("link", name="Turned-off shops")
    row.click()
    expect(off).to_be_visible()
    expect(off).to_be_in_viewport()
    expect(row).to_be_hidden()

    off.get_by_role("link", name="Old Highway").click()
    page.get_by_label("More for Old Highway").click()
    page.get_by_role("button", name="Turn on").click()
    expect(page.get_by_text("Old Highway turned on.")).to_be_visible()


def test_shop_24_30_and_38_a_price_is_changed_from_its_pencil_and_the_page_comes_back_to_the_row(
    page, sign_in, office, workshop
):
    shop = ShopFactory(workshop=workshop, name="Kochi Spares")
    # Enough rows that the one changed is far down the page.
    ShopPartFactory.create_batch(20, workshop=workshop, shop=shop)
    part = ShopPartFactory(
        workshop=workshop,
        shop=shop,
        name="Shock absorber",
        quantity=2,
        shop_price=Decimal("4200"),
        ordered_on="2026-01-05",
        received_on=None,
    )
    sign_in(page.context, office)
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}))
    opened_at = page.url
    card = page.get_by_role("dialog", name="Change the part")
    why = card.get_by_label("Why does the amount change?")

    # The card comes over the page that is open, ready for the price, and asks nothing more yet.
    page.get_by_label("Change Shock absorber").click()
    expect(card).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    assert page.url == opened_at
    expect(card.get_by_label("Shop price each")).to_be_focused()
    expect(card.get_by_text("2 x 4,200 = ₹ 8,400")).to_be_visible()
    expect(why).to_be_hidden()

    # The server works the sum out as it is typed, and the new amount asks why.
    card.get_by_label("Shop price each").fill("4700")
    expect(card.get_by_text("2 x 4,700 = ₹ 9,400")).to_be_visible()
    expect(why).to_be_visible()
    # Now at its tallest, and on a phone too it ends inside the screen, so its last button is whole.
    assert card.evaluate("dialog => dialog.getBoundingClientRect().bottom <= window.innerHeight")
    why.fill("The shop's bill says so")
    card.get_by_role("button", name="Save").click()

    # Back at that part's row, lit, with its new amount.
    row = page.locator(f"#part-{part.pk}")
    expect(row).to_contain_text("₹ 9,400")
    expect(row).to_be_in_viewport()
    assert row.evaluate("row => row.matches(':target')")
    assert Change.objects.get().reason == "The shop's bill says so"


def test_shop_31_and_37_a_part_is_added_then_deleted_on_parts_in_hand(
    page, sign_in, office, workshop
):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:parts_in_hand"))

    # Closed until it is tapped, then one row, which scrolls sideways to its Save.
    expect(page.get_by_label("Shop", exact=True)).to_be_hidden()
    page.get_by_text("Add a part").click()
    page.get_by_label("Shop", exact=True).select_option(label="Kochi Spares")
    page.get_by_label("Part", exact=True).fill("Oil filter")
    page.get_by_label("Quantity").fill("4")
    page.get_by_label("Shop price each").fill("3400")
    expect(page.get_by_text("4 x 3,400 = ₹ 13,600")).to_be_visible()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Oil filter added to Kochi Spares.")).to_be_visible()

    # Keep it only closes the card; Delete needs its reason, and the part is gone.
    bin_of_the_part = page.get_by_label("Delete Oil filter")
    card = page.get_by_role("dialog", name="Delete this part?")
    bin_of_the_part.click()
    expect(card).to_contain_text("goes down by 13,600.")
    card.get_by_role("link", name="Keep it").click()
    expect(card).to_be_hidden()
    bin_of_the_part.click()
    card.get_by_label("Why is it deleted?").fill("Given back")
    card.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Deleted, and kept in the change history")).to_be_visible()
    expect(page.get_by_text("No parts in hand")).to_be_visible()
    assert not ShopPart.objects.exists()


def test_shop_38_a_card_that_could_not_come_alone_comes_with_its_page(
    page, sign_in, office, workshop
):
    # The ask from inside the page fails, so the pencil works as the plain link it is.
    part = ShopPartFactory(workshop=workshop, shop=ShopFactory(workshop=workshop), name="Horn")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:parts_in_hand"))
    page.route(
        "**/shop-parts/**",
        lambda route: (
            route.fulfill(status=500, body="")
            if "hx-request" in route.request.headers
            else route.continue_()
        ),
    )

    page.get_by_label("Change Horn").click()

    expect(page).to_have_url(re.compile(rf"/shop-parts/{part.pk}/change/"))
    expect(page.get_by_role("dialog", name="Change the part")).to_be_visible()
