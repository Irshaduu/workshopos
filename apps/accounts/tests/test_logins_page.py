"""Logins and devices, the owners' page (apps/accounts/views.py and its template).

The rules are tested at their services and selectors (test_device_codes.py,
test_devices.py); these tests check the page's wiring and what it says. Who may
open each address: tests/test_permissions.py.
"""

import re
import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import CodeKind, DeviceSystem, Membership, Role, SignInCode
from apps.accounts.services import check_device_code, link_device
from apps.accounts.tests.factories import DeviceCodeFactory, MembershipFactory, signed_in_device

PAGE = "/logins/"


@pytest.fixture
def owner():
    return MembershipFactory(
        owner=True, workshop__short_code="ab", user__username="ab.ravi", user__first_name="Ravi"
    )


@pytest.fixture
def floor(owner):
    return MembershipFactory(workshop=owner.workshop, user__username="ab.floor")


@pytest.fixture
def signed_in(client, owner):
    client.force_login(owner.user)
    return client


def page(response):
    return response.content.decode()


def new_code(client, name="Floor tablet", role=Role.FLOOR, key=None):
    """New code, as the card on this role's card sends it, with the name typed."""
    address = reverse("accounts:link_device", args=[key or uuid.uuid7()])
    return client.post(address, {"role": role, "name": name})


def open_cards(html):
    """The New code cards a page sends open."""
    return re.findall(r'<dialog class="form-dialog" id="(new-code-[a-z]+)"[^>]* open>', html)


def code_on(html):
    return re.search(r'<p class="code-card__code" data-code>([A-Z]{4}-[A-Z]{4})</p>', html).group(1)


@pytest.mark.django_db
def test_sign_62_a_card_for_each_owner_then_office_then_floor(signed_in, owner, floor):
    # Typed in small letters: still sorted by name, before Ravi.
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="anil")

    html = page(signed_in.get(PAGE))

    titles = re.findall(r'<h2 class="login-card__title" id="[^"]+">([^<]+)</h2>', html)
    assert titles == ["anil", "Ravi", "Office", "Floor"]
    # An owner's role shows beside the name; a role's own card needs no second word.
    assert re.findall(r'<span class="login-card__role">([^<]+)</span>', html) == ["Owner", "Owner"]


@pytest.mark.django_db
def test_sign_62_a_roles_card_shows_each_device_under_its_logins_name(signed_in, owner):
    for name in ("Priya", "Anu"):
        code = page(new_code(signed_in, name, Role.OFFICE))
        device_code = re.search(r"data-code>([A-Z-]+)<", code).group(1).replace("-", "")
        record = check_device_code(device_code)
        signed_in_device(record.user, record, system=DeviceSystem.WINDOWS)

    html = page(signed_in.get(PAGE))

    office = html[html.index(">Office</h2>") : html.index(">Floor</h2>")]
    assert re.findall(r'<span class="device__name">([^<]+)</span>', office) == ["Anu", "Priya"]
    assert office.count('<span class="device__line">Windows, Chrome</span>') == 2
    assert 'aria-label="Remove Priya, Windows, Chrome"' in office
    # Floor has none yet, and still has its card and its New code.
    assert "No device yet." in html[html.index(">Floor</h2>") :]


@pytest.mark.django_db
def test_sign_50_new_code_shows_on_each_roles_card_and_never_on_an_owners(signed_in, owner):
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="Anil")

    html = page(signed_in.get(PAGE))

    assert re.findall(r'aria-label="(New code for [^"]+)"', html) == [
        "New code for Office",
        "New code for Floor",
    ]
    assert re.findall(r'<input type="hidden" name="role" value="([^"]+)">', html) == [
        "office",
        "floor",
    ]


@pytest.mark.django_db
def test_sign_69_new_code_opens_a_card_that_asks_who_the_code_is_for(signed_in, owner):
    html = page(signed_in.get(PAGE))

    card = html[html.index('<dialog class="form-dialog" id="new-code-office"') :]
    card = card[: card.index("</dialog>")]
    assert ">New code for Office</h2>" in card
    assert '<label class="field__label" for="new-code-office-name">Who is it for?</label>' in card
    assert 'name="name" type="text" maxlength="40"' in card
    assert "like Office laptop or Floor tablet." in card
    assert re.search(r'action="/logins/new-code/[0-9a-f-]{36}/" method="post"', card)
    assert ">Make code</button>" in card
    # Closed until New code is pressed.
    assert open_cards(html) == []


@pytest.mark.django_db
def test_sign_69_new_code_is_a_link_that_sends_the_page_with_its_card_open(signed_in, owner):
    # So New code works with no script too: the link's address opens the card.
    html = page(signed_in.get(PAGE))
    assert 'href="/logins/?new-code=floor" data-dialog-open="new-code-floor"' in html

    asked = page(signed_in.get(PAGE + "?new-code=floor"))

    assert open_cards(asked) == ["new-code-floor"]
    # Its close control is a link back to the page, for the same reason.
    assert f'<a class="form-dialog__close" href="{PAGE}"' in asked
    # A role that has no New code opens nothing.
    assert open_cards(page(signed_in.get(PAGE + "?new-code=owner"))) == []
    assert open_cards(page(signed_in.get(PAGE + "?new-code=boss"))) == []


