"""Changes in jobs: rules that change data (ADR-0005)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.money import paise_always
from apps.core.text import tidy_spaces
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
    bill_total,
    car_for_plate,
    has_other_visits,
    newest_visit,
    nothing_to_settle,
    open_card_of,
    saved_job_card,
)
from apps.vehicles.models import tidy_plate
from apps.vehicles.selectors import car_brand_named, car_with_vin
from apps.vehicles.services import (
    change_car,
    customer_for,
    empty_plate,
    empty_vin,
    new_car,
    remove_if_unused,
)
from apps.workshops.services import save_once

#: The boxes of a job card that belong to the car, besides its plate, brand and model.
CAR_OWN_BOXES = ("chassis_code", "vin", "colour", "colour_other")
#: All the boxes of a job card that belong to the car (JOB-12).
CAR_BOXES = ("plate", "brand", "car_model", *CAR_OWN_BOXES)
#: The boxes that belong to this visit, and live on the card itself.
CARD_BOXES = ("lead_mechanic", "admitted_date", "mileage", "note", "labour")
#: What a change of a card's hold saves: the hold, and the card's last change (BOARD-3).
HOLD_FIELDS = ["hold", "hold_note", "changed_at"]


class CarHasOpenCard(ValidationError):
    """A second open job card for a car (JOB-4), or a VIN on a car with an open job card
    (KNOWN-12). It carries the open card and the box it is about, so the page can link to the
    card next to that box when it is in this branch."""

    def __init__(self, card, box="plate", words=None):
        if words is None:
            words = _("This car already has an open job card, %(number)s.") % {
                "number": card.number
            }
        super().__init__({box: words})
        self.card = card
        self.box = box


class Question(Exception):
    """A save that asks first, because the records disagree (KNOWN-13).

    It names the car it is about. A button answers it by sending "question:answer:car key", so
    an answer about any other car is no answer, and if the records changed in between, the save
    asks again. `plate` is the plate typed, `old` says it is only an old plate of the car, `same`
    says whether "same car" is offered, and `last_in` is the day the car was last in.
    """

    def __init__(self, kind, car, *, plate, old, same, last_in):
        super().__init__(kind)
        self.kind = kind
        self.car = car
        self.plate = plate
        self.old = old
        self.same = same
        self.last_in = last_in


def _answered(answers, question, answer, car):
    return f"{question}:{answer}:{car.pk}" in answers


def _another_brand(workshop, car, typed):
    """Whether typed words name another brand than the car's, by the list's own rule (JOB-17)."""
    return car_brand_named(workshop, typed) != car.car_model.brand


def _ask(workshop, kind, car, plate, *, card=None, same=False):
    """The question about this car, with the day it was last in, besides this card."""
    newest = newest_visit(workshop, car, besides=card)
    return Question(
        kind,
        car,
        plate=plate,
        old=car.plate != plate,
        same=same,
        last_in=newest.admitted_date if newest is not None else None,
    )


def _is_another_car(workshop, car, plate, answers, card=None):
    """Whether the car in front of you is another car than this one, as the person answered.
    Until they do, the save asks (KNOWN-10). Another car, checked against its RC, takes the
    plate when this car has it today."""
    if _answered(answers, "brand", "another", car):
        if car.plate == plate:
            empty_plate(workshop, car)
        return True
    if not _answered(answers, "brand", "same", car):
        raise _ask(workshop, "brand", car, plate, card=card)
    return False


def _car_by_its_vin(workshop, vin, car, brand, plate, answers, *, alone, card=None):
    """The car the card is for once the VIN typed is settled (KNOWN-11, KNOWN-12): `car`, or the
    car the VIN is on, when the person says it is the same one. That is offered only for a car
    with no record of its own yet (`alone`), of the same brand. Otherwise this car keeps the VIN,
    and the other car's is emptied."""
    if car is not None and car.vin == vin:
        return car
    holder = car_with_vin(workshop, vin, besides=car)
    if holder is None:
        return car
    open_card = open_card_of(workshop, holder)
    # Not this card itself: the car it is leaving can hold the VIN typed again.
    if open_card is not None and open_card != card:
        words = _("This VIN is on %(car)s, %(plate)s, which has an open job card, %(number)s.") % {
            "car": holder.name,
            "plate": holder.plate or _("no plate now"),
            "number": open_card.number,
        }
        raise CarHasOpenCard(open_card, box="vin", words=words)
    same = alone and not _another_brand(workshop, holder, brand)
    if same and _answered(answers, "vin", "same", holder):
        return holder
    if _answered(answers, "vin", "keep", holder):
        empty_vin(workshop, holder)
        return car
    raise _ask(workshop, "vin", holder, plate, card=card, same=same)


