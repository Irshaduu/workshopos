"""Device codes (apps/accounts/services.py and selectors.py, ADR-0027).

An owner makes a code for one login; the new device types it. The sign-in page's
answers are tested in test_sign_in_pages.py.
"""

import hashlib
import threading
import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import CodeKind, Role, SignInCode, WrongDeviceCode
from apps.accounts.selectors import (
    DEVICE_CODE_LETTERS,
    device_codes_paused_until,
    shown_code,
    wait_ends_at,
)
from apps.accounts.services import (
    check_device_code,
    code_hash,
    count_wrong_device_code,
    link_device,
    new_device_code,
)
from apps.accounts.tests.factories import DEVICE_CODE, DeviceCodeFactory, MembershipFactory


@pytest.fixture
def floor():
    return MembershipFactory(role=Role.FLOOR)


@pytest.fixture
def owner(floor):
    return MembershipFactory(owner=True, workshop=floor.workshop).user


def made(login, by):
    """A new device code for this login, and its record."""
    return link_device(login, uuid.uuid7(), by=by)


def made_minutes_ago(record, minutes):
    record.created_at -= timedelta(minutes=minutes)
    record.ends_at -= timedelta(minutes=minutes)
    record.save()


def test_sign_51_a_code_has_8_letters_from_the_20():
    for _ in range(200):
        code = new_device_code()

        assert len(code) == 8
        assert set(code) <= set(DEVICE_CODE_LETTERS)


def test_sign_51_the_20_letters_have_no_vowel_and_nothing_like_a_digit():
    assert len(set(DEVICE_CODE_LETTERS)) == 20
    assert not set(DEVICE_CODE_LETTERS) & set("AEIOUY")
    assert not set(DEVICE_CODE_LETTERS) & set("0123456789")


def test_sign_51_a_code_is_made_with_the_secure_random_source(monkeypatch):
    # secrets, never random (ruff's S311 also refuses random).
    picked = []

    def choice(letters):
        picked.append(letters)
        return "B"

    monkeypatch.setattr("apps.accounts.services.secrets.choice", choice)

    assert new_device_code() == "BBBBBBBB"
    assert len(picked) == 8


def test_sign_51_a_code_shows_in_two_groups_of_4():
    assert shown_code("BCDFGHJK") == "BCDF-GHJK"


@pytest.mark.django_db
def test_sign_50_an_owner_makes_a_code_for_one_login(floor, owner):
    code, record = made(floor, owner)

    assert (record.user, record.made_by, record.kind) == (floor.user, owner, CodeKind.DEVICE)
    assert check_device_code(code) == record


@pytest.mark.django_db
def test_sign_50_a_code_is_never_made_for_a_login_that_signs_in_by_email(floor, owner):
    owners_login = MembershipFactory._meta.model.objects.get(user=owner)

    with pytest.raises(ValueError, match="only for a turned-on login"):
        made(owners_login, owner)
    assert not SignInCode.objects.exists()


@pytest.mark.django_db
def test_sign_50_a_code_is_never_made_for_a_turned_off_login(floor, owner):
    floor.user.is_active = False
    floor.user.save()

    with pytest.raises(ValueError):
        made(floor, owner)


@pytest.mark.django_db
def test_sign_53_a_code_works_once(floor, owner):
    code, _ = made(floor, owner)

    assert check_device_code(code) is not None
    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_53_a_code_ends_after_10_minutes(floor, owner):
    code, record = made(floor, owner)
    made_minutes_ago(record, 10)

    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_53_a_code_still_works_just_before_10_minutes(floor, owner):
    code, record = made(floor, owner)
    made_minutes_ago(record, 9)

    assert check_device_code(code) == record


@pytest.mark.django_db
def test_sign_53_a_new_code_for_the_same_login_ends_the_one_before(floor, owner):
    first, _ = made(floor, owner)
    second, _ = made(floor, owner)

    assert check_device_code(first) is None
    assert check_device_code(second) is not None


@pytest.mark.django_db
def test_sign_53_a_new_code_for_another_login_leaves_this_one_working(floor, owner):
    office = MembershipFactory(role=Role.OFFICE, workshop=floor.workshop)
    floors, _ = made(floor, owner)

    made(office, owner)

    assert check_device_code(floors) is not None


@pytest.mark.django_db
def test_sign_54_the_same_key_twice_makes_one_code_and_the_first_still_works(floor, owner):
    key = uuid.uuid7()
    code, record = link_device(floor, key, by=owner)

    assert link_device(floor, key, by=owner) is None

    assert SignInCode.objects.count() == 1
    assert check_device_code(code) == record


@pytest.mark.django_db
def test_sign_54_a_key_sent_again_for_another_login_is_not_found(floor, owner):
    office = MembershipFactory(role=Role.OFFICE, workshop=floor.workshop)
    key = uuid.uuid7()
    link_device(floor, key, by=owner)

    with pytest.raises(Http404):
        link_device(office, key, by=owner)
    assert SignInCode.objects.count() == 1


