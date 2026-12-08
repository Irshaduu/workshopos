"""A new job card, in a real browser (docs/rules/job-card.md, docs/rules/known-plate.md):
the known plate's fill, and the form that is sent once."""

import re
from urllib.parse import parse_qs

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.tests.factories import JobCardFactory
from apps.vehicles.models import Colour
from apps.vehicles.tests.factories import (
    CarBrandFactory,
    CarFactory,
    CarModelFactory,
    CustomerFactory,
)

VIN = "WBA8E9C50GK123456"


def lookups():
    """Every lookup of a typed plate, whatever plate it asks about."""
    return re.compile(re.escape(reverse("jobs:known_plate")))


def test_known_4_5_a_known_plate_fills_a_new_card_and_a_plate_not_known_takes_it_back(
    page, sign_in, floor, workshop
):
    brand = CarBrandFactory(workshop=workshop, name="BMW")
    CarFactory(
        workshop=workshop,
        plate="KL07AB1234",
        car_model=CarModelFactory(workshop=workshop, brand=brand, name="X5"),
        chassis_code="G05",
        vin=VIN,
        colour=Colour.BLACK,
    )
    sign_in(page.context, floor)
    page.goto(reverse("jobs:new"))
    plate = page.get_by_label("Plate Number")
    swatch = page.locator("#job-swatch")

    # Leaving the plate box asks the server what the workshop knows (KNOWN-4).
    plate.fill("KL07AB1234")
    plate.press("Tab")
    expect(page.get_by_label("Car Brand")).to_have_value("BMW")
    expect(page.get_by_label("Car Model")).to_have_value("X5")
    expect(page.get_by_label("Chassis Code")).to_have_value("G05")
    expect(page.get_by_label("VIN")).to_have_value(VIN)
    expect(page.locator('input[name="colour"][value="black"]')).to_be_checked()
    expect(swatch).to_have_attribute("aria-label", "Car colour: Black")

    # A plate it does not know takes back what the fill wrote, the colour too, which only
    # a browser shows: a list of choices ignores an empty value (KNOWN-5).
    plate.fill("KL07ZZ9999")
    plate.press("Tab")
    expect(page.get_by_label("Car Brand")).to_have_value("")
    expect(page.get_by_label("Car Model")).to_have_value("")
    expect(page.get_by_label("Chassis Code")).to_have_value("")
    expect(page.get_by_label("VIN")).to_have_value("")
    expect(page.locator('input[name="colour"][value=""]')).to_be_checked()
    expect(page.locator('input[name="colour"][value="black"]')).not_to_be_checked()
    expect(swatch).to_have_attribute("aria-label", "Car colour: Not set")


def test_known_5_7_9_a_corrected_plate_whose_lookup_fails_keeps_nothing_of_the_first_car(
    page, sign_in, office, workshop
):
    brand = CarBrandFactory(workshop=workshop, name="BMW")
    first = CarFactory(
        workshop=workshop,
        plate="KL07AB1234",
        car_model=CarModelFactory(workshop=workshop, brand=brand, name="X5"),
        chassis_code="G05",
        vin=VIN,
        colour=Colour.BLACK,
    )
    # Its open card gives the plate a line, and that card's customer is offered (KNOWN-7,
    # KNOWN-9).
    customer = CustomerFactory(workshop=workshop)
    JobCardFactory(workshop=workshop, car=first, customer=customer)
    sign_in(page.context, office)
    page.goto(reverse("jobs:new"))
    plate = page.get_by_label("Plate Number")
    holder = page.locator("#known-plate")
    use_last = page.get_by_role("button", name="Use last visit")

    # A box typed by hand is never touched (KNOWN-5).
    page.get_by_label("Chassis Code").fill("F15")
    plate.fill("KL07AB1234")
    plate.press("Tab")
    expect(page.get_by_label("Car Model")).to_have_value("X5")
    expect(holder).to_contain_text("This car has an open job card")
    use_last.click()
    expect(page.get_by_label("Customer Name")).to_have_value(customer.name)
    expect(page.get_by_label("Contact Number")).to_have_value(customer.contact_number)

    # The plate was a slip, and the lookup for the right one never reaches the server, as on
    # a dropped connection. What the fill wrote goes, with the line, the offer and the
    # customer Use last visit copied, and what was typed stays (KNOWN-5, KNOWN-7).
    page.route(lookups(), lambda route: route.abort())
    plate.fill("KL07AB1243")
    with page.expect_event("requestfailed", lambda request: lookups().search(request.url)):
        plate.press("Tab")
    expect(page.get_by_label("Car Brand")).to_have_value("")
    expect(page.get_by_label("Car Model")).to_have_value("")
    expect(page.get_by_label("VIN")).to_have_value("")
    expect(page.locator('input[name="colour"][value=""]')).to_be_checked()
    expect(page.get_by_label("Chassis Code")).to_have_value("F15")
    expect(holder).to_be_empty()
    expect(page.get_by_label("Customer Name")).to_have_value("")
    expect(page.get_by_label("Contact Number")).to_have_value("")
    expect(use_last).to_be_hidden()
    expect(page.get_by_label("Customer Name")).not_to_have_attribute("placeholder", customer.name)


