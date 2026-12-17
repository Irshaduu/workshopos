"""Changes in suppliers: rules that change data (ADR-0005).

Every change that moves what is to pay to a shop runs in one transaction and locks the shop's row
first, with no join (SHOP-43). A shop turned off changes nothing (SHOP-12).
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.audit.selectors import kept_change, money_date_problem
from apps.audit.services import PastTheWindow, keep_change
from apps.core.money import PaymentMethod
from apps.core.text import kept_as_typed, tidy_spaces
from apps.suppliers.models import (
    CASH_PURCHASE,
    MONEY_BOXES,
    NAME_TAKEN,
    PAID_BY,
    PART_BOXES,
    Shop,
    ShopDiscount,
    ShopPart,
    ShopPayment,
    amount_of,
)
from apps.suppliers.selectors import (
    MONEY_RECORDS,
    ZERO,
    SavedPay,
    ShopMoney,
    is_as_typed,
    money_of,
    paid_on_the_spot,
    saved_by_card,
    saved_part,
    saved_pay,
    saved_record,
    to_pay_everywhere,
    was_deleted,
    window_refusal,
)
from apps.workshops.services import KeyUsed, save_once

WHY_CHANGED = gettext_lazy("Type why the amount changes.")
#: The same for a part paid on the spot, which may change how it was paid too (SHOP-71).
WHY_PAID_CHANGED = gettext_lazy("Type why it changes.")
#: The words for a delete with no reason, for each kind (CHANGE-5).
WHY_DELETED = {
    ShopPart: gettext_lazy("Type why this part is deleted."),
    ShopPayment: gettext_lazy("Type why this payment is deleted."),
    ShopDiscount: gettext_lazy("Type why this discount is deleted."),
}
NOTHING_TYPED = gettext_lazy("Type the amount paid, or a discount.")


class ShopTurnedOff(Exception):
    """A change to a shop that is turned off: nothing on it changes until it is turned on
    (SHOP-12). It carries the shop, so the page can name it."""

    def __init__(self, shop):
        super().__init__(shop.name)
        self.shop = shop


def add_shop(workshop, key, *, name, phone="", address=""):
    """Adds a shop, turned on, once, however many times its form is sent (SHOP-6).

    It answers with the shop saved: a repeat gets the one saved first. A taken name raises
    ValidationError (SHOP-5).
    """
    shop = Shop(id=key, workshop=workshop, name=name, phone=phone, address=address)
    try:
        saved, _saved_now = save_once(shop)
    except IntegrityError:
        # The name was free when it was checked, then another person took it.
        raise ValidationError(NAME_TAKEN) from None
    return saved


def add_cash_purchase(workshop):
    """Makes the workshop's Cash purchase, the ready-made shop for parts paid on the spot, and
    answers with it (SHOP-66). One for each workshop: asked again, it answers with the one there is
    (SHOP-68)."""
    shop, _made_now = Shop.objects.for_workshop(workshop).get_or_create(
        workshop=workshop, is_cash_purchase=True, defaults={"name": CASH_PURCHASE}
    )
    return shop


def change_shop(workshop, key, *, changes):
    """Changes the same record, so all that was bought from the shop and paid to it stays with
    it (SHOP-7). `changes` holds only the boxes this person changed, so nobody undoes another
    person's save (ADR-0030).

    A taken name raises ValidationError (SHOP-5), and a turned-off shop ShopTurnedOff (SHOP-12).
    Cash purchase is not found: nothing of it changes (SHOP-67).
    """
    with transaction.atomic():
        shop = _locked(workshop, key, is_cash_purchase=False)
        if not shop.is_active:
            raise ShopTurnedOff(shop)
        for box, value in changes.items():
            setattr(shop, box, value)
        shop.full_clean()
        try:
            # Its own savepoint, so a refused save leaves this transaction working.
            with transaction.atomic():
                shop.save(update_fields=["name", "phone", "address"])
        except IntegrityError:
            # The name was free when it was checked, then another person took it.
            raise ValidationError(NAME_TAKEN) from None
    return shop


class StillToPay(Exception):
    """A shop is not turned off while anything is to pay to it (SHOP-10). It carries the shop and
    how much, so the page can say both."""

    def __init__(self, shop, to_pay):
        super().__init__(shop.name)
        self.shop = shop
        self.to_pay = to_pay


def turn_off(workshop, key):
    """A shop no longer used is turned off, never deleted (SHOP-9), and only with nothing to pay
    to it in any branch (SHOP-10): its row is locked first, so a part added at the same moment is
    counted or refused, never missed. Cash purchase is never turned off (SHOP-67)."""
    with transaction.atomic():
        shop = _locked(workshop, key, is_cash_purchase=False)
        if shop.is_active and (to_pay := to_pay_everywhere(workshop, shop)) > 0:
            raise StillToPay(shop, to_pay)
        return _set_turned_on(shop, False)


def turn_on(workshop, key):
    """A shop used again is turned on, not added again (SHOP-5)."""
    with transaction.atomic():
        return _set_turned_on(_locked(workshop, key, is_cash_purchase=False), True)


def _set_turned_on(shop, is_active):
    """Sets the state it is asked for, never a flip, so a repeat changes nothing and a double
    tap ends the way it was tapped (SHOP-11)."""
    if shop.is_active != is_active:
        shop.is_active = is_active
        shop.save(update_fields=["is_active"])
    return shop


def _locked(workshop, key, **only):
    """The shop with this key, locked until the transaction ends."""
    shops = Shop.objects.for_workshop(workshop).filter(**only)
    return get_object_or_404(shops.select_for_update(), pk=key)


# ---------------------------------------------------------------------------------------
# Shop parts (SHOP-18 to SHOP-33, SHOP-82)
# ---------------------------------------------------------------------------------------


class PartChanged(Exception):
    """This part's quantity or price changed after the card opened, or the card's key has kept a
    change already, or the send does not say what the card opened with, so the send is refused
    whole (SHOP-82). It carries the part as it is now."""

    def __init__(self, part):
        super().__init__(part.name)
        self.part = part


def add_part(
    workshop,
    branch,
    key,
    by,
    *,
    shop,
    name,
    quantity,
    ordered_on,
    received_on=None,
    ordered_for="",
    shop_price=None,
    method=PaymentMethod.CASH,
):
    """Adds a part bought from a shop, in hand, once, however many times its form is sent
    (SHOP-18, SHOP-33, SHOP-37). It answers with the part saved: a repeat gets the one saved
    first, a send under its key that holds something else raises KeyUsed, and so does one whose
    part was deleted since. A key saved for a part of another shop is not found. A part with no
    price is Not priced, as every part Floor adds (SHOP-22, SHOP-32). A shop turned off since the
    form opened raises ShopTurnedOff (SHOP-14).

    A part with a price at Cash purchase is paid as it is saved, by `method` (SHOP-69), and its day
    there is a money day, priced or not (SHOP-70). At any other shop `method` says nothing.
    """
    with transaction.atomic():
        locked = _locked(workshop, shop.pk)
        if not locked.is_active and saved_part(workshop, branch, key) is None:
            raise ShopTurnedOff(locked)
        if was_deleted(workshop, branch, key, ShopPart):
            raise KeyUsed
        typed = ShopPart(
            id=key,
            workshop=workshop,
            branch=branch,
            shop=locked,
            name=name,
            quantity=quantity,
            shop_price=shop_price,
            ordered_on=ordered_on,
            received_on=received_on,
            ordered_for=ordered_for,
            typed_by=by,
        )
        part, saved_now = save_once(typed, parent="shop")
        if not saved_now:
            boxes = {box: getattr(typed, box) for box in PART_BOXES} | {PAID_BY: method}
            if not is_as_typed(part, paid_on_the_spot(workshop, branch, part), boxes):
                raise KeyUsed
            return part
        if locked.is_cash_purchase:
            _check_spot_day(part, by)
            _match_payment(part, None, key, by, method)
    return part


def _check_spot_day(part, by):
    """Refuses a day typed for a part at Cash purchase that this person may not date money on: it is
    its payment's day, whenever its price comes (SHOP-70)."""
    if (problem := money_date_problem(part.workshop, by, part.ordered_on)) is not None:
        raise ValidationError({"ordered_on": [problem]})


