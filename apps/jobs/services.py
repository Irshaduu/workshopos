"""Changes in jobs: rules that change data (ADR-0005). A job card, from its first save to its end.
Each save asks known_plate_services.py for the car it is for; a car's follow-up is closed in
follow_up_services.py, which stands on this file."""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.money import paise_always
from apps.core.text import tidy_spaces
from apps.jobs.card_total import JobNow
from apps.jobs.follow_up_selectors import inspection_card_of
from apps.jobs.known_plate_services import (
    CAR_BOXES,
    car_after_changes,
    car_for_a_new_card,
    refuse_a_second_open_card,
)
from apps.jobs.models import (
    CONCERN_STEPS,
    Concern,
    ConcernStatus,
    HoldReason,
    JobCard,
    JobCardStatus,
    JobCardStep,
    JobLine,
    NumberCounter,
    StepKind,
    number_from,
)
from apps.jobs.selectors import (
    before_no_charge,
    bill_total,
    nothing_to_settle,
    saved_job_card,
)
from apps.vehicles.services import customer_for, remove_if_unused
from apps.workshops.services import save_once

#: The boxes that belong to this visit, and live on the card itself.
CARD_BOXES = ("lead_mechanic", "admitted_date", "mileage", "note")
#: What a change of a card's hold saves: the hold, and the card's last change (BOARD-3).
HOLD_FIELDS = ["hold", "hold_note", "changed_at"]
#: What a follow-up's close keeps on its visit: how, when and who (FOLLOW-3).
FOLLOW_UP_FIELDS = ["follow_up_closed", "follow_up_closed_at", "follow_up_closed_by"]


#: A problem's page goes on as it was typed: the card holds nothing that it has not seen.
AS_TYPED = object()


@dataclass(frozen=True)
class RowProblem:
    """Why one row of a card was refused: the saved row by its key, or the new one just as it was
    typed, the box it is about, and the words that stand beside it. `holds` is what the card holds
    in that box now, when the page has to go on from it: an amount that someone else made meanwhile
    (JOB-79), or the words of a job that stays (JOB-77)."""

    row: object
    words: str
    box: str = "text"
    holds: object = AS_TYPED

    @property
    def is_news(self):
        """Whether the card holds something in that box that the page did not show."""
        return self.holds is not AS_TYPED


class RowsRefused(ValidationError):
    """One row of a card, or several, that a save refused, so nothing is saved: the page shows each
    problem next to its row (JOB-37, JOB-77, JOB-79, JOB-80)."""

    def __init__(self, *problems):
        super().__init__([problem.words for problem in problems])
        self.problems = problems


def _step(card, by, kind, concern=None, reason="", about="", was="", now=""):
    """One change in the card's life, with who acted and the lead mechanic at this moment
    (JOB-39, JOB-40). An On hold step keeps the hold as the card has it now (BOARD-28), a
    No charge step its reason (NOCHARGE-11), and a Price changed step what it is about, before
    and after (JOB-78)."""
    # By their keys, so a card read under its lock needs no other row read.
    on_hold = kind == StepKind.ON_HOLD
    JobCardStep(
        workshop_id=card.workshop_id,
        job_card=card,
        kind=kind,
        concern=concern,
        by=by,
        mechanic_id=card.lead_mechanic_id,
        hold=card.hold if on_hold else "",
        hold_note=card.hold_note if on_hold else "",
        reason=reason,
        about=about,
        was=was,
        now=now,
    ).save()


def _price_step(card, by, about, was, now):
    """Keeps what a saved amount was, and what it became: another one, or none when it was emptied
    or went with its job (JOB-78). An amount that stays leaves nothing, and neither does a first
    one, as in the change history (CHANGE-7)."""
    if was is not None and was != now:
        kept = "" if now is None else f"{now:.2f}"
        _step(card, by, StepKind.PRICE_CHANGED, about=about, was=f"{was:.2f}", now=kept)


def _add_concerns(card, by, rows, saved_words):
    """Adds new concerns, leaving out repeats with no error, so a slow network can never
    add lines twice (JOB-37). A new concern already Working or Fixed gets its step (JOB-41).
    It answers with the status of each concern it added."""
    added = []
    for row in rows:
        text = tidy_spaces(row["text"])
        if text and text.lower() not in saved_words:
            saved_words.add(text.lower())
            concern = Concern(workshop=card.workshop, job_card=card, text=text)
            concern.status = row.get("status") or ConcernStatus.PENDING
            concern.save()
            added.append(concern.status)
            if concern.status != ConcernStatus.PENDING:
                _step(card, by, CONCERN_STEPS[concern.status], concern)
    return added


