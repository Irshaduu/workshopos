"""The live board in a real browser (docs/rules/live-board.md): a car's menu and Put On Hold:
Other's card over the board, with a script and with none (BOARD-20 to BOARD-22, BOARD-27);
and the board at each width: its columns, its chips with a mouse and with a finger, and nothing
outside a card (BOARD-8, BOARD-10, BOARD-18, BOARD-29)."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.models import ConcernStatus
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory
from apps.staff.tests.factories import StaffMemberFactory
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


def a_busy_floor(workshop):
    """Eight mechanics with long names, each holding a car, and one car whose name, mechanic and
    ring are as long as they get: too many chips for one line of a laptop."""
    mechanics = [
        StaffMemberFactory(workshop=workshop, name=f"Mechanic number {n} with a long name")
        for n in range(1, 9)
    ]
    for mechanic in mechanics[1:]:
        JobCardFactory(workshop=workshop, lead_mechanic=mechanic)
    brand = CarBrandFactory(workshop=workshop, name="Mercedes-Benz")
    model = CarModelFactory(workshop=workshop, brand=brand, name="GLE 450 4MATIC Coupe AMG Line")
    car = CarFactory(workshop=workshop, plate="KL00AH0012", car_model=model)
    mechanics[0].name = "C.K. Rajan with a very long name that keeps going on and on and on"
    mechanics[0].save()
    card = JobCardFactory(workshop=workshop, car=car, lead_mechanic=mechanics[0])
    for n in range(12):
        status = ConcernStatus.FIXED if n < 10 else ConcernStatus.PENDING
        ConcernFactory(workshop=workshop, job_card=card, status=status)


def a_board(browser, browser_context_args, sign_in, login, **device):
    """A page of the board in its own context, as a mouse or a finger sees it."""
    context = browser.new_context(**{**browser_context_args, **device})
    sign_in(context, login)
    page = context.new_page()
    page.goto(reverse("jobs:live_board"))
    return context, page


CHIPS = """() => {
  const row = document.querySelector('.board-chips');
  const top = (chip) => Math.round(chip.getBoundingClientRect().top);
  const tops = new Set([...row.children].map(top));
  return { lines: tops.size, hidden: row.scrollWidth - row.clientWidth };
}"""

PAGE_SCROLL = "() => window.scrollY"
MOUSE = {"is_mobile": False, "has_touch": False}


def test_board_18_with_a_mouse_the_chips_stay_on_one_line_and_the_wheel_moves_them(
    browser, browser_context_args, sign_in, owner, workshop
):
    """The board's script marks which edge hides chips (data-more), so the test waits on that:
    the page's strict CSP refuses wait_for_function, which builds its check from a string."""
    a_busy_floor(workshop)

    for width in (768, 1280):
        viewport = {"viewport": {"width": width, "height": 720}}
        context, page = a_board(browser, browser_context_args, sign_in, owner, **MOUSE, **viewport)
        try:
            # One line, with chips hidden past the right edge, and a fade there.
            row = page.locator(".board-chips")
            chips = page.evaluate(CHIPS)
            assert chips["lines"] == 1, width
            assert chips["hidden"] > 0, width
            expect(row).to_have_attribute("data-more", "end")

            # The wheel over the row moves the row, and the page stays.
            box = row.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.wheel(0, 120)
            expect(row).to_have_attribute("data-more", "both")
            page.mouse.wheel(0, chips["hidden"])
            expect(row).to_have_attribute("data-more", "start")
            assert page.evaluate(PAGE_SCROLL) == 0, width

            # At the row's end, the wheel scrolls the page as usual.
            page.mouse.wheel(0, 2000)
            expect(page.locator(".board-head")).not_to_be_in_viewport()
        finally:
            context.close()


LIT_CHIP_IN_VIEW = """() => {
  const row = document.querySelector('.board-chips').getBoundingClientRect();
  const lit = document.querySelector('.board-chips [aria-current="true"]').getBoundingClientRect();
  return lit.left >= row.left - 1 && lit.right <= row.right + 1;
}"""


def test_board_18_with_a_finger_the_chips_stay_on_one_line_that_scrolls_sideways(
    browser, browser_context_args, sign_in, owner, workshop
):
    a_busy_floor(workshop)
    # A short name, last by its letters, so the chip fits a phone's row whatever the fonts:
    # CI's Linux draws words wider than Windows does.
    JobCardFactory(
        workshop=workshop, lead_mechanic=StaffMemberFactory(workshop=workshop, name="Zubair")
    )
    finger = {"viewport": {"width": 375, "height": 812}, "is_mobile": True, "has_touch": True}

    context, page = a_board(browser, browser_context_args, sign_in, owner, **finger)
    try:
        chips = page.evaluate(CHIPS)
        assert chips["lines"] == 1
        assert chips["hidden"] > 0
        row = page.locator(".board-chips")
        expect(row).to_have_attribute("data-more", "end")

        # The last chip, lit, is scrolled into view, and the fade moves to the start.
        last = row.get_by_role("link").last
        expect(last).to_have_text("Zubair 1")
        last.click()
        expect(last).to_have_attribute("aria-current", "true")
        expect(row).to_have_attribute("data-more", "start")
        assert page.evaluate(LIT_CHIP_IN_VIEW)
    finally:
        context.close()


OUTSIDE = """() => [...document.querySelectorAll('.board-card')].flatMap((card) => {
  const edge = card.getBoundingClientRect();
  return [...card.querySelectorAll('*')]
    .filter((part) => {
      const box = part.getBoundingClientRect();
      return box.width > 0 && (box.right > edge.right + 1 || box.left < edge.left - 1);
    })
    .map((part) => part.className.baseVal ?? part.className);
})"""

RING = """() => {
  const ring = document.querySelector('.board-ring__box').getBoundingClientRect();
  const count = document.querySelector('.board-ring__count');
  const box = count.getBoundingClientRect();
  return { text: count.textContent, inside: box.left >= ring.left && box.right <= ring.right };
}"""


def test_board_29_one_column_on_a_phone_two_from_700_pixels_and_nothing_leaves_a_card(
    page, sign_in, office, workshop
):
    a_busy_floor(workshop)
    sign_in(page.context, office)
    page.goto(reverse("jobs:live_board"))

    for width, columns in ((320, 1), (375, 1), (699, 1), (700, 2), (1280, 2)):
        page.set_viewport_size({"width": width, "height": 800})
        grid = page.locator(".board-grid").first
        found = grid.evaluate(
            "grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length"
        )
        assert found == columns, width
        # A long name ends in dots, inside its card (BOARD-8), and the ring holds 10/12
        # inside it (BOARD-10).
        assert page.evaluate(OUTSIDE) == [], width
        assert page.evaluate(RING) == {"text": "10/12", "inside": True}, width
