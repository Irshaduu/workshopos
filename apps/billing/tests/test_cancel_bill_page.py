"""The Cancel bill page and the bill page's cancelled lines (docs/rules/settle-bill.md): the
page's wiring only. The rules are tested at the service (test_cancel_bill.py); who may open the
page is in tests/test_permissions.py."""

import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.billing import views
from apps.billing.models import Bill
from apps.billing.services import BillChanged, cancel_bill
from apps.billing.tests.conftest import (
    Place,
    changes,
    payments,
    settled,
    settled_by_an_owner_for,
    settled_hours_ago,
)
from apps.core.tests.page_reader import FormReader, notices_of
from apps.jobs.models import JobCard
from apps.jobs.services import cancel_job_card, end_as_no_charge

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(office, client):
    """Office of a workshop (billing/tests/conftest.py), signed in."""
    client.force_login(office.by)
    return office


def address(name, card):
    return reverse(name, kwargs={"key": card.pk})


def cancel_address(card, bill):
    return reverse("billing:cancel_bill", kwargs={"key": card.pk, "bill_key": bill.pk})


def fresh(card):
    return JobCard.objects.get(pk=card.pk)


def cancelled_words(bill):
    """Who cancelled a bill and when, as a page says it."""
    bill.refresh_from_db()
    when = date_format(timezone.localtime(bill.cancelled_at), "DATETIME_FORMAT")
    return bill.cancelled_by.shown_name(), when


def change_box(client, card):
    """The change box's address, and what it sends as it came (test_change_payments_page.py)."""
    html = client.get(address("billing:bill", card)).text
    action = re.search(r'id="change-form" method="post" action="([^"]+)"', html)[1]
    reader = FormReader("change-form")
    reader.feed(html)
    return action, {**reader.sent, **reader.pressed}


def settle_box(client, card):
    """The settle box's address, and what it sends as it came, with its Settle bill pressed."""
    html = client.get(address("billing:bill", card)).text
    action = re.search(r'id="settle-form" method="post" action="([^"]+)"', html)[1]
    reader = FormReader("settle-form")
    reader.feed(html)
    return action, {**reader.sent, **reader.pressed}


def test_settle_61_the_bills_menu_ends_with_cancel_bill_after_a_thin_line(client, office):
    card = settled(office)
    bill = office.bill_of(card)

    html = client.get(address("billing:bill", card)).text

    menu = html[html.index('class="card-menu paper-bar__menu"') :]
    menu = menu[: menu.index("</details>")]
    row = (
        f'<a class="card-menu__item card-menu__danger" href="{cancel_address(card, bill)}" '
        'data-dialog-open="bill-cancel-card">'
    )
    assert row in menu
    assert menu.index('<hr class="card-menu__line">') < menu.index(row)
    # The last row of the menu.
    assert menu.rindex("<a ") == menu.index(row)
    # The question is on the page, closed, for the row to open.
    assert 'id="bill-cancel-card" aria-labelledby="bill-cancel-title">' in html


def test_settle_56_61_a_get_on_the_cancel_address_shows_the_bill_with_its_question_open(
    client, office
):
    card = settled(office)
    bill = office.bill_of(card)

    html = client.get(cancel_address(card, bill)).text

    assert 'id="bill-cancel-card" aria-labelledby="bill-cancel-title" open>' in html
    assert f"Cancel bill {bill.number}?" in html
    assert "Only for a bill settled by mistake:" in html
    assert "To fix only the payments or the date paid, use Change payments." in html
    assert "The bill keeps its number and shows as Cancelled." in html
    assert ">Keep bill</a>" in html
    assert not Bill.objects.get(pk=bill.pk).is_cancelled


