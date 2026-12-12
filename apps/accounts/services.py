"""Changes in accounts: rules that change data (ADR-0005)."""

import logging
import secrets

from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import RegexValidator
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import (
    CodeKind,
    Device,
    Membership,
    Role,
    SignInCode,
    User,
    WrongDeviceCode,
)
from apps.accounts.selectors import (
    CODE_TIME,
    DEVICE_CODE_LENGTH,
    DEVICE_CODE_LETTERS,
    LOCK_TIME,
    WRONG_CODE_TIME,
    WRONG_CODES,
    WRONG_CODES_ON_THE_SERVER,
    code_wait,
    devices_signed_in_with,
    membership_of,
    minutes_locked,
    owner_by_email,
    role_takes_device_code,
    shown_name_problem,
    signs_in_by_email,
    takes_device_code,
    tries_left,
)
from apps.core.text import kept_as_typed, name_key
from apps.workshops.models import Branch, Workshop
from apps.workshops.services import save_once

logger = logging.getLogger(__name__)

# The part of a member's username after the short code and the dot.
login_name_form = RegexValidator(
    r"^[a-z0-9]+$", _("A login name is small letters and digits only, like floor or ravi.")
)


def member_username(workshop, login_name):
    """A member's username: the workshop's short code, a dot and a login name,
    like ab.floor (SIGN-7). So it stays unique on a shared server, and when a
    workshop moves to one."""
    login_name_form(login_name)
    return f"{workshop.short_code}.{login_name}"


@transaction.atomic
def create_workshop(*, name, short_code, branch_name, owners):
    """A new workshop with its first branch and every owner it has (ADR-0006, ADR-0007,
    ADR-0025, SIGN-71).

    `owners` holds each owner's login name and email, like [("ravi", "ravi@example.com")].
    No page adds an owner yet, so a workshop is made with all of them. Each owner's
    username is the short code, a dot and the login name (SIGN-7); each needs an email
    (SIGN-4), and has no password, because an owner signs in with a code sent to that
    email (SIGN-3). Every record is saved together, or none of them: a refused part
    leaves nothing behind.
    """
    owners = list(owners)
    if not owners:
        raise ValidationError(_("A workshop needs an owner."))
    workshop = Workshop(name=name, short_code=short_code)
    records = [workshop, Branch(workshop=workshop, name=branch_name)]
    for login_name, email in owners:
        if not email:
            raise ValidationError({"email": _("An owner needs an email: it is how they sign in.")})
        owner = User(
            username=member_username(workshop, login_name),
            email=User.objects.normalize_email(email),
        )
        owner.set_unusable_password()
        records += [owner, Membership(workshop=workshop, user=owner, role=Role.OWNER)]
    for record in records:
        record.full_clean()
        record.save()
    return workshop


@transaction.atomic
def count_wrong_password(user):
    """Counts one more wrong password for this account (SIGN-29, SIGN-30).

    The account's row is locked first, so two wrong tries at the same moment
    count as two. A wrong password 15 minutes or more after the one before
    starts the count again at one. While the account is locked, nothing is
    counted, so the lock never grows longer (SIGN-32).
    """
    account = User.objects.select_for_update().get(pk=user.pk)
    if minutes_locked(account):
        return
    now = timezone.now()
    last = account.last_wrong_password_at
    in_a_row = last is not None and now - last < LOCK_TIME
    account.wrong_passwords = account.wrong_passwords + 1 if in_a_row else 1
    account.last_wrong_password_at = now
    account.save(update_fields=["wrong_passwords", "last_wrong_password_at"])


def clear_wrong_passwords(user):
    """The right password clears the count (SIGN-34). An account with no count costs no write."""
    if user.wrong_passwords:
        User.objects.filter(pk=user.pk).update(wrong_passwords=0, last_wrong_password_at=None)
        user.wrong_passwords = 0
        user.last_wrong_password_at = None


