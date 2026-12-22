"""The wiring of Mark Completed, the Completed list and Undo Completion (apps/jobs/views.py,
docs/rules/completed-list.md), and of a completed card's job card and bill. The rules themselves
are tested at their services and selector, in test_completed.py; who may open each page, in
tests/test_permissions.py. The undo card opening from a menu row needs a browser:
tests/e2e/test_completed_list.py."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.jobs.models import JobCardStatus, StepKind
from apps.jobs.services import mark_completed
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory
from apps.jobs.tests.page_reader import first_button_of, menu_rows, what_the_page_sends
from apps.staff.tests.factories import StaffMemberFactory
from apps.vehicles.tests.factories import CarFactory, CustomerFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

HOME = "/"
LIST = "/completed/"


@pytest.fixture
def office(client):
    member = MembershipFactory(role=Role.OFFICE)
    client.force_login(member.user)
    return member


def signed_in(client, role):
    member = MembershipFactory(role=role)
    client.force_login(member.user)
    return member


def address(name, card):
    return reverse(name, kwargs={"key": card.pk})


def completed_card(member, at=None, **values):
    """A completed card of this member's workshop, with its Completed step, at this moment
    unless told."""
    card = JobCardFactory(workshop=member.workshop, status=JobCardStatus.COMPLETED, **values)
    JobCardStepFactory(
        workshop=member.workshop,
        job_card=card,
        kind=StepKind.COMPLETED,
        by=member.user,
        at=at or timezone.now(),
    )
    return card


def tab_lit(html):
    """The word of the tab bar's lit tab, read in the bar only."""
    start = html.index('<nav class="tab-bar"')
    bar = html[start : html.index("</nav>", start)]
    found = re.search(
        r'aria-current="page">\s*<span class="tab__glyph">.*?tab__label">([^<]+)<', bar, re.S
    )
    return found.group(1) if found else None


# Mark Completed on the board.


@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE, Role.FLOOR])
def test_completed_8_mark_completed_is_the_first_row_of_a_board_cards_menu(client, role):
    member = signed_in(client, role)
    card = JobCardFactory(workshop=member.workshop)

    html = client.get(HOME).text

    assert menu_rows(html, card)[0] == "Mark Completed"
    assert f'formaction="{address("jobs:mark_completed", card)}"' in html


def test_completed_10_mark_completed_comes_back_to_the_board_on_its_chip(client, office):
    mechanic = StaffMemberFactory(workshop=office.workshop)
    card = JobCardFactory(workshop=office.workshop, lead_mechanic=mechanic)
    chip = f"?mechanic={mechanic.pk}"

    response = client.post(address("jobs:mark_completed", card) + chip)

    assert response.status_code == 302
    assert response.url == HOME + chip
    assert notices_of(response) == [f"{card.plate} marked completed."]
    card.refresh_from_db()
    assert card.is_completed


def test_completed_10_mark_completed_keeps_the_boards_search(client, office):
    card = JobCardFactory(workshop=office.workshop)

    response = client.post(address("jobs:mark_completed", card) + "?search=kl00")

    assert response.url == HOME + "?search=kl00"


def test_completed_11_a_card_already_completed_says_so(client, office):
    card = completed_card(office)

    response = client.post(address("jobs:mark_completed", card))

    assert notices_of(response) == [f"{card.plate} is already completed."]


def test_completed_11_a_card_that_has_ended_says_why(client, office):
    card = JobCardFactory(workshop=office.workshop, status=JobCardStatus.SETTLED)

    response = client.post(address("jobs:mark_completed", card))

    assert notices_of(response) == ["This job card is settled, so nothing was saved."]


# Mark Completed in the job card's menu (COMPLETED-12).

KEPT_THEN = '<input type="hidden" name="kept_then" value="completed">'


