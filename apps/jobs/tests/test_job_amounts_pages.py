"""The wiring of an amount on each job, Later and the card's total on the job card's pages
(docs/rules/job-card.md, JOB-73 to JOB-80, ADR-0051). The rules themselves are tested at their
services and forms (test_job_amounts.py, test_forms.py). What a browser does as an amount is typed:
tests/js/job-amounts.test.js and tests/e2e/test_job_amounts.py."""

import html as html_words
import re
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.tests.page_reader import notices_of
from apps.jobs import views
from apps.jobs.models import JobCard, JobCardStatus, JobLine
from apps.jobs.tests.factories import ConcernFactory, JobCardFactory, JobLineFactory
from apps.jobs.tests.page_reader import what_the_page_sends

pytestmark = pytest.mark.django_db

TOTAL = reverse("jobs:card_total")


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


def card_of(member, *jobs, **values):
    """A job card with these jobs, each told by its words, with its amount, tick or Later."""
    card = JobCardFactory(workshop=member.workshop, **values)
    for values_of_job in jobs:
        text, amount, *state = values_of_job
        JobLineFactory(
            workshop=member.workshop,
            job_card=card,
            text=text,
            amount=None if amount is None else Decimal(amount),
            done="done" in state,
            put_off="later" in state,
        )
    return card


def row(card, text):
    return f"job_line-{card.job_lines.get(text=text).pk}"


def address_of(card):
    return reverse("jobs:edit", kwargs={"key": card.pk})


def page_of(client, card):
    return client.get(address_of(card)).text


def send(client, card, html=None, **typed):
    """Sends a card's page as it came, now or earlier, with these boxes typed."""
    return client.post(
        address_of(card), what_the_page_sends(html or page_of(client, card), **typed)
    )


def words_in(html, part):
    """The words of one part of a page, by its id, as a person reads them."""
    found = re.search(rf'<(\w+) id="{part}"[^>]*>(.*?)</\1>', html, re.S)
    return " ".join(html_words.unescape(re.sub(r"<[^>]+>", " ", found[2])).split())


def words_of(html, start, end="</p>"):
    """The words from one mark in a page to the next."""
    first = html.index(start)
    found = html[first : html.index(end, first)]
    return " ".join(html_words.unescape(re.sub(r"<[^>]+>", " ", found)).split())


def saved_jobs(card):
    return [(job.text, job.amount, job.done, job.later) for job in card.job_lines.all()]


#: Four jobs, one of each kind, and a fifth that is not priced.
FIVE = [
    ("Full service", "2500", "done"),
    ("Front brake pads", "1800.50", "done"),
    ("Front brake discs", "0", "done"),
    ("AC gas refill", None),
    ("Rear shocks", "2000", "later"),
]


# The table of the jobs (JOB-73, JOB-75).


def test_job_73_each_job_has_its_words_its_tick_its_later_and_its_amount(client, office):
    card = card_of(office, *FIVE)

    sent = what_the_page_sends(page_of(client, card))

    boxes = {
        text: (
            sent[f"{row(card, text)}-amount"],
            sent.get(f"{row(card, text)}-done"),
            sent.get(f"{row(card, text)}-later"),
        )
        for text, *_rest in FIVE
    }
    assert boxes == {
        "Full service": ("2500", "on", None),
        "Front brake pads": ("1800.50", "on", None),
        "Front brake discs": ("0", "on", None),
        "AC gas refill": ("", None, None),
        "Rear shocks": ("2000", None, "on"),
    }
    # And the open row, with the three boxes of its own.
    assert sent["job_lines-0-text"] == sent["job_lines-0-amount"] == ""


def test_job_73_what_was_typed_is_saved_and_shown_again(client, office):
    card = card_of(office, ("Front brake pads", "1800"), ("Wheel alignment", None))

    response = send(
        client,
        card,
        **{
            f"{row(card, 'Front brake pads')}-amount": "1,950.50",
            f"{row(card, 'Wheel alignment')}-later": "on",
            "job_lines-0-text": "AC gas refill",
            "job_lines-0-amount": "1500",
            "job_lines-0-done": "on",
        },
    )

    assert notices_of(response) == [f"{card.plate} updated."]
    assert saved_jobs(card) == [
        ("Front brake pads", Decimal("1950.50"), False, False),
        ("Wheel alignment", None, False, True),
        ("AC gas refill", Decimal("1500.00"), True, False),
    ]


