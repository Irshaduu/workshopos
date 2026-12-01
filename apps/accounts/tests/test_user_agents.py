"""A device's system and browser, from its user agent (apps/accounts/selectors.py, SIGN-62).

Real user agents, as each browser sends them in 2026: Chrome and Edge send their
reduced ones (Android 10 and a K for every phone, Windows NT 10.0 for every
Windows).
"""

import pytest

from apps.accounts.models import Browser, DeviceSystem
from apps.accounts.selectors import device_of

CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) "
)
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "

AGENTS = [
    (
        CHROME_ANDROID + "Chrome/131.0.0.0 Mobile Safari/537.36",
        DeviceSystem.ANDROID_PHONE,
        Browser.CHROME,
    ),
    (
        CHROME_ANDROID + "Chrome/131.0.0.0 Safari/537.36",
        DeviceSystem.ANDROID_TABLET,
        Browser.CHROME,
    ),
    (
        "Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 (KHTML, like Gecko) "
        "SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36",
        DeviceSystem.ANDROID_PHONE,
        Browser.SAMSUNG,
    ),
    (
        "Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) "
        "SamsungBrowser/26.0 Chrome/122.0.0.0 Safari/537.36",
        DeviceSystem.ANDROID_TABLET,
        Browser.SAMSUNG,
    ),
    (
        CHROME_ANDROID + "Chrome/131.0.0.0 Mobile Safari/537.36 EdgA/131.0.0.0",
        DeviceSystem.ANDROID_PHONE,
        Browser.EDGE,
    ),
    # A big tablet that asks for desktop sites says Linux (Chrome's blog).
    (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36",
        DeviceSystem.TABLET_OR_LINUX,
        Browser.CHROME,
    ),
    (
        IPHONE + "Version/18.1 Mobile/15E148 Safari/604.1",
        DeviceSystem.IPHONE,
        Browser.SAFARI,
    ),
    (
        IPHONE + "CriOS/131.0.6778.73 Mobile/15E148 Safari/604.1",
        DeviceSystem.IPHONE,
        Browser.CHROME,
    ),
    # An app added to the Home Screen names no browser.
    (IPHONE + "Mobile/15E148", DeviceSystem.IPHONE, Browser.SAFARI),
    (
        "Mozilla/5.0 (iPad; CPU OS 17_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.7 Mobile/15E148 Safari/604.1",
        DeviceSystem.IPAD,
        Browser.SAFARI,
    ),
    # An iPad's Safari asks for desktop sites, and says it is a Mac.
    (
        MAC + "605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
        DeviceSystem.IPAD_OR_MAC,
        Browser.SAFARI,
    ),
    (
        MAC + "605.1.15 (KHTML, like Gecko) CriOS/131.0.6778.73 Mobile/15E148 Safari/604.1",
        DeviceSystem.IPAD,
        Browser.CHROME,
    ),
    (
        MAC + "537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        DeviceSystem.MAC,
        Browser.CHROME,
    ),
    (
        WINDOWS + "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
        DeviceSystem.WINDOWS,
        Browser.EDGE,
    ),
    (WINDOWS + "Chrome/131.0.0.0 Safari/537.36", DeviceSystem.WINDOWS, Browser.CHROME),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
        DeviceSystem.WINDOWS,
        Browser.FIREFOX,
    ),
    (
        WINDOWS + "Chrome/131.0.0.0 Safari/537.36 OPR/115.0.0.0",
        DeviceSystem.WINDOWS,
        Browser.OPERA,
    ),
    (
        "Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36",
        DeviceSystem.CHROMEBOOK,
        Browser.CHROME,
    ),
    ("", DeviceSystem.OTHER, Browser.OTHER),
    ("curl/8.9.1", DeviceSystem.OTHER, Browser.OTHER),
]


@pytest.mark.parametrize(("agent", "system", "browser"), AGENTS)
def test_sign_62_a_device_is_named_by_its_system_and_browser(agent, system, browser):
    assert device_of(agent) == (system, browser)


def test_sign_62_no_user_agent_at_all_is_another_device():
    assert device_of(None) == (DeviceSystem.OTHER, Browser.OTHER)