def _put_off(line, by):
    """Marks a job for later, with who put it off and when (JOB-75). One that is done is never for
    later, and one put off already keeps who put it off first."""
    if not (line.done or line.later):
        line.later_at = timezone.now()
        line.later_by = by


def take_off_later(line):
    """A job that was put off is wanted after all, or done (JOB-75)."""
    line.later_at = line.later_by = None


def _read_new_jobs(card, by, rows, saved=(), shown=()):
    """What the new rows of a send make of a card's jobs, with nothing saved yet: each new job with
    its tick (JOB-68), its amount (JOB-73) and its Later (JOB-75), leaving out repeats with no error
    (JOB-37). A repeat sent ticked ticks the job it repeats, because the person said that it is
    done, and only a done job goes on the bill (JOB-69). It does so only for a job their page
    showed, `shown` by its key, or one this same send adds: sent again hours later, it never puts
    back the tick of a job it added the first time, when someone took it off since (JOB-43). A
    repeat's amount goes to a job that has none, and a job for later stays so (JOB-80).

    It answers the jobs to save, in their order, and the problems of the rows that it refuses: a
    repeat with another amount than the job it repeats (JOB-80)."""
    by_words = {line.text.lower(): line for line in saved}
    may_tick = set(shown)
    to_save, problems = {}, []
    for row in rows:
        text, done, amount = tidy_spaces(row["text"]), bool(row.get("done")), row.get("amount")
        if not text:
            continue
        line = by_words.get(text.lower())
        if line is None:
            line = JobLine(workshop=card.workshop, job_card=card, text=text, done=done)
            line.amount = amount
            if row.get("later"):
                _put_off(line, by)
            may_tick.add(line.pk)
        elif amount is not None and line.amount not in (None, amount):
            words = _("This job is on the card already, at %(amount)s. Change its amount there.")
            words %= {"amount": floatformat(line.amount, "-2g")}
            problems.append(RowProblem(row, words, box="amount"))
            continue
        else:
            before, again = JobNow(line.done, line.later, line.amount), JobNow(done, False, amount)
            now = before.typed_again(again, may_tick=line.pk in may_tick)
            if now == before:
                continue
            line.done, line.amount = now.done, now.amount
        to_save[line.pk] = by_words[text.lower()] = line
    return list(to_save.values()), problems


def _end_hold(card, by):
    """Ends the card's hold with its Off hold step: the one place a hold ends, for Take Off
    Hold, a concern started, a completion, a settle and a cancel (BOARD-24, BOARD-26,
    BOARD-28, COMPLETED-3). A card not on hold changes nothing. The caller saves the card."""
    if card.is_on_hold:
        card.hold = ""
        card.hold_note = ""
        _step(card, by, StepKind.OFF_HOLD)


def _complete(card, by):
    """Marks an open job card completed, with its Completed step: the one home of this rule,
    for Mark Completed and for a settle of a card still open (COMPLETED-1, COMPLETED-13). It
    checks nothing first (COMPLETED-9), and it ends a hold, with its Off hold step
    (COMPLETED-3). The caller locked the card and checked it is open."""
    _end_hold(card, by)
    card.status = JobCardStatus.COMPLETED
    card.changed_at = timezone.now()
    card.save(update_fields=["status", *HOLD_FIELDS])
    _step(card, by, StepKind.COMPLETED)


