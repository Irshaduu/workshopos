"""Reads for audit: what a person may do with a money date, and with money already recorded
(docs/rules/change-history.md)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import ngettext, ngettext_lazy

from apps.audit.models import DATE, MONEY, NUMBER, QUANTITY, AuditSettings, Change, RowFigure
from apps.core.days import wrong_day

#: How far back Office may delete money, in the words a refusal takes (CHANGE-21). What is taken
#: back in another way, like a cancelled bill, hands over its own, with the same `days` in them.
DELETES_SO_FAR_BACK = ngettext_lazy(
    "Office can type or delete money only up to %(days)d day back.",
    "Office can type or delete money only up to %(days)d days back.",
    "days",
)


def limits(workshop):
    """The workshop's own limits, or v1's when it never chose its own (CHANGE-18). Reading
    never writes: the answer for a workshop with no row is a row that is never saved."""
    return AuditSettings.objects.for_workshop(workshop).first() or AuditSettings(workshop=workshop)


def earliest_money_date(workshop, user, today=None):
    """The earliest day this person may date money: the back-date limit before today, India
    time, so for Office on the 22nd with 3 days, the 19th; None for someone who may date it
    any day (CHANGE-13, CHANGE-15, CHANGE-16). A date box shows it, but only
    money_date_problem() decides."""
    if user.has_perm("audit.date_money_any_day"):
        return None
    return _back_date(workshop, today)[1]


def money_date_problem(workshop, user, day, today=None):
    """Why this person may not date money on this day, in plain words; None when they may
    (CHANGE-13 to CHANGE-16).

    A day in the future, or in a year nobody meant, is refused for everyone, as every typed
    day is (apps/core/days.py). A day further back than the limit is refused to anyone
    without date_money_any_day, and the refusal names the earliest day and who can do it.
    """
    today = today or timezone.localdate()
    if problem := wrong_day(day, today):
        return problem
    if user.has_perm("audit.date_money_any_day"):
        return None
    days, earliest = _back_date(workshop, today)
    if day >= earliest:
        return None
    return ngettext(
        "Office can date money only up to %(days)d day back: %(earliest)s at the earliest. "
        "Ask an owner to record an older one.",
        "Office can date money only up to %(days)d days back: %(earliest)s at the earliest. "
        "Ask an owner to record an older one.",
        days,
    ) % {"days": days, "earliest": date_format(earliest)}


def _back_date(workshop, today, own_limits=None):
    """The workshop's back-date limit in days, and the earliest day it allows."""
    today = today or timezone.localdate()
    days = (own_limits or limits(workshop)).back_date_days
    return days, today - timedelta(days=days)


def money_change_refusal(workshop, user, recorded_at, *, happened, now=None, own_limits=None):
    """Why this person may not change money recorded at that moment, in plain words; None
    when they may (CHANGE-9 to CHANGE-12).

    The window counts from the moment the money was typed in, never from its money date
    (CHANGE-10). An owner, who may change money any time, is never refused (CHANGE-11). The
    refusal says how long ago, the rule, and who can do it, and `happened` is the record's
    own first words, like "Settled %(ago)s.", so a bill and a payment to a shop each say
    theirs (CHANGE-12). A list of such records reads the workshop's limits() once, and hands them
    over with each, so a longer list never means more queries.
    """
    if user.has_perm("audit.money_change_any_time"):
        return None
    hours = (own_limits or limits(workshop)).edit_window_hours
    age = (now or timezone.now()) - recorded_at
    if age <= timedelta(hours=hours):
        return None
    rule = ngettext(
        "Office can change money only within %(hours)d hour.",
        "Office can change money only within %(hours)d hours.",
        hours,
    ) % {"hours": hours}
    return " ".join((happened % {"ago": how_long_ago(age)}, rule, _("Ask an owner.")))


def money_day_refusal(
    workshop, user, day, *, rule=DELETES_SO_FAR_BACK, today=None, own_limits=None
):
    """Why this person may not take back money of this day, in plain words; None when they may
    (CHANGE-21). Money that is wrong is deleted and typed again, so who may not date money on its
    day (money_date_problem()) would leave the repair half done. A delete asks this beside
    money_change_refusal(), and so does a bill's cancel, which says so in its own `rule`; a change
    that keeps the day never does. A list hands over the workshop's limits() once, as there.
    """
    if user.has_perm("audit.date_money_any_day"):
        return None
    days, earliest = _back_date(workshop, today, own_limits)
    if day >= earliest:
        return None
    dated = _("Dated %(day)s.") % {"day": date_format(day)}
    return " ".join((dated, rule % {"days": days}, _("Ask an owner.")))


def kept_change(workshop, branch, key):
    """The change kept under this key; None when none is. A change box asks this first,
    because a double tap sends its key again (SETTLE-52)."""
    return Change.objects.for_workshop(workshop).for_branch(branch).filter(pk=key).first()


def figures_after(change):
    """What each figure of a kept change became, by its name, as it was saved: an amount, a day, a
    quantity, a setting's number, or None for no figure (CHANGE-4). A send under a used key is
    compared with it, because the record itself may have been changed again since."""
    return _figures(change, "after")


def figures_before(change):
    """What each figure of a kept change was, by its name: of a delete, all that went (CHANGE-8)."""
    return _figures(change, "before")


def _figures(change, side):
    read = {MONEY: Decimal, DATE: date.fromisoformat, QUANTITY: Decimal, NUMBER: int}
    return {
        _name_of(figure): None if figure[side] is None else read[figure["kind"]](figure[side])
        for figure in change.figures
    }


def _name_of(figure):
    """A kept figure's name as keep_change() got it: a word, or a RowFigure for one of a row."""
    if "row" not in figure:
        return figure["figure"]
    return RowFigure(
        figure["figure"], figure["kind"], of=figure["of"], row=uuid.UUID(figure["row"])
    )


def kept_delete(workshop, branch, what, record_key):
    """The change that kept this record's delete, with who deleted it; None when no delete of it
    is kept. A card that was open meanwhile asks this, so its page can say who deleted the record,
    and when (CHANGE-8, SHOP-82). `what` is its kind, because a payment to a shop and the discount
    typed with it have one key (SHOP-54)."""
    return (
        Change.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(what=what, record_key=record_key, deleted=True)
        .select_related("by")
        .first()
    )


def how_long_ago(age):
    """How long ago, in words: in hours for two days, then in days, like "30 hours ago" or
    "5 days ago" (CHANGE-12, v1's _how_long_ago)."""
    hours = int(age.total_seconds() // 3600)
    if hours < 48:
        return ngettext("%(count)d hour ago", "%(count)d hours ago", hours) % {"count": hours}
    days = hours // 24
    return ngettext("%(count)d day ago", "%(count)d days ago", days) % {"count": days}
