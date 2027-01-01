"""The names that a box offers as a person types, in a real browser (docs/rules/names.md). First a
product's Category box: a tap and the keys, a word that is new, a ready name, the card it is on, a
phone's keyboard, and answers that come late or not at all. Then a job's, a concern's and a part's
box, which open only while someone types, with the mark Check spelling. Which names fit is tested in
apps/core/tests/, what each box offers in its app's tests, and where a list stands in
tests/js/name-list.test.js.
"""

import contextlib
import re
import uuid

import pytest
from django.urls import reverse
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect

from apps.inventory.models import Product
from apps.inventory.tests.factories import ProductFactory
from apps.jobs.models import JobCard
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory
from apps.suppliers.models import ShopPart
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory

CATEGORIES = [
    "AC filter",
    "Additives",
    "Air filter",
    "Battery",
    "Brake cleaner",
    "Brake fluid",
    "Brake pad",
    "Cabin filter",
    "Coolant",
    "Engine oil",
    "Gear oil",
    "Grease",
    "Oil filter",
    "Wiper blade",
]
#: What the box asks: as it is typed, and for all its names.
ASKS = re.compile(r"/stock/category-names/")
ASKS_FOR_ALL = re.compile(r"/stock/category-names/$")

#: How a list stands: its edges, its box's, and how much shows of the name that its lower edge cuts.
STANDS = """list => {
  const box = document.querySelector(`[aria-controls="${list.id}"]`).getBoundingClientRect();
  const own = list.getBoundingClientRect();
  const cut = [...list.querySelectorAll('[role="option"]')]
    .map((row) => row.getBoundingClientRect())
    .find((row) => row.top < own.bottom && row.bottom > own.bottom);
  return {
    top: own.top, bottom: own.bottom, left: own.left, width: own.width,
    boxLeft: box.left, boxWidth: box.width, boxBottom: box.bottom,
    shows: cut ? Math.round((10 * (own.bottom - cut.top)) / cut.height) / 10 : null,
  };
}"""


@pytest.fixture
def categories(workshop):
    for name in CATEGORIES:
        ProductFactory(workshop=workshop, category__name=name)


@pytest.fixture
def card(page, sign_in, office, categories):
    return open_card(page, sign_in, office)


def open_card(page, sign_in, office):
    """New product's card, opened over the Stock list."""
    sign_in(page.context, office)
    page.goto(reverse("inventory:stock_list"))
    page.get_by_label("More for the stock").click()
    page.get_by_role("link", name="New product").click()
    opened = page.get_by_role("dialog", name="New product")
    expect(opened.and_(page.locator(":modal"))).to_be_visible()
    return opened


def box_and_list(card):
    """A card's Category box, once htmx is ready to ask for it, and its list."""
    box = card.get_by_role("combobox", name="Category")
    expect(box).to_have_attribute("data-htmx-powered", "true")
    # Hidden until it opens, so it is found by its id and not by its role.
    return box, card.locator(".name-list")


def lit(names):
    return names.get_by_role("option", selected=True)


def new(*names):
    """What the rows of these names say: no category has them yet (NAME-26, NAME-27)."""
    return [f"New category: {name}" for name in names]


def test_name_25_a_tap_shows_every_category_and_a_tap_takes_one(page, card):
    box, names = box_and_list(card)
    # The card opens with the keyboard in the box, and only a person opens the list.
    expect(box).to_be_focused()
    page.wait_for_timeout(300)
    expect(names).to_be_hidden()
    expect(box).to_have_attribute("aria-expanded", "false")

    box.click()
    expect(names.get_by_role("option")).to_have_text(CATEGORIES)
    expect(box).to_have_attribute("aria-expanded", "true")
    expect(lit(names)).to_have_count(0)
    # Under its box and as wide as it, over the rest of the card. A name cut in half says there are
    # more.
    stands = names.evaluate(STANDS)
    assert stands["boxBottom"] < stands["top"] < stands["boxBottom"] + 12
    assert (stands["left"], stands["width"]) == (stands["boxLeft"], stands["boxWidth"])
    assert stands["shows"] == 0.5

    names.get_by_role("option", name="Battery").click()
    expect(box).to_have_value("Battery")
    expect(names).to_be_hidden()
    expect(box).to_be_focused()
    expect(card).to_be_visible()

    # A tap on a filled box shows them all again, with its own lit, in the middle of the others.
    box.click()
    expect(lit(names)).to_have_text("Battery")
    expect(names.get_by_role("option")).to_have_text(CATEGORIES)
    names.get_by_role("option", name="Oil filter").click()
    box.click()
    expect(lit(names)).to_have_text("Oil filter")
    expect(lit(names)).to_be_in_viewport(ratio=1)
    expect(names.get_by_role("option", name="Gear oil")).to_be_in_viewport(ratio=1)


