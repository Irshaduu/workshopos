"""The Spare shops list and a shop's page in a real browser (docs/rules/shops.md): the cards over
the page, and the way to the turned-off shops, which are closed until asked for. The rules
themselves are tested at their services; the pages' wiring, in
apps/suppliers/tests/test_pages.py."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.suppliers.models import Shop
from apps.suppliers.tests.factories import ShopFactory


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