def test_settle_59_67_a_cancel_shows_the_preview_with_its_notice_and_its_line(client, office):
    card = settled(office)
    bill = office.bill_of(card)

    response = client.post(cancel_address(card, bill), {"reason": "Settled the wrong car"})

    assert response.status_code == 302
    assert response.url == address("billing:bill", card)
    assert notices_of(response) == [
        f"{bill.number} is cancelled. {card.plate} waits on the Completed list, to be settled "
        "again."
    ]
    html = client.get(response.url).text
    who, when = cancelled_words(bill)
    assert ">Preview<" in html
    assert f"{bill.number} was cancelled by {who} on {when}: Settled the wrong car" in html
    # Settle bill is offered again, and its new bill takes a new number.
    assert 'id="settle-box"' in html
    assert fresh(card).is_completed


def test_settle_61_a_blank_reason_opens_the_question_again_with_why(client, office):
    card = settled(office)
    bill = office.bill_of(card)

    response = client.post(cancel_address(card, bill), {"reason": "   "})

    assert response.status_code == 200
    assert 'id="bill-cancel-card" aria-labelledby="bill-cancel-title" open>' in response.text
    assert "Type why this bill is cancelled." in response.text
    assert not Bill.objects.get(pk=bill.pk).is_cancelled


def test_settle_60_office_past_the_window_has_no_cancel_bill_and_a_send_saves_nothing(
    client, office
):
    card = settled(office)
    bill = office.bill_of(card)
    settled_hours_ago(card, 30)

    html = client.get(address("billing:bill", card)).text
    response = client.post(cancel_address(card, bill), {"reason": "Settled the wrong car"})

    assert "Cancel bill" not in html
    assert "Settled 30 hours ago. Office can change money only within 24 hours." in html
    assert notices_of(response) == ["Nothing was saved."]
    assert not Bill.objects.get(pk=bill.pk).is_cancelled


def test_settle_60_a_bill_of_a_day_too_far_back_says_why_in_place_of_cancel_bill_alone(
    client, office
):
    owner, card = settled_by_an_owner_for(office, 10)
    bill = office.bill_of(card)
    why = (
        f"Dated {date_format(bill.date)}. Office can cancel a bill only up to 3 days back. "
        "Ask an owner."
    )

    html = client.get(address("billing:bill", card)).text
    asked = client.get(cancel_address(card, bill)).text
    response = client.post(cancel_address(card, bill), {"reason": "Settled the wrong car"})

    for page in (html, asked):
        assert page.count(why) == 1
        assert "Cancel bill" not in page
        # Its payments keep their day, so Change payments is offered as before (CHANGE-21).
        assert 'data-dialog-open="change-box"' in page
    assert notices_of(response) == ["Nothing was saved."]
    assert not Bill.objects.get(pk=bill.pk).is_cancelled
    client.force_login(owner.by)
    assert 'data-dialog-open="bill-cancel-card"' in client.get(address("billing:bill", card)).text


def test_settle_62_a_cancel_sent_again_says_it_is_cancelled_already(client, office):
    card = settled(office)
    bill = office.bill_of(card)
    first = client.post(cancel_address(card, bill), {"reason": "Settled the wrong car"})
    # The page it went on to, as a browser opens it, so its notice is shown and gone.
    client.get(first.url)

    response = client.post(cancel_address(card, bill), {"reason": "Another reason"})

    who, when = cancelled_words(bill)
    assert notices_of(response) == [f"{bill.number} is cancelled already, by {who} on {when}."]
    assert Bill.objects.get(pk=bill.pk).cancel_reason == "Settled the wrong car"


def test_settle_63_an_old_settle_box_says_the_bill_was_cancelled_and_saves_nothing(client, office):
    card = office.card()
    key = uuid.uuid7()
    first = office.settle(card, key=key)
    office.cancel(card)

    response = client.post(
        reverse("billing:settle", kwargs={"key": card.pk, "new_key": key}),
        {"paid_on": timezone.localdate().isoformat(), "cash": "40000", "seen": "43000.00"},
    )

    who, when = cancelled_words(first)
    assert notices_of(response) == [
        f"{first.number} was cancelled by {who} on {when}, so nothing was saved."
    ]
    assert list(Bill.objects.filter(job_card=card)) == [first]


