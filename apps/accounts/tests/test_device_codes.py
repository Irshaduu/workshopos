"""Device codes (apps/accounts/services.py and selectors.py, ADR-0027, ADR-0041).

An owner makes a code and says who it is for; the code gets its own new login, and the
new device types it. The sign-in page's answers are tested in test_sign_in_pages.py.
"""

import hashlib
import threading
import time
import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import CodeKind, Membership, Role, SignInCode, User, WrongDeviceCode
from apps.accounts.selectors import (
    DEVICE_CODE_LETTERS,
    device_codes_paused_until,
    role_takes_device_code,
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
def owner():
    """An owner, shown as Ravi."""
    return MembershipFactory(owner=True, workshop__short_code="ab", user__first_name="Ravi")


def made(owner, name="Floor tablet", role=Role.FLOOR, key=None):
    """A new device code that this owner makes for this name, and its record."""
    return link_device(owner.workshop, role, name, key or uuid.uuid7(), by=owner.user)


def made_minutes_ago(record, minutes):
    record.created_at -= timedelta(minutes=minutes)
    record.ends_at -= timedelta(minutes=minutes)
    record.save()


def logins():
    return User.objects.count()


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
def test_sign_50_an_owner_makes_a_code_and_its_new_login_of_the_cards_role(owner):
    code, record = made(owner, "Priya", Role.OFFICE)

    login = Membership.objects.for_workshop(owner.workshop).get(user=record.user)
    assert (login.role, record.user.shown_name()) == (Role.OFFICE, "Priya")
    assert (record.made_by, record.kind) == (owner.user, CodeKind.DEVICE)
    assert check_device_code(code) == record


def test_sign_50_new_code_is_for_a_role_that_does_not_sign_in_by_email():
    assert role_takes_device_code(Role.OFFICE)
    assert role_takes_device_code(Role.FLOOR)
    assert not role_takes_device_code(Role.OWNER)
    assert not role_takes_device_code("boss")


@pytest.mark.django_db
def test_sign_50_a_code_is_never_made_for_a_role_that_signs_in_by_email(owner):
    before = logins()

    with pytest.raises(ValueError, match="only for a role that signs in with one"):
        made(owner, "Anil", Role.OWNER)

    assert not SignInCode.objects.exists()
    assert logins() == before


@pytest.mark.django_db
def test_sign_70_every_code_has_its_own_new_login_with_no_password_and_no_email(owner):
    key = uuid.uuid7()
    _, first = made(owner, "Priya", Role.OFFICE, key)
    _, second = made(owner, "Priya", Role.OFFICE)

    # The same name again never finds the login before: a fresh one, with the same name.
    assert first.user != second.user
    assert (first.user.shown_name(), second.user.shown_name()) == ("Priya", "Priya")
    # Nobody types this username: the short code, a dot and the code's key (SIGN-7).
    assert first.user.username == f"ab.{key.hex}"
    assert not first.user.has_usable_password()
    assert first.user.email == ""


@pytest.mark.django_db
def test_sign_70_a_login_has_one_code_so_each_change_leads_back_to_who_let_it_in(owner):
    _, record = made(owner, "Priya", Role.OFFICE)
    made(owner, "Priya", Role.OFFICE)

    assert SignInCode.objects.filter(user=record.user).get() == record
    assert record.made_by == owner.user


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("Priya", "Priya"),
        ("  priya   k ", "priya k"),
        ("Anu\u00a0K", "Anu K"),
        # Its capitals stay as typed: a name for a shared device is not a person's name.
        ("iPad reception", "iPad reception"),
        ("priya's phone", "priya's phone"),
        ("2nd floor tablet", "2nd floor tablet"),
        # What nobody can see goes, like the marks a chat app puts around copied text.
        ("\u200eFloor\u200b tablet\u202e", "Floor tablet"),
        # The joiners that Malayalam letters need stay between letters. At an end, where
        # one joins nothing, it goes: the menu's round letter is a name's first letter.
        ("\u0d28\u0d4d\u200d\u0d31", "\u0d28\u0d4d\u200d\u0d31"),
        ("\u200d Priya\u200c", "Priya"),
    ],
)
def test_sign_69_a_name_is_kept_as_typed_with_its_spaces_tidied(owner, typed, kept):
    _, record = made(owner, typed)

    assert record.user.shown_name() == kept


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("typed", "why"),
    [
        ("", "Type a name."),
        ("   ", "Type a name."),
        # Nothing to read: only unseen characters, or no letter and no digit.
        ("\u200b\u200e", "Type a name."),
        ("\u200d", "Type a name."),
        ("...", "Type a name."),
        ("x" * 41, "A name has up to 40 letters."),
        ("Ravi", "Ravi is an owner's name. Type another name."),
        (" ravi ", "Ravi is an owner's name. Type another name."),
        ("RAVI", "Ravi is an owner's name. Type another name."),
        # Read as a person reads it: an unseen character never makes another name.
        ("Ra\u200bvi", "Ravi is an owner's name. Type another name."),
        ("Ravi\u200d", "Ravi is an owner's name. Type another name."),
    ],
)
def test_sign_69_a_name_that_may_not_be_used_is_refused_and_nothing_is_made(owner, typed, why):
    before = logins()

    with pytest.raises(ValidationError) as refused:
        made(owner, typed)

    assert refused.value.messages == [why]
    assert logins() == before
    assert not SignInCode.objects.exists()


