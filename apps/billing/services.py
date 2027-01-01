"""Changes in billing: settling a bill, changing a settled bill's payments, and cancelling a
bill settled by mistake (docs/rules/settle-bill.md, ADR-0032, ADR-0043, ADR-0050)."""

from dataclasses import dataclass

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.audit.models import ChangedRecord
from apps.audit.selectors import kept_change, money_date_problem
from apps.audit.services import PastTheWindow, keep_change
from apps.billing.models import (
    NO_MONEY,
    Bill,
    BillCounter,
    BillLine,
    Payment,
    discount_of,
    number_from,
)
from apps.billing.selectors import (
    BOXES,
    bill_figures,
    bill_sheet,
    cancel_refusal,
    cancelled_since,
    change_refusal,
    holds,
    is_kept_as,
    saved_bill,
    typed_boxes,
)
from apps.core.money import PaymentMethod, paise_always
from apps.core.periods import financial_year_of
from apps.core.text import tidy_spaces
from apps.jobs.selectors import job_card, nothing_to_settle, what_stops_a_settle
from apps.jobs.services import back_to_completed, end_as_settled, lock_job_card
from apps.workshops.services import save_once

#: The words for a bill that comes to nothing (SETTLE-18, NOCHARGE-4).
NOTHING_TO_BILL = gettext_lazy(
    "This bill comes to 0.00, so there is nothing to settle. To charge the customer, tick each "
    "job that was done on the job card, with its amount. If the visit is free, end it with No "
    "charge."
)


class PreviewChanged(ValidationError):
    """What the bill shows changed after the person saw it, so it would be settled as nobody saw it
    (SETTLE-75). A refusal like the others, in plain words: it may be one word of a job, so it says
    to look at the bill, and its total as it is now."""

    def __init__(self, sheet):
        super().__init__(
            _(
                "This bill changed while you were settling, so nothing was saved. Its total is "
                "now %(total)s. Close this box to look at the bill, then check the payments and "
                "settle again."
            )
            % {"total": paise_always(sheet.total)}
        )


class NotOpen(Exception):
    """The job card was settled or cancelled before this send (SETTLE-25): it has ended. It
    carries the card, so the page can say who settled it and when."""

    def __init__(self, card):
        super().__init__(card.number)
        self.card = card


class BillCancelled(Exception):
    """The bill this send was made for was cancelled first, so nothing is saved: a cancelled
    bill is final (SETTLE-57, SETTLE-63). It carries the bill, so the page can say who
    cancelled it and when."""

    def __init__(self, bill):
        super().__init__(bill.number)
        self.bill = bill


def refuse_a_changed_preview(sheet, seen):
    """Refuses a settle of a bill that changed in anything since the person saw it (SETTLE-75).
    `sheet` is the card's bill as it is now, and `seen` the stamp of the bill the person saw."""
    if seen != sheet.stamp:
        raise PreviewChanged(sheet)


def _refuse_what_stops(workshop, card):
    """Refuses a settle while money on the job card is not typed yet, like a done job with no
    amount, naming each (SETTLE-55)."""
    if stops := what_stops_a_settle(workshop, card):
        names = ", ".join(f"{thing.name}: {thing.missing}" for thing in stops)
        words = _("This bill cannot be settled yet. On its job card, %(names)s.")
        raise ValidationError(words % {"names": names})


def check_settle(workshop, by, card, sheet, paid_on, payments, *, seen):
    """Refuses a settle that breaks a rule, saying each one in plain words (SETTLE-16 to
    SETTLE-21, SETTLE-55, SETTLE-75). When it keeps them all, it answers with the discount: the
    rest of the bill (SETTLE-19). `sheet` is the card's bill as it is now, `payments` are the boxes
    typed, by method, and `seen` is the stamp of the bill the person saw.

    The settle box asks this before it shows the check, and settle_bill() asks it again
    under the lock, so both answer the same, and the check shows the discount that is saved.
    """
    refuse_a_changed_preview(sheet, seen)
    if nothing_to_settle(sheet.total):
        raise ValidationError(NOTHING_TO_BILL)
    _refuse_what_stops(workshop, card)
    problems = {}
    if (problem := _payments_problem(sheet.total, payments)) is not None:
        problems[NON_FIELD_ERRORS] = [problem]
    if (problem := _date_problem(workshop, by, card, paid_on)) is not None:
        problems["paid_on"] = [problem]
    if problems:
        raise ValidationError(problems)
    return discount_of(sheet.total, payments)


