"""The Spare shops list, a shop's page and Parts in hand in a real browser (docs/rules/shops.md):
the cards over the page, the cards that come from the server alone, a part's sum as it is typed,
what is left to pay as a payment is typed, the discount's box, Pay's question, a refused box brought
into view, a statement shared from a phone, and the way to the turned-off shops, which are closed
until asked for. The rules themselves are tested at their services; the pages' wiring, in
apps/suppliers/tests/test_pages.py, test_part_pages.py, test_payment_pages.py, test_what_is_left.py
and test_statement_pages.py."""

import contextlib
import re
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect

from apps.audit.models import Change
from apps.suppliers.models import Shop, ShopDiscount, ShopPart, ShopPayment
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)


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
    expect(card.and_(page.locator(":modal"))).to_be_visible()
    expect(card.get_by_label("Name")).to_be_focused()
    expect(page.get_by_role("link", name="New shop")).to_be_hidden()

    # A taken name opens the card again, over the page, with what was typed (SHOP-8).
    card.get_by_label("Name").fill("kochi spares")
    card.get_by_label("Phone (optional)").fill("9000000003")
    card.get_by_role("button", name="Add shop").click()
    expect(card.get_by_text("A shop with this name is already on the list.")).to_be_visible()
    expect(card.and_(page.locator(":modal"))).to_be_visible()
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
    # For all time: its row is of January 2026, and the page opens on this year.
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}) + "?period=all_time")
    opened_at = page.url
    card = page.get_by_role("dialog", name="Change the part")
    why = card.get_by_label("Why does the amount change?")

    # The card comes over the page that is open, ready for the price, and asks nothing more yet.
    page.get_by_label("Change Shock absorber").click()
    expect(card).to_be_visible()
    expect(card.and_(page.locator(":modal"))).to_be_visible()
    assert page.url == opened_at
    expect(card.get_by_label("Shop price per unit")).to_be_focused()
    expect(card.get_by_text("2 x 4,200 = ₹ 8,400")).to_be_visible()
    expect(why).to_be_hidden()

    # The server works the sum out as it is typed, and the new amount asks why.
    card.get_by_label("Shop price per unit").fill("4700")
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


def test_shop_30_the_same_price_as_its_bill_prints_it_is_saved_with_no_reason(
    page, sign_in, office, workshop
):
    shop = ShopFactory(workshop=workshop)
    price = Decimal("1240")
    part = ShopPartFactory(workshop=workshop, shop=shop, name="Horn", shop_price=price)
    sign_in(page.context, office)
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}))
    card = page.get_by_role("dialog", name="Change the part")
    page.get_by_label("Change Horn").click()

    # The box that asks why shows, because only the server reads a figure. It is never needed.
    card.get_by_label("Shop price per unit").fill("1,240")
    expect(card.get_by_label("Why does the amount change?")).to_be_visible()
    card.get_by_label("Ordered for").fill("Audi A4")
    card.get_by_role("button", name="Save").click()

    expect(page.locator(f"#part-{part.pk}")).to_contain_text("Audi A4")
    assert not Change.objects.exists()