def test_job_44_a_wrong_amount_is_named_over_the_form_and_beside_its_box(client, office):
    card = card_of(office, ("Front brake pads", "1800"))
    name = f"{row(card, 'Front brake pads')}-amount"

    page = send(client, card, **{name: "1800-"}).text

    words = "Type it in numbers, like 10600 or 10,600.50."
    assert "Not saved: 1 thing to fix." in page
    assert f"<li>Job, Front brake pads: {words}</li>" in page
    assert f'id="id_{name}_error">{words}</p>' in page
    # What was typed stays in the box, for a person to put right.
    assert what_the_page_sends(page)[name] == "1800-"


# The labour charge and the total (JOB-74, JOB-76).


def test_job_74_the_labour_charge_stands_under_the_jobs_with_how_many_are_done(client, office):
    html = page_of(client, card_of(office, *FIVE))

    # The one for later is not one of them.
    assert words_in(html, "labour-line") == "Labour charge 3 of 4 jobs done ₹ 4,300.50"


def test_job_74_one_job_says_job(client, office):
    html = page_of(client, card_of(office, ("Wheel alignment", "800")))

    assert words_in(html, "labour-line") == "Labour charge 0 of 1 job done ₹ 0"


def test_job_76_the_cards_foot_has_its_total_for_the_call_with_the_customer(client, office):
    card = card_of(office, *FIVE, ("Wheel alignment", "800"))

    html = page_of(client, card)

    assert words_of(html, '<section class="card card-total"', "</dl>") == (
        "Total ₹ 5,100.50 5 jobs, 1 for later"
    )
    assert words_of(html, '<p class="card-total__missing"') == ("Too low: 1 job has no amount yet.")


def test_job_76_a_total_with_every_amount_typed_has_no_line_under_it(client, office):
    html = page_of(
        client, card_of(office, ("Wheel alignment", "0"), ("Rear shocks", None, "later"))
    )

    assert "card-total__missing" not in html
    assert words_of(html, '<section class="card card-total"', "</dl>") == (
        "Total ₹ 0 1 job, 1 for later"
    )


def test_job_76_a_card_with_no_job_shows_no_sum_at_all(client, office):
    for html in (page_of(client, card_of(office)), client.get(reverse("jobs:new")).text):
        assert words_in(html, "labour-line") == ""
        assert "card-total__tiles" not in html


@pytest.mark.parametrize(
    "ended",
    [
        {"status": JobCardStatus.SETTLED},
        {"status": JobCardStatus.CANCELLED, "cancel_reason": "Made twice"},
        {"status": JobCardStatus.NO_CHARGE},
    ],
    ids=["settled", "cancelled", "no charge"],
)
def test_job_76_an_ended_card_keeps_its_amounts_and_shows_no_total(client, office, ended):
    """Its bill says what it came to, and its boxes are locked."""
    html = page_of(client, card_of(office, *FIVE, **ended))

    assert 'value="2500"' in html
    assert words_in(html, "labour-line") == "Labour charge 3 of 4 jobs done ₹ 4,300.50"
    assert 'id="card-total"' not in html
    # Nothing on it asks the server for a sum.
    assert TOTAL not in html


def test_job_76_a_refused_page_adds_up_what_was_typed(client, office):
    card = card_of(office, ("Front brake pads", "1800", "done"))

    page = send(
        client,
        card,
        **{f"{row(card, 'Front brake pads')}-amount": "2000", "mileage": "lots"},
    ).text

    assert words_in(page, "labour-line") == "Labour charge 1 of 1 job done ₹ 2,000"


# The sums while someone types (JOB-76, ADR-0016).