@pytest.mark.django_db
def test_sign_55_a_code_for_a_login_turned_off_after_it_was_made_lets_nobody_in(floor, owner):
    code, _ = made(floor, owner)
    floor.user.is_active = False
    floor.user.save()

    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_55_a_device_code_never_lets_in_a_login_that_signs_in_by_email(owner):
    # A row no page can make: a device code for an owner's login.
    DeviceCodeFactory(user=owner)

    assert check_device_code(DEVICE_CODE) is None


@pytest.mark.django_db
def test_sign_55_an_emailed_code_is_never_a_device_code(owner):
    SignInCode.objects.create(
        user=owner,
        code_hash=code_hash(DEVICE_CODE),
        created_at=timezone.now(),
        ends_at=timezone.now() + timedelta(minutes=10),
    )

    assert check_device_code(DEVICE_CODE) is None


@pytest.mark.django_db
def test_sign_59_a_code_keeps_who_made_it_for_which_login_and_when_it_was_used(floor, owner):
    before = timezone.now()
    code, record = made(floor, owner)

    check_device_code(code)

    record.refresh_from_db()
    assert (record.made_by, record.user) == (owner, floor.user)
    assert before <= record.created_at <= record.used_at <= timezone.now()


@pytest.mark.django_db
def test_sign_24_a_device_code_is_kept_only_as_a_hash_with_the_secret_key(floor, owner, settings):
    code, record = made(floor, owner)

    assert code not in record.code_hash
    assert record.code_hash != hashlib.sha256(code.encode()).hexdigest()
    settings.SECRET_KEY = "another server's secret key"
    assert code_hash(code) != record.code_hash


@pytest.mark.django_db(transaction=True)
def test_sign_58_two_devices_with_one_code_at_the_same_moment_meet_at_a_lock():
    # Two connections each need a real commit, like the lockout's test.
    floor = MembershipFactory(role=Role.FLOOR)
    owner = MembershipFactory(owner=True, workshop=floor.workshop).user
    code, _ = link_device(floor, uuid.uuid7(), by=owner)
    start = threading.Barrier(2)
    let_in = []

    def type_it():
        start.wait()
        try:
            let_in.append(check_device_code(code))
        finally:
            connection.close()

    devices = [threading.Thread(target=type_it) for _ in range(2)]
    for each in devices:
        each.start()
    for each in devices:
        each.join()

    assert sorted(record is not None for record in let_in) == [False, True]


@pytest.mark.django_db
def test_sign_57_the_server_counts_wrong_codes_with_no_code_kept():
    count_wrong_device_code()

    wrong = WrongDeviceCode.objects.get()
    assert [field.name for field in WrongDeviceCode._meta.fields] == ["id", "typed_at"]
    assert wrong.typed_at <= timezone.now()


@pytest.mark.django_db
def test_sign_57_twenty_wrong_codes_in_15_minutes_pause_every_device_code():
    for _ in range(19):
        count_wrong_device_code()
    assert device_codes_paused_until() is None

    count_wrong_device_code()

    oldest = WrongDeviceCode.objects.order_by("typed_at").first()
    assert device_codes_paused_until() == oldest.typed_at + timedelta(minutes=15)


@pytest.mark.django_db
def test_sign_57_the_pause_ends_when_the_oldest_leaves_the_15_minutes():
    for _ in range(20):
        count_wrong_device_code()
    oldest = WrongDeviceCode.objects.order_by("typed_at").first()
    oldest.typed_at -= timedelta(minutes=14, seconds=30)
    oldest.save()
    assert device_codes_paused_until() == oldest.typed_at + timedelta(minutes=15)

    oldest.typed_at -= timedelta(seconds=30)
    oldest.save()
    assert device_codes_paused_until() is None


@pytest.mark.django_db
def test_sign_57_old_wrong_codes_are_deleted_as_new_ones_come():
    old = WrongDeviceCode.objects.create(typed_at=timezone.now() - timedelta(minutes=16))

    count_wrong_device_code()

    assert not WrongDeviceCode.objects.filter(pk=old.pk).exists()
    assert WrongDeviceCode.objects.count() == 1


@pytest.mark.django_db
def test_sign_57_the_developer_is_told_with_no_code_in_the_line(caplog):
    for _ in range(20):
        count_wrong_device_code()

    lines = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert lines == ["Device codes are paused: 20 wrong device codes in the last 15 minutes."]


def test_sign_56_the_wait_is_counted_over_the_last_15_minutes():
    now = timezone.now()
    four = [now - timedelta(minutes=minutes) for minutes in (1, 2, 3, 4)]
    within = timedelta(minutes=15)

    assert wait_ends_at(four, 5, within) is None
    assert wait_ends_at([*four, now], 5, within) == now + timedelta(minutes=11)
    assert wait_ends_at([*four, now - timedelta(minutes=16)], 5, within) is None
    # With 6, the wait ends when the two oldest have left: fewer than 5 are left then.
    six = [*four, now, now - timedelta(minutes=5)]
    assert wait_ends_at(six, 5, within) == now + timedelta(minutes=11)