def make_job_card(
    workshop, branch, key, by, *, typed, concerns=(), job_lines=(), answers=frozenset()
):
    """Makes a job card once, with its car, customer, number, rows and steps, however many
    times the form is sent (JOB-42). It answers with the card saved.

    The counter's lock comes first, and the question whether the key is saved comes after
    it, because a second tap waits at that lock. So a double tap uses no number (JOB-6). A
    refusal or a question undoes all of it, so a save that stops uses no number either
    (KNOWN-13). `answers` are the answers to questions this form already asked.
    """
    with transaction.atomic():
        counter, _made = (
            NumberCounter.objects.for_workshop(workshop)
            .for_branch(branch)
            .select_for_update()
            .get_or_create(workshop=workshop, branch=branch)
        )
        saved = saved_job_card(workshop, branch, key)
        if saved is not None:
            return saved

        car = car_for_a_new_card(workshop, typed, answers)
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
        card = JobCard(
            id=key,
            workshop=workshop,
            branch=branch,
            number=number_from(counter.last_number),
            car=car,
            plate=car.plate,
            customer=customer_for(
                workshop, typed.get("customer_name", ""), typed.get("contact_number", "")
            ),
            lead_mechanic=typed.get("lead_mechanic"),
            admitted_date=typed["admitted_date"],
            mileage=typed.get("mileage"),
            note=typed.get("note", ""),
        )
        try:
            card, _saved_now = save_once(card)
        except IntegrityError:
            # The car had no open card when it was checked, then another send made one.
            refuse_a_second_open_card(workshop, car)
            raise
        _step(card, by, StepKind.CAR_IN)
        _add_concerns(card, by, concerns, set())
        jobs, problems = _read_new_jobs(card, by, job_lines)
        if problems:
            raise RowsRefused(*problems)
        for job in jobs:
            job.save()
    return card


def lock_job_card(workshop, branch, key):
    """The job card with this key, locked until the transaction ends. It joins nothing, so a
    save that waited here reads the card's car afterwards, as the first save left it. Billing
    locks a card this way too, before it settles it (SETTLE-25)."""
    return get_object_or_404(
        JobCard.objects.for_workshop(workshop).for_branch(branch).select_for_update(),
        pk=key,
    )


def _change_customer(card, changes):
    """Points the card to the record its two boxes name, and no other card changes
    (JOB-28). A box that did not change comes from the card's customer."""
    if {"customer_name", "contact_number"} & changes.keys():
        now = card.customer
        card.customer = customer_for(
            card.workshop,
            changes.get("customer_name", now.name if now else ""),
            changes.get("contact_number", now.contact_number if now else ""),
        )


def _changed_words(rows, key, typed):
    """A saved row's new words; refused when they repeat another row's (JOB-37)."""
    words = tidy_spaces(typed)
    for other_key, other in rows.items():
        if other_key != key and other.text.lower() == words.lower():
            raise RowsRefused(RowProblem(key, _("This is already on the card.")))
    return words


def _is_emptied(changes):
    """Whether a saved row's words were emptied, which takes the row off the card (JOB-36). Such
    rows go first, so their old words are free for another row in the same save (JOB-37)."""
    return "text" in changes and not tidy_spaces(changes["text"])


def _change_concerns(card, by, saved, new):
    """Applies what changed on each saved concern. An emptied row goes with its steps (JOB-36,
    JOB-41). A row someone else removed stays removed (JOB-43). A status that is already set
    adds no step, so a repeat adds none (JOB-41).

    It answers whether a concern changed, and whether one is now Working that was not, which
    starts the car's work (BOARD-24)."""
    rows = {row.pk: row for row in card.concerns.all()}
    changed = started = False
    for key, changes in saved:
        if key in rows and _is_emptied(changes):
            rows.pop(key).delete()
            changed = True
    for key, changes in saved:
        row = rows.get(key)
        if row is None:
            continue
        before = (row.text, row.status)
        if "text" in changes:
            row.text = _changed_words(rows, key, changes["text"])
        status = changes.get("status") or row.status
        moved = status != row.status
        row.status = status
        if (row.text, row.status) != before:
            row.save()
            changed = True
        if moved:
            _step(card, by, CONCERN_STEPS[status], row)
            started = started or status == ConcernStatus.WORKING
    added = _add_concerns(card, by, new, {row.text.lower() for row in rows.values()})
    return changed or bool(added), started or ConcernStatus.WORKING in added


