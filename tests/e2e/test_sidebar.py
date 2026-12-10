"""The sidebar in a real browser (docs/rules/roles.md, ROLE-39 to ROLE-42): which of the
sidebar and the bar shows on which device, Sounds and Sign out under its head, and its rows'
own scroll. What it holds, and its one lit row, are tested without a browser
(apps/accounts/tests/test_menu.py, tests/test_frame.py).

Each test makes its own context, as a mouse or a finger, in both engines.
"""

from django.urls import reverse
from playwright.sync_api import expect

MOUSE = {"is_mobile": False, "has_touch": False}
#: The floor tablet held sideways: as wide as a laptop, with a finger.
FLOOR_TABLET = {"viewport": {"width": 1280, "height": 800}, "is_mobile": True, "has_touch": True}


def a_mouse(width, height):
    return {**MOUSE, "viewport": {"width": width, "height": height}}


def a_page(browser, browser_context_args, sign_in, login, device, address):
    """A page in its own context, as this device sees it."""
    context = browser.new_context(**{**browser_context_args, **device})
    sign_in(context, login)
    page = context.new_page()
    page.goto(address)
    return context, page


def test_role_40_a_mouse_gets_the_sidebar_from_1232_pixels_and_a_finger_never(
    browser, browser_context_args, sign_in, office
):
    board = reverse("jobs:live_board")

    context, page = a_page(
        browser, browser_context_args, sign_in, office, a_mouse(1232, 720), board
    )
    try:
        sidebar, bar = page.locator("nav.sidebar"), page.locator("nav.tab-bar")
        expect(sidebar).to_be_visible()
        expect(bar).to_be_hidden()
        # The page sits beside it, never under it.
        assert page.locator("main").bounding_box()["x"] == sidebar.bounding_box()["width"]

        # One pixel narrower, the bar is back.
        page.set_viewport_size({"width": 1231, "height": 720})
        expect(bar).to_be_visible()
        expect(sidebar).to_be_hidden()
    finally:
        context.close()

    context, page = a_page(browser, browser_context_args, sign_in, office, FLOOR_TABLET, board)
    try:
        expect(page.locator("nav.tab-bar")).to_be_visible()
        expect(page.locator("nav.sidebar")).to_be_hidden()
    finally:
        context.close()


def test_role_34_35_sounds_and_sign_out_under_the_sidebars_head(
    browser, browser_context_args, sign_in, owner
):
    context, page = a_page(
        browser,
        browser_context_args,
        sign_in,
        owner,
        a_mouse(1280, 720),
        reverse("jobs:live_board"),
    )
    try:
        sidebar = page.locator("nav.sidebar")
        sidebar.locator("summary").click()
        sidebar.get_by_role("switch").click()
        expect(sidebar.get_by_role("switch")).to_have_attribute("aria-checked", "false")
        expect(sidebar.get_by_text("Sounds off")).to_be_visible()

        # The window narrows: the menu shows the same answer (ROLE-34).
        page.set_viewport_size({"width": 1231, "height": 720})
        page.get_by_role("button", name="Manage").click()
        menu = page.get_by_role("dialog", name="Manage")
        menu.locator("summary").click()
        expect(menu.get_by_role("switch")).to_have_attribute("aria-checked", "false")
        expect(menu.get_by_text("Sounds off")).to_be_visible()

        # The window grows with the menu open: its head keeps its height, though the bar
        # beside the sidebar has none.
        head = menu.locator("summary")
        before = head.bounding_box()["height"]
        page.set_viewport_size({"width": 1280, "height": 720})
        expect(sidebar).to_be_visible()
        assert head.bounding_box()["height"] == before
        page.keyboard.press("Escape")
        expect(menu).to_be_hidden()

        # Sign out under the sidebar's head asks once more (SIGN-40).
        sidebar.get_by_role("link", name="Sign out").click()
        expect(page.get_by_role("heading", name="Sign out?")).to_be_visible()
    finally:
        context.close()


def test_role_42_a_page_low_in_the_list_opens_with_its_row_in_view(
    browser, browser_context_args, sign_in, owner
):
    # A short window, so the owner's last row, Logins and devices, starts out of sight.
    context, page = a_page(
        browser,
        browser_context_args,
        sign_in,
        owner,
        a_mouse(1280, 300),
        reverse("accounts:logins_and_devices"),
    )
    try:
        rows = page.locator(".sidebar__body")
        lit = rows.locator('[aria-current="page"]')
        expect(lit).to_have_text("Logins and devices")
        view, row = rows.bounding_box(), lit.bounding_box()
        assert view["y"] <= row["y"]
        assert row["y"] + row["height"] <= view["y"] + view["height"]
        # Only the rows moved, and the page did not.
        assert rows.evaluate("rows => rows.scrollTop") > 0
        assert page.evaluate("window.scrollY") == 0
    finally:
        context.close()
