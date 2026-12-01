"""Reads for accounts: rules that read data, never change it (ADR-0005)."""

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import Count, Max
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts.models import (
    Browser,
    CodeKind,
    Device,
    DeviceSystem,
    Membership,
    Role,
    SignInCode,
    User,
    WrongDeviceCode,
)
from apps.accounts.roles import permissions_of
from apps.workshops.models import Branch
from apps.workshops.modules import MODULES

# The lockout for a password, the same for every workshop, as in v1 (ADR-0025).
# Only platform staff have a password (ADR-0027).
LOCK_AFTER = 5
LOCK_TIME = timedelta(minutes=15)

# Every code works for 10 minutes: an owner's emailed code, as in v1 (SIGN-16),
# and a device code (SIGN-53).
CODE_TIME = timedelta(minutes=10)

# An owner's sign-in code, as in v1 (ADR-0025): 5 tries (SIGN-22); an account
# gets one a minute, 3 an hour (SIGN-20).
WRONG_CODES = 5
CODE_GAP = timedelta(minutes=1)
CODES_PER_HOUR = 3

# A device code (ADR-0027): 8 letters from 20, with no vowels and nothing that
# looks like a digit, RFC 8628's example (SIGN-51).
DEVICE_CODE_LETTERS = "BCDFGHJKLMNPQRSTVWXZ"
DEVICE_CODE_LENGTH = 8

# Wrong device codes, counted over the last 15 minutes: 5 on one browser make it
# wait (SIGN-56), and 20 on the whole server pause every device code (SIGN-57).
WRONG_CODE_TIME = timedelta(minutes=15)
WRONG_CODES_ON_A_BROWSER = 5
WRONG_CODES_ON_THE_SERVER = 20

# The permission that says a login signs in with its email, not a device code
# (ADR-0027). One home for that rule: accounts/permissions.py gives it to owners.
SIGNS_IN_BY_EMAIL = "accounts.sign_in_by_email"


def on_this_site(request, url):
    """Whether this address is on this site, so going there can never send someone to
    another site (SIGN-13, SIGN-39)."""
    return url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )


def membership_of(user):
    """The account's membership, with its workshop, in one query; or None.

    Staff and superusers never have one (ADR-0007), whatever the data says.
    The answer is kept on the account object, and each request loads its
    account again, so a page asks once however often it checks a permission
    (ROLE-11); a changed role counts from the next request.
    """
    if not user.is_authenticated or user.is_platform_staff:
        return None
    if not hasattr(user, "_membership"):
        # not for_workshop: this is how a request finds its workshop.
        user._membership = Membership.objects.select_related("workshop").filter(user=user).first()
    return user._membership


def branch_of(membership):
    """The branch this member's pages work in: today, the workshop's first branch (ADR-0028).

    Every workshop has one, made with it. When a workshop's second place is real,
    Branch screens decide here which branch a member works in, and no page changes.
    """
    return Branch.objects.for_workshop(membership.workshop).first()


def may_open(user, view):
    """May this account open this page? The one check (ROLE-6), read by every page.

    The page's mark must name a module in the list, and a permission the
    account has. A page with no mark is refused to everyone (ROLE-8). Only a
    public page, or one that works without a workshop, may name no permission.
    """
    mark = getattr(view, "page_mark", None)
    if mark is None or mark.module not in MODULES:
        return False
    if mark.permission is None:
        public = not getattr(view, "login_required", True)
        return public or not getattr(view, "workshop_required", True)
    return user.has_perm(mark.permission)


def signs_in_by_email(membership):
    """Whether this login signs in with its email and an emailed code, like an owner's,
    rather than with a device code (SIGN-3, SIGN-50).

    Asked of the login's role, through the permission list, so it costs no query, and
    a role added later starts with a device code (ROLE-5).
    """
    return membership is not None and SIGNS_IN_BY_EMAIL in permissions_of(membership.role)


def takes_device_code(membership):
    """Whether a device code may let a device in as this login: a turned-on member's
    login that does not sign in by email (SIGN-50, SIGN-55)."""
    return (
        membership is not None
        and membership.user.is_active
        and not membership.user.is_platform_staff
        and not signs_in_by_email(membership)
    )


