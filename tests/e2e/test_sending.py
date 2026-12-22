"""How every form is sent, in a real browser (docs/DESIGN.md, Screen states; static/js/busy.js):
with no internet, and with no answer in time, nothing is sent, nothing typed is lost and the button
is free again, also on a card over the page and for a menu's row; and a send that never leaves the
page frees its button. The second tap that sends nothing (SIGN-14) is tested on each page's own
form."""

import re

from django.urls import reverse
from playwright.sync_api import expect

from apps.jobs.models import JobCard
from apps.jobs.tests.factories import JobCardFactory
from apps.suppliers.models import Shop, ShopPayment
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory

HEALTH = "**/health/"
#: ANSWER_LIMIT and SEND_LIMIT of static/js/busy.js, in milliseconds.
ANSWER_LIMIT = 6000
SEND_LIMIT = 15000

NO_INTERNET = re.compile(
    r"No internet, or it is too slow\. Not.saved\. Nothing you typed was lost\."
)


def not_sent(page):
    """The notice of a send that did not go."""
    return page.locator("#not-sent")


def is_on_top(notice):
    """Whether a tap in the middle of the notice lands on it."""
    return notice.evaluate(
        """notice => {
          const box = notice.getBoundingClientRect();
          const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
          return notice.contains(hit);
        }"""
    )


def test_with_no_internet_nothing_is_sent_and_what_was_typed_waits_on_the_page(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop)
    sign_in(page.context, office)
    page.goto(reverse("jobs:edit", args=[card.pk]))
    page.locator('[name="job_lines-0-text"]').fill("Brake pads replaced")
    menu = page.get_by_label(f"Actions for {card.car.name}, {card.plate}")
    # A button that stands outside its form, in the card's menu.
    complete = page.get_by_role("button", name="Mark Completed")

    page.context.set_offline(True)
    menu.click()
    complete.click()

    expect(not_sent(page)).to_contain_text(NO_INTERNET)
    assert is_on_top(not_sent(page))
    expect(page.locator('[name="job_lines-0-text"]')).to_have_value("Brake pads replaced")
    expect(page.locator('[aria-busy="true"]')).to_have_count(0)
    not_sent(page).get_by_role("button", name="Close").click()
    expect(not_sent(page)).to_be_hidden()

    # The internet is back: the same row sends what is still there. A tap on the notice's own button
    # closed the menu, as any tap beside it does.
    page.context.set_offline(False)
    menu.click()
    complete.click()
    expect(page.get_by_text(f"{card.plate} marked completed.")).to_be_visible()
    card = JobCard.objects.get(pk=card.pk)
    assert card.is_completed
    assert card.job_lines.get().text == "Brake pads replaced"


def test_with_no_answer_in_time_a_card_over_the_page_says_so_and_stays_open(
    page, sign_in, office, workshop
):
    ShopFactory(workshop=workshop, name="Kochi Spares")
    sign_in(page.context, office)
    page.clock.install()
    page.goto(reverse("suppliers:spare_shops"))
    page.get_by_label("More for the shops").click()
    page.get_by_role("link", name="New shop").click()
    card = page.get_by_role("dialog", name="New shop")
    card.get_by_label("Name").fill("Euro Spares")
    add = card.get_by_role("button", name="Add shop")

    # The Wi-Fi is on and nothing answers: the ask is held, and no form goes.
    page.route(HEALTH, lambda route: None)
    with page.expect_request(HEALTH):
        add.click()
    expect(add).to_have_attribute("aria-busy", "true")
    page.clock.fast_forward(ANSWER_LIMIT)

    # The notice is inside the card, under its button, and covers nothing of it.
    notice = card.locator("#not-sent")
    expect(notice).to_contain_text(NO_INTERNET)
    expect(notice).to_be_in_viewport()
    assert is_on_top(notice)
    assert notice.bounding_box()["y"] >= add.bounding_box()["y"] + add.bounding_box()["height"]
    expect(card.get_by_label("Name")).to_have_value("Euro Spares")
    expect(add).not_to_have_attribute("aria-busy", "true")
    assert not Shop.objects.filter(name="Euro Spares").exists()

    # A server that answers that it cannot work says so in other words.
    page.unroute(HEALTH)
    page.route(HEALTH, lambda route: route.fulfill(status=503, body="{}"))
    add.click()
    expect(notice).to_contain_text("Not saved. Something went wrong on our side.")

    # The notice goes with its card.
    card.get_by_role("link", name="Close").click()
    expect(card).to_be_hidden()
    page.get_by_label("More for the shops").click()
    page.get_by_role("link", name="New shop").click()
    expect(card.get_by_label("Name")).to_have_value("Euro Spares")
    expect(notice).to_be_hidden()
    page.unroute(HEALTH)
    add.click()
    expect(page.get_by_text("Euro Spares added.")).to_be_visible()


