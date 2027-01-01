"""The wiring of Follow-up's pages (apps/jobs/follow_up_views.py, docs/rules/follow-up.md): the
Follow-up list with its search and Not coming back, and the note on a job card with its two
buttons. The rules themselves are tested at their services and selectors, in test_follow_up.py; who
may open each page, in tests/test_permissions.py; the menu's row, in
apps/accounts/tests/test_menu.py. The question opening over the list needs a browser:
tests/e2e/test_follow_up.py."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.jobs.models import FollowUpClosed, JobCardStatus, StepKind
from apps.jobs.tests.factories import JobCardFactory, JobCardStepFactory, JobLineFactory
from apps.vehicles.tests.factories import CarFactory, CustomerFactory
from apps.workshops.tests.factories import BranchFactory

pytestmark = pytest.mark.django_db

LIST = reverse("jobs:follow_up_list")
REASON = "Free check. Charge 1,000 on the next visit"


def signed_in(client, role=None):
    member = MembershipFactory(owner=True) if role is None else MembershipFactory(role=role)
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


def a_visit(member, *, status=JobCardStatus.NO_CHARGE, jobs=("Front brake disc",), **values):
    """A visit of a car of this member's workshop that ended, a month ago, with its step: No
    charge with its reason unless told otherwise, Anil KP its customer, and its jobs not done."""
    if "car" not in values:
        values["car"] = CarFactory(workshop=member.workshop, plate="KL07AB1234")
    if "customer" not in values:
        values["customer"] = anil(member)
    values.setdefault("number", "JC-0018")
    card = JobCardFactory(
        workshop=member.workshop,
        status=status,
        admitted_date=timezone.localdate() - timedelta(days=30),
        **values,
    )
    kind = StepKind.NO_CHARGE if status == JobCardStatus.NO_CHARGE else StepKind.SETTLED
    reason = REASON if kind == StepKind.NO_CHARGE else ""
    JobCardStepFactory(
        workshop=member.workshop, job_card=card, kind=kind, by=member.user, reason=reason
    )
    for text in jobs:
        JobLineFactory(workshop=member.workshop, job_card=card, text=text)
    return card


def anil(member):
    return CustomerFactory(workshop=member.workshop, name="Anil KP", contact_number="9000000011")


def back_on(member, visit, **values):
    """The car of that visit, back on a new job card, open unless told otherwise."""
    return JobCardFactory(workshop=member.workshop, car=visit.car, number="JC-0031", **values)


def note_of(html):
    """The follow-up note, as the job card's page sends it, up to the first card over the page."""
    start = html.index('<h2 class="job-follow__title">')
    return html[html.rindex("<div", 0, start) : html.index("<dialog", start)]


def question_of(html):
    start = html.index('id="follow-up-close"')
    return html[html.rindex("<dialog", 0, start) : html.index("</dialog>", start)]


# The Follow-up list.


def test_follow_10_a_row_shows_its_car_visit_customer_phone_day_reason_and_jobs(client, office):
    visit = a_visit(office, jobs=("Front brake disc", "AC gas refill"))

    html = client.get(LIST).text

    row = html[html.index('<article class="car-card follow-card') :]
    row = row[: row.index("</article>")]
    assert f'<h2 class="car-card__car"><a href="{address("jobs:edit", visit)}">' in row
    assert visit.car.name in row
    assert '<span class="plate">KL07AB1234</span>' in row
    assert "JC-0018" in row
    assert "Anil KP" in row
    assert "9000000011" in row
    assert '<span class="sr-only">Visit ended on </span>' in row
    assert f"No charge: {REASON}" in row
    assert row.index("Front brake disc") < row.index("AC gas refill")


def test_follow_10_a_settled_visits_row_has_no_reason_and_a_row_with_no_customer_none(
    client, office
):
    a_visit(office, status=JobCardStatus.SETTLED, customer=None)

    html = client.get(LIST).text

    assert "No charge:" not in html
    assert 'class="car-card__customer"' not in html