def account_by_username(username):
    """The account with this username, whatever its capitals; or None (SIGN-10)."""
    return User.objects.filter(username__iexact=username.strip()).first()


def minutes_locked(user):
    """How many more minutes this account is locked; 0 when it is not (SIGN-29, SIGN-33).

    Five wrong passwords in a row lock it for 15 minutes from the last one.
    A part of a minute counts as a whole one, so the page never says
    "0 minutes".
    """
    if user.wrong_passwords < LOCK_AFTER or user.last_wrong_password_at is None:
        return 0
    left = user.last_wrong_password_at + LOCK_TIME - timezone.now()
    return max(0, math.ceil(left.total_seconds() / 60))


def owner_by_email(email):
    """The turned-on owner with this email, whatever its capitals; or None (SIGN-10, SIGN-15).

    An owner is a login that signs in by email (SIGN-3).
    """
    account = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    return account if account is not None and signs_in_by_email(membership_of(account)) else None


def may_ask_for_code(user):
    """Whether this account may get a new code now: one a minute, 3 an hour (SIGN-20).

    Counted from the codes in the database, so clearing a browser's cookies
    never resets it.
    """
    now = timezone.now()
    last_hour = SignInCode.objects.filter(
        user=user, kind=CodeKind.EMAIL, created_at__gt=now - timedelta(hours=1)
    )
    asked = last_hour.aggregate(count=Count("id"), newest=Max("created_at"))
    if asked["newest"] is not None and now - asked["newest"] < CODE_GAP:
        return False
    return asked["count"] < CODES_PER_HOUR


def tries_left(sign_in_code):
    """How many more tries a code has (SIGN-16, SIGN-22).

    No tries once it is used, ended, or guessed wrong 5 times. A missing code
    (None) has none either.
    """
    if sign_in_code is None or sign_in_code.used_at is not None:
        return 0
    if sign_in_code.ends_at <= timezone.now():
        return 0
    return max(0, WRONG_CODES - sign_in_code.wrong_tries)


def code_tries_left(sign_in_code_id):
    """tries_left() for the code a browser holds, found by its id."""
    return tries_left(SignInCode.objects.filter(pk=sign_in_code_id, kind=CodeKind.EMAIL).first())


def shown_code(code):
    """A device code as it is shown: two groups of 4, like BCDF-GHJK (SIGN-51)."""
    half = DEVICE_CODE_LENGTH // 2
    return f"{code[:half]}-{code[half:]}"


def minutes_to_wait(times, limit):
    """How many minutes until fewer than `limit` of these times are left in the last 15
    minutes; 0 when fewer are already (SIGN-56, SIGN-57).

    A part of a minute counts as a whole one, so the page never says "0 minutes".
    """
    now = timezone.now()
    recent = sorted(time for time in times if now - time < WRONG_CODE_TIME)
    if len(recent) < limit:
        return 0
    # The oldest ones must leave the 15 minutes until fewer than the limit are left;
    # the last of them to leave is this one.
    frees_at = recent[len(recent) - limit] + WRONG_CODE_TIME
    return max(1, math.ceil((frees_at - now).total_seconds() / 60))


def device_codes_paused():
    """How many more minutes the whole server takes no device code; 0 when it takes them.

    While 20 wrong device codes came in the last 15 minutes, from anywhere, no device
    code is checked (SIGN-57). Counted in the database, so no browser or computer of an
    attacker escapes it.
    """
    since = timezone.now() - WRONG_CODE_TIME
    times = WrongDeviceCode.objects.filter(typed_at__gt=since).values_list("typed_at", flat=True)
    return minutes_to_wait(list(times), WRONG_CODES_ON_THE_SERVER)