@pytest.mark.django_db
def test_sign_69_a_name_of_40_letters_is_taken(owner):
    _, record = made(owner, "x" * 40)

    assert record.user.shown_name() == "x" * 40


@pytest.mark.django_db
def test_sign_69_a_turned_off_owners_name_is_still_an_owners_name(owner):
    MembershipFactory(
        owner=True, workshop=owner.workshop, user__first_name="Anil", user__is_active=False
    )

    with pytest.raises(ValidationError, match="Anil is an owner's name"):
        made(owner, "anil")


@pytest.mark.django_db
def test_sign_69_an_owner_with_no_name_of_their_own_is_shown_by_their_username(owner):
    MembershipFactory(owner=True, workshop=owner.workshop, user__username="ab.suresh")

    with pytest.raises(ValidationError, match="Suresh is an owner's name"):
        made(owner, "Suresh")


@pytest.mark.django_db
def test_sign_69_an_owners_name_typed_with_other_spaces_is_still_that_owners_name(owner):
    # An owner's name is typed in the admin, where nothing tidies it.
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="Anil  Kumar")

    with pytest.raises(ValidationError, match="is an owner's name"):
        made(owner, "anil kumar")


@pytest.mark.django_db
def test_sign_69_another_workshops_owner_does_not_take_a_name_here(owner):
    MembershipFactory(owner=True, user__first_name="Anil")

    _, record = made(owner, "Anil")

    assert record.user.shown_name() == "Anil"


@pytest.mark.django_db
def test_sign_69_two_devices_may_have_the_same_name_in_any_role(owner):
    office, _ = made(owner, "Priya", Role.OFFICE)
    check_device_code(office)
    again, _ = made(owner, "Priya", Role.OFFICE)
    check_device_code(again)
    made(owner, "Priya", Role.FLOOR)

    names = [login.user.shown_name() for login in Membership.objects.exclude(pk=owner.pk)]
    assert names == ["Priya", "Priya", "Priya"]


@pytest.mark.django_db
def test_sign_53_a_code_works_once(owner):
    code, _ = made(owner)

    assert check_device_code(code) is not None
    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_53_a_code_ends_after_10_minutes(owner):
    code, record = made(owner)
    made_minutes_ago(record, 10)

    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_53_a_code_still_works_just_before_10_minutes(owner):
    code, record = made(owner)
    made_minutes_ago(record, 9)

    assert check_device_code(code) == record


@pytest.mark.django_db
@pytest.mark.parametrize("again", ["Priya", "priya", " PRIYA ", "Pri\u200bya"])
def test_sign_53_a_new_code_for_the_same_name_ends_the_one_before(owner, again):
    first, _ = made(owner, "Priya", Role.OFFICE)
    second, _ = made(owner, again, Role.OFFICE)

    assert check_device_code(first) is None
    assert check_device_code(second) is not None