def test_name_26_a_word_that_is_new_says_so_and_is_saved_as_it_was_typed(page, card, workshop):
    box, names = box_and_list(card)
    box.press_sequentially("engine oils")

    # A near name stands first. Nothing is lit, so Enter would take nothing.
    rows = ["Engine oil", *new("engine oils")]
    expect(names.get_by_role("option")).to_have_text(rows)
    expect(lit(names)).to_have_count(0)
    expect(card.get_by_role("status")).to_have_text("1 category. New category: engine oils")

    # Its row only says so: the box keeps the word, and the save takes it, with a tap or with none.
    names.get_by_role("option", name="New category").click()
    expect(box).to_have_value("engine oils")
    expect(names).to_be_hidden()
    card.get_by_label("Name").fill("Gulf Formula")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    expect(page.get_by_text("Gulf Formula added.")).to_be_visible()
    added = Product.objects.get(workshop=workshop, name="Gulf Formula")
    assert added.category.name == "engine oils"


def test_name_1_the_keys_go_through_the_names_and_escape_closes_only_the_list(page, card):
    box, names = box_and_list(card)
    here = page.url

    # An arrow key opens it at that end, and goes round.
    box.press("ArrowDown")
    expect(lit(names)).to_have_text("AC filter")
    box.press("ArrowUp")
    expect(lit(names)).to_have_text("Wiper blade")
    expect(lit(names)).to_be_in_viewport(ratio=1)
    assert lit(names).get_attribute("id") == box.get_attribute("aria-activedescendant")
    box.press("ArrowDown")
    box.press("ArrowDown")
    expect(lit(names)).to_have_text("Additives")

    # Enter takes the one that is lit, and the card hears nothing of it: it would go to its next
    # empty box.
    box.press("Enter")
    expect(box).to_have_value("Additives")
    expect(names).to_be_hidden()
    expect(box).not_to_have_attribute("aria-activedescendant", re.compile("."))
    expect(box).to_be_focused()
    assert page.url == here

    # A word typed over it is the person's own again: with nothing lit Enter takes nothing, and does
    # what it always did there.
    box.fill("")
    box.press_sequentially("gre")
    expect(names.get_by_role("option")).to_have_text(["Grease", *new("Brake grease", "gre")])
    box.press("Enter")
    expect(box).to_have_value("gre")
    expect(names).to_be_hidden()

    # Escape closes the list and not the card.
    box.click()
    expect(names).to_be_visible()
    box.press("Escape")
    expect(names).to_be_hidden()
    expect(card).to_be_visible()
    expect(box).to_have_value("gre")

    # Tab goes on to the next box and takes nothing, also from a list so long that it scrolls, where
    # Chrome would stop at the list itself.
    box.press("ArrowDown")
    expect(lit(names)).to_have_text("AC filter")
    box.press("Tab")
    expect(names).to_be_hidden()
    expect(card.get_by_role("status")).to_be_empty()
    expect(card.get_by_label("Name")).to_be_focused()
    expect(box).to_have_value("gre")
    card.get_by_label("Name").press("Escape")
    expect(card).to_be_hidden()


def test_name_1_the_list_ends_above_a_phones_keyboard_and_scrolls_by_itself(page, card):
    """No engine here has a keyboard of its own, so the page is told that only its upper part shows,
    as a phone tells it."""
    box, names = box_and_list(card)
    box.click()
    expect(names).to_be_visible()
    seen = page.evaluate(
        """box => {
          const seen = Math.round(box.getBoundingClientRect().bottom) + 220;
          Object.defineProperty(visualViewport, "height", { configurable: true, value: seen });
          visualViewport.dispatchEvent(new Event("resize"));
          return seen;
        }""",
        box.element_handle(),
    )

    stands = names.evaluate(STANDS)
    assert stands["boxBottom"] < stands["top"]
    assert stands["bottom"] <= seen - 8
    assert stands["shows"] == 0.5
    # The last name is reached inside the list, and the card under it never moves.
    names.evaluate("list => list.scrollTo(0, list.scrollHeight)")
    expect(names.get_by_role("option", name="Wiper blade")).to_be_in_viewport(ratio=1)
    assert names.evaluate(STANDS) | {"shows": 0.5} == stands
    names.get_by_role("option", name="Wiper blade").click()
    expect(box).to_have_value("Wiper blade")