def test_job_76_the_sums_follow_what_is_typed_and_nothing_is_saved(client, office):
    card = card_of(office, *FIVE)
    typed = {
        # A new amount, a tick, one taken back from Later, a job emptied, and a new row.
        f"{row(card, 'Full service')}-amount": "3,000",
        f"{row(card, 'AC gas refill')}-done": "on",
        f"{row(card, 'Front brake pads')}-text": "",
        "job_lines-0-text": "Wheel alignment",
        "job_lines-0-amount": "800",
        "asked": "7",
    }
    sent = what_the_page_sends(page_of(client, card), **typed)
    del sent[f"{row(card, 'Rear shocks')}-later"]

    answer = client.post(TOTAL, sent)

    assert answer.status_code == 200
    html = answer.text
    assert words_in(html, "labour-line") == "Labour charge 3 of 5 jobs done ₹ 3,000"
    assert words_of(html, '<section class="card card-total"', "</dl>") == "Total ₹ 5,800 5 jobs"
    assert "Too low: 1 job has no amount yet." in html
    # It says for what it was worked out, and holds no box, so nothing a person types can move.
    assert 'data-asked-at="7"' in html
    assert not re.search(r"<(input|textarea|select|button)\b", html)
    assert html.count("hx-swap-oob") == 2
    assert saved_jobs(card)[0] == ("Full service", Decimal("2500.00"), True, False)


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param({"amount": "800"}, id="with its amount"),
        pytest.param({}, id="with none"),
        pytest.param({"done": "on"}, id="ticked"),
        pytest.param({"text": "rear  shocks", "amount": "2000"}, id="one for later"),
        pytest.param({"text": "ac gas refill", "amount": "1500"}, id="one not priced"),
        pytest.param({"text": "Clutch overhaul", "amount": "14900"}, id="another job"),
    ],
)
def test_job_76_a_job_typed_again_is_one_job_in_the_sums_as_it_is_in_the_save(
    client, office, typed
):
    """What is said to the customer while it is typed is what the card says once it is saved."""
    card = card_of(
        office,
        ("Wheel alignment", "800"),
        ("Rear shocks", "2000", "later"),
        ("AC gas refill", None),
    )
    boxes = {"text": "WHEEL alignment", "amount": "", **typed}
    boxes = {f"job_lines-0-{box}": value for box, value in boxes.items()}

    def sums(html):
        total = words_of(html, '<section class="card card-total"', "</section>")
        return words_in(html, "labour-line"), total

    while_typed = sums(client.post(TOTAL, what_the_page_sends(page_of(client, card), **boxes)).text)
    assert send(client, card, **boxes).status_code == 302

    assert while_typed == sums(page_of(client, card))


def test_job_76_a_wrong_amount_counts_as_not_typed_yet(client, office):
    """Half a figure, while it is typed, is no error: the total only says that it is too low."""
    card = card_of(office, ("Front brake pads", "1800"), ("Wheel alignment", "800"))
    sent = what_the_page_sends(
        page_of(client, card), **{f"{row(card, 'Front brake pads')}-amount": "1,8"}
    )

    html = client.post(TOTAL, sent).text

    assert "&#8377; 800" in html
    assert "Too low: 1 job has no amount yet." in html


def test_job_76_a_new_card_asks_for_its_sums_too(client, office):
    sent = what_the_page_sends(
        client.get(reverse("jobs:new")).text,
        **{"job_lines-0-text": "Wheel alignment", "job_lines-0-amount": "800"},
    )

    html = client.post(TOTAL, sent).text

    assert words_in(html, "labour-line") == "Labour charge 0 of 1 job done ₹ 0"
    assert not JobCard.objects.for_workshop(office.workshop).exists()


def test_job_76_the_sums_read_no_record(client, office):
    """The page sends all that counts, so a long card costs the database nothing more."""
    sent = {"job_lines-0-text": "Wheel alignment", "job_lines-0-amount": "800"}
    with CaptureQueriesContext(connection) as asked:
        client.post(TOTAL, sent)

    assert asked.captured_queries
    assert not [query["sql"] for query in asked.captured_queries if "jobs_" in query["sql"]]


def test_job_54_76_floor_never_gets_a_sum(client, floor):
    sent = {"job_lines-0-text": "Wheel alignment", "job_lines-0-amount": "800"}

    assert client.post(TOTAL, sent).status_code == 403


def test_job_76_an_answer_never_writes_what_it_was_asked_with_as_html(client, office):
    html = client.post(TOTAL, {"asked": '"><script>alert(1)</script>'}).text

    assert "<script" not in html


# Later on Floor's page (JOB-75, JOB-54).