def test_shop_31_and_37_a_part_is_added_then_deleted_on_parts_in_hand(
    page, sign_in, office, workshop
):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:parts_in_hand"))

    # Closed until it is tapped. Then every box and Save show with no sideways scroll, on two rows
    # on a laptop and in two columns on a phone.
    expect(page.get_by_label("Shop", exact=True)).to_be_hidden()
    page.get_by_text("Add a part").click()
    save = page.get_by_role("button", name="Save")
    expect(save).to_be_in_viewport(ratio=1)
    boxes = page.locator(".add-row")
    assert boxes.evaluate("boxes => boxes.scrollWidth <= boxes.clientWidth")
    assert save.bounding_box()["y"] > page.get_by_label("Quantity").bounding_box()["y"]
    page.get_by_label("Shop", exact=True).select_option(label="Kochi Spares")
    page.get_by_label("Part", exact=True).fill("Oil filter")
    page.get_by_label("Quantity").fill("4")
    page.get_by_label("Shop price per unit").fill("3400")
    expect(page.get_by_text("4 x 3,400 = ₹ 13,600")).to_be_visible()
    save.click()
    expect(page.get_by_text("Oil filter added to Kochi Spares.")).to_be_visible()

    # Keep it only closes the card; Delete needs its reason, and the part is gone.
    bin_of_the_part = page.get_by_label("Delete Oil filter")
    card = page.get_by_role("dialog", name="Delete this part?")
    bin_of_the_part.click()
    expect(card).to_contain_text("Nothing will then be to pay to Kochi Spares.")
    card.get_by_role("link", name="Keep it").click()
    expect(card).to_be_hidden()
    bin_of_the_part.click()
    card.get_by_label("Why is it deleted?").fill("Given back")
    card.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Deleted, and kept in the change history")).to_be_visible()
    expect(page.get_by_text("No parts in hand")).to_be_visible()
    assert not ShopPart.objects.exists()


def test_shop_62_a_late_answer_never_takes_the_place_of_the_question_asked_after_it(
    page, sign_in, office, workshop
):
    """On a slow network a person taps Delete on one payment, then on another. The first answer,
    when it comes at last, must not swap the question under their hands."""
    sign_in(page.context, office)
    shop, _row = owed_page(page, workshop, "22150")
    slow = ShopPaymentFactory(workshop=workshop, shop=shop, amount=5000)
    ShopPaymentFactory(workshop=workshop, shop=shop, amount=700)
    page.reload()
    page.get_by_role("link", name="Payments (2)").click()
    listed = page.get_by_role("dialog", name="Payments and discounts")
    held = []
    page.route(f"**/shop-payments/{slow.pk}/**", lambda route: held.append(route))

    listed.get_by_role("link", name="Delete Cash 5,000").click()
    listed.get_by_role("link", name="Delete Cash 700").click()
    question = page.get_by_role("dialog", name="Delete this payment?")
    expect(question).to_contain_text("700 by Cash")
    question.get_by_label("Why is it deleted?").fill("Typed two times")
    for route in held:
        # The page gave the first ask up, so its answer has nowhere to go.
        with contextlib.suppress(PlaywrightError):
            route.continue_()
    page.wait_for_timeout(500)

    expect(question).to_contain_text("700 by Cash")
    expect(question.get_by_label("Why is it deleted?")).to_have_value("Typed two times")
    question.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Deleted, and kept in the change history")).to_be_visible()
    assert ShopPayment.objects.get() == slow


def test_shop_62_a_question_never_opens_after_its_list_was_closed(page, sign_in, office, workshop):
    """On a slow network a person taps Delete, then closes the list and types the next payment. The
    late question must not open over the typing, where the next Enter would be its Delete."""
    sign_in(page.context, office)
    shop, row = owed_page(page, workshop, "22150")
    ShopPaymentFactory(workshop=workshop, shop=shop, amount=5000)
    page.reload()
    opened_at = page.url
    page.get_by_role("link", name="Payments (1)").click()
    listed = page.get_by_role("dialog", name="Payments and discounts")
    held = []
    page.route("**/shop-payments/**", lambda route: held.append(route))

    listed.get_by_role("link", name="Delete Cash 5,000").click()
    listed.get_by_role("link", name="Close").click()
    expect(listed).to_be_hidden()
    row.get_by_label("Amount").fill("700")
    for route in held:
        with contextlib.suppress(PlaywrightError):
            route.continue_()
    page.wait_for_timeout(500)

    expect(page.get_by_role("dialog", name="Delete this payment?")).to_be_hidden()
    expect(row.get_by_label("Amount")).to_be_focused()
    assert page.url == opened_at