@pytest.fixture
def held(page):
    """The asks for this address wait until let_go() lets them on."""
    waiting = []

    def let_go():
        while waiting:
            # One that the page has given up on is gone already.
            with contextlib.suppress(PlaywrightError):
                waiting.pop().continue_()
        page.wait_for_timeout(300)

    def hold(address):
        page.route(address, lambda route: waiting.append(route))
        return let_go

    return hold


def test_name_1_a_late_answer_never_stands_under_another_word(page, card, held):
    box, names = box_and_list(card)
    let_go = held(ASKS_FOR_ALL)
    with page.expect_request(ASKS_FOR_ALL):
        box.click()
    box.press_sequentially("coo")
    ready = ["Coolant pipe", "Coolant elbow", "Coolant temperature sensor"]
    rows = ["Coolant", *new(*ready, "coo")]
    expect(names.get_by_role("option")).to_have_text(rows)
    let_go()
    expect(names.get_by_role("option")).to_have_text(rows)

    # A tap brings all the names. A key and its own undoing leave the same word, which asks again.
    page.unroute(ASKS_FOR_ALL)
    box.press("Escape")
    box.click()
    expect(names.get_by_role("option")).to_have_text(CATEGORIES)
    box.press("x")
    box.press("Backspace")
    expect(names.get_by_role("option")).to_have_text(rows)


def test_name_1_an_arrow_key_before_the_names_lights_one_that_fits_the_word(page, card, held):
    """Typed fast: the word, the arrow and Enter, before the word's own names are there."""
    box, names = box_and_list(card)
    box.press_sequentially("g")
    rows = ["Gear oil", "Grease", *new("Glow plug", "Gasket", "g")]
    expect(names.get_by_role("option")).to_have_text(rows)
    let_go = held(ASKS)
    with page.expect_request(ASKS):
        box.press_sequentially("re")
        box.press("ArrowDown")
    # The list is the older one still: none of it is lit, and Enter neither takes one nor sends.
    expect(lit(names)).to_have_count(0)
    box.press("Enter")
    expect(box).to_have_value("gre")
    expect(box).to_be_focused()
    let_go()
    expect(lit(names)).to_have_text("Grease")
    box.press("Enter")
    expect(box).to_have_value("Grease")


def test_name_26_the_row_of_a_new_word_goes_as_soon_as_more_is_typed(page, card, held):
    """And no other: a tap on a ready name puts that whole name in the box."""
    box, names = box_and_list(card)
    box.press_sequentially("engine")
    rows = names.get_by_role("option")
    others = ["Engine oil", *new("Engine mount", "Engine flush", "Engine oil additive")]
    expect(rows).to_have_text([*others, *new("engine")])
    let_go = held(ASKS)
    with page.expect_request(ASKS):
        box.press_sequentially(" part")
    expect(rows).to_have_text(others)
    let_go()
    expect(rows).to_have_text(new("engine part"))
    # With no other row, no empty list stays.
    with page.expect_request(ASKS):
        box.press_sequentially("s")
    expect(names).to_be_hidden()
    let_go()
    expect(rows).to_have_text(new("engine parts"))


def test_name_1_a_person_who_went_on_is_not_stopped_by_the_names(page, card, held):
    box, names = box_and_list(card)
    let_go = held(ASKS)
    with page.expect_request(ASKS):
        box.press_sequentially("coo")
    box.press("Tab")
    let_go()
    expect(names).to_be_hidden()
    expect(card.get_by_label("Name")).to_be_focused()

    # One who left the box before it asked, or took a name, or asked for them all, asks nothing
    # more.
    asked = []
    page.on("request", lambda ask: asked.append(ask.url) if ASKS.search(ask.url) else None)
    page.unroute(ASKS)
    box.press_sequentially("l")
    box.press("Tab")
    page.wait_for_timeout(500)
    assert asked == []
    box.click()
    names.get_by_role("option", name="Grease").click()
    box.click()
    expect(lit(names)).to_have_text("Grease")
    page.wait_for_timeout(500)
    expect(names.get_by_role("option")).to_have_text(CATEGORIES)
    assert [url for url in asked if not ASKS_FOR_ALL.search(url)] == []


