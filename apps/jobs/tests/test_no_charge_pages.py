"""The wiring of No charge and its undo on the job card's page (apps/jobs/views.py,
docs/rules/no-charge.md), and Cancel's words beside it. The rules themselves are tested at
their services, in test_no_charge.py; who may open each page, in tests/test_permissions.py;
the bill page's side, in apps/billing/tests/test_pages.py. The question opening over the page
from the menu needs a browser: tests/e2e/test_job_card.py."""

import re
import threading
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs.models import JobCardStatus, StepKind
from apps.jobs.tests.cards import end_free
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory, JobLineFactory
from apps.jobs.tests.page_reader import answer_no_charge, menu_rows, what_the_page_sends

pytestmark = pytest.mark.django_db

REASON = "Free check, charge 1,000 on the next visit"


def signed_in(client, role=None):
    member = MembershipFactory(owner=True) if role is None else MembershipFactory(role=role)
    member.user.first_name = "Anil"
    member.user.save()
    client.force_login(member.user)
    return member


@pytest.fixture
def office(client):
    return signed_in(client, Role.OFFICE)


@pytest.fixture
def owner(client):
    return signed_in(client)


@pytest.fixture
def floor(client):
    return signed_in(client, Role.FLOOR)


def address(name, card):
    return reverse(name, kwargs={"key": card.pk})


def card_of(member, **values):
    """A card of this member's workshop that comes to 0, unless told otherwise."""
    return JobCardFactory(workshop=member.workshop, number="JC-0007", **values)


def no_charge_card(member, reason=REASON, **values):
    """A card that ended as No charge, with its step and reason, as the service leaves it."""
    card = card_of(member, status=JobCardStatus.NO_CHARGE, **values)
    JobCardStepFactory(
        workshop=member.workshop,
        job_card=card,
        kind=StepKind.NO_CHARGE,
        by=member.user,
        reason=reason,
    )
    return card


def question_of(html, dialog_id):
    """The card over the page with this id, as the page sends it."""
    start = html.index(f'id="{dialog_id}"')
    return html[html.rindex("<dialog", 0, start) : html.index("</dialog>", start)]


# The menu's row.


def test_nocharge_3_offices_menu_has_no_charge_after_bill_and_above_the_line(client, office):
    card = card_of(office)

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Mark Completed", "Bill", "No charge", "Cancel job card"]
    menu = html[html.index('<details class="card-menu job-head__menu">') :]
    assert menu.index(">No charge<") < menu.index('<hr class="card-menu__line">')
    assert f'href="{address("jobs:no_charge", card)}" data-dialog-open="job-no-charge-card"' in menu


def test_nocharge_3_an_owner_has_the_row_too(client, owner):
    card = card_of(owner)

    assert "No charge" in menu_rows(client.get(address("jobs:edit", card)).text, card)


def test_nocharge_3_a_card_that_comes_to_more_than_0_has_no_row(client, office):
    card = card_of(office, labour=Decimal("1500"))

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Mark Completed", "Bill", "Cancel job card"]
    assert "job-no-charge-card" not in html


def test_nocharge_3_floor_never_sees_the_row(client, floor):
    card = card_of(floor)

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Mark Completed"]
    assert "job-no-charge-card" not in html


# The question.


def test_nocharge_5_a_get_shows_the_job_card_with_the_question_open(client, office):
    card = card_of(office)
    JobLineFactory(workshop=office.workshop, job_card=card, text="Coolant hose replacement")
    JobLineFactory(workshop=office.workshop, job_card=card, text="Radiator flush")
    JobLineFactory(workshop=office.workshop, job_card=card, text="Scanner check", done=True)

    response = client.get(address("jobs:no_charge", card))

    assert response.status_code == 200
    question = question_of(response.text, "job-no-charge-card")
    assert question.startswith('<dialog class="confirm" id="job-no-charge-card"')
    assert " open>" in question
    assert "No charge for JC-0007?" in question
    assert (
        f"{card.car.name}, {card.plate}. The customer pays nothing. The card and its number "
        "stay, with the reason, and its 2 jobs not done stay for the car's next visit."
    ) in question
    assert f'action="{address("jobs:no_charge", card)}"' in question
    assert ">Keep job card</a>" in question
    assert '<button class="btn btn--primary" type="submit">No charge</button>' in question


