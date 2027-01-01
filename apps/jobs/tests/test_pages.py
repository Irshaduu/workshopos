"""The wiring of the job card's pages (apps/jobs/views.py). The rules themselves are tested at
their service, selector and form.

Who may open each page, and a record of another workshop: tests/test_permissions.py. Typing
into the open row, the colour choices and the meter need a browser. Browser tests cover only
the key flows (ADR-0033), so these are clicked through by hand. Two parts have tests of their
own: the open row's new names (tests/js/job-card.test.js), and the colour a known plate writes
(tests/e2e/test_job_card.py).
"""

import re
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.forms import model_to_dict
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.core.tests.postgresql import wait_for_a_lock
from apps.jobs import views
from apps.jobs.forms import SEARCH_MAX_LENGTH
from apps.jobs.known_plate_selectors import cars_before_an_answered_save, what_the_answers_did
from apps.jobs.models import (
    ConcernStatus,
    HoldReason,
    JobCard,
    JobCardStatus,
    NumberCounter,
    StepKind,
)
from apps.jobs.services import end_as_settled, lock_job_card, put_on_hold
from apps.jobs.tests.cards import visit
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.jobs.tests.page_reader import (
    first_button_of,
    menu_rows,
    question_of,
    what_the_page_sends,
)
from apps.staff.tests.factories import StaffMemberFactory
from apps.vehicles.models import Car, Colour
from apps.vehicles.services import remove_if_unused
from apps.vehicles.tests.factories import CarFactory, CustomerFactory
from apps.workshops.tests.factories import BranchFactory, first_branch

pytestmark = pytest.mark.django_db

NEW = "/job-cards/new/"
HOME = "/"
VIN = "WBA8E9C50GK123456"
OTHER_VIN = "WBA8E9C50GK654321"


@pytest.fixture
def office(client):
    member = MembershipFactory(role=Role.OFFICE)
    client.force_login(member.user)
    return member


@pytest.fixture
def floor(client):
    member = MembershipFactory(role=Role.FLOOR)
    client.force_login(member.user)
    return member


def address(name, card):
    return reverse(name, kwargs={"key": card.pk})


def new_address(key=None):
    return reverse("jobs:create", kwargs={"key": key or uuid.uuid7()})


def card_of(member, **values):
    return JobCardFactory(workshop=member.workshop, **values)


def cards_of(member):
    return JobCard.objects.for_workshop(member.workshop)


def new_card_page(client):
    """The new card's page, and the address its form sends to."""
    html = client.get(NEW).text
    return html, re.search(r'<form id="job-form"[^>]* action="([^"]+)"', html)[1]


def send_new_card(client, **typed):
    html, action = new_card_page(client)
    boxes = {
        "plate": "KL10AA1000",
        "brand": "BMW",
        "car_model": "520d",
        **typed,
    }
    return client.post(action, what_the_page_sends(html, **boxes))


def send_card(client, card, **typed):
    address_of_card = address("jobs:edit", card)
    html = client.get(address_of_card).text
    return client.post(address_of_card, what_the_page_sends(html, **typed))


# The live board (docs/rules/live-board.md). Its rules are tested at its read (test_board.py)
# and at the hold's services (test_holds.py); these test the pages' wiring.


def test_board_1_the_home_page_is_the_live_board(client, office):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")

    html = client.get(HOME).text

    assert '<h1 class="sr-only" id="board-title">Live board</h1>' in html
    assert "KL10AA1000" in html


def test_board_8_the_cars_name_is_a_real_link_to_its_job_card(client, office):
    card = card_of(office)

    html = client.get(HOME).text

    assert f'<a href="{address("jobs:edit", card)}">{card.car.name}</a>' in html


def test_board_10_a_card_with_no_concern_has_an_empty_ring_with_0(client, office):
    card_of(office)

    html = client.get(HOME).text

    assert (
        '<div class="board-ring board-ring--none" role="img" aria-label="No concerns yet">' in html
    )
    assert '<span class="board-ring__count num">0</span>' in html
    assert "board-ring__fg" not in html


def test_board_10_a_card_with_concerns_has_its_ring_with_the_count(client, office):
    card = card_of(office)
    ConcernFactory(workshop=office.workshop, job_card=card, status=ConcernStatus.FIXED)
    ConcernFactory(workshop=office.workshop, job_card=card)

    html = client.get(HOME).text

    assert '<div class="board-ring" role="img" aria-label="1 of 2 concerns fixed">' in html
    assert '<span class="board-ring__count num">1/2</span>' in html
    assert 'stroke-dasharray="50 100"' in html


SEARCH_FORM = f'<form class="search board-search" role="search" action="{HOME}">'


def search_box(html):
    """The board's search box, as the page shows it."""
    return re.search(r'<input type="search" name="search"[^>]*>', html)[0]


def test_board_5_the_head_has_the_search_and_new_and_no_count(client, office):
    card_of(office)
    card_of(office, hold=HoldReason.PARTS)

    html = client.get(HOME).text

    head = html[html.index('class="board-head"') : html.index('class="chips"')]
    assert SEARCH_FORM in head
    assert 'placeholder="Search plate or car"' in search_box(head)
    assert 'aria-label="Search the board"' in search_box(head)
    assert f'class="btn board-new" href="{NEW}"' in head
    assert "In workshop" not in html
    # The count is on the All chip.
    assert '>All <span class="chips__count num">2</span>' in html


def test_board_7_an_empty_board_says_so_with_the_next_step_and_has_no_chips(client, office):
    html = client.get(HOME).text

    assert "No cars in the workshop" in html
    assert f'class="btn btn--primary" href="{NEW}"' in html
    assert 'class="chips"' not in html
    # Nor a search, as there is no chip row (BOARD-31).
    assert 'role="search"' not in html


def test_board_7_31_floors_empty_board_has_no_head(client, floor):
    """Floor's New is on its tab bar, and an empty board has no search."""
    html = client.get(HOME).text

    assert "No cars in the workshop" in html
    assert "board-head" not in html


def test_board_7_every_car_on_hold_says_so_in_the_first_groups_place(client, office):
    card_of(office, hold=HoldReason.PARTS)

    html = client.get(HOME).text

    assert "Every car is on hold." in html
    assert "board-group--hold" in html


def test_board_2_only_a_screen_reader_hears_the_first_groups_line_and_on_hold_has_its_own(
    client, office
):
    card_of(office)
    card_of(office)
    card_of(office, hold=HoldReason.PARTS)

    html = client.get(HOME).text

    assert '<h2 class="sr-only">Can be worked on <span class="num">2</span></h2>' in html
    assert html.count('<h2 class="board-group') == 1
    on_hold = re.search(r'<h2 class="board-group board-group--hold">.*?</h2>', html)[0]
    assert "#circle-pause" in on_hold
    assert '<span class="board-group__n num">1</span>' in on_hold


def test_job_62_owners_and_office_start_a_card_from_the_board(client, office):
    card_of(office)
    html = client.get(HOME).text

    assert f'class="btn board-new" href="{NEW}"' in html
    assert 'class="tab" href="/job-cards/new/"' not in html


def test_job_62_floor_starts_a_card_from_its_tab_bar(client, floor):
    card_of(floor)
    html = client.get(HOME).text

    assert 'class="tab" href="/job-cards/new/"' in html
    assert "board-new" not in html
    # Its search takes the head's row (BOARD-5).
    assert SEARCH_FORM in html


def test_board_12_the_board_never_shows_the_customer_or_money(client, office):
    customer = CustomerFactory(workshop=office.workshop, name="Arun Kumar")
    card_of(office, customer=customer, labour=Decimal("43219"))

    html = client.get(HOME).text

    assert "Arun Kumar" not in html
    assert customer.contact_number not in html
    # Every way an amount is shown; a comma or a point never appears in a key.
    assert "43,219" not in html
    assert "43219." not in html


def test_board_13_14_the_drawer_holds_each_concern_and_each_job_with_its_mark_and_word(
    client, office
):
    card = card_of(office)
    ConcernFactory(
        workshop=office.workshop, job_card=card, text="Brake noise", status=ConcernStatus.WORKING
    )
    JobLineFactory(workshop=office.workshop, job_card=card, text="Brake disc skim", done=True)
    JobLineFactory(workshop=office.workshop, job_card=card, text="AC gas refill")

    html = client.get(HOME).text

    assert "Car concerns" in html
    assert "Customer concerns" not in html
    assert ">Jobs<" in html
    assert "Job performed" not in html
    assert 'Brake noise<span class="sr-only">, Working</span>' in html
    assert 'Brake disc skim<span class="sr-only">, Done</span>' in html
    assert (
        '<span class="board-st is-not-done"></span><span class="board-item__text">'
        'AC gas refill<span class="sr-only">, Not done</span>'
    ) in html
    assert "No concerns or jobs yet." not in html


def test_board_13_a_drawer_with_nothing_says_so(client, office):
    card_of(office)

    assert "No concerns or jobs yet." in client.get(HOME).text


def test_board_15_rows_past_25_stay_on_the_job_card(client, office):
    card = card_of(office)
    for _ in range(27):
        ConcernFactory(workshop=office.workshop, job_card=card)

    assert "+2 more on the job card" in client.get(HOME).text


def test_board_17_the_address_keeps_the_chip_and_exactly_one_is_lit(client, office):
    ajay = StaffMemberFactory(workshop=office.workshop, name="Ajay")
    card_of(office, lead_mechanic=ajay)
    card_of(office)

    html = client.get(f"{HOME}?mechanic={ajay.pk}").text

    assert html.count('aria-current="true"') == 1
    assert f'href="/?mechanic={ajay.pk}" aria-current="true">Ajay' in html
    assert 'href="/?mechanic=none">No mechanic' in html


def test_board_20_put_on_hold_for_a_car_that_can_be_worked_on_and_take_off_for_one_on_hold(
    client, office
):
    free = card_of(office)
    held = card_of(office, hold=HoldReason.PARTS)

    html = client.get(HOME).text

    assert f'formaction="{address("jobs:hold", free)}" name="hold" value="parts"' in html
    assert f'href="{address("jobs:hold", free)}" data-hold-other' in html
    assert f'formaction="{address("jobs:off_hold", held)}"' in html
    assert f'"{address("jobs:hold", held)}"' not in html
    assert f'"{address("jobs:off_hold", free)}"' not in html


def test_board_21_parts_holds_the_car_at_once(client, office):
    card = card_of(office)

    response = client.post(address("jobs:hold", card), {"hold": "parts"})

    assert (response.status_code, response.url) == (302, HOME)
    assert notices_of(response) == [f"{card.plate} put on hold: Parts."]
    card.refresh_from_db()
    assert card.hold == HoldReason.PARTS


def test_board_21_other_puts_it_on_hold_with_its_note(client, office):
    card = card_of(office)

    response = client.post(
        address("jobs:hold", card), {"hold": "other", "note": "Customer to approve the cost"}
    )

    assert notices_of(response) == [f"{card.plate} put on hold: Customer to approve the cost."]
    card.refresh_from_db()
    assert (card.hold, card.hold_note) == (HoldReason.OTHER, "Customer to approve the cost")


HOLD_CARD_OPEN = 'id="board-hold" aria-labelledby="board-hold-title" open>'


