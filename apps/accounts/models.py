"""Who signs in, and their place in a workshop (ADR-0007)."""

from django.contrib.auth.models import AbstractUser
from django.contrib.sessions.base_session import AbstractBaseSession
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel
from apps.workshops.models import WorkshopModel


class User(BaseModel, AbstractUser):
    """A person who signs in.

    Made before any other app's first migration, so it can grow later without
    rebuilding the database. What a person may do in a workshop comes from
    their membership (ADR-0007).
    """

    # The lockout for a password (SIGN-29 to SIGN-34): the wrong passwords in
    # a row, and when the last one came. Only platform staff have a password
    # (ADR-0027). Kept on the account, never per internet address, so one
    # person's wrong tries never lock anyone else (SIGN-31). PostgreSQL gives
    # a row added outside Django its 0 too.
    wrong_passwords = models.PositiveSmallIntegerField(
        _("wrong passwords in a row"), default=0, db_default=0
    )
    last_wrong_password_at = models.DateTimeField(
        _("last wrong password at"), null=True, blank=True
    )

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        # Capitals never make a second account: AB.Floor is ab.floor, and an
        # email in any capitals is the same email (SIGN-9). Office and Floor
        # have no email, so an empty one is left out.
        constraints = [
            models.UniqueConstraint(
                Lower("username"),
                name="accounts_user_username_once",
                violation_error_message=_("Another account already has this username."),
            ),
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="accounts_user_email_once",
                violation_error_message=_("Another account already has this email."),
            ),
        ]

    @property
    def is_platform_staff(self):
        """Runs the system: staff and superusers. Never a workshop member (ADR-0007)."""
        return self.is_staff or self.is_superuser

    def shown_name(self):
        """This login's name on every screen: its full name, or else the part of its
        username after the short code, with a capital, like Floor for ab.floor
        (SIGN-7). The one home of that rule, so a login has one name everywhere."""
        full = self.get_full_name()
        if full:
            return full
        login_name = self.username.partition(".")[2]
        return (login_name or self.username).capitalize()


class Role(models.TextChoices):
    OWNER = "owner", _("Owner")
    OFFICE = "office", _("Office")
    FLOOR = "floor", _("Floor")


class Membership(WorkshopModel):
    """An account's place in a workshop, with its role (ADR-0007).

    One per account for now: an account belongs to one workshop. A shared
    login, like one Floor login on the workshop tablet, is still one account.
    Several workshops per account come with a workshop picker (SaaS).
    """

    user = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name=_("user")
    )
    role = models.CharField(_("role"), max_length=20, choices=Role)

    class Meta(WorkshopModel.Meta):
        verbose_name = _("membership")
        verbose_name_plural = _("memberships")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["user"],
                name="accounts_membership_one_per_account",
                violation_error_message=_("This account already belongs to a workshop."),
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values),
                name="accounts_membership_role_known",
            ),
        ]

    def __str__(self):
        return f"{self.user} ({self.get_role_display()})"

    def clean(self):
        super().clean()
        if self.user_id and self.user.is_platform_staff:
            raise ValidationError(
                {"user": _("Staff and superusers run the system; they are never members.")}
            )


class CodeKind(models.TextChoices):
    """The two kinds of code a person types to sign in (ADR-0025, ADR-0027)."""

    # 6 digits, emailed to an owner.
    EMAIL = "email", _("Sign-in code")
    # 8 letters, made by an owner for one login and typed on the new device.
    DEVICE = "device", _("Device code")


class SignInCode(BaseModel):
    """A code a person types to sign in: an owner's emailed code, or a device code.

    An owner's code has 6 digits and is emailed to them (ADR-0025). A device code
    has 8 letters: an owner makes it for one login, and the new device types it
    (ADR-0027). Only a hash of either is kept, made with the server's secret key
    (SIGN-24). A code belongs to an account, not to a workshop. Rows stay after
    use: the limits are counted from them (SIGN-20), and a device's row points to
    the code it signed in with. A scheduled clean-up deletes old ones (the
    background jobs ADR, Phase 6), never one that a device points to, and never a
    device code that was used: its login's changes lead back to it (ADR-0041).
    """

    # For a device code: the login it lets in.
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="+", verbose_name=_("account")
    )
    kind = models.CharField(
        _("kind"), max_length=10, choices=CodeKind, default=CodeKind.EMAIL, db_default="email"
    )
    # Who made a device code. Empty for an emailed code, and for a device code
    # made on the server by the developer's command (SIGN-64). A login that made
    # codes is turned off, never deleted (docs/MODULES.md).
    made_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("made by"),
    )
    code_hash = models.CharField(_("code hash"), max_length=64)
    created_at = models.DateTimeField(_("made at"))
    # Ten minutes after it was made, or earlier: a new code, the right code
    # or the fifth wrong try ends it at once.
    ends_at = models.DateTimeField(_("ends at"))
    wrong_tries = models.PositiveSmallIntegerField(_("wrong tries"), default=0, db_default=0)
    used_at = models.DateTimeField(_("used at"), null=True, blank=True)

    class Meta:
        verbose_name = _("sign-in code")
        verbose_name_plural = _("sign-in codes")
        indexes = [
            # The limits count an account's codes of the last hour (SIGN-20).
            models.Index(fields=["user", "-created_at"], name="accounts_code_user_recent"),
            # A device code is found by its hash: no browser holds its key.
            models.Index(
                fields=["code_hash"],
                condition=models.Q(kind="device"),
                name="accounts_code_device_hash",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=CodeKind.values), name="accounts_code_kind_known"
            ),
            models.CheckConstraint(
                condition=models.Q(kind="device") | models.Q(made_by__isnull=True),
                name="accounts_code_emailed_has_no_maker",
                violation_error_message=_("An emailed code is made by nobody."),
            ),
        ]