def test_job_75_floor_sees_the_jobs_for_later_in_one_line_with_no_box(client, floor):
    card = card_of(
        floor,
        ("Front brake pads", "1800"),
        ("Rear shocks", "2000", "later"),
        ("Wiper blades & arms", None, "later"),
    )

    html = page_of(client, card)

    assert words_of(html, '<p class="job-put-off"') == "Later: Rear shocks, Wiper blades & arms"
    assert 'value="Rear shocks"' not in html
    # Floor's whole page has no sum and asks for none (JOB-54).
    assert TOTAL not in html
    assert "labour-line" not in html


def test_job_75_floors_page_with_nothing_for_later_has_no_such_line(client, floor):
    html = page_of(client, card_of(floor, ("Front brake pads", "1800")))

    assert "job-put-off" not in html


def put_off(card, text):
    """Office puts a job off for later."""
    member = MembershipFactory(workshop=card.workshop, role=Role.OFFICE)
    job = card.job_lines.get(text=text)
    JobLine.objects.filter(pk=job.pk).update(later_at=job.job_card.changed_at, later_by=member.user)


def test_job_75_floors_tick_on_a_job_put_off_meanwhile_is_named_and_the_rest_is_saved(
    client, floor
):
    card = card_of(floor, ("Rear shocks", None), ("Wheel alignment", None))
    left_open = page_of(client, card)
    put_off(card, "Rear shocks")

    response = send(
        client,
        card,
        left_open,
        **{
            f"{row(card, 'Rear shocks')}-done": "on",
            f"{row(card, 'Wheel alignment')}-done": "on",
        },
    )

    assert notices_of(response) == [
        "Rear shocks was put off for later while your page was open, so your tick was not saved. "
        "If it was done, the office takes Later off it first.",
        f"{card.plate} updated.",
    ]
    assert [(text, done, later) for text, _a, done, later in saved_jobs(card)] == [
        ("Rear shocks", False, True),
        ("Wheel alignment", True, False),
    ]


def test_job_75_a_later_on_a_job_ticked_meanwhile_is_named(client, office):
    card = card_of(office, ("Rear shocks", "2000"))
    left_open = page_of(client, card)
    card.job_lines.update(done=True)

    response = send(client, card, left_open, **{f"{row(card, 'Rear shocks')}-later": "on"})

    assert notices_of(response)[0] == (
        "Rear shocks was ticked done while your page was open, so it was not put off. If it was "
        "not done, untick it first."
    )
    assert saved_jobs(card) == [("Rear shocks", Decimal("2000.00"), True, False)]


def test_job_75_80_a_job_for_later_that_floor_types_again_stays_so_and_says_so(client, floor):
    """Its page has the job in the grey line, so a mechanic who did not read it types it again."""
    card = card_of(floor, ("Rear shocks", "2000", "later"))

    response = send(client, card, **{"job_lines-0-text": "rear shocks", "job_lines-0-done": "on"})

    assert notices_of(response) == [
        "Rear shocks is on this card already, for later, and stays so. The office takes Later off "
        "it when it is wanted.",
        f"{card.plate} updated.",
    ]
    assert saved_jobs(card) == [("Rear shocks", Decimal("2000.00"), False, True)]


def test_job_80_a_job_typed_again_for_later_is_named_when_it_was_not_put_off(client, office):
    card = card_of(office)
    left_open = page_of(client, card)
    JobLineFactory(workshop=office.workshop, job_card=card, text="Rear shocks")

    response = send(
        client,
        card,
        left_open,
        **{"job_lines-0-text": "Rear shocks", "job_lines-0-later": "on"},
    )

    assert notices_of(response)[0] == (
        "Rear shocks was on this card already, so it was not put off. Put it off there if it is "
        "for later."
    )


@pytest.mark.parametrize(
    ("first", "second", "said"),
    [
        pytest.param(
            {"later": "on"},
            {"done": "on", "amount": "2000"},
            "Rear shocks is on this card already, for later, and stays so. The office takes Later "
            "off it when it is wanted.",
            id="a tick on one for later",
        ),
        pytest.param(
            {"amount": "2000"},
            {"later": "on"},
            "Rear shocks was on this card already, so it was not put off. Put it off there if it "
            "is for later.",
            id="a later on one that is wanted",
        ),
    ],
)
def test_job_80_a_new_card_names_what_a_job_typed_twice_did_not_take(
    client, office, first, second, said
):
    html = client.get(reverse("jobs:new")).text
    action = re.search(r'<form id="job-form"[^>]* action="([^"]+)"', html)[1]
    rows = {"job_lines-TOTAL_FORMS": "2"}
    for number, values in enumerate([first, second]):
        for box, value in {"text": "Rear shocks", "amount": "", **values}.items():
            rows[f"job_lines-{number}-{box}"] = value
            rows.setdefault(f"initial-job_lines-{number}-{box}", "")

    response = client.post(
        action,
        what_the_page_sends(html, plate="KL10AA1000", brand="BMW", car_model="520d", **rows),
    )

    card = JobCard.objects.for_workshop(office.workshop).get()
    assert notices_of(response) == [said, f"Job card {card.number} saved for KL10AA1000."]