def test_board_21_other_with_no_note_shows_the_board_with_its_card_open_and_the_error(
    client, office
):
    card = card_of(office)

    response = client.post(address("jobs:hold", card), {"hold": "other", "note": "   "})

    assert response.status_code == 200
    assert HOLD_CARD_OPEN in response.text
    assert "Type what the car waits for." in response.text
    assert f'action="{address("jobs:hold", card)}"' in response.text
    card.refresh_from_db()
    assert not card.is_on_hold


def test_board_21_the_hold_page_opens_others_card_for_its_car_with_no_script(client, office):
    card = card_of(office)

    html = client.get(address("jobs:hold", card)).text

    assert HOLD_CARD_OPEN in html
    assert f"{card.car.name}, {card.plate}." in html
    assert f'action="{address("jobs:hold", card)}"' in html
    assert HOLD_CARD_OPEN not in client.get(HOME).text


def test_board_21_the_hold_page_of_a_car_on_hold_goes_to_the_board(client, office):
    card = card_of(office, hold=HoldReason.PARTS)

    response = client.get(address("jobs:hold", card))

    assert (response.status_code, response.url) == (302, HOME)


def test_board_22_take_off_hold_asks_nothing(client, office):
    card = card_of(office, hold=HoldReason.PARTS)

    response = client.post(address("jobs:off_hold", card))

    assert notices_of(response) == [f"{card.plate} taken off hold."]
    card.refresh_from_db()
    assert not card.is_on_hold


def test_board_22_a_get_of_take_off_hold_changes_nothing_and_goes_to_the_board(client, office):
    card = card_of(office, hold=HoldReason.PARTS)

    response = client.get(address("jobs:off_hold", card))

    assert (response.status_code, response.url) == (302, HOME)
    card.refresh_from_db()
    assert card.is_on_hold


def test_board_25_a_send_that_finds_the_car_as_it_already_is_says_so(client, office):
    card = card_of(office)
    # Each send's notice shows on the board it goes to, so the next one has its own.
    client.post(address("jobs:hold", card), {"hold": "parts"}, follow=True)

    again = client.post(address("jobs:hold", card), {"hold": "other", "note": "Paint"})
    assert notices_of(again) == [f"{card.plate} is already on hold: Parts."]

    client.post(address("jobs:off_hold", card), follow=True)
    again = client.post(address("jobs:off_hold", card))
    assert notices_of(again) == [f"{card.plate} is already off hold."]


def test_board_25_an_ended_card_is_refused_in_words(client, office):
    card = card_of(office, status=JobCardStatus.CANCELLED, cancel_reason="Customer left")

    response = client.post(address("jobs:hold", card), {"hold": "parts"})

    assert (response.status_code, response.url) == (302, HOME)
    assert notices_of(response) == ["This job card is cancelled, so nothing was saved."]


def test_board_27_the_board_comes_back_with_the_same_chip(client, office):
    ajay = StaffMemberFactory(workshop=office.workshop, name="Ajay")
    card = card_of(office, lead_mechanic=ajay)
    chip = f"?mechanic={ajay.pk}"

    held = client.post(address("jobs:hold", card) + chip, {"hold": "parts"})
    taken_off = client.post(address("jobs:off_hold", card) + chip)

    assert held.url == taken_off.url == HOME + chip
    html = client.get(HOME + chip).text
    assert f'formaction="{address("jobs:hold", card)}{chip}"' in html
    assert f'href="{address("jobs:hold", card)}{chip}" data-hold-other' in html


@pytest.mark.parametrize(
    ("asked", "back"),
    [("none", "/?mechanic=none"), ("https://example.com", HOME), ("", HOME)],
)
def test_board_17_only_a_chip_the_page_checked_goes_into_the_address(client, office, asked, back):
    card = card_of(office)

    response = client.post(f"{address('jobs:hold', card)}?mechanic={asked}", {"hold": "parts"})

    assert response.url == back


# The search (BOARD-31). Its rule is tested at the board's read (test_board.py).


def test_board_31_the_board_shows_the_cars_found_and_the_box_keeps_the_search(client, office):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    card_of(office, plate="KL20BB2000", car__plate="KL20BB2000")

    html = client.get(HOME, {"search": " kl10  aa "}).text

    assert "KL10AA1000" in html
    assert "KL20BB2000" not in html
    assert 'value="kl10 aa"' in search_box(html)
    assert f'<a class="search__clear" href="{HOME}" aria-label="Clear the search">' in html
    # It lights All, and a chip's address ends it.
    assert f'href="{HOME}" aria-current="true">All' in html
    assert f'href="{HOME}?mechanic=none">No mechanic' in html


def test_board_31_nothing_found_says_so_with_clear_the_search(client, office):
    card_of(office)

    html = client.get(HOME, {"search": "KL99"}).text

    assert "No car on the board matches" in html
    assert f'<a class="btn" href="{HOME}">Clear the search</a>' in html
    assert "board-group" not in html
    assert 'value="KL99"' in search_box(html)


def test_board_31_a_group_with_no_car_found_is_left_out(client, office):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    card_of(office, plate="KL10AA1001", car__plate="KL10AA1001", hold=HoldReason.PARTS)

    html = client.get(HOME, {"search": "KL10AA1001"}).text

    assert "board-group--hold" in html
    assert "Can be worked on" not in html
    assert "Every car is on hold." not in html


def test_board_31_27_the_board_comes_back_with_the_same_search_after_an_action(client, office):
    card = card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    search = "?search=KL10+AA"

    held = client.post(address("jobs:hold", card) + search, {"hold": "parts"})
    taken_off = client.post(address("jobs:off_hold", card) + search)

    assert held.url == taken_off.url == HOME + search
    html = client.get(HOME + search).text
    assert f'formaction="{address("jobs:hold", card)}{search}"' in html
    assert f'href="{address("jobs:hold", card)}{search}" data-hold-other' in html
    # Put On Hold: Other's card keeps it too, with no script.
    page = client.get(address("jobs:hold", card) + search).text
    assert f'action="{address("jobs:hold", card)}{search}"' in page
    assert f'href="{HOME}{search}" data-hold-cancel' in page


def test_board_31_with_a_chip_too_only_the_search_goes_into_the_address(client, office):
    ajay = StaffMemberFactory(workshop=office.workshop, name="Ajay")
    card = card_of(office, lead_mechanic=ajay)

    response = client.post(
        f"{address('jobs:hold', card)}?mechanic={ajay.pk}&search=KL", {"hold": "parts"}
    )

    assert response.url == f"{HOME}?search=KL"


def test_board_31_a_search_longer_than_its_box_takes_is_no_search(client, office):
    card_of(office)

    html = client.get(HOME, {"search": "K" * (SEARCH_MAX_LENGTH + 1)}).text

    assert "No car on the board matches" not in html
    assert "value=" not in search_box(html)
    assert f'maxlength="{SEARCH_MAX_LENGTH}"' in search_box(html)


# The search as it is typed (BOARD-32). Typing, the swap and Back need a browser:
# tests/e2e/test_live_board.py.

#: What htmx sends with an ask from inside the page.
INSIDE = {"HX-Request": "true"}


def test_board_32_the_box_asks_as_it_is_typed_and_htmx_comes_with_it(client, office):
    # An empty board has no search (BOARD-31), so it needs no htmx.
    assert "htmx.min.js" not in client.get(HOME).text
    card_of(office)

    html = client.get(HOME).text

    box = search_box(html)
    assert f'hx-get="{HOME}"' in box
    assert 'hx-trigger="input changed delay:300ms"' in box
    assert 'hx-target="#board-body"' in box
    assert 'hx-swap="innerHTML"' in box
    assert 'hx-sync="this:replace"' in box
    assert 'hx-indicator="#board-progress"' in box
    assert "/static/vendor/htmx/htmx.min.js" in html
    assert '<div id="board-body">' in html
    assert 'class="progress progress--part" id="board-progress" aria-hidden="true"' in html
    # The box's own form still sends the search when Enter is pressed, with no script too.
    assert SEARCH_FORM in html


def test_board_32_an_ask_from_inside_the_page_gets_only_the_board_under_its_head(client, office):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    card_of(office, plate="KL20BB2000", car__plate="KL20BB2000")

    response = client.get(HOME, {"search": " kl10  aa "}, headers=INSIDE)

    html = response.text
    assert "KL10AA1000" in html
    assert "KL20BB2000" not in html
    assert f'href="{HOME}" aria-current="true">All' in html
    # Not the page, nor its head, New or the hold card: they stay as the page has them, and
    # the box keeps what was typed.
    assert "<html" not in html
    assert 'role="search"' not in html
    assert "board-new" not in html
    assert 'id="board-hold"' not in html
    # The address htmx shows, tidy as the board reads the search, with no new step for Back.
    assert response["HX-Replace-Url"] == f"{HOME}?search=kl10+aa"


def test_board_32_htmxs_ask_to_show_the_board_again_after_back_gets_the_whole_page(client, office):
    card_of(office)

    restore = {**INSIDE, "HX-History-Restore-Request": "true"}
    html = client.get(HOME, {"search": "KL"}, headers=restore).text

    assert "<html" in html
    assert SEARCH_FORM in html


def test_board_32_an_emptied_box_gets_the_whole_board_at_its_own_address(client, office):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    card_of(office, plate="KL20BB2000", car__plate="KL20BB2000")

    response = client.get(HOME, {"search": ""}, headers=INSIDE)

    assert "KL10AA1000" in response.text
    assert "KL20BB2000" in response.text
    assert response["HX-Replace-Url"] == HOME


@pytest.mark.parametrize(
    ("search", "words"),
    [
        ("KL10AA", "2 cars found"),
        ("KL10AA1001", "1 car found"),
        ("KL99", "No car on the board matches"),
        ("", ""),
    ],
)
def test_board_32_the_status_line_says_how_many_cars_the_search_found(
    client, office, search, words
):
    card_of(office, plate="KL10AA1000", car__plate="KL10AA1000")
    card_of(office, plate="KL10AA1001", car__plate="KL10AA1001", hold=HoldReason.PARTS)
    card_of(office, plate="KL20BB2000", car__plate="KL20BB2000")

    page = client.get(HOME, {"search": search}).text
    answer = client.get(HOME, {"search": search}, headers=INSIDE).text

    # In the page from the start, so a screen reader hears its words change; and in the
    # answer, out of band, so htmx puts them into that same line.
    assert f'<p class="sr-only" id="board-found" role="status">{words}</p>' in page
    assert f'<p id="board-found" hx-swap-oob="innerHTML">{words}</p>' in answer


def test_board_24_a_save_that_starts_a_concern_says_the_car_is_off_hold_now(client, office):
    card = card_of(office, hold=HoldReason.PARTS)
    concern = ConcernFactory(workshop=office.workshop, job_card=card, text="Oil leak")

    response = send_card(client, card, **{f"concern-{concern.pk}-status": ConcernStatus.WORKING})

    assert notices_of(response) == [f"{card.plate} updated. It is off hold now."]
    card.refresh_from_db()
    assert card.can_be_worked_on


def test_board_24_a_save_that_starts_nothing_says_only_updated(client, office):
    card = card_of(office, hold=HoldReason.PARTS)

    response = send_card(client, card, note="Waiting for the gasket")

    assert notices_of(response) == [f"{card.plate} updated."]
    card.refresh_from_db()
    assert card.is_on_hold


# A new card.


