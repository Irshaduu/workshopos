"""The stand-in speed limit (docs/DESIGN.md, Measured, not guessed), on the new job card's
page: of the pages whose size does not grow with the data, it loads the most script and
style, htmx and its own (ADR-0031). The live board loads htmx too (BOARD-32), but its size
grows with its cars. Floor's page is the lighter one: who prices the work has an amount on each
job, in rows that swipe on a phone, and sums that follow what is typed (JOB-73 to JOB-76).

Its size is checked in CI. Its time on a slow phone is measured on the laptop at the end of
each phase, and written in docs/DESIGN.md: CI's machines vary, so a time there means little.
"""

import os
import statistics

import pytest
from django.urls import reverse

from apps.staff.tests.factories import StaffMemberFactory

#: The limit of each page, in bytes and in files: the size when it was last set, plus a quarter,
#: rounded up to 10 KB, and its files plus 2. A change that passes it makes the page lighter, or
#: raises the limit and says why in its pull request (CONTRIBUTING.md, Tests).
LIMITS = {"floor": (350_000, 18), "office": (430_000, 24)}

#: Lighthouse's phone (core/config/constants.js), and its Slow 4G as Chrome applies it
#: (docs/throttling.md: 562.5 ms, 1,474.56 Kbps down, 675 Kbps up), with a CPU 4 times
#: slower.
SLOW_PHONE = {
    "viewport": {"width": 412, "height": 823},
    "device_scale_factor": 1.75,
    "is_mobile": True,
    "has_touch": True,
}
SLOW_4G = {
    "offline": False,
    "latency": 562.5,
    "downloadThroughput": 1474.56 * 1024 / 8,
    "uploadThroughput": 675 * 1024 / 8,
}
SLOWER_CPU = 4


@pytest.fixture
def staff(workshop):
    """A workshop's staff, about as many as a real one has, for the mechanic's list."""
    return StaffMemberFactory.create_batch(7, workshop=workshop)


@pytest.mark.only_browser("chromium")
@pytest.mark.parametrize("who", LIMITS)
def test_the_new_job_card_page_stays_inside_its_size_limit(page, sign_in, request, staff, who):
    sign_in(page.context, request.getfixturevalue(who))
    finished, failed = [], []
    page.on("requestfinished", lambda request: finished.append(request))
    page.on("requestfailed", lambda request: failed.append(request.url))
    page.goto(reverse("jobs:new"), wait_until="networkidle")

    # Each file as the browser got it from the test server, which does not compress: how
    # files are compressed is decided with static files (Phase 7).
    files = [(request.url, request.sizes()["responseBodySize"]) for request in finished]
    listing = "\n".join(f"{size:>8} {url}" for url, size in files)
    assert not failed, f"Not loaded: {failed}"
    assert all(request.response().status == 200 for request in finished), listing
    size = sum(size for _, size in files)
    most_bytes, most_files = LIMITS[who]
    assert len(files) <= most_files, f"{len(files)} files, the limit is {most_files}:\n{listing}"
    assert size <= most_bytes, f"{size} bytes, the limit is {most_bytes}:\n{listing}"


@pytest.mark.only_browser("chromium")
@pytest.mark.skipif("CI" in os.environ, reason="measured on the laptop: CI's machines vary")
@pytest.mark.parametrize("who", LIMITS)
def test_the_new_job_card_page_on_a_slow_phone(
    browser, live_server, sign_in, request, staff, capsys, who
):
    """The time until the page has loaded, nothing kept from before, the middle of 3 loads."""
    times = []
    for _ in range(3):
        context = browser.new_context(**SLOW_PHONE, base_url=live_server.url)
        try:
            sign_in(context, request.getfixturevalue(who))
            page = context.new_page()
            chrome = context.new_cdp_session(page)
            chrome.send("Network.enable")
            chrome.send("Network.emulateNetworkConditions", SLOW_4G)
            chrome.send("Emulation.setCPUThrottlingRate", {"rate": SLOWER_CPU})
            page.goto(reverse("jobs:new"))
            # The load event's end is written only after its handlers have run.
            loaded = "performance.getEntriesByType('navigation')[0].loadEventEnd"
            page.wait_for_function(f"{loaded} > 0")
            times.append(page.evaluate(loaded))
        finally:
            context.close()
    loads = ", ".join(f"{time / 1000:.2f}" for time in sorted(times))
    with capsys.disabled():
        print(
            f"\nThe new job card page on a slow phone, {who}: {statistics.median(times) / 1000:.1f}"
            f" seconds (the middle of {loads})"
        )