def let_go(page, held):
    """Lets the held ask reach the server. Playwright hands it over only while it waits."""
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    held[0].continue_()


def test_a_card_closed_while_the_server_is_asked_sends_nothing(page, sign_in, office, workshop):
    shop = ShopFactory(workshop=workshop, name="Kochi Spares")
    ShopPartFactory(workshop=workshop, shop=shop, quantity=1, shop_price=22000)
    sign_in(page.context, office)
    page.goto(reverse("suppliers:shop", kwargs={"key": shop.pk}))
    page.get_by_label("Amount").fill("22000")
    page.get_by_role("button", name="Pay", exact=True).click()
    question = page.get_by_role("dialog", name="Pay ₹ 22,000 to Kochi Spares?")
    expect(question).to_be_visible()

    held = []
    page.route(HEALTH, lambda route: held.append(route))
    with page.expect_request(HEALTH):
        question.get_by_role("button", name="Pay", exact=True).click()
    question.get_by_role("link", name="Cancel").click()
    expect(question).to_be_hidden()
    with page.expect_response(HEALTH):
        let_go(page, held)
    page.wait_for_timeout(500)

    expect(page.locator("[data-sending]")).to_have_count(0)
    assert not ShopPayment.objects.exists()


def test_a_row_tapped_on_the_board_goes_though_the_search_replaced_it_meanwhile(
    page, sign_in, office, workshop
):
    card = JobCardFactory(workshop=workshop, plate="KL07AB1234")
    JobCardFactory(workshop=workshop, plate="KL10CD4321")
    sign_in(page.context, office)
    page.goto(reverse("jobs:live_board"))
    page.locator("[data-htmx-powered]").first.wait_for(state="attached")

    held = []
    page.route(HEALTH, lambda route: held.append(route))
    page.get_by_label(f"Actions for {card.car.name}, {card.plate}").click()
    with page.expect_request(HEALTH):
        page.get_by_role("button", name="Mark Completed").click()
    # The board comes anew under its search, with the tapped row and its form.
    page.get_by_role("searchbox").fill("KL10")
    expect(page.locator(".board-card")).to_have_count(1)
    let_go(page, held)

    expect(page.get_by_text("KL07AB1234 marked completed.")).to_be_visible()
    assert JobCard.objects.get(pk=card.pk).is_completed


def test_a_send_that_never_leaves_the_page_frees_its_button(page, sign_in, office, workshop):
    card = JobCardFactory(workshop=workshop)
    sign_in(page.context, office)
    page.clock.install()
    edit = reverse("jobs:edit", args=[card.pk])
    page.goto(edit)
    page.get_by_label("Mileage (Km)").fill("45000")
    save = page.get_by_role("button", name="Update Job Card")

    # An answer with nothing in it leaves the browser on the page, as when a person stops a send.
    def nothing(route):
        if route.request.method == "POST":
            route.fulfill(status=204)
        else:
            route.continue_()

    page.route(f"**{edit}", nothing)
    with page.expect_request(lambda request: request.method == "POST"):
        save.click()
    expect(save).to_have_attribute("aria-busy", "true")
    page.clock.fast_forward(SEND_LIMIT)
    expect(save).not_to_have_attribute("aria-busy", "true")

    page.unroute(f"**{edit}")
    save.click()
    expect(page.get_by_text(f"{card.plate} updated.")).to_be_visible()
    assert JobCard.objects.get(pk=card.pk).mileage == 45000