def test_job_57_the_page_is_in_v1s_order_with_its_lists_named_car_concerns_and_jobs(client, office):
    html = client.get(NEW).text

    concerns = '<h2 class="job-sec-name">Car Concerns</h2>'
    jobs = '<h2 class="job-sec-name">Jobs</h2>'
    words = ["Car Details", "Customer &amp; Notes", concerns, jobs]
    assert [html.index(word) for word in words] == sorted(html.index(word) for word in words)
    assert html.index(jobs) < html.index('id="card-total"') < html.index("Save Job Card")
    assert "Customer Concerns" not in html
    assert "Job Performed" not in html


def test_job_68_floor_ticks_a_job_on_its_job_cards_page(client, floor):
    card = card_of(floor)
    line = JobLineFactory(workshop=floor.workshop, job_card=card, text="Wheel alignment")
    html = client.get(address("jobs:edit", card)).text

    assert f'name="job_line-{line.pk}-done"' in html
    assert 'aria-label="Job 1 done"' in html

    send_card(client, card, **{f"job_line-{line.pk}-done": "on"})

    line.refresh_from_db()
    assert line.done


def test_job_68_a_job_unticked_on_the_page_is_saved_not_done(client, office):
    card = card_of(office)
    line = JobLineFactory(
        workshop=office.workshop, job_card=card, text="Wheel alignment", done=True
    )
    sent = what_the_page_sends(client.get(address("jobs:edit", card)).text)

    # An unticked box sends nothing, as a browser does.
    del sent[f"job_line-{line.pk}-done"]
    client.post(address("jobs:edit", card), sent)

    line.refresh_from_db()
    assert not line.done


def test_job_59_the_plate_comes_first(client, office):
    html = client.get(NEW).text

    assert html.index('name="plate"') < html.index('name="brand"') < html.index('name="car_model"')


def test_job_58_a_new_cards_head_says_so(client, office):
    html = client.get(NEW).text

    assert "New Job Card" in html
    assert "Editing:" not in html


def test_job_24_the_date_starts_at_today(client, office):
    html = client.get(NEW).text

    assert f'value="{timezone.localdate().isoformat()}"' in html


def test_job_42_the_forms_address_holds_a_new_key_each_time(client, office):
    _html, first = new_card_page(client)
    _html, second = new_card_page(client)

    assert first != second
    assert uuid.UUID(first.rstrip("/").split("/")[-1]).version == 7


def test_job_45_a_saved_card_stays_open_with_its_notice(client, office):
    response = send_new_card(client)

    card = cards_of(office).get()
    assert response.status_code == 302
    assert response.url == address("jobs:edit", card)
    assert card.number == "JC-0001"
    assert f"Job card {card.number} saved for KL10AA1000." in notices_of(response)


def test_job_1_a_card_saves_what_the_page_typed(client, office):
    mechanic = StaffMemberFactory(workshop=office.workshop, name="Ajay")
    response = send_new_card(
        client,
        plate="kl-10 aa 1000",
        chassis_code="f 30",
        vin="wba 8e9c-50gk 123456",
        colour=Colour.RED,
        mileage="1,32,022",
        lead_mechanic=str(mechanic.pk),
        note="Noise only when cold",
        customer_name="arun k",
        contact_number="+91 90000 00001",
        **{
            "concerns-0-text": "Brake noise",
            "concerns-0-status": ConcernStatus.WORKING,
            "job_lines-0-text": "Brake disc skim",
            "job_lines-0-amount": "2950",
        },
    )

    assert response.status_code == 302
    card = cards_of(office).get()
    car = card.car
    assert (car.plate, car.chassis_code, car.vin) == ("KL10AA1000", "F30", "WBA8E9C50GK123456")
    assert car.colour == Colour.RED
    assert card.mileage == 132022
    assert card.lead_mechanic == mechanic
    assert card.note == "Noise only when cold"
    assert (card.customer.name, card.customer.contact_number) == ("Arun K", "9000000001")
    assert card.concerns.get().status == ConcernStatus.WORKING
    line = card.job_lines.get()
    assert (line.text, line.amount) == ("Brake disc skim", Decimal("2950.00"))
    assert [step.by for step in card.steps.all()] == [office.user, office.user]


@pytest.mark.parametrize("changed", [{}, {"note": "Typed after it"}, {"plate": ""}])
def test_job_42_a_repeat_opens_the_card_saved_first_and_never_says_that_it_saved_more(
    client, office, changed
):
    html, action = new_card_page(client)
    sent = what_the_page_sends(html, plate="KL10AA1000", brand="BMW", car_model="520d")

    client.post(action, sent)
    response = client.post(action, sent | changed)

    card = cards_of(office).get()
    assert response.url == address("jobs:edit", card)
    assert notices_of(response)[-1] == (
        f"This form already made job card {card.number}. Here it is as it is now."
    )
    assert card.note == ""
    assert NumberCounter.objects.for_workshop(office.workshop).get().last_number == 1


def test_job_42_another_plate_with_a_used_key_is_not_saved_and_the_notice_says_so(client, office):
    html, action = new_card_page(client)
    sent = what_the_page_sends(html, plate="KL10AA1000", brand="BMW", car_model="520d")
    client.post(action, sent)

    response = client.post(action, {**sent, "plate": "KL10AB2000"})

    card = cards_of(office).get()
    assert card.plate == "KL10AA1000"
    assert response.url == address("jobs:edit", card)
    assert "so KL10AB2000 was not saved" in notices_of(response)[-1]


def test_a_get_on_a_used_key_opens_the_saved_card(client, office):
    html, action = new_card_page(client)
    client.post(action, what_the_page_sends(html, plate="KL10AA1", brand="BMW", car_model="520d"))

    assert client.get(action).url == address("jobs:edit", cards_of(office).get())


def test_sign_38_a_get_on_a_new_key_starts_a_new_form(client, office):
    assert client.get(new_address()).url == NEW


def test_a_send_with_no_key_starts_again(client, office):
    assert client.post(NEW, {"plate": "KL10AA1000"}).url == NEW
    assert not cards_of(office).exists()


# A refused save.


def test_job_44_a_refused_save_says_how_many_and_names_each(client, office):
    response = send_new_card(
        client,
        plate="",
        vin="WBA",
        **{"concerns-0-text": "x" * 256, "concerns-0-status": "pending"},
    )
    html = response.text

    assert response.status_code == 200
    assert 'data-sound-tag="error"' in html
    assert "Not saved: 3 things to fix. Nothing you typed was lost." in html
    assert "Plate Number: Type the plate." in html
    assert "VIN: A VIN has 17 characters, and this one has 3." in html
    assert f"Concern, {'x' * 256}:" in html
    assert not cards_of(office).exists()


def test_job_44_one_thing_to_fix_says_one(client, office):
    assert "Not saved: 1 thing to fix." in send_new_card(client, plate="").text


def test_job_44_what_was_typed_stays_and_the_error_sits_next_to_its_box(client, office):
    html = send_new_card(
        client,
        vin="WBA",
        note="Noise only when cold",
        customer_name="Arun",
        **{"concerns-0-text": "Oil leak", "concerns-0-status": "working"},
    ).text

    assert 'value="WBA"' in html
    assert "Noise only when cold</textarea>" in html
    assert 'value="Arun"' in html
    assert 'value="Oil leak"' in html
    assert '<option value="working" selected>' in html
    assert 'id="id_vin_error"' in html
    assert 'aria-invalid="true"' in html


def test_job_47_a_refused_page_is_unsaved_from_the_start(client, office):
    assert re.search(r'class="job-head [^"]*is-dirty', send_new_card(client, plate="").text)


def test_job_26_an_error_inside_the_customer_section_opens_it(client, office):
    html = send_new_card(client, contact_number="abc").text

    assert '<details class="job-card job-fold" open>' in html
    assert "Type a phone number, in digits." in html


def test_job_4_a_second_open_card_links_to_the_first_in_this_branch(client, office):
    first = card_of(office, plate="KL10AA1000", car__plate="KL10AA1000", number="JC-0007")

    html = send_new_card(client).text

    assert "This car already has an open job card, JC-0007." in html
    assert f'class="btn job-open-card" href="{address("jobs:edit", first)}"' in html


def test_job_4_a_card_in_another_branch_is_named_with_no_link(client, office):
    there = BranchFactory(workshop=office.workshop)
    first = card_of(
        office, branch=there, plate="KL10AA1000", car__plate="KL10AA1000", number="JC-0007"
    )

    html = send_new_card(client).text

    assert "This car already has an open job card, JC-0007." in html
    assert address("jobs:edit", first) not in html


# A saved card.


def test_job_58_the_head_holds_the_car_the_plate_the_number_and_its_menu_in_order(client, office):
    card = card_of(
        office,
        number="JC-0007",
        plate="KL10AA1000",
        car__plate="KL10AA1000",
        car__car_model__brand__name="BMW",
        car__car_model__name="520d",
    )

    html = client.get(address("jobs:edit", card)).text

    parts = [
        '<span class="job-head__car">BMW 520d</span>',
        '<span class="plate">KL10AA1000</span>',
        '<span class="job-head__number">JC-0007</span>',
        '<span class="job-head__unsaved">Unsaved</span>',
        '<details class="card-menu job-head__menu">',
    ]
    assert [html.index(part) for part in parts] == sorted(html.index(part) for part in parts)
    # The page already says it is the card being changed (v1 said Editing:).
    assert "Editing" not in html
    assert "Update Job Card" in html
    assert "Save Job Card" not in html


def test_job_45_an_update_stays_open_with_its_notice(client, office):
    card = card_of(office)

    response = send_card(client, card, note="Noise only when cold")

    card.refresh_from_db()
    assert card.note == "Noise only when cold"
    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == [f"{card.plate} updated."]


def signed_in(client, role):
    member = MembershipFactory(owner=True) if role == Role.OWNER else MembershipFactory(role=role)
    client.force_login(member.user)
    return member


@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE, Role.FLOOR])
def test_job_67_a_card_on_hold_says_why_and_who_under_its_head(client, role):
    member = signed_in(client, role)
    card = card_of(member)
    put_on_hold(
        member.workshop,
        first_branch(member),
        card.pk,
        member.user,
        hold=HoldReason.OTHER,
        note="Customer to approve the cost",
    )

    html = client.get(address("jobs:edit", card)).text

    # The board's words, then who put it on hold, between the head and the form.
    parts = [
        'id="job-head"',
        '<h2 class="job-held__title">',
        "<p>Customer to approve the cost, today</p>",
        f'<p class="job-state__who">{member.user.shown_name()}, ',
        '<form id="job-form"',
    ]
    assert [html.index(part) for part in parts] == sorted(html.index(part) for part in parts)
    assert '<div class="card card--warning job-state">' in html


def test_job_67_a_card_not_on_hold_has_no_hold_on_its_page(client, office):
    html = client.get(address("jobs:edit", card_of(office))).text

    assert "job-held__title" not in html


@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE, Role.FLOOR])
def test_job_66_copy_ships_hidden_at_the_end_of_the_vins_row_for_every_role(client, role):
    member = signed_in(client, role)

    for html in [client.get(NEW).text, client.get(address("jobs:edit", card_of(member))).text]:
        button = re.search(r'<button class="job-copy"[^>]*>', html)[0]
        assert 'type="button"' in button
        assert 'aria-describedby="job-vin-word"' in button
        # It needs a script and a clipboard, so the page's script shows it.
        assert " hidden" in button
        # The VIN's name, its meter, then Copy at the row's far end, above the box.
        parts = ['id="job-vin-word"', "data-vin-meter", 'id="job-vin-copy"', 'name="vin"']
        assert [html.index(part) for part in parts] == sorted(html.index(part) for part in parts)
        assert '<p class="sr-only" id="job-vin-copied" role="status"' in html
        assert '<p class="field__error" id="job-vin-not-copied" role="alert" hidden>' in html


