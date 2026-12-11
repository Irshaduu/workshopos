"""Reads for workshops: rules that read data, never change it (ADR-0005)."""

from apps.workshops.models import Letterhead, WorkshopStatus


def may_work(workshop):
    """May this workshop's members work now? The one place that decides it (ADR-0023).

    Every request asks it once memberships give each request its workshop.
    A suspended workshop is blocked, except for signing out. The
    subscription rule (docs/MODULES.md) plugs in here.
    """
    return workshop.status == WorkshopStatus.ACTIVE


def letterhead_at(workshop, branch, moment=None):
    """The branch's letterhead in force at this moment: the newest version saved at or before
    it, or the newest of all when no moment is named (PRINT-19). None when the branch had none
    yet. Without the logo's bytes, which only its picture and the PDF read (logo_of())."""
    versions = Letterhead.objects.for_workshop(workshop).for_branch(branch).defer("logo")
    if moment is not None:
        versions = versions.filter(saved_at__lte=moment)
    # Never by the key alone: a form opened earlier and saved later has the older key.
    return versions.order_by("-saved_at", "-id").first()


def logo_of(workshop, branch, key):
    """The bytes and kind of one version's logo, for its picture and the PDF; None when that
    version, of this workshop and branch, has no logo (PROFILE-17)."""
    found = (
        Letterhead.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(pk=key, logo__isnull=False)
        .values_list("logo", "logo_kind")
        .first()
    )
    return (bytes(found[0]), found[1]) if found else None


def saved_letterhead(workshop, branch, key):
    """The version saved under this key; None when none is. A save asks this first, so a
    double tap shows the save made the first time (PROFILE-15)."""
    return (
        Letterhead.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(pk=key)
        .defer("logo")
        .first()
    )