def device_of(user_agent):
    """A device's system and browser, read from its browser's user agent (SIGN-62).

    As v1 did (UserSession.get_device_name), with no library: the list needs only the
    system and the browser. Some devices say what they are not:
    - an iPad's Safari asks for desktop sites, and then says it is a Mac; another
      browser on it still names itself as an iPhone or iPad browser does;
    - a big Android tablet's Chrome asks for desktop sites, and then says Linux, in its
      user agent and its platform hint too (Chrome's blog, "Chrome enables desktop mode
      by default on premium tablets").
    """
    agent = user_agent or ""
    return _system_of(agent), _browser_of(agent)


#: A browser's own word in a user agent, checked in this order: Edge, Samsung Internet
#: and Opera also say Chrome, and Chrome also says Safari.
_BROWSER_WORDS = (
    (("Edg/", "EdgA/", "EdgiOS/"), Browser.EDGE),
    (("SamsungBrowser/",), Browser.SAMSUNG),
    (("OPR/", "OPiOS/"), Browser.OPERA),
    (("Firefox/", "FxiOS/"), Browser.FIREFOX),
    (("Chrome/", "CriOS/"), Browser.CHROME),
)

#: Words only a browser on an iPhone or an iPad uses.
_APPLE_MOBILE_BROWSERS = ("CriOS/", "FxiOS/", "EdgiOS/", "OPiOS/")


def _system_of(agent):
    if "iPhone" in agent:
        return DeviceSystem.IPHONE
    if "iPad" in agent:
        return DeviceSystem.IPAD
    if "Android" in agent:
        return DeviceSystem.ANDROID_PHONE if "Mobile" in agent else DeviceSystem.ANDROID_TABLET
    if "CrOS" in agent:
        return DeviceSystem.CHROMEBOOK
    if "Macintosh" in agent:
        if any(word in agent for word in _APPLE_MOBILE_BROWSERS):
            return DeviceSystem.IPAD
        # Safari alone could be an iPad asking for desktop sites.
        if any(word in agent for word in ("Chrome/", "Firefox/", "Edg/")):
            return DeviceSystem.MAC
        return DeviceSystem.IPAD_OR_MAC
    if "Windows" in agent:
        return DeviceSystem.WINDOWS
    if "Linux" in agent:
        return DeviceSystem.TABLET_OR_LINUX
    return DeviceSystem.OTHER


def _browser_of(agent):
    for words, browser in _BROWSER_WORDS:
        if any(word in agent for word in words):
            return browser
    # Every browser on an iPhone or an iPad is Safari's engine, and an app added to
    # the Home Screen names no browser at all.
    apple = _system_of(agent) in {DeviceSystem.IPHONE, DeviceSystem.IPAD, DeviceSystem.IPAD_OR_MAC}
    if apple or "Safari/" in agent:
        return Browser.SAFARI
    return Browser.OTHER


# ---------------------------------------------------------------------------
# Logins and devices (ADR-0027)

#: The order of the cards, top to bottom: the owners, then Office, then Floor, as
#: v1's Security Hub listed the owners' devices first, then the staff's. A role added
#: later comes after these.
LOGIN_ORDER = (Role.OWNER, Role.OFFICE, Role.FLOOR)

#: The tile of each kind of device on the owners' page (static/icons/icons.svg).
DEVICE_ICONS = {
    DeviceSystem.ANDROID_PHONE: "smartphone",
    DeviceSystem.IPHONE: "smartphone",
    DeviceSystem.ANDROID_TABLET: "tablet",
    DeviceSystem.IPAD: "tablet",
    DeviceSystem.IPAD_OR_MAC: "tablet",
    DeviceSystem.TABLET_OR_LINUX: "tablet",
    DeviceSystem.MAC: "laptop",
    DeviceSystem.WINDOWS: "laptop",
    DeviceSystem.CHROMEBOOK: "laptop",
}