@pytest.mark.parametrize("status", [JobCardStatus.SETTLED, JobCardStatus.CANCELLED])
def test_job_66_a_locked_card_has_no_copy(client, office, status):
    reason = "Customer left" if status == JobCardStatus.CANCELLED else ""
    card = card_of(office, status=status, cancel_reason=reason, car__vin=VIN)

    html = client.get(address("jobs:edit", card)).text

    assert '<fieldset class="job-form" disabled>' in html
    assert "job-copy" not in html
    assert "job-vin-copied" not in html


def test_job_43_a_page_sent_as_it_came_changes_nothing(client, office):
    customer = CustomerFactory(workshop=office.workshop)
    mechanic = StaffMemberFactory(workshop=office.workshop)
    card = card_of(
        office,
        customer=customer,
        lead_mechanic=mechanic,
        mileage=132022,
        note="A note\nwith two lines",
        car__chassis_code="F30",
        car__colour=Colour.OTHER,
        car__colour_other="#7f1d1d",
    )
    concern = ConcernFactory(workshop=office.workshop, job_card=card, text="Oil leak")
    jobs = [
        JobLineFactory(workshop=office.workshop, job_card=card, **values)
        for values in (
            {"done": True, "amount": Decimal("2950.00")},
            {"amount": Decimal("0")},
            {"put_off": True, "amount": Decimal("499.50")},
            {},
        )
    ]
    before = [model_to_dict(job) | {"later_at": job.later_at} for job in jobs]

    response = send_card(client, card)

    assert response.status_code == 302
    card.refresh_from_db()
    assert card.customer == customer
    assert card.note.split() == ["A", "note", "with", "two", "lines"]
    after = [model_to_dict(job) | {"later_at": job.later_at} for job in card.job_lines.all()]
    assert after == before
    assert card.car.colour_other == "#7f1d1d"
    concern.refresh_from_db()
    assert concern.status == ConcernStatus.PENDING
    assert not card.steps.exists()


def test_job_43_a_page_left_open_never_puts_back_someone_elses_save(client, office):
    card = card_of(office, note="Old", car__chassis_code="F30")
    concern = ConcernFactory(workshop=office.workshop, job_card=card, text="Oil leak")
    address_of_card = address("jobs:edit", card)
    left_open = client.get(address_of_card).text

    # Someone else fixes the note and the chassis code, and marks the concern Fixed.
    send_card(
        client,
        card,
        note="Office's fix",
        chassis_code="G20",
        **{f"concern-{concern.pk}-status": ConcernStatus.FIXED},
    )
    # The page left open saves one new thing.
    client.post(address_of_card, what_the_page_sends(left_open, mileage="5000"))

    card.refresh_from_db()
    assert card.mileage == 5000
    assert card.note == "Office's fix"
    assert card.car.chassis_code == "G20"
    concern.refresh_from_db()
    assert concern.status == ConcernStatus.FIXED
    assert [step.kind for step in card.steps.all()] == [StepKind.CONCERN_FIXED]


def test_job_43_a_row_someone_else_added_stays_and_one_they_removed_stays_removed(client, office):
    card = card_of(office)
    removed = ConcernFactory(workshop=office.workshop, job_card=card, text="Removed")
    address_of_card = address("jobs:edit", card)
    left_open = client.get(address_of_card).text
    removed.delete()
    ConcernFactory(workshop=office.workshop, job_card=card, text="Added")

    response = client.post(address_of_card, what_the_page_sends(left_open, note="Typed"))

    assert response.status_code == 302
    assert [row.text for row in card.concerns.all()] == ["Added"]


def test_job_71_what_was_typed_on_a_row_someone_else_removed_is_named(client, office):
    card = card_of(office)
    workshop = office.workshop
    concern = ConcernFactory(workshop=workshop, job_card=card, text="AC not cooling")
    job = JobLineFactory(workshop=workshop, job_card=card, text="Gas refill")
    marked = ConcernFactory(workshop=workshop, job_card=card, text="Wiper torn")
    untouched = ConcernFactory(workshop=workshop, job_card=card, text="Oil leak")
    emptied = ConcernFactory(workshop=workshop, job_card=card, text="Brake noise")
    address_of_card = address("jobs:edit", card)
    left_open = client.get(address_of_card).text
    boxes = {
        f"concern-{concern.pk}-text": "AC not cooling at idle",
        f"concern-{marked.pk}-status": ConcernStatus.FIXED,
        f"job_line-{job.pk}-done": "on",
        f"concern-{emptied.pk}-text": "",
    }
    for row in (concern, marked, job, untouched, emptied):
        row.delete()

    response = client.post(address_of_card, what_the_page_sends(left_open, note="Typed", **boxes))

    assert notices_of(response) == [
        "AC not cooling was taken off this card while you had it open, so what you typed there "
        "was not saved: AC not cooling at idle. Type it again if it is still needed.",
        "Wiper torn was taken off this card while you had it open, so your change to it was not "
        "saved.",
        "Gas refill was taken off this card while you had it open, so your change to it was not "
        "saved.",
        f"{card.plate} updated.",
    ]
    assert JobCard.objects.get(pk=card.pk).note == "Typed"


def test_job_71_a_row_removed_while_the_save_waited_for_the_card_is_named(
    client, office, monkeypatch
):
    """The page is read before the card is locked, and another save can finish in between."""
    card = card_of(office)
    concern = ConcernFactory(workshop=office.workshop, job_card=card, text="AC not cooling")
    save = views.change_job_card

    def after_another_save(*args, **more):
        concern.delete()
        return save(*args, **more)

    monkeypatch.setattr(views, "change_job_card", after_another_save)
    response = send_card(client, card, **{f"concern-{concern.pk}-text": "AC not cooling at idle"})

    assert "was not saved: AC not cooling at idle." in notices_of(response)[0]


def test_job_71_a_refused_save_names_it_too(client, office):
    """The page comes back without the row, so its words would be gone for good."""
    card = card_of(office)
    concern = ConcernFactory(workshop=office.workshop, job_card=card, text="AC not cooling")
    address_of_card = address("jobs:edit", card)
    left_open = client.get(address_of_card).text
    boxes = {f"concern-{concern.pk}-text": "AC not cooling at idle", "mileage": "50k"}
    concern.delete()

    page = client.post(address_of_card, what_the_page_sends(left_open, **boxes)).text

    assert "was not saved: AC not cooling at idle." in page
    assert "Not saved: 1 thing to fix." in page
    # Every page ends with the hidden notice of a send that did not go, which says it too.
    assert "Nothing you typed was lost." not in page[: page.index('id="not-sent"')]


def test_job_37_a_double_tap_adds_a_new_row_once(client, office):
    card = card_of(office)
    address_of_card = address("jobs:edit", card)
    sent = what_the_page_sends(
        client.get(address_of_card).text,
        **{"concerns-0-text": "Oil leak", "concerns-0-status": "working"},
    )

    client.post(address_of_card, sent)
    client.post(address_of_card, sent)

    assert card.concerns.get().text == "Oil leak"
    assert card.steps.count() == 1


def test_job_37_a_refused_row_shows_its_error_next_to_it(client, office):
    card = card_of(office)
    ConcernFactory(workshop=office.workshop, job_card=card, text="Oil leak")
    second = ConcernFactory(workshop=office.workshop, job_card=card, text="AC not cooling")

    response = send_card(client, card, **{f"concern-{second.pk}-text": "OIL LEAK"})

    html = response.text
    assert response.status_code == 200
    assert f'id="id_concern-{second.pk}-text_error">This is already on the card.</p>' in html
    # And in the list over the form, by the words typed there (JOB-44).
    assert "<li>Concern, OIL LEAK: This is already on the card.</li>" in html
    second.refresh_from_db()
    assert second.text == "AC not cooling"


def test_known_14_a_plate_of_another_car_shows_the_move_question_and_keeps_what_was_typed(
    client, office
):
    other = CarFactory(
        workshop=office.workshop,
        plate="KL10AB2000",
        car_model__brand__name="Audi",
        car_model__name="A4",
    )
    card = card_of(office)

    response = send_card(client, card, plate=other.plate, note="Typed before the question")

    html = response.text
    assert response.status_code == 200
    assert "Move this job card?" in html
    assert "KL10AB2000 is the plate of Audi A4" in html
    assert f'name="answers" value="move:move:{other.pk}"' in html
    assert "Typed before the question</textarea>" in html
    card.refresh_from_db()
    assert card.car != other


def test_known_14_the_answer_moves_the_card(client, office):
    other = CarFactory(workshop=office.workshop, plate="KL10AB2000")
    card = card_of(office)

    response = send_card(client, card, plate=other.plate, answers=f"move:move:{other.pk}")

    assert response.status_code == 302
    card.refresh_from_db()
    assert card.car == other


def test_known_13_an_answer_given_comes_back_with_the_next_question(client, office):
    toyota = CarFactory(
        workshop=office.workshop,
        plate="KL10AA1000",
        car_model__brand__name="Toyota",
        car_model__name="Innova",
    )
    bmw = CarFactory(
        workshop=office.workshop,
        plate="KA01AB1234",
        vin=VIN,
        car_model__brand__name="BMW",
        car_model__name="520d",
    )
    first = f"brand:another:{toyota.pk}"

    html = send_new_card(client, plate="KL10AA1000", vin=VIN, answers=first).text

    assert f'<input type="hidden" name="answers" value="{first}">' in html
    assert f'name="answers" value="vin:same:{bmw.pk}"' in html
    assert "Did it get a new plate, KL10AA1000?" in html
    assert not cards_of(office).exists()


def test_known_13_both_answers_make_the_card(client, office):
    toyota = CarFactory(
        workshop=office.workshop,
        plate="KL10AA1000",
        car_model__brand__name="Toyota",
        car_model__name="Innova",
    )
    bmw = CarFactory(
        workshop=office.workshop,
        plate="KA01AB1234",
        vin=VIN,
        car_model__brand__name="BMW",
        car_model__name="520d",
    )
    asked = send_new_card(client, plate="KL10AA1000", vin=VIN, answers=f"brand:another:{toyota.pk}")
    action = re.search(r'<form id="job-form"[^>]* action="([^"]+)"', asked.text)[1]

    sent = what_the_page_sends(asked.text)
    response = client.post(action, {**sent, "answers": [sent["answers"], f"vin:same:{bmw.pk}"]})

    assert response.status_code == 302
    assert cards_of(office).get().car == bmw


def test_known_12_a_vin_on_a_car_with_an_open_card_is_refused_next_to_the_vin(client, office):
    other = CarFactory(workshop=office.workshop, vin=VIN, car_model__brand__name="BMW")
    open_card = card_of(office, car=other)

    html = send_new_card(client, plate="KL10AA1000", vin=VIN).text

    assert f"which has an open job card, {open_card.number}." in html
    assert 'id="id_vin_error"' in html
    assert address("jobs:edit", open_card) in html