def _change_job_lines(card, by, saved, new, shown):
    """The same for job lines, which have a Done tick in place of a status (JOB-36, JOB-43,
    JOB-68), and an amount, whose change keeps a step (JOB-78): only what this person changed is
    saved. Every row that is refused is named at once, so nobody puts one right after another, and
    then nothing is saved. So all of it is worked out before the first row is saved: the words that
    a refused row gives up are still its own. The card keeps the jobs that went, for the save's
    notice (JOB-36). It answers whether a job line changed."""
    rows = {row.pk: row for row in card.job_lines.all()}
    was = {key: row.amount for key, row in rows.items()}
    gone, to_save, problems = [], [], []
    for key, changes in saved:
        if key in rows and _is_emptied(changes):
            row = rows[key]
            if _is_the_offices(row, by):
                problems.append(RowProblem(key, _why_it_stays(row), holds=row.text))
            elif moved := _moved_meanwhile(row, changes):
                problems.append(moved)
            else:
                gone.append(rows.pop(key))
    for key, changes in saved:
        if key in rows and not _is_emptied(changes):
            try:
                if _change_job(by, rows, rows[key], changes):
                    to_save.append(rows[key])
            except RowsRefused as refused:
                problems += refused.problems
    from_new_rows, refused_rows = _read_new_jobs(card, by, new, rows.values(), shown)
    if problems or refused_rows:
        raise RowsRefused(*problems, *refused_rows)
    for row in gone:
        _price_step(card, by, row.text, row.amount, None)
        row.delete()
    # In the order they were changed in, so words that one row gave up are free for the next.
    to_save += [row for row in from_new_rows if row not in to_save]
    for row in to_save:
        row.save()
        _price_step(card, by, row.text, was.get(row.pk), row.amount)
    card.taken_off = gone
    return bool(gone or to_save)


def _is_the_offices(line, by):
    """Whether only the office may take this job off the card, or make it another job: one that has
    a price, or that was put off. Floor does the work, and sees neither (JOB-77), so what it is told
    never says how much."""
    return not by.has_perm("jobs.save_prices") and (line.amount is not None or line.later)


def _why_it_stays(line):
    if line.amount is not None:
        return _("This job has a price, so it stays on the card. Ask the office to take it off.")
    return _("This job is for later, so it stays on the card. Ask the office to take it off.")


def _why_its_words_stay(line, typed):
    """Other words on a priced job would leave its price on other work. Its own words go back into
    its box, so this says what was typed there."""
    if line.amount is not None:
        words = _(
            "%(typed)s was not saved, because this job has a price. Ask the office to change its "
            "words, or write a new job in the empty row."
        )
    else:
        words = _(
            "%(typed)s was not saved, because this job is for later. Ask the office to change its "
            "words, or write a new job in the empty row."
        )
    return words % {"typed": typed}


def _change_job(by, rows, row, changes):
    """Puts what one person changed on a job in place, saving nothing yet: its words, its tick, its
    Later and its amount. An amount that someone else made another one meanwhile is refused, with
    what it is now, so nobody writes over a price they did not see (JOB-79). It answers whether the
    job changed."""
    before = (row.text, row.done, row.later_at, row.amount)
    if "text" in changes:
        typed = tidy_spaces(changes["text"])
        if typed != row.text and _is_the_offices(row, by):
            words = _why_its_words_stay(row, typed)
            raise RowsRefused(RowProblem(row.pk, words, holds=row.text))
        row.text = _changed_words(rows, row.pk, typed)
    _mark(row, by, changes)
    if moved := _moved_meanwhile(row, changes):
        raise RowsRefused(moved)
    row.amount = changes.get("amount", row.amount)
    return (row.text, row.done, row.later_at, row.amount) != before


def _mark(row, by, changes):
    """A job is done or for later, never both (JOB-75). What stands on it already stays when this
    person's page showed it otherwise, and the page that answers says so: a tick never takes off a
    Later that someone else set meanwhile, nor a Later a tick."""
    if changes.get("later") is False:
        take_off_later(row)
    if "done" in changes:
        row.done = changes["done"] and not row.later
    if changes.get("later"):
        _put_off(row, by)


def _moved_meanwhile(row, changes):
    """The problem of an amount that this person changed, or emptied with its job, and that is
    another one by now than when their page opened: it says what it is, so nobody writes over a
    price they did not see (JOB-79). None when it is as they saw it, or what they made it. It names
    nobody, because it may have been an earlier send of their own; and it names the job when they
    emptied its words, because its row stands empty then."""
    if "amount" not in changes or row.amount in (changes["amount"], changes.get("amount_opened")):
        return None
    if row.amount is None:
        words = _("This amount was emptied while your page was open. Check it, then save again.")
    elif _is_emptied(changes):
        words = _(
            "%(job)s was changed to %(amount)s while your page was open. Check it, then save again "
            "to take it off."
        )
    else:
        words = _(
            "This was changed to %(amount)s while your page was open. Check it, then save again."
        )
    words %= {"job": row.text, "amount": floatformat(row.amount, "-2g")}
    return RowProblem(row.pk, words, box="amount", holds=row.amount)


