"""The live board in a real browser (docs/rules/live-board.md): a car's menu and Put On Hold:
Other's card over the board, with a script and with none (BOARD-20 to BOARD-22, BOARD-27)."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.tests.factories import JobCardFactory
from apps.vehicles.tests.factories import CarBrandFactory, CarFactory, CarModelFactory

NOTE = "Customer to approve the cost"
#: The board's own address, with no chip: the server's address and then only "/".
THE_BOARD = re.compile(r"^https?://[^/]+/$")


def a_volvo(workshop):
    """An open job card for a Volvo XC90, KL00AH0008."""
    brand = CarBrandFactory(workshop=workshop, name="Volvo")
    model = CarModelFactory(workshop=workshop, brand=brand, name="XC90")
    car = CarFactory(workshop=workshop, plate="KL00AH0008", car_model=model)
    return JobCardFactory(workshop=workshop, car=car)


def menu_of(page):
    return page.get_by_label("Actions for Volvo XC90, KL00AH0008")


def group_of(page, word):
    """The grid of cars under one group's line."""
    line = page.get_by_role("heading", name=re.compile(f"^{word}"))
    return line.locator("xpath=following-sibling::*[1]")


def test_board_21_other_asks_for_its_note_on_a_card_over_the_board(page, sign_in, office, workshop):
    a_volvo(workshop)
    sign_in(page.context, office)
    page.goto(reverse("jobs:live_board"))

    menu_of(page).click()
    page.get_by_role("link", name="Put On Hold: Other").click()
    card = page.get_by_role("dialog", name="Put on hold?")
    expect(card).to_be_visible()
    expect(card).to_contain_text("Volvo XC90, KL00AH0008.")
    # The script opened it over the board, which stays where it was, and keeps the keyboard
    # inside it.
    expect(page).to_have_url(THE_BOARD)
    assert card.evaluate("dialog => dialog.matches(':modal')")
    # The note must be typed: the browser asks for it before anything is sent.
    card.get_by_role("button", name="Put On Hold", exact=True).click()
    expect(card).to_be_visible()
    card.get_by_label("What does it wait for?").fill(NOTE)
    card.get_by_role("button", name="Put On Hold", exact=True).click()

    expect(page.get_by_text(f"KL00AH0008 put on hold: {NOTE}.")).to_be_visible()
    expect(group_of(page, "On hold")).to_contain_text(f"{NOTE}, today")
    expect(page.get_by_text("Every car is on hold.")).to_be_visible()

    # Take Off Hold and Put On Hold: Parts send the board's one form, each to its address.
    menu_of(page).click()
    page.get_by_role("button", name="Take Off Hold").click()
    expect(page.get_by_text("KL00AH0008 taken off hold.")).to_be_visible()
    expect(group_of(page, "Can be worked on")).to_contain_text("KL00AH0008")
    menu_of(page).click()
    page.get_by_role("button", name="Put On Hold: Parts").click()
    expect(page.get_by_text("KL00AH0008 put on hold: Parts.")).to_be_visible()
    expect(group_of(page, "On hold")).to_contain_text("Parts, today")


def test_board_21_with_no_script_the_hold_page_asks_for_the_note(
    browser, browser_context_args, sign_in, floor, workshop
):
    a_volvo(workshop)
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, floor)
        page = context.new_page()
        page.goto(reverse("jobs:live_board"))

        # The menu is a <details>, and Other's row is a link to the hold page.
        menu_of(page).click()
        page.get_by_role("link", name="Put On Hold: Other").click()
        expect(page).to_have_url(re.compile(r"/hold/$"))
        expect(page.get_by_text("Volvo XC90, KL00AH0008.")).to_be_visible()
        page.get_by_label("What does it wait for?").fill(NOTE)
        page.get_by_role("button", name="Put On Hold", exact=True).click()

        expect(page).to_have_url(THE_BOARD)
        expect(page.get_by_text(f"KL00AH0008 put on hold: {NOTE}.")).to_be_visible()
        expect(group_of(page, "On hold")).to_contain_text(f"{NOTE}, today")
    finally:
        context.close()