def test_known_4_a_new_cards_plate_box_asks_and_a_saved_cards_does_not(client, office):
    new = client.get(NEW).text
    saved = client.get(address("jobs:edit", card_of(office))).text

    assert 'hx-get="/job-cards/known-plate/"' in new
    assert 'hx-target="#known-plate"' in new
    assert 'hx-sync="this:replace"' in new
    assert '<div class="job-known" id="known-plate" aria-live="polite">' in new
    assert "/static/vendor/htmx/htmx.min.js" in new
    assert "/job-cards/known-plate/" not in saved


def test_known_19_an_error_never_goes_into_a_part_of_a_page_but_a_refused_form_does(client, office):
    # htmx reads this from the page: 40x and 5xx are not swapped, and a form's 422 is (ADR-0016).
    assert """<meta name="htmx-config" content='{"noSwap":[204,304,"40x","5xx"]}'>""" in (
        client.get(NEW).text
    )


def test_known_13_enter_saves_again_and_never_answers(client, office):
    # A browser's Enter presses the form's first submit button, so it must not be an answer.
    toyota = known_toyota(office)

    html = send_new_card(client, plate=toyota.plate).text

    first_button = first_button_of(html)
    assert 'type="submit"' in first_button
    assert "name=" not in first_button
    assert 'tabindex="-1"' in first_button


ANSWERS = r'<button[^>]*name="answers" value="([^"]+)"'
ACTION = r'<form id="job-form"[^>]* action="([^"]+)"'


def known_toyota(member):
    return CarFactory(
        workshop=member.workshop,
        plate="KL10AA1000",
        car_model__brand__name="Toyota",
        car_model__name="Innova",
    )


def a_bmw(member, plate, **values):
    return CarFactory(
        workshop=member.workshop,
        plate=plate,
        car_model__brand__name="BMW",
        car_model__name="520d",
        **values,
    )


def asks_about_another_brand(client, member):
    return send_new_card(client, plate=known_toyota(member).plate)


def asks_about_an_old_plate(client, member):
    car = a_bmw(member, "KL10AA2000")
    visit(member.workshop, car, plate="KA01AB1234")
    return send_new_card(client, plate="KA01AB1234")


def asks_about_a_saved_cards_brand(client, member):
    car = a_bmw(member, "KL10AA1000")
    visit(member.workshop, car)
    return send_card(client, card_of(member, car=car), brand="Toyota")


def asks_about_the_same_car_by_its_vin(client, member):
    a_bmw(member, "KA01AB1234", vin=VIN)
    return send_new_card(client, plate="KL10AA1000", vin=VIN)


def asks_to_check_the_vin(client, member):
    CarFactory(
        workshop=member.workshop,
        plate="KA01AB1234",
        vin=VIN,
        car_model__brand__name="Toyota",
        car_model__name="Innova",
    )
    return send_new_card(client, plate="KL10AA1000", vin=VIN)


def asks_to_check_the_vin_of_a_car_with_none(client, member):
    a_bmw(member, "KL10AA1000")
    return asks_to_check_the_vin(client, member)


def asks_about_another_vin(client, member):
    known = a_bmw(member, "KL10AA1000", vin=VIN)
    return send_new_card(client, plate=known.plate, vin=OTHER_VIN)


def asks_about_another_vin_that_is_on_another_car(client, member):
    a_bmw(member, "KL10AA1000", vin=VIN)
    CarFactory(
        workshop=member.workshop,
        plate="KL07AB1234",
        vin=OTHER_VIN,
        car_model__brand__name="Audi",
        car_model__name="A4",
    )
    return send_new_card(client, plate="KL10AA1000", vin=OTHER_VIN)


def asks_about_a_saved_cards_vin(client, member):
    car = a_bmw(member, "KL10AA1000", vin=VIN)
    visit(member.workshop, car)
    return send_card(client, card_of(member, car=car), vin=OTHER_VIN)


def asks_to_move(client, member):
    other = a_bmw(member, "KL10AB2000")
    return send_card(client, card_of(member), plate=other.plate)


def asks_to_move_from_a_car_with_visits(client, member):
    other = a_bmw(member, "KL10AB2000")
    car = known_toyota(member)
    visit(member.workshop, car)
    return send_card(client, card_of(member, car=car), plate=other.plate)


def asks_to_move_to_an_old_plate(client, member):
    other = a_bmw(member, "KL10AB2000")
    visit(member.workshop, other, plate="KA01AB1234")
    audi = CarFactory(
        workshop=member.workshop,
        plate="KL07AB1234",
        car_model__brand__name="Audi",
        car_model__name="A4",
    )
    return send_card(client, card_of(member, car=audi), plate="KA01AB1234")


def asks_about_a_new_plate(client, member):
    car = a_bmw(member, "KL10AA1000")
    visit(member.workshop, car)
    return send_card(client, card_of(member, car=car), plate="KL10AA1001")


TYPED_WRONG = "If it was typed wrong, fix it below and save again."
FIX_THE_PLATE = f"Check the plate on the car in front of you. {TYPED_WRONG}"
FIX_THE_BRAND = (
    "Check the plate on the car in front of you. If the plate or the brand was typed wrong, fix it "
    "below and save again."
)
FIX_THE_VIN = (
    "Check the plate and the VIN on this car's RC. If one was typed wrong, fix it below and save "
    "again."
)
SAME_OR_ANOTHER = ["The plate is right, same car", "The plate is right, another car"]
BOTH_ARE_RIGHT = ["Both are right"]


@pytest.mark.parametrize(
    ("asks", "title", "words", "buttons"),
    [
        (
            asks_about_another_brand,
            "Check the plate",
            f"KL10AA1000 is the plate of Toyota Innova. You typed BMW 520d. {FIX_THE_BRAND}",
            SAME_OR_ANOTHER,
        ),
        (
            asks_about_an_old_plate,
            "Check the plate",
            "KA01AB1234 was a plate of BMW 520d. Its plate now is KL10AA2000. Last in on "
            f"{{day}}. {FIX_THE_PLATE}",
            SAME_OR_ANOTHER,
        ),
        (
            asks_about_a_saved_cards_brand,
            "Check the plate",
            "BMW 520d, KL10AA1000, has earlier visits. Last in on {day}. You typed Toyota 520d. "
            f"{FIX_THE_BRAND}",
            SAME_OR_ANOTHER,
        ),
        (
            asks_about_the_same_car_by_its_vin,
            "Is this a new plate?",
            "This VIN is on BMW 520d, KA01AB1234. Did it get a new plate, KL10AA1000? If the plate "
            "or the VIN was typed wrong, fix it below and save again.",
            ["Yes, a new plate", "The VIN is right, another car"],
        ),
        (
            asks_to_check_the_vin,
            "Check the VIN",
            f"This VIN is on Toyota Innova, KA01AB1234. {FIX_THE_VIN}",
            BOTH_ARE_RIGHT,
        ),
        (
            asks_about_another_vin,
            "Check the VIN",
            f"KL10AA1000 is the plate of BMW 520d. Its VIN is {VIN}, and you typed {OTHER_VIN}. "
            f"{FIX_THE_VIN}",
            BOTH_ARE_RIGHT,
        ),
        (
            asks_about_another_vin_that_is_on_another_car,
            "Check the VIN",
            f"KL10AA1000 is the plate of BMW 520d. Its VIN is {VIN}, and you typed {OTHER_VIN}. "
            f"This VIN is on Audi A4, KL07AB1234. {FIX_THE_VIN}",
            BOTH_ARE_RIGHT,
        ),
        (
            asks_about_a_saved_cards_vin,
            "Check the VIN",
            "BMW 520d, KL10AA1000, has earlier visits. Last in on {day}. "
            f"Its VIN is {VIN}, and you typed {OTHER_VIN}. {FIX_THE_VIN}",
            BOTH_ARE_RIGHT,
        ),
        (
            asks_to_move,
            "Move this job card?",
            f"KL10AB2000 is the plate of BMW 520d. {TYPED_WRONG}",
            ["Move job card"],
        ),
        (
            asks_to_move_to_an_old_plate,
            "Check the plate",
            "KA01AB1234 was a plate of BMW 520d. Its plate now is KL10AB2000. Last in on "
            f"{{day}}. {FIX_THE_PLATE}",
            SAME_OR_ANOTHER,
        ),
        (
            asks_about_a_new_plate,
            "Is this a new plate?",
            "BMW 520d has the plate KL10AA1000, with earlier visits. Did it get a new plate, "
            f"KL10AA1001? {TYPED_WRONG}",
            ["Yes, a new plate", "No, another car"],
        ),
    ],
)
def test_known_13_a_card_says_what_to_check_and_its_buttons_what_is_right(
    client, office, asks, title, words, buttons
):
    """A person who typed wrong finds no true button, and the words send them to the box."""
    asked = question_of(asks(client, office).text)

    day = date_format(timezone.localdate() - timedelta(days=30), "DATE_FORMAT")
    assert (asked.title, asked.words, asked.buttons) == (title, words.format(day=day), buttons)


A_NEW_PLATE = "A new plate is the car's from today, and its earlier job cards keep theirs."


@pytest.mark.parametrize(
    ("asks", "more"),
    [
        (
            asks_about_another_brand,
            "Same car: it gets the brand and model you typed. Another car: this car takes "
            "KL10AA1000 from Toyota Innova, which keeps its visits.",
        ),
        (
            asks_about_an_old_plate,
            "Same car: its plate is KA01AB1234 again. Another car: this car takes KA01AB1234, and "
            "nothing changes on BMW 520d.",
        ),
        (
            asks_about_a_saved_cards_brand,
            "Same car: it gets the brand and model you typed. Another car: this job card moves "
            "to a new car with KL10AA1000, and BMW 520d keeps its visits.",
        ),
        (
            asks_about_the_same_car_by_its_vin,
            f"{A_NEW_PLATE} Another car: this car keeps the VIN, and the VIN of BMW 520d is asked "
            "again at its next visit.",
        ),
        (asks_to_check_the_vin, "Then the VIN of Toyota Innova is asked again at its next visit."),
        (asks_about_another_vin, "Then the VIN you typed takes the place of the saved one."),
        (
            asks_about_another_vin_that_is_on_another_car,
            "Then the VIN you typed takes the place of the saved one, and the VIN of Audi A4 is "
            "asked again at its next visit.",
        ),
        (
            asks_to_move,
            "NUMBER keeps its number and everything on it, and the car's boxes then show that "
            "car's own.",
        ),
        (
            asks_to_move_to_an_old_plate,
            "Same car: NUMBER moves to BMW 520d with everything on it, and its plate is KA01AB1234 "
            "again. Another car: this car takes KA01AB1234, and nothing changes on BMW 520d.",
        ),
        (
            asks_about_a_new_plate,
            f"{A_NEW_PLATE} Another car: this job card moves to a new car with KL10AA1001, and BMW "
            "520d keeps KL10AA1000.",
        ),
    ],
)
def test_known_13_the_small_words_say_what_each_button_does(client, office, asks, more):
    asked = question_of(asks(client, office).text)

    assert re.sub(r"F-\d+", "NUMBER", asked.more) == more