def _match_payment(part, payment, key, by, method):
    """Makes a part at Cash purchase and its payment agree, in the part's own save, and answers with
    the payment as it is then; None when there is none. A price saves the payment: the part's
    amount, on the day it was ordered, with its name as the note, under the key of that save
    (SHOP-69). Another amount, another name or another `method` changes it, and a price emptied, or
    0, takes it away (SHOP-71)."""
    amount = amount_of(part.quantity, part.shop_price)
    if not amount:
        if payment is not None:
            payment.delete()
        return None
    if payment is not None:
        payment.amount, payment.method, payment.note = amount, method, part.name
        payment.save(update_fields=["amount", "method", "note"])
        return payment
    payment, saved_now = save_once(
        ShopPayment(
            id=key,
            workshop=part.workshop,
            branch=part.branch,
            shop=part.shop,
            part=part,
            amount=amount,
            method=method,
            paid_on=part.ordered_on,
            note=part.name,
            typed_by=by,
        ),
        parent="shop",
    )
    if not saved_now:
        # Another payment's key, so an address typed by hand: never a part that only looks paid.
        raise Http404
    return payment


def change_part(workshop, branch, key, change_key, by, *, typed, opened, reason=""):
    """Changes a part in hand, never its shop (SHOP-29): only the boxes this person changed, over
    the part as it is now (SHOP-82). It answers with the part.

    `typed` holds every box its card has, and `opened` what each held as the card opened; one that
    could not be read is left out of it, and counts as changed. A new quantity or price is refused
    whole with PartChanged when someone else moved one of them meanwhile. A send that brings nothing
    new, or comes under a key its card saved with already, is a double tap only when the part is
    just as the card has it, with the same reason: any other came from an old card, and is refused
    the same way (SHOP-33).

    A change that moves a priced part's amount needs its reason, and is kept in the change history
    under `change_key` (SHOP-30, CHANGE-19); typing a part's first price is none (CHANGE-7).

    At Cash purchase the price is also what was paid, the way Paid by says (SHOP-69), so the part's
    payment follows both, and Office changes them only within the edit window, or PastTheWindow
    (SHOP-71). A day typed there is a money day (SHOP-70), and the day of a part paid there stays.
    """
    with transaction.atomic():
        part = _locked_record(workshop, branch, ShopPart, key)
        if part is None:
            raise Http404
        payment = paid_on_the_spot(workshop, branch, part)
        now = {box: getattr(part, box) for box in PART_BOXES}
        if payment is not None:
            now[PAID_BY] = payment.method
        money = now.keys() & {*MONEY_BOXES, PAID_BY}
        new = {
            box: value
            for box, value in typed.items()
            if (box not in opened or opened[box] != value) and (box not in now or now[box] != value)
        }
        if payment is None and "shop_price" not in new:
            # Paid by says how, and only a price pays, so alone it is nothing new.
            new.pop(PAID_BY, None)
        saved = saved_by_card(workshop, branch, part, change_key)
        if saved is not None or not new:
            if new or not is_as_typed(part, payment, typed) or not _same_reason(saved, reason):
                raise PartChanged(part)
            return part
        if not part.shop.is_active:
            raise ShopTurnedOff(part.shop)
        if new.keys() & money and any(
            box not in opened or opened[box] != now[box] for box in money
        ):
            raise PartChanged(part)
        if payment is not None and "ordered_on" in new:
            # The card opened before the part was paid. Its day is the payment's now, and stays.
            raise PartChanged(part)
        refusal = window_refusal(workshop, branch, by, part)
        before = _figures(part, payment)
        boxes = [box for box in PART_BOXES if box in new]
        for box in boxes:
            setattr(part, box, new[box])
        part.full_clean()
        if part.shop.is_cash_purchase and "ordered_on" in new:
            _check_spot_day(part, by)
        if boxes:
            part.save(update_fields=boxes)
        if part.shop.is_cash_purchase:
            # Paid the way Paid by says, and once paid, changed only by who changed that box.
            method = new.get(PAID_BY, now.get(PAID_BY, PaymentMethod.CASH))
            payment = _match_payment(part, payment, change_key, by, method)
        after = _figures(part, payment)
        if before["amount"] is not None and _money_moved(before, after):
            if refusal is not None:
                raise PastTheWindow(refusal)
            if not tidy_spaces(reason):
                why = WHY_PAID_CHANGED if PAID_BY in money else WHY_CHANGED
                raise ValidationError({"reason": [why]})
            _keep(workshop, branch, part, change_key, by, before=before, after=after, reason=reason)
    return part


