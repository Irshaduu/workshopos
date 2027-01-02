"""Settings in a real browser (docs/rules/parts.md): the line under the markup follows what is
typed, and why is asked only of a change (PART-32, PART-37), with no script too. The rules
themselves are tested at the service."""

import pytest
from django.urls import reverse
from live_page import ready
from playwright.sync_api import expect

from apps.audit.models import Change
from apps.jobs.models import JobsSettings
from apps.jobs.tests.factories import JobsSettingsFactory

WHY = "Why does it change?"


@pytest.fixture
def boxes():
    """The markup's box, its line, and the box for why, on a page that is open."""
    return lambda page: (
        page.get_by_label("Spare parts markup"),
        page.locator("#markup-says"),
        page.get_by_label(WHY),
    )


def test_part_32_37_the_line_follows_the_number_and_only_a_change_asks_why(
    page, sign_in, owner, workshop, boxes
):
    sign_in(page.context, owner)
    page.goto(reverse("jobs:workshop_settings"))
    ready(page)
    markup, line, why = boxes(page)
    expect(line).to_have_text("Nothing is filled: each customer price is typed, like the MRP.")

    # The first number asks nothing.
    markup.press_sequentially("40")
    expect(line).to_have_text("At 40%, a part bought at 1,000 is priced 1,400.")
    expect(why).to_be_hidden()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("The markup is 40% from now on. No saved price moved.")).to_be_visible()

    # Another one does, as soon as it is typed, and the saved one again does not.
    ready(page)
    markup.fill("35")
    expect(line).to_have_text("At 35%, a part bought at 1,000 is priced 1,350.")
    expect(why).to_be_visible()
    markup.fill("40")
    expect(why).to_be_hidden()
    markup.fill("12.5")
    expect(line).to_have_text("Type a whole number from 0 to 999, like 40.")
    expect(why).to_be_hidden()

    markup.fill("35")
    expect(why).to_be_visible()
    why.fill("Customers compare prices")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("The markup is 35% from now on. No saved price moved.")).to_be_visible()
    assert JobsSettings.objects.get(workshop=workshop).spare_markup == 35
    assert Change.objects.get(workshop=workshop).reason == "Customers compare prices"


def test_part_37_with_no_script_a_change_is_asked_why_by_the_answer(
    browser, browser_context_args, sign_in, owner, workshop, boxes
):
    JobsSettingsFactory(workshop=workshop, spare_markup=40)
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        sign_in(context, owner)
        page = context.new_page()
        page.goto(reverse("jobs:workshop_settings"))
        markup, line, why = boxes(page)
        expect(line).to_have_text("At 40%, a part bought at 1,000 is priced 1,400.")

        markup.fill("35")
        expect(why).to_be_hidden()
        page.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Type why it changes.")).to_be_visible()
        expect(line).to_have_text("At 35%, a part bought at 1,000 is priced 1,350.")
        why.fill("Customers compare prices")
        page.get_by_role("button", name="Save").click()

        expect(page.get_by_text("The markup is 35% from now on.")).to_be_visible()
        assert JobsSettings.objects.get(workshop=workshop).spare_markup == 35
    finally:
        context.close()
