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

from apps.accounts.models import CodeKind, DeviceSystem, Role, SignInCode
from apps.accounts.services import check_device_code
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


def new_code(client, login, key=None):
    """New code for this login, as its button sends it."""
    return client.post(reverse("accounts:link_device", args=[login.pk, key or uuid.uuid7()]))


def code_on(html):
    return re.search(r'<p class="code-card__code" data-code>([A-Z]{4}-[A-Z]{4})</p>', html).group(1)


@pytest.mark.django_db
def test_sign_62_a_card_for_each_login_owners_then_office_then_floor(signed_in, owner, floor):
    MembershipFactory(role=Role.OFFICE, workshop=owner.workshop, user__first_name="Priya")
    MembershipFactory(role=Role.OFFICE, workshop=owner.workshop, user__username="ab.office")
    # Typed in small letters: still sorted by name, before Ravi.
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="anil")

    html = page(signed_in.get(PAGE))

    titles = re.findall(r'<h2 class="login-card__title" id="[^"]+">([^<]+)</h2>', html)
    assert titles == ["anil", "Ravi", "Office", "Priya", "Floor"]
    # The role shows only when the name is not the role's own word.
    assert re.findall(r'<span class="login-card__role">([^<]+)</span>', html) == [
        "Owner",
        "Owner",
        "Office",
    ]


@pytest.mark.django_db
def test_sign_50_new_code_shows_on_a_staff_login_and_never_on_an_owners(signed_in, owner, floor):
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="Anil")

    html = page(signed_in.get(PAGE))

    assert html.count('aria-label="New code for') == 1
    assert 'aria-label="New code for Floor"' in html


@pytest.mark.django_db
def test_sign_54_new_code_answers_with_the_code_alone_and_done_brings_the_list_back(
    signed_in, floor
):
    response = new_code(signed_in, floor)

    html = page(response)
    assert response.status_code == 200
    assert '<h1 class="confirm__title" id="code-title">Code for Floor</h1>' in html
    # Alone, so the eyes take it in at once.
    assert 'class="logins"' not in html
    assert f'class="btn btn--primary code-card__done" href="{PAGE}"' in html
    assert "On the new device, open <strong>testserver</strong> and type this code." in html
    assert "Whoever types it first gets in as Floor." in html
    shown = code_on(html)
    assert check_device_code(shown.replace("-", "")) is not None


@pytest.mark.django_db
def test_sign_54_the_shared_text_names_the_login_and_the_address_and_waits_for_the_script(
    signed_in, floor
):
    html = page(new_code(signed_in, floor))

    code = code_on(html)
    # The person knows which login before typing, and the owner's chat keeps a record.
    shared = f'data-share="Your WorkshopOS code for Floor: {code}. Open testserver and type it.'
    assert shared in html
    assert re.search(r'<button class="btn" type="button" data-copy="[A-Z-]+" [^>]*hidden>', html)
    assert re.search(r'<button class="btn" type="button" data-share="[^"]+" hidden>', html)


@pytest.mark.django_db
def test_sign_54_the_page_itself_never_shows_a_code(signed_in, floor):
    new_code(signed_in, floor)

    assert "code-card__code" not in page(signed_in.get(PAGE))


@pytest.mark.django_db
def test_sign_54_new_code_sent_twice_makes_one_code_and_says_so(signed_in, floor):
    key = uuid.uuid7()
    first = code_on(page(new_code(signed_in, floor, key)))

    again = new_code(signed_in, floor, key)

    assert again.url == PAGE
    html = page(signed_in.get(PAGE))
    assert "A code for Floor was made a moment ago." in html
    assert SignInCode.objects.filter(kind=CodeKind.DEVICE).count() == 1
    assert check_device_code(first.replace("-", "")) is not None


@pytest.mark.django_db
def test_sign_50_new_code_for_an_owners_login_is_not_found(signed_in, owner):
    assert new_code(signed_in, owner).status_code == 404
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
def test_a_login_with_no_device_says_so(signed_in, floor):
    assert "No device yet." in page(signed_in.get(PAGE))


@pytest.mark.django_db
def test_sign_63_an_owner_who_removes_their_own_device_by_hand_is_signed_out(client, owner):
    # The page offers no Remove for this device; a hand-made send signs it out cleanly,
    # never with a 400 after the session's row went.
    device = on_own_device(client, owner)

    response = client.post(reverse("accounts:remove_device", args=[device.sign_in_code_id]))

    assert response.status_code == 302
    assert client.get(PAGE).url == f"/sign-in/?next={PAGE}"
