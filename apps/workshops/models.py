"""The workshop, its branches, and the base of every business model (ADR-0023), and each
branch's letterhead (ADR-0040)."""

import re

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Length, Lower
from django.db.models.lookups import LessThanOrEqual
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel, KeptForGood, KeptForGoodQuerySet
from apps.core.text import tidy_name, tidy_spaces
from apps.workshops.constraints import SameWorkshop


class WorkshopStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    SUSPENDED = "suspended", _("Suspended")


class Workshop(BaseModel):
    """The business that uses the system: the tenant (ADR-0003, ADR-0006).

    Its records live in the models that build on WorkshopModel.
    """

    name = models.CharField(_("name"), max_length=100)
    # Every username of the workshop starts with it, like ab.floor, so a
    # username stays unique on a shared server (SIGN-7, SIGN-8). Given when
    # the workshop is made; nothing changes it after.
    short_code = models.CharField(
        _("short code"),
        max_length=8,
        unique=True,
        error_messages={"unique": _("Another workshop already has this short code.")},
        help_text=_("2 to 8 small letters or digits. It never changes."),
    )
    status = models.CharField(
        _("status"), max_length=20, choices=WorkshopStatus, default=WorkshopStatus.ACTIVE
    )

    class Meta:
        verbose_name = _("workshop")
        verbose_name_plural = _("workshops")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=WorkshopStatus.values),
                name="workshops_workshop_status_known",
            ),
            models.CheckConstraint(
                condition=models.Q(short_code__regex=r"^[a-z0-9]{2,8}$"),
                name="workshops_workshop_short_code_form",
                violation_error_message=_("A short code is 2 to 8 small letters or digits."),
            ),
        ]

    def __str__(self):
        return self.name


class WorkshopQuerySet(models.QuerySet):
    def for_workshop(self, workshop):
        """Only this workshop's records. Every query of a workshop model starts here."""
        if not isinstance(workshop, Workshop):
            raise TypeError(f"for_workshop() needs a Workshop, not {workshop!r}.")
        return self.filter(workshop=workshop)


class WorkshopModel(BaseModel):
    """A record that belongs to one workshop. Every business model builds on it.

    The (workshop, id) pair is unique, so a link from another record can be
    checked to stay in the same workshop. Its index also serves every "this
    workshop's records" query, so the link needs no index of its own.

    A model with its own constraints keeps these: its Meta builds on
    WorkshopModel.Meta and starts its list with *WorkshopModel.Meta.constraints.
    """

    workshop = models.ForeignKey(
        Workshop,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,
        verbose_name=_("workshop"),
    )

    objects = WorkshopQuerySet.as_manager()

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["workshop", "id"], name="%(app_label)s_%(class)s_workshop_id"
            ),
        ]


class Branch(WorkshopModel):
    """One of a workshop's places (ADR-0006)."""

    name = models.CharField(_("name"), max_length=100)

    class Meta(WorkshopModel.Meta):
        verbose_name = _("branch")
        verbose_name_plural = _("branches")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.UniqueConstraint(
                Lower("name"),
                "workshop",
                name="workshops_branch_name_once",
                violation_error_message=_("This workshop already has a branch with this name."),
            ),
        ]

    def __str__(self):
        return self.name


class BranchQuerySet(WorkshopQuerySet):
    def for_branch(self, branch):
        """Only this branch's records. A query on a record with a branch comes here right
        after for_workshop() (ADR-0028)."""
        if not isinstance(branch, Branch):
            raise TypeError(f"for_branch() needs a Branch, not {branch!r}.")
        return self.filter(branch=branch)


class BranchModel(WorkshopModel):
    """A record that belongs to one branch of its workshop: a job card, a bill, stock, cash
    or staff (ADR-0006, ADR-0028).

    Each record knows its branch from the day it is made, so a workshop's second
    place never needs a change to real records. The branch stays inside the
    workshop, by PostgreSQL (SameWorkshop).

    A model with its own constraints keeps these, as on WorkshopModel: its Meta
    builds on BranchModel.Meta and starts its list with *BranchModel.Meta.constraints.
    """

    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", verbose_name=_("branch")
    )

    objects = BranchQuerySet.as_manager()

    class Meta(WorkshopModel.Meta):
        abstract = True
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("branch", name="%(app_label)s_%(class)s_branch_same_workshop"),
        ]