@pytest.mark.django_db
def test_sign_53_a_login_with_no_name_of_its_own_counts_by_its_shown_name(owner):
    # A login made before New code asked for a name, shown as Floor.
    old = MembershipFactory(workshop=owner.workshop, user__username="ab.floor")
    DeviceCodeFactory(user=old.user)

    made(owner, "floor", Role.FLOOR)

    assert check_device_code(DEVICE_CODE) is None


@pytest.mark.django_db
def test_sign_53_an_ended_code_ends_in_the_past_for_every_clock(owner, monkeypatch):
    first, record = made(owner, "Priya", Role.OFFICE)
    made(owner, "Priya", Role.OFFICE)

    # A device that read its clock just before the new code was made, and asked
    # PostgreSQL just after: the ended code must not look open to it.
    just_before = record.created_at + timedelta(microseconds=1)
    monkeypatch.setattr("apps.accounts.services.timezone.now", lambda: just_before)

    assert check_device_code(first) is None


@pytest.mark.django_db
def test_sign_53_a_new_code_for_another_name_leaves_this_one_working(owner):
    priyas, _ = made(owner, "Priya", Role.OFFICE)

    made(owner, "Anu", Role.OFFICE)
    made(owner, "Priya K", Role.OFFICE)

    assert check_device_code(priyas) is not None


@pytest.mark.django_db
def test_sign_53_the_same_name_on_another_roles_card_ends_the_one_before_too(owner):
    # Made on the wrong card, then made again on the right one.
    on_floor, _ = made(owner, "Priya", Role.FLOOR)

    on_office, _ = made(owner, "Priya", Role.OFFICE)

    assert check_device_code(on_floor) is None
    assert check_device_code(on_office) is not None


@pytest.mark.django_db
def test_sign_53_the_same_name_in_another_workshop_leaves_this_one_working(owner):
    priyas, _ = made(owner, "Priya", Role.OFFICE)

    made(MembershipFactory(owner=True), "Priya", Role.OFFICE)

    assert check_device_code(priyas) is not None


@pytest.mark.django_db
def test_sign_53_a_code_that_was_used_is_left_as_it_was_by_a_new_one_for_its_name(owner):
    first, record = made(owner, "Priya", Role.OFFICE)
    check_device_code(first)
    record.refresh_from_db()
    ends_at = record.ends_at

    made(owner, "Priya", Role.OFFICE)

    record.refresh_from_db()
    assert record.ends_at == ends_at


@pytest.mark.django_db(transaction=True)
def test_sign_53_a_code_typed_at_that_very_moment_is_left_as_it_was():
    # A device types the code while the owner makes a new one for its name. The new code
    # reads it as unused, then waits for the device's row: once used, it is not ended.
    owner = MembershipFactory(owner=True)
    _, record = made(owner, "Priya", Role.OFFICE)
    ends_at = record.ends_at
    typed, go_on = threading.Event(), threading.Event()

    def type_it():
        try:
            with transaction.atomic():
                row = SignInCode.objects.select_for_update().get(pk=record.pk)
                row.used_at = timezone.now()
                row.save(update_fields=["used_at"])
                typed.set()
                go_on.wait(timeout=10)
        finally:
            connection.close()

    def make_again():
        try:
            made(owner, "Priya", Role.OFFICE)
        finally:
            connection.close()

    device, maker = threading.Thread(target=type_it), threading.Thread(target=make_again)
    device.start()
    typed.wait(timeout=10)
    maker.start()
    # Time for the maker to read the unused codes and reach the row the device holds.
    time.sleep(1)
    go_on.set()
    device.join()
    maker.join()

    record.refresh_from_db()
    assert record.used_at is not None
    assert record.ends_at == ends_at


@pytest.mark.django_db
def test_sign_54_the_same_key_twice_makes_one_code_and_one_login(owner):
    key = uuid.uuid7()
    code, record = made(owner, "Priya", Role.OFFICE, key)
    before = logins()

    again = made(owner, "Priya", Role.OFFICE, key)

    # No code the second time: it was shown in the first answer only.
    assert again == (None, record)
    # The same key with another name or card, from a page the browser kept: the one
    # saved first is the answer, and nothing more is made.
    assert made(owner, "Anu", Role.FLOOR, key) == (None, record)
    assert (SignInCode.objects.count(), logins()) == (1, before)
    assert check_device_code(code) == record