def test_follow_10_its_menu_has_not_coming_back_which_asks_for_its_own_car(client, office):
    visit = a_visit(office)

    html = client.get(LIST, {"search": "kl07"}).text

    item = html[html.index('class="card-menu__item"') :]
    item = item[: item.index("</a>")]
    assert f'href="{address("jobs:not_coming_back", visit)}?search=kl07"' in item
    assert 'data-ask="follow-up-close"' in item
    assert (
        f'data-ask-words="{visit.car.name}, KL07AB1234 leaves this list for good. Its jobs not '
        'done stay on its job card."'
    ) in item
    assert item.endswith("Not coming back")
    question = question_of(html)
    assert " open>" not in question
    assert "Keep on the list" in question


def test_follow_13_an_empty_list_says_what_puts_a_car_on_it_with_no_search(client, office):
    html = client.get(LIST).text

    assert "No cars to follow up" in html
    assert "When a visit ends with a job not done, its car comes here until it comes back." in html
    assert 'role="search"' not in html


def test_follow_13_a_search_that_finds_nothing_says_so_with_clear_the_search(client, office):
    a_visit(office)

    html = client.get(LIST, {"search": "zz9"}).text

    assert "No car on the list matches" in html
    assert f'<a class="btn" href="{LIST}">Clear the search</a>' in html


def test_follow_11_the_head_has_the_count_and_the_search_box(client, office):
    a_visit(office)

    html = client.get(LIST).text

    assert '<span class="title-count num">1</span>' in html
    assert 'placeholder="Search plate, name or phone"' in html
    assert 'aria-label="Search the follow-ups"' in html


def test_follow_11_the_search_as_it_is_typed_gets_only_the_list_and_a_tidy_address(client, office):
    customer = anil(office)
    a_visit(office, customer=customer)
    a_visit(
        office,
        customer=customer,
        car=CarFactory(workshop=office.workshop, plate="KL09CD5678"),
        number="JC-0019",
    )

    response = client.get(LIST, {"search": "  9000000011 "}, headers={"HX-Request": "true"})

    html = response.text
    assert "list-head" not in html
    assert response["HX-Replace-Url"] == LIST + "?search=9000000011"
    assert '<p id="follow-up-found" hx-swap-oob="innerHTML">2 cars found</p>' in html


def test_follow_11_htmxs_own_ask_after_back_gets_the_whole_page(client, office):
    a_visit(office)

    html = client.get(
        LIST, headers={"HX-Request": "true", "HX-History-Restore-Request": "true"}
    ).text

    assert "list-head" in html


# Not coming back.


def test_follow_14_a_get_on_not_coming_back_shows_the_list_with_its_question_open(client, office):
    visit = a_visit(office)

    response = client.get(address("jobs:not_coming_back", visit), {"search": "kl07"})

    assert response.status_code == 200
    question = question_of(response.text)
    assert question.startswith('<dialog class="confirm list-question" id="follow-up-close"')
    assert " open>" in question
    assert (
        f"{visit.car.name}, KL07AB1234 leaves this list for good. Its jobs not done stay on its "
        "job card."
    ) in question
    assert f'action="{address("jobs:not_coming_back", visit)}?search=kl07"' in question


def test_follow_14_a_get_for_a_car_no_longer_on_the_list_goes_back_to_the_list(client, office):
    visit = a_visit(office)
    back_on(office, visit)

    response = client.get(address("jobs:not_coming_back", visit), {"search": "kl07"})

    assert response.status_code == 302
    assert response.url == LIST + "?search=kl07"


def test_follow_10_not_coming_back_takes_the_car_off_the_list_and_says_so(client, office):
    visit = a_visit(office)

    response = client.post(address("jobs:not_coming_back", visit) + "?search=kl07")

    assert response.url == LIST + "?search=kl07"
    assert notices_of(response) == ["KL07AB1234 is off the Follow-up list."]
    visit.refresh_from_db()
    assert visit.follow_up_closed == FollowUpClosed.NOT_COMING_BACK
    assert visit.follow_up_closed_by == office.user