# ---------------------------------------------------------------------------------------
# The letterhead (docs/rules/workshop-profile.md, ADR-0040)
# ---------------------------------------------------------------------------------------

#: An address prints as up to 3 lines, and 50 characters fill a printed line beside the bill's
#: title block (PROFILE-3, PROFILE-4).
ADDRESS_LINES = 3
ADDRESS_LINE_LENGTH = 50
#: What PostgreSQL holds an address to: at most 3 lines of 1 to 50 characters, or nothing.
_LINE = rf"[^\n]{{1,{ADDRESS_LINE_LENGTH}}}"
ADDRESS_SHAPE = rf"^({_LINE}(\n{_LINE}){{0,{ADDRESS_LINES - 1}}})?$"
#: A phone as it prints: 7 to 15 digits, with spaces, dashes and brackets, and a + only at
#: the start (PROFILE-5). The form and PostgreSQL read the same shape.
PHONE_SHAPE = r"^\+?[ ()-]*([0-9][ ()-]*){7,15}$"
PHONE_MAX_LENGTH = 20
EMAIL_MAX_LENGTH = 60
CONTACT_NAME_MAX_LENGTH = 50
#: The most a kept logo may hold. A logo is shrunk to fit 800 by 400 pixels before it is kept
#: (PROFILE-10), which leaves it far smaller: this only guards the database.
LOGO_MAX_BYTES = 2 * 1024 * 1024

PHONE_FORM = _("A phone is 7 to 15 digits, like +91 90000 00001.")
CONTACT_PHONE_NEEDED = _("Type the contact's phone too, or leave the name empty.")


class LogoKind(models.TextChoices):
    """The kinds of logo kept: a PNG or a JPEG, never anything else (PROFILE-8)."""

    PNG = "png", "PNG"
    JPEG = "jpeg", "JPEG"


#: What each kind of logo is served as.
LOGO_CONTENT_TYPES = {LogoKind.PNG: "image/png", LogoKind.JPEG: "image/jpeg"}


def tidy_address(typed):
    """The address as it prints: each line's spaces tidied, and empty lines gone (PROFILE-4)."""
    lines = (tidy_spaces(line) for line in typed.splitlines())
    return "\n".join(line for line in lines if line)


def address_problem(address):
    """What is wrong with a tidied address, in words; or nothing (PROFILE-3)."""
    lines = address.splitlines()
    if len(lines) > ADDRESS_LINES:
        return _("An address has at most 3 lines, and this one has %(count)d.") % {
            "count": len(lines)
        }
    for line in lines:
        if len(line) > ADDRESS_LINE_LENGTH:
            return _(
                "A line of the address has at most 50 characters, and one has %(count)d. "
                "Break it into two lines."
            ) % {"count": len(line)}
    return ""


def phone_problem(phone):
    """What is wrong with a tidied phone, in words; or nothing (PROFILE-5)."""
    if phone and not re.fullmatch(PHONE_SHAPE, phone):
        return PHONE_FORM
    return ""


class LetterheadQuerySet(KeptForGoodQuerySet, BranchQuerySet):
    """A saved version is never changed or removed, not even many at once (PROFILE-13)."""