def test_nocharge_5_the_question_names_one_job_not_done_or_none(client, office):
    card = card_of(office)

    html = client.get(address("jobs:edit", card)).text
    assert "The customer pays nothing. The card and its number stay, with the reason.</p>" in html

    JobLineFactory(workshop=office.workshop, job_card=card)
    html = client.get(address("jobs:edit", card)).text
    assert "and its 1 job not done stays for the car's next visit." in html


@pytest.mark.parametrize(
    "values",
    [
        {"labour": Decimal("1500")},
        {"status": JobCardStatus.SETTLED},
        {"status": JobCardStatus.CANCELLED, "cancel_reason": "Made by mistake"},
    ],
)
def test_nocharge_5_a_get_for_a_card_that_may_not_end_so_opens_the_card(client, office, values):
    card = card_of(office, **values)

    response = client.get(address("jobs:no_charge", card))

    assert response.url == address("jobs:edit", card)


def test_nocharge_5_a_refused_reason_comes_back_in_the_question(client, office):
    card = card_of(office)

    response = client.post(address("jobs:no_charge", card), {"reason": "   "})

    assert response.status_code == 200
    question = question_of(response.text, "job-no-charge-card")
    assert " open>" in question
    assert "Type why the customer pays nothing." in question
    card.refresh_from_db()
    assert card.is_open


# Ending a card as No charge.


def test_nocharge_7_the_card_ends_and_its_page_says_no_charge_why_who_and_when(client, office):
    card = card_of(office)

    response = answer_no_charge(client, card, REASON)

    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == ["JC-0007 ended as No charge."]
    html = client.get(address("jobs:edit", card)).text
    assert 'class="job-no-charge__title"' in html
    assert REASON in html
    assert "Anil," in html
    assert "The number JC-0007 stays with this card." in html
    assert '<fieldset class="job-form" disabled>' in html
    assert "Update Job Card" not in html
    # Office has nothing left to do on it: no menu (JOB-65).
    assert "card-menu" not in html


def test_nocharge_7_floor_sees_no_charge_who_and_when_but_never_the_reason(client, floor):
    card = no_charge_card(floor)

    html = client.get(address("jobs:edit", card)).text

    assert 'class="job-no-charge__title"' in html
    assert "Anil," in html
    assert REASON not in html
    assert "1,000" not in html


def test_nocharge_7_a_send_to_a_no_charge_card_is_refused(client, office):
    card = card_of(office)
    html = client.get(address("jobs:edit", card)).text
    answer_no_charge(client, card, REASON)

    response = client.post(address("jobs:edit", card), what_the_page_sends(html, note="Typed"))

    card.refresh_from_db()
    assert card.note == ""
    assert notices_of(response)[-1] == "This job card ended as No charge, so nothing was saved."


def test_nocharge_13_an_old_question_comes_back_on_what_is_true_now(client, office):
    card = card_of(office)
    hose = JobLineFactory(workshop=office.workshop, job_card=card, text="Coolant hose replacement")
    old = question_of(client.get(address("jobs:no_charge", card)).text, "job-no-charge-card")
    seen = re.search(r'name="seen" value="([^"]+)"', old)[1]
    hose.done = True
    hose.save()

    response = client.post(address("jobs:no_charge", card), {"reason": REASON, "seen": seen})

    question = question_of(response.text, "job-no-charge-card")
    assert " open>" in question
    assert (
        "The jobs on this card changed while you were asked, so nothing was saved. Read this "
        "again, then answer."
    ) in question
    assert "Done, with no amount yet: Coolant hose replacement." in question
    # What was typed stays, and the button now answers this question.
    assert f'value="{REASON}"' in question
    card.refresh_from_db()
    assert card.is_open
    now = re.search(r'name="seen" value="([^"]+)"', question)[1]
    client.post(address("jobs:no_charge", card), {"reason": REASON, "seen": now})
    card.refresh_from_db()
    assert card.is_no_charge


def test_nocharge_13_a_second_send_says_the_card_already_ended_so(client, office):
    card = card_of(office)
    answer_no_charge(client, card, REASON)

    response = answer_no_charge(client, card, "Again")

    assert notices_of(response)[-1] == "JC-0007 already ended as No charge."


def test_nocharge_13_a_send_for_a_card_that_comes_to_more_than_0_is_refused(client, office):
    card = card_of(office, labour=Decimal("1500"))

    response = answer_no_charge(client, card, REASON)

    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == [
        "JC-0007 comes to 1,500.00, so it cannot end as No charge. Take the price off first, or "
        "settle its bill."
    ]
    card.refresh_from_db()
    assert card.is_open