def test_follow_10_a_refused_not_coming_back_says_why(client, office):
    visit = a_visit(office)
    back = back_on(office, visit)

    response = client.post(address("jobs:not_coming_back", visit))

    assert notices_of(response) == [
        f"KL07AB1234 came back on {back.number}, so its follow-up shows on that card."
    ]


# The note on a job card.


def test_follow_4_offices_job_card_shows_the_note_with_the_visit_customer_reason_and_jobs(
    client, office
):
    visit = a_visit(office, jobs=("Front brake disc", "AC gas refill"))
    back = back_on(office, visit)

    html = client.get(address("jobs:edit", back)).text

    shown = note_of(html)
    # Its No charge step is from today: the day it ended (FOLLOW-2).
    assert f"Follow-up from {date_format(timezone.localdate())}</h2>" in shown
    assert f'<a href="{address("jobs:edit", visit)}">JC-0018</a>, for Anil KP' in shown
    assert f"No charge: {REASON}" in shown
    assert shown.index("Front brake disc") < shown.index("AC gas refill")
    assert ">Not done<" in shown


def test_follow_4_the_note_comes_under_the_cards_state_and_outside_its_form(client, office):
    visit = a_visit(office)
    back = back_on(office, visit, status=JobCardStatus.COMPLETED)
    JobCardStepFactory(workshop=office.workshop, job_card=back, kind=StepKind.COMPLETED)

    html = client.get(address("jobs:edit", back)).text

    assert html.index('class="job-completed__title"') < html.index('class="job-follow__title"')
    # Before the card's form and outside it, so Enter in a box never presses its buttons.
    assert html.index('class="job-follow__title"') < html.index('<form id="job-form"')
    assert 'name="visit"' not in html[html.index('<form id="job-form"') :]


def test_follow_6_7_each_send_has_the_visits_key_as_its_own_value(client, owner):
    visit = a_visit(owner)
    back = back_on(owner, visit)

    html = client.get(address("jobs:edit", back)).text
    shown = note_of(html)

    assert f'<form method="post" action="{address("jobs:add_inspection", back)}">' in shown
    assert f'<form action="{address("jobs:close_follow_up", back)}" method="post">' in html
    assert shown.count(f'name="visit" value="{visit.pk}"') == 1
    assert html.count(f'name="visit" value="{visit.pk}"') == 2
    assert shown.index("Add the inspection to this card") < shown.index(">Do not show again<")


def test_follow_7_do_not_show_again_asks_first_naming_the_card_that_keeps_the_jobs(client, office):
    visit = a_visit(office)
    back = back_on(office, visit)
    question = 'id="job-close-follow-up" aria-labelledby="job-close-follow-up-title"'

    html = client.get(address("jobs:edit", back)).text

    # A link that opens the question over the page, and is its address with no script.
    asks = f'href="{address("jobs:close_follow_up", back)}" data-dialog-open="job-close-follow-up"'
    assert asks in note_of(html)
    assert f"{question}>" in html
    assert "Do not show this follow-up again?" in html
    assert "The jobs not done stay on JC-0018." in html
    asked = client.get(address("jobs:close_follow_up", back)).text
    assert f"{question} open>" in asked
    visit.refresh_from_db()
    assert visit.follow_up_closed == ""


def test_follow_7_its_address_asks_nothing_when_the_note_is_gone(client, office):
    visit = a_visit(office)
    back = back_on(office, visit)
    client.post(address("jobs:close_follow_up", back), {"visit": visit.pk})

    response = client.get(address("jobs:close_follow_up", back))

    assert response.status_code == 200
    assert '<form id="job-form"' in response.text
    assert "job-close-follow-up" not in response.text


def test_follow_6_a_settled_visits_note_has_no_add_the_inspection(client, office):
    visit = a_visit(office, status=JobCardStatus.SETTLED)
    back = back_on(office, visit)

    shown = note_of(client.get(address("jobs:edit", back)).text)

    assert "Add the inspection" not in shown
    assert "No charge:" not in shown
    assert ">Do not show again<" in shown