def test_settle_63_an_old_change_box_says_the_bill_was_cancelled_and_saves_nothing(client, office):
    card = settled(office, cash="40000")
    first = office.bill_of(card)
    action, sent = change_box(client, card)
    office.cancel(card)
    again = office.settle(fresh(card), cash="40000")

    response = client.post(action, {**sent, "reason": "It was UPI", "cash": "", "upi": "40000"})

    who, when = cancelled_words(first)
    assert notices_of(response) == [
        f"{first.number} was cancelled by {who} on {when}, so nothing was saved."
    ]
    assert payments(again) == {"cash": Decimal("40000.00")}
    assert not changes(office).exists()


def test_settle_52_a_change_box_that_names_no_bill_is_refused_as_opened_on_another(client, office):
    card = settled(office, cash="40000")
    action, sent = change_box(client, card)
    del sent["bill_key"]

    response = client.post(action, {**sent, "reason": "It was UPI", "cash": "", "upi": "40000"})

    assert response.status_code == 200
    assert "This bill changed after the box opened." in response.text
    assert payments(office.bill_of(card)) == {"cash": Decimal("40000.00")}
    assert not changes(office).exists()


def test_settle_66_the_bill_page_says_each_cancelled_bill_with_what_it_said(client, office):
    card = settled(office, cash="20000", upi="20000")
    bill = office.bill_of(card)
    office.cancel(card, reason="Settled before the customer paid")

    html = client.get(address("billing:bill", card)).text

    line = html[html.index(f'id="cancelled-{bill.number}"') :]
    line = line[: line.index("</details>")]
    assert "What it said" in line
    for amount in ("43,000.00", "20,000.00", "3,000.00", "40,000.00"):
        assert f"&#8377; {amount}</dd>" in line
    assert f"Settled by {bill.settled_by.shown_name()}," in line


def test_paid_11_25_a_cancelled_bills_card_goes_back_to_paid_bills(client, office):
    card = settled(office)
    office.cancel(card)

    html = client.get(address("billing:bill", card) + "?back=paid_bills").text

    assert f'<a class="back" href="{reverse("billing:paid_bills")}">Paid bills</a>' in html


def test_settle_61_the_cancel_box_has_an_id_of_its_own_beside_the_change_box(client, office):
    # A label names the first box with its id, so two reason boxes with one id would leave the
    # cancel question's box with no name for a screen reader (found by the browser test).
    card = settled(office)

    html = client.get(address("billing:bill", card)).text

    assert html.count('id="id_reason"') == 1
    assert html.count('id="cancel-reason"') == 1
    assert '<label class="field__label" for="cancel-reason">Reason</label>' in html


def test_settle_63_a_box_opened_before_the_first_settle_saves_nothing_after_a_cancel(
    client, office
):
    # Two settle boxes opened before the first settle, as two tabs or two people.
    card = office.card()
    first_action, first_sent = settle_box(client, card)
    second_action, second_sent = settle_box(client, card)
    # The first settles with no discount, so at once; then the bill is cancelled.
    client.get(client.post(first_action, {**first_sent, "cash": "43000"}).url)
    first = office.bill_of(card)
    office.cancel(card)

    response = client.post(second_action, {**second_sent, "cash": "43000"})

    who, when = cancelled_words(first)
    assert notices_of(response) == [
        f"{first.number} was cancelled by {who} on {when}, so nothing was saved."
    ]
    assert list(Bill.objects.filter(job_card=card)) == [first]


