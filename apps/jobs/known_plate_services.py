"""The car a save of a job card is for (docs/rules/known-plate.md): the one that its plate and its
VIN name, or a new one. When two records disagree the save asks first, and the answers say which car
it is (KNOWN-10 to KNOWN-16, KNOWN-20). Each function runs inside the transaction of the save that
asks it, in services.py (ADR-0005)."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from apps.core.text import tidy_spaces
from apps.jobs.known_plate_selectors import car_for_plate, has_other_visits, newest_visit
from apps.jobs.selectors import open_card_of
from apps.vehicles.models import tidy_plate
from apps.vehicles.selectors import car_brand_named, car_with_vin
from apps.vehicles.services import change_car, empty_plate, empty_vin, new_car

#: The boxes of a job card that belong to the car, besides its plate, brand and model.
CAR_OWN_BOXES = ("chassis_code", "vin", "colour", "colour_other")
#: All the boxes of a job card that belong to the car (JOB-12).
CAR_BOXES = ("plate", "brand", "car_model", *CAR_OWN_BOXES)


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
    says whether this may be that car with a new plate, and `last_in` is the day it was last in.
    `typed_name` is the name typed for it when that has another brand (KNOWN-10). `vin` is a VIN
    typed over another one, and `over` the car it is typed over (KNOWN-20): the car asked about, or
    the car in front of you when the VIN is on another one.
    """

    def __init__(self, kind, car, *, plate, old, same, last_in, typed_name="", vin="", over=None):
        super().__init__(kind)
        self.kind = kind
        self.car = car
        self.plate = plate
        self.old = old
        self.same = same
        self.last_in = last_in
        self.typed_name = typed_name
        self.vin = vin
        self.over = over


def refuse_a_second_open_card(workshop, car):
    """Stops a save that would give a car a second open job card, naming the one it has (JOB-4)."""
    if (open_card := open_card_of(workshop, car)) is not None:
        raise CarHasOpenCard(open_card)


def _answered(answers, question, answer, car):
    return f"{question}:{answer}:{car.pk}" in answers


def _another_brand(workshop, car, typed):
    """Whether typed words name another brand than the car's, by the list's own rule (JOB-17)."""
    return car_brand_named(workshop, typed) != car.car_model.brand


def _ask(workshop, kind, car, plate, *, card=None, same=False, **facts):
    """The question about this car, with the day it was last in, besides this card."""
    newest = newest_visit(workshop, car, besides=card)
    return Question(
        kind,
        car,
        plate=plate,
        old=car.plate != plate,
        same=same,
        last_in=newest.admitted_date if newest is not None else None,
        **facts,
    )


def _is_another_car(workshop, car, plate, answers, *, typed_name="", card=None):
    """Whether the car in front of you is another car than this one, as the person answered; until
    they do, the save asks (KNOWN-10). Another car, checked against its RC, takes the plate when
    this car has it today, but never from a car with an open job card besides this one: both are in
    the workshop, so one of the cards is wrong (KNOWN-12)."""
    if _answered(answers, "brand", "another", car):
        if car.plate == plate:
            open_card = open_card_of(workshop, car)
            if open_card is not None and open_card != card:
                raise CarHasOpenCard(open_card)
            empty_plate(workshop, car)
        return True
    if not _answered(answers, "brand", "same", car):
        raise _ask(workshop, "brand", car, plate, card=card, typed_name=typed_name)
    return False


def _car_by_its_vin(workshop, vin, car, brand, plate, answers, *, alone, card=None):
    """The car the card is for once the VIN typed is settled (KNOWN-11, KNOWN-12, KNOWN-20): `car`,
    or the car the VIN is on, when the person says it is the same one. That is offered only for a
    car with no record of its own yet (`alone`), of the same brand. Otherwise this car keeps the VIN
    typed, in place of its own, and the other car's is emptied; one card asks about both."""
    if not vin or (car is not None and car.vin == vin):
        return car
    over = car if car is not None and car.vin and not alone else None
    holder = car_with_vin(workshop, vin, besides=car)
    if holder is None:
        if over is None or _answered(answers, "vin", "keep", over):
            return car
        # A person who said that this is the same car is not asked about its VIN too.
        if _answered(answers, "brand", "same", over):
            return car
        raise _ask(workshop, "vin", over, plate, card=card, vin=vin, over=over)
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
    raise _ask(workshop, "vin", holder, plate, card=card, same=same, vin=vin, over=over)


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


def car_for_a_new_card(workshop, typed, answers):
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
            refuse_a_second_open_card(workshop, car)
        typed_name = ""
        if _another_brand(workshop, car, brand):
            typed_name = tidy_spaces(f"{brand} {car_model}")
        if (old or typed_name) and _is_another_car(
            workshop, car, plate, answers, typed_name=typed_name
        ):
            filled = _not_what_it_holds(filled, car)
            not_this_one, car = car, None
        elif old:
            refuse_a_second_open_card(workshop, car)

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


def car_after_changes(workshop, card, car_changes, answers):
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
                refuse_a_second_open_card(workshop, other)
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
    ):
        typed_name = tidy_spaces(f"{shown['brand']} {shown['car_model']}")
        if _is_another_car(workshop, car, plate, answers, typed_name=typed_name, card=card):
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