def _not_what_it_holds(filled, car):
    """What a new car takes from the boxes: never what the other car holds, because the fill
    wrote that there (KNOWN-10). The two colour boxes are one answer."""
    kept = dict(filled)
    for box in ("chassis_code", "vin"):
        if kept.get(box) == getattr(car, box):
            del kept[box]
    if (kept.get("colour"), kept.get("colour_other", "")) == (car.colour, car.colour_other):
        kept.pop("colour", None)
        kept.pop("colour_other", None)
    return kept


def _car_for_a_new_card(workshop, typed, answers):
    """The car a new job card is for, saved with what was typed on it (JOB-14).

    The plate finds its car, by its plate today or an old one (KNOWN-1). A car with that plate
    today and an open job card is refused first (JOB-4). An old plate always asks first, and
    so does another brand (KNOWN-10) or a VIN saved on another car (KNOWN-11, KNOWN-12). A box
    left empty changes nothing.
    """
    plate = tidy_plate(typed["plate"])
    brand, car_model = typed["brand"], typed["car_model"]
    filled = {box: typed[box] for box in CAR_OWN_BOXES if typed.get(box)}

    car = car_for_plate(workshop, plate)
    if car is not None:
        old = car.plate != plate
        if not old:
            _refuse_a_second_open_card(workshop, car)
        if (old or _another_brand(workshop, car, brand)) and _is_another_car(
            workshop, car, plate, answers
        ):
            filled = _not_what_it_holds(filled, car)
            car = None
        elif old:
            _refuse_a_second_open_card(workshop, car)

    car = _car_by_its_vin(
        workshop, filled.get("vin", ""), car, brand, plate, answers, alone=car is None
    )
    if car is None:
        return change_car(workshop, new_car(workshop, plate, brand, car_model), filled)
    return change_car(
        workshop, car, {"plate": plate, "brand": brand, "car_model": car_model, **filled}
    )


def _moved_onto(workshop, card, target, plate, shown, answers):
    """The car a card moves to takes the plate typed, and nothing else from boxes that showed
    another car (KNOWN-14).

    A car with no other visit was typed for the car in front of you, so what it holds goes
    into the boxes the target has empty, never over what the target holds (KNOWN-16). It gives
    up the plate and the VIN first, so neither is ever on two cars. A VIN typed in this save
    may be on a third car, which asks first (KNOWN-11, KNOWN-12).
    """
    car = card.car
    changes = {"plate": plate}
    if not has_other_visits(workshop, car, card):
        if shown["chassis_code"] and not target.chassis_code:
            changes["chassis_code"] = shown["chassis_code"]
        if shown["colour"] and not target.colour:
            changes["colour"] = shown["colour"]
            changes["colour_other"] = shown["colour_other"]
        if shown["vin"] and not target.vin:
            if car.vin == shown["vin"]:
                empty_vin(workshop, car)
            else:
                _car_by_its_vin(
                    workshop,
                    shown["vin"],
                    target,
                    shown["brand"],
                    plate,
                    answers,
                    alone=False,
                    card=card,
                )
            changes["vin"] = shown["vin"]
    if car.plate == plate:
        empty_plate(workshop, car)
    return change_car(workshop, target, changes)