def completed_from_its_page(client, card, **typed):
    """The job card's page sent as it came, with these boxes typed, by Mark Completed."""
    edit = address("jobs:edit", card)
    return client.post(edit, what_the_page_sends(client.get(edit).text, then="completed", **typed))


def test_completed_12_mark_completed_on_the_job_card_saves_what_was_typed_then_the_board(
    client, office
):
    card = JobCardFactory(workshop=office.workshop)

    response = completed_from_its_page(client, card, **{"job_lines-0-text": "Brake pads replaced"})

    assert response.status_code == 302
    assert response.url == HOME
    assert notices_of(response) == [f"{card.plate} marked completed."]
    card.refresh_from_db()
    assert card.is_completed
    assert card.job_lines.get().text == "Brake pads replaced"


def test_completed_12_a_wrong_box_stops_both_and_forgets_mark_completed(client, office):
    card = JobCardFactory(workshop=office.workshop)

    response = completed_from_its_page(
        client, card, mileage="lots", **{"job_lines-0-text": "Brake pads replaced"}
    )

    assert response.status_code == 200
    assert "Not saved" in response.text
    assert KEPT_THEN not in response.text
    card.refresh_from_db()
    assert card.is_open
    assert not card.job_lines.exists()


def test_completed_12_a_question_keeps_mark_completed_so_its_answer_completes_the_card(
    client, office
):
    other = CarFactory(workshop=office.workshop, plate="KL10AB2000")
    card = JobCardFactory(workshop=office.workshop)

    asked = completed_from_its_page(client, card, plate=other.plate)

    assert asked.status_code == 200
    assert "Move this job card?" in asked.text
    assert KEPT_THEN in asked.text
    card.refresh_from_db()
    assert card.is_open
    answer = what_the_page_sends(asked.text, answers=f"move:move:{other.pk}")
    answered = client.post(address("jobs:edit", card), answer)

    assert answered.url == HOME
    assert notices_of(answered) == [
        f"{other.plate} marked completed. This job card is on {other.name} now."
    ]
    card.refresh_from_db()
    assert (card.car, card.is_completed) == (other, True)


def test_completed_12_a_card_completed_meanwhile_keeps_what_was_typed_and_says_so(client, office):
    card = JobCardFactory(workshop=office.workshop)
    edit = address("jobs:edit", card)
    html = client.get(edit).text
    mark_completed(office.workshop, card.branch, card.pk, office.user)

    response = client.post(
        edit, what_the_page_sends(html, then="completed", note="Wash it before delivery")
    )

    assert response.url == HOME
    assert notices_of(response) == [f"{card.plate} updated. It was already completed."]
    card.refresh_from_db()
    assert (card.is_completed, card.note) == (True, "Wash it before delivery")
    assert card.steps.filter(kind=StepKind.COMPLETED).count() == 1


def test_completed_12_enter_in_a_box_only_saves(client, office):
    html = client.get(address("jobs:edit", JobCardFactory(workshop=office.workshop))).text

    # A browser's Enter presses the form's first submit button, here before the menu's Mark
    # Completed, which names the form from the head. It must be a plain one.
    first_button = first_button_of(html)
    assert "name=" not in first_button
    assert 'tabindex="-1"' in first_button


def test_completed_12_a_role_that_may_not_mark_completed_has_no_row_and_its_send_is_refused(
    client, office, monkeypatch
):
    # A planted role's list: Office may change job cards, and may not mark one completed.
    monkeypatch.setitem(PERMISSIONS, "jobs.mark_completed", frozenset({Role.OWNER, Role.FLOOR}))
    # A priced card, so its menu has no No charge (NOCHARGE-3).
    card = JobCardFactory(workshop=office.workshop, labour=Decimal("3000"))
    edit = address("jobs:edit", card)
    html = client.get(edit).text

    response = client.post(edit, what_the_page_sends(html, then="completed", note="Typed"))

    assert menu_rows(html, card) == ["Bill", "Cancel job card"]
    assert response.status_code == 403
    card.refresh_from_db()
    assert card.is_open
    assert card.note != "Typed"


