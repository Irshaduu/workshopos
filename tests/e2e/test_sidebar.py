"""The sidebar and the menu's rows in a real browser (docs/rules/roles.md, ROLE-39 to
ROLE-43): which of the sidebar and the bar shows on which device, Sounds and Sign out under
its head, its rows' own scroll, and how a row looks in each. What they hold, and the one lit
row, are tested without a browser (apps/accounts/tests/test_menu.py, tests/test_frame.py).

Each test makes its own context, as a mouse or a finger, in both engines.
"""

import io

from django.urls import reverse
from PIL import Image
from playwright.sync_api import expect

#: What each row looks like: its height, its icon's width with the tile, the tile, and what ends
#: the row. A tile is named by its token, so a changed colour changes no test.
LOOKS = """rows => {
  const probe = document.body.appendChild(document.createElement("i"));
  const colour = (token) => {
    probe.style.backgroundColor = `var(${token})`;
    return getComputedStyle(probe).backgroundColor;
  };
  const tiles = {
    [colour("--color-neutral-soft")]: "sand",
    [colour("--color-surface")]: "white",
  };
  probe.remove();
  return rows.map((row) => {
    const icon = row.querySelector(".icon");
    const end = getComputedStyle(row, "::after");
    return {
      word: row.textContent.trim(),
      tall: row.getBoundingClientRect().height,
      icon: icon.getBoundingClientRect().width,
      tile: tiles[getComputedStyle(icon).backgroundColor] ?? "none",
      end: end.content === "none" ? "none" : end.transform === "none" ? "dot" : "arrow",
    };
  });
}"""


def a_mouse(width, height):
    return {"viewport": {"width": width, "height": height}, "is_mobile": False, "has_touch": False}


def a_finger(width, height):
    return {"viewport": {"width": width, "height": height}, "is_mobile": True, "has_touch": True}


#: The floor tablet held sideways: as wide as a laptop, with a finger.
FLOOR_TABLET = a_finger(1280, 800)


def a_page(browser, browser_context_args, sign_in, login, device, address):
    """A page in its own context, as this device sees it."""
    context = browser.new_context(**{**browser_context_args, **device})
    sign_in(context, login)
    page = context.new_page()
    page.goto(address)
    return context, page


def the_menu(page):
    """The menu, opened, and no longer sliding in."""
    page.get_by_role("button", name="Manage").click()
    menu = page.locator("#app-menu")
    menu.evaluate("menu => Promise.all(menu.getAnimations().map((each) => each.finished))")
    return menu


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


def test_role_43_a_row_is_a_button_in_the_menu_and_plain_in_the_sidebar(
    browser, browser_context_args, sign_in, owner
):
    staff_list = reverse("staff:list")

    context, page = a_page(
        browser, browser_context_args, sign_in, owner, a_finger(375, 667), staff_list
    )
    try:
        rows = the_menu(page).locator(".menu-link").evaluate_all(LOOKS)
        assert {(row["tall"], row["icon"]) for row in rows} == {(56, 38)}
        # The page open now has the gold dot in the arrow's place, and a white tile on its gold.
        ends = {row["word"]: (row["end"], row["tile"]) for row in rows}
        assert ends.pop("Staff list") == ("dot", "white")
        assert set(ends.values()) == {("arrow", "sand")}
    finally:
        context.close()

    context, page = a_page(
        browser, browser_context_args, sign_in, owner, a_mouse(1280, 720), staff_list
    )
    try:
        rows = page.locator(".sidebar .menu-link").evaluate_all(LOOKS)
        assert {(row["tall"], row["icon"], row["tile"]) for row in rows} == {(44, 20, "none")}
        ends = {row["word"]: row["end"] for row in rows}
        assert ends.pop("Staff list") == "dot"
        assert set(ends.values()) == {"none"}
    finally:
        context.close()


def test_role_43_a_row_of_the_menu_answers_a_finger_at_once(
    browser, browser_context_args, sign_in, owner
):
    board = reverse("jobs:live_board")
    context, page = a_page(browser, browser_context_args, sign_in, owner, a_finger(375, 667), board)
    try:
        row = the_menu(page).get_by_role("link", name="Follow-up")
        colour = "row => getComputedStyle(row).backgroundColor"
        resting, box = row.evaluate(colour), row.bounding_box()

        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        assert row.evaluate(colour) != resting

        # Let go beside the row, so no page opens.
        page.mouse.move(box["x"] + box["width"] / 2, 2)
        page.mouse.up()
    finally:
        context.close()


def test_role_43_rows_that_do_not_fit_scroll_under_the_head_with_a_shade(
    browser, browser_context_args, sign_in, owner
):
    board = reverse("jobs:live_board")
    # A short phone, so the owner's last rows start out of sight.
    context, page = a_page(browser, browser_context_args, sign_in, owner, a_finger(375, 480), board)
    try:
        menu = the_menu(page)
        head, rows = menu.locator(".menu__head"), menu.locator(".menu__body")
        seen, place = rows.bounding_box(), head.bounding_box()

        def is_shaded(y):
            """Whether the list's edge is darker than its white, between a row's words and its
            arrow."""
            clip = {"x": seen["x"] + seen["width"] * 0.78, "y": y, "width": 1, "height": 1}
            return (
                min(Image.open(io.BytesIO(page.screenshot(clip=clip))).getpixel((0, 0))[:3]) < 245
            )

        top, end = seen["y"] + 1, seen["y"] + seen["height"] - 2
        assert (is_shaded(top), is_shaded(end)) == (False, True)

        rows.evaluate("rows => { rows.scrollTop = rows.scrollHeight }")
        assert (is_shaded(top), is_shaded(end)) == (True, False)
        last = rows.locator(".menu-link").last.bounding_box()
        assert last["y"] + last["height"] <= seen["y"] + seen["height"]
        assert head.bounding_box() == place
    finally:
        context.close()