def _car_after_changes(workshop, card, car_changes, answers):
    """The car an open job card is on after this save, with what this person changed on it
    saved (JOB-12, JOB-43).

    A plate that names another car moves the card there (KNOWN-14). A plate that names no car
    is the car's new plate, or another car's (KNOWN-15). Another brand on a car with other
    visits asks first (KNOWN-10), and so does a VIN saved on another car (KNOWN-11). Each move
    asks first, and the answers come back with the next send (KNOWN-13).
    """
    car = card.car
    # The car's boxes as the page shows them: the car's own, with what this person changed.
    shown = {
        "brand": car.car_model.brand.name,
        "car_model": car.car_model.name,
        "chassis_code": car.chassis_code,
        "vin": car.vin,
        "colour": car.colour,
        "colour_other": car.colour_other,
        **car_changes,
    }
    plate = tidy_plate(car_changes.get("plate", card.plate))
    target = car  # the car the card ends on; None for a new car

    if "plate" in car_changes and plate != car.plate:
        other = car_for_plate(workshop, plate)
        old = other is not None and other.plate != plate
        if other == car or (old and _answered(answers, "move", "another", other)):
            # Its own old plate, or another car's, which takes nothing from that car.
            other = None
        if other is not None:
            moving = _answered(answers, "move", "move", other)
            # An old plate asks first, because "another car" takes nothing from that car.
            if moving or not old:
                _refuse_a_second_open_card(workshop, other)
            if not moving:
                raise _ask(workshop, "move", other, plate, card=card)
            target = other
        elif has_other_visits(workshop, car, card):
            if _answered(answers, "plate", "another", car):
                target = None
            elif not _answered(answers, "plate", "new", car):
                raise _ask(workshop, "plate", car, plate, card=card)

    if (
        "brand" in car_changes
        and target == car
        and _another_brand(workshop, car, car_changes["brand"])
        and has_other_visits(workshop, car, card)
        and _is_another_car(workshop, car, plate, answers, card=card)
    ):
        target = None

    # A card moving to another car asks about a typed VIN only if that car takes it, below.
    if car_changes.get("vin") and (target is None or target == car):
        alone = target is None or not has_other_visits(workshop, car, card)
        target = _car_by_its_vin(
            workshop,
            car_changes["vin"],
            target,
            shown["brand"],
            plate,
            answers,
            alone=alone,
            card=card,
        )

    if target is None:
        # The brand and model shown, and only what was typed: the rest shows the car it leaves
        # (KNOWN-16).
        typed = {box: car_changes[box] for box in CAR_OWN_BOXES if box in car_changes}
        return change_car(
            workshop, new_car(workshop, plate, shown["brand"], shown["car_model"]), typed
        )
    if target != car:
        return _moved_onto(workshop, card, target, plate, shown, answers)
    return change_car(workshop, car, car_changes)


class RowRefused(ValidationError):
    """A saved row changed to repeat another row (JOB-37). It carries the row's key, so the
    page can show the error next to that row."""

    def __init__(self, key, words):
        super().__init__(words)
        self.key = key


def _step(card, by, kind, concern=None, reason=""):
    """One change in the card's life, with who acted and the lead mechanic at this moment
    (JOB-39, JOB-40). An On hold step keeps the hold as the card has it now (BOARD-28), and a
    No charge step its reason (NOCHARGE-11)."""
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
    ).save()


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


def _add_job_lines(card, rows, saved_words):
    """Adds new job lines, each with its tick (JOB-68), leaving out repeats, the same way
    (JOB-37). It answers whether it added any."""
    added = False
    for row in rows:
        text = tidy_spaces(row["text"])
        if text and text.lower() not in saved_words:
            saved_words.add(text.lower())
            JobLine(
                workshop=card.workshop, job_card=card, text=text, done=bool(row.get("done"))
            ).save()
            added = True
    return added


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


def _refuse_a_second_open_card(workshop, car):
    if (open_card := open_card_of(workshop, car)) is not None:
        raise CarHasOpenCard(open_card)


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

        car = _car_for_a_new_card(workshop, typed, answers)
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
            labour=typed.get("labour", Decimal("0")),
        )
        try:
            card, _saved_now = save_once(card)
        except IntegrityError:
            # The car had no open card when it was checked, then another send made one.
            _refuse_a_second_open_card(workshop, car)
            raise
        _step(card, by, StepKind.CAR_IN)
        _add_concerns(card, by, concerns, set())
        _add_job_lines(card, job_lines, set())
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
            raise RowRefused(key, _("This is already on the card."))
    return words


def _remove_emptied(rows, saved):
    """Emptied words remove a saved row (JOB-36). These go first, so a row's old words are
    free for another row in the same save (JOB-37). It answers whether it removed one."""
    removed = False
    for key, changes in saved:
        if key in rows and "text" in changes and not tidy_spaces(changes["text"]):
            rows.pop(key).delete()
            removed = True
    return removed