def _payments_problem(total, payments):
    """What is wrong with the payments typed, in plain words; None when nothing is: each
    above zero, at least one, and never more than the total (SETTLE-16, SETTLE-17)."""
    paid = sum(payments.values(), NO_MONEY)
    if any(amount <= 0 for amount in payments.values()):
        return _("Type an amount above zero.")
    if not payments:
        return _("Type what the customer paid, in at least one box.")
    if paid > total:
        return _("The payments come to %(paid)s, more than the total of %(total)s.") % {
            "paid": paise_always(paid),
            "total": paise_always(total),
        }
    return None


def _date_problem(workshop, by, card, day):
    """What is wrong with the date paid typed, in plain words; None when nothing is: the
    money date rules, and never before the car came in (SETTLE-21)."""
    if (problem := money_date_problem(workshop, by, day)) is not None:
        return problem
    if day < card.admitted_date:
        return _("The date paid cannot be before the car came in, on %(day)s.") % {
            "day": date_format(card.admitted_date)
        }
    return None


def settle_bill(workshop, branch, card_key, bill_key, by, *, paid_on, payments, seen, cancels_seen):
    """Settles a job card's bill once, however many times the box is sent (SETTLE-14 to
    SETTLE-33). It answers with the bill, which keeps the sheet it was settled as: its lines,
    its total, the names, the plate and the mileage (SETTLE-34, SETTLE-74).

    The card's lock comes first and the question whether the key is saved after it, so a
    double tap waits, then finds the bill (SETTLE-25). A send under that key with other payments
    is no repeat: it is refused as a card settled first. Then the number's counter is locked,
    always after the card, so two settles never wait for each other in a circle. A refusal
    undoes all of it, so a settle that fails uses no number (SETTLE-29).

    `seen` is the stamp of the bill the person saw: one that changed in anything since is
    refused, so what is kept is what was seen (SETTLE-75). `cancels_seen` is how many cancelled
    bills of the card the box knew of: a box opened before a cancel settles nothing, whatever its
    key, and so does a key whose bill was cancelled since (SETTLE-63).
    """
    with transaction.atomic():
        card = lock_job_card(workshop, branch, card_key)
        saved = saved_bill(workshop, branch, bill_key)
        if saved is not None:
            # A key is the bill of one card only; any other card's send is not found.
            if saved.job_card_id != card.pk:
                raise Http404
            if saved.is_cancelled:
                raise BillCancelled(saved)
            if not holds(workshop, saved, paid_on, payments):
                raise NotOpen(card)
            return saved
        # Open or completed: a card still open is completed with its settle (COMPLETED-13).
        if card.has_ended:
            raise NotOpen(card)
        if (gone := cancelled_since(workshop, branch, card, cancels_seen)) is not None:
            raise BillCancelled(gone)
        # Read with its links after the card's lock, which joins nothing, and before the
        # number's lock, so that lock is held as briefly as it can be (CONTRIBUTING.md).
        sheet = bill_sheet(workshop, branch, job_card(workshop, branch, card_key))
        discount = check_settle(workshop, by, card, sheet, paid_on, payments, seen=seen)

        year = financial_year_of(paid_on)
        counter, _made = (
            BillCounter.objects.for_workshop(workshop)
            .for_branch(branch)
            .select_for_update()
            .get_or_create(workshop=workshop, branch=branch, financial_year=year)
        )
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
        # Always saved now: this card's own repeat was answered above, under its lock, and a
        # key another card's settle saved at the same moment is not found (parent).
        bill, _saved_now = save_once(
            Bill(
                id=bill_key,
                workshop=workshop,
                branch=branch,
                job_card=card,
                number=number_from(year, counter.last_number),
                date=paid_on,
                settled_by=by,
                total=sheet.total,
                discount=discount,
                customer_name=sheet.customer_name,
                brand=sheet.brand,
                car_model=sheet.car_model,
                plate=sheet.plate,
                mileage=sheet.mileage,
            ),
            parent="job_card",
        )
        for line in sheet.lines:
            line.bill = bill
        # with cancelled: new lines, each of the bill just made.
        BillLine.objects.for_workshop(workshop).bulk_create(sheet.lines)
        for method in PaymentMethod.values:
            if method in payments:
                Payment(workshop=workshop, bill=bill, method=method, amount=payments[method]).save()
        end_as_settled(card, by)
    return bill