def change_job_card(
    workshop,
    branch,
    key,
    by,
    *,
    changes,
    saved_concerns=(),
    new_concerns=(),
    saved_lines=(),
    new_lines=(),
    lines_shown=(),
    answers=frozenset(),
):
    """Applies only what this person changed since opening the page, in one locked
    transaction (JOB-43). So a tablet left open all morning can never put back Office's fix
    or a concern's old status. A repeat changes nothing more (JOB-37, JOB-41). `lines_shown` are
    the keys of the job lines their page showed. A job's changed amount comes with what its box
    held when the page opened, `amount_opened` (JOB-79).

    A change of the car's boxes can move the card to the right car, after asking (KNOWN-14,
    KNOWN-15), and a car the move leaves with no job card is removed (KNOWN-16). A question
    undoes all of it, and `answers` are the answers to questions this form already asked.

    A save that changed something is the card's last change (BOARD-3), and one that starts a
    concern takes the car off hold (BOARD-24). A save that changed nothing moves nothing.
    """
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        # A completed card is saved like an open one, and keeps its state (COMPLETED-4).
        if card.has_ended:
            raise ValidationError(not_open_words(card))

        left = None
        car_changes = {box: changes[box] for box in CAR_BOXES if box in changes}
        if car_changes:
            car = car_after_changes(workshop, card, car_changes, answers)
            moved = car != card.car
            if moved:
                left = card.car
            card.car = car
            # Else the card keeps the plate it came with, whatever its car has by now (JOB-13): a
            # newer one, or none, when another car took it (KNOWN-3).
            if moved or "plate" in car_changes:
                card.plate = car.plate
        _change_customer(card, changes)
        for box in CARD_BOXES:
            if box in changes:
                setattr(card, box, changes[box])
        if changes:
            # Not the hold's boxes, nor a follow-up's close: no form changes them, and each
            # check would be one more query. PostgreSQL still checks them on every save.
            card.full_clean(exclude=[*HOLD_FIELDS, *FOLLOW_UP_FIELDS])
            try:
                # Its own savepoint, so the refusal below can still ask the database.
                with transaction.atomic():
                    card.save()
            except IntegrityError:
                # The car had no open card when it was checked, then another send made one.
                refuse_a_second_open_card(workshop, card.car)
                raise
        if left is not None:
            remove_if_unused(workshop, left)
        concerns_changed, started = _change_concerns(card, by, saved_concerns, new_concerns)
        lines_changed = _change_job_lines(card, by, saved_lines, new_lines, lines_shown)
        if changes or concerns_changed or lines_changed:
            if started:
                _end_hold(card, by)
            card.changed_at = timezone.now()
            card.save(update_fields=HOLD_FIELDS)
    return card


def not_open_words(card):
    """Why a send to a card that is not open saved nothing: it has ended (JOB-51, SETTLE-27,
    NOCHARGE-7), or it is completed, so it is off the board (BOARD-25, COMPLETED-11)."""
    if card.is_settled:
        return _("This job card is settled, so nothing was saved.")
    if card.is_no_charge:
        return _("This job card ended as No charge, so nothing was saved.")
    if card.is_completed:
        return _("This job card is completed, so nothing was saved.")
    return _("This job card is cancelled, so nothing was saved.")


def _open_card_to_hold(workshop, branch, key):
    """The open job card with this key, locked. A completed card, or one that has ended, is
    refused in plain words (BOARD-25)."""
    card = lock_job_card(workshop, branch, key)
    if not card.is_open:
        raise ValidationError(not_open_words(card))
    return card


def put_on_hold(workshop, branch, key, by, *, hold, note=""):
    """Puts an open job card on hold with its reason, and its On hold step (BOARD-19 to
    BOARD-21, BOARD-28): Other keeps its note, and Parts keeps none.

    It answers with the card, and whether it changed: a card already on hold changes nothing,
    and keeps its own reason (BOARD-25)."""
    with transaction.atomic():
        card = _open_card_to_hold(workshop, branch, key)
        if card.is_on_hold:
            return card, False
        card.hold = hold
        card.hold_note = tidy_spaces(note) if hold == HoldReason.OTHER else ""
        card.changed_at = timezone.now()
        card.save(update_fields=HOLD_FIELDS)
        _step(card, by, StepKind.ON_HOLD)
    return card, True


