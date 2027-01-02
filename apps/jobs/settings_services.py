"""Changes of the page Settings (docs/rules/parts.md, PART-32, PART-37)."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.audit.models import ChangedRecord
from apps.audit.services import keep_change
from apps.core.text import tidy_spaces
from apps.jobs.models import JobsSettings


class MarkupMoved(Exception):
    """The markup is not what the page opened with, because someone else changed it meanwhile. So
    nothing is saved, and the page says what it is now: nobody writes over a number that they did
    not see (PART-37)."""

    def __init__(self, now):
        super().__init__(now)
        self.now = now


def save_spare_markup(workshop, branch, by, change_key, *, opened, markup, reason=""):
    """Saves the workshop's spare parts markup, a whole percent, or None for none (PART-32). It
    works from the next shop price typed: no saved price moves (PART-35).

    `opened` is what its box held as the page opened. A markup that is another one by now is refused
    with MarkupMoved, unless it is already what was typed: a double tap, or the same number from two
    owners, changes nothing and keeps nothing.

    Typing it the first time is no change (CHANGE-7). Every later one needs its reason, and is kept
    in the change history under `change_key`, in the branch that the page was open in, because a
    setting is the whole workshop's (CHANGE-18).
    """
    with transaction.atomic():
        # One save at a time. Of two first ones, PostgreSQL holds the second until the first is
        # saved, and refuses it: then it finds that row.
        saved, is_first = (
            JobsSettings.objects.for_workshop(workshop)
            .select_for_update()
            .get_or_create(workshop=workshop, defaults={"spare_markup": markup})
        )
        if is_first or saved.spare_markup == markup:
            return
        if saved.spare_markup != opened:
            raise MarkupMoved(saved.spare_markup)
        if not tidy_spaces(reason):
            raise ValidationError({"reason": [_("Type why it changes.")]})
        saved.spare_markup = markup
        saved.save(update_fields=["spare_markup"])
        keep_change(
            workshop,
            branch,
            by,
            key=change_key,
            what=ChangedRecord.SETTING,
            record_key=saved.pk,
            label=_("Spare parts markup"),
            before={"spare_markup": opened},
            after={"spare_markup": markup},
            reason=reason,
        )
