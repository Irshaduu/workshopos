"""What the browser tests share about an open page: when its own scripts are ready, what it asks the
server while someone types, held on its way, and a row with many boxes, which swipes on a phone
(docs/DESIGN.md). A phone's own page is the `phone` fixture, in conftest.py."""

from contextlib import contextmanager

import pytest


def ready(page):
    """Waits until the page's own script and htmx are there, as they are long before a person types.
    htmx sets a page up in the moment after it has loaded."""
    page.wait_for_load_state()
    page.locator("[data-htmx-powered]").first.wait_for(state="attached")


@contextmanager
def on_its_way(page, address):
    """Holds what the page itself asks at an address while the block runs, as on a slow network, and
    waits for the first one at `wait()`. Then each goes on, in its order."""
    held = []
    page.route(address, lambda route: held.append(route))

    def wait():
        # Playwright hands over a held ask only while it is waiting.
        for _ in range(100):
            if held:
                return
            page.wait_for_timeout(50)
        pytest.fail(f"Nothing was asked at {address}")

    yield wait
    for route in held:
        route.continue_()
    page.unroute(address)


def comes_whole_into_its_row(part):
    """Whether this part of a row shows whole beside the pinned number, with nothing cut, once every
    move of the row is over: ours, and the engine's own that may come after it."""
    part.page.wait_for_timeout(1100)
    return is_whole_in_its_row(part)


def is_whole_in_its_row(part):
    """Whether this part of a row shows whole beside the pinned number, with nothing cut."""
    return part.evaluate(
        """part => {
            const rows = part.closest(".long__scroll").getBoundingClientRect();
            const number = part.closest(".long__row").querySelector(".long__index").offsetWidth;
            const box = part.getBoundingClientRect();
            return box.left >= rows.left + number - 1 && box.right <= rows.right + 1;
        }"""
    )
