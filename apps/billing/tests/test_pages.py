"""The bill page and its settle boxes (docs/rules/settle-bill.md): the page's wiring only.
The rules are tested at the service (test_services.py); who may open each page is in
tests/test_permissions.py."""

import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.billing.forms import SettleForm
from apps.billing.models import Bill
from apps.billing.selectors import lines_of
from apps.core.money import PaymentMethod
from apps.core.tests.page_reader import FormReader, notices_of
from apps.jobs.models import ConcernStatus, JobCard, JobCardStatus
from apps.jobs.services import cancel_job_card
from apps.jobs.tests.factories import JobLineFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(office, client):
    """Office of a workshop (billing/tests/conftest.py), signed in."""
    client.force_login(office.by)
    return office


def address(name, card):
    return reverse(name, kwargs={"key": card.pk})


def settle_box(client, card):
    """The bill page, the settle box's address, and what the box sends as it came, with its
    Settle bill pressed: the stamp of the bill the page shows is in it (SETTLE-75)."""
    html = client.get(address("billing:bill", card)).text
    action = re.search(r'id="settle-form" method="post" action="([^"]+)"', html)[1]
    reader = FormReader("settle-form")
    reader.feed(html)
    return html, action, {**reader.sent, **reader.pressed}


def send(client, card, **typed):
    """Sends the settle box, as the page holds it, with these boxes typed over it."""
    _html, action, sent = settle_box(client, card)
    return action, client.post(action, {**sent, **typed})


def seen(client, response):
    """Opens the page a send went on to, as a browser does, so its notice is shown and gone."""
    client.get(response.url)
    return response


def sheet_of(html):
    """Only the bill as it prints, without the page around it."""
    return html[html.index('<article class="sheet"') : html.index("</article>")]


def bills_of(place):
    return Bill.objects.for_workshop(place.workshop)


def test_settle_2_6_an_open_cards_bill_is_a_preview_with_its_jobs_and_total(client, office):
    card = office.card(number="JC-0027")

    html = client.get(address("billing:bill", card)).text

    # The page says Preview; its paper never does (PRINT-13).
    assert ">Preview<" in html
    assert "PREVIEW" not in sheet_of(html).upper()
    assert "JOB CARD: JC-0027" in html
    assert "Clutch plate replaced" in html
    assert "43,000.00" in html
    assert "INV-" not in html
    assert f'href="{address("jobs:edit", card)}"' in html


def test_settle_8_every_amount_on_the_bill_shows_its_paise(client, office):
    sheet = sheet_of(client.get(address("billing:bill", office.card(labour="17800"))).text)

    assert "17,800.00" in sheet
    # The parts' subtotal, with no parts yet.
    assert ">0.00<" in sheet


def test_settle_9_the_bill_is_titled_bill(client, office):
    sheet = sheet_of(client.get(address("billing:bill", office.card())).text)

    assert ">BILL<" in sheet
    assert "INVOICE" not in sheet.upper()


def test_settle_5_47_the_job_cards_menu_has_bill_for_office_and_none_for_floor(client, office):
    floor = MembershipFactory(role=Role.FLOOR, workshop=office.workshop)
    card = office.card()
    bill_link = f'href="{address("billing:bill", card)}"'

    assert bill_link in client.get(address("jobs:edit", card)).text
    client.force_login(floor.user)
    assert bill_link not in client.get(address("jobs:edit", card)).text


def test_settle_4_a_cancelled_card_has_no_bill(client, office):
    card = office.card()
    cancel_job_card(office.workshop, card.branch, card.pk, office.by, "Customer left")

    assert address("billing:bill", card) not in client.get(address("jobs:edit", card)).text
    response = client.get(address("billing:bill", card))
    assert response.url == address("jobs:edit", card)


