"""A job card, in a real browser (docs/rules/job-card.md, docs/rules/known-plate.md): the known
plate's fill, Copy beside the VIN (JOB-66), the form that is sent once, and the card's menu in
its head (JOB-65): whole on the page, Cancel job card's card over it, Mark Completed and Bill
sending what was typed (COMPLETED-12, JOB-72), the question before something typed is left (JOB-47),
Enter, which only saves, a tick on the open row, which opens no new row (JOB-35, JOB-68), and No
charge asking on its card over the page (NOCHARGE-3, NOCHARGE-5)."""

import re
from urllib.parse import parse_qs

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.models import JobCard, JobCardStatus, StepKind
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory, JobLineFactory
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

    # Leaving the plate box asks the server what the workshop knows (KNOWN-4). The VIN it
    # writes brings Copy, as typing would (JOB-66).
    plate.fill("KL07AB1234")
    plate.press("Tab")
    expect(page.get_by_label("Car Brand")).to_have_value("BMW")
    expect(page.get_by_label("Car Model")).to_have_value("X5")
    expect(page.get_by_label("Chassis Code")).to_have_value("G05")
    expect(page.get_by_label("VIN")).to_have_value(VIN)
    expect(page.get_by_role("button", name="Copy", exact=True)).to_be_visible()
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
    expect(page.get_by_role("button", name="Copy", exact=True)).to_be_hidden()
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


#: Keeps what the page gives the clipboard, so both engines can show it, and refuses when told
#: to, as a browser may. Only Chrome's engine lets a test read the clipboard itself.
CLIPBOARD = """
const write = navigator.clipboard.writeText.bind(navigator.clipboard);
window.refuseCopy = false;
navigator.clipboard.writeText = (text) => {
  if (window.refuseCopy) {
    return Promise.reject(new DOMException("Refused by the test", "NotAllowedError"));
  }
  window.copiedVin = text;
  return write(text);
};
"""


def test_job_66_copy_puts_a_vin_typed_in_groups_on_the_clipboard_whole(
    page, sign_in, floor, workshop, browser_name
):
    card = JobCardFactory(workshop=workshop, car__vin="")
    if browser_name == "chromium":
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.add_init_script(CLIPBOARD)
    sign_in(page.context, floor)
    page.goto(reverse("jobs:edit", args=[card.pk]))
    box = page.get_by_label("VIN")
    copy = page.get_by_role("button", name="Copy", exact=True)
    not_copied = page.get_by_text("The VIN was not copied. Select it and copy it.")

    # Nothing to copy, so no Copy, until a VIN is typed.
    expect(copy).to_be_hidden()
    box.fill("wba 8e9c-50gk 123456")
    expect(copy).to_be_visible()

    # It copies the 17 characters as they will be saved, says Copied, and a screen reader
    # hears it.
    copy.click()
    expect(page.get_by_role("button", name="Copied", exact=True)).to_be_visible()
    expect(page.locator("#job-vin-copied")).to_have_text("VIN copied.")
    assert page.evaluate("window.copiedVin") == VIN
    if browser_name == "chromium":
        assert page.evaluate("navigator.clipboard.readText()") == VIN

    # A browser that refuses says so where everyone sees it, until the box changes.
    page.evaluate("window.refuseCopy = true")
    page.get_by_role("button", name="Copied", exact=True).click()
    expect(not_copied).to_be_visible()
    expect(copy).to_be_visible()
    box.press("End")
    box.press_sequentially("7")
    expect(not_copied).to_be_hidden()

    # An empty box has nothing to copy.
    box.fill("")
    expect(copy).to_be_hidden()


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


# The card's menu (JOB-65, COMPLETED-12).

#: The menu row a tap at this point of the page lands on, by its words, or None.
ROW_HIT = """([x, y]) => document.elementFromPoint(x, y)?.closest(".card-menu__item")
  ?.textContent.trim() ?? null"""