# A job that leaves the card (JOB-36, JOB-77).


def test_job_36_a_job_taken_off_with_its_amount_is_named_in_the_notice(client, office):
    card = card_of(
        office,
        ("Front brake pads", "1800.50"),
        ("Front brake discs", "0"),
        ("AC gas refill", None),
    )

    response = send(
        client, card, **{f"{row(card, text)}-text": "" for text, *_ in saved_jobs(card)}
    )

    # A 0 is a price too; one that nobody priced has nothing to say.
    assert notices_of(response) == [
        f"{card.plate} updated. Front brake pads, 1,800.50, was taken off. Front brake discs, 0, "
        "was taken off."
    ]
    assert not card.job_lines.exists()


def test_job_77_floors_page_comes_back_with_the_words_and_why(client, floor):
    card = card_of(floor, ("Front brake pads", "1800"))
    name = f"{row(card, 'Front brake pads')}-text"

    page = send(client, card, **{name: "", "note": "Typed with it"}).text

    words = "This job has a price, so it stays on the card. Ask the office to take it off."
    assert f'id="id_{name}_error">{words}</p>' in page
    assert f"<li>Job, Front brake pads: {words}</li>" in page
    # Its words are back in its box, and what was typed elsewhere stays. Nothing is saved yet.
    sent = what_the_page_sends(page)
    assert (sent[name], sent["note"].strip()) == ("Front brake pads", "Typed with it")
    assert JobCard.objects.get(pk=card.pk).note == ""
    # So the next save goes through.
    assert client.post(address_of(card), sent).status_code == 302
    assert card.job_lines.get().text == "Front brake pads"


@pytest.mark.parametrize(
    ("typed", "named"),
    [
        pytest.param({"amount": "2000"}, True, id="an amount"),
        # It is no figure, and there is no box left to say so beside.
        pytest.param({"amount": "18OO"}, True, id="a wrong amount"),
        pytest.param({"later": "on"}, True, id="later"),
        pytest.param({"text": "", "amount": "2000"}, False, id="taken off here too"),
        pytest.param({}, False, id="nothing"),
    ],
)
def test_job_71_what_was_typed_on_a_job_that_someone_else_took_off_is_named(
    client, office, typed, named
):
    card = card_of(office, ("Front brake pads", "1800"), ("Wheel alignment", "800"))
    left_open = page_of(client, card)
    name = row(card, "Front brake pads")
    card.job_lines.get(text="Front brake pads").delete()

    response = send(
        client, card, left_open, note="Typed", **{f"{name}-{box}": it for box, it in typed.items()}
    )

    lost = (
        "Front brake pads was taken off this card while you had it open, so your change to it was "
        "not saved."
    )
    assert notices_of(response) == [lost] * named + [f"{card.plate} updated."]
    assert JobCard.objects.get(pk=card.pk).note == "Typed"


def test_job_36_mark_completed_names_it_too(client, office):
    card = card_of(office, ("Front brake pads", "1800"), ("Full service", "2500", "done"))

    response = send(client, card, then="completed", **{f"{row(card, 'Front brake pads')}-text": ""})

    assert notices_of(response) == [
        f"{card.plate} marked completed. Front brake pads, 1,800, was taken off."
    ]


def test_job_36_a_price_that_changed_as_the_save_waited_is_named_as_it_went(
    client, office, monkeypatch
):
    """The page is read before the card is locked, and another save can finish in between."""
    card = card_of(office, ("Clutch overhaul", "1800"))
    save = views.change_job_card

    def after_another_save(*args, **more):
        card.job_lines.update(amount=Decimal("2400"))
        return save(*args, **more)

    monkeypatch.setattr(views, "change_job_card", after_another_save)
    response = send(client, card, **{f"{row(card, 'Clutch overhaul')}-text": ""})

    assert notices_of(response) == [f"{card.plate} updated. Clutch overhaul, 2,400, was taken off."]