def test_settle_10_12_before_you_settle_lists_each_thing_not_filled_and_goes_on_to_the_box(
    client, office
):
    card = office.card(mileage=None)
    office.concern(card, text="AC not cooling")
    office.concern(card, status=ConcernStatus.FIXED)

    html = client.get(address("billing:bill", card)).text

    assert 'data-dialog-open="settle-unfilled"' in html
    assert "2 things are not filled. Settling locks the job card." in html
    assert "no mileage" in html
    assert "AC not cooling" in html
    assert "not fixed" in html
    assert 'data-dialog-close data-dialog-open="settle-box">Continue' in html
    assert f'class="btn" href="{address("jobs:edit", card)}">Open job card' in html


def test_settle_6_10_a_job_not_done_is_off_the_sheet_and_named_before_you_settle(client, office):
    card = office.card()
    JobLineFactory(workshop=office.workshop, job_card=card, text="AC gas refill")

    html = client.get(address("billing:bill", card)).text

    sheet = html[html.index('class="sheet-wrap"') :]
    assert "Clutch plate replaced" in sheet
    assert "AC gas refill" not in sheet
    assert "1 thing is not filled. Settling locks the job card." in html
    assert 'icons.svg#circle"></use></svg>' in html
    assert '<span class="bill-unfilled__name">AC gas refill</span>' in html
    assert '<span class="bill-unfilled__what">not done</span>' in html


def test_settle_10_a_card_with_nothing_to_fill_opens_the_box_straight(client, office):
    html = client.get(address("billing:bill", office.card())).text

    assert 'data-dialog-open="settle-box"' in html
    assert 'id="settle-unfilled"' not in html


def test_settle_18_a_bill_of_zero_offers_no_settle_and_says_why(client, office):
    html = client.get(address("billing:bill", office.card(labour="0"))).text

    assert 'data-dialog-open="settle-box"' not in html
    assert 'data-dialog-open="settle-unfilled"' not in html
    assert (
        "This bill comes to 0.00, so there is nothing to settle. To charge the customer, add the "
        "labour charge on the job card. If the visit is free, end it with No charge."
    ) in html


def test_nocharge_4_a_bill_of_zero_has_no_charge_in_settles_place(client, office):
    card = office.card(labour="0")

    html = client.get(address("billing:bill", card)).text

    start = html.index('<div class="paper-bar__actions">')
    bar = html[start : html.index("</div>", start)]
    assert f'<a class="btn" href="{address("jobs:no_charge", card)}">' in bar
    assert ">No charge</a>" in bar


def test_nocharge_4_a_priced_bill_has_no_no_charge(client, office):
    card = office.card(labour="1500")

    html = client.get(address("billing:bill", card)).text

    assert address("jobs:no_charge", card) not in html
    assert 'data-dialog-open="settle-unfilled"' in html or 'data-dialog-open="settle-box"' in html


def test_nocharge_8_a_no_charge_card_has_no_bill(client, office):
    card = office.card(labour="0")
    client.post(address("jobs:no_charge", card), {"reason": "Free check"})

    assert address("billing:bill", card) not in client.get(address("jobs:edit", card)).text
    assert client.get(address("billing:bill", card)).url == address("jobs:edit", card)
    new_key = reverse("billing:settle", kwargs={"key": card.pk, "new_key": uuid.uuid7()})
    assert client.get(new_key).url == address("jobs:edit", card)
    assert client.get(address("billing:bill_pdf", card)).status_code == 404


def test_nocharge_8_a_settle_sent_to_a_no_charge_card_saves_nothing_and_says_so(client, office):
    card = office.card(labour="1500")
    _html, action, sent = settle_box(client, card)
    # Its price was taken off, and it ended as No charge, while the box was open.
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("0"))
    client.post(address("jobs:no_charge", card), {"reason": "Free check"})

    response = client.post(action, {**sent, "cash": "1500"})

    assert response.url == address("jobs:edit", card)
    assert notices_of(response)[-1] == "This job card ended as No charge, so nothing was saved."
    assert not bills_of(office).exists()


def test_settle_15_the_box_has_one_money_box_for_each_method_in_its_order_and_word():
    boxes = [name for name in SettleForm.base_fields if name != "paid_on"]

    assert boxes == PaymentMethod.values
    assert [SettleForm.base_fields[name].label for name in boxes] == PaymentMethod.labels


