"""Test data for accounts (factory-boy, ADR-0013).

Like the real accounts: a member's username starts with the workshop's short
code (SIGN-7); no member has a password (ADR-0027); Office and Floor have no
email, and sign in with a device code (SIGN-6); an owner has an email (SIGN-3,
SIGN-4). Only platform staff have a password, from UserFactory.
"""

import factory
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.utils import timezone
from factory.django import DjangoModelFactory, Password

from apps.accounts.models import (
    Browser,
    CodeKind,
    Device,
    DeviceSystem,
    Membership,
    Role,
    SignInCode,
    User,
)
from apps.accounts.selectors import CODE_TIME
from apps.accounts.services import code_hash
from apps.accounts.sessions import DEVICE, SessionStore
from apps.workshops.tests.factories import WorkshopFactory

#: The password of every account UserFactory makes: platform staff, at the admin's page.
PASSWORD = "test-password"

#: The plain code of every device code DeviceCodeFactory makes, unless a test says another.
DEVICE_CODE = "BCDFGHJK"


class UserFactory(DjangoModelFactory):
    """An account with a password and no email, in no workshop: platform staff, with
    is_staff."""

    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    password = Password(PASSWORD)


def member_username(user, n):
    """Like ab.member3: the workshop's short code, a dot and a login name."""
    return f"{user.factory_parent.workshop.short_code}.member{n}"


class MembershipFactory(DjangoModelFactory):
    """A member with the least access, unless a test asks for another role. No member
    has a password: a plain None makes it unusable, as for a real login.

    MembershipFactory(owner=True) makes an owner, with an email.
    """

    class Meta:
        model = Membership

    class Params:
        owner = factory.Trait(
            role=Role.OWNER,
            user=factory.SubFactory(
                UserFactory,
                username=factory.LazyAttributeSequence(member_username),
                email=factory.LazyAttribute(lambda user: f"{user.username}@example.com"),
                password=None,
            ),
        )

    workshop = factory.SubFactory(WorkshopFactory)
    user = factory.SubFactory(
        UserFactory, username=factory.LazyAttributeSequence(member_username), password=None
    )
    role = Role.FLOOR


class DeviceCodeFactory(DjangoModelFactory):
    """A device code for a Floor login, made on the server unless a test names an owner
    (SIGN-64). Its plain code is DEVICE_CODE, unless a test gives another as `code`.

    DeviceCodeFactory(used=True) makes one a device has signed in with.
    """

    class Meta:
        model = SignInCode
        exclude = ["code"]

    class Params:
        used = factory.Trait(used_at=factory.LazyFunction(timezone.now))

    code = DEVICE_CODE
    user = factory.LazyAttribute(lambda _: MembershipFactory().user)
    kind = CodeKind.DEVICE
    code_hash = factory.LazyAttribute(lambda made: code_hash(made.code))
    created_at = factory.LazyFunction(timezone.now)
    ends_at = factory.LazyAttribute(lambda made: made.created_at + CODE_TIME)


def signed_in_device(user, code=None, *, system=DeviceSystem.ANDROID_PHONE, browser=Browser.CHROME):
    """A browser signed in as this login with this code, as our sign-in leaves it: a
    session saved by the real store, so its row has every column (SIGN-62). Its
    session_key is the cookie a test client can carry."""
    store = SessionStore()
    store[SESSION_KEY] = str(user.pk)
    store[BACKEND_SESSION_KEY] = "apps.accounts.backends.SignInBackend"
    store[HASH_SESSION_KEY] = user.get_session_auth_hash()
    store[DEVICE] = {
        "code": str(code.pk) if code else None,
        "system": system.value,
        "browser": browser.value,
    }
    store.create()
    return Device.objects.get(session_key=store.session_key)