def test_name_1_an_answer_that_fails_changes_nothing_and_the_next_key_asks_again(page, card):
    box, names = box_and_list(card)
    page.route(ASKS, lambda route: route.fulfill(status=500, body="<p>broken</p>"))
    with page.expect_response(ASKS):
        box.press_sequentially("g")
    page.wait_for_timeout(300)
    expect(names).to_be_hidden()
    expect(card.get_by_text("broken")).to_have_count(0)
    expect(box).to_have_value("g")

    page.unroute(ASKS)
    box.press_sequentially("r")
    rows = ["Grease", *new("Grommet", "Grille", "Brake grease", "gr")]
    expect(names.get_by_role("option")).to_have_text(rows)


def test_name_27_a_ready_name_has_a_plus_and_a_tap_makes_it_a_category(
    page, sign_in, office, workshop
):
    """In a workshop with one category: what it has is no new one, whatever it is called there."""
    ProductFactory(workshop=workshop, category__name="Brake oil")
    card = open_card(page, sign_in, office)
    box, names = box_and_list(card)
    rows = names.get_by_role("option")
    plus = rows.filter(has=page.locator("svg"))

    box.press_sequentially("brake fl")
    own = "Brake oil also called brake fluid"
    hose = "Brake hose also called brake flexible hose"
    expect(rows).to_have_text([own, *new("Brake fluid reservoir", hose, "brake fl")])
    expect(plus).to_have_count(3)

    # The row that says so stays in sight above a phone's keyboard, with all that a typed word
    # brings. Measured on a phone: 267 pixels are free there, from the box down.
    box.fill("")
    box.press_sequentially("c")
    expect(rows).to_have_count(5)
    page.evaluate(
        """box => {
          const seen = Math.round(box.getBoundingClientRect().bottom) + 267;
          Object.defineProperty(visualViewport, "height", { configurable: true, value: seen });
          visualViewport.dispatchEvent(new Event("resize"));
        }""",
        box.element_handle(),
    )
    stands = names.evaluate(STANDS)
    assert stands["boxBottom"] < stands["top"] < stands["bottom"] <= stands["boxBottom"] + 267
    assert stands["shows"] is None
    expect(rows.last).to_have_text("New category: c")
    expect(rows.last).to_be_in_viewport(ratio=1)

    # Typed in full it says that it is new in its own place, once, as the ready list spells it.
    box.fill("")
    box.press_sequentially("grease")
    expect(rows).to_have_text(new("Grease", "Brake grease"))
    rows.first.click()
    expect(box).to_have_value("Grease")
    expect(names).to_be_hidden()
    card.get_by_label("Name").fill("Gulf Crown")
    card.get_by_label("Unit", exact=True).select_option("kg")
    card.get_by_label("Usually kept").fill("5")
    card.get_by_role("button", name="Add product").click()
    expect(page.get_by_text("Gulf Crown added.")).to_be_visible()
    assert Product.objects.get(workshop=workshop, name="Gulf Crown").category.name == "Grease"


def test_name_25_the_card_on_a_purchase_offers_them_too(
    page, sign_in, office, workshop, categories
):
    """It comes only when it is asked for, so the list is none that the page opened with."""
    shop = ShopFactory(workshop=workshop, stock=True)
    sign_in(page.context, office)
    keys = {"key": shop.pk, "new_key": uuid.uuid7()}
    page.goto(reverse("suppliers:new_purchase", kwargs=keys))
    search = page.get_by_label("Find a product")
    expect(search).to_have_attribute("data-htmx-powered", "true")
    search.press_sequentially("Gulf Formula")
    page.get_by_role("link", name="New product").click()
    card = page.get_by_role("dialog", name="New product")
    box, names = box_and_list(card)

    box.click()
    expect(names.get_by_role("option")).to_have_text(CATEGORIES)
    names.get_by_role("option", name="Gear oil").click()
    expect(box).to_have_value("Gear oil")
    card.get_by_label("Unit", exact=True).select_option("litre")
    card.get_by_label("Usually kept").fill("20")
    card.get_by_role("button", name="Add product").click()
    expect(card).to_be_hidden()
    expect(page.locator(".line", has_text="Gulf Formula")).to_contain_text("Gear oil")