@pytest.mark.parametrize(
    ("asks", "button", "did"),
    [
        (asks_about_another_brand, 0, "KL10AA1000 is BMW 520d now. It was Toyota Innova."),
        (
            asks_about_another_brand,
            1,
            "It is saved as a new car. The other car, Toyota Innova, has no plate now, and keeps "
            "its visits.",
        ),
        (
            asks_about_an_old_plate,
            0,
            "The plate of BMW 520d is KA01AB1234 now. It was KL10AA2000.",
        ),
        (
            asks_about_an_old_plate,
            1,
            "It is saved as a new car. The other car, BMW 520d, KL10AA2000, stays as it was.",
        ),
        (asks_about_a_saved_cards_brand, 0, "KL10AA1000 is Toyota 520d now. It was BMW 520d."),
        (
            asks_about_a_saved_cards_brand,
            1,
            "It is saved as a new car. The other car, BMW 520d, has no plate now, and keeps its "
            "visits.",
        ),
        (
            asks_about_the_same_car_by_its_vin,
            0,
            "The plate of BMW 520d is KL10AA1000 now. It was KA01AB1234.",
        ),
        (
            asks_about_the_same_car_by_its_vin,
            1,
            "It is saved as a new car. The other car, BMW 520d, KA01AB1234, has no VIN now.",
        ),
        (
            asks_to_check_the_vin,
            0,
            "It is saved as a new car. The other car, Toyota Innova, KA01AB1234, has no VIN now.",
        ),
        # Its own car had no VIN, so there is nothing to say of it.
        (
            asks_to_check_the_vin_of_a_car_with_none,
            0,
            "The other car, Toyota Innova, KA01AB1234, has no VIN now.",
        ),
        (asks_about_another_vin, 0, f"The VIN of BMW 520d is changed. It was {VIN}."),
        (
            asks_about_another_vin_that_is_on_another_car,
            0,
            f"The VIN of BMW 520d is changed. It was {VIN}. The other car, Audi A4, KL07AB1234, "
            "has no VIN now.",
        ),
        (asks_about_a_saved_cards_vin, 0, f"The VIN of BMW 520d is changed. It was {VIN}."),
        (asks_to_move, 0, "This job card is on BMW 520d now."),
        # The car it leaves is not told about: no question named it, and nothing changed on it.
        (asks_to_move_from_a_car_with_visits, 0, "This job card is on BMW 520d now."),
        (
            asks_to_move_to_an_old_plate,
            0,
            "This job card is on BMW 520d now. The plate of BMW 520d is KA01AB1234 now. It was "
            "KL10AB2000.",
        ),
        (
            asks_to_move_to_an_old_plate,
            1,
            "The plate of Audi A4 is KA01AB1234 now. It was KL07AB1234. The other car, BMW 520d, "
            "KL10AB2000, stays as it was.",
        ),
        (
            asks_about_a_new_plate,
            0,
            "The plate of BMW 520d is KL10AA1001 now. It was KL10AA1000.",
        ),
        (
            asks_about_a_new_plate,
            1,
            "It is saved as a new car. The other car, BMW 520d, KL10AA1000, stays as it was.",
        ),
    ],
)
def test_known_21_the_notice_says_what_each_button_did(client, office, asks, button, did):
    asked = asks(client, office).text
    value = re.findall(ANSWERS, asked)[button]
    action = re.search(ACTION, asked)[1]

    response = client.post(action, {**what_the_page_sends(asked), "answers": value})

    assert response.status_code == 302
    (notice,) = notices_of(response)
    saved, _dot, rest = notice.partition(". ")
    assert saved.startswith("Job card JC-") or saved.endswith(" updated")
    assert rest == did


def test_job_68_a_job_typed_again_and_ticked_ticks_the_one_on_the_page(client, office):
    """Only a done job goes on the bill, so the tick is not lost with the repeat (JOB-37)."""
    card = card_of(office)
    JobLineFactory(workshop=office.workshop, job_card=card, text="Oil changed")

    send_card(client, card, **{"job_lines-0-text": "oil changed", "job_lines-0-done": "on"})

    assert [(line.text, line.done) for line in card.job_lines.all()] == [("Oil changed", True)]


def test_known_15_the_question_of_a_car_with_no_plate_says_so(client, office):
    """Another car took its plate (KNOWN-3), and its waiting card gets its new number."""
    car = a_bmw(office, "", vin=VIN)
    visit(office.workshop, car, plate="KL10AA1000")
    card = card_of(office, car=car, plate="KL10AA1000")

    asked = send_card(client, card, plate="KL10BB2000").text

    assert "BMW 520d has no plate now, with earlier visits. Is KL10BB2000 its new plate?" in asked
    assert "no plate now, with earlier visits. Did it" not in asked


def test_known_11_a_car_with_no_plate_is_asked_about_its_new_one(client, office):
    """Another car took its plate (KNOWN-3), and it is found again by its VIN."""
    a_bmw(office, "", vin=VIN)

    asked = send_new_card(client, plate="KL10BB2000", vin=VIN).text

    assert question_of(asked).words.startswith(
        "This VIN is on BMW 520d, no plate now. Is KL10BB2000 its new plate?"
    )
    yes = re.findall(ANSWERS, asked)[0]
    action = re.search(ACTION, asked)[1]
    saved = client.post(action, {**what_the_page_sends(asked), "answers": yes})
    assert notices_of(saved) == [
        "Job card JC-0001 saved for KL10BB2000. The plate of BMW 520d is KL10BB2000 now."
    ]


def test_known_21_a_vin_taken_out_of_a_saved_card_is_told_with_nothing_asked(client, office):
    """A VIN from the wrong RC was refused, and the person empties the box. The car's own VIN goes
    with it, so the notice gives it back to type again."""
    car = a_bmw(office, "KL10AA1000", vin=VIN)
    visit(office.workshop, car)
    card = card_of(office, car=car)
    card_of(office, car=CarFactory(workshop=office.workshop, vin=OTHER_VIN))
    refused = send_card(client, card, vin=OTHER_VIN).text
    assert "which has an open job card" in refused

    saved = client.post(address("jobs:edit", card), what_the_page_sends(refused, vin=""))

    assert notices_of(saved) == [f"KL10AA1000 updated. BMW 520d has no VIN now. It was {VIN}."]


def test_known_21_a_car_with_no_plate_is_named_by_its_job_cards_own(client, office):
    """Another car took its plate while it waits for its bill (KNOWN-3)."""
    car = a_bmw(office, "", vin=VIN)
    visit(office.workshop, car, plate="KL10AA1000")
    card = card_of(office, car=car, plate="KL10AA1000")
    asked = send_card(client, card, brand="Audi", car_model="A4").text
    same = re.findall(ANSWERS, asked)[0]

    saved = client.post(address("jobs:edit", card), {**what_the_page_sends(asked), "answers": same})

    assert notices_of(saved) == ["KL10AA1000 updated. KL10AA1000 is Audi A4 now. It was BMW 520d."]


def test_known_21_a_car_removed_since_the_save_is_left_out(office):
    """Another save moved the card just after this one, and its empty car went (KNOWN-16)."""
    car = a_bmw(office, "KL10AA1000")
    card = card_of(office, car=car)
    before = cars_before_an_answered_save(office.workshop, [f"vin:keep:{car.pk}"], card=card)
    JobCard.objects.filter(pk=card.pk).update(car=CarFactory(workshop=office.workshop))
    remove_if_unused(office.workshop, Car.objects.get(pk=car.pk))

    assert what_the_answers_did(office.workshop, before, card) == []


def test_known_21_an_answer_that_changed_two_things_names_both(client, office):
    """The plate was right for this car, and its brand, model and VIN were typed wrong once."""
    toyota = known_toyota(office)
    toyota.vin = VIN
    toyota.save()
    asked = send_new_card(client, plate=toyota.plate, vin=OTHER_VIN).text
    same = re.findall(ANSWERS, asked)[0]

    saved = client.post(
        re.search(ACTION, asked)[1], {**what_the_page_sends(asked), "answers": same}
    )

    assert notices_of(saved) == [
        "Job card JC-0001 saved for KL10AA1000. KL10AA1000 is BMW 520d now. It was Toyota Innova. "
        f"The VIN of BMW 520d is changed. It was {VIN}."
    ]


def test_job_37_a_tick_on_a_job_the_page_did_not_show_is_named(client, office):
    """Office added the job after Floor opened the page, and Floor types it again, ticked."""
    card = card_of(office)
    address_of_card = address("jobs:edit", card)
    left_open = client.get(address_of_card).text
    JobLineFactory(workshop=office.workshop, job_card=card, text="Oil changed")

    boxes = {"job_lines-0-text": "oil  changed", "job_lines-0-done": "on"}
    response = client.post(address_of_card, what_the_page_sends(left_open, **boxes))

    assert notices_of(response) == [
        "Oil changed was on this card already, not done, so your tick was not saved. Tick it "
        "there if it is done.",
        f"{card.plate} updated.",
    ]
    assert [(line.text, line.done) for line in card.job_lines.all()] == [("Oil changed", False)]


def test_known_13_a_refused_save_forgets_the_answers_so_each_can_be_changed(client, office):
    # An old plate's car has an open card: "same car" is refused, and "another car" is free.
    car = a_bmw(office, "KL10AA2000")
    visit(office.workshop, car, plate="KA01AB1234")
    card_of(office, car=car)
    asked = send_new_card(client, plate="KA01AB1234").text
    same, another = re.findall(ANSWERS, asked)
    action = re.search(ACTION, asked)[1]

    refused = client.post(action, {**what_the_page_sends(asked), "answers": same}).text
    assert "This car already has an open job card" in refused
    assert 'name="answers"' not in refused

    again = client.post(action, what_the_page_sends(refused)).text
    assert question_of(again).title == "Check the plate"

    made = client.post(action, {**what_the_page_sends(again), "answers": another})
    assert made.status_code == 302


def test_known_13_a_refused_move_can_still_be_answered_another_way(client, office):
    other = a_bmw(office, "KL10AB2000")
    visit(office.workshop, other, plate="KA01AB1234")
    card_of(office, car=other)
    asked = send_card(client, card_of(office), plate="KA01AB1234").text
    move, another = re.findall(ANSWERS, asked)
    action = re.search(ACTION, asked)[1]

    refused = client.post(action, {**what_the_page_sends(asked), "answers": move}).text
    assert "This car already has an open job card" in refused
    assert 'name="answers"' not in refused

    again = client.post(action, what_the_page_sends(refused)).text
    assert question_of(again).title == "Check the plate"

    saved = client.post(action, {**what_the_page_sends(again), "answers": another})
    assert saved.status_code == 302


def test_known_10_a_saved_cards_brand_question_names_the_car_not_the_typed_plate(client, office):
    html = asks_about_a_saved_cards_brand(client, office).text

    assert "BMW 520d, KL10AA1000, has earlier visits." in html
    assert "is the plate of" not in html


def test_known_10_an_old_plate_says_the_cars_plate_today(client, office):
    html = asks_about_an_old_plate(client, office).text

    assert "KA01AB1234 was a plate of BMW 520d." in html
    assert "Its plate now is KL10AA2000." in html


def test_known_10_a_question_says_the_day_the_car_was_last_in_in_the_default_style(client, office):
    # docs/DESIGN.md: a date is 3 Mar 2026, unless a line there says otherwise.
    car = a_bmw(office, "KL10AA2000")
    day = date(2026, 3, 3)
    visit(office.workshop, car, plate="KA01AB1234", days_ago=(timezone.localdate() - day).days)

    html = send_new_card(client, plate="KA01AB1234").text

    assert "Last in on 3 Mar 2026." in html


