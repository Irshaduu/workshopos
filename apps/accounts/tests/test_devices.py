"""Devices: each browser's session, Django's own row with its login (ADR-0027).

apps/accounts/models.py (Device), sessions.py (the store), and the owners' list in
selectors.py. The page is tested in test_logins_page.py.
"""

import re
import uuid
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.core import mail
from django.db import IntegrityError, connection, models
from django.utils import timezone

from apps.accounts.models import Browser, CodeKind, Device, DeviceSystem, Role, SignInCode
from apps.accounts.selectors import ShownDevice, logins_with_devices
from apps.accounts.services import link_device, remove_device
from apps.accounts.sessions import DEVICE, SessionStore
from apps.accounts.tests.factories import DeviceCodeFactory, MembershipFactory, signed_in_device

ANDROID_PHONE = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)


@pytest.fixture
def floor():
    return MembershipFactory(role=Role.FLOOR, workshop__short_code="ab", user__username="ab.floor")


@pytest.fixture
def owner(floor):
    return MembershipFactory(
        owner=True, workshop=floor.workshop, user__email="ravi@example.com"
    ).user


def listed(workshop):
    """Each card's title on the owners' list, with the system of each of its devices."""
    return {
        card.title: [device.row.system for device in card.devices]
        for card in logins_with_devices(workshop, this_session_key=None)
    }


@pytest.mark.django_db
def test_sign_62_a_device_code_sign_in_makes_its_row_with_its_login_and_code(client, floor, owner):
    code, record = link_device(floor.workshop, Role.FLOOR, "Floor tablet", uuid.uuid7(), by=owner)

    client.post("/sign-in/", {"who": code}, headers={"User-Agent": ANDROID_PHONE})

    device = Device.objects.get(session_key=client.session.session_key)
    assert (device.user, device.sign_in_code) == (record.user, record)
    assert (device.system, device.browser) == (DeviceSystem.ANDROID_PHONE, Browser.CHROME)
    assert listed(floor.workshop)["Floor"] == [DeviceSystem.ANDROID_PHONE]


@pytest.mark.django_db
def test_sign_62_an_owners_emailed_code_makes_its_row_too(client, owner):
    client.post("/sign-in/", {"who": "ravi@example.com"})
    code = re.match(r"\d{6}", mail.outbox[-1].subject).group()

    client.post("/sign-in/code/", {"code": code})

    device = Device.objects.get(session_key=client.session.session_key)
    assert device.user == owner
    assert device.sign_in_code == SignInCode.objects.get(user=owner)


@pytest.mark.django_db
def test_sign_62_a_sign_in_that_keeps_nothing_still_shows_its_device(client, floor):
    # Nothing can hide: the login comes from the session's own data at every save.
    client.force_login(floor.user)
    client.get("/")

    assert listed(floor.workshop)["Floor"] == [""]


@pytest.mark.django_db
def test_sign_62_a_browser_on_the_sign_in_steps_has_no_login(client):
    client.post("/sign-in/", {"who": "nobody@example.com"})

    assert Device.objects.get(session_key=client.session.session_key).user is None


@pytest.mark.django_db
def test_sign_62_last_used_moves_at_each_visit(client, floor):
    client.force_login(floor.user)
    client.get("/")
    device = Device.objects.get(session_key=client.session.session_key)
    device.last_used_at = timezone.now() - timedelta(days=3)
    device.save()

    client.get("/")

    device.refresh_from_db()
    assert timezone.now() - device.last_used_at < timedelta(minutes=1)


@pytest.mark.django_db
def test_sign_36_each_visit_starts_the_40_days_again(client, floor):
    client.force_login(floor.user)
    device = Device.objects.get(session_key=client.session.session_key)
    device.expire_date = timezone.now() + timedelta(days=1)
    device.save()

    client.get("/")

    device.refresh_from_db()
    assert device.expire_date > timezone.now() + timedelta(days=39)


