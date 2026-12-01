"""The one backend every way in goes through (apps/accounts/backends.py)."""

import uuid

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth import aauthenticate, authenticate

from apps.accounts.models import Role, User
from apps.accounts.selectors import minutes_locked
from apps.accounts.services import count_wrong_password, link_device
from apps.accounts.tests.factories import (
    DEVICE_CODE,
    PASSWORD,
    DeviceCodeFactory,
    MembershipFactory,
    UserFactory,
)


def platform_staff():
    return UserFactory(username="platform", is_staff=True)


def member_with_a_password(**more):
    """A member who somehow has a password, as v1's logins had."""
    member = MembershipFactory(**more).user
    member.set_password(PASSWORD)
    member.save()
    return member


@pytest.mark.django_db
def test_sign_6_office_and_floor_sign_in_with_a_device_code():
    floor = MembershipFactory(role=Role.FLOOR)
    owner = MembershipFactory(owner=True, workshop=floor.workshop).user
    code, record = link_device(floor, uuid.uuid7(), by=owner)

    account = authenticate(None, device_code_secret=code)

    assert account == floor.user
    # The code comes back beside the account, so the sign-in keeps how it got in.
    assert account.sign_in_code == record


@pytest.mark.django_db
def test_sign_6_a_device_code_for_a_turned_off_login_signs_nobody_in():
    record = DeviceCodeFactory()
    record.user.is_active = False
    record.user.save()

    assert authenticate(None, device_code_secret=DEVICE_CODE) is None


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE, Role.FLOOR])
def test_sign_5_a_members_password_never_signs_them_in_and_is_not_counted(role):
    member = member_with_a_password(role=role)

    assert authenticate(None, username=member.username, password=PASSWORD) is None
    assert authenticate(None, username=member.username, password="wrong") is None
    member.refresh_from_db()
    assert member.wrong_passwords == 0


@pytest.mark.django_db
def test_sign_35_platform_staff_sign_in_with_their_username_and_password():
    staff = platform_staff()

    assert authenticate(None, username="platform", password=PASSWORD) == staff


@pytest.mark.django_db
@pytest.mark.parametrize("typed", ["PLATFORM", "Platform", " platform "])
def test_sign_10_capitals_never_matter_in_a_username(typed):
    staff = platform_staff()

    assert authenticate(None, username=typed, password=PASSWORD) == staff


@pytest.mark.django_db
def test_sign_11_a_wrong_username_a_turned_off_account_and_a_wrong_password_are_refused():
    staff = platform_staff()
    turned_off = UserFactory(is_staff=True, is_active=False)

    assert authenticate(None, username="nobody", password=PASSWORD) is None
    assert authenticate(None, username=turned_off.username, password=PASSWORD) is None
    assert authenticate(None, username=staff.username, password="wrong") is None


@pytest.mark.django_db
def test_sign_29_a_wrong_password_is_counted():
    staff = platform_staff()

    authenticate(None, username="platform", password="wrong")

    staff.refresh_from_db()
    assert staff.wrong_passwords == 1


@pytest.mark.django_db
def test_sign_32_a_locked_account_is_refused_even_with_the_right_password():
    staff = platform_staff()
    for _ in range(5):
        count_wrong_password(staff)

    assert authenticate(None, username="platform", password=PASSWORD) is None
    staff.refresh_from_db()
    assert staff.wrong_passwords == 5


@pytest.mark.django_db
def test_sign_34_signing_in_clears_the_count():
    staff = platform_staff()
    for _ in range(3):
        count_wrong_password(staff)

    authenticate(None, username="platform", password=PASSWORD)

    staff.refresh_from_db()
    assert staff.wrong_passwords == 0


@pytest.mark.django_db
def test_sign_35_the_django_admins_sign_in_page_meets_the_same_lockout(client):
    staff = UserFactory(username="platform", is_staff=True, is_superuser=True)
    wrong = {"username": "platform", "password": "wrong"}

    for _ in range(5):
        client.post("/admin/login/", wrong)
    client.post("/admin/login/", {"username": "platform", "password": PASSWORD})

    staff.refresh_from_db()
    assert minutes_locked(staff) == 15
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_sign_33_a_locked_account_gets_the_admins_one_answer(client):
    platform_staff()
    for _ in range(5):
        client.post("/admin/login/", {"username": "platform", "password": "wrong"})

    locked = client.post("/admin/login/", {"username": "platform", "password": PASSWORD})
    nobody = client.post("/admin/login/", {"username": "nobody", "password": PASSWORD})

    answer = "Please enter the correct username and password for a staff account."
    assert answer in locked.text
    assert answer in nobody.text


@pytest.mark.django_db
def test_sign_33_a_locked_account_takes_as_long_as_any_other(monkeypatch):
    # The password hasher runs for a locked account too, so the time of the answer never
    # tells which usernames exist (SIGN-11).
    staff = platform_staff()
    for _ in range(5):
        count_wrong_password(staff)
    hashed = []
    set_password = User.set_password
    monkeypatch.setattr(
        User, "set_password", lambda user, raw: hashed.append(1) or set_password(user, raw)
    )

    assert authenticate(None, username="platform", password=PASSWORD) is None
    assert hashed == [1]


@pytest.mark.django_db
def test_sign_35_a_member_never_gets_in_at_the_django_admins_page(client):
    member = member_with_a_password(owner=True)

    client.post("/admin/login/", {"username": member.username, "password": PASSWORD})

    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_djangos_async_sign_in_goes_through_the_same_check():
    member = member_with_a_password()
    staff = platform_staff()

    def signed_in(username):
        return async_to_sync(aauthenticate)(None, username=username, password=PASSWORD)

    assert signed_in(member.username) is None
    assert signed_in(staff.username) == staff