def test_settle_15_21_the_box_has_the_date_paid_and_a_box_for_each_method(client, office):
    today = timezone.localdate()
    card = office.card(admitted_date=today - timedelta(days=10))

    html, _action, sent = settle_box(client, card)

    assert sent == {
        "csrfmiddlewaretoken": sent["csrfmiddlewaretoken"],
        "paid_on": today.isoformat(),
        "cash": "",
        "upi": "",
        "card": "",
        "bank_transfer": "",
        # All that its bill shows, in a few letters (SETTLE-75).
        "seen": office.sheet_of(card).stamp,
        # It knew of no cancelled bill of the card (SETTLE-63).
        "cancels_seen": "0",
        # The day its page calls Today (CHANGE-20).
        "page_today": today.isoformat(),
    }
    for word in ("Cash", "UPI", "Card", "Bank transfer", "Date paid", 'data-today="Today"'):
        assert word in html
    # The chip's script gets the month words every date on the page uses.
    assert 'data-months="Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"' in html
    # The date box offers Office only the days it may choose (CHANGE-15).
    assert f'max="{today.isoformat()}"' in html
    assert f'min="{(today - timedelta(days=3)).isoformat()}"' in html


def test_settle_20_a_discount_answers_first_with_the_check_and_saves_nothing(client, office):
    card = office.card()

    _action, response = send(client, card, cash="20000", upi="20000")

    assert response.status_code == 200
    html = response.text
    assert 'id="settle-check" aria-labelledby="settle-check-title" data-open-now' in html
    assert "Discount &#8377; 3,000.00" in html
    assert "&#8377; 40,000.00" in html
    assert 'form="settle-form" name="checked" value="yes"' in html
    # The boxes keep what was typed, so the check's Settle bill sends them again.
    assert 'value="20000"' in html
    # The check opens alone: the settle box waits behind it for Go back.
    assert 'id="settle-box" aria-labelledby="settle-title" data-open-now' not in html
    assert not bills_of(office).exists()


def test_settle_20_24_the_checks_settle_bill_settles_with_its_notice(client, office):
    card = office.card(plate="KL10AA1000", car__plate="KL10AA1000")

    _action, response = send(client, card, cash="40000", checked="yes")

    bill = bills_of(office).get()
    assert response.url == address("billing:bill", card)
    assert notices_of(response) == [f"KL10AA1000 settled. Its bill number is {bill.number}."]
    html = client.get(address("billing:bill", card)).text
    assert ">Settled<" in html
    assert bill.number in html
    assert "Cash &#8377; 40,000.00" in html
    assert 'id="settle-form"' not in html


def test_settle_7_a_settled_bill_shows_its_discount_and_net_and_never_says_paid(client, office):
    card = office.card()
    send(client, card, cash="40000", checked="yes")

    sheet = sheet_of(client.get(address("billing:bill", card)).text)

    assert ">DISCOUNT<" in sheet
    assert "3,000.00" in sheet
    assert ">NET<" in sheet
    assert "40,000.00" in sheet
    assert "PAID" not in sheet.upper()


def test_settle_7_a_bill_settled_with_no_discount_shows_no_discount_line(client, office):
    card = office.card()
    send(client, card, upi="43000")

    sheet = sheet_of(client.get(address("billing:bill", card)).text)

    assert "DISCOUNT" not in sheet
    assert ">NET<" in sheet


def test_settle_20_a_settle_with_no_discount_saves_at_once(client, office):
    card = office.card()

    _action, response = send(client, card, upi="43000")

    assert response.url == address("billing:bill", card)
    assert bills_of(office).get().discount == Decimal("0")


def test_settle_17_a_refusal_opens_the_box_again_with_what_was_typed(client, office):
    card = office.card()

    _action, response = send(client, card, cash="50000")

    assert response.status_code == 200
    html = response.text
    assert "The payments come to 50,000.00, more than the total of 43,000.00." in html
    assert 'id="settle-box" aria-labelledby="settle-title" data-open-now' in html
    assert 'value="50000"' in html
    assert not bills_of(office).exists()


