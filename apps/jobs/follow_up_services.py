"""Closing a car's follow-up, in its three ways (ADR-0005, docs/rules/follow-up.md, FOLLOW-3): Do
not show again and Add the inspection, on a job card's note, and Not coming back, on the list."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from apps.jobs.follow_up_selectors import (
    VISIT_ENDS,
    inspection_card_of,
    inspection_words,
    is_follow_up_open,
    is_follow_up_shown,
    last_visit,
    not_ended_card_of,
    visit_ended_on,
)
from apps.jobs.models import FollowUpClosed, JobCard, JobLine
from apps.jobs.services import (
    FOLLOW_UP_FIELDS,
    lock_job_card,
    not_open_words,
    take_off_later,
)


def _close_follow_up(visit, by, how):
    """Closes a visit's follow-up, keeping how, who and when (FOLLOW-3). The caller locked the
    visit and checked it may be closed so."""
    visit.follow_up_closed = how
    visit.follow_up_closed_at = timezone.now()
    visit.follow_up_closed_by = by
    visit.save(update_fields=FOLLOW_UP_FIELDS)


def _note_changed_words():
    """A send about a follow-up that is no longer the one its page showed (FOLLOW-3)."""
    return _("This car's follow-up changed since the page opened, so nothing changed.")


def _closed_words(visit):
    """How a follow-up was closed already, who closed it and when (FOLLOW-3), for a send that
    finds it closed another way."""
    return _("This follow-up was closed already by %(who)s, %(when)s: %(how)s.") % {
        "who": visit.follow_up_closed_by.shown_name(),
        "when": date_format(timezone.localtime(visit.follow_up_closed_at), "DATETIME_FORMAT"),
        "how": visit.get_follow_up_closed_display(),
    }


def _left_a_job_not_done(workshop, visit):
    """Whether a visit left a job not done, so it has a follow-up at all (FOLLOW-1)."""
    return JobLine.objects.for_workshop(workshop).filter(job_card=visit, done=False).exists()


def _visit_of_the_note(workshop, card, visit_key):
    """The visit whose follow-up the note on this card showed, locked (FOLLOW-4). The card has not
    ended, the visit is still its car's last visit, and it left a job not done (FOLLOW-1,
    FOLLOW-2). Anything else is refused in plain words, so nobody closes a follow-up they did not
    see. The caller locked the card first, so the card's car cannot change in between."""
    if card.has_ended:
        raise ValidationError(not_open_words(card))
    visit = (
        # not for_branch: the car's last visit may have been in another branch (FOLLOW-4).
        JobCard.objects.for_workshop(workshop).select_for_update().filter(pk=visit_key).first()
    )
    newest = last_visit(workshop, card.car_id)
    if (
        visit is None
        or newest is None
        or newest.pk != visit.pk
        or not _left_a_job_not_done(workshop, visit)
    ):
        raise ValidationError(_note_changed_words())
    return visit


def close_follow_up(workshop, branch, key, by, *, visit):
    """Do not show again, on the follow-up note of the job card with this key: hides its car's
    follow-up for good, keeping who and when (FOLLOW-3, FOLLOW-7). `visit` is the key of the visit
    the note showed.

    It answers with that visit, and whether it changed: a follow-up already closed so changes
    nothing. A note that changed since the page opened, or a follow-up closed another way, is
    refused in plain words."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        shown = _visit_of_the_note(workshop, card, visit)
        if not is_follow_up_shown(workshop, shown):
            if shown.follow_up_closed == FollowUpClosed.CLOSED:
                return shown, False
            raise ValidationError(_closed_words(shown))
        _close_follow_up(shown, by, FollowUpClosed.CLOSED)
    return shown, True


def add_inspection(workshop, branch, key, by, *, visit):
    """Add the inspection to this card, on the follow-up note of the job card with this key
    (FOLLOW-6): the job Inspection on 12 Nov 2026, with the day the visit ended, ticked done so it
    prints on the bill, and keeping the visit it came from. Then the visit's follow-up is closed,
    keeping who and when (FOLLOW-3), and it is the card's last change (BOARD-3). No amount is ever
    added: its box stays empty until Office types what the owners say, 0 when it is not charged
    (JOB-73). A job already on the card with the same words becomes the inspection, ticked done, so
    it is not for later any more (JOB-75).

    It answers with the visit, and whether it changed: an inspection already on this card changes
    nothing. A note that changed since the page opened, a visit that did not end No charge, or a
    follow-up closed another way is refused in plain words."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        shown = _visit_of_the_note(workshop, card, visit)
        if not is_follow_up_shown(workshop, shown):
            holder = inspection_card_of(workshop, shown)
            if holder is not None and holder.pk == card.pk:
                return shown, False
            raise ValidationError(_closed_words(shown))
        if not shown.is_no_charge:
            raise ValidationError(
                _("%(number)s did not end as No charge, so it has no inspection to add.")
                % {"number": shown.number}
            )
        words = inspection_words(visit_ended_on(workshop, shown))
        line = (
            JobLine.objects.for_workshop(workshop).filter(job_card=card, text__iexact=words).first()
        )
        if line is not None and line.inspection_of_id not in (None, shown.pk):
            raise ValidationError(
                _("%(job)s is on this card already, as another visit's inspection.")
                % {"job": line.text}
            )
        if line is None:
            line = JobLine(workshop_id=card.workshop_id, job_card=card, text=words)
        line.done = True
        take_off_later(line)
        line.inspection_of = shown
        line.save()
        card.changed_at = timezone.now()
        card.save(update_fields=["changed_at"])
        _close_follow_up(shown, by, FollowUpClosed.INSPECTION_ADDED)
    return shown, True


def not_coming_back(workshop, branch, key, by):
    """Not coming back, on the Follow-up list: takes the car of the visit with this key off the
    list for good, keeping who and when. The car's next card still shows the note, because a
    customer who said so may come back after all (FOLLOW-3, FOLLOW-10).

    It answers with the visit, and whether it changed: one already off the list so changes
    nothing. A car that came back, a newer visit, or a follow-up closed another way is refused in
    plain words."""
    with transaction.atomic():
        visit = lock_job_card(workshop, branch, key)
        if visit.follow_up_closed == FollowUpClosed.NOT_COMING_BACK:
            return visit, False
        if visit.status not in VISIT_ENDS:
            raise ValidationError(_note_changed_words())
        if (back := not_ended_card_of(workshop, visit.car_id)) is not None:
            raise ValidationError(
                _("%(plate)s came back on %(number)s, so its follow-up shows on that card.")
                % {"plate": back.plate, "number": back.number}
            )
        newest = last_visit(workshop, visit.car_id)
        if newest is None or newest.pk != visit.pk or not _left_a_job_not_done(workshop, visit):
            raise ValidationError(_note_changed_words())
        if not is_follow_up_open(workshop, visit):
            raise ValidationError(_closed_words(visit))
        _close_follow_up(visit, by, FollowUpClosed.NOT_COMING_BACK)
    return visit, True