def test_job_77_floors_new_words_on_a_priced_job_come_back_named(client, floor):
    card = card_of(floor, ("Front brake pads", "1800"))
    name = f"{row(card, 'Front brake pads')}-text"

    page = send(client, card, **{name: "Clutch overhaul"}).text

    words = (
        "Clutch overhaul was not saved, because this job has a price. Ask the office to change its "
        "words, or write a new job in the empty row."
    )
    assert f'id="id_{name}_error">{words}</p>' in page
    # The job's own words are back in its box, so the next save goes through.
    sent = what_the_page_sends(page)
    assert sent[name] == "Front brake pads"
    assert client.post(address_of(card), sent).status_code == 302


# An amount that someone else changed (JOB-79).


def test_job_79_the_page_comes_back_with_what_it_is_now_and_the_next_save_is_taken(client, office):
    card = card_of(office, ("Clutch overhaul", "14000"), ("Wheel alignment", "800"))
    name = f"{row(card, 'Clutch overhaul')}-amount"
    left_open = page_of(client, card)
    card.job_lines.filter(text="Clutch overhaul").update(amount=Decimal("14900"))

    page = send(
        client,
        card,
        left_open,
        **{name: "14500", f"{row(card, 'Wheel alignment')}-amount": "900"},
    ).text

    words = "This was changed to 14,900 while your page was open. Check it, then save again."
    assert f'id="id_{name}_error">{words}</p>' in page
    assert f"<li>Job, Clutch overhaul: {words}</li>" in page
    assert "Not saved: 1 thing to fix." in page
    sent = what_the_page_sends(page)
    # What was typed stays in the box, and the box now says what is saved under it.
    assert (sent[name], sent[f"initial-{name}"]) == ("14500", "14900")
    assert [amount for _t, amount, *_ in saved_jobs(card)] == [Decimal("14900"), Decimal("800")]

    assert client.post(address_of(card), sent).status_code == 302
    assert [amount for _t, amount, *_ in saved_jobs(card)] == [Decimal("14500"), Decimal("900")]


def test_job_36_79_a_row_cleared_whole_comes_back_with_its_jobs_name(client, office):
    card = card_of(office, ("Clutch overhaul", "14000"))
    name = row(card, "Clutch overhaul")
    left_open = page_of(client, card)
    card.job_lines.update(amount=Decimal("14900"))

    page = send(client, card, left_open, **{f"{name}-text": "", f"{name}-amount": ""}).text

    words = (
        "Clutch overhaul was changed to 14,900 while your page was open. Check it, then save again "
        "to take it off."
    )
    assert f"<li>Job: {words}</li>" in page
    assert f'id="id_{name}-amount_error">{words}</p>' in page
    # The chip of its row, on a phone.
    assert 'data-long-name="Clutch overhaul"' in page
    sent = what_the_page_sends(page)
    assert sent[f"{name}-text"] == sent[f"{name}-amount"] == ""
    response = client.post(address_of(card), sent)
    assert notices_of(response)[-1] == (
        f"{card.plate} updated. Clutch overhaul, 14,900, was taken off."
    )
    assert not card.job_lines.exists()


def test_job_79_the_figure_that_someone_else_typed_may_stay(client, office):
    """The person looks at it, and types it in their own box: nothing is left to change."""
    card = card_of(office, ("Clutch overhaul", "14000"))
    name = f"{row(card, 'Clutch overhaul')}-amount"
    left_open = page_of(client, card)
    card.job_lines.update(amount=Decimal("14900"))
    page = send(client, card, left_open, **{name: "14500"}).text

    response = client.post(address_of(card), what_the_page_sends(page, **{name: "14900"}))

    assert response.status_code == 302
    assert card.job_lines.get().amount == Decimal("14900.00")
    assert not card.steps.exists()


def test_job_80_a_new_row_with_another_amount_is_refused_beside_it(client, office):
    card = card_of(office, ("Wheel alignment", "800"))

    page = send(
        client,
        card,
        **{"job_lines-0-text": "wheel alignment", "job_lines-0-amount": "900"},
    ).text

    words = "This job is on the card already, at 800. Change its amount there."
    assert f'id="id_job_lines-0-amount_error">{words}</p>' in page
    assert f"<li>Job, wheel alignment: {words}</li>" in page
    assert what_the_page_sends(page)["job_lines-0-amount"] == "900"