@pytest.mark.django_db
def test_sign_54_a_repeat_is_a_repeat_even_when_its_name_would_be_refused_by_now(owner):
    key = uuid.uuid7()
    _, record = made(owner, "Anil", Role.OFFICE, key)
    MembershipFactory(owner=True, workshop=owner.workshop, user__first_name="Anil")

    assert made(owner, "Anil", Role.OFFICE, key) == (None, record)


@pytest.mark.django_db
def test_sign_54_a_key_saved_for_another_workshop_is_not_found(owner):
    key = uuid.uuid7()
    made(owner, "Priya", Role.OFFICE, key)
    before = logins()

    with pytest.raises(Http404):
        made(MembershipFactory(owner=True), "Priya", Role.OFFICE, key)

    assert (SignInCode.objects.count(), logins() - 1) == (1, before)


@pytest.mark.django_db
def test_sign_54_only_a_uuid7_becomes_a_key_and_nothing_is_left_behind(owner):
    before = logins()

    with pytest.raises(Http404):
        made(owner, "Priya", Role.OFFICE, uuid.uuid4())

    assert logins() == before
    assert not SignInCode.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_sign_54_the_same_send_twice_at_one_moment_makes_one_login():
    # Two connections each need a real commit, like the lockout's test.
    owner = MembershipFactory(owner=True)
    key = uuid.uuid7()
    start = threading.Barrier(2)
    answers = []

    def send():
        start.wait()
        try:
            answers.append(made(owner, "Priya", Role.OFFICE, key))
        finally:
            connection.close()

    sends = [threading.Thread(target=send) for _ in range(2)]
    for each in sends:
        each.start()
    for each in sends:
        each.join()

    # One got the code; the other found the key saved.
    assert sorted(code is not None for code, _record in answers) == [False, True]
    assert SignInCode.objects.count() == 1
    assert Membership.objects.filter(role=Role.OFFICE).count() == 1


@pytest.mark.django_db
def test_sign_55_a_code_for_a_login_turned_off_after_it_was_made_lets_nobody_in(owner):
    code, record = made(owner)
    record.user.is_active = False
    record.user.save()

    assert check_device_code(code) is None


@pytest.mark.django_db
def test_sign_55_a_device_code_never_lets_in_a_login_that_signs_in_by_email(owner):
    # A row no page can make: a device code for an owner's login.
    DeviceCodeFactory(user=owner.user)

    assert check_device_code(DEVICE_CODE) is None


@pytest.mark.django_db
def test_sign_55_an_emailed_code_is_never_a_device_code(owner):
    SignInCode.objects.create(
        user=owner.user,
        code_hash=code_hash(DEVICE_CODE),
        created_at=timezone.now(),
        ends_at=timezone.now() + timedelta(minutes=10),
    )

    assert check_device_code(DEVICE_CODE) is None


@pytest.mark.django_db
def test_sign_59_a_code_keeps_who_made_it_for_which_login_and_when_it_was_used(owner):
    before = timezone.now()
    code, record = made(owner, "Priya", Role.OFFICE)

    check_device_code(code)

    record.refresh_from_db()
    assert (record.made_by, record.user.shown_name()) == (owner.user, "Priya")
    assert before <= record.created_at <= record.used_at <= timezone.now()


@pytest.mark.django_db
def test_sign_24_a_device_code_is_kept_only_as_a_hash_with_the_secret_key(owner, settings):
    code, record = made(owner)

    assert code not in record.code_hash
    assert record.code_hash != hashlib.sha256(code.encode()).hexdigest()
    settings.SECRET_KEY = "another server's secret key"
    assert code_hash(code) != record.code_hash


@pytest.mark.django_db(transaction=True)
def test_sign_58_two_devices_with_one_code_at_the_same_moment_meet_at_a_lock():
    # Two connections each need a real commit, like the lockout's test.
    code, _ = made(MembershipFactory(owner=True))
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