def test_shop_68_and_69_cash_purchase_is_one_tap_and_a_part_there_is_paid_as_it_is_saved(
    page, sign_in, office, workshop
):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:spare_shops"))
    page.get_by_role("button", name="Add Cash purchase").click()
    expect(page.get_by_role("heading", name="Cash purchase", level=1)).to_be_visible()

    # Its empty page leads to Parts in hand, where a part is added.
    page.locator(".empty").get_by_role("link", name="Parts in hand").click()
    page.get_by_text("Add a part").click()
    shop = page.get_by_label("Shop", exact=True)
    price = page.get_by_label("Shop price per unit")
    paid_by = page.get_by_label("Paid by")

    # Paid by shows only for a part that is paid as it is saved.
    shop.select_option(label="Cash purchase, paid on the spot")
    expect(paid_by).to_be_hidden()
    price.fill("180")
    expect(paid_by).to_be_visible()
    shop.select_option(label="Kochi Spares")
    expect(paid_by).to_be_hidden()
    shop.select_option(label="Cash purchase, paid on the spot")
    page.get_by_label("Part", exact=True).fill("Headlight bulb")
    paid_by.select_option(label="UPI")
    page.get_by_role("button", name="Save").click()

    expect(page.get_by_text("and its payment of 180 saved")).to_be_visible()
    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.method, payment.note) == (180, "upi", "Headlight bulb")


def test_shop_69_and_71_a_part_floor_added_there_is_paid_when_its_first_price_is_saved(
    page, sign_in, office, workshop
):
    cash = ShopFactory(workshop=workshop, cash_purchase=True)
    ShopPartFactory(workshop=workshop, shop=cash, name="Wiper relay", shop_price=None)
    sign_in(page.context, office)
    page.goto(reverse("suppliers:parts_in_hand"))
    card = page.get_by_role("dialog", name="Change the part")

    # The card comes from the server alone, and asks how it was paid once there is a price.
    page.get_by_label("Change Wiper relay").click()
    expect(card).to_be_visible()
    expect(card.get_by_label("Paid by")).to_be_hidden()
    # Typed as the bill prints it: a price the page did not count would be saved as cash unseen.
    card.get_by_label("Shop price per unit").fill("1,240")
    expect(card.get_by_label("Paid by")).to_be_visible()
    expect(card.get_by_text("Saved as paid on the day it was ordered.")).to_be_visible()
    card.get_by_role("button", name="Save").click()

    expect(page.get_by_text("Wiper relay updated, and its payment of 1,240 saved")).to_be_visible()
    assert ShopPayment.objects.get().amount == 1240

    # It was UPI after all: Paid by is put right on the card, which then asks why (SHOP-71).
    page.get_by_label("Change Wiper relay").click()
    why = card.get_by_label("Why does it change?")
    expect(card.get_by_label("Paid by")).to_have_value("cash")
    expect(why).to_be_hidden()
    card.get_by_label("Paid by").select_option(label="UPI")
    expect(why).to_be_visible()
    why.fill("It was UPI")
    card.get_by_role("button", name="Save").click()
    expect(page.get_by_text("and its payment is now 1,240 by UPI.")).to_be_visible()
    assert ShopPayment.objects.get().method == "upi"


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


def owed_page(page, workshop, to_pay):
    """The page of a shop this much is to pay to, and its Record a payment, ready to be typed in:
    htmx sets a page up in the moment after it has loaded."""
    shop = ShopFactory(workshop=workshop, name="Kochi Spares")
    ShopPartFactory(workshop=workshop, shop=shop, shop_price=Decimal(to_pay))
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}))
    page.locator("#pay-amount[data-htmx-powered]").wait_for()
    return shop, page.get_by_role("region", name="Record a payment")


