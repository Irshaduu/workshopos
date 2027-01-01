"""Shared by the browser tests (ADR-0033). They run on their own: uv run pytest tests/e2e.

pytest-playwright gives each test a new browser context and its page, in each engine the run
asks for (--browser chromium --browser webkit). pytest-django's live server is the real
server, in a thread of this run. It uses the transactional database: what a test saves is
saved for real, so the server's thread sees it, and every table is emptied after each test.
"""

import contextlib
import os

import pytest
from django.conf import settings
from playwright.sync_api import Error as PlaywrightError

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory, signed_in_device
from apps.workshops.tests.factories import WorkshopFactory

# Playwright keeps an event loop marked as running in this thread while a browser is open,
# and Django's database then refuses every query here (measured with Playwright 1.65.2).
# Nothing async runs: the loop waits while a test's code runs, and the server answers in
# its own thread. The normal run never loads this file (norecursedirs, pyproject.toml), and
# the browser tests run alone, so other tests never run without Django's check.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

#: The office laptop's page: 1,920 pixels wide at 150%, measured on 2026-11-29.
LAPTOP = {"viewport": {"width": 1280, "height": 720}}

#: A share sheet that only remembers what it was given: a test cannot open the device's own.
SHARE_SHEET = """
window.shared = [];
Object.defineProperty(navigator, "canShare", {
  configurable: true,
  value: (data) => Boolean(data && data.files && data.files.length),
});
Object.defineProperty(navigator, "share", {
  configurable: true,
  value: (data) => {
    if (window.shareFails) {
      return Promise.reject(new DOMException("Refused", "NotAllowedError"));
    }
    window.shared.push(data.files.map((file) => [file.name, file.type, file.size > 0]));
    if (window.shareOpensSlowly) {
      document.documentElement.dataset.share = "opening";
      return new Promise((opened) => {
        window.openShare = opened;
      });
    }
    return Promise.resolve();
  },
});
"""


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args, browser_name, playwright, live_server):
    """Safari's engine as an owner's iPhone, Chrome's as the office laptop
    (docs/DESIGN.md, Devices), in India's time, at the test server's address."""
    device = playwright.devices["iPhone 17"] if browser_name == "webkit" else LAPTOP
    return {
        **browser_context_args,
        **device,
        "base_url": live_server.url,
        "locale": "en-IN",
        "timezone_id": "Asia/Kolkata",
    }


@pytest.fixture
def sign_in(live_server):
    """Signs a browser in as a login, as a device that typed its code: a session saved by
    the real store, whose key becomes the browser's session cookie (SIGN-62)."""

    def into(context, user):
        device = signed_in_device(user)
        context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": device.session_key,
                    "url": live_server.url,
                }
            ]
        )
        return device

    return into


@pytest.fixture
def share_sheet(page):
    """Gives the page a share sheet that remembers each file in window.shared, as its name, its
    kind and whether it holds anything (PRINT-8). With window.shareFails it refuses, and with
    window.shareOpensSlowly it marks the page as data-share="opening" and waits for
    window.openShare(), as Windows' own list takes a moment.
    On a phone a page that offers Share asks for its PDF as it opens, so a test there waits for
    the last one it opened before it ends: else the server may still be making it while the
    tables are emptied."""
    page.add_init_script(SHARE_SHEET)


@pytest.fixture
def send_twice():
    """Sends a form with its button, then tries again while the first send is still on its
    way, as on a slow network: every send to the address is held until the end. The busy
    button lets only the first one go (SIGN-14).

    Measured on 2026-12-01 (Playwright 1.65.2):
    - Two taps at one instant prove nothing: the browser merges them into one send.
    - While a send is held, Playwright finds nothing on the page, and Chrome's engine
      crashes when asked about it. So the second tries use only the keyboard and the mouse.
    - The first send is Enter on the button: in Safari's engine a tap takes the focus away
      from it, and the second Enter would then miss it.
    - The second tries are Enter, which only busy.js stops, and a tap where the button is,
      which its CSS lets pass through. Without the busy button, each sends once more."""

    def twice(page, button, address):
        held = []

        def hold(route):
            if route.request.method == "POST":
                held.append(route)
            else:
                route.continue_()

        page.route(address, hold)
        box = button.bounding_box()
        button.focus()
        with page.expect_request(lambda request: request.method == "POST"):
            page.keyboard.press("Enter")
        page.keyboard.press("Enter")
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        # A second send would show at once. Wait a second, to be sure none came.
        page.wait_for_timeout(1000)
        if len(held) != 1:
            # Dropped, so none reaches the server after the test has ended. The browser
            # itself may have given up the first one already.
            for route in held:
                with contextlib.suppress(PlaywrightError):
                    route.abort()
            if not held:
                pytest.fail(f"No send to {address} was held: check the address")
            pytest.fail(f"{len(held)} sends: the busy button let a second send go")
        # Let the one send go before the route is removed: removing it lets a held send go
        # by itself.
        held[0].continue_()
        page.unroute(address)

    return twice


@pytest.fixture
def browser_asked(page):
    """What the browser itself asks while the page is open, like before a page is left with
    something typed, each answered with stay."""
    asked = []

    def stay(dialog):
        asked.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", stay)
    return asked


@pytest.fixture
def workshop():
    return WorkshopFactory()


@pytest.fixture
def owner(workshop):
    return MembershipFactory(owner=True, workshop=workshop).user


@pytest.fixture
def office(workshop):
    return MembershipFactory(workshop=workshop, role=Role.OFFICE).user


@pytest.fixture
def floor(workshop):
    return MembershipFactory(workshop=workshop, role=Role.FLOOR).user


@pytest.fixture
def phone(browser, browser_name, browser_context_args, playwright, sign_in, office):
    """A page on a phone's touch screen, signed in, in either engine."""
    device = playwright.devices["iPhone 17" if browser_name == "webkit" else "Pixel 7"]
    context = browser.new_context(**browser_context_args | device)
    sign_in(context, office)
    yield context.new_page()
    context.close()