class BillChanged(Exception):
    """The bill's payments or its date paid changed after this box opened, by someone else or by
    this box's own first send, or the send does not say what the box opened with. So the send is
    refused whole, never merged box by box (SETTLE-52)."""

    def __init__(self):
        self.words = _(
            "This bill changed after the box opened. Here it is as it is now: check it, then "
            "change it again."
        )
        super().__init__(self.words)


@dataclass(frozen=True)
class PaymentsChange:
    """What a Change payments send would do, worked out before anything is saved
    (SETTLE-39): the bill's figures (bill_figures()) as saved, and as they would be."""

    before: dict
    after: dict

    @property
    def moved(self):
        return self.after != self.before


def check_change(workshop, by, card, bill, *, paid_on, payments, opening, reason):
    """Refuses a change that breaks a rule, in plain words, or answers with what it would do
    (SETTLE-39, SETTLE-44, SETTLE-52, SETTLE-54, CHANGE-5, CHANGE-9 to CHANGE-12).

    `payments` are the boxes typed, by method; `opening` is what each box held when the box
    opened, or None when the send does not say. The bill's total never moves (SETTLE-74), so
    nobody asks which one was seen. The box asks this before it shows the check, and
    change_payments() asks it again under the locks, so both answer the same. A double tap is
    answered before this, by the change's own key.
    """
    if (refusal := change_refusal(workshop, by, bill)) is not None:
        raise PastTheWindow(refusal)
    before = bill_figures(workshop, bill)
    saved = {box: before[box] for box in BOXES}
    if opening != saved:
        raise BillChanged
    typed = typed_boxes(paid_on, payments)
    if typed == saved:
        return PaymentsChange(before, before)
    problems = {}
    if (problem := _payments_problem(bill.total, payments)) is not None:
        problems[NON_FIELD_ERRORS] = [problem]
    # Only a changed date is judged, on the day it is changed (SETTLE-54).
    if paid_on != bill.date:
        if (problem := _date_problem(workshop, by, card, paid_on)) is not None:
            problems["paid_on"] = [problem]
        elif financial_year_of(paid_on) != financial_year_of(bill.date):
            problems["paid_on"] = [
                _(
                    "The date paid must stay in the bill's financial year, because its number "
                    "%(number)s belongs to that year."
                )
                % {"number": bill.number}
            ]
    # Why is asked only of a change: a send that changes nothing needs no reason (CHANGE-5).
    if not tidy_spaces(reason):
        problems["reason"] = [_("Type why you are changing this bill.")]
    if problems:
        raise ValidationError(problems)
    return PaymentsChange(before, {**typed, "discount": discount_of(bill.total, payments)})


