"""The Follow-up list in a real browser (docs/rules/follow-up.md): Not coming back asks on the
card over the list, filled by the shared question script for the car whose row was tapped
(FOLLOW-10). The rules themselves are tested at their services; the list's page wiring, in
apps/jobs/tests/test_follow_up_pages.py."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.models import JobCardStatus, StepKind
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory, JobLineFactory
from apps.vehicles.tests.factories import CarBrandFactory, CarFactory, CarModelFactory

#: The list's own address, with no search: the server's address and then only "/follow-up/".
THE_LIST = re.compile(r"^https?://[^/]+/follow-up/$")


def a_visit_left_undone(workshop, plate, brand, model):
    """A visit of a car that ended No charge with a job not done, so the car is on the list."""
    brand = CarBrandFactory(workshop=workshop, name=brand)
    car_model = CarModelFactory(workshop=workshop, brand=brand, name=model)
    car = CarFactory(workshop=workshop, plate=plate, car_model=car_model)
    card = JobCardFactory(workshop=workshop, car=car, status=JobCardStatus.NO_CHARGE)
    JobCardStepFactory(
        workshop=workshop, job_card=card, kind=StepKind.NO_CHARGE, reason="Free check"
    )
    JobLineFactory(workshop=workshop, job_card=card, text="Coolant hose change")
    return card


def test_follow_10_not_coming_back_asks_for_the_row_tapped_then_takes_it_off(
    page, sign_in, office, workshop
):
    a_visit_left_undone(workshop, "KL00BD0003", "Porsche", "Cayenne")
    a_visit_left_undone(workshop, "KL00BD0008", "BMW", "X5")
    sign_in(page.context, office)
    page.goto(reverse("jobs:follow_up_list"))
    bmw = page.locator(".follow-card", has_text="KL00BD0008")
    card = page.get_by_role("dialog", name="Not coming back?")

    # Keep on the list only closes the card, with a script, and the list stays as it was.
    page.get_by_label("Actions for BMW X5, KL00BD0008").click()
    bmw.get_by_role("link", name="Not coming back").click()
    expect(card).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    card.get_by_role("link", name="Keep on the list").click()
    expect(card).to_be_hidden()
    expect(page).to_have_url(THE_LIST)

    # The script fills the card for the car whose row was tapped, never the other one.
    page.get_by_label("Actions for BMW X5, KL00BD0008").click()
    bmw.get_by_role("link", name="Not coming back").click()
    expect(card).to_contain_text("BMW X5, KL00BD0008 leaves this list for good.")
    expect(card).not_to_contain_text("KL00BD0003")
    card.get_by_role("button", name="Not coming back").click()

    expect(page.get_by_text("KL00BD0008 is off the Follow-up list.")).to_be_visible()
    expect(page).to_have_url(THE_LIST)
    expect(page.locator(".follow-card")).to_have_count(1)
    expect(page.locator(".follow-card")).to_contain_text("KL00BD0003")