def test_settle_17_a_boxs_own_problem_is_named_for_a_screen_reader(client, office):
    # A third decimal is refused by the box itself (ADR-0029).
    _action, response = send(client, office.card(), cash="1.005")

    html = response.text
    assert 'aria-describedby="id_cash_error"' in html
    assert '<p class="field__error" id="id_cash_error">' in html


@pytest.mark.parametrize(
    ("typed", "box"),
    [
        ({"cash": "1.005"}, "cash"),
        ({"upi": "2,95"}, "upi"),
        ({"cash": "100", "paid_on": "2999-01-01"}, "paid_on"),
        # Wrong together, so no box has an error of its own: the one typed in, else the first.
        ({}, "cash"),
        ({"upi": "50000"}, "upi"),
        ({"upi": "50000", "bank_transfer": "100"}, "upi"),
    ],
)
def test_a_refused_settle_box_gives_the_keyboard_to_its_first_wrong_box(client, office, typed, box):
    """Else the card's first control has it, and that is Close (docs/DESIGN.md, Components)."""
    _action, response = send(client, office.card(), **typed)

    boxes = re.findall(r"<input [^>]*autofocus[^>]*>", response.text)
    assert [re.search(r'name="(\w+)"', one)[1] for one in boxes] == [box]


def test_a_settle_box_that_was_not_refused_asks_for_no_keyboard(client, office):
    """On a phone it would open over the bill, or over the check."""
    card = office.card()
    _action, with_a_check = send(client, card, cash="40000")

    for html in (client.get(address("billing:bill", card)).text, with_a_check.text):
        assert "autofocus" not in html


def test_settle_25_a_double_tap_shows_the_bill_settled_the_first_time(client, office):
    card = office.card()
    _html, action, sent = settle_box(client, card)
    typed = {**sent, "upi": "43000"}

    first = client.post(action, typed)
    first_notices = notices_of(first)
    seen(client, first)
    again = client.post(action, typed)

    assert again.url == first.url == address("billing:bill", card)
    assert notices_of(again) == first_notices
    assert bills_of(office).count() == 1


def test_settle_25_an_old_box_with_other_payments_says_it_was_settled_and_saves_nothing(
    client, office
):
    # Like the settle box brought back by Back after its settle: its key is used already.
    card = office.card()
    _html, action, sent = settle_box(client, card)
    seen(client, client.post(action, {**sent, "upi": "43000"}))

    response = client.post(action, {**sent, "cash": "43000"})

    assert response.url == address("billing:bill", card)
    (notice,) = notices_of(response)
    assert notice.startswith(f"{office.by.shown_name()} settled this bill on")
    assert notice.endswith("so nothing was saved.")
    assert "UPI &#8377; 43,000.00" in client.get(response.url).text


def test_settle_25_a_settle_from_another_page_says_who_settled_it_and_when(client, office):
    card = office.card()
    _html, first_action, first_sent = settle_box(client, card)
    _html, second_action, second_sent = settle_box(client, card)
    seen(client, client.post(first_action, {**first_sent, "upi": "43000"}))

    response = client.post(second_action, {**second_sent, "upi": "43000"})

    assert response.url == address("billing:bill", card)
    (notice,) = notices_of(response)
    assert notice.startswith(f"{office.by.shown_name()} settled")
    assert notice.endswith("so nothing was saved.")
    assert bills_of(office).count() == 1


def test_settle_25_a_settle_sent_to_a_card_cancelled_first_says_so(client, office):
    card = office.card()
    _html, action, sent = settle_box(client, card)
    cancel_job_card(office.workshop, card.branch, card.pk, office.by, "Customer took the car")

    response = client.post(action, {**sent, "upi": "43000"})

    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == ["This job card is cancelled, so nothing was saved."]
    assert not bills_of(office).exists()


