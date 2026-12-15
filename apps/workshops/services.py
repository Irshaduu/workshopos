"""Changes in workshops: rules that change data (ADR-0005)."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404

from apps.workshops.models import PRINTED_BOXES, Branch, Letterhead
from apps.workshops.selectors import saved_letterhead

#: The boxes a person types on the Workshop profile (PROFILE-3).
TYPED_BOXES = ("address", "phone", "email", "contact_name", "contact_phone")


class KeyUsed(Exception):
    """A send under a key used already that holds something else, like one from a page brought
    back by Back: it is no double tap and nothing of it is saved, so its page must say so, never
    that it was saved (docs/ARCHITECTURE.md, Saving once)."""


def save_letterhead(workshop, branch, key, *, changes, logo=None, remove_logo=False):
    """Keeps a new version of the branch's letterhead, with what this person changed since the
    page opened put over the newest version (PROFILE-13, PROFILE-14). `changes` holds the typed
    boxes that changed; `logo` is a KeptLogo from logo_from_file(), and `remove_logo` takes the
    logo away.

    It answers with the version saved, or None when the save changed nothing and kept none. A
    key already saved answers with that version, and saves nothing more; a send under it that
    holds something else raises KeyUsed (PROFILE-15).
    """
    with transaction.atomic():
        # One save of a branch's letterhead at a time, so each starts from the one before it,
        # even a branch's very first two. No other change locks a branch.
        Branch.objects.for_workshop(workshop).select_for_update().filter(pk=branch.pk).first()
        versions = (
            Letterhead.objects.for_workshop(workshop)
            .for_branch(branch)
            .order_by("-saved_at", "-id")
        )
        saved = saved_letterhead(workshop, branch, key)
        if saved is not None:
            older = Q(saved_at=saved.saved_at, id__lt=saved.id) | Q(saved_at__lt=saved.saved_at)
            before = versions.filter(older).first() or Letterhead()
            if not _is_saved_again(saved, before, changes, logo, remove_logo):
                raise KeyUsed
            return saved
        newest = versions.first() or Letterhead()
        version = _put_over(newest, changes, logo, remove_logo)
        if version.looks_like(newest):
            return None
        version.pk, version.workshop, version.branch = key, workshop, branch
        saved, _saved_now = save_once(version)
    return saved


def _is_saved_again(saved, before, changes, logo, remove_logo):
    """Whether a send under a used key is the save that kept this version, sent twice (PROFILE-15):
    it changes again all that this version changed in the one `before` it, to the same, and nothing
    more. A box typed back to what the page opened with is in no `changes`, so it is seen there."""
    changed = {box for box in TYPED_BOXES if getattr(saved, box) != getattr(before, box)}
    sends_the_logo = logo is not None or remove_logo
    if not changed <= changes.keys() or not (sends_the_logo or saved.same_logo_as(before)):
        return False
    try:
        return _put_over(saved, changes, logo, remove_logo).looks_like(saved)
    except ValidationError:
        # Put over the saved version it could not even print, like a name left with no phone.
        return False


def _put_over(version, changes, logo, remove_logo):
    """A new letterhead, not saved, that prints as this version does with the changes put over
    it, tidied, so a box changed only by its spaces counts as no change (PROFILE-14)."""
    found = Letterhead(logo=version.logo, **{box: getattr(version, box) for box in PRINTED_BOXES})
    for box in TYPED_BOXES:
        if box in changes:
            setattr(found, box, changes[box])
    if logo is not None:
        found.logo = logo.data
        found.logo_kind, found.logo_width, found.logo_height = logo.kind, logo.width, logo.height
    elif remove_logo:
        found.logo, found.logo_kind = None, ""
        found.logo_width = found.logo_height = None
    found.clean()
    return found


def save_once(record, *, parent=None):
    """Saves a new record once, however many times its form is sent (docs/ARCHITECTURE.md).

    The page made the record's key when it opened the form, and put it in the
    form's address (a UUID7 key exists before saving, ADR-0022). So a double tap,
    or a second try after a slow network, sends the same key, and PostgreSQL
    refuses a second copy.

    It answers with the record and whether this call saved it, like Django's
    get_or_create. A repeat gets the record saved first, with its first values, so
    a service with more to save, like a job card's lines, knows to skip that part.

    A key taken by a record of another workshop or branch answers "not found", like
    any record of another workshop: it never shows that record, and never calls it a
    success. A record under a parent, like a bill under its job card, names its link
    as `parent`: a key taken under another parent answers "not found" too, so a key
    sent again for another parent never adds to that record (v1's lesson).

    A record with no workshop, like an account's device code, must name its parent:
    with no workshop to compare, its parent is the only guard.
    """
    if not hasattr(record, "workshop_id") and parent is None:
        raise ValueError(f"A {type(record).__name__} has no workshop, so name its parent.")
    # An address can be typed by hand, and only a UUID7 may become a key (ADR-0022).
    if record.pk.version != 7:
        raise Http404
    try:
        # The key is left to PostgreSQL: its check holds even when two sends meet.
        record.full_clean(exclude={"id"})
        # Its own savepoint, so a refused save leaves a bigger transaction working.
        with transaction.atomic():
            record.save(force_insert=True)
    except ValidationError, IntegrityError:
        # Either this key is saved already, or a real rule refused.
        # not for_workshop: a key is unique across workshops, and _place() checks the workshop.
        saved = type(record).objects.filter(pk=record.pk).first()
        if saved is None:
            raise
        if _place(saved) != _place(record) or _parent(saved, parent) != _parent(record, parent):
            raise Http404 from None
        return saved, False
    return record, True


def _parent(record, link):
    """The key of a record's parent, through its link; None when no link is named."""
    return getattr(record, record._meta.get_field(link).attname) if link else None


def _place(record):
    """A record's workshop and branch. A workshop-wide record has no branch, and a record
    of an account, like a device code, has neither: its parent keeps it in its place."""
    return getattr(record, "workshop_id", None), getattr(record, "branch_id", None)