class Letterhead(KeptForGood, BranchModel):
    """What a branch prints at the top of its papers, as one save of the Workshop profile kept
    it (PROFILE-13, ADR-0040): the logo, the address, the phone, the email, and the contact a
    bill's foot names.

    Each save is a new row, never changed and never deleted, so a settled bill finds the
    version in force at the moment it was settled (PRINT-19). Any box may be empty: each part
    prints only when it is filled (PROFILE-3). It keeps when it was saved, not who saved it: a
    record of workshops cannot link to a login, which lives a floor above (ADR-0040).
    """

    saved_at = models.DateTimeField(_("saved at"), default=timezone.now, editable=False)
    # The logo as Pillow saved it again (PROFILE-10), kept in the database (PROFILE-11). Its
    # four boxes are all filled or all empty.
    logo = models.BinaryField(_("logo"), null=True, blank=True)
    logo_kind = models.CharField(_("logo kind"), max_length=4, choices=LogoKind, blank=True)
    logo_width = models.PositiveIntegerField(_("logo width"), null=True, blank=True)
    logo_height = models.PositiveIntegerField(_("logo height"), null=True, blank=True)
    #: The lines joined by a line break, as they print.
    address = models.CharField(
        _("address"),
        max_length=ADDRESS_LINES * (ADDRESS_LINE_LENGTH + 1) - 1,
        blank=True,
    )
    phone = models.CharField(_("phone"), max_length=PHONE_MAX_LENGTH, blank=True)
    email = models.EmailField(_("email"), max_length=EMAIL_MAX_LENGTH, blank=True)
    contact_name = models.CharField(
        _("contact's name"), max_length=CONTACT_NAME_MAX_LENGTH, blank=True
    )
    contact_phone = models.CharField(_("contact's phone"), max_length=PHONE_MAX_LENGTH, blank=True)

    objects = LetterheadQuerySet.as_manager()

    class Meta(BranchModel.Meta):
        verbose_name = _("letterhead")
        verbose_name_plural = _("letterheads")
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(
                    logo__isnull=True,
                    logo_kind="",
                    logo_width__isnull=True,
                    logo_height__isnull=True,
                )
                | models.Q(
                    logo__isnull=False,
                    logo_kind__in=LogoKind.values,
                    logo_width__gt=0,
                    logo_height__gt=0,
                ),
                name="workshops_letterhead_logo_whole",
            ),
            models.CheckConstraint(
                condition=models.Q(logo__isnull=True)
                | models.Q(LessThanOrEqual(Length("logo"), LOGO_MAX_BYTES)),
                name="workshops_letterhead_logo_size",
            ),
            models.CheckConstraint(
                condition=models.Q(address__regex=ADDRESS_SHAPE),
                name="workshops_letterhead_address_form",
            ),
            models.CheckConstraint(
                condition=models.Q(phone="") | models.Q(phone__regex=PHONE_SHAPE),
                name="workshops_letterhead_phone_form",
                violation_error_message=PHONE_FORM,
            ),
            models.CheckConstraint(
                condition=models.Q(contact_phone="") | models.Q(contact_phone__regex=PHONE_SHAPE),
                name="workshops_letterhead_contact_phone_form",
                violation_error_message=PHONE_FORM,
            ),
            # "Please contact" with no number helps nobody (PROFILE-7).
            models.CheckConstraint(
                condition=models.Q(contact_name="") | ~models.Q(contact_phone=""),
                name="workshops_letterhead_contact_has_phone",
                violation_error_message=CONTACT_PHONE_NEEDED,
            ),
        ]

    def __str__(self):
        return f"{self.branch_id} {self.saved_at:%Y-%m-%d %H:%M:%S}"

    def clean(self):
        # Here, so every save keeps one spelling, whoever calls it (PROFILE-4, PROFILE-5,
        # PROFILE-7). The form shows the same problems beside their boxes first.
        self.address = tidy_address(self.address)
        self.phone = tidy_spaces(self.phone)
        self.email = self.email.strip()
        self.contact_name = tidy_name(self.contact_name)
        self.contact_phone = tidy_spaces(self.contact_phone)
        problems = {
            "address": address_problem(self.address),
            "phone": phone_problem(self.phone),
            "contact_phone": phone_problem(self.contact_phone)
            or (CONTACT_PHONE_NEEDED if self.contact_name and not self.contact_phone else ""),
        }
        if any(problems.values()):
            raise ValidationError({box: problem for box, problem in problems.items() if problem})

    @property
    def has_logo(self):
        return bool(self.logo_kind)

    @property
    def address_lines(self):
        """The address, line by line, as it prints."""
        return self.address.splitlines()

    @property
    def has_lines(self):
        """Whether anything prints under the logo or the name (PRINT-17)."""
        return bool(self.address or self.phone or self.email)

    def looks_like(self, other):
        """Whether this version prints just as `other` does, so a save that changed nothing
        keeps no new version (PROFILE-14)."""
        return self.same_logo_as(other) and all(
            getattr(self, box) == getattr(other, box) for box in PRINTED_BOXES
        )

    def same_logo_as(self, other):
        """Whether both hold the same picture, or none."""
        return _bytes(self.logo) == _bytes(other.logo)


#: Every box a letterhead prints from, but the logo's bytes, which are compared on their own.
PRINTED_BOXES = (
    "logo_kind",
    "logo_width",
    "logo_height",
    "address",
    "phone",
    "email",
    "contact_name",
    "contact_phone",
)


def _bytes(data):
    """A logo's bytes as one kind of value: PostgreSQL's driver may give a memoryview."""
    return None if data is None else bytes(data)