def test_settle_4_66_a_card_cancelled_after_its_bill_was_still_shows_that_bills_line(
    client, office
):
    card = settled(office)
    bill = office.bill_of(card)
    office.cancel(card, reason="Settled the wrong car")
    cancel_job_card(office.workshop, office.branch, card.pk, office.by, "A card made by mistake")

    html = client.get(address("billing:bill", card)).text

    assert f'id="cancelled-{bill.number}"' in html
    assert f"{card.number} was cancelled, so it has no bill." in html
    # No sheet, no PDF and no menu: the card has no bill (SETTLE-4).
    for gone in ('<article class="sheet"', "data-way=", "paper-bar__menu", 'id="settle-box"'):
        assert gone not in html


def test_settle_4_66_a_card_ended_as_no_charge_after_its_bill_was_cancelled_shows_that_line(
    client, office
):
    card = settled(office)
    bill = office.bill_of(card)
    office.cancel(card, reason="It was a free redo")
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("0"))
    end_as_no_charge(office.workshop, office.branch, card.pk, office.by, "Free redo")

    html = client.get(address("billing:bill", card)).text

    assert f'id="cancelled-{bill.number}"' in html
    assert f"{card.number} ended as No charge, so it has no bill." in html
    assert '<article class="sheet"' not in html


def test_paid_25_a_cancelled_rows_plate_is_the_one_it_printed(client, office):
    card = settled(office)
    printed = card.plate
    office.cancel(card)
    JobCard.objects.filter(pk=card.pk).update(plate="KL99ZZ9999")

    html = client.get(reverse("billing:paid_bills")).text

    assert f'<span class="plate">{printed}</span>' in html
    assert "KL99ZZ9999" not in html


# A cancel at the very moment of a settle or a change (SETTLE-63): the send saves nothing and
# says so, never an error page. The cancel is made at that moment by the view's own read.


def cancel_while_reading(monkeypatch, office, card, read):
    """Makes the view's `read` cancel the card's bill just before it answers, as a cancel that
    commits at that moment would."""
    bill = office.bill_of(card)
    real = getattr(views, read)

    def cancelling(*args, **kwargs):
        cancel_bill(office.workshop, office.branch, card.pk, bill.pk, office.by, reason="Race")
        return real(*args, **kwargs)

    monkeypatch.setattr(views, read, cancelling)
    return bill


def test_settle_63_a_settle_sent_as_the_bill_is_cancelled_says_so(client, office, monkeypatch):
    card = settled(office)
    bill = cancel_while_reading(monkeypatch, office, card, "saved_bill")

    response = client.post(
        reverse("billing:settle", kwargs={"key": card.pk, "new_key": uuid.uuid7()}),
        {"paid_on": timezone.localdate().isoformat(), "cash": "40000", "seen": "43000.00"},
    )

    who, when = cancelled_words(bill)
    assert notices_of(response) == [
        f"{bill.number} was cancelled by {who} on {when}, so nothing was saved."
    ]


def test_settle_63_a_change_refused_as_the_bill_is_cancelled_says_so(client, office, monkeypatch):
    card = settled(office, cash="40000")
    action, sent = change_box(client, card)
    bill = office.bill_of(card)

    def cancel_then_refuse(*args, **kwargs):
        cancel_bill(office.workshop, office.branch, card.pk, bill.pk, office.by, reason="Race")
        raise BillChanged

    monkeypatch.setattr(views, "check_change", cancel_then_refuse)

    response = client.post(action, {**sent, "reason": "It was UPI", "cash": "", "upi": "40000"})

    who, when = cancelled_words(bill)
    assert notices_of(response) == [
        f"{bill.number} was cancelled by {who} on {when}, so nothing was saved."
    ]


def test_paid_11_a_cancel_goes_back_to_the_bill_still_going_back_to_its_list(client, office):
    card = settled(office)
    bill = office.bill_of(card)
    keys = "?back=paid_bills&search=kl"

    response = client.post(cancel_address(card, bill) + keys, {"reason": "Wrong car"})
    again = client.post(cancel_address(card, bill) + keys, {"reason": "Wrong car"})

    assert response["Location"] == address("billing:bill", card) + keys
    assert again["Location"] == address("billing:bill", card) + keys