def _change_concerns(card, by, saved, new):
    """Applies what changed on each saved concern. An emptied row goes with its steps (JOB-36,
    JOB-41). A row someone else removed stays removed (JOB-43). A status that is already set
    adds no step, so a repeat adds none (JOB-41).

    It answers whether a concern changed, and whether one is now Working that was not, which
    starts the car's work (BOARD-24)."""
    rows = {row.pk: row for row in card.concerns.all()}
    changed = _remove_emptied(rows, saved)
    started = False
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


def _change_job_lines(card, saved, new):
    """The same for job lines, which have a Done tick in place of a status (JOB-36, JOB-43,
    JOB-68): a tick changed on its own is saved, as words are, and only what this person
    changed. It answers whether a job line changed."""
    rows = {row.pk: row for row in card.job_lines.all()}
    changed = _remove_emptied(rows, saved)
    for key, changes in saved:
        row = rows.get(key)
        if row is None:
            continue
        before = (row.text, row.done)
        if "text" in changes:
            row.text = _changed_words(rows, key, changes["text"])
        if "done" in changes:
            row.done = changes["done"]
        if (row.text, row.done) != before:
            row.save()
            changed = True
    return _add_job_lines(card, new, {row.text.lower() for row in rows.values()}) or changed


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
    answers=frozenset(),
):
    """Applies only what this person changed since opening the page, in one locked
    transaction (JOB-43). So a tablet left open all morning can never put back Office's fix
    or a concern's old status. A repeat changes nothing more (JOB-37, JOB-41).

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
            car = _car_after_changes(workshop, card, car_changes, answers)
            if car != card.car:
                left = card.car
            card.car = car
            card.plate = car.plate
        _change_customer(card, changes)
        for box in CARD_BOXES:
            if box in changes:
                setattr(card, box, changes[box])
        if changes:
            # Not the hold's boxes: no form changes them, and each check would be one more
            # query. PostgreSQL still checks them on every save.
            card.full_clean(exclude=HOLD_FIELDS)
            try:
                # Its own savepoint, so the refusal below can still ask the database.
                with transaction.atomic():
                    card.save()
            except IntegrityError:
                # The car had no open card when it was checked, then another send made one.
                _refuse_a_second_open_card(workshop, card.car)
                raise
        if left is not None:
            remove_if_unused(workshop, left)
        concerns_changed, started = _change_concerns(card, by, saved_concerns, new_concerns)
        lines_changed = _change_job_lines(card, saved_lines, new_lines)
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
        if typed is not None:
            change_job_card(workshop, branch, key, by, **typed)
        card = lock_job_card(workshop, branch, key)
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
        _refuse_a_second_open_card(workshop, card.car)
        card.status = JobCardStatus.OPEN
        card.changed_at = timezone.now()
        try:
            # Its own savepoint, so the refusal below can still ask the database.
            with transaction.atomic():
                card.save(update_fields=["status", "changed_at"])
        except IntegrityError:
            # The car had no open card when it was checked, then another send made one.
            _refuse_a_second_open_card(workshop, card.car)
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


def end_as_no_charge(workshop, branch, key, by, reason):
    """Ends a job card as No charge: someone looked at the car or worked on it, and the customer
    pays nothing (NOCHARGE-1). It keeps its number and everything on it, gets no bill, and its
    car is free at once for a new card. A card still open is completed first, in the same step,
    which ends its hold (NOCHARGE-6, COMPLETED-3). Its No charge step keeps the reason
    (NOCHARGE-5, NOCHARGE-11).

    It answers with the card, and whether it changed: a card already No charge changes nothing.
    A settled or cancelled card is refused, and so is a blank reason, and a card that comes to
    more than 0, naming its total, because its price is taken off first (NOCHARGE-3,
    NOCHARGE-5, NOCHARGE-13)."""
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
        card.status = JobCardStatus.COMPLETED
        card.changed_at = timezone.now()
        card.save(update_fields=["status", "changed_at"])
        _step(card, by, StepKind.NO_CHARGE_UNDONE)
    return card, True