def test_job_65_completed_12_the_menu_shows_whole_and_mark_completed_sends_what_was_typed(
    page, sign_in, office, workshop, browser_asked
):
    card = JobCardFactory(workshop=workshop)
    sign_in(page.context, office)
    page.goto(reverse("jobs:edit", args=[card.pk]))
    page.locator('[name="job_lines-0-text"]').fill("Brake pads replaced")

    # Each row shows whole, inside the screen, and a tap on it lands on it: the pinned head
    # cuts nothing off, and nothing covers the menu.
    menu = page.get_by_label(f"Actions for {card.car.name}, {card.plate}")
    menu.click()
    width = page.viewport_size["width"]
    for role, name in [
        ("button", "Mark Completed"),
        # A button while something is not saved, so it saves that first (JOB-72).
        ("button", "Bill"),
        # The card comes to 0, so No charge is a row too (NOCHARGE-3).
        ("link", "No charge"),
        ("link", "Cancel job card"),
    ]:
        row = page.get_by_role(role, name=name, exact=True)
        expect(row).to_be_visible()
        box = row.bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= width, (name, box, width)
        middle = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
        assert page.evaluate(ROW_HIT, middle) == name

    # Cancel job card asks on a card over the page, with no trip to another page, so what was
    # typed stays; Keep job card only closes it.
    page.get_by_role("link", name="Cancel job card").click()
    asked = page.get_by_role("dialog", name=f"Cancel {card.number}?")
    expect(asked).to_be_visible()
    expect(page.get_by_role("button", name="Mark Completed")).to_be_hidden()
    asked.get_by_role("link", name="Keep job card").click()
    expect(asked).to_be_hidden()
    expect(page.locator('[name="job_lines-0-text"]')).to_have_value("Brake pads replaced")

    # Mark Completed saves the typed line and completes the card, with no question about
    # leaving the page, then the board.
    menu.click()
    page.get_by_role("button", name="Mark Completed").click()
    expect(page.get_by_text(f"{card.plate} marked completed.")).to_be_visible()
    assert page.url.endswith(reverse("jobs:live_board"))
    assert browser_asked == []
    card = JobCard.objects.get(pk=card.pk)
    assert card.is_completed
    assert card.job_lines.get().text == "Brake pads replaced"


def test_job_72_bill_saves_what_was_typed_first_then_opens_the_bill(
    page, sign_in, office, workshop, browser_asked
):
    card = JobCardFactory(workshop=workshop, labour=3000)
    sign_in(page.context, office)
    edit = reverse("jobs:edit", args=[card.pk])
    page.goto(edit)
    menu = page.get_by_label(f"Actions for {card.car.name}, {card.plate}")

    # With nothing typed Bill is a plain link: nothing is saved.
    menu.click()
    expect(page.get_by_role("button", name="Bill", exact=True)).to_be_hidden()
    page.get_by_role("link", name="Bill", exact=True).click()
    expect(page.get_by_role("heading", name="Bill", level=1)).to_be_visible()
    expect(page.get_by_text(f"{card.plate} updated.")).to_be_hidden()

    page.goto(edit)
    page.get_by_label("Amount of job 1").fill("43000")
    menu.click()
    expect(page.get_by_role("link", name="Bill", exact=True)).to_be_hidden()
    page.get_by_role("button", name="Bill", exact=True).click()

    expect(page.get_by_role("heading", name="Bill", level=1)).to_be_visible()
    expect(page.get_by_text(f"{card.plate} updated.")).to_be_visible()
    assert page.url.endswith(reverse("billing:bill", args=[card.pk]))
    assert browser_asked == []
    assert card.job_lines.get().amount == 43000


# Leaving with something typed and not saved (JOB-47, static/js/leaving.js).


def test_job_47_a_tap_on_a_link_asks_on_our_own_card_and_stay_here_keeps_everything(
    page, sign_in, office, workshop, browser_asked
):
    card = JobCardFactory(workshop=workshop)
    sign_in(page.context, office)
    edit = reverse("jobs:edit", args=[card.pk])
    page.goto(edit)
    asks = page.get_by_role("dialog", name="Not saved yet")
    note = page.locator('[name="job_lines-0-text"]')
    # In the sidebar on a laptop, on the bar on a phone.
    completed = page.locator("a:visible", has_text="Completed").first

    note.fill("Brake pads replaced")
    # The names for it may be there by now, over a phone's tab bar. They go once the box is left.
    note.press("Tab")
    completed.click()
    expect(asks).to_be_visible()
    expect(asks).to_contain_text("If you leave this page, what you typed is lost.")
    # The keyboard is on the safe answer.
    expect(asks.get_by_role("button", name="Stay here")).to_be_focused()
    page.keyboard.press("Enter")
    expect(asks).to_be_hidden()
    expect(note).to_have_value("Brake pads replaced")
    assert page.url.endswith(edit)

    # The browser asks about its own ways out, where it can.
    page.evaluate("window.location.reload()")
    page.wait_for_timeout(500)
    assert browser_asked == ["beforeunload"]
    expect(note).to_have_value("Brake pads replaced")

    # Asked once: the browser asks nothing more.
    completed.click()
    asks.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", name="Completed", level=1)).to_be_visible()
    assert browser_asked == ["beforeunload"]
    assert not JobCard.objects.get(pk=card.pk).job_lines.exists()