def take_off_hold(workshop, branch, key, by):
    """Takes an open job card off hold, with its Off hold step (BOARD-20, BOARD-22). It answers
    with the card, and whether it changed: a card not on hold changes nothing (BOARD-25)."""
    with transaction.atomic():
        card = _open_card_to_hold(workshop, branch, key)
        if not card.is_on_hold:
            return card, False
        _end_hold(card, by)
        card.changed_at = timezone.now()
        card.save(update_fields=HOLD_FIELDS)
    return card, True


def mark_completed(workshop, branch, key, by, *, typed=None):
    """Marks a job card completed: its work is done, so it leaves the live board for the
    Completed list, and its car is free for a new card (COMPLETED-1, COMPLETED-2). It answers
    with the card, and whether it changed: a card already completed changes nothing
    (COMPLETED-11). A card that has ended is refused in plain words.

    From the job card's menu, `typed` holds what its form changed, as `change_job_card` takes
    it. That is saved first, in the same transaction, so a last job line is never lost, and a
    refused box or a question completes nothing (COMPLETED-12). A card completed in the
    meantime still keeps what was typed (COMPLETED-4)."""
    with transaction.atomic():
        saved = change_job_card(workshop, branch, key, by, **typed) if typed is not None else None
        card = lock_job_card(workshop, branch, key)
        if saved is not None:
            card.taken_off = saved.taken_off
        if card.has_ended:
            raise ValidationError(not_open_words(card))
        if card.is_completed:
            return card, False
        _complete(card, by)
    return card, True


def undo_completion(workshop, branch, key, by):
    """Puts a completed job card back on the live board: open, not on hold, and on top of the
    board, with its Completion undone step (COMPLETED-17, COMPLETED-19). While the car has
    another open job card it is refused, naming that card, because a car has one open card at
    a time (COMPLETED-16, JOB-4). It answers with the card, and whether it changed: a card
    already open changes nothing, and one that has ended is refused (COMPLETED-18)."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        if card.has_ended:
            raise ValidationError(not_open_words(card))
        if card.is_open:
            return card, False
        refuse_a_second_open_card(workshop, card.car)
        card.status = JobCardStatus.OPEN
        card.changed_at = timezone.now()
        try:
            # Its own savepoint, so the refusal below can still ask the database.
            with transaction.atomic():
                card.save(update_fields=["status", "changed_at"])
        except IntegrityError:
            # The car had no open card when it was checked, then another send made one.
            refuse_a_second_open_card(workshop, card.car)
            raise
        _step(card, by, StepKind.COMPLETION_UNDONE)
    return card, True


def end_as_settled(card, by):
    """Ends a job card as Settled, with its step (SETTLE-23). A card still open is completed
    first, in the same step, so every settled card has its Completed step (COMPLETED-13), and
    its hold ends with it (BOARD-26). Billing calls it inside its own transaction, after it
    locked the card with lock_job_card() and checked it has not ended."""
    if card.has_ended:
        raise ValueError(f"A job card that has ended is never settled, and {card.number} is.")
    if card.is_open:
        _complete(card, by)
    card.status = JobCardStatus.SETTLED
    card.changed_at = timezone.now()
    card.save(update_fields=["status", "changed_at"])
    _step(card, by, StepKind.SETTLED)


def back_to_completed(card, by):
    """Puts a settled job card back on the Completed list when its bill is cancelled, open to
    changes, with its Bill cancelled step (SETTLE-59, COMPLETED-20). The close of its follow-up
    stays, because a cancel puts right the bill, not the work left (FOLLOW-3). It never was on
    hold: settling ended any hold (BOARD-26). Billing calls it inside its own transaction, after
    it locked the card with lock_job_card() and then the bill (ADR-0043)."""
    if not card.is_settled:
        raise ValueError(
            f"Only a settled job card goes back to Completed, and {card.number} is not."
        )
    card.status = JobCardStatus.COMPLETED
    card.changed_at = timezone.now()
    card.save(update_fields=["status", "changed_at"])
    _step(card, by, StepKind.BILL_CANCELLED)


def cancel_job_card(workshop, branch, key, by, reason):
    """Ends a job card with no bill, open or completed: it keeps its number and everything on
    it, and its car is free at once for a new card (JOB-49, JOB-51, COMPLETED-6). It ends its
    hold too (BOARD-26). A repeat changes nothing."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        if not card.has_ended:
            card.status = JobCardStatus.CANCELLED
            card.cancel_reason = tidy_spaces(reason)
            _end_hold(card, by)
            card.changed_at = timezone.now()
            card.save(update_fields=["status", "cancel_reason", *HOLD_FIELDS])
            _step(card, by, StepKind.CANCELLED)
    return card