@pytest.mark.django_db
def test_sign_62_an_ended_session_and_a_turned_off_login_are_not_listed(floor):
    office = MembershipFactory(role=Role.OFFICE, workshop=floor.workshop)
    ended = signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))
    ended.expire_date = timezone.now() - timedelta(seconds=1)
    ended.save()
    signed_in_device(office.user, DeviceCodeFactory(user=office.user, used=True))
    office.user.is_active = False
    office.user.save()

    assert listed(floor.workshop) == {"Office": [], "Floor": []}


@pytest.mark.django_db
def test_sign_62_another_workshops_devices_are_never_listed(floor):
    theirs = MembershipFactory()
    signed_in_device(theirs.user, DeviceCodeFactory(user=theirs.user, used=True))

    assert listed(floor.workshop) == {"Office": [], "Floor": []}


@pytest.mark.django_db
def test_sign_62_a_card_for_each_owner_then_one_for_each_role_with_device_codes(floor, owner):
    MembershipFactory(owner=True, workshop=floor.workshop, user__first_name="anil")

    cards = logins_with_devices(floor.workshop, this_session_key=None)

    # The owners by name, whatever its capitals; then Office and Floor, always shown.
    assert [(card.title, card.role) for card in cards] == [
        ("anil", None),
        (owner.shown_name(), None),
        ("Office", Role.OFFICE),
        ("Floor", Role.FLOOR),
    ]
    assert [card.role_word for card in cards] == ["Owner", "Owner", None, None]


@pytest.mark.django_db
def test_sign_62_a_roles_card_holds_every_device_of_its_logins_under_each_logins_name(floor, owner):
    for name in ("Priya", "Anu"):
        code, record = link_device(floor.workshop, Role.OFFICE, name, uuid.uuid7(), by=owner)
        signed_in_device(record.user, record)
    signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))

    cards = {
        card.title: card for card in logins_with_devices(floor.workshop, this_session_key=None)
    }

    # The newest first.
    assert [device.shown_name for device in cards["Office"].devices] == ["Anu", "Priya"]
    assert [device.shown_name for device in cards["Floor"].devices] == ["Floor"]


@pytest.mark.django_db
def test_sign_62_a_login_with_no_device_is_not_shown_and_is_not_read(
    floor, owner, django_assert_num_queries
):
    for _ in range(5):
        link_device(floor.workshop, Role.OFFICE, "Priya", uuid.uuid7(), by=owner)

    with django_assert_num_queries(2) as asked:
        cards = logins_with_devices(floor.workshop, this_session_key=None)

    assert [card.devices for card in cards] == [[], [], []]
    # Logins add up, one for every code ever made (ADR-0041), so the page asks PostgreSQL
    # only for the owners and the logins with a device, never for every login.
    assert "EXISTS" in asked.captured_queries[0]["sql"]


@pytest.mark.django_db
def test_sign_62_this_device_comes_first_on_its_card(floor, owner):
    older = signed_in_device(owner, DeviceCodeFactory(user=owner, kind=CodeKind.EMAIL, used=True))
    signed_in_device(owner, DeviceCodeFactory(user=owner, kind=CodeKind.EMAIL, used=True))

    cards = logins_with_devices(floor.workshop, this_session_key=older.session_key)

    assert [device.is_this_device for device in cards[0].devices] == [True, False]


@pytest.mark.django_db
def test_sign_63_remove_signs_the_device_out_at_its_next_request(client, floor, owner):
    code = DeviceCodeFactory(user=floor.user, made_by=owner, used=True)
    device = signed_in_device(floor.user, code)
    client.cookies["sessionid"] = device.session_key
    assert client.get("/").status_code == 200

    assert remove_device(floor.workshop, code.pk) == ("Floor", "Android phone, Chrome")

    assert client.get("/").url == "/sign-in/?next=/"
    assert not Device.objects.filter(session_key=device.session_key).exists()


