"""An amount on each job, in a real browser (docs/rules/job-card.md): the labour charge and the
card's total that follow what is typed, with an older one out of sight (JOB-74, JOB-76); an ask that
failed and goes again; Later in the place of the tick (JOB-75); and on a phone the row that swipes,
with the job's name on a chip (JOB-73)."""

from decimal import Decimal

import pytest
from django.urls import reverse
from live_page import comes_whole_into_its_row, on_its_way, ready
from playwright.sync_api import expect

from apps.jobs.models import JobCard
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory

TOTAL = "**/job-cards/total/"


@pytest.fixture
def card(workshop):
    """A card with three jobs: one done, one not, and one that nobody priced."""
    card = JobCardFactory(workshop=workshop)
    for text, amount, done in [
        ("Full service", Decimal("2500"), True),
        ("Front brake pads", Decimal("1800"), False),
        ("AC gas refill", None, False),
    ]:
        JobLineFactory(workshop=workshop, job_card=card, text=text, amount=amount, done=done)
    return card


def open_card(page, card):
    page.goto(reverse("jobs:edit", args=[card.pk]))
    ready(page)


def row_of(page, job):
    """A job's row, by the words it was saved with."""
    return page.locator(f'#job-amounts [data-long-name="{job}"]')


def amount_of(page, job):
    return row_of(page, job).get_by_label("Amount of")


def total_of(page):
    return page.locator("#card-total dd")


def labour_of(page):
    return page.locator("#labour-line strong")


def too_low(page):
    return page.locator("#card-total").get_by_text("Too low")


def save_of(page):
    return page.get_by_role("button", name="Update Job Card")


def height_of_the_sums(page):
    """From the labour charge down to the button: all that the sums take. What stands over them may
    still move as the page opens, like the bar that a phone gets under its rows."""
    top = "part => part.getBoundingClientRect().top + window.scrollY"
    return save_of(page).evaluate(top) - page.locator("#labour-line").evaluate(top)


def test_job_74_76_the_sums_follow_what_is_typed_and_an_older_one_is_never_seen(
    page, sign_in, office, card
):
    """The total is said to the customer on the phone, so a wrong one is worse than none."""
    sign_in(page.context, office)
    open_card(page, card)
    total, labour = total_of(page), labour_of(page)
    expect(total).to_contain_text("₹ 4,300")
    expect(labour).to_have_text("₹ 2,500")
    expect(too_low(page)).to_have_text("Too low: 1 job has no amount yet.")

    height = height_of_the_sums(page)
    with on_its_way(page, TOTAL) as wait:
        amount_of(page, "AC gas refill").fill("1,500")
        wait()
        for older in (total, labour, too_low(page)):
            expect(older).to_be_hidden()
        # Their places stay, so nothing moves under a finger.
        assert height_of_the_sums(page) == height
    expect(total).to_contain_text("₹ 5,800")
    expect(too_low(page)).to_have_count(0)

    # A tick moves the labour charge alone.
    row_of(page, "AC gas refill").get_by_label("done").check()
    expect(labour).to_have_text("₹ 4,000")
    expect(page.locator("#labour-line")).to_contain_text("2 of 3 jobs done")
    expect(total).to_contain_text("₹ 5,800")

    # A new job counts as it is typed, and one whose words are emptied does not.
    page.locator('[name="job_lines-0-text"]').fill("Wheel alignment")
    page.locator('[name="job_lines-0-amount"]').fill("800")
    expect(total).to_contain_text("₹ 6,600")
    row_of(page, "Front brake pads").get_by_label("Job 2", exact=True).fill("")
    expect(total).to_contain_text("₹ 4,800")
    expect(total).to_contain_text("3 jobs")

    # What the page said is what is saved.
    save_of(page).click()
    expect(page.get_by_text("Front brake pads, 1,800, was taken off.")).to_be_visible()
    expect(total).to_contain_text("₹ 4,800")
    assert sorted((job.text, job.amount, job.done) for job in card.job_lines.all()) == [
        ("AC gas refill", Decimal("1500.00"), True),
        ("Full service", Decimal("2500.00"), True),
        ("Wheel alignment", Decimal("800.00"), False),
    ]


def test_job_76_an_ask_that_failed_goes_again_and_no_older_sum_shows_meanwhile(
    page, sign_in, office, card
):
    sign_in(page.context, office)
    open_card(page, card)
    page.route(TOTAL, lambda route: route.abort(), times=1)

    amount_of(page, "Front brake pads").fill("2000")
    expect(total_of(page)).to_be_hidden()
    expect(total_of(page)).to_contain_text("₹ 4,500", timeout=15_000)
    expect(total_of(page)).to_be_visible()

    # So does one that the server could not answer. What is typed stays as it is all the while.
    page.route(TOTAL, lambda route: route.fulfill(status=502), times=1)
    amount_of(page, "Front brake pads").fill("2100.50")
    expect(total_of(page)).to_contain_text("₹ 4,600.50", timeout=15_000)
    expect(amount_of(page, "Front brake pads")).to_have_value("2100.50")


