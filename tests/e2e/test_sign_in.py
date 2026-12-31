"""Signing in, in a real browser (docs/rules/sign-in.md, ADR-0027): an owner with the code
from their email, and a tablet with a code that an owner made."""

import re

from django.urls import reverse
from playwright.sync_api import expect


def code_in(mail):
    """The six digits in the email's subject line (SIGN-17)."""
    return re.search(r"\d{6}", mail.subject).group()


def sign_in_with(page, typed):
    page.goto(reverse("accounts:sign_in"))
    page.get_by_label("Email or device code").fill(typed)
    page.get_by_role("button", name="Continue").click()


def test_sign_3_40_role_33_an_owner_signs_in_with_the_emailed_code_and_out_through_the_menu(
    page, owner, mailoutbox, browser_name
):
    # The menu where there is one: Safari's engine is an iPhone, and Chrome's engine a
    # laptop window under 1,232 pixels, which keeps the bar (ROLE-40). Its sidebar's Sign
    # out: tests/e2e/test_sidebar.py.
    if browser_name == "chromium":
        page.set_viewport_size({"width": 1100, "height": 720})
    page.goto(reverse("jobs:live_board"))
    # Signed out, a page leads to the one sign-in page (SIGN-1).
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()

    page.get_by_label("Email or device code").fill(owner.email)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="Enter your code")).to_be_visible()
    page.get_by_label("6-digit code").fill(code_in(mailoutbox[-1]))
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Live board")).to_be_visible()
    # The menu's script comes with the page's last things, after its heading.
    page.wait_for_load_state()

    # The tab bar's last tab opens the menu, and Escape or its close button closes it.
    opener = page.get_by_role("button", name="Manage")
    menu = page.get_by_role("dialog", name="Manage")
    opener.click()
    expect(menu).to_be_visible()
    expect(opener).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(opener).to_have_attribute("aria-expanded", "false")
    opener.click()
    menu.get_by_role("button", name="Close menu").click()
    expect(menu).to_be_hidden()

    # Sign out is under the menu's head, and asks once more (ROLE-34, SIGN-40).
    opener.click()
    menu.locator("summary").click()
    menu.get_by_role("link", name="Sign out").click()
    expect(page.get_by_role("heading", name="Sign out?")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()


def test_sign_54_55_61_63_69_a_code_from_an_owner_signs_in_one_tablet_and_remove_signs_it_out(
    page, new_context, sign_in, owner
):
    sign_in(page.context, owner)
    page.goto(reverse("accounts:logins_and_devices"))
    # New code asks who the code is for, in a card whose box takes the keyboard (SIGN-69).
    page.get_by_role("link", name="New code for Floor").click()
    card = page.get_by_role("dialog", name="New code for Floor")
    expect(card.get_by_label("Who is it for?")).to_be_focused()
    card.get_by_label("Who is it for?").fill("Floor tablet")
    card.get_by_role("button", name="Make code").click()
    expect(page.get_by_role("heading", name="Code for Floor tablet")).to_be_visible()
    code = page.locator("[data-code]").inner_text()

    # Copy and Share show only where this browser can do them (SIGN-54).
    expect(page.get_by_role("button", name="Copy")).to_be_visible(
        visible=page.evaluate("Boolean(navigator.clipboard)")
    )
    expect(page.get_by_role("button", name="Share")).to_be_visible(
        visible=page.evaluate("Boolean(navigator.share)")
    )

    tablet = new_context().new_page()
    sign_in_with(tablet, code)
    expect(tablet.get_by_role("heading", name="Live board")).to_be_visible()
    expect(
        tablet.get_by_text("This device is now Floor tablet. If that is wrong, tell an owner.")
    ).to_be_visible()

    # The code works once: a second device gets the one answer, and what it typed stays
    # (SIGN-55).
    other = new_context().new_page()
    sign_in_with(other, code)
    expect(other.get_by_role("alert")).to_have_text(
        "That code does not work. Check the letters, or ask an owner for a new one."
    )
    expect(other.get_by_label("Email or device code")).to_have_value(code)

    # The tablet is on the owner's list, and Remove signs it out at its next page (SIGN-63).
    page.get_by_role("link", name="Done").click()
    page.get_by_role("button", name=re.compile(r"^Remove Floor tablet, ")).click()
    page.get_by_role("dialog", name="Remove this device?").get_by_role(
        "button", name="Remove"
    ).click()
    expect(page.get_by_role("button", name=re.compile(r"^Remove Floor tablet, "))).to_have_count(0)
    tablet.reload()
    expect(tablet.get_by_role("heading", name="Sign in")).to_be_visible()