def test_known_15_the_question_says_the_cars_plate_today(client, office):
    html = asks_about_a_new_plate(client, office).text

    assert "BMW 520d has the plate KL10AA1000, with earlier visits." in html
    assert "Did it get a new plate, KL10AA1001?" in html


def test_known_5_a_page_that_comes_back_has_the_plates_answer(client, office):
    car = a_bmw(office, "KL10AA1000", chassis_code="G30")
    customer = CustomerFactory(workshop=office.workshop, name="Arun K", contact_number="9000000001")
    visit(office.workshop, car, customer=customer)

    html = send_new_card(client, plate="KL10AA1000", mileage="50k").text

    assert "Not saved" in html
    holder = html[html.index('id="known-plate"') :]
    assert 'data-chassis_code="G30"' in holder
    assert 'data-customer_name="Arun K"' in holder


def test_known_8_the_page_that_comes_back_to_floor_has_no_customer(client, floor):
    car = a_bmw(floor, "KL10AA1000")
    customer = CustomerFactory(workshop=floor.workshop, name="Arun K", contact_number="9000000001")
    visit(floor.workshop, car, customer=customer)

    html = send_new_card(client, plate="KL10AA1000", mileage="50k").text

    assert "data-known" in html
    assert "Arun K" not in html
    assert "9000000001" not in html


def test_known_9_a_refused_plate_says_its_open_card_once(client, office):
    open_card = card_of(office, car=a_bmw(office, "KL10AA1000"))

    html = send_new_card(client, plate="KL10AA1000").text

    assert f"This car already has an open job card, {open_card.number}." in html
    assert "This car has an open job card" not in html
    assert html.count(address("jobs:edit", open_card)) == 1


def test_job_4_a_move_onto_a_car_with_an_open_card_is_refused_next_to_the_plate(client, office):
    other = a_bmw(office, "KL10AB2000")
    open_card = card_of(office, car=other)

    html = send_card(client, card_of(office), plate=other.plate).text

    assert f"This car already has an open job card, {open_card.number}." in html
    assert 'id="id_plate_error"' in html
    assert address("jobs:edit", open_card) in html


def test_known_7_use_last_visit_ships_hidden_for_office_and_owners(client, office):
    html = client.get(NEW).text

    assert '<button class="job-use-last" id="job-use-last" type="button" hidden>' in html


def test_known_8_floors_page_has_no_use_last_visit(client, floor):
    assert "job-use-last" not in client.get(NEW).text


def test_known_7_the_server_never_sends_words_inside_the_customer_boxes(client, office):
    html = client.get(NEW).text

    for name in ("customer_name", "contact_number"):
        box = re.search(rf'<input[^>]*name="{name}"[^>]*>', html)[0]
        assert "placeholder" not in box


def test_job_23_a_card_keeps_a_person_who_was_turned_off(client, office):
    gone = StaffMemberFactory(workshop=office.workshop, name="Gone", is_active=False)
    card = card_of(office, lead_mechanic=gone)

    html = client.get(address("jobs:edit", card)).text
    response = send_card(client, card, note="Typed")

    assert "Gone, Mechanic, not current" in html
    assert response.status_code == 302
    card.refresh_from_db()
    assert card.lead_mechanic == gone


def test_job_26_a_card_with_nothing_to_show_folds_its_customer_section(client, office):
    html = client.get(address("jobs:edit", card_of(office))).text

    assert '<details class="job-card job-fold">' in html
    assert 'name="customer_name"' in html


def test_job_26_it_opens_for_a_name_a_number_or_a_note(client, office):
    made = {"workshop": office.workshop}
    only_a_name = CustomerFactory(name="Arun", contact_number="", **made)
    only_a_number = CustomerFactory(name="", contact_number="9000000001", **made)
    for card in (
        card_of(office, customer=only_a_name),
        card_of(office, customer=only_a_number),
        card_of(office, note="A note"),
    ):
        assert (
            '<details class="job-card job-fold" open>'
            in client.get(address("jobs:edit", card)).text
        )


def test_job_21_the_heads_dot_shows_the_colour_and_other_goes_to_the_script(client, office):
    red = card_of(office, car__colour=Colour.RED)
    other = card_of(office, car__colour=Colour.OTHER, car__colour_other="#7f1d1d")
    plain = card_of(office)

    red_html, other_html, plain_html = (
        client.get(address("jobs:edit", card)).text for card in (red, other, plain)
    )
    assert '<span class="job-dot paint-red"></span>' in red_html
    assert '<span class="job-dot paint-other" data-paint="#7f1d1d"></span>' in other_html
    assert '<span class="job-dot paint-unset"></span>' in plain_html
    # No rail: the head itself has no colour.
    assert '<div class="job-head" id="job-head">' in red_html


# Floor.


def test_job_54_floors_page_has_no_customer_and_no_price_anywhere(client, floor):
    customer = CustomerFactory(
        workshop=floor.workshop, name="Secret Name", contact_number="9000000001"
    )
    card = card_of(floor, customer=customer, labour=Decimal("2950.00"))

    html = client.get(address("jobs:edit", card)).text

    for hidden in (
        "Secret Name",
        "9000000001",
        "2950",
        "2,950",
        "customer_name",
        "contact_number",
        "labour",
        "Labour",
        "amount",
        "Amount",
        "card-total",
        "&#8377;",
    ):
        assert hidden not in html, hidden
    assert "Customer Name" not in html


def test_job_54_a_floor_send_naming_them_changes_nothing(client, floor):
    customer = CustomerFactory(workshop=floor.workshop, name="Arun")
    card = card_of(floor, customer=customer, labour=Decimal("2950.00"))
    line = card.job_lines.get()
    row = f"job_line-{line.pk}"

    response = send_card(
        client,
        card,
        customer_name="Changed",
        contact_number="",
        **{
            "initial-customer_name": "Arun",
            f"{row}-amount": "1",
            f"initial-{row}-amount": "2950",
            f"{row}-later": "on",
            "job_lines-0-text": "Wheel alignment",
            "job_lines-0-amount": "1",
            "job_lines-0-later": "on",
        },
    )

    assert response.status_code == 302
    card.refresh_from_db()
    assert card.customer == customer
    assert [(job.amount, job.later) for job in card.job_lines.all()] == [
        (Decimal("2950.00"), False),
        (None, False),
    ]


def test_job_54_a_new_card_from_floor_has_no_customer_and_no_price(client, floor):
    send_new_card(
        client,
        customer_name="Invented",
        contact_number="9000000001",
        **{"job_lines-0-text": "Wheel alignment", "job_lines-0-amount": "1"},
    )

    card = cards_of(floor).get()
    assert card.customer is None
    assert card.job_lines.get().amount is None


def test_job_55_floors_section_is_called_workshop_note(client, floor):
    html = client.get(address("jobs:edit", card_of(floor))).text

    assert "Workshop Note" in html
    assert "Anything worth recording about this car" in html
    assert "Customer &amp; Notes" not in html


def test_job_55_floors_section_is_folded_until_it_holds_a_note(client, floor):
    empty = client.get(address("jobs:edit", card_of(floor))).text
    with_a_note = client.get(address("jobs:edit", card_of(floor, note="A note"))).text

    assert '<details class="job-card job-fold">' in empty
    assert '<details class="job-card job-fold" open>' in with_a_note


def test_job_25_floor_may_write_a_note(client, floor):
    card = card_of(floor)

    send_card(client, card, note="Noise only when cold")

    card.refresh_from_db()
    assert card.note == "Noise only when cold"


def test_job_18_floor_may_record_the_chassis_code_and_the_vin(client, floor):
    card = card_of(floor)

    send_card(client, card, chassis_code="f30", vin="WBA8E9C50GK123456")

    card.car.refresh_from_db()
    assert (card.car.chassis_code, card.car.vin) == ("F30", "WBA8E9C50GK123456")


def test_job_50_floor_has_no_cancel_button(client, floor):
    html = client.get(address("jobs:edit", card_of(floor))).text

    assert "Cancel job card" not in html
    assert "jobs/cancel" not in html


# Cancelling.


def test_job_50_office_has_the_button_and_its_card(client, office):
    card = card_of(office, number="JC-0007")

    html = client.get(address("jobs:edit", card)).text

    assert 'data-dialog-open="job-cancel-card"' in html
    assert "Cancel JC-0007?" in html
    assert "Keep job card" in html
    assert f'action="{address("jobs:cancel", card)}"' in html


def test_job_50_a_new_card_has_nothing_to_cancel(client, office):
    assert "Cancel job card" not in client.get(NEW).text


def test_job_50_cancels_address_shows_the_card_with_its_question_open(client, office):
    card = card_of(office, number="JC-0007")

    html = client.get(address("jobs:cancel", card)).text

    assert 'id="job-cancel-card" aria-labelledby="job-cancel-title" open' in html
    assert "Cancel JC-0007?" in html
    # Above the form, so with no script the open card shows near the top, not after every box.
    assert html.index('id="job-cancel-card"') < html.index('<form id="job-form"')
    # Keep job card goes back to the card with no script; dialog.js only closes it.
    assert f'<a class="btn" href="{address("jobs:edit", card)}" data-dialog-close>' in html
    card.refresh_from_db()
    assert card.is_open


def test_job_50_a_card_opened_from_its_menu_is_not_asked_yet(client, office):
    html = client.get(address("jobs:edit", card_of(office))).text

    assert 'aria-labelledby="job-cancel-title">' in html


# The card's menu (JOB-65).


def test_job_65_offices_menu_has_mark_completed_bill_then_cancel_after_a_line(client, office):
    # A priced card: No charge shows only on a card that comes to 0 (NOCHARGE-3).
    card = card_of(office, labour=Decimal("3000"))

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Mark Completed", "Bill", "Cancel job card"]
    menu = html[html.index('<details class="card-menu job-head__menu">') :]
    assert (
        menu.index(">Bill<")
        < menu.index('<hr class="card-menu__line">')
        < menu.index("Cancel job card")
    )
    assert 'class="card-menu__item card-menu__go" type="submit" form="job-form"' in menu
    assert f'href="{address("jobs:cancel", card)}" data-dialog-open="job-cancel-card"' in menu


def test_job_65_floors_menu_has_only_mark_completed(client, floor):
    card = card_of(floor)

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == ["Mark Completed"]
    assert "card-menu__line" not in html


@pytest.mark.parametrize(
    ("status", "rows"),
    [
        (JobCardStatus.COMPLETED, ["Bill", "Cancel job card"]),
        (JobCardStatus.SETTLED, ["Bill"]),
    ],
)
def test_job_65_a_completed_or_settled_cards_menu_for_office(client, office, status, rows):
    # A priced card: No charge shows only on a card that comes to 0 (NOCHARGE-3).
    card = card_of(office, status=status, labour=Decimal("3000"))

    html = client.get(address("jobs:edit", card)).text

    assert menu_rows(html, card) == rows
    # Undo Completion stays on the Completed list (COMPLETED-15).
    assert "Undo Completion" not in html


@pytest.mark.parametrize("status", [JobCardStatus.COMPLETED, JobCardStatus.SETTLED])
def test_job_65_floor_with_nothing_to_do_on_a_card_gets_no_menu(client, floor, status):
    html = client.get(address("jobs:edit", card_of(floor, status=status))).text

    assert "card-menu" not in html