def test_settle_75_a_bill_that_changed_after_the_check_is_refused_with_its_new_total(
    client, office
):
    card = office.card()
    _html, action, sent = settle_box(client, card)
    with_a_check = client.post(action, {**sent, "cash": "40000"})
    assert 'id="settle-check"' in with_a_check.text
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("45000"))

    response = client.post(action, {**sent, "cash": "40000", "checked": "yes"})

    assert response.status_code == 200
    assert "Its total is now 45,000.00." in response.text
    assert "&#8377; 45,000.00" in response.text
    assert not bills_of(office).exists()


@pytest.mark.parametrize(
    ("moved_to", "paid"),
    [
        # Down to what was paid: with no discount, it would save at once on a total nobody saw.
        pytest.param("40000", "40000", id="down, no discount left"),
        # Up: the discount would be worked out on a total nobody saw.
        pytest.param("45000", "40000", id="up, a bigger discount"),
    ],
)
def test_settle_75_a_total_that_moved_before_the_first_send_is_refused(
    client, office, moved_to, paid
):
    card = office.card()
    _html, action, sent = settle_box(client, card)
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal(moved_to))

    response = client.post(action, {**sent, "cash": paid})

    assert response.status_code == 200
    html = response.text
    assert f"Its total is now {int(moved_to):,}.00." in html
    assert 'id="settle-check"' not in html
    # The box opens again, with the stamp of the bill as it is now, and what was typed.
    assert 'id="settle-box" aria-labelledby="settle-title" data-open-now' in html
    again = FormReader("settle-form")
    again.feed(html)
    assert again.sent["seen"] == office.sheet_of(card).stamp != sent["seen"]
    assert again.sent["cash"] == paid
    assert not bills_of(office).exists()


def test_settle_75_a_bill_with_the_same_total_and_another_job_is_refused_then_settled(
    client, office
):
    """A job more and the labour as it was: the total is the same, and the bill is not."""
    card = office.card()
    _html, action, sent = settle_box(client, card)
    JobLineFactory(workshop=office.workshop, job_card=card, text="AC gas refill", done=True)

    response = client.post(action, {**sent, "upi": "43000"})

    assert response.status_code == 200
    html = response.text
    assert "This bill changed while you were settling, so nothing was saved." in html
    assert "Its total is now 43,000.00." in html
    assert "AC gas refill" in sheet_of(html)
    assert not bills_of(office).exists()
    # Sent again, the box settles the bill that its page shows now.
    again = FormReader("settle-form")
    again.feed(html)
    client.post(action, {**again.sent, **again.pressed})
    lines = lines_of(office.workshop, bills_of(office).get())
    assert [line.words for line in lines] == ["Clutch plate replaced", "AC gas refill"]


@pytest.mark.parametrize("cash", ["40000", "4o000"])
def test_settle_18_75_a_bill_that_comes_to_0_by_now_says_that_nothing_was_saved(
    client, office, cash
):
    """Its page has no box any more to say it in (SETTLE-18)."""
    card = office.card()
    _html, action, sent = settle_box(client, card)
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("0"))

    response = client.post(action, {**sent, "cash": cash})

    assert notices_of(response) == ["Nothing was saved."]
    assert "This bill comes to 0.00, so there is nothing to settle." in response.text
    assert 'id="settle-form"' not in response.text
    assert not bills_of(office).exists()


def test_settle_75_a_box_that_comes_back_for_a_slip_also_says_when_its_bill_changed(client, office):
    """Or its next send, with the new stamp, would settle a bill that nobody was told of."""
    card = office.card()
    _html, action, sent = settle_box(client, card)
    JobCard.objects.filter(pk=card.pk).update(labour=Decimal("45000"))

    response = client.post(action, {**sent, "cash": "4o000"})

    assert '<p class="field__error" id="id_cash_error">' in response.text
    assert "This bill changed while you were settling, so nothing was saved." in response.text
    unchanged = client.post(action, {**settle_box(client, card)[2], "cash": "4o000"})
    assert "This bill changed while you were settling" not in unchanged.text


