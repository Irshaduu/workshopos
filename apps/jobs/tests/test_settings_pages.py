"""The page Settings (docs/rules/parts.md, PART-32, PART-37): its wiring and its words. The rules
are tested at the service (test_settings.py), and who may open each address in
tests/test_permissions.py. What a browser does as the number is typed: tests/e2e/test_settings.py.
"""

import html as html_words
import re

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.audit.selectors import figures_after, figures_before
from apps.core.tests.page_reader import FormReader, notices_of
from apps.jobs.models import JobsSettings
from apps.jobs.settings_forms import MARKUP_WORDS
from apps.jobs.settings_selectors import jobs_settings
from apps.jobs.tests.factories import JobsSettingsFactory

pytestmark = pytest.mark.django_db

PAGE = "/settings/"
LINE = "/settings/markup/"
NOTHING_FILLED = "Nothing is filled: each customer price is typed, like the MRP."


@pytest.fixture
def owner(client):
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    return member


def saved(owner, markup):
    return JobsSettingsFactory(workshop=owner.workshop, spare_markup=markup)


def what_it_sends(html, **typed):
    """What the page's form sends as it came, with these boxes typed over it."""
    reader = FormReader("settings-form")
    reader.feed(html)
    return {**reader.sent, **typed}


def send(client, page, **typed):
    """Sends a page's form to its own address, as its Save does."""
    address = re.search(r'id="settings-form" action="([^"]+)"', page.text)[1]
    return client.post(address, what_it_sends(page.text, **typed), follow=True)


def line_of(html):
    """The words of the line under the box, and whether it asks why."""
    line = re.search(r'id="markup-says"[^>]*>(.*?)</p>', html, re.S)[1]
    words = " ".join(re.sub(r"<[^>]+>", "", line).split())
    return html_words.unescape(words), "data-differs" in line


def box_of(html, name):
    """A box's own tag, for what it holds."""
    return re.search(rf'<input[^>]* name="{name}"[^>]*>', html)[0]


# The page (PART-32).


def test_part_32_a_workshop_opens_it_with_an_empty_box_that_fills_nothing(client, owner):
    html = client.get(PAGE).text

    assert "value=" not in box_of(html, "spare_markup")
    assert line_of(html) == (NOTHING_FILLED, False)
    assert "A part with an MRP on its box must not be sold above it. Type the MRP on those." in html


def test_part_32_it_opens_with_the_number_saved_and_what_that_does(client, owner):
    saved(owner, 40)

    html = client.get(PAGE).text

    assert 'value="40"' in box_of(html, "spare_markup")
    assert line_of(html) == ("At 40%, a part bought at 1,000 is priced 1,400.", False)


def test_part_32_a_0_shows_as_a_number(client, owner):
    saved(owner, 0)

    html = client.get(PAGE).text

    assert 'value="0"' in box_of(html, "spare_markup")
    assert line_of(html)[0] == "At 0%, a part bought at 1,000 is priced 1,000."


def test_part_32_another_workshops_number_never_shows(client, owner):
    JobsSettingsFactory(spare_markup=25)

    assert line_of(client.get(PAGE).text)[0] == NOTHING_FILLED


def test_part_32_the_box_asks_as_it_is_typed_and_a_failed_ask_goes_again(client, owner):
    html = client.get(PAGE).text
    box = box_of(html, "spare_markup")

    assert f'hx-get="{LINE}"' in box
    assert 'hx-target="#markup-says"' in box
    assert 'inputmode="numeric"' in box
    # The form names the box whose ask goes again (static/js/ask-again.js).
    its_id = re.search(r' id="([^"]+)"', box)[1]
    assert f'data-ask-again="#{its_id}"' in html
    for script in ("vendor/htmx/htmx.min.js", "js/ask-again.js"):
        assert script in html


# The line as the number is typed (PART-32, PART-37).


@pytest.mark.parametrize(
    ("typed", "words", "asks_why"),
    [
        ("35", "At 35%, a part bought at 1,000 is priced 1,350.", True),
        ("40", "At 40%, a part bought at 1,000 is priced 1,400.", False),
        ("", NOTHING_FILLED, True),
        ("12.5", str(MARKUP_WORDS), False),
        ("40%", str(MARKUP_WORDS), False),
    ],
)
def test_part_32_the_answer_says_what_the_number_does_and_saves_nothing(
    client, owner, typed, words, asks_why
):
    saved(owner, 40)

    answer = client.get(LINE, {"spare_markup": typed})

    assert line_of(f'<p id="markup-says">{answer.text}</p>') == (words, asks_why)
    assert jobs_settings(owner.workshop).spare_markup == 40


def test_part_37_the_first_number_typed_asks_no_why(client, owner):
    answer = client.get(LINE, {"spare_markup": "40"})

    assert "data-differs" not in answer.text


# Saving (PART-32, PART-37).


def test_part_37_the_first_number_is_saved_with_no_why(client, owner):
    answer = send(client, client.get(PAGE), spare_markup="40")

    assert answer.redirect_chain == [(PAGE, 302)]
    assert notices_of(answer) == ["The markup is 40% from now on. No saved price moved."]
    assert jobs_settings(owner.workshop).spare_markup == 40
    assert not Change.objects.for_workshop(owner.workshop).exists()


