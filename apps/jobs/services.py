"""Changes in jobs: rules that change data (ADR-0005)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from apps.core.money import paise_always
from apps.core.text import tidy_spaces
from apps.jobs.models import (
    CONCERN_STEPS,
    Concern,
    ConcernStatus,
    FollowUpClosed,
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
    VISIT_ENDS,
    bill_total,
    car_for_plate,
    has_other_visits,
    inspection_card_of,
    inspection_words,
    is_follow_up_open,
    is_follow_up_shown,
    last_visit,
    newest_visit,
    not_ended_card_of,
    nothing_to_settle,
    open_card_of,
    saved_job_card,
    visit_ended_on,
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
#: What a follow-up's close keeps on its visit: how, when and who (FOLLOW-3).
FOLLOW_UP_FIELDS = ["follow_up_closed", "follow_up_closed_at", "follow_up_closed_by"]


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
    says whether "same car" is offered, `last_in` is the day the car was last in, and `vin` is the
    VIN typed over the car's own, or, when it has none, one that is on `vin_on`, another car of ours
    (KNOWN-20).
    """

    def __init__(self, kind, car, *, plate, old, same, last_in, vin="", vin_on=None):
        super().__init__(kind)
        self.kind = kind
        self.car = car
        self.plate = plate
        self.old = old
        self.same = same
        self.last_in = last_in
        self.vin = vin
        self.vin_on = vin_on


def _answered(answers, question, answer, car):
    return f"{question}:{answer}:{car.pk}" in answers


def still_in_doubt(answers):
    """What a refused save keeps of the answers it had: none of them, so each can be given again,
    differently (KNOWN-13), but that a VIN typed over a car's own was asked about. With that VIN
    taken out after the refusal, nothing else on the page would ask again (KNOWN-20)."""
    asked = (answer.rpartition(":")[2] for answer in answers if answer.startswith("own_vin:"))
    return [f"own_vin:asked:{key}" for key in dict.fromkeys(asked)]


def _another_brand(workshop, car, typed):
    """Whether typed words name another brand than the car's, by the list's own rule (JOB-17)."""
    return car_brand_named(workshop, typed) != car.car_model.brand


def _another_vin(workshop, car, vin):
    """Whether the VIN typed says that this may be another car (KNOWN-20): it is not the car's own,
    or the car has none and it is on another car of ours of the same brand, which the plate may
    have moved to."""
    if not vin or vin == car.vin:
        return False
    if car.vin:
        return True
    holder = car_with_vin(workshop, vin, besides=car)
    return holder is not None and holder.car_model.brand == car.car_model.brand


def _ask(workshop, kind, car, plate, *, card=None, same=False, vin=""):
    """The question about this car, with the day it was last in, besides this card."""
    newest = newest_visit(workshop, car, besides=card)
    speaks_of_another = kind == "own_vin" and vin and not car.vin
    return Question(
        kind,
        car,
        plate=plate,
        old=car.plate != plate,
        same=same,
        last_in=newest.admitted_date if newest is not None else None,
        vin=vin,
        vin_on=car_with_vin(workshop, vin, besides=car) if speaks_of_another else None,
    )


def _doubt(workshop, car, brand, vin, answers, *, old=False):
    """The question that says whether this is the car in front of you, None when nothing asks it:
    "brand", for an old plate or another brand (KNOWN-10), or "own_vin", for a VIN that is not
    the car's (KNOWN-20). One question is enough, so the brand's comes alone. The VIN's stands
    when the VIN is emptied after it: a person who said that it is another car still said so, and
    one whose save was refused since is asked again (KNOWN-13). A box this save does not change is
    None."""
    if old or (brand is not None and _another_brand(workshop, car, brand)):
        return "brand"
    said = any(_answered(answers, "own_vin", answer, car) for answer in ("another", "asked"))
    return "own_vin" if _another_vin(workshop, car, vin) or (vin == "" and said) else None


def _is_another_car(workshop, car, plate, answers, doubt, *, vin="", card=None):
    """Whether the car in front of you is another car than this one, as the person answered this
    doubt; until they do, the save asks (KNOWN-10, KNOWN-20). Another car, checked against its RC,
    takes the plate when this car has it today, but never from a car with an open job card besides
    this one: both are in the workshop, so one of the cards is wrong (KNOWN-12)."""
    if _answered(answers, doubt, "another", car):
        if car.plate == plate:
            open_card = open_card_of(workshop, car)
            if open_card is not None and open_card != card:
                raise CarHasOpenCard(open_card)
            empty_plate(workshop, car)
        return True
    if not _answered(answers, doubt, "same", car):
        raise _ask(workshop, doubt, car, plate, card=card, vin=vin)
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