# ---------------------------------------------------------------------------------------
# The boxes with a ready list: a concern, a job and a part
# ---------------------------------------------------------------------------------------

#: The names that a box with a ready list asks for, and the mark of a word that nobody knows.
JOB_NAMES = re.compile(r"/job-cards/job-names/")
JOB_SPELLING = re.compile(r"/job-cards/job-spelling/")


@pytest.fixture
def new_card(page, sign_in, floor):
    """A new job card's page, as a mechanic opens it."""
    sign_in(page.context, floor)
    page.goto(reverse("jobs:new"))
    expect(page.get_by_label("New job", exact=True)).to_have_attribute("data-htmx-powered", "true")
    return page


def box_in(page, number, rows="job_lines"):
    """The box of a new row, its list, its mark and its row."""
    box = page.locator(f'[name="{rows}-{number}-text"]')
    row = page.locator(".job-row", has=box)
    return box, row.locator(".name-list"), row.locator(".marked-box__mark"), row


def test_name_22_a_jobs_names_open_only_while_someone_types_and_a_tap_takes_one(new_card):
    box, names, _mark, _row = box_in(new_card, 0)
    asked = []
    new_card.on("request", lambda ask: asked.append(ask.url) if JOB_NAMES.search(ask.url) else None)

    # A tap opens nothing, nor does an arrow key: there are far too many names to show.
    box.click()
    box.press("ArrowDown")
    new_card.wait_for_timeout(500)
    expect(names).to_be_hidden()
    assert asked == []

    box.press_sequentially("front br")
    rows = names.get_by_role("option")
    expect(rows.first).to_have_text("Front brake pad replacement")
    expect(rows).to_have_count(8)
    # On a narrow box the list is wider, and whole on the screen.
    stands = names.evaluate(STANDS)
    assert stands["left"] == stands["boxLeft"]
    assert stands["width"] == max(stands["boxWidth"], 288)
    rows.first.click()
    expect(box).to_have_value("Front brake pad replacement")
    expect(names).to_be_hidden()

    # The row that opened under it has names of its own, and the keys take one.
    second, names, _mark, _row = box_in(new_card, 1)
    second.click()
    second.press_sequentially("pollen")
    expect(names.get_by_role("option").first).to_have_text(
        "Cabin filter replacement also called pollen filter"
    )
    second.press("ArrowDown")
    second.press("Enter")
    expect(second).to_have_value("Cabin filter replacement")
    assert new_card.url.endswith(reverse("jobs:new"))

    # So do the concerns.
    concern, names, _mark, _row = box_in(new_card, 0, "concerns")
    concern.click()
    concern.press_sequentially("ac not")
    names.get_by_role("option", name="AC not cooling").click()
    expect(concern).to_have_value("AC not cooling")


def test_name_20_the_mark_stands_on_a_box_that_was_left_and_moves_nothing(new_card):
    box, names, mark, row = box_in(new_card, 0)
    box.click()
    box.press_sequentially("Frnt brak pad replacement")
    below = box_in(new_card, 1)[3]
    expect(names.get_by_role("option").first).to_have_text("Front brake pad replacement")
    before = below.bounding_box()

    # Nothing while its person is in the box; then it shows, and the tap that leaves the box never
    # misses what it is on.
    expect(mark).to_be_empty()
    done = row.get_by_role("checkbox")
    done.click()
    expect(mark).to_have_text("Check spelling")
    expect(mark).to_be_visible()
    expect(done).to_be_checked()
    assert below.bounding_box() == before
    # It lies inside its box's row, clear of the next one's box, and a tap on it goes to the box.
    its, next_box = mark.bounding_box(), box_in(new_card, 1)[0].bounding_box()
    assert its["y"] + its["height"] < next_box["y"]
    new_card.mouse.click(its["x"] + its["width"] / 2, its["y"] + 4)
    expect(box).to_be_focused()
    expect(mark).to_be_hidden()

    # It was for the word as it was: it goes as soon as more is typed, and a name that is taken asks
    # again.
    box.press("End")
    box.press("x")
    expect(mark).to_be_empty()
    box.press("Backspace")
    names.get_by_role("option", name="Front brake pad replacement").click()
    box.press("Tab")
    expect(box).to_have_value("Front brake pad replacement")
    new_card.wait_for_timeout(300)
    expect(mark).to_be_empty()