def test_part_37_a_change_with_no_why_comes_back_with_that_box_in_use(client, owner):
    saved(owner, 40)

    answer = send(client, client.get(PAGE), spare_markup="35")

    html = answer.text
    assert 'value="35"' in box_of(html, "spare_markup")
    assert line_of(html) == ("At 35%, a part bought at 1,000 is priced 1,350.", True)
    assert "Type why it changes." in html
    assert "autofocus" in box_of(html, "reason")
    assert "autofocus" not in box_of(html, "spare_markup")
    assert jobs_settings(owner.workshop).spare_markup == 40


def test_part_37_it_comes_back_ready_to_be_saved_with_its_why(client, owner):
    saved(owner, 40)
    refused = send(client, client.get(PAGE), spare_markup="35")

    answer = send(client, refused, reason="Customers compare prices")

    assert notices_of(answer) == ["The markup is 35% from now on. No saved price moved."]
    change = Change.objects.for_workshop(owner.workshop).get()
    assert (change.reason, change.by) == ("Customers compare prices", owner.user)


def test_part_37_an_emptied_box_says_that_nothing_is_filled(client, owner):
    saved(owner, 40)

    answer = send(client, client.get(PAGE), spare_markup="", reason="We sell at MRP now")

    assert notices_of(answer) == ["No price is filled from now on. No saved price moved."]
    assert jobs_settings(owner.workshop).spare_markup is None


@pytest.mark.parametrize("typed", ["40%", "1000", "forty"])
def test_part_32_a_wrong_number_comes_back_as_it_was_typed_and_says_what_to_type(
    client, owner, typed
):
    saved(owner, 40)

    answer = send(client, client.get(PAGE), spare_markup=typed, reason="Lower")

    html = answer.text
    assert f'value="{typed}"' in box_of(html, "spare_markup")
    assert "autofocus" in box_of(html, "spare_markup")
    # Once, beside the box: the line under it has nothing to say.
    assert html.count(str(MARKUP_WORDS)) == 1
    assert line_of(html) == ("", False)
    # The reason stays as it was typed too.
    assert 'value="Lower"' in box_of(html, "reason")


def test_part_32_a_save_of_the_same_number_says_that_nothing_changed(client, owner):
    saved(owner, 40)

    answer = send(client, client.get(PAGE), reason="No reason at all")

    assert notices_of(answer) == ["Nothing changed, so nothing was saved."]
    assert not Change.objects.for_workshop(owner.workshop).exists()


def test_part_32_an_empty_box_saved_empty_makes_no_row(client, owner):
    """Or the first number after it would be asked why, though none was there before."""
    answer = send(client, client.get(PAGE))

    assert notices_of(answer) == ["Nothing changed, so nothing was saved."]
    assert not JobsSettings.objects.for_workshop(owner.workshop).exists()


def test_part_37_a_double_tap_is_answered_as_saved_and_keeps_one_change(client, owner):
    saved(owner, 40)
    page = client.get(PAGE)

    answers = [send(client, page, spare_markup="35", reason="Lower") for _ in range(2)]

    words = "The markup is 35% from now on. No saved price moved."
    assert [notices_of(answer) for answer in answers] == [[words], [words]]
    assert Change.objects.for_workshop(owner.workshop).count() == 1


@pytest.mark.parametrize(
    ("now", "words"),
    [
        (35, "It was changed to 35% while your page was open. Check it, then save again."),
        (None, "It was emptied while your page was open. Check it, then save again."),
    ],
)
def test_part_37_one_that_moved_meanwhile_is_said_beside_the_box_and_the_next_save_goes_on(
    client, owner, now, words
):
    settings = saved(owner, 40)
    page = client.get(PAGE)
    settings.spare_markup = now
    settings.save()

    refused = send(client, page, spare_markup="45", reason="Higher")

    html = refused.text
    assert words in html
    assert 'value="45"' in box_of(html, "spare_markup")
    # Why still shows, with what was typed in it.
    assert line_of(html) == ("At 45%, a part bought at 1,000 is priced 1,450.", True)
    assert 'value="Higher"' in box_of(html, "reason")
    assert jobs_settings(owner.workshop).spare_markup == now

    # The person has seen the number of now, so this save is judged from that.
    send(client, refused)

    change = Change.objects.for_workshop(owner.workshop).get()
    assert figures_before(change) == {"spare_markup": now}
    assert figures_after(change) == {"spare_markup": 45}


def test_part_37_a_first_number_that_someone_else_typed_meanwhile_asks_why(client, owner):
    page = client.get(PAGE)
    saved(owner, 40)

    refused = send(client, page, spare_markup="45")

    assert "It was changed to 40% while your page was open." in refused.text
    assert line_of(refused.text)[1] is True


def test_sign_38_a_get_of_the_saving_address_goes_to_the_page(client, owner):
    address = re.search(r'id="settings-form" action="([^"]+)"', client.get(PAGE).text)[1]

    assert client.get(address).url == PAGE


# The menu (ROLE-12, ROLE-36).


def test_part_32_owners_find_settings_at_the_end_of_administration(client, owner):
    html = client.get("/").text

    assert f'<a class="menu-link" href="{PAGE}">' in html
    assert html.index("Administration") < html.index("Workshop profile") < html.index(">Settings<")


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FLOOR])
def test_part_32_other_roles_see_no_door_to_settings(client, role):
    client.force_login(MembershipFactory(role=role).user)

    assert f'href="{reverse("jobs:workshop_settings")}"' not in client.get("/").text