# The Completed list.


def test_completed_23_the_head_has_the_green_tick_and_the_count(client, office):
    completed_card(office)
    completed_card(office)

    html = client.get(LIST).text

    assert 'class="icon completed-title__tick"' in html
    assert re.search(r'Completed <span class="title-count num">2</span>', html)


def test_completed_26_a_card_shows_its_car_plate_number_customer_and_day(client, office):
    day = timezone.now() - timedelta(days=3)
    card = completed_card(
        office,
        car=CarFactory(workshop=office.workshop, plate="KL07AB1234"),
        number="JC-0027",
        customer=CustomerFactory(workshop=office.workshop, name="Arun Kumar"),
        at=day,
    )

    html = client.get(LIST).text

    assert card.car.name in html
    assert '<span class="plate">KL07AB1234</span>' in html
    assert "JC-0027" in html
    assert "Arun Kumar" in html
    assert date_format(timezone.localtime(day), "DATE_FORMAT") in html


def test_completed_26_a_card_with_no_customer_shows_no_name(client, office):
    completed_card(office)

    html = client.get(LIST).text

    assert "car-card__who" not in html


def test_completed_27_a_card_opens_its_job_card_and_its_menu_has_bill_then_undo(client, office):
    card = completed_card(office)

    html = client.get(LIST).text

    assert f'<h2 class="car-card__car"><a href="{address("jobs:edit", card)}">' in html
    assert menu_rows(html, card) == ["Bill", "Undo Completion"]
    assert f'href="{address("billing:bill", card)}"' in html


def test_completed_25_the_search_as_it_is_typed_gets_only_the_list_and_a_tidy_address(
    client, office
):
    completed_card(office, car=CarFactory(workshop=office.workshop, plate="KL07AB1234"))
    completed_card(office, car=CarFactory(workshop=office.workshop, plate="KL09CD5678"))

    response = client.get(LIST, {"search": "  kl07 "}, headers={"HX-Request": "true"})

    html = response.text
    assert "list-head" not in html
    assert "KL07AB1234" in html
    assert "KL09CD5678" not in html
    assert response["HX-Replace-Url"] == LIST + "?search=kl07"
    assert '<p id="completed-found" hx-swap-oob="innerHTML">1 car found</p>' in html


def test_completed_25_htmxs_own_ask_after_back_gets_the_whole_page(client, office):
    completed_card(office)

    html = client.get(
        LIST, headers={"HX-Request": "true", "HX-History-Restore-Request": "true"}
    ).text

    assert "list-head" in html


def test_completed_28_a_search_that_finds_nothing_says_so_with_clear_the_search(client, office):
    completed_card(office)

    html = client.get(LIST, {"search": "kl99"}).text

    assert "No completed car matches" in html
    assert "Clear the search" in html


def test_completed_28_an_empty_list_says_so_with_no_search(client, office):
    html = client.get(LIST).text

    assert "No cars waiting for their bill" in html
    assert 'role="search"' not in html
    assert f'href="{HOME}">Live board</a>' in html


def test_completed_22_the_pages_keep_the_search(client, office):
    for _ in range(46):
        completed_card(office)

    first = client.get(LIST, {"search": "kl00"}).text
    second = client.get(LIST, {"search": "kl00", "page": "2"}).text

    assert "Page 1 of 2" in first
    assert f'href="{LIST}?search=kl00&amp;page=2"' in first
    assert "Previous" not in first
    assert f'href="{LIST}?search=kl00"' in second
    assert "Next" not in second.split('class="list-pages"')[1]


# Undo Completion.


def test_completed_29_the_undo_address_shows_the_list_with_its_question_open(client, office):
    card = completed_card(office)

    html = client.get(address("jobs:undo_completion", card) + "?search=kl").text

    assert 'id="completed-undo" aria-labelledby="completed-undo-title" open' in html
    assert f"{card.car.name}, {card.plate} goes back on the live board" in html
    assert f'action="{address("jobs:undo_completion", card)}?search=kl"' in html
    assert tab_lit(html) == "Completed"