def _is_named(workshop, car, brand, car_model):
    """Whether these two boxes hold this car's own name, as the fill writes it (KNOWN-4)."""
    same_model = tidy_spaces(car_model).lower() == car.car_model.name.lower()
    return same_model and not _another_brand(workshop, car, brand)


def _car_for_a_new_card(workshop, typed, answers):
    """The car a new job card is for, saved with what was typed on it (JOB-14).

    The plate finds its car, by its plate today or an old one (KNOWN-1). A car with that plate
    today and an open job card is refused first (JOB-4). An old plate always asks first, and
    so does another brand (KNOWN-10), another VIN than the car's own (KNOWN-20) or a VIN saved on
    another car (KNOWN-11, KNOWN-12). A box left empty changes nothing.
    """
    plate = tidy_plate(typed["plate"])
    brand, car_model = typed["brand"], typed["car_model"]
    filled = {box: typed[box] for box in CAR_OWN_BOXES if typed.get(box)}

    car = car_for_plate(workshop, plate)
    not_this_one = None  # the car the plate names, once the person said that it is another
    if car is not None:
        old = car.plate != plate
        if not old:
            _refuse_a_second_open_card(workshop, car)
        vin = filled.get("vin", "")
        doubt = _doubt(workshop, car, brand, vin, answers, old=old)
        if doubt and _is_another_car(workshop, car, plate, answers, doubt, vin=vin):
            filled = _not_what_it_holds(filled, car)
            not_this_one, car = car, None
        elif old:
            _refuse_a_second_open_card(workshop, car)

    car = _car_by_its_vin(
        workshop, filled.get("vin", ""), car, brand, plate, answers, alone=car is None
    )
    if car is None:
        return change_car(workshop, new_car(workshop, plate, brand, car_model), filled)
    changes = {"plate": plate, "brand": brand, "car_model": car_model, **filled}
    if not_this_one is not None and _is_named(workshop, not_this_one, brand, car_model):
        # The fill wrote the other car's name there, and the car its VIN found keeps its own.
        del changes["brand"], changes["car_model"]
    return change_car(workshop, car, changes)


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
    visits asks first (KNOWN-10), and so does another VIN than its own (KNOWN-20), or a VIN saved
    on another car (KNOWN-11). Each move asks first, and the answers come back with the next send
    (KNOWN-13).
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

    if target == car:
        vin = car_changes.get("vin")
        doubt = _doubt(workshop, car, car_changes.get("brand"), vin, answers)
        if (
            doubt
            and has_other_visits(workshop, car, card)
            and _is_another_car(workshop, car, plate, answers, doubt, vin=vin or "", card=card)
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


def _add_job_lines(card, rows, saved=(), shown=()):
    """Adds new job lines, each with its tick (JOB-68), leaving out repeats, the same way
    (JOB-37). A repeat sent ticked ticks the job it repeats, because the person said that it is
    done, and only a done job goes on the bill (JOB-69). It does so only for a job their page
    showed, `shown` by its key, or one this same send adds: sent again hours later, it never puts
    back the tick of a job it added the first time, when someone took it off since (JOB-43). It
    answers whether it changed any."""
    by_words = {line.text.lower(): line for line in saved}
    may_tick = set(shown)
    changed = False
    for row in rows:
        text, done = tidy_spaces(row["text"]), bool(row.get("done"))
        if not text:
            continue
        line = by_words.get(text.lower())
        if line is None:
            line = JobLine(workshop=card.workshop, job_card=card, text=text, done=done)
            may_tick.add(line.pk)
        elif done and not line.done and line.pk in may_tick:
            line.done = True
        else:
            continue
        line.save()
        by_words[text.lower()] = line
        changed = True
    return changed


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
        _add_job_lines(card, job_lines)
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


def _change_job_lines(card, saved, new, shown):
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
    return _add_job_lines(card, new, rows.values(), shown) or changed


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
    the keys of the job lines their page showed.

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
                _refuse_a_second_open_card(workshop, card.car)
                raise
        if left is not None:
            remove_if_unused(workshop, left)
        concerns_changed, started = _change_concerns(card, by, saved_concerns, new_concerns)
        lines_changed = _change_job_lines(card, saved_lines, new_lines, lines_shown)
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
    added: Office types the labour charge as the owners say (JOB-31). A job already on the card
    with the same words becomes the inspection, ticked done.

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