def test_name_20_a_late_mark_never_stands_on_a_name_that_was_taken_since(new_card, held):
    box, names, mark, _row = box_in(new_card, 0)
    let_go = held(JOB_SPELLING)
    box.click()
    box.press_sequentially("Frnt brak pad")
    with new_card.expect_request(JOB_SPELLING):
        box.press("Tab")
    box.click()
    box.press("End")
    box.press("Backspace")
    names.get_by_role("option", name="Front brake pad replacement").click()
    let_go()
    expect(box).to_have_value("Front brake pad replacement")
    expect(mark).to_be_empty()


def test_name_20_a_mark_that_cannot_be_asked_for_stops_nothing(new_card, workshop):
    box, _names, mark, _row = box_in(new_card, 0)
    new_card.route(JOB_SPELLING, lambda route: route.fulfill(status=500, body="<p>broken</p>"))
    new_card.get_by_label("Plate Number").fill("KL00AA0001")
    new_card.get_by_label("Car Brand").fill("BMW")
    new_card.get_by_label("Car Model").fill("X5")
    box.click()
    with new_card.expect_response(JOB_SPELLING):
        box.press_sequentially("Frnt brak pad")
        box.press("Tab")
    expect(mark).to_be_empty()
    expect(new_card.get_by_text("broken")).to_have_count(0)

    # It never stops a save, and then the server says it as the page opens.
    new_card.get_by_role("button", name="Save Job Card").click()
    expect(new_card.get_by_text("saved for KL00AA0001.")).to_be_visible()
    assert JobCard.objects.get(workshop=workshop).job_lines.get().text == "Frnt brak pad"
    expect(new_card.get_by_text("Check spelling")).to_be_visible()


def test_name_20_a_saved_job_loses_its_mark_when_its_word_is_put_right(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop)
    JobLineFactory(workshop=workshop, job_card=card, text="Frnt brake pad replacement")
    sign_in(page.context, office)
    page.goto(reverse("jobs:edit", kwargs={"key": card.pk}))
    box = page.get_by_label("Job 1", exact=True)
    mark = page.locator(".marked-box__mark").first
    expect(box).to_have_attribute("data-htmx-powered", "true")
    expect(mark).to_be_visible()

    # By hand. Enter saves the card as it always did, also after an arrow key, which opens nothing
    # here.
    box.fill("Front brake pad replacement")
    with page.expect_response(JOB_SPELLING):
        box.press("Tab")
    expect(mark).to_be_empty()
    box.press("ArrowDown")
    box.press("Enter")
    expect(page.get_by_text("updated.")).to_be_visible()
    expect(page.get_by_text("Check spelling")).to_have_count(0)


def test_name_1_floor_adds_a_part_by_the_name_that_it_says(page, sign_in, floor, workshop):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, floor)
    page.goto(reverse("suppliers:parts_in_hand"))
    page.get_by_text("Add a part").click()
    page.get_by_label("Shop", exact=True).select_option(label="Kochi Spares")
    part = page.get_by_label("Part", exact=True)
    expect(part).to_have_attribute("data-htmx-powered", "true")

    part.click()
    part.press_sequentially("heater pl")
    page.get_by_role("option", name="Glow plug").click()
    expect(part).to_have_value("Glow plug")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Glow plug added.")).to_be_visible()
    assert ShopPart.objects.get(workshop=workshop).name == "Glow plug"


def test_name_1_a_parts_card_over_the_page_offers_names_too(page, sign_in, office, workshop):
    ShopPartFactory(workshop=workshop, name="Frnt brake pad")
    sign_in(page.context, office)
    page.goto(reverse("suppliers:parts_in_hand"))
    page.get_by_label("Change Frnt brake pad").click()
    card = page.get_by_role("dialog", name="Change the part")
    box = card.get_by_label("Part", exact=True)
    expect(box).to_have_attribute("data-htmx-powered", "true")
    expect(card.get_by_text("Check spelling")).to_be_visible()

    box.fill("")
    box.press_sequentially("front brake p")
    card.get_by_role("option", name="Front brake pad").first.click()
    expect(box).to_have_value("Front brake pad")
    card.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Front brake pad updated.")).to_be_visible()