def test_job_76_what_was_typed_before_the_page_is_ready_is_asked_about_then(
    page, sign_in, office, card
):
    """On a slow phone the boxes show some seconds before htmx has come."""
    sign_in(page.context, office)
    held = []
    page.route("**/htmx.min.js", lambda route: held.append(route))
    page.goto(reverse("jobs:edit", args=[card.pk]), wait_until="commit")
    amount_of(page, "AC gas refill").fill("1500")
    expect(total_of(page)).to_contain_text("₹ 4,300")
    held.pop().continue_()

    expect(total_of(page)).to_contain_text("₹ 5,800")
    expect(total_of(page)).to_be_visible()


def test_job_76_a_right_total_stays_when_another_ask_of_the_page_fails(page, sign_in, office, card):
    """The names of a concern did not come, so the page asks again, about the same jobs."""
    sign_in(page.context, office)
    open_card(page, card)
    page.route("**/concern-names/**", lambda route: route.abort(), times=1)

    with on_its_way(page, TOTAL) as wait:
        page.locator('[name="concerns-0-text"]').press_sequentially("brake")
        wait()
        expect(total_of(page)).to_be_visible()
        expect(labour_of(page)).to_be_visible()
    expect(total_of(page)).to_contain_text("₹ 4,300")


def test_job_76_a_new_card_has_its_total_from_its_first_job(page, sign_in, office, workshop):
    sign_in(page.context, office)
    page.goto(reverse("jobs:new"))
    ready(page)
    expect(total_of(page)).to_have_count(0)

    page.locator('[name="job_lines-0-text"]').fill("Clutch overhaul")
    expect(too_low(page)).to_be_visible()
    # An amount typed before its words opens the next row too (JOB-35).
    page.locator('[name="job_lines-1-amount"]').fill("800")
    expect(page.locator('[name="job_lines-2-text"]')).to_have_count(1)
    page.locator('[name="job_lines-0-amount"]').fill("14,900")
    expect(total_of(page)).to_contain_text("₹ 14,900")
    page.locator('[name="job_lines-1-text"]').fill("Wheel alignment")
    expect(total_of(page)).to_contain_text("₹ 15,700")
    assert not JobCard.objects.for_workshop(workshop).exists()


def test_job_75_later_takes_the_ticks_place_and_one_more_tap_takes_it_back(
    page, sign_in, office, card
):
    sign_in(page.context, office)
    open_card(page, card)
    row = row_of(page, "Front brake pads")
    done, later = row.get_by_label("done"), row.get_by_label("for later")

    # A job that is done offers no Later.
    done.check()
    expect(later).to_be_hidden()
    done.uncheck()

    later.check()
    expect(done).to_be_hidden()
    expect(total_of(page)).to_contain_text("₹ 2,500")
    expect(total_of(page)).to_contain_text("2 jobs, 1 for later")
    # Its amount stays in its box.
    expect(amount_of(page, "Front brake pads")).to_have_value("1800")
    save_of(page).click()
    expect(page.get_by_text(f"{card.plate} updated.")).to_be_visible()
    job = card.job_lines.get(text="Front brake pads")
    assert (job.later, job.later_by) == (True, office)

    # The keyboard takes it back as a tap does.
    ready(page)
    later.focus()
    page.keyboard.press("Space")
    expect(done).to_be_visible()
    expect(total_of(page)).to_contain_text("₹ 4,300")
    done.check()
    expect(labour_of(page)).to_have_text("₹ 4,300")
    save_of(page).click()
    # The page that the save answered with holds nothing unsaved.
    expect(page.locator("#job-head.is-dirty")).to_have_count(0)
    job.refresh_from_db()
    assert (job.later, job.done) == (False, True)


def test_job_73_on_a_phone_an_amount_comes_into_view_with_its_jobs_name_on_a_chip(phone, card):
    open_card(phone, card)
    words = row_of(phone, "Front brake pads").get_by_label("Job 2", exact=True)
    amount, chip = (
        amount_of(phone, "Front brake pads"),
        row_of(phone, "Front brake pads").locator(".long__chip"),
    )

    # A job's words and its tick fill the screen, as they do for Floor, and the bar says that there
    # is more. The page itself never moves sideways.
    expect(phone.locator(".long__bar")).to_be_visible()
    assert comes_whole_into_its_row(words)
    assert comes_whole_into_its_row(row_of(phone, "Front brake pads").locator(".job-done"))
    expect(chip).to_have_css("opacity", "0")

    amount.tap()
    assert comes_whole_into_its_row(amount)
    expect(chip).to_have_css("opacity", "1")
    expect(chip).to_have_text("Front brake pads")
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    # The chip says what is typed, and a name that its box cannot show whole has it at once.
    words.tap()
    assert comes_whole_into_its_row(words)
    words.fill("Front brake pads and wear sensor, both sides")
    expect(chip).to_have_text("Front brake pads and wear sensor, both sides")
    expect(chip).to_have_css("opacity", "1")
    words.fill("Brake pads")
    expect(chip).to_have_css("opacity", "0")

    # The names that it offers stand close under the box, also once the chip moved the box down.
    words.fill("")
    with phone.expect_response(lambda answer: "replaceme" in answer.url):
        words.press_sequentially("front brake disc replaceme")
    names = phone.locator(".name-list:popover-open")
    expect(names.get_by_role("option").first).to_be_visible()
    expect(chip).to_have_css("opacity", "1")
    # The names for the last letter are here, and by then the box has stopped.
    phone.wait_for_timeout(500)
    gap = names.bounding_box()["y"] - (words.bounding_box()["y"] + words.bounding_box()["height"])
    assert 6 <= gap <= 10, gap