@pytest.mark.django_db(transaction=True)
def test_nocharge_1_a_cancel_that_waits_for_a_no_charge_says_the_card_ended_so(client, office):
    """The cancel's page read the card while it was open, then waited for a No charge's lock.
    It never says the card was cancelled."""
    card = card_of(office)
    answers = []

    def cancel():
        try:
            answers.append(client.post(address("jobs:cancel", card), {"reason": "Made by mistake"}))
        finally:
            connection.close()

    thread = threading.Thread(target=cancel)
    with transaction.atomic():
        # A No charge in progress: the card is locked and ended, and not saved yet.
        end_free((office.workshop, card.branch, office.user), card, REASON)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert notices_of(answers[0]) == ["This job card ended as No charge, so nothing was saved."]
    card.refresh_from_db()
    assert (card.status, card.cancel_reason) == (JobCardStatus.NO_CHARGE, "")


# Undo No charge.


def test_nocharge_11_an_owners_menu_on_a_no_charge_card_has_only_the_undo(client, owner):
    card = no_charge_card(owner)

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Undo No charge"]
    assert (
        f'class="card-menu__item card-menu__warn" href="{address("jobs:undo_no_charge", card)}" '
        'data-dialog-open="job-undo-no-charge"'
    ) in html
    assert REASON in html


def test_nocharge_11_a_get_on_the_undo_address_shows_its_question_open(client, owner):
    card = no_charge_card(owner)

    response = client.get(address("jobs:undo_no_charge", card))

    question = question_of(response.text, "job-undo-no-charge")
    assert question.startswith('<dialog class="confirm confirm--warning" id="job-undo-no-charge"')
    assert " open>" in question
    assert "Undo the No charge?" in question
    assert f"{card.car.name}, {card.plate} goes back to Completed, and waits for its bill." in (
        question
    )
    assert ">Keep No charge</a>" in question
    assert '<button class="btn btn--warning" type="submit">Undo No charge</button>' in question


def test_nocharge_11_a_get_on_the_undo_address_of_another_card_opens_it(client, owner):
    card = card_of(owner)

    response = client.get(address("jobs:undo_no_charge", card))

    assert response.url == address("jobs:edit", card)


def test_nocharge_11_an_undo_moves_the_card_back_and_says_so(client, owner):
    card = no_charge_card(owner)

    response = client.post(address("jobs:undo_no_charge", card))

    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == ["JC-0007 is back on the Completed list, waiting for its bill."]
    card.refresh_from_db()
    assert card.is_completed


def test_nocharge_13_a_second_undo_says_the_card_is_already_on_the_list(client, owner):
    card = no_charge_card(owner)
    client.post(address("jobs:undo_no_charge", card))

    response = client.post(address("jobs:undo_no_charge", card))

    assert notices_of(response)[-1] == "JC-0007 is already on the Completed list."


# Cancel's words.


def test_job_50_the_cancel_question_says_what_cancel_is_for(client, office):
    card = card_of(office)

    question = question_of(client.get(address("jobs:cancel", card)).text, "job-cancel-card")

    assert (
        f"{card.car.name}, {card.plate}. For a card made by mistake, or a car that left before "
        "anyone looked at it. The card and its number stay, with the reason. It cannot be "
        "brought back."
    ) in question


def test_job_50_the_cancel_box_has_an_id_of_its_own_beside_the_no_charge_box(client, office):
    # A label names the first box with its id, so two reason boxes with one id would leave the
    # cancel question's box with no name for a screen reader.
    card = card_of(office)

    html = client.get(address("jobs:edit", card)).text

    assert html.count('id="id_reason"') == 1
    assert html.count('id="cancel-reason"') == 1
    no_charge = question_of(html, "job-no-charge-card")
    assert '<label class="field__label" for="id_reason">Reason</label>' in no_charge
    cancel = question_of(html, "job-cancel-card")
    assert '<label class="field__label" for="cancel-reason">Reason</label>' in cancel


def test_job_50_a_refused_cancel_reason_is_tied_to_its_own_box(client, office):
    card = card_of(office)

    html = client.post(address("jobs:cancel", card), {"reason": "  "}).text

    cancel = question_of(html, "job-cancel-card")
    assert (
        'aria-invalid="true" aria-describedby="cancel-reason_error" id="cancel-reason">' in cancel
    )
    assert '<p class="field__error" id="cancel-reason_error">' in cancel
