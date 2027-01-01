"""The names that a concern's and a job's box offer, and the mark of a job with a word that nobody
knows (apps/jobs/names_selectors.py, names_views.py, docs/rules/names.md). Which names fit is tested
in apps/core/tests/test_ready_names.py, and the box in a real browser in tests/e2e/test_names.py."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.jobs.models import JobCardStatus
from apps.jobs.names_selectors import concerns_offered, jobs_offered, jobs_to_check
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def workshop():
    return WorkshopFactory()


def typed_on_cards(workshop, text, times=2, *, rows=JobLineFactory, **card):
    """These words on so many job cards."""
    for _ in range(times):
        job_card = JobCardFactory(workshop=workshop, **card)
        rows(workshop=workshop, job_card=job_card, text=text)


def jobs(workshop, typed):
    return [one.name for one in jobs_offered(workshop, typed)]


def test_name_2_a_job_is_offered_once_two_job_cards_have_it(workshop):
    """So a slip, or a sentence about one car, is offered to nobody."""
    typed_on_cards(workshop, "Bodykit alignment", times=1)
    assert jobs(workshop, "bodykit") == []

    typed_on_cards(workshop, "Bodykit alignment", times=1)
    assert jobs(workshop, "bodykit") == ["Bodykit alignment"]


def test_name_2_and_4_two_cards_with_other_capitals_have_one_name(workshop):
    """In the capitals that most of them have."""
    typed_on_cards(workshop, "BODYKIT alignment", times=1)
    typed_on_cards(workshop, "Bodykit alignment", times=1)
    assert [name.lower() for name in jobs(workshop, "bodykit")] == ["bodykit alignment"]

    typed_on_cards(workshop, "Bodykit alignment", times=1)
    assert jobs(workshop, "bodykit") == ["Bodykit alignment"]


def test_name_3_the_names_used_most_in_the_last_12_months_come_first(workshop):
    old = timezone.localdate() - timedelta(days=366)
    typed_on_cards(workshop, "Spoiler painting", times=4, admitted_date=old)
    typed_on_cards(workshop, "Spoiler welding", times=2)
    typed_on_cards(workshop, "Spoiler fitting", times=3)

    assert jobs(workshop, "spoiler")[:3] == [
        "Spoiler fitting",
        "Spoiler welding",
        "Spoiler painting",
    ]
    # Then the ready list's.
    assert jobs(workshop, "spoiler")[3] == "Spoiler replacement"


def test_name_5_only_this_workshops_words_from_every_branch_and_from_no_cancelled_card(workshop):
    typed_on_cards(WorkshopFactory(), "Bodykit alignment")
    typed_on_cards(
        workshop, "Bodykit alignment", status=JobCardStatus.CANCELLED, cancel_reason="By mistake"
    )
    assert jobs(workshop, "bodykit") == []

    typed_on_cards(workshop, "Bodykit alignment", times=1)
    typed_on_cards(workshop, "Bodykit alignment", times=1, branch=BranchFactory(workshop=workshop))
    assert jobs(workshop, "bodykit") == ["Bodykit alignment"]


@pytest.mark.parametrize(
    "private",
    [
        "Bodykit, call 90000 00001",
        "Bodykit, call 9000000001",
        "Bodykit of KL 00 AA 0001",
        "bodykit of kl00aa0001",
        "Bodykit, call 9000 000 001",
        "Bodykit, call 900-000-0001",
        "Bodykit of KL.00.AA.0001",
        "Bodykit of DL 0C AA 0001",
        "Bodykit of KL 0 0001",
        "Bodykit of 22 BH 0001 AA",
    ],
)
def test_name_6_a_name_with_a_phone_number_or_a_plate_is_never_offered(workshop, private):
    typed_on_cards(workshop, private, times=3)
    fine = "Bodykit for C220d 5W-30, 225/55 R17, 225 55 17 97"
    typed_on_cards(workshop, fine)

    assert jobs(workshop, "bodykit") == [fine]


def test_the_concerns_have_names_of_their_own(workshop):
    typed_on_cards(workshop, "Bodykit loose", rows=ConcernFactory)
    typed_on_cards(workshop, "Bodykit alignment")

    offered = [one.name for one in concerns_offered(workshop, "bodykit")]

    assert offered == ["Bodykit loose"]
    assert concerns_offered(workshop, "ac not")[0].name == "AC not cooling"
    assert jobs(workshop, "ac not") == []


def test_name_20_a_word_is_known_once_two_job_cards_have_it(workshop):
    """A word of two other jobs, not only the same job twice; and only the whole word, not one that
    starts like it."""
    job = "Bodykit alignment"
    assert jobs_to_check(workshop, [job, "Wheel alignment"]) == {job}

    typed_on_cards(workshop, "Bodykits painting", times=2)
    typed_on_cards(workshop, "Front bodykit repair", times=1)
    assert jobs_to_check(workshop, [job]) == {job}

    # Each word is asked about by itself, also when a row has another one of them.
    typed_on_cards(workshop, "Bodykits spazio painting", times=2)
    assert jobs_to_check(workshop, [job, "Spazio cleaning"]) == {job}

    typed_on_cards(workshop, "Rear BODYKIT repair", times=1)
    assert jobs_to_check(workshop, [job]) == set()


def test_name_20_no_question_goes_to_the_database_while_every_word_is_known(
    workshop, django_assert_num_queries
):
    with django_assert_num_queries(0):
        assert jobs_to_check(workshop, ["Front brake pad replacement", ""]) == set()
    with django_assert_num_queries(1):
        assert len(jobs_to_check(workshop, [f"Frnt brak pad qz{x}" for x in "abcdef"])) == 6


# ---------------------------------------------------------------------------------------
# The pages
# ---------------------------------------------------------------------------------------


@pytest.fixture
def floor(client):
    member = MembershipFactory(role=Role.FLOOR)
    client.force_login(member.user)
    return member


def boxes_of(html, name):
    """The boxes of a list on a job card's page, each with what stands with it: its mark and its
    list of names."""
    return re.findall(
        rf'<input type="text" name="{name}[^"]*-text".*?(?=<input|</div>)', html, re.S
    )


def test_the_boxes_ask_their_own_pages_and_open_only_while_someone_types(client, floor):
    """NAME-1, NAME-22: no ask of the list's own, for a tap."""
    html = client.get(reverse("jobs:new")).text

    for name, page in (("concerns", "concern-names"), ("job_lines", "job-names")):
        # The open row, and the one that the script copies.
        boxes = boxes_of(html, name)
        assert len(boxes) == 2
        for box in boxes:
            assert f'hx-get="/job-cards/{page}/"' in box
            assert "all-names" not in box
    # Only a job has the mark (NAME-20).
    assert all("job-spelling" in box for box in boxes_of(html, "job_lines"))
    assert not any("job-spelling" in box for box in boxes_of(html, "concerns"))
    assert "/static/js/name-list.js" in html