def test_follow_4_the_visits_number_has_no_link_when_it_is_in_another_branch(client, office):
    visit = a_visit(office, branch=BranchFactory(workshop=office.workshop))
    back = back_on(office, visit)

    shown = note_of(client.get(address("jobs:edit", back)).text)

    assert "JC-0018, for Anil KP" in shown
    assert address("jobs:edit", visit) not in shown


def test_follow_14_floor_never_sees_the_note(client, floor):
    visit = a_visit(floor)
    back = back_on(floor, visit)

    html = client.get(address("jobs:edit", back)).text

    assert "job-follow" not in html
    assert "Anil KP" not in html


@pytest.mark.parametrize("status", [JobCardStatus.SETTLED, JobCardStatus.CANCELLED])
def test_follow_4_a_card_that_has_ended_shows_no_note(client, office, status):
    visit = a_visit(office)
    reason = "Made by mistake" if status == JobCardStatus.CANCELLED else ""
    back = back_on(office, visit, status=status, cancel_reason=reason)

    html = client.get(address("jobs:edit", back)).text

    assert "job-follow" not in html


def test_follow_6_add_the_inspection_adds_it_and_says_to_type_its_amount(client, office):
    visit = a_visit(office)
    back = back_on(office, visit)

    response = client.post(address("jobs:add_inspection", back), {"visit": visit.pk})

    assert response.url == address("jobs:edit", back)
    assert notices_of(response) == [
        "The inspection of JC-0018 is on this card. Type its amount, as the owners say: 0 when it "
        "is not charged."
    ]
    line = back.job_lines.get()
    assert line.text.startswith("Inspection on ")
    assert line.done
    html = client.get(address("jobs:edit", back)).text
    assert "job-follow" not in html


def test_follow_7_close_closes_it_and_says_so(client, office):
    visit = a_visit(office)
    back = back_on(office, visit)

    response = client.post(address("jobs:close_follow_up", back), {"visit": visit.pk})

    assert response.url == address("jobs:edit", back)
    assert notices_of(response) == ["The follow-up of JC-0018 is closed. It will not show again."]
    visit.refresh_from_db()
    assert visit.follow_up_closed == FollowUpClosed.CLOSED
    response = client.post(address("jobs:close_follow_up", back), {"visit": visit.pk})
    assert notices_of(response)[-1] == "The follow-up of JC-0018 is closed already."


@pytest.mark.parametrize("sent", [{}, {"visit": "not a key"}])
def test_follow_3_a_send_with_no_visit_is_refused_in_plain_words(client, office, sent):
    visit = a_visit(office)
    back = back_on(office, visit)

    response = client.post(address("jobs:close_follow_up", back), sent)

    assert notices_of(response) == [
        "This car's follow-up changed since the page opened, so nothing changed."
    ]
    visit.refresh_from_db()
    assert visit.follow_up_closed == ""


@pytest.mark.parametrize("name", ["jobs:close_follow_up", "jobs:add_inspection"])
def test_follow_14_a_get_of_a_notes_button_shows_the_job_card(client, office, name):
    visit = a_visit(office)
    back = back_on(office, visit)

    response = client.get(address(name, back))

    assert response.status_code == 200
    assert '<form id="job-form"' in response.text
    assert "job-follow__title" in response.text


# NOCHARGE-12 on the page.


def test_nocharge_12_an_owners_undo_is_refused_naming_the_card_with_the_inspection(client, owner):
    visit = a_visit(owner)
    back = back_on(owner, visit)
    client.post(address("jobs:add_inspection", back), {"visit": visit.pk})

    response = client.post(address("jobs:undo_no_charge", visit))

    # The add's own notice waits too: the test never opened the page it went to.
    assert notices_of(response)[-1] == (
        f"Its inspection is on {back.number}, so JC-0018 stays No charge. A check is never "
        "charged twice."
    )
    visit.refresh_from_db()
    assert visit.is_no_charge
