"""A new job card, in a real browser (docs/rules/job-card.md, docs/rules/known-plate.md):
the known plate's fill, and the form that is sent once."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.vehicles.models import Colour
from apps.vehicles.tests.factories import CarBrandFactory, CarFactory, CarModelFactory

VIN = "WBA8E9C50GK123456"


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