class CodeNotSent(Exception):
    """The email with a sign-in code did not go out (SIGN-25)."""


class CodeNotYet(Exception):
    """The account may not get a new code yet (SIGN-20). `wait` says which limit holds,
    and until when (selectors.CodeWait)."""

    def __init__(self, wait):
        super().__init__(wait)
        self.wait = wait


def code_hash(code):
    """A sign-in code, kept only as a hash made with the server's secret key (SIGN-24).

    A plain hash of a 6-digit code is undone in seconds by trying every
    code; this one cannot be, without the secret key.
    """
    return salted_hmac("accounts.SignInCode", code, algorithm="sha256").hexdigest()


@sensitive_variables()
def send_sign_in_code(owner):
    """Emails this owner a new sign-in code, and returns the code's record (SIGN-16 to
    SIGN-20).

    The page finds the owner first, by the email typed (owner_by_email(), SIGN-15). When
    the account may not get a code yet, it raises CodeNotYet, with the limit that holds
    and until when (SIGN-20).

    The email goes out during the request, inside the transaction. When it
    cannot be sent, the transaction is undone: the new code is gone, the one
    before still works, and nothing counts towards a limit (SIGN-25). Then it
    raises CodeNotSent.
    """
    if not (owner.is_active and signs_in_by_email(membership_of(owner))):
        raise ValueError("A sign-in code is only for a turned-on login that signs in by email.")
    with transaction.atomic():
        # The account's row is locked, so two asks at the same moment meet
        # the limits one after the other.
        User.objects.select_for_update().get(pk=owner.pk)
        wait = code_wait(owner)
        if wait is not None:
            raise CodeNotYet(wait)
        code = _new_code()
        now = timezone.now()
        # A new code ends the one before (SIGN-19).
        SignInCode.objects.filter(
            user=owner, kind=CodeKind.EMAIL, used_at=None, ends_at__gt=now
        ).update(ends_at=now)
        record = SignInCode.objects.create(
            user=owner, code_hash=code_hash(code), created_at=now, ends_at=now + CODE_TIME
        )
        _email_code(owner, code)
    return record


@sensitive_variables()
def remake_sign_in_code(email):
    """A new value for the code an owner's browser holds, to give by phone (SIGN-28).

    For a bad day for email: the owner typed their email on the sign-in page,
    but the code never came. Their newest open code gets a new value, fresh
    tries and 10 more minutes. It stays the code that browser holds, so it
    still works only there (SIGN-16), and no limit is spent. Returns the code
    and its record, or None when the owner has no open code.
    """
    owner = owner_by_email(email)
    if owner is None:
        return None
    with transaction.atomic():
        now = timezone.now()
        record = (
            SignInCode.objects.select_for_update()
            .filter(
                user=owner,
                kind=CodeKind.EMAIL,
                used_at=None,
                ends_at__gt=now,
                wrong_tries__lt=WRONG_CODES,
            )
            .order_by("-created_at")
            .first()
        )
        if record is None:
            return None
        code = _new_code()
        record.code_hash = code_hash(code)
        record.wrong_tries = 0
        record.ends_at = now + CODE_TIME
        record.save(update_fields=["code_hash", "wrong_tries", "ends_at"])
    return code, record


def _new_code():
    """Six digits from the operating system's secure random source."""
    return f"{secrets.randbelow(1_000_000):06d}"