def test_name_15_the_answer_is_a_row_for_each_name_with_the_word_that_found_it(client, floor):
    html = client.get(reverse("jobs:job_names"), {"job_lines-0-text": "pollen filter rep"}).text

    assert re.findall(r'data-name="([^"]*)"', html) == ["Cabin filter replacement"]
    assert "also called pollen filter" in html
    assert 'data-says="1 name"' in html


def test_an_answer_takes_no_more_than_its_box_holds(client, floor):
    html = client.get(
        reverse("jobs:job_names"), {"job_lines-0-text": "oil " + " " * 200 + "x"}
    ).text

    assert "Engine oil replacement" in html


@pytest.mark.parametrize(
    ("typed", "answer"), [("Frnt brak pad", "Check spelling"), ("Front brake pad", ""), ("", "")]
)
def test_name_20_the_page_of_the_mark_answers_with_it_or_with_nothing(client, floor, typed, answer):
    response = client.get(reverse("jobs:job_spelling"), {"job_line-1-text": typed})

    assert response.text.strip() == answer


def mark_of(box):
    return re.search(r'class="marked-box__mark"[^>]*>([^<]*)<', box)[1]


def card_with(member, *texts, **values):
    card = JobCardFactory(workshop=member.workshop, **values)
    for text in texts:
        JobLineFactory(workshop=member.workshop, job_card=card, text=text)
    return card


def page_of(client, card):
    return client.get(reverse("jobs:edit", kwargs={"key": card.pk})).text


def test_name_20_a_saved_job_has_its_mark_until_its_word_is_put_right_or_used_again(client, floor):
    card = card_with(floor, "Frnt brak pad replacement", "Oil filter replacement")
    assert [mark_of(box) for box in boxes_of(page_of(client, card), "job_line-")] == [
        "Check spelling",
        "",
    ]
    # Floor sees it too, because a mechanic typed it, and a screen reader says it with its box.
    first = boxes_of(page_of(client, card), "job_line-")[0]
    assert re.search(r'aria-describedby="([^"]*)-mark"', first)[1] in first

    card_with(floor, "Frnt door brak")
    assert [mark_of(box) for box in boxes_of(page_of(client, card), "job_line-")] == ["", ""]


def test_name_20_a_refused_page_marks_what_was_typed(client, floor):
    response = client.post(
        reverse("jobs:create", kwargs={"key": "019b0000-0000-7000-8000-000000000001"}),
        {
            "concerns-TOTAL_FORMS": "0",
            "concerns-INITIAL_FORMS": "0",
            "job_lines-TOTAL_FORMS": "1",
            "job_lines-INITIAL_FORMS": "0",
            "job_lines-0-text": "Frnt brak pad replacement",
        },
    )

    assert "Type the plate." in response.text
    assert mark_of(boxes_of(response.text, "job_lines")[0]) == "Check spelling"


def test_a_card_that_has_ended_offers_no_names_and_marks_nothing(client, floor):
    """Nobody can type there any more, so its boxes are plain and no script of ours comes."""
    card = card_with(floor, "Frnt brak pad", status=JobCardStatus.SETTLED)
    html = page_of(client, card)

    assert 'value="Frnt brak pad"' in html
    for gone in ("Check spelling", "name-list", "combobox", "hx-get", "htmx.min.js"):
        assert gone not in html