def test_shop_56_and_89_the_line_follows_the_typing_and_add_a_discount_opens_its_box(
    page, sign_in, office, workshop
):
    sign_in(page.context, office)
    _shop, row = owed_page(page, workshop, "47000")
    amount, discount = row.get_by_label("Amount"), row.get_by_label("Discount")
    pay = row.locator("button.btn--primary")
    expect(row).to_contain_text("47,000 to pay.")
    expect(discount).to_be_hidden()

    # The server says what is left as it is typed, and nothing is sent or saved.
    amount.press_sequentially("25000")
    expect(row).to_contain_text("47,000 to pay. After this, 22,000 is left.")

    # The box opens in its place, right after the amount, in use and whole in the row on a phone
    # too, with the ring round it, and the button that opened it goes.
    add = row.get_by_role("button", name="Add a discount")
    page.evaluate("window.isTheSamePage = true")
    add.click()
    expect(add).to_be_hidden()
    expect(discount).to_be_focused()
    assert discount.evaluate(
        """input => {
            const box = input.closest(".figure-box").getBoundingClientRect();
            const row = input.closest(".pay__scroll").getBoundingClientRect();
            return box.left - 5 >= row.left && box.right + 5 <= row.right;
        }"""
    )
    discount.press_sequentially("500")
    expect(row).to_contain_text("47,000 to pay. After this, 21,500 is left.")
    expect(pay).to_have_accessible_name("Pay")
    # Nothing was sent for it: that is only the way with no script.
    assert page.evaluate("window.isTheSamePage")

    # On a slow network what the old figure left goes out of sight, for a screen reader too, until
    # the answer for the new one is here: it must never be read out as the true one.
    held = []
    page.route("**/what-is-left/**", lambda route: held.append(route))
    amount.fill("20000")
    line = page.locator("#pay-left")
    expect(line.locator(".pay__after")).to_be_hidden()
    expect(line).to_be_visible()
    held.pop().continue_()
    expect(row).to_contain_text("47,000 to pay. After this, 26,500 is left.")
    expect(line.locator(".pay__after")).to_be_visible()
    page.unroute("**/what-is-left/**")

    # An ask that fails goes again by itself, some seconds later (static/js/ask-again.js), on a weak
    # network and while the server starts again.
    page.route("**/what-is-left/**", lambda route: route.abort(), times=1)
    amount.fill("15000")
    expect(row).to_contain_text("47,000 to pay. After this, 31,500 is left.", timeout=15_000)
    page.route("**/what-is-left/**", lambda route: route.fulfill(status=502), times=1)
    amount.fill("16000")
    expect(row).to_contain_text("47,000 to pay. After this, 30,500 is left.", timeout=15_000)

    # With the amount emptied it saves a discount alone, and its button says so.
    amount.fill("")
    expect(pay).to_have_accessible_name("Save discount")
    expect(row).to_contain_text("47,000 to pay. After this, 46,500 is left.")
    pay.click()
    question = page.get_by_role("dialog", name="Save a discount of ₹ 500 from Kochi Spares?")
    expect(question).to_contain_text("46,500 is left to pay after this.")
    # Behind it the row is as it was typed, with the box open.
    question.get_by_role("link", name="Cancel").click()
    expect(discount).to_have_value("500")
    expect(pay).to_have_accessible_name("Save discount")
    assert not ShopDiscount.objects.exists()


def test_shop_50_on_a_tablet_the_bar_comes_with_the_discounts_box(
    browser, browser_context_args, playwright, sign_in, office, workshop
):
    """Held upright the row fits whole, until that box opens in it and Pay goes out of view."""
    context = browser.new_context(**browser_context_args | playwright.devices["iPad Pro 11"])
    try:
        sign_in(context, office)
        _shop, row = owed_page(context.new_page(), workshop, "47000")
        bar, pay = row.locator(".long__bar"), row.get_by_role("button", name="Pay")
        expect(pay).to_be_in_viewport(ratio=1)
        expect(bar).to_be_hidden()

        row.get_by_role("button", name="Add a discount").click()

        expect(bar).to_be_visible()
    finally:
        context.close()