@pytest.mark.django_db
def test_sign_54_new_code_answers_with_the_code_alone_and_done_brings_the_list_back(
    signed_in, owner
):
    response = new_code(signed_in, " Priya ", Role.OFFICE)

    html = page(response)
    assert response.status_code == 200
    assert '<h1 class="confirm__title" id="code-title">Code for Priya</h1>' in html
    # Alone, so the eyes take it in at once.
    assert 'class="logins"' not in html
    assert f'class="btn btn--primary code-card__done" href="{PAGE}"' in html
    assert "On the new device, open <strong>testserver</strong> and type this code." in html
    assert "Whoever types it first gets in as Priya." in html
    shown = code_on(html)
    record = check_device_code(shown.replace("-", ""))
    assert (record.user.shown_name(), record.made_by) == ("Priya", owner.user)


@pytest.mark.django_db
def test_sign_54_the_shared_text_names_the_login_and_the_address_and_waits_for_the_script(
    signed_in, owner
):
    html = page(new_code(signed_in, "Floor tablet"))

    code = code_on(html)
    # The person knows which login before typing, and the owner's chat keeps a record.
    shared = f'data-share="Your WorkshopOS code for Floor tablet: {code}. Open testserver and'
    assert shared in html
    assert re.search(r'<button class="btn" type="button" data-copy="[A-Z-]+" [^>]*hidden>', html)
    assert re.search(r'<button class="btn" type="button" data-share="[^"]+" hidden>', html)


@pytest.mark.django_db
def test_sign_54_the_page_itself_never_shows_a_code(signed_in, owner):
    new_code(signed_in)

    assert "code-card__code" not in page(signed_in.get(PAGE))


@pytest.mark.django_db
def test_sign_54_new_code_sent_twice_makes_one_code_and_says_so(signed_in, owner):
    key = uuid.uuid7()
    first = code_on(page(new_code(signed_in, "Priya", Role.OFFICE, key)))

    again = new_code(signed_in, "Priya", Role.OFFICE, key)

    assert again.url == PAGE
    html = page(signed_in.get(PAGE))
    assert "A code for Priya was made a moment ago." in html
    assert SignInCode.objects.filter(kind=CodeKind.DEVICE).count() == 1
    assert check_device_code(first.replace("-", "")) is not None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("typed", "why"),
    [
        ("", "Type a name."),
        ("ravi", "Ravi is an owner&#x27;s name. Type another name."),
        # A character no form takes: still the card with why, never "not found".
        ("a\x00b", "Null characters are not allowed."),
    ],
)
def test_sign_69_a_refused_name_comes_back_in_its_open_card_with_why(signed_in, owner, typed, why):
    response = new_code(signed_in, typed, Role.FLOOR)

    html = page(response)
    assert response.status_code == 200
    # Only Floor's card is open, with what was typed and why it was refused.
    assert open_cards(html) == ["new-code-floor"]
    card = html[html.index('id="new-code-floor"') :]
    assert f'<p class="field__error" id="new-code-floor-error" role="alert">{why}</p>' in card
    assert f'value="{typed}" aria-invalid="true"' in card
    assert not SignInCode.objects.filter(kind=CodeKind.DEVICE).exists()


@pytest.mark.django_db
def test_sign_69_a_name_is_always_shown_as_text_never_as_html(signed_in, owner):
    typed = '<i>Anu</i> "K"'
    shown = "&lt;i&gt;Anu&lt;/i&gt; &quot;K&quot;"

    card = page(new_code(signed_in, typed, Role.OFFICE))

    # On the code card: its title, its warning and the text to share.
    assert typed not in card
    assert f"Code for {shown}</h1>" in card
    assert f"gets in as {shown}." in card
    assert f'data-share="Your WorkshopOS code for {shown}: ' in card
    # On the list, once its device is in: its name, Remove's label and Remove's card.
    record = check_device_code(code_on(card).replace("-", ""))
    signed_in_device(record.user, record)
    html = page(signed_in.get(PAGE))
    assert typed not in html
    assert f'<span class="device__name">{shown}</span>' in html
    assert f'aria-label="Remove {shown}, Android phone, Chrome"' in html
    assert f"<strong>{shown}, Android phone, Chrome</strong>" in html
    # And in the notice after Remove.
    removed = page(signed_in.post(reverse("accounts:remove_device", args=[record.pk]), follow=True))
    assert typed not in removed
    assert f"Removed: {shown}, Android phone, Chrome." in removed


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["Priya", ""])
def test_role_10_a_key_saved_by_another_workshop_is_not_found_and_changes_nothing(
    signed_in, owner, name
):
    theirs = MembershipFactory(owner=True)
    key = uuid.uuid7()
    code, record = link_device(theirs.workshop, Role.OFFICE, "Priya", key, by=theirs.user)
    logins = Membership.objects.count()

    # Whatever name comes with it: the key is asked first.
    assert new_code(signed_in, name, Role.OFFICE, key).status_code == 404

    # Nothing was made here, and their code still works for them.
    assert Membership.objects.count() == logins
    assert check_device_code(code) == record


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["owner", "boss", ""])
def test_sign_50_new_code_for_a_role_that_signs_in_by_email_is_not_found(signed_in, owner, role):
    assert new_code(signed_in, "Anil", role).status_code == 404
    assert not SignInCode.objects.filter(kind=CodeKind.DEVICE).exists()