def test_job_80_a_new_card_with_two_prices_for_one_job_comes_back(client, office):
    html = client.get(reverse("jobs:new")).text
    action = re.search(r'<form id="job-form"[^>]* action="([^"]+)"', html)[1]
    sent = what_the_page_sends(
        html,
        plate="KL10AA1000",
        brand="BMW",
        car_model="520d",
        **{
            "job_lines-TOTAL_FORMS": "2",
            "job_lines-0-text": "Wheel alignment",
            "job_lines-0-amount": "800",
            "job_lines-1-text": "Wheel alignment",
            "job_lines-1-amount": "900",
            "initial-job_lines-1-text": "",
            "initial-job_lines-1-amount": "",
        },
    )

    page = client.post(action, sent)

    assert page.status_code == 200
    assert "This job is on the card already, at 800. Change its amount there." in page.text
    assert not JobCard.objects.for_workshop(office.workshop).exists()


# What reads the amounts elsewhere: the board and No charge (BOARD-14, NOCHARGE-5).


def test_board_14_a_job_for_later_is_no_row_and_one_grey_line_names_it(client, floor):
    card_of(
        floor,
        ("Front brake pads", "1800", "done"),
        ("Rear shocks", "2000", "later"),
        ("Wiper blades", None, "later"),
    )

    html = client.get("/").text

    assert words_of(html, '<p class="board-more board-later"') == (
        "Later: Rear shocks, Wiper blades"
    )
    drawer = html[html.index('<details class="board-drawer">') :]
    assert '<span class="board-sec__n num">1</span>' in drawer
    assert drawer.count('<li class="board-item">') == 1
    # The board never shows money (BOARD-12).
    assert not {"1800", "1,800", "2000", "2,000"} & set(re.findall(r"[\d,]+", drawer))


def test_board_14_a_car_with_only_jobs_for_later_names_them(client, floor):
    card_of(floor, ("Rear shocks", "2000", "later"))

    html = client.get("/").text

    assert "Later: Rear shocks" in html
    assert "No concerns or jobs yet." not in html


@pytest.mark.parametrize(
    ("jobs", "words"),
    [
        pytest.param(
            [("Scanning", None, "done"), ("Wheel alignment", "0", "done"), ("Pads", None)],
            "Done, with no amount yet: Scanning. If the customer pays for it, type its amount "
            "first.",
            id="one",
        ),
        pytest.param(
            [("Scanning", None, "done"), ("Wheel alignment", None, "done")],
            "Done, with no amount yet: Scanning, Wheel alignment. If the customer pays for them, "
            "type their amounts first.",
            id="two",
        ),
    ],
)
def test_nocharge_5_the_question_names_each_done_job_with_no_amount(client, office, jobs, words):
    """A card comes to 0 while nobody has priced it, so the question says what is not priced."""
    html = client.get(reverse("jobs:no_charge", kwargs={"key": card_of(office, *jobs).pk})).text

    assert words_of(html, '<p class="confirm__text confirm__warn">') == words


def test_nocharge_5_the_question_names_each_priced_job_that_nobody_ticked(client, office):
    """A forgotten tick would let work that was done end free."""
    card = card_of(
        office,
        ("Clutch overhaul", "14900"),
        ("Brake pads, both sides", "1800.50"),
        ("Rear shocks", "2000", "later"),
        ("Scanning", "0"),
        ("Wheel alignment", None),
    )

    html = client.get(reverse("jobs:no_charge", kwargs={"key": card.pk})).text

    assert words_of(html, '<p class="confirm__text confirm__warn">') == (
        "Not ticked done: Clutch overhaul (14,900), Brake pads, both sides (1,800.50). If the work "
        "was done, tick it on the job card first."
    )


def test_nocharge_5_a_card_whose_jobs_are_all_0_names_none(client, office):
    card = card_of(office, ("Scanning", "0", "done"))
    ConcernFactory(workshop=office.workshop, job_card=card)

    html = client.get(reverse("jobs:no_charge", kwargs={"key": card.pk})).text

    assert "No charge for" in html
    assert "confirm__warn" not in html