def test_shop_89_a_figure_typed_before_the_page_is_ready_is_asked_about_then(
    page, sign_in, office, workshop
):
    """On a slow phone the boxes show some seconds before htmx has come."""
    sign_in(page.context, office)
    shop = ShopFactory(workshop=workshop)
    ShopPartFactory(workshop=workshop, shop=shop, shop_price=Decimal("47000"))
    held = []
    page.route("**/htmx.min.js", lambda route: held.append(route))
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}), wait_until="commit")
    row = page.get_by_role("region", name="Record a payment")

    row.get_by_label("Amount").press_sequentially("25000")
    expect(row).to_contain_text("47,000 to pay.")
    held.pop().continue_()

    expect(row).to_contain_text("47,000 to pay. After this, 22,000 is left.")


def test_shop_52_and_56_pay_asks_first_then_saves_the_payment_with_its_discount(
    page, sign_in, office, workshop
):
    sign_in(page.context, office)
    _shop, row = owed_page(page, workshop, "22150")
    question = page.get_by_role("dialog", name=re.compile("to Kochi Spares"))

    # The question opens over the page, and says what more than the 22,150 leaves with the shop.
    row.get_by_label("Amount").fill("25000")
    row.get_by_role("button", name="Pay").click()
    expect(question).to_be_visible()
    expect(question.and_(page.locator(":modal"))).to_be_visible()
    expect(question).to_contain_text("The shop will then owe you 2,850, as an advance.")

    # Nothing is saved before Yes. Cancel only closes it, and what was typed is there to correct.
    question.get_by_role("link", name="Cancel").click()
    expect(question).to_be_hidden()
    expect(row.get_by_label("Amount")).to_have_value("25000")
    assert not ShopPayment.objects.exists()

    row.get_by_label("Amount").fill("22000")
    row.get_by_role("button", name="Add a discount").click()
    row.get_by_label("Discount").fill("150")
    row.get_by_role("button", name="Pay").click()
    expect(question).to_contain_text("By Cash, and a discount of ₹ 150.")
    expect(question).to_contain_text("Nothing is left to pay after this.")
    question.get_by_role("button", name="Pay").click()

    said = "22,000 paid to Kochi Spares, with a discount of 150."
    expect(page.get_by_text(said)).to_be_visible()
    expect(page.get_by_text("Nothing to pay", exact=True)).to_be_visible()
    assert ShopPayment.objects.get().amount == 22000
    assert ShopDiscount.objects.get().amount == 150


def test_shop_57_a_refused_box_and_its_reason_both_come_into_view(page, sign_in, office, workshop):
    # On a phone the Discount box is half out of its row, and the words stand under the phone's bar,
    # until static/js/box-row.js brings both into view.
    sign_in(page.context, office)
    _shop, row = owed_page(page, workshop, "22150")

    row.get_by_role("button", name="Add a discount").click()
    row.get_by_label("Discount").fill("30000")
    row.get_by_role("button", name="Save discount").click()

    reason = row.get_by_text("Discount: This discount is more than the 22,150 to pay.")
    for part in (row.get_by_label("Discount"), reason):
        expect(part).to_be_in_viewport(ratio=1)
        # Nothing stands over it, like the bar at the bottom of a phone.
        assert part.evaluate(
            """element => {
                const { left, right, top, bottom } = element.getBoundingClientRect();
                return [top + 1, bottom - 1].every((y) =>
                    element.contains(document.elementFromPoint((left + right) / 2, y)));
            }"""
        )


