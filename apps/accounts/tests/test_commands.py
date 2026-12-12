"""The developer's commands for a bad day (apps/accounts/management/commands/): a
sign-in code by phone for an owner, and a device code for any other login."""

import io
import re

import pytest
from django.core import mail
from django.core.management import CommandError, call_command

from apps.accounts.models import CodeKind, Membership, Role, SignInCode
from apps.accounts.selectors import tries_left
from apps.accounts.services import (
    check_device_code,
    check_sign_in_code,
    code_hash,
    send_sign_in_code,
)
from apps.accounts.tests.factories import MembershipFactory
from apps.workshops.tests.factories import WorkshopFactory

OWNER_EMAIL = "ravi@example.com"


@pytest.fixture
def owner():
    return MembershipFactory(owner=True, user__email=OWNER_EMAIL).user


def phoned_code(email):
    out = io.StringIO()
    call_command("sign_in_code", email, stdout=out)
    return re.match(r"Code (\d{6}), for the browser that asked at", out.getvalue()).group(1)


@pytest.mark.django_db
def test_sign_28_the_code_by_phone_works_for_the_code_the_owners_browser_holds(owner):
    record = send_sign_in_code(owner)
    emailed = re.match(r"\d{6}", mail.outbox[-1].subject).group()

    phoned = phoned_code(OWNER_EMAIL)

    record.refresh_from_db()
    assert record.code_hash == code_hash(phoned)
    assert record.code_hash != code_hash(emailed)
    assert check_sign_in_code(record.pk, phoned).user == owner


@pytest.mark.django_db
def test_sign_28_the_code_by_phone_spends_no_limit_and_starts_its_tries_again(owner):
    record = send_sign_in_code(owner)
    for _ in range(3):
        check_sign_in_code(record.pk, "abcdef")

    phoned_code(OWNER_EMAIL)

    record.refresh_from_db()
    assert tries_left(record) == 5
    assert SignInCode.objects.count() == 1


@pytest.mark.django_db
def test_sign_28_with_no_open_code_the_command_says_what_to_do(owner):
    with pytest.raises(CommandError, match="type their email on the sign-in page first"):
        phoned_code(OWNER_EMAIL)


@pytest.mark.django_db
def test_sign_28_an_email_with_no_owner_gets_no_code():
    with pytest.raises(CommandError):
        phoned_code("nobody@example.com")


def device_code_from_the_server(short_code, role, name):
    out = io.StringIO()
    call_command("device_code", short_code, role, name, stdout=out)
    return re.match(r"Code ([A-Z]{4})-([A-Z]{4}), for ", out.getvalue()), out.getvalue()


@pytest.fixture
def workshop():
    return WorkshopFactory(short_code="ab", name="Workshop A")


@pytest.mark.django_db
def test_sign_64_the_command_makes_a_device_code_with_its_new_login_and_no_maker(workshop):
    found, said = device_code_from_the_server("ab", "floor", " Floor  tablet ")

    code = found.group(1) + found.group(2)
    record = SignInCode.objects.get(kind=CodeKind.DEVICE)
    login = Membership.objects.for_workshop(workshop).get()
    assert (login.user, login.role, record.made_by) == (record.user, Role.FLOOR, None)
    assert "for Floor tablet (Floor, Workshop A). It works once, until " in said
    assert check_device_code(code) == record


@pytest.mark.django_db
def test_sign_64_the_command_never_makes_a_code_for_a_role_that_signs_in_by_email(workshop):
    with pytest.raises(CommandError, match="use sign_in_code"):
        device_code_from_the_server("ab", "owner", "Anil")
    with pytest.raises(CommandError, match="use sign_in_code"):
        device_code_from_the_server("ab", "boss", "Anil")
    assert not SignInCode.objects.exists()


@pytest.mark.django_db
def test_sign_64_the_command_refuses_an_unknown_workshop_and_a_name_that_may_not_be_used(
    workshop,
):
    MembershipFactory(owner=True, workshop=workshop, user__first_name="Ravi")

    with pytest.raises(CommandError, match="No workshop has this short code"):
        device_code_from_the_server("zz", "floor", "Floor tablet")
    with pytest.raises(CommandError, match="Ravi is an owner's name"):
        device_code_from_the_server("ab", "floor", "ravi")
    with pytest.raises(CommandError, match="Type a name"):
        device_code_from_the_server("ab", "floor", " ")
    assert not SignInCode.objects.exists()
