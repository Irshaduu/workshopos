"""What stops a settle, what only needs a look first, and what a preview's total leaves out
(docs/rules/settle-bill.md, SETTLE-55, SETTLE-72, SETTLE-73 and SETTLE-76). What each of them is for
a job card: apps/jobs/tests/test_settled.py."""

import html as html_words
import re
import threading
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.template.loader import render_to_string
from django.urls import reverse

from apps.accounts.models import Role
from apps.billing.models import Bill, BillCounter
from apps.billing.selectors import lines_of
from apps.billing.tests.conftest import Place, refused
from apps.billing.tests.test_pages import address, settle_box
from apps.billing.tests.test_printed_bill import BILL_PDF, context_of, request_of
from apps.core.tests.page_reader import notices_of
from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.models import JobCard, JobLine
from apps.jobs.services import cancel_job_card
from apps.jobs.tests.factories import JobLineFactory

pytestmark = pytest.mark.django_db


def job(place, card, text, amount=None, **more):
    """One more job on the card, with no amount unless told."""
    amount = None if amount is None else Decimal(amount)
    return JobLineFactory(workshop=place.workshop, job_card=card, text=text, amount=amount, **more)


def words(html):
    return " ".join(html_words.unescape(re.sub(r"<[^>]+>", " ", html)).split())


def page_of(client, card):
    return client.get(address("billing:bill", card)).text


def card_of_settle(html):
    """Before you settle, the card of the bill page, as it was sent."""
    start = html.index('id="settle-unfilled"')
    return html[html.rindex("<dialog", 0, start) : html.index("</dialog>", start)]


def rows_of(html):
    """Each thing it names, in its order: whether it stops the settle, and its words."""
    return [
        ("bill-unfilled__item--stops" in tag, words(row))
        for tag, row in re.findall(r"<li class=\"([^\"]+)\">(.*?)</li>", html, re.S)
    ]


# What stops a settle (SETTLE-55).


def test_settle_55_a_done_job_with_no_amount_refuses_the_settle_and_is_named(office):
    card = office.card()
    job(office, card, "Front brake pad replacement", done=True)
    job(office, card, "Wheel alignment", done=True)

    assert refused(lambda: office.settle(card)) == [
        "This bill cannot be settled yet. On its job card, Front brake pad replacement: no amount, "
        "Wheel alignment: no amount."
    ]

    assert JobCard.objects.get(pk=card.pk).is_open
    assert not Bill.objects.for_workshop(office.workshop).exists()
    assert not BillCounter.objects.for_workshop(office.workshop).filter(last_number__gt=0).exists()


def test_settle_55_a_0_typed_on_purpose_is_filled_and_prints_as_any_job(office):
    """Its labour sits on another job, so its own amount is 0."""
    card = office.card()
    job(office, card, "Front brake disc replacement", "0", done=True)

    bill = office.settle(card)

    assert [(line.words, line.amount) for line in lines_of(office.workshop, bill)] == [
        ("Clutch plate replaced", Decimal("43000.00")),
        ("Front brake disc replacement", Decimal("0.00")),
    ]


def test_settle_55_a_job_that_is_not_done_or_for_later_stops_nothing(office):
    card = office.card()
    job(office, card, "AC gas refill")
    job(office, card, "Rear shocks", put_off=True)

    bill = office.settle(card)

    assert bill.total == Decimal("43000.00")
    assert [line.words for line in lines_of(office.workshop, bill)] == ["Clutch plate replaced"]


@pytest.mark.django_db(transaction=True)
def test_settle_55_an_amount_emptied_while_the_settle_waited_for_the_card_stops_it():
    """A 0 that became empty changes no figure of the bill, so only this check sees it."""
    office = Place(Role.OFFICE)
    card = office.card()
    free = job(office, card, "Front brake disc replacement", "0", done=True)
    answers = []

    def send():
        try:
            answers.append(refused(lambda: office.settle(card)))
        finally:
            connection.close()

    thread = threading.Thread(target=send)
    with transaction.atomic():
        JobCard.objects.select_for_update().get(pk=card.pk)
        thread.start()
        wait_for_a_lock()
        JobLine.objects.filter(pk=free.pk).update(amount=None)
    thread.join()

    assert answers == [
        [
            "This bill cannot be settled yet. On its job card, Front brake disc replacement: no "
            "amount."
        ]
    ]
    assert not Bill.objects.for_workshop(office.workshop).exists()