def test_shop_47_and_62_a_payment_is_deleted_from_the_card_of_the_shops_payments(
    page, sign_in, office, workshop
):
    sign_in(page.context, office)
    shop, _row = owed_page(page, workshop, "22150")
    payment = ShopPaymentFactory(workshop=workshop, shop=shop, amount=3000, note="Typed twice")
    ShopDiscountFactory(workshop=workshop, shop=shop, amount=50, id=payment.pk)
    page.reload()
    opened_at = page.url
    listed = page.get_by_role("dialog", name="Payments and discounts")
    question = page.get_by_role("dialog", name="Delete this payment?")

    # The payments come over the page that is open, and the question in their place. A payment and
    # the discount saved with it are one row, with one Delete that says both (SHOP-60).
    page.get_by_role("link", name="Payments (1)").click()
    expect(listed).to_contain_text("₹ 3,000 Cash, and 50 discount")
    expect(listed).to_contain_text("Typed twice")
    expect(listed.and_(page.locator(":modal"))).to_be_visible()
    listed.get_by_role("link", name="Delete Cash 3,000, and 50 discount").click()
    expect(question).to_contain_text("3,000 by Cash, and its discount of 50, on")
    expect(listed).to_be_hidden()
    expect(question.and_(page.locator(":modal"))).to_be_visible()
    assert page.url == opened_at

    question.get_by_label("Why is it deleted?").fill("Typed two times")
    question.get_by_role("button", name="Delete").click()

    expect(page.get_by_text("Deleted with its discount of 50, and kept")).to_be_visible()
    expect(page.get_by_role("link", name="Payments (0)")).to_be_visible()
    assert not ShopPayment.objects.exists()
    assert not ShopDiscount.objects.exists()
    kept = Change.objects.get()
    assert (kept.record_key, kept.reason) == (payment.pk, "Typed two times")


def test_shop_74_and_86_a_statement_leaves_as_a_bill_does_and_goes_back_to_its_shop(
    page, sign_in, share_sheet, office, workshop, browser_name
):
    shop = ShopFactory(workshop=workshop, name="Kochi Spares")
    ShopPartFactory(workshop=workshop, shop=shop)
    sign_in(page.context, office)
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}) + "?period=this_month")
    page.get_by_role("link", name="Statement").click()
    expect(page.get_by_role("heading", name="Statement", level=1)).to_be_visible()
    share = page.get_by_role("button", name="Share")
    download = page.locator(".paper-bar__actions").get_by_role("link", name="Download PDF")
    menu = page.get_by_label("More for the statement")

    # Share sends the file itself, named after the shop and the days: from the iPhone, where it was
    # ready before the tap, and from the office laptop, which asks for it at the click (PRINT-8).
    expect(share).not_to_have_attribute("aria-busy", "true", timeout=20_000)
    share.click()
    expect(share).not_to_have_attribute("aria-busy", "true", timeout=20_000)
    ((name, kind, has_content),) = page.evaluate("window.shared[0]")
    assert name.startswith("Kochi Spares Statement 1-")
    assert (kind, has_content) == ("application/pdf", True)

    if browser_name == "chromium":
        # The laptop has Download PDF beside Share, and a print of the page itself holds only the
        # paper (PRINT-26, PRINT-11).
        expect(download).to_be_visible()
        page.emulate_media(media="print")
        for part in (".page-top", ".paper-bar"):
            expect(page.locator(part)).to_be_hidden()
        expect(page.locator(".sheet")).to_be_visible()
        return
    # On the iPhone Share stands alone, beside the title, so the paper starts higher.
    expect(download).to_be_hidden()
    assert share.bounding_box()["y"] == menu.bounding_box()["y"]

    # In an app installed on an iPhone nothing opens the PDF itself (PRINT-26), so this menu would
    # hold nothing: its three dots go too.
    expect(menu).to_be_visible()
    page.add_init_script('Object.defineProperty(navigator, "standalone", {value: true});')
    page.reload()
    expect(share).to_be_visible()
    expect(menu).to_be_hidden()
    expect(share).not_to_have_attribute("aria-busy", "true", timeout=20_000)

    # Back to the shop's page as it was left.
    page.locator(".back").click()
    expect(page).to_have_url(re.compile(r"/spare-shops/[0-9a-f-]+/\?period=this_month$"))