def _same_reason(saved, reason):
    """Whether a send gives the reason its card kept a change with; one that kept none asks for
    none."""
    return saved is None or saved.kept is None or saved.kept.reason == tidy_spaces(reason)


def _figures(part, payment):
    """The figures of a part that a change may move: its price per unit, its amount, and what was
    paid for it on the spot (SHOP-30, SHOP-71). Worked out here, because PostgreSQL works the amount
    out only as the part is saved."""
    figures = {"shop_price": part.shop_price, "amount": amount_of(part.quantity, part.shop_price)}
    return figures | (payment.figures_of_its_part() if payment is not None else {})


def _money_moved(before, after):
    """Whether money moved between these figures: an amount, or how or when it was paid. A price
    per unit that moves with its quantity, like 2 x 90 typed as 1 x 180, moves none."""
    return any(
        before.get(name) != after.get(name) for name in before | after if name != "shop_price"
    )


def _keep(workshop, branch, record, change_key, by, *, before, after, reason):
    """Keeps a change to a shop's record, or its delete, under its own kind and words (CHANGE-2)."""
    return keep_change(
        workshop,
        branch,
        by,
        key=change_key,
        what=record.CHANGED_AS,
        record_key=record.pk,
        label=record.change_label(),
        before=before,
        after=after,
        reason=reason,
    )