@pytest.mark.django_db
def test_sign_62_each_device_says_what_it_is_how_it_got_in_and_when_it_was_used(
    signed_in, owner, floor
):
    code = DeviceCodeFactory(user=floor.user, made_by=owner.user, used=True)
    signed_in_device(floor.user, code, system=DeviceSystem.ANDROID_TABLET)
    signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))

    html = page(signed_in.get(PAGE))

    assert "Android tablet, Chrome" in html
    # Each of Floor's two devices under its login's name.
    assert html.count('<span class="device__name">Floor</span>') == 2
    assert "with a code from Ravi" in html
    assert "with a code made on the server" in html
    # Floor's two, and the owner's own, which signed in another way and says nothing of it.
    assert html.count("Last used ") == 3
    assert html.count("Signed in ") == 2


def on_own_device(client, owner):
    """The client as an owner's device that signed in with an emailed code, as a real
    owner's does, so its row has a code to name it, like every other device."""
    code = DeviceCodeFactory(user=owner.user, kind=CodeKind.EMAIL, used=True)
    device = signed_in_device(owner.user, code, system=DeviceSystem.IPHONE)
    client.cookies["sessionid"] = device.session_key
    return device


@pytest.mark.django_db
def test_sign_63_this_device_has_no_remove_and_every_other_one_has(client, owner, floor):
    on_own_device(client, owner)
    signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))

    html = page(client.get(PAGE))

    assert html.count('class="badge device__this"') == 1
    assert html.count('class="btn btn--small btn--danger-outline device__remove"') == 1
    assert 'aria-label="Remove Floor, Android phone, Chrome"' in html
    assert "Remove Ravi" not in html


@pytest.mark.django_db
def test_sign_62_this_device_is_shown_as_used_now(client, owner):
    device = on_own_device(client, owner)
    type(device).objects.filter(pk=device.pk).update(
        last_used_at=timezone.now() - timedelta(days=3)
    )

    html = page(client.get(PAGE))

    assert "Last used now" in html
    assert "3 days" not in html


@pytest.mark.django_db
def test_sign_63_the_page_never_shows_a_session_key(signed_in, floor):
    device = signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))

    html = page(signed_in.get(PAGE))

    assert device.session_key not in html
    assert signed_in.session.session_key not in html


@pytest.mark.django_db
def test_sign_63_remove_says_which_device_it_signed_out(signed_in, floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    signed_in_device(floor.user, code)

    response = signed_in.post(reverse("accounts:remove_device", args=[code.pk]), follow=True)

    assert "Removed: Floor, Android phone, Chrome. It is signed out at its next tap." in page(
        response
    )


@pytest.mark.django_db
def test_sign_63_a_device_already_signed_out_is_said_so(signed_in, floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    address = reverse("accounts:remove_device", args=[code.pk])

    response = signed_in.post(address, follow=True)

    assert "That device is already signed out." in page(response)


@pytest.mark.django_db
def test_sign_63_remove_asks_first_on_a_red_card(signed_in, floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    signed_in_device(floor.user, code)

    html = page(signed_in.get(PAGE))

    card = html[html.index(f'id="remove-{code.pk}"') :]
    assert '<dialog class="confirm confirm--danger"' in html
    assert "Remove this device?" in card
    assert f'action="/logins/devices/{code.pk}/remove/" method="post"' in card


@pytest.mark.django_db
def test_a_card_with_no_device_says_so(signed_in, owner):
    # The owner's own card, Office and Floor: the test's sign-in keeps no device code.
    assert page(signed_in.get(PAGE)).count("No device yet.") == 2


@pytest.mark.django_db
def test_sign_63_an_owner_who_removes_their_own_device_by_hand_is_signed_out(client, owner):
    # The page offers no Remove for this device; a hand-made send signs it out cleanly,
    # never with a 400 after the session's row went.
    device = on_own_device(client, owner)

    response = client.post(reverse("accounts:remove_device", args=[device.sign_in_code_id]))

    assert response.status_code == 302
    assert client.get(PAGE).url == f"/sign-in/?next={PAGE}"