class DeviceSystem(models.TextChoices):
    """What kind of device, read from its browser's user agent (ADR-0027)."""

    ANDROID_PHONE = "android_phone", _("Android phone")
    ANDROID_TABLET = "android_tablet", _("Android tablet")
    IPHONE = "iphone", _("iPhone")
    IPAD = "ipad", _("iPad")
    # An iPad's Safari asks for desktop sites, and then says it is a Mac.
    IPAD_OR_MAC = "ipad_or_mac", _("iPad or Mac")
    MAC = "mac", _("Mac")
    WINDOWS = "windows", _("Windows")
    CHROMEBOOK = "chromebook", _("Chromebook")
    # A big Android tablet asks for desktop sites, and then says it is Linux.
    TABLET_OR_LINUX = "tablet_or_linux", _("Android tablet or Linux")
    OTHER = "other", _("Other device")


class Browser(models.TextChoices):
    """The browser a device signed in with, read from its user agent (ADR-0027)."""

    CHROME = "chrome", _("Chrome")
    EDGE = "edge", _("Edge")
    SAFARI = "safari", _("Safari")
    FIREFOX = "firefox", _("Firefox")
    SAMSUNG = "samsung", _("Samsung Internet")
    OPERA = "opera", _("Opera")
    OTHER = "other", _("Other browser")


class Device(AbstractBaseSession):
    """A browser's session: Django's own row, with its login and how it got in (ADR-0027).

    Django keeps one row for each browser's session (SIGN-36). This is that row,
    with columns added, Django's documented way to extend database sessions. A
    row with a login is a device on Logins and devices; a row with none is a
    browser on the sign-in steps. Every save fills the added columns from the
    session's own data (apps/accounts/sessions.py), so a signed-in browser is
    always on the owners' list, whatever way it signed in, and Remove deletes the
    row.

    Two rules from Django's store (django/contrib/sessions/backends/db.py):
    - It saves a session by its key, so the key stays Django's session key, not
      a UUID7 (ADR-0022), and the model sits on the short list in
      tests/test_primary_keys.py. The key is the cookie's secret, so no page, no
      address and no text of a device shows it, not even its name below. A device
      is named by the code it signed in with.
    - Django tries a refused first save again with a new key, for ever, as if the
      key were taken. Our store tries again only when the key really was taken,
      and raises any other refusal (sessions.py). Still, this table gets no unique
      or check rule beyond its key, because a refused save would refuse every
      sign-in; the store cleans each value before it is saved, and a test fails if
      a rule is added. A login is never deleted while it has sessions (CASCADE),
      and a code never while a device points to it (RESTRICT).
    """

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("login"),
    )
    sign_in_code = models.ForeignKey(
        SignInCode,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("signed in with"),
    )
    system = models.CharField(_("system"), max_length=20, choices=DeviceSystem, blank=True)
    browser = models.CharField(_("browser"), max_length=20, choices=Browser, blank=True)
    last_used_at = models.DateTimeField(_("last used at"), null=True, blank=True)

    class Meta:
        verbose_name = _("device")
        verbose_name_plural = _("devices")

    def __str__(self):
        """Its system and browser, like Android phone, Chrome (SIGN-62). Never its key:
        Django's own name for a session is the key, and an error report or the admin's
        delete page would then show a key that signs anyone in."""
        system = self.get_system_display() or DeviceSystem.OTHER.label
        browser = self.get_browser_display() or Browser.OTHER.label
        return gettext("%(system)s, %(browser)s") % {"system": system, "browser": browser}

    @classmethod
    def get_session_store_class(cls):
        # Imported here: the store imports this file.
        from apps.accounts.sessions import SessionStore

        return SessionStore


class WrongDeviceCode(BaseModel):
    """A wrong device code, typed anywhere: the server's count (SIGN-57).

    Only when it came, never what was typed. A wrong code names no login, so it
    belongs to no workshop. Rows older than the count's 15 minutes are deleted
    as new ones come, so the table stays small.
    """

    typed_at = models.DateTimeField(_("typed at"), db_index=True)

    class Meta:
        verbose_name = _("wrong device code")
        verbose_name_plural = _("wrong device codes")