@pytest.mark.django_db
def test_sign_63_a_device_already_signed_out_is_said_so(floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    signed_in_device(floor.user, code)
    remove_device(floor.workshop, code.pk)

    assert remove_device(floor.workshop, code.pk) == ()


@pytest.mark.django_db
def test_sign_63_a_device_whose_session_ended_is_already_signed_out(floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    ended = signed_in_device(floor.user, code)
    ended.expire_date = timezone.now() - timedelta(seconds=1)
    ended.save()

    assert remove_device(floor.workshop, code.pk) == ()


@pytest.mark.django_db
def test_sign_63_another_workshops_device_is_never_found_and_stays(floor):
    theirs = MembershipFactory()
    code = DeviceCodeFactory(user=theirs.user, used=True)
    device = signed_in_device(theirs.user, code)

    assert remove_device(floor.workshop, code.pk) is None
    assert Device.objects.filter(session_key=device.session_key).exists()


@pytest.mark.django_db
def test_a_code_that_a_device_points_to_is_never_deleted(floor):
    code = DeviceCodeFactory(user=floor.user, used=True)
    signed_in_device(floor.user, code)

    with pytest.raises(models.RestrictedError):
        code.delete()


@pytest.mark.django_db
def test_turning_a_login_off_is_the_way_and_deleting_it_takes_its_devices(floor):
    # A login is never deleted (docs/MODULES.md). If one ever is, its sessions go with it.
    code = DeviceCodeFactory(user=floor.user, used=True)
    signed_in_device(floor.user, code)

    floor.delete()
    floor.user.delete()

    assert not Device.objects.exists()


def test_the_device_table_has_no_rule_that_could_refuse_a_save():
    # A refused save would refuse every sign-in (Device's docstring).
    unique = [field.name for field in Device._meta.fields if field.unique and not field.primary_key]

    assert Device._meta.constraints == []
    assert Device._meta.unique_together == ()
    assert unique == []


@pytest.mark.django_db
def test_sign_62_a_devices_name_is_its_system_and_browser_never_its_key(floor):
    device = signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))

    assert str(device) == "Android phone, Chrome"
    assert device.session_key not in repr(device)
    shown = ShownDevice(row=device, shown_name="Floor", is_this_device=False)
    assert device.session_key not in repr(shown)


@pytest.mark.django_db
def test_a_session_removed_while_its_request_ran_saves_nothing_and_raises_nothing(floor):
    device = signed_in_device(floor.user, DeviceCodeFactory(user=floor.user, used=True))
    store = SessionStore(device.session_key)
    store["anything"] = "changed"
    Device.objects.filter(pk=device.pk).delete()

    store.save()

    assert not Device.objects.filter(pk=device.pk).exists()


@pytest.mark.django_db
def test_a_new_session_refused_for_another_reason_is_raised_never_tried_for_ever(monkeypatch):
    # PostgreSQL checks a link when its transaction ends; at once here, as on a server,
    # where a session's save is its own transaction.
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    tried = []
    new_key = SessionStore._get_new_session_key

    def counted(store):
        tried.append(1)
        assert len(tried) < 3, "create() kept trying new keys"
        return new_key(store)

    monkeypatch.setattr(SessionStore, "_get_new_session_key", counted)
    store = SessionStore()
    # A login deleted while the request ran.
    store["_auth_user_id"] = str(uuid.uuid7())

    with pytest.raises(IntegrityError, match="though its key was free"):
        store.create()
    assert len(tried) == 1


@pytest.mark.django_db
def test_the_store_cleans_what_it_saves(floor):
    store = SessionStore()
    store["_auth_user_id"] = "not a key"
    store[DEVICE] = {"code": str(uuid.uuid7()), "system": "a phone", "browser": 42}

    row = store.create_model_instance(store._get_session(no_load=True))

    assert (row.user_id, row.system, row.browser) == (None, "", "")


@pytest.mark.django_db
def test_djangos_async_save_keeps_the_columns(floor):
    store = SessionStore()
    store["_auth_user_id"] = str(floor.user.pk)
    store[DEVICE] = {"code": None, "system": "android_tablet", "browser": "chrome"}

    row = async_to_sync(store.acreate_model_instance)(store._get_session(no_load=True))

    assert (row.user_id, row.system, row.browser) == (floor.user.pk, "android_tablet", "chrome")
    assert row.last_used_at is not None