@pytest.mark.parametrize(
    "shown", [pytest.param({}, id="no stamp"), pytest.param({"seen": "43000.00"}, id="not a stamp")]
)
def test_settle_75_a_send_that_does_not_say_what_bill_it_saw_saves_nothing(client, office, shown):
    card = office.card()
    _html, action, sent = settle_box(client, card)
    del sent["seen"]

    response = client.post(action, {**sent, "upi": "43000", "checked": "yes", **shown})

    assert response.status_code == 200
    assert "This bill changed while you were settling, so nothing was saved." in response.text
    assert not bills_of(office).exists()


def test_settle_49_a_get_on_the_settle_address_shows_the_bill_page(client, office):
    card = office.card()
    _html, action, _sent = settle_box(client, card)

    response = client.get(action)

    assert response.status_code == 200
    assert 'id="settle-form"' in response.text


def test_settle_36_a_settled_cards_page_says_who_settled_it_and_every_box_is_locked(client, office):
    card = office.card()
    send(client, card, upi="43000")

    html = client.get(address("jobs:edit", card)).text

    assert 'class="job-settled__title"' in html
    assert f"{office.by.shown_name()}, " in html
    assert "The bill is final, so every box is locked." in html
    assert '<fieldset class="job-form" disabled>' in html
    assert f'href="{address("billing:bill", card)}"' in html
    assert "Cancel job card" not in html
    assert ">Cancelled<" not in html


def test_settle_27_a_save_sent_to_a_settled_card_saves_nothing(client, office):
    card = office.card()
    seen(client, send(client, card, upi="43000")[1])

    response = client.post(address("jobs:edit", card), {"plate": "KL99ZZ9999"})

    assert notices_of(response) == ["This job card is settled, so nothing was saved."]
    card.refresh_from_db()
    assert card.plate != "KL99ZZ9999"


def test_settle_37_a_settled_card_is_never_cancelled(client, office):
    card = office.card()
    send(client, card, upi="43000")

    client.post(address("jobs:cancel", card), {"reason": "By mistake"})

    card.refresh_from_db()
    assert card.status == JobCardStatus.SETTLED


def test_change_20_a_settle_box_left_open_past_midnight_saves_nothing_and_opens_at_today(
    client, office
):
    today = timezone.localdate()
    yesterday = (today - timedelta(days=1)).isoformat()
    card = office.card(admitted_date=today - timedelta(days=9))

    # No discount, so no check would have shown the day (SETTLE-20).
    action, response = send(
        client, card, paid_on=yesterday, page_today=yesterday, cash="43000", upi=""
    )

    assert not bills_of(office).exists()
    assert "This page was opened on" in response.text
    assert 'id="settle-box" aria-labelledby="settle-title" data-open-now' in response.text
    again = FormReader("settle-form")
    again.feed(response.text)
    assert (again.sent["paid_on"], again.sent["page_today"]) == (today.isoformat(),) * 2
    assert again.sent["cash"] == "43000"
    client.post(action, {**again.sent, **again.pressed})
    assert bills_of(office).get().date == today


def test_settle_25_a_repeat_sent_the_next_day_gets_the_same_notice(client, office):
    """The bill was saved in the evening and its answer was lost; in the morning the browser sends
    the same page again. Its day is saved already, so nobody is asked about it (CHANGE-20)."""
    yesterday = timezone.localdate() - timedelta(days=1)
    card = office.card(admitted_date=yesterday - timedelta(days=9))
    _html, action, sent = settle_box(client, card)
    sent |= {"paid_on": yesterday.isoformat(), "cash": "43000"}
    first = seen(client, client.post(action, sent))

    again = client.post(action, sent | {"page_today": yesterday.isoformat()})

    assert notices_of(again) == notices_of(first)
    assert bills_of(office).count() == 1


def test_change_20_yesterday_chosen_on_a_page_of_today_is_saved(client, office):
    yesterday = timezone.localdate() - timedelta(days=1)
    card = office.card(admitted_date=yesterday - timedelta(days=9))

    send(client, card, paid_on=yesterday.isoformat(), cash="43000")

    assert bills_of(office).get().date == yesterday