@dataclass
class ShownDevice:
    """One device on the owners' page: a session with a login (SIGN-62, SIGN-63)."""

    row: Device
    is_this_device: bool

    @property
    def key(self):
        """What names this device in Remove's address: the code it signed in with,
        never the session's key, which is the cookie's secret (SIGN-63)."""
        return self.row.sign_in_code_id

    @property
    def name(self):
        """Its system and browser, like Android phone, Chrome."""
        return str(self.row)

    @property
    def icon(self):
        return DEVICE_ICONS.get(self.row.system, "monitor-smartphone")

    @property
    def code(self):
        """The code it signed in with; None only for a session our sign-in did not make."""
        return self.row.sign_in_code

    @property
    def by_email(self):
        return self.code is not None and self.code.kind == CodeKind.EMAIL

    @property
    def maker(self):
        """Who made the device code it signed in with; None for an emailed code and for
        a code made on the server (SIGN-64)."""
        maker = self.code.made_by if self.code is not None else None
        return maker.shown_name() if maker is not None else None


@dataclass
class ShownLogin:
    """One card on the owners' page: a login, with its devices (SIGN-62)."""

    membership: Membership
    name: str
    takes_device_code: bool
    devices: list[ShownDevice] = field(default_factory=list)
    #: The key its New code form sends, made fresh at each showing, so New code sent
    #: twice from one open page makes one code (SIGN-54).
    new_key: uuid.UUID = field(default_factory=uuid.uuid7)

    @property
    def role_word(self):
        """The login's role, shown beside its name when the name is not the role's own
        word, like Priya, Office."""
        word = self.membership.get_role_display()
        return None if word.lower() == self.name.lower() else word


def logins_with_devices(workshop, *, this_session_key):
    """Every turned-on login of the workshop, each with its signed-in devices, the
    newest first: the owners' page (SIGN-62). A device is a session with its login, so
    no signed-in device is missing. Two queries, however many there are.
    """
    memberships = list(
        Membership.objects.for_workshop(workshop)
        .filter(user__is_active=True)
        .select_related("user")
    )
    # Its logins come from for_workshop() above: a session has no workshop of its own.
    devices = (
        Device.objects.filter(
            user__in=[membership.user_id for membership in memberships],
            expire_date__gt=timezone.now(),
        )
        .select_related("sign_in_code__made_by")
        .order_by("-last_used_at")
    )
    found = defaultdict(list)
    for device in devices:
        shown = ShownDevice(row=device, is_this_device=device.session_key == this_session_key)
        if shown.is_this_device:
            # Its row is saved only after this page is made, so it still holds the
            # visit before. The device in the owner's hand is in use now: the newest.
            device.last_used_at = timezone.now()
            found[device.user_id].insert(0, shown)
        else:
            found[device.user_id].append(shown)
    order = {role: place for place, role in enumerate(LOGIN_ORDER)}
    logins = [
        ShownLogin(
            membership=membership,
            name=membership.user.shown_name(),
            takes_device_code=takes_device_code(membership),
            devices=found[membership.user_id],
        )
        for membership in memberships
    ]
    # By name whatever its capitals, so a name typed in small letters is not sent last.
    logins.sort(
        key=lambda shown: (order.get(shown.membership.role, len(order)), shown.name.casefold())
    )
    return logins


def login_for_a_code(workshop, key):
    """The login of this workshop with this membership's key, when a device code may be
    made for it; otherwise None (SIGN-50). Another workshop's is never found (ROLE-10)."""
    membership = (
        Membership.objects.for_workshop(workshop).filter(pk=key).select_related("user").first()
    )
    return membership if takes_device_code(membership) else None


def devices_signed_in_with(workshop, code_key):
    """The devices that signed in with this code, for Remove (SIGN-63): none when that
    device is already signed out, its session removed or ended. None when the code is
    not one of this workshop's logins', so another workshop's device is never found
    (ROLE-10).

    Answers the login's name, and its devices as the owners' page shows them.
    """
    code = SignInCode.objects.filter(pk=code_key).select_related("user").first()
    if code is None:
        return None
    if not Membership.objects.for_workshop(workshop).filter(user_id=code.user_id).exists():
        return None
    devices = Device.objects.filter(
        sign_in_code=code, user_id=code.user_id, expire_date__gt=timezone.now()
    )
    shown = [ShownDevice(row=row, is_this_device=False) for row in devices]
    return code.user.shown_name(), shown