@pytest.mark.parametrize("save", ["tap", "enter"])
def test_known_5_a_save_tapped_before_the_answer_waits_for_the_right_cars_details(
    page, sign_in, floor, workshop, save
):
    brand = CarBrandFactory(workshop=workshop, name="BMW")
    CarFactory(
        workshop=workshop,
        plate="KL07AB1234",
        car_model=CarModelFactory(workshop=workshop, brand=brand, name="X5"),
        chassis_code="G05",
        colour=Colour.BLACK,
    )
    CarFactory(
        workshop=workshop,
        plate="KL07AB1243",
        car_model=CarModelFactory(workshop=workshop, brand=brand, name="520d"),
        chassis_code="G30",
        colour=Colour.WHITE,
    )
    sign_in(page.context, floor)
    page.goto(reverse("jobs:new"))
    plate = page.get_by_label("Plate Number")
    plate.fill("KL07AB1234")
    plate.press("Tab")
    expect(page.get_by_label("Car Model")).to_have_value("X5")

    # The plate is corrected, and the card is saved at once, with a tap or Enter, while the
    # lookup for the right plate is still on its way, as on a slow network. Both cars are BMWs
    # with no VIN, so a save with the first car's boxes would write its model, chassis code
    # and colour on the second car with no question (KNOWN-10, JOB-14). The plate's change
    # takes them back first, so the brand and the model are empty, and the browser sends
    # nothing until they are filled (KNOWN-5).
    held = []
    saves = []
    lookup = lookups()
    page.route(lookup, lambda route: held.append(route))
    page.on("request", lambda request: request.method == "POST" and saves.append(request))
    plate.fill("KL07AB1243")
    with page.expect_request(lookup):
        if save == "tap":
            page.get_by_role("button", name="Save Job Card").click()
        else:
            plate.press("Enter")
    expect(page.get_by_label("Car Brand")).to_have_value("")
    expect(page.get_by_label("Car Model")).to_have_value("")
    expect(page.get_by_label("Chassis Code")).to_have_value("")

    # The answer comes and fills the right car's details. Only then does a save go. Playwright
    # hands over the held lookup only while it is waiting, so wait for it first.
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held, "The lookup was never held"
    held[0].continue_()
    expect(page.get_by_label("Car Model")).to_have_value("520d")
    assert not saves, "A save went before the answer came"
    page.unroute(lookup)
    with page.expect_request(lambda request: request.method == "POST") as sending:
        page.get_by_role("button", name="Save Job Card").click()
    sent = parse_qs(sending.value.post_data)
    assert [sent[box] for box in ("plate", "brand", "car_model", "chassis_code", "colour")] == [
        ["KL07AB1243"],
        ["BMW"],
        ["520d"],
        ["G30"],
        ["white"],
    ]
    expect(page).to_have_title(re.compile(r"^JC-0001 "))


def test_job_42_sign_14_a_second_tap_or_enter_while_saving_sends_nothing_more(
    page, sign_in, floor, send_twice
):
    sign_in(page.context, floor)
    page.goto(reverse("jobs:new"))
    page.get_by_label("Plate Number").fill("KL07CD5678")
    page.get_by_label("Car Brand").fill("Audi")
    page.get_by_label("Car Model").fill("Q7")

    # The busy button stops a second send in the browser, before the server's own guard is
    # needed (SIGN-14, JOB-42). Then the one send saves the card, with its number.
    send_twice(page, page.get_by_role("button", name="Save Job Card"), "**/job-cards/new/*/")
    expect(page).to_have_title(re.compile(r"^JC-0001 "))