def test_job_65_a_cancelled_card_and_a_new_card_have_no_menu(client, office):
    card = card_of(office)
    client.post(address("jobs:cancel", card), {"reason": "Customer left"})

    assert "card-menu" not in client.get(address("jobs:edit", card)).text
    assert "card-menu" not in client.get(NEW).text


# Bill, while something typed is not saved (JOB-72).

KEPT_BILL = '<input type="hidden" name="kept_then" value="bill">'


def bill_of(card):
    return reverse("billing:bill", kwargs={"key": card.pk})


def bill_from_its_page(client, card, **typed):
    """The job card's page sent as it came, with these boxes typed, by its menu's Bill."""
    edit = address("jobs:edit", card)
    return client.post(edit, what_the_page_sends(client.get(edit).text, then="bill", **typed))


def its_amount(card, typed):
    """The box of the amount of the card's one job, with this typed in it."""
    return {f"job_line-{card.job_lines.get().pk}-amount": typed}


@pytest.mark.parametrize("status", [JobCardStatus.OPEN, JobCardStatus.COMPLETED])
def test_job_72_bill_saves_what_was_typed_then_opens_the_bill(client, office, status):
    card = card_of(office, status=status, labour=Decimal("3000"))

    response = bill_from_its_page(client, card, **its_amount(card, "43000"))

    assert response.status_code == 302
    assert response.url == bill_of(card)
    assert notices_of(response) == [f"{card.plate} updated."]
    card.refresh_from_db()
    # It only saves: Bill completes nothing.
    assert (card.job_lines.get().amount, card.status) == (Decimal("43000"), status)


def test_job_72_a_wrong_box_stops_both_and_forgets_bill(client, office):
    card = card_of(office, labour=Decimal("3000"))

    response = bill_from_its_page(client, card, mileage="lots", **its_amount(card, "43000"))

    assert response.status_code == 200
    assert "Not saved: 1 thing to fix." in response.text
    assert KEPT_BILL not in response.text
    assert card.job_lines.get().amount == Decimal("3000")


def test_job_72_a_question_keeps_bill_so_its_answer_opens_it(client, office):
    other = CarFactory(workshop=office.workshop, plate="KL10AB2000")
    card = card_of(office, labour=Decimal("3000"))

    asked = bill_from_its_page(client, card, plate=other.plate)

    assert "Move this job card?" in asked.text
    assert KEPT_BILL in asked.text
    answer = what_the_page_sends(asked.text, answers=f"move:move:{other.pk}")
    answered = client.post(address("jobs:edit", card), answer)
    assert answered.url == bill_of(card)
    card.refresh_from_db()
    assert card.car == other


@pytest.mark.parametrize(("asked_by", "tapped"), [("completed", "bill"), ("bill", "completed")])
def test_job_72_the_row_tapped_on_a_question_wins_over_the_one_it_kept(
    client, office, asked_by, tapped
):
    # Mark Completed asked, and the person taps Bill in the menu in place of an answer, or the
    # other way round: only what was tapped happens.
    other = CarFactory(workshop=office.workshop, plate="KL10AB2000")
    card = card_of(office, labour=Decimal("3000"))
    edit = address("jobs:edit", card)
    typed = what_the_page_sends(client.get(edit).text, then=asked_by, plate=other.plate)
    asked = client.post(edit, typed)
    assert f'name="kept_then" value="{asked_by}"' in asked.text

    sent = what_the_page_sends(asked.text, then=tapped, answers=f"move:move:{other.pk}")
    response = client.post(edit, sent)

    card.refresh_from_db()
    assert response.url == (bill_of(card) if tapped == "bill" else HOME)
    assert card.is_completed is (tapped == "completed")


def test_job_72_a_card_settled_meanwhile_says_so_and_saves_nothing(client, office):
    card = card_of(office, labour=Decimal("3000"))
    edit = address("jobs:edit", card)
    html = client.get(edit).text
    with transaction.atomic():
        end_as_settled(lock_job_card(office.workshop, card.branch, card.pk), office.user)

    response = client.post(
        edit, what_the_page_sends(html, then="bill", **its_amount(card, "43000"))
    )

    assert response.url == edit
    assert notices_of(response) == ["This job card is settled, so nothing was saved."]
    assert card.job_lines.get().amount == Decimal("3000")


@pytest.mark.parametrize(
    ("status", "saves"),
    [
        (JobCardStatus.OPEN, True),
        (JobCardStatus.COMPLETED, True),
        (JobCardStatus.SETTLED, False),
    ],
)
def test_job_72_bill_is_a_link_with_a_button_that_saves_beside_it(client, office, status, saves):
    # The page shows one of the two (job-card.css). A settled card is locked: only the link.
    card = card_of(office, status=status, labour=Decimal("3000"))

    html = client.get(address("jobs:edit", card)).text

    opens = " job-bill--opens" if saves else ""
    assert f'<a class="card-menu__item{opens}" href="{bill_of(card)}">' in html
    button = (
        '<button class="card-menu__item job-bill--saves" type="submit" form="job-form" '
        'name="then" value="bill">'
    )
    assert (button in html) is saves
    if saves:
        # Enter presses a form's first submit button, so a plain one comes before both.
        assert "name=" not in first_button_of(html)


def test_job_72_a_role_that_sees_no_bill_has_no_row_and_its_send_is_refused(client, floor):
    card = card_of(floor)
    edit = address("jobs:edit", card)
    html = client.get(edit).text

    response = client.post(edit, what_the_page_sends(html, then="bill", note="Typed"))

    assert "job-bill" not in html
    assert response.status_code == 403
    card.refresh_from_db()
    assert card.note == ""


def test_job_50_a_reason_must_be_typed_and_the_card_opens_again(client, office):
    card = card_of(office)

    response = client.post(address("jobs:cancel", card), {"reason": "  "})

    assert response.status_code == 200
    assert "Type why this job card is cancelled." in response.text
    assert 'id="job-cancel-card" aria-labelledby="job-cancel-title" open' in response.text
    card.refresh_from_db()
    assert card.is_open


def test_job_49_cancelling_keeps_the_card_with_its_notice(client, office):
    card = card_of(office, number="JC-0007")

    response = client.post(address("jobs:cancel", card), {"reason": "Customer left"})

    card.refresh_from_db()
    assert card.status == JobCardStatus.CANCELLED
    assert response.url == address("jobs:edit", card)
    assert notices_of(response) == ["JC-0007 cancelled."]
    assert card.steps.get().by == office.user


def test_job_51_a_cancelled_cards_page_says_why_who_and_when_and_every_box_is_locked(
    client, office
):
    office.user.first_name = "Anil"
    office.user.save()
    card = card_of(office, number="JC-0007")
    client.post(address("jobs:cancel", card), {"reason": "Customer left"})

    html = client.get(address("jobs:edit", card)).text

    assert "Cancelled" in html
    assert "Customer left" in html
    assert "Anil," in html
    assert "The number JC-0007 stays with this card." in html
    assert '<fieldset class="job-form" disabled>' in html
    assert "Update Job Card" not in html
    assert "Cancel job card" not in html
    assert "data-row-template" not in html


def test_job_51_a_send_to_a_cancelled_card_is_refused(client, office):
    card = card_of(office)
    html = client.get(address("jobs:edit", card)).text
    client.post(address("jobs:cancel", card), {"reason": "Customer left"})

    response = client.post(address("jobs:edit", card), what_the_page_sends(html, note="Typed"))

    card.refresh_from_db()
    assert card.note == ""
    assert notices_of(response)[-1] == "This job card is cancelled, so nothing was saved."


def test_job_51_a_second_cancel_changes_nothing(client, office):
    card = card_of(office)
    client.post(address("jobs:cancel", card), {"reason": "First"})

    response = client.post(address("jobs:cancel", card), {"reason": "Second"})

    card.refresh_from_db()
    assert card.cancel_reason == "First"
    assert response.status_code == 302


@pytest.mark.django_db(transaction=True)
def test_settle_37_a_cancel_that_waits_for_a_settle_says_the_card_is_settled(client, office):
    """The cancel's page read the card while it was open, then waited for a settle's lock."""
    card = card_of(office)
    answers = []

    def cancel():
        try:
            answers.append(client.post(address("jobs:cancel", card), {"reason": "Customer left"}))
        finally:
            connection.close()

    thread = threading.Thread(target=cancel)
    with transaction.atomic():
        # A settle in progress: the card is locked and settled, and not saved yet.
        end_as_settled(lock_job_card(office.workshop, card.branch, card.pk), office.user)
        thread.start()
        wait_for_a_lock()
    thread.join()

    assert notices_of(answers[0]) == ["This job card is settled, so nothing was saved."]
    card.refresh_from_db()
    assert (card.status, card.cancel_reason) == (JobCardStatus.SETTLED, "")


def test_job_51_a_get_on_the_cancel_address_shows_the_card(client, office):
    card = card_of(office)

    response = client.get(address("jobs:cancel", card))

    assert response.status_code == 200
    assert card.is_open


# A role that may not save.


def test_job_56_a_read_only_role_sees_the_board_and_no_new_button(client, office, monkeypatch):
    # A planted role's list: it may look at the board and may not save.
    monkeypatch.setitem(PERMISSIONS, "jobs.save_job_card", frozenset({Role.OWNER, Role.FLOOR}))
    monkeypatch.setitem(PERMISSIONS, "jobs.cancel_job_card", frozenset({Role.OWNER}))
    card = card_of(office)

    html = client.get(HOME).text

    assert card.plate in html
    assert NEW not in html
    assert client.get(NEW).status_code == 403
    assert client.get(address("jobs:edit", card)).status_code == 403
    assert client.post(address("jobs:edit", card), {"note": "Typed"}).status_code == 403


def test_job_2_each_page_works_in_this_branch(client, office):
    send_new_card(client)

    assert cards_of(office).get().branch == first_branch(cards_of(office).get())


# The lit tab.


def bar_of(response):
    # Its own end: the live board holds another <nav>, its chips.
    html = response.text
    start = html.index('<nav class="tab-bar"')
    return html[start : html.index("</nav>", start)]


def test_job_63_a_job_cards_page_lights_the_home_tab(client, office):
    card = card_of(office)

    for page_address in (NEW, address("jobs:edit", card)):
        bar = bar_of(client.get(page_address))

        assert '<a class="tab" href="/" aria-current="page">' in bar
        assert bar.count('aria-current="page"') == 1
        assert "data-lit" not in bar


def test_job_63_floors_new_card_lights_its_new_tab_and_a_saved_card_its_home_tab(client, floor):
    card = card_of(floor)

    bar = bar_of(client.get(NEW))
    assert '<a class="tab" href="/job-cards/new/" aria-current="page">' in bar
    assert bar.count('aria-current="page"') == 1

    bar = bar_of(client.get(address("jobs:edit", card)))
    assert '<a class="tab" href="/" aria-current="page">' in bar
    assert bar.count('aria-current="page"') == 1


def test_job_68_43_a_save_keeps_every_tick_it_did_not_change(client, office):
    card = card_of(office)
    done = JobLineFactory(
        workshop=office.workshop, job_card=card, text="General service", done=True
    )
    JobLineFactory(workshop=office.workshop, job_card=card, text="Battery fitting")

    send_card(client, card, note="Customer waits")

    done.refresh_from_db()
    assert done.done