# ---------------------------------------------------------------------------------------
# Paying a shop (SHOP-50 to SHOP-58)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TypedPay:
    """What a person typed in Record a payment (SHOP-50, SHOP-56): the amount paid, the discount, or
    both, with the one day and the one note of both, and how it was paid."""

    paid_on: datetime.date
    amount: Decimal | None = None
    discount: Decimal | None = None
    method: str = PaymentMethod.CASH
    note: str = ""

    @property
    def together(self):
        """What it takes off what is to pay: the amount and the discount."""
        return (self.amount or ZERO) + (self.discount or ZERO)

    def is_saved_as(self, saved):
        """Whether what was saved under the key holds just this, so the send is a double tap
        (SHOP-54)."""
        payment, discount = saved.payment, saved.discount
        note = kept_as_typed(self.note)
        return (
            payment and (payment.amount, payment.paid_on, payment.method, payment.note),
            discount and (discount.amount, discount.given_on, discount.note),
        ) == (
            self.amount and (self.amount, self.paid_on, self.method, note),
            self.discount and (self.discount, self.paid_on, note),
        )


@dataclass(frozen=True)
class PayCheck:
    """What a payment would do, worked out before anything is saved, for its question (SHOP-52): the
    shop's figures now, and the advance it would leave with the shop, 0 for none."""

    money: ShopMoney
    advance: Decimal


class PayMoved(Exception):
    """What is to pay to the shop moved after Pay's question was asked, and the question would now
    say something else: nothing is saved, and it is asked again (SHOP-52)."""


def check_pay(workshop, branch, by, shop, typed):
    """Refuses a payment or a discount that breaks a rule, in plain words, or answers with what it
    would do (SHOP-50, SHOP-52, SHOP-53, SHOP-57).

    Pay asks this before it shows its question, and pay_shop() asks it again under the lock, so both
    answer the same.
    """
    if typed.amount is None and typed.discount is None:
        raise ValidationError(NOTHING_TYPED)
    problems = {}
    if (problem := money_date_problem(workshop, by, typed.paid_on)) is not None:
        problems["paid_on"] = [problem]
    money = money_of(workshop, branch, shop)
    if typed.discount is not None and typed.together > money.to_pay:
        problems["discount"] = [_too_much_off(typed, money.to_pay)]
    if problems:
        raise ValidationError(problems)
    return PayCheck(money, max(typed.together - money.balance, ZERO))


def _too_much_off(typed, to_pay):
    """Why a discount is refused, in plain words: with one, the two together are never more than
    what is to pay (SHOP-57)."""
    if not to_pay:
        return _("Nothing is to pay to this shop, so there is no discount to save.")
    amounts = {"together": floatformat(typed.together, "-2g"), "to_pay": floatformat(to_pay, "-2g")}
    if typed.amount is None:
        return _("This discount is more than the %(to_pay)s to pay.") % amounts
    return (
        _(
            "The amount and the discount come to %(together)s, more than the %(to_pay)s to pay. "
            "Lower one of them."
        )
        % amounts
    )