def test_settle_52_63_a_box_that_names_no_bill_is_refused_whole_before_its_boxes(client, office):
    # A slip in a box must not show the box again with the current bill's key and the old
    # opening values: the whole send is refused first, and the box opens as the bill is now.
    card = settled(office, cash="40000")
    action, sent = change_box(client, card)
    del sent["bill_key"]

    response = client.post(action, {**sent, "reason": "It was UPI", "cash": "", "upi": "4o000"})

    assert response.status_code == 200
    assert "This bill changed after the box opened." in response.text
    assert 'value="It was UPI"' in response.text
    assert not changes(office).exists()


def test_settle_4_the_bill_page_of_a_card_with_no_bill_leads_to_its_job_card(client, office):
    card = settled(office)
    office.cancel(card)
    cancel_job_card(office.workshop, office.branch, card.pk, office.by, "A card made by mistake")

    html = client.get(address("billing:bill", card) + "?back=paid_bills").text

    assert f'<a class="btn" href="{address("jobs:edit", card)}">' in html


def said_in_the_settle_box(client, card):
    """The lines in the settle box about bills cancelled before."""
    html = client.get(address("billing:bill", card)).text
    box = html[html.index('id="settle-form"') : html.index("bill-settle__top")]
    found = re.findall(r'<p class="bill-settle__said">(.*?)</p>', box, re.DOTALL)
    return [" ".join(words.split()) for words in found]


def test_settle_59_the_settle_box_says_what_the_cancelled_bill_said(client, office):
    """The money usually moved on the cancelled bill's day, and the box opens on today."""
    yesterday = timezone.localdate() - timedelta(days=1)
    card = office.card(admitted_date=yesterday - timedelta(days=9))
    assert said_in_the_settle_box(client, card) == []
    first = office.settle(card, paid_on=yesterday, cash="25000", upi="15000")
    office.cancel(card)

    assert said_in_the_settle_box(client, card) == [
        f"The cancelled bill {first.number} said {date_format(yesterday)}: Cash 25,000, "
        "UPI 15,000. If the customer paid on that day, pick that day here."
    ]

    # Of two cancelled bills, the newer one; and today is picked already.
    second = office.settle(fresh(card), cash="40000")
    office.cancel(card)
    assert said_in_the_settle_box(client, card) == [
        f"The cancelled bill {second.number} said {date_format(timezone.localdate())}: Cash 40,000."
    ]


@pytest.mark.parametrize(
    ("days_back", "said"),
    [
        pytest.param(3, "pick that day here.", id="the last day Office may choose"),
        pytest.param(4, "an owner has to settle it.", id="a day only an owner may choose"),
    ],
)
def test_settle_59_the_settle_box_never_sends_office_to_a_day_it_may_not_choose(
    client, office, days_back, said
):
    """An owner cancels last week's bill, and Office settles the card again (CHANGE-15)."""
    day = timezone.localdate() - timedelta(days=days_back)
    card = office.card(admitted_date=day - timedelta(days=9))
    owner = Place(Role.OWNER, workshop=office.workshop)
    owner.settle(card, paid_on=day, cash="40000")
    owner.cancel(card)

    (line,) = said_in_the_settle_box(client, card)

    assert line.endswith(f"If the customer paid on that day, {said}")


def test_settle_59_the_settle_box_offers_no_day_before_the_car_came_in(client, owner):
    """The admitted date was put right after the cancel, and nobody may settle before it."""
    client.force_login(owner.by)
    today = timezone.localdate()
    card = owner.card(admitted_date=today - timedelta(days=9))
    owner.settle(card, paid_on=today - timedelta(days=5), cash="40000")
    owner.cancel(card)
    JobCard.objects.filter(pk=card.pk).update(admitted_date=today - timedelta(days=2))

    (line,) = said_in_the_settle_box(client, card)

    assert line.endswith(": Cash 40,000.")