class JobsChanged(ValidationError):
    """The jobs of a card are not what No charge's question said of them any more, so nobody said
    yes to them as they are now (NOCHARGE-13)."""


def end_as_no_charge(workshop, branch, key, by, reason, *, seen):
    """Ends a job card as No charge: someone looked at the car or worked on it, and the customer
    pays nothing (NOCHARGE-1). It keeps its number and everything on it, gets no bill, and its
    car is free at once for a new card. A card still open is completed first, in the same step,
    which ends its hold (NOCHARGE-6, COMPLETED-3). Its No charge step keeps the reason
    (NOCHARGE-5, NOCHARGE-11).

    It answers with the card, and whether it changed: a card already No charge changes nothing.
    A settled or cancelled card is refused, and so is a blank reason, and a card that comes to
    more than 0, naming its total, because its price is taken off first (NOCHARGE-3,
    NOCHARGE-5, NOCHARGE-13). `seen` is the stamp of what the question said of its jobs: when
    someone ticked or priced one since, it is asked again."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        if card.is_no_charge:
            return card, False
        if card.has_ended:
            raise ValidationError(not_open_words(card))
        reason = tidy_spaces(reason)
        if not reason:
            raise ValidationError(_("Type why the customer pays nothing."))
        total = bill_total(workshop, card)
        if not nothing_to_settle(total):
            raise ValidationError(
                _(
                    "%(number)s comes to %(total)s, so it cannot end as No charge. Take the "
                    "price off first, or settle its bill."
                )
                % {"number": card.number, "total": paise_always(total)}
            )
        if seen != before_no_charge(workshop, card).stamp:
            raise JobsChanged(
                _(
                    "The jobs on this card changed while you were asked, so nothing was saved. "
                    "Read this again, then answer."
                )
            )
        if card.is_open:
            _complete(card, by)
        card.status = JobCardStatus.NO_CHARGE
        card.changed_at = timezone.now()
        card.save(update_fields=["status", "changed_at"])
        _step(card, by, StepKind.NO_CHARGE, reason=reason)
    return card, True


def undo_no_charge(workshop, branch, key, by):
    """Puts a No charge card back to Completed, where it waits for its bill on the Completed
    list, with its No charge undone step (NOCHARGE-11). Its No charge step keeps the reason.

    It answers with the card, and whether it changed: a card already back on the Completed list
    changes nothing, and any other card that is not No charge is refused (NOCHARGE-13)."""
    with transaction.atomic():
        card = lock_job_card(workshop, branch, key)
        if card.is_completed:
            return card, False
        if not card.is_no_charge:
            raise ValidationError(
                _("%(number)s is not No charge now, so nothing changed.") % {"number": card.number}
            )
        # Its check is charged on that card's bill, so a bill of its own would charge it twice
        # (NOCHARGE-12).
        if (holder := inspection_card_of(workshop, card)) is not None:
            raise ValidationError(
                _(
                    "Its inspection is on %(other)s, so %(number)s stays No charge. A check is "
                    "never charged twice."
                )
                % {"other": holder.number, "number": card.number}
            )
        card.status = JobCardStatus.COMPLETED
        card.changed_at = timezone.now()
        # An undone card is no visit, so a close of its follow-up is forgotten: when it ends
        # again, what it leaves not done is a new follow-up (FOLLOW-3, NOCHARGE-11).
        card.follow_up_closed = ""
        card.follow_up_closed_at = card.follow_up_closed_by = None
        card.save(update_fields=["status", "changed_at", *FOLLOW_UP_FIELDS])
        _step(card, by, StepKind.NO_CHARGE_UNDONE)
    return card, True