def test_job_47_a_button_of_another_form_asks_too_and_goes_on_as_it_was_tapped(
    page, sign_in, office, workshop, browser_asked
):
    visit = JobCardFactory(workshop=workshop, status=JobCardStatus.NO_CHARGE)
    JobCardStepFactory(
        workshop=workshop, job_card=visit, kind=StepKind.NO_CHARGE, reason="Free check"
    )
    JobLineFactory(workshop=workshop, job_card=visit, text="Coolant hose replacement")
    back = JobCardFactory(workshop=workshop, car=visit.car)
    sign_in(page.context, office)
    page.goto(reverse("jobs:edit", args=[back.pk]))
    asks = page.get_by_role("dialog", name="Not saved yet")
    note = page.locator('[name="job_lines-0-text"]')

    note.fill("Brake pads replaced")
    page.get_by_role("button", name="Add the inspection to this card").click()
    expect(asks).to_be_visible()
    asks.get_by_role("button", name="Stay here").click()
    expect(note).to_have_value("Brake pads replaced")
    page.get_by_role("button", name="Add the inspection to this card").click()
    asks.get_by_role("button", name="Leave without saving").click()

    # The button still sends the visit it is about (FOLLOW-6).
    expect(page.get_by_text(f"The inspection of {visit.number} is on this card.")).to_be_visible()
    assert back.job_lines.get().text.startswith("Inspection on ")
    assert browser_asked == []


def test_nocharge_3_5_no_charge_asks_on_a_card_over_the_page_then_ends_the_card(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop)
    JobLineFactory(workshop=workshop, job_card=card, text="Coolant hose replacement")
    sign_in(page.context, office)
    edit = reverse("jobs:edit", args=[card.pk])
    page.goto(edit)
    menu = page.get_by_label(f"Actions for {card.car.name}, {card.plate}")

    # It asks on a card over the page, with no trip to another page, naming the job not done
    # that stays; Keep job card only closes it.
    menu.click()
    page.get_by_role("link", name="No charge", exact=True).click()
    asked = page.get_by_role("dialog", name=f"No charge for {card.number}?")
    expect(asked).to_be_visible()
    expect(asked).to_contain_text("its 1 job not done stays for the car's next visit.")
    assert page.url.endswith(edit)
    asked.get_by_role("link", name="Keep job card").click()
    expect(asked).to_be_hidden()

    menu.click()
    page.get_by_role("link", name="No charge", exact=True).click()
    asked.get_by_label("Reason").fill("Free check, normal for this model")
    asked.get_by_role("button", name="No charge", exact=True).click()

    expect(page.get_by_text(f"{card.number} ended as No charge.")).to_be_visible()
    expect(page.get_by_role("heading", name="No charge", exact=True)).to_be_visible()
    expect(page.get_by_text("Free check, normal for this model")).to_be_visible()
    assert JobCard.objects.get(pk=card.pk).is_no_charge


def test_completed_12_enter_in_a_box_only_saves_and_never_completes(page, sign_in, floor, workshop):
    card = JobCardFactory(workshop=workshop, mileage=None)
    sign_in(page.context, floor)
    page.goto(reverse("jobs:edit", args=[card.pk]))

    page.get_by_label("Mileage (Km)").fill("45000")
    page.get_by_label("Mileage (Km)").press("Enter")

    expect(page.get_by_text(f"{card.plate} updated.")).to_be_visible()
    card = JobCard.objects.get(pk=card.pk)
    assert (card.is_open, card.mileage) == (True, 45000)


# The Done tick (JOB-68) on the open row (JOB-35), in Floor's list and in the table of who prices
# the work (JOB-73).


@pytest.mark.parametrize(("who", "row"), [("floor", ".job-row"), ("office", ".long__row")])
def test_job_35_68_a_tick_on_the_open_row_opens_no_new_row_and_typing_still_does(
    page, sign_in, request, workshop, who, row
):
    card = JobCardFactory(workshop=workshop)
    sign_in(page.context, request.getfixturevalue(who))
    page.goto(reverse("jobs:edit", args=[card.pk]))
    jobs = page.locator(f".job-card:has(.job-done) [data-rows] {row}")
    expect(jobs).to_have_count(1)

    # A tick alone is not typing: the open row stays the only row, and looks it (JOB-35).
    page.get_by_label("The new job done").check()
    expect(jobs).to_have_count(1)
    ticked = jobs.first.locator(".job-done__on")
    expect(ticked).to_be_hidden()

    # Words typed into it open the next row, with its own tick, not done (JOB-35, JOB-68).
    page.locator('[name="job_lines-0-text"]').fill("Wheel alignment")
    expect(jobs).to_have_count(2)
    expect(ticked).to_be_visible()
    expect(page.locator('[name="job_lines-1-done"]')).not_to_be_checked()