def pay_shop(workshop, branch, shop_key, key, by, typed, *, advance_seen):
    """Saves what was paid to a shop, its discount, or both, on its running balance, once, however
    many times it is sent (SHOP-50 to SHOP-58). It answers with what was saved.

    `key` is the send's one key: the payment and the discount both take it, each in its own table,
    so a double tap finds them. One typed again with something else raises KeyUsed, and so does one
    whose payment or discount was deleted since (SHOP-54).
    `advance_seen` is the advance the question spoke of: when what is to pay moved since then, and
    the question would now say something else, PayMoved (SHOP-52). The shop's row is locked first,
    so two people paying one shop never both pass on one balance (SHOP-43, SHOP-57). Cash purchase
    is not found: each part there is paid with its price, so nothing is ever to pay (SHOP-71).
    """
    with transaction.atomic():
        shop = _locked(workshop, shop_key, is_cash_purchase=False)
        saved = saved_pay(workshop, branch, key)
        if saved is not None:
            if saved.shop_id != shop.pk:
                raise Http404
            if not typed.is_saved_as(saved):
                raise KeyUsed
            return saved
        if was_deleted(workshop, branch, key, *MONEY_RECORDS):
            raise KeyUsed
        if not shop.is_active:
            raise ShopTurnedOff(shop)
        if check_pay(workshop, branch, by, shop, typed).advance != advance_seen:
            raise PayMoved
        both = {
            "id": key,
            "workshop": workshop,
            "branch": branch,
            "shop": shop,
            "note": typed.note,
            "typed_by": by,
            "typed_at": timezone.now(),
        }
        payment = discount = None
        if typed.amount is not None:
            payment = ShopPayment(
                amount=typed.amount, method=typed.method, paid_on=typed.paid_on, **both
            )
            payment, _saved_now = save_once(payment, parent="shop")
        if typed.discount is not None:
            discount = ShopDiscount(amount=typed.discount, given_on=typed.paid_on, **both)
            discount, _saved_now = save_once(discount, parent="shop")
    return SavedPay(payment, discount)


# ---------------------------------------------------------------------------------------
# Deleting a part, a payment or a discount (SHOP-31, SHOP-60 to SHOP-62)
# ---------------------------------------------------------------------------------------


def delete_part(workshop, branch, key, change_key, by, *, reason):
    """Deletes a part in hand, like one given back to the shop, at any time (SHOP-31, CHANGE-19).
    One paid on the spot goes with its payment, by Office within the edit window (SHOP-71)."""
    return _delete(workshop, branch, ShopPart, key, change_key, by, reason=reason)


def delete_payment(workshop, branch, key, change_key, by, *, reason):
    """Deletes a payment to a shop, to be typed again when it was wrong, because one is never
    changed (SHOP-60): by Office within the edit window, by an owner at any time (SHOP-61)."""
    return _delete(workshop, branch, ShopPayment, key, change_key, by, reason=reason)


def delete_discount(workshop, branch, key, change_key, by, *, reason):
    """Deletes a shop's discount, as delete_payment() does a payment (SHOP-60, SHOP-61)."""
    return _delete(workshop, branch, ShopDiscount, key, change_key, by, reason=reason)


def _delete(workshop, branch, model, key, change_key, by, *, reason):
    """Deletes one of a shop's records after its question, and keeps its figures in the change
    history, with the reason, in the same transaction (SHOP-31, SHOP-62). It answers with the
    change that kept the delete.

    A repeat, the same delete with the same reason, gets the one kept first. A record someone else
    deleted is not found, and the page asks kept_delete() who did (SHOP-82). Office past the edit
    window is refused with PastTheWindow, which carries why (SHOP-61), and so is the payment of a
    part alone (SHOP-71).
    """
    with transaction.atomic():
        record = _locked_record(workshop, branch, model, key)
        if record is None:
            kept = kept_change(workshop, branch, change_key)
            if kept is None or not _is_this_delete(kept, model, key, reason):
                raise Http404
            return kept
        if not record.shop.is_active:
            raise ShopTurnedOff(record.shop)
        if (refusal := window_refusal(workshop, branch, by, record)) is not None:
            raise PastTheWindow(refusal)
        if not tidy_spaces(reason):
            raise ValidationError({"reason": [WHY_DELETED[model]]})
        payment = paid_on_the_spot(workshop, branch, record) if model is ShopPart else None
        before = record.kept_figures()
        if payment is not None:
            # It goes with its part, and is kept once, with it.
            before |= payment.figures_of_its_part()
            payment.delete()
        kept = _keep(
            workshop, branch, record, change_key, by, before=before, after=None, reason=reason
        )
        record.delete()
    return kept


def _is_this_delete(kept, model, key, reason):
    """Whether a kept change is the delete this send asks for again (SHOP-33, SHOP-62)."""
    return (
        kept.deleted
        and (kept.what, kept.record_key) == (model.CHANGED_AS, key)
        and kept.reason == tidy_spaces(reason)
    )


def _locked_record(workshop, branch, model, key):
    """The shop part, the payment or the discount with this key, with its shop, both locked until
    the transaction ends; None when there is none. The shop's row first (SHOP-43), then the
    record's, read again after both locks, so a save that waited sees it as it is now. Its shop
    never changes (SHOP-29, SHOP-60), so the first read names the right one."""
    record = saved_record(workshop, branch, model, key)
    if record is None:
        return None
    shop = _locked(workshop, record.shop_id)
    record = (
        model.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_for_update()
        .filter(pk=key)
        .first()
    )
    if record is not None:
        record.shop = shop
    return record
