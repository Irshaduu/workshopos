"""The Completed list in a real browser (docs/rules/completed-list.md): Mark Completed from a
board card's menu (COMPLETED-8, COMPLETED-10), Undo Completion's card over the list, filled by
the list's script for the car whose row was tapped (COMPLETED-15, COMPLETED-17), and the
search as it is typed (COMPLETED-25). The rules themselves are tested at their services."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.models import JobCardStatus, StepKind
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory
from apps.vehicles.tests.factories import CarBrandFactory, CarFactory, CarModelFactory

#: The list's own address, with no search: the server's address and then only "/completed/".
THE_LIST = re.compile(r"^https?://[^/]+/completed/$")
VOLVO_FOUND = re.compile(r"^https?://[^/]+/completed/\?search=xc90$")


def a_volvo(workshop, status=JobCardStatus.OPEN):
    """A job card for a Volvo XC90, KL00AH0008; a completed one has its Completed step."""
    brand = CarBrandFactory(workshop=workshop, name="Volvo")
    model = CarModelFactory(workshop=workshop, brand=brand, name="XC90")
    car = CarFactory(workshop=workshop, plate="KL00AH0008", car_model=model)
    card = JobCardFactory(workshop=workshop, car=car, status=status)
    if status == JobCardStatus.COMPLETED:
        JobCardStepFactory(workshop=workshop, job_card=card, kind=StepKind.COMPLETED)
    return card


def another_completed(workshop):
    card = JobCardFactory(workshop=workshop, status=JobCardStatus.COMPLETED)
    JobCardStepFactory(workshop=workshop, job_card=card, kind=StepKind.COMPLETED)
    return card


def menu_of(page):
    return page.get_by_label("Actions for Volvo XC90, KL00AH0008")


def test_completed_8_mark_completed_takes_the_car_off_the_board(page, sign_in, floor, workshop):
    a_volvo(workshop)
    sign_in(page.context, floor)
    page.goto(reverse("jobs:live_board"))

    menu_of(page).click()
    page.get_by_role("button", name="Mark Completed").click()

    expect(page.get_by_text("KL00AH0008 marked completed.")).to_be_visible()
    expect(page.locator(".board-card")).to_have_count(0)
    expect(page.get_by_text("No cars in the workshop")).to_be_visible()


def test_completed_15_undo_asks_on_a_card_over_the_list_then_moves_the_car_back(
    page, sign_in, office, workshop
):
    a_volvo(workshop, status=JobCardStatus.COMPLETED)
    another_completed(workshop)
    sign_in(page.context, office)
    page.goto(reverse("jobs:completed_list"))
    volvo = page.locator(".completed-card", has_text="KL00AH0008")
    card = page.get_by_role("dialog", name="Back onto the floor?")

    # Keep completed only closes the card, with a script, and the list stays as it was.
    menu_of(page).click()
    volvo.get_by_role("link", name="Undo Completion").click()
    expect(card).to_be_visible()
    assert card.evaluate("dialog => dialog.matches(':modal')")
    card.get_by_role("link", name="Keep completed").click()
    expect(card).to_be_hidden()
    expect(page).to_have_url(THE_LIST)

    # The script fills the card for the car whose row was tapped.
    menu_of(page).click()
    volvo.get_by_role("link", name="Undo Completion").click()
    expect(card).to_contain_text("Volvo XC90, KL00AH0008 goes back on the live board")
    expect(page).to_have_url(THE_LIST)
    card.get_by_role("button", name="Move it back").click()

    expect(page.get_by_text("KL00AH0008 moved back to the workshop floor.")).to_be_visible()
    expect(page).to_have_url(THE_LIST)
    expect(page.locator(".completed-card")).to_have_count(1)
    expect(page.locator(".completed-card")).not_to_contain_text("KL00AH0008")


def test_completed_25_the_search_finds_as_it_is_typed_with_no_page_load(
    page, sign_in, owner, workshop
):
    """Typing finds the car in place: no page load, Back gets no new step, the box keeps the
    cursor, and the status line says it. An emptied box brings the whole list back."""
    a_volvo(workshop, status=JobCardStatus.COMPLETED)
    another_completed(workshop)
    sign_in(page.context, owner)
    page.goto(reverse("jobs:completed_list"))
    cards = page.locator(".completed-card")
    expect(cards).to_have_count(2)
    line = page.locator("#completed-found")
    page.evaluate("window.kept = true")
    steps = page.evaluate("history.length")

    box = page.get_by_role("searchbox", name="Search the completed cars")
    box.press_sequentially("xc90")

    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("KL00AH0008")
    expect(line).to_have_text("1 car found")
    expect(page).to_have_url(VOLVO_FOUND)
    assert page.evaluate("window.kept === true")
    assert page.evaluate("history.length") == steps
    expect(box).to_be_focused()

    box.fill("")
    expect(cards).to_have_count(2)
    expect(page).to_have_url(THE_LIST)
    expect(line).to_have_text("")