# Before you settle, on the bill page (SETTLE-72, SETTLE-73).


def test_settle_72_what_stops_it_comes_first_in_red_and_the_job_card_is_the_only_way_on(
    client, office
):
    client.force_login(office.by)
    card = office.card(mileage=None)
    job(office, card, "Front brake pads", done=True)
    job(office, card, "AC gas refill", "1500")
    job(office, card, "Wheel alignment", done=True)
    job(office, card, "Rear shocks", "2000", put_off=True)

    html = page_of(client, card)
    asked = card_of_settle(html)

    assert rows_of(asked) == [
        (True, "Front brake pads no amount"),
        (True, "Wheel alignment no amount"),
        (False, "no mileage"),
        (False, "AC gas refill not done, so its 1,500 is not on this bill"),
    ]
    assert "2 things stop this settle. Put them right on the job card first." in asked
    assert "Look at these too. They do not stop it." in asked
    assert 'class="confirm confirm--danger bill-unfilled"' in asked
    # No way on but the job card: no Continue, and no box behind it.
    edit = address("jobs:edit", card)
    assert f'<a class="btn btn--primary" href="{edit}">Open job card</a>' in asked
    assert "<button" not in asked
    assert 'id="settle-box"' not in html
    # Settle bill opens it, and the page does not open it by itself.
    assert 'data-dialog-open="settle-unfilled"' in html
    assert "data-open-now" not in html


def test_settle_72_one_thing_and_nothing_more_to_look_at(client, office):
    client.force_login(office.by)
    card = office.card()
    job(office, card, "Front brake pads", done=True)

    asked = card_of_settle(page_of(client, card))

    assert "1 thing stops this settle. Put it right on the job card first." in asked
    assert "Look at" not in asked
    job(office, card, "AC gas refill")
    assert "Look at this too. It does not stop it." in card_of_settle(page_of(client, card))


def test_settle_12_72_what_only_needs_a_look_is_no_alarm_and_goes_on_to_the_box(client, office):
    client.force_login(office.by)
    card = office.card(mileage=None)
    job(office, card, "Rear wiper blade", "500")

    html = page_of(client, card)
    asked = card_of_settle(html)

    assert rows_of(asked) == [
        (False, "no mileage"),
        (False, "Rear wiper blade not done, so its 500 is not on this bill"),
    ]
    assert 'class="confirm confirm--warning bill-unfilled"' in asked
    assert 'data-dialog-open="settle-box">Continue</button>' in asked
    assert 'id="settle-box"' in html


def test_settle_55_72_a_settle_sent_anyway_saves_nothing_and_opens_the_card_that_says_why(
    client, office
):
    """A box left open from before: someone emptied a 0 meanwhile, which changes no total."""
    client.force_login(office.by)
    card = office.card()
    free = job(office, card, "Front brake disc replacement", "0", done=True)
    _html, action, sent = settle_box(client, card)
    JobLine.objects.filter(pk=free.pk).update(amount=None)

    response = client.post(action, {**sent, "cash": "43000"})

    assert response.status_code == 200
    assert notices_of(response) == ["Nothing was saved."]
    asked = card_of_settle(response.text)
    assert "data-open-now" in asked
    assert rows_of(asked) == [(True, "Front brake disc replacement no amount")]
    assert 'id="settle-box"' not in response.text
    assert not Bill.objects.for_workshop(office.workshop).exists()


def test_settle_55_75_a_done_job_added_meanwhile_with_no_amount_stops_it_too(client, office):
    client.force_login(office.by)
    card = office.card()
    _html, action, sent = settle_box(client, card)
    job(office, card, "Wheel alignment", done=True)

    response = client.post(action, {**sent, "cash": "43000"})

    assert notices_of(response) == ["Nothing was saved."]
    assert rows_of(card_of_settle(response.text)) == [(True, "Wheel alignment no amount")]
    assert JobCard.objects.get(pk=card.pk).is_open