def change_payments(
    workshop,
    branch,
    card_key,
    change_key,
    by,
    *,
    bill_key,
    paid_on,
    payments,
    opening,
    reason,
):
    """Changes a settled bill's payments and its date paid, and keeps the change in the change
    history under `change_key`, in one locked transaction (SETTLE-38, SETTLE-39, SETTLE-41,
    SETTLE-42, SETTLE-44 to SETTLE-46, SETTLE-52, SETTLE-54). It answers with the bill and
    what the send did, or None for a repeat of a change kept already.

    `bill_key` is the key of the bill the box opened on. A send for a bill cancelled since is
    refused, even when the card's new bill has the same payments and date paid, which the
    opening values alone would let through (SETTLE-63).

    The card's lock comes first and the bill's after it, the same order as every save of a
    card and its bill, so two saves never wait for each other in a circle. Both join nothing,
    and the payments are read after them. The question whether the key is kept comes after
    the locks, so a double tap waits, then finds its first change (SETTLE-52). A send under a
    kept key that types something else is no repeat, so it is refused whole. A refusal undoes
    all of it, the Change included. The bill keeps its number, and the moment it was settled and
    by whom (SETTLE-42).
    """
    with transaction.atomic():
        card = lock_job_card(workshop, branch, card_key)
        bill = get_object_or_404(
            # with cancelled: the bill the box opened on, which may have been cancelled since.
            Bill.objects.for_workshop(workshop).for_branch(branch).select_for_update(),
            pk=bill_key,
            job_card=card,
        )
        if bill.is_cancelled:
            raise BillCancelled(bill)
        if (kept := kept_change(workshop, branch, change_key)) is not None:
            # A key is the change of one bill only; any other bill's send is not found.
            if kept.record_key != bill.pk:
                raise Http404
            if not is_kept_as(kept, opening, paid_on, payments, reason):
                raise BillChanged
            return bill, None
        change = check_change(
            workshop,
            by,
            card,
            bill,
            paid_on=paid_on,
            payments=payments,
            opening=opening,
            reason=reason,
        )
        if change.moved:
            _apply(workshop, bill, change.after)
            keep_change(
                workshop,
                branch,
                by,
                key=change_key,
                what=ChangedRecord.BILL,
                record_key=bill.pk,
                label=f"{bill.number}, {bill.plate}",
                before=change.before,
                after=change.after,
                reason=reason,
            )
    return bill, change


def _apply(workshop, bill, after):
    """Saves the bill's new date paid, discount and payments: a payment changed in its own
    row, a new method as a new row, and a method left empty removed (SETTLE-15, SETTLE-39)."""
    bill.date = after["paid_on"]
    bill.discount = after["discount"]
    bill.save(update_fields=["date", "discount"])
    saved = {
        payment.method: payment
        for payment in Payment.objects.for_workshop(workshop).not_cancelled().filter(bill=bill)
    }
    for method in PaymentMethod.values:
        amount, payment = after[method], saved.get(method)
        if payment is None and amount is not None:
            Payment(workshop=workshop, bill=bill, method=method, amount=amount).save()
        elif payment is not None and amount is None:
            payment.delete()
        elif payment is not None and payment.amount != amount:
            payment.amount = amount
            payment.save(update_fields=["amount"])


#: The words for a cancel's reason left empty (SETTLE-61, CHANGE-5).
CANCEL_NEEDS_A_REASON = gettext_lazy("Type why this bill is cancelled.")


def cancel_bill(workshop, branch, card_key, bill_key, by, *, reason):
    """Cancels a bill settled by mistake (SETTLE-56 to SETTLE-65). It keeps its number and every
    figure, and shows as Cancelled with who cancelled it, when and why; it counts in nothing;
    and its job card goes back to the Completed list, to be settled again under a new number.
    It answers with the bill, and whether it changed: a bill cancelled already changes nothing
    (SETTLE-62).

    The card's lock comes first and the bill's after it, the same order as every save of a card
    and its bill, so two saves never wait for each other in a circle; both join nothing. The
    cancel names its bill by its key, so a late send never cancels the bill made after it
    (SETTLE-62). Office past the edit window is refused, and so is Office for a bill of a day it
    may not date money on, because the card is settled again on that day (SETTLE-60); and so is a
    blank reason (SETTLE-61). Nothing goes into the change history: the bill keeps it all, its own
    lines too, and it never changes again (SETTLE-64, SETTLE-74).
    """
    with transaction.atomic():
        card = lock_job_card(workshop, branch, card_key)
        bill = get_object_or_404(
            # with cancelled: the bill this cancel names, which may be cancelled already.
            Bill.objects.for_workshop(workshop).for_branch(branch).select_for_update(),
            pk=bill_key,
            job_card=card,
        )
        if bill.is_cancelled:
            return bill, False
        if (refusal := cancel_refusal(workshop, by, bill)) is not None:
            raise PastTheWindow(refusal)
        reason = tidy_spaces(reason)
        if not reason:
            raise ValidationError({"reason": [CANCEL_NEEDS_A_REASON]})
        bill.cancelled_at = timezone.now()
        bill.cancelled_by = by
        bill.cancel_reason = reason
        bill.save(update_fields=["cancelled_at", "cancelled_by", "cancel_reason"])
        back_to_completed(card, by)
    return bill, True