@sensitive_variables()
def _email_code(owner, code):
    """The code in the subject line, so a phone's banner shows it (SIGN-17); the
    owner's own workshop, and a warning never to share it (SIGN-18)."""
    context = {
        "code": code,
        "workshop": membership_of(owner).workshop.name,
        "minutes": int(CODE_TIME.total_seconds() // 60),
    }
    subject = render_to_string("accounts/email/sign_in_code_subject.txt", context).strip()
    body = render_to_string("accounts/email/sign_in_code.txt", context)
    try:
        sent = send_mail(subject, body, None, [owner.email])
    except Exception as error:  # Any failure of any mail service: SMTP, a web API, no mailer.
        # Only the kind of failure: an error's text can hold the owner's email.
        logger.error("A sign-in code email did not go out: %s", type(error).__name__)
        raise CodeNotSent from error
    if not sent:
        raise CodeNotSent


@sensitive_variables()
@transaction.atomic
def check_sign_in_code(sign_in_code_id, code):
    """The code's record, when the code is right for the code this browser holds;
    otherwise None. Its account is the owner it lets in.

    A used, ended or unknown code is always wrong (SIGN-16). A wrong code
    counts one wrong try, and the fifth ends the code (SIGN-22). The right
    code is used up, and ends every other code of the account (SIGN-27).
    """
    record = (
        SignInCode.objects.select_for_update()
        .filter(pk=sign_in_code_id, kind=CodeKind.EMAIL)
        .first()
    )
    if not tries_left(record):
        return None
    now = timezone.now()
    if not constant_time_compare(record.code_hash, code_hash(code)):
        record.wrong_tries += 1
        if record.wrong_tries >= WRONG_CODES:
            record.ends_at = now
        record.save(update_fields=["wrong_tries", "ends_at"])
        return None
    record.used_at = now
    record.save(update_fields=["used_at"])
    SignInCode.objects.filter(user_id=record.user_id, used_at=None, ends_at__gt=now).update(
        ends_at=now
    )
    return record


def new_device_code():
    """8 letters from the 20, from the operating system's secure random source (SIGN-51)."""
    return "".join(secrets.choice(DEVICE_CODE_LETTERS) for _ in range(DEVICE_CODE_LENGTH))


@sensitive_variables()
@transaction.atomic
def link_device(workshop, role, name, key, *, by):
    """New code: a new login of this role with this name, and its device code, saved under
    this key (SIGN-50, SIGN-53, SIGN-54, SIGN-70).

    Every code has its own login: one code, one login, one device. A name typed again
    makes a new login with the same name, and never finds an older one, so nothing is
    matched and each change leads back to one code (SIGN-70). The name is kept as typed,
    with its spaces tidied and what nobody can see dropped, and one that may not be used
    is refused in plain words (SIGN-69).

    Answers the code and its record: the plain code, to be shown once, and never kept
    (SIGN-24). The code is None when the key is saved already: the same New code sent
    again, by a double tap or a refresh. Its code was shown in the first answer only, so
    a repeat makes no second login, never ends the code and never shows one. A key saved
    for a login of another workshop is not found.

    `by` is the owner who made it, or None for the developer's command (SIGN-64).
    """
    if not role_takes_device_code(role):
        raise ValueError("A device code is only for a role that signs in with one.")
    # One New code at a time in a workshop: its row is locked first, so the same send
    # twice at one moment makes one login, and two codes for one name end one another in
    # turn, never both. The lock leaves the row's links free, so no other save waits.
    Workshop.objects.select_for_update(no_key=True).get(pk=workshop.pk)
    # Asked first, before the name's rules, as for every form that makes a record: a
    # repeat is a repeat even when its name would be refused by now.
    saved = SignInCode.objects.filter(pk=key).first()
    if saved is not None:
        logins = Membership.objects.for_workshop(workshop).filter(user_id=saved.user_id)
        if saved.kind != CodeKind.DEVICE or not logins.exists():
            raise Http404
        return None, saved
    name = kept_as_typed(name)
    problem = shown_name_problem(workshop, name)
    if problem:
        raise ValidationError(problem)
    # Nobody types or reads this username, so its second part is the code's key: it is
    # free, and it ties the login to its one code (SIGN-7).
    login = User(username=member_username(workshop, key.hex), first_name=name)
    login.set_unusable_password()
    for record in (login, Membership(workshop=workshop, user=login, role=role)):
        record.full_clean()
        record.save()
    code = new_device_code()
    now = timezone.now()
    # Under the lock, and after the check above, this key is free. save_once() keeps its
    # other guard: only a UUID7 becomes a key.
    record, _made = save_once(
        SignInCode(
            id=key,
            user=login,
            kind=CodeKind.DEVICE,
            made_by=by,
            code_hash=code_hash(code),
            created_at=now,
            ends_at=now + CODE_TIME,
        ),
        parent="user",
    )
    _end_unused_codes_for(workshop, name, now, but=record)
    return code, record


def _end_unused_codes_for(workshop, name, now, *, but):
    """A new code for the same name ends the one before that was not used, on any role's
    card, so a code sent to the wrong person, or made on the wrong card, ends when it is
    made again (SIGN-53).

    The same name as a person reads it (name_key()), by each login's shown name, so a
    login with no name of its own, like Floor, counts too. The few codes still open are
    compared here, not in PostgreSQL, so "the same name" has one meaning. An ended code
    ends when it was made: in the past for every clock, so a device that types it at the
    same moment is never let in.
    """
    logins = Membership.objects.for_workshop(workshop).values("user_id")
    unused = (
        SignInCode.objects.filter(
            user_id__in=logins, kind=CodeKind.DEVICE, used_at=None, ends_at__gt=now
        )
        .exclude(pk=but.pk)
        .select_related("user")
    )
    key = name_key(name)
    same = [code.pk for code in unused if name_key(code.user.shown_name()) == key]
    if same:
        # Still unused, asked again here: a device may have typed one since it was read.
        SignInCode.objects.filter(pk__in=same, used_at=None).update(ends_at=F("created_at"))


@sensitive_variables()
@transaction.atomic
def check_device_code(code):
    """The code's record, when this device code lets a device in now; otherwise None.

    It is found by its hash, under a lock on its row, so two devices that type one
    code at the same moment meet there, and the second finds it used (SIGN-58). It
    works once, for 10 minutes (SIGN-53), and never for a login that is turned off or
    that signs in by email (SIGN-55). The right code is used up.
    """
    now = timezone.now()
    record = (
        SignInCode.objects.select_for_update()
        .filter(kind=CodeKind.DEVICE, code_hash=code_hash(code), used_at=None, ends_at__gt=now)
        .first()
    )
    # Its links are read after the lock (CONTRIBUTING).
    if record is None or not takes_device_code(membership_of(record.user)):
        return None
    record.used_at = now
    record.save(update_fields=["used_at"])
    return record


def count_wrong_device_code():
    """Counts one wrong device code for the whole server (SIGN-57).

    Only when it came, never what was typed. Rows older than the count's 15 minutes
    are deleted as new ones come, so the table stays small. When the count reaches the
    limit, the server takes no device code for a while, and the developer is told by a
    line in the log, with no code in it.
    """
    now = timezone.now()
    with transaction.atomic():
        WrongDeviceCode.objects.filter(typed_at__lte=now - WRONG_CODE_TIME).delete()
        WrongDeviceCode.objects.create(typed_at=now)
        count = WrongDeviceCode.objects.count()
    if count >= WRONG_CODES_ON_THE_SERVER:
        logger.error(
            "Device codes are paused: %d wrong device codes in the last %d minutes.",
            count,
            int(WRONG_CODE_TIME.total_seconds() // 60),
        )


@transaction.atomic
def remove_device(workshop, code_key):
    """Signs out the device that signed in with this code: its session is deleted, so
    it goes to the sign-in page at its next request, and only a new code brings it back
    (SIGN-63).

    Answers the login's name and the device's words, like ("Floor", "Android phone,
    Chrome"); nothing, (), when that device is already signed out; None when the code
    is not one of this workshop's logins'.
    """
    found = devices_signed_in_with(workshop, code_key)
    if found is None:
        return None
    name, devices = found
    deleted, _ = Device.objects.filter(pk__in=[device.row.pk for device in devices]).delete()
    if not deleted:
        return ()
    return name, devices[0].name