def test_settle_55_once_the_amount_is_typed_the_bill_settles(client, office):
    client.force_login(office.by)
    card = office.card()
    pads = job(office, card, "Front brake pads", done=True)
    JobLine.objects.filter(pk=pads.pk).update(amount=Decimal("1800"))

    html, action, sent = settle_box(client, card)
    response = client.post(action, {**sent, "cash": "44800"})

    assert 'data-dialog-open="settle-box"' in html
    assert response.status_code == 302
    assert Bill.objects.for_workshop(office.workshop).get().total == Decimal("44800.00")


# What a preview's total leaves out (SETTLE-76).

#: The amber line over the sheet.
OFF_THE_BILL = re.compile(
    r'<div class="notice notice--warning" role="status">.*?<p class="notice__text">(.*?)</p>', re.S
)


@pytest.mark.parametrize(
    ("jobs", "said"),
    [
        pytest.param(
            [{"amount": "1500"}],
            "1 job is not done, so it is not on this bill.",
            id="one not done",
        ),
        pytest.param(
            [{}, {"amount": "1500"}],
            "2 jobs are not done, so they are not on this bill.",
            id="two not done",
        ),
        pytest.param(
            [{"done": True}],
            "1 job has no amount, so this total is too low.",
            id="one not priced",
        ),
        pytest.param(
            [{}, {"done": True}, {"done": True}, {"put_off": True}],
            "1 job is not done, so it is not on this bill. 2 jobs have no amount, so this total is "
            "too low.",
            id="both",
        ),
    ],
)
def test_settle_76_a_previews_page_says_what_its_total_leaves_out(client, office, jobs, said):
    client.force_login(office.by)
    card = office.card()
    for number, values in enumerate(jobs):
        job(office, card, f"Job {number}", **values)

    html = page_of(client, card)

    assert [words(line) for line in OFF_THE_BILL.findall(html)] == [said]
    # Over the sheet, never on it, nor in its PDF.
    assert html.index(said.split(",")[0]) < html.index('<article class="sheet"')
    paper = render_to_string(BILL_PDF, context_of(office, card), request=request_of(office))
    for printed in (html[html.index('<article class="sheet"') : html.index("</article>")], paper):
        assert "not on this bill" not in printed
        assert "too low" not in printed
    # It stops nothing: the paper leaves the page as it always does (PRINT-7).
    assert 'data-way="share"' in html and 'data-way="download"' in html


def test_settle_76_a_whole_bill_says_nothing(client, office):
    client.force_login(office.by)
    card = office.card()
    job(office, card, "Rear shocks", "2000", put_off=True)
    job(office, card, "Front brake discs", "0", done=True)

    assert OFF_THE_BILL.findall(page_of(client, card)) == []


def test_settle_76_a_bill_that_comes_to_0_says_why_it_may_be_too_low(client, office):
    client.force_login(office.by)
    card = office.card(labour="0")
    job(office, card, "Front brake pads", done=True)

    html = page_of(client, card)

    assert "1 job has no amount, so this total is too low." in html
    assert "This bill comes to 0.00" in html


def test_settle_76_a_settled_bill_never_says_it(client, office):
    """What was left off it stayed off on purpose, and its total is what was agreed."""
    client.force_login(office.by)
    card = office.card()
    job(office, card, "AC gas refill", "1500")
    office.settle(card)

    assert OFF_THE_BILL.findall(page_of(client, card)) == []


def test_settle_66_76_a_card_cancelled_after_its_bill_says_nothing_of_it(client, office):
    client.force_login(office.by)
    card = office.card()
    job(office, card, "AC gas refill", "1500")
    office.settle(card)
    office.cancel(card)
    assert "1 job is not done, so it is not on this bill." in page_of(client, card)

    cancel_job_card(office.workshop, card.branch, card.pk, office.by, "Customer left")

    html = client.get(reverse("billing:bill", kwargs={"key": card.pk})).text
    assert OFF_THE_BILL.findall(html) == []