def test_completed_29_the_undo_address_of_a_card_not_completed_goes_to_the_list(client, office):
    card = JobCardFactory(workshop=office.workshop)

    response = client.get(address("jobs:undo_completion", card) + "?search=kl")

    assert response.url == LIST + "?search=kl"


def test_completed_17_undo_comes_back_to_the_list_with_its_search_and_a_notice(client, office):
    card = completed_card(office)

    response = client.post(address("jobs:undo_completion", card) + "?search=kl&page=2")

    assert response.url == LIST + "?search=kl&page=2"
    assert notices_of(response) == [f"{card.plate} moved back to the workshop floor."]
    card.refresh_from_db()
    assert card.is_open


def test_completed_18_an_undo_of_a_card_already_open_says_so(client, office):
    """Like a second tap, or a list left open after someone else moved the car back."""
    card = JobCardFactory(workshop=office.workshop)

    response = client.post(address("jobs:undo_completion", card))

    assert notices_of(response) == [f"{card.plate} is already on the live board."]


def test_completed_16_a_refused_undo_names_the_open_card_with_a_link_to_it(client, office):
    card = completed_card(office)
    newer = JobCardFactory(workshop=office.workshop, car=card.car)

    response = client.post(address("jobs:undo_completion", card))

    html = response.text
    assert response.status_code == 200
    assert f"This car already has an open job card, {newer.number}" in html
    assert f'<a href="{address("jobs:edit", newer)}">Open {newer.number}</a>' in html
    card.refresh_from_db()
    assert card.is_completed


def test_completed_16_an_open_card_in_another_branch_is_named_with_no_link(client, office):
    card = completed_card(office)
    there = JobCardFactory(
        workshop=office.workshop, branch=BranchFactory(workshop=office.workshop), car=card.car
    )

    html = client.post(address("jobs:undo_completion", card)).text

    assert f"This car already has an open job card, {there.number}" in html
    assert f"Open {there.number}" not in html


# A completed card's job card and bill.


def test_completed_5_a_completed_cards_page_says_who_and_when_and_stays_open(client, office):
    card = completed_card(office)

    html = client.get(address("jobs:edit", card)).text

    assert '<h2 class="job-completed__title">' in html
    assert "It waits for its bill." in html
    assert '<fieldset class="job-form" disabled>' not in html
    assert "CAUTION" not in html


@pytest.mark.parametrize(
    ("role", "lit"),
    [(Role.OWNER, "Completed"), (Role.OFFICE, "Completed"), (Role.FLOOR, "Floor")],
)
def test_job_63_a_completed_cards_page_lights_the_completed_tab(client, role, lit):
    member = signed_in(client, role)
    card = completed_card(member)

    html = client.get(address("jobs:edit", card)).text

    assert tab_lit(html) == lit
    assert html.count('aria-current="page"') == 2  # one in the bar, one in the sidebar


def test_job_63_an_open_cards_page_still_lights_the_home_tab(client, office):
    card = JobCardFactory(workshop=office.workshop)

    assert tab_lit(client.get(address("jobs:edit", card)).text) == "Office"


def test_completed_27_a_completed_cards_bill_lights_the_tab_and_goes_back_to_the_list(
    client, office
):
    card = completed_card(office)

    html = client.get(address("billing:bill", card)).text

    assert tab_lit(html) == "Completed"
    assert f'<a class="back" href="{LIST}">Completed</a>' in html


def test_completed_13_a_completed_cards_bill_offers_its_settle_box(client, office):
    card = completed_card(office, labour=Decimal("43000"))

    html = client.get(address("billing:bill", card)).text

    assert "Settle bill" in html
    assert 'name="cash"' in html
