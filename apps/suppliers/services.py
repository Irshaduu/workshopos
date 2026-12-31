"""Changes in suppliers: rules that change data (ADR-0005).

Every change that moves what is to pay to a shop runs in one transaction and locks the shop's row
first, with no join (SHOP-43). A shop turned off changes nothing (SHOP-12).
"""

import datetime
import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.translation import gettext_lazy

from apps.audit.selectors import kept_change, money_date_problem
from apps.audit.services import PastTheWindow, keep_change
from apps.core.money import BIGGEST_AMOUNT, PaymentMethod
from apps.core.text import kept_as_typed, tidy_spaces
from apps.inventory.services import (
    GoodsIn,
    check_goods_may_move,
    goods_that_move,
    lock_products,
    set_goods,
)
from apps.suppliers.models import (
    CASH_PURCHASE,
    MONEY_BOXES,
    NAME_TAKEN,
    PAID_BY,
    PART_BOXES,
    Purchase,
    PurchaseLine,
    Shop,
    ShopDiscount,
    ShopKind,
    ShopPart,
    ShopPayment,
    amount_of,
    wrong_days,
)
from apps.suppliers.purchase_check import (
    NO_ANSWERS,
    answers_move_goods,
    as_it_counts,
    check_purchase,
    moments_of,
    stands_as_answered,
    typed_as,
)
from apps.suppliers.purchase_foot import foot_of
from apps.suppliers.purchase_money import costs_of, is_above_the_bill
from apps.suppliers.selectors import (
    MONEY_RECORDS,
    ZERO,
    SavedPay,
    counts_that_hold,
    delete_refusal,
    is_as_typed,
    left_after,
    lines_of,
    on_the_other_list,
    paid_on_the_spot,
    purchase_figures,
    purchase_stamp,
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
    Purchase: gettext_lazy("Type why this purchase is deleted."),
}
NOTHING_TYPED = gettext_lazy("Type the amount paid, or a discount.")


class ShopTurnedOff(Exception):
    """A change to a shop that is turned off: nothing on it changes until it is turned on
    (SHOP-12). It carries the shop, so the page can name it."""

    def __init__(self, shop):
        super().__init__(shop.name)
        self.shop = shop


def add_shop(workshop, key, *, kind, name, phone="", address=""):
    """Adds a shop to the list of its kind, turned on, once, however many times its form is sent
    (SHOP-2, SHOP-6).

    It answers with the shop saved: a repeat gets the one saved first. A name taken on that list
    raises ValidationError (SHOP-5).
    """
    shop = Shop(id=key, workshop=workshop, kind=kind, name=name, phone=phone, address=address)
    try:
        saved, _saved_now = save_once(shop)
    except IntegrityError:
        # The name was free when it was checked, then another person took it.
        raise ValidationError(NAME_TAKEN) from None
    return saved


def add_cash_purchase(workshop):
    """Makes the spare shops' Cash purchase, the ready-made shop for parts paid on the spot, and
    answers with it (SHOP-66). One for each workshop: asked again, it answers with the one there is
    (SHOP-68)."""
    shop, _made_now = Shop.objects.for_workshop(workshop).get_or_create(
        workshop=workshop,
        kind=ShopKind.SPARE,
        is_cash_purchase=True,
        defaults={"name": CASH_PURCHASE},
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


def _locked_on_both_lists(workshop, key):
    """The shop to pay with this key, locked until the transaction ends, and with it the shop of its
    name on the other list (STOCK-16), because a payment is weighed against both accounts. Both rows
    at once, in the order of their keys, as every lock of several rows is taken."""
    shop = get_object_or_404(
        Shop.objects.for_workshop(workshop).filter(is_cash_purchase=False), pk=key
    )
    there = on_the_other_list(workshop, shop)
    keys = {key} | ({there.pk} if there is not None else set())
    shops = Shop.objects.for_workshop(workshop).filter(pk__in=keys)
    return {found.pk: found for found in shops.select_for_update().order_by("pk")}[key]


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
        # A part is bought for a car, so only ever from a spare shop (SHOP-1).
        locked = _locked(workshop, shop.pk, kind=ShopKind.SPARE)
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
    if saved_record(part.workshop, part.branch, ShopDiscount, key) is not None:
        # A discount's key, which would make the two one entry. No page sends it, only an address
        # typed by hand.
        raise Http404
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


class PayMoved(Exception):
    """The shop's account moved after Pay's question was asked, and the question would now say
    something else: nothing is saved, and it is asked again (SHOP-52)."""


def check_pay(workshop, branch, by, shop, typed):
    """Refuses a payment or a discount that breaks a rule, in plain words, or answers with what it
    would do (SHOP-50, SHOP-52, SHOP-53, SHOP-57, SHOP-90).

    Pay asks this before it shows its question, and pay_shop() asks it again under the lock, so both
    answer the same.
    """
    if typed.amount is None and typed.discount is None:
        raise ValidationError(NOTHING_TYPED)
    problems = {}
    if (problem := money_date_problem(workshop, by, typed.paid_on)) is not None:
        problems["paid_on"] = [problem]
    boxes = {"amount": typed.amount, "discount": typed.discount, "day": typed.paid_on}
    left = left_after(workshop, branch, shop, **boxes)
    if left.problem:
        problems["discount"] = [left.problem]
    if problems:
        raise ValidationError(problems)
    return left


def pay_shop(workshop, branch, shop_key, key, by, typed, *, seen):
    """Saves what was paid to a shop, its discount, or both, on its running balance, once, however
    many times it is sent (SHOP-50 to SHOP-58). It answers with what was saved.

    `key` is the send's one key: the payment and the discount both take it, each in its own table,
    so a double tap finds them, and they are one entry from then on (SHOP-47, SHOP-60). One typed
    again with something else raises KeyUsed, and so does one that was deleted since (SHOP-54).
    `seen` is all that the question said of the account (WhatIsLeft.seen): when one of its figures
    is no longer true, PayMoved (SHOP-52). The shop is locked first, on both lists, so two people
    paying one shop never both pass on one balance (SHOP-43, SHOP-57), and the second of one payment
    typed twice at one moment is asked again, with the first one named (SHOP-90). Cash purchase is
    not found: each part there is paid with its price, so nothing is ever to pay (SHOP-71)."""
    with transaction.atomic():
        shop = _locked_on_both_lists(workshop, shop_key)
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
        if check_pay(workshop, branch, by, shop, typed).seen != seen:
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
# A purchase of stock (STOCK-19 to STOCK-29, STOCK-36, STOCK-37, ADR-0046)
# ---------------------------------------------------------------------------------------

NO_GOODS = gettext_lazy("Type at least one product.")
FREE_GOODS_ALONE = gettext_lazy(
    "Every product here is free, so the total is 0. If one is not, type its amount."
)
TOO_MUCH = gettext_lazy("These amounts come to too much. Check each one.")
WHY_PURCHASE_CHANGES = gettext_lazy("Type why it changes.")
GST_TOO_MUCH = gettext_lazy(
    "This is more than the products themselves, %(goods)s. Type only their GST."
)
DISCOUNT_TOO_MUCH = gettext_lazy("This is more than the products with their GST. Check it.")
#: What its bill adds up from, and a change of a purchase calls money too, with its date (STOCK-28).
#: The bill's number is none.
FIGURES_OF_A_BILL = {"lines", "total", "charge", "discount", "gst", "car_parts"}
MONEY_OF_A_PURCHASE = {"bill_date", *FIGURES_OF_A_BILL}


class Asks(Exception):
    """A save of a purchase has something to ask before anything is saved (STOCK-37). It carries
    what the save would do, with each question; the page asks its own answer for them, which is the
    same (purchase_check.py)."""

    def __init__(self, check):
        super().__init__("A purchase asks before it is saved.")
        self.check = check


class PurchaseChanged(Exception):
    """This purchase's money changed after the page opened, or the page's key has kept a change
    already, so the send is refused whole (STOCK-29, SHOP-82). It carries the purchase as it is
    now."""

    def __init__(self, purchase):
        super().__init__(str(purchase))
        self.purchase = purchase


def check_typed(typed):
    """Refuses a bill no purchase may have, in plain words: one of a day nobody meant (STOCK-27),
    one with no product, or one whose figures are wrong together (wrong_sums())."""
    if problems := wrong_days({"bill_date": typed.bill_date}):
        raise ValidationError(problems)
    if not typed.lines:
        raise ValidationError(NO_GOODS)
    if wrong := wrong_sums(typed):
        # What is wrong with the bill as a whole stands alone.
        raise ValidationError(wrong.get("", wrong))


def wrong_sums(typed):
    """What is wrong with the figures of a bill together, though each is right alone: a figure for
    free goods alone (STOCK-25), amounts too large for a money column, and two slips, a GST above
    what it is on and a discount above all that it is taken from (STOCK-24, STOCK-59). In words, by
    the box it is about, "" for the bill as a whole. The page asks the same as a person types."""
    if not typed.lines_sum:
        # Beside each box that holds something, because that is the one to empty.
        boxes = "total", "charge", "discount", "gst"
        return {box: FREE_GOODS_ALONE for box in boxes if getattr(typed, box)}
    if typed.lines_sum > BIGGEST_AMOUNT:
        return {"": TOO_MUCH}
    wrong, gst = {}, typed.gst
    if gst is not None and gst > typed.lines_sum + typed.charge:
        # It names no rate, because the law can change them.
        wrong["gst"] = GST_TOO_MUCH % {"goods": floatformat(typed.lines_sum, "-2g")}
        gst = None
    if is_above_the_bill(typed.lines_sum, typed.charge, typed.discount, gst):
        wrong["discount"] = DISCOUNT_TOO_MUCH
    return wrong


def add_purchase(workshop, branch, shop_key, key, by, typed, answers=NO_ANSWERS):
    """Saves a purchase typed from a stock shop's bill, with its goods on the shelf, once, however
    many times it is sent (STOCK-19, STOCK-20, STOCK-29). It answers with the purchase saved.

    A usual one is saved with no question. One with something to ask raises Asks, unless `answers`
    are those of the very questions a person saw (STOCK-37), and what is typed explains its total
    (STOCK-24); the check runs under the locks, so an older bill or a count saved a moment ago is
    asked about too. A send under a used key that
    holds something else raises KeyUsed, and so does one whose purchase was deleted since. A
    turned-off shop raises ShopTurnedOff, and a turned-off product ProductTurnedOff (STOCK-5). A
    spare shop is not found: what it sells is typed as parts (SHOP-1).
    """
    with transaction.atomic():
        shop = _locked(workshop, shop_key, kind=ShopKind.STOCK)
        saved = saved_record(workshop, branch, Purchase, key)
        if saved is not None:
            if saved.shop_id != shop.pk:
                raise Http404
            if not _is_saved_as(saved, lines_of(workshop, branch, saved), typed, answers):
                raise KeyUsed
            return saved
        if was_deleted(workshop, branch, key, Purchase):
            raise KeyUsed
        if not shop.is_active:
            raise ShopTurnedOff(shop)
        check_typed(typed)
        products = lock_products(workshop, {line.product for line in typed.lines})
        check = check_purchase(workshop, branch, shop, typed, answers)
        check_goods_may_move(products, (), _goods_of((), typed, check.moments))
        if check.questions.still_open:
            raise Asks(check)
        purchase = Purchase(
            id=key,
            workshop=workshop,
            branch=branch,
            shop=shop,
            bill_number=typed.bill_number,
            bill_date=typed.bill_date,
            typed_by=by,
        )
        _keep_figures(purchase, check.figures)
        purchase, _saved_now = save_once(purchase, parent="shop")
        _set_lines(purchase, (), typed, check, products, by)
    return purchase


def change_purchase(
    workshop,
    branch,
    key,
    change_key,
    by,
    *,
    typed,
    changed,
    opened,
    answers=NO_ANSWERS,
    reason="",
):
    """Changes a purchase, never its shop: only what this person changed, over the purchase as it is
    now (STOCK-28, STOCK-29, STOCK-57). It answers with the purchase.

    `changed` names the boxes this person changed, with "lines" for any quantity, amount, or row,
    and `opened` is the purchase_stamp() the page opened with. A change of its money is refused
    whole with PurchaseChanged when someone else changed that meanwhile, and so is a send under a
    used key that is no double tap (SHOP-82). Its questions are New purchase's (Asks), about what
    changes.

    A change of an amount, a quantity, the total, a figure under the lines or the date needs its
    reason, and is kept in the change history under `change_key`, at any time (CHANGE-19). So does
    another answer about a count, because it moves the goods (STOCK-64).
    """
    with transaction.atomic():
        purchase = _locked_record(workshop, branch, Purchase, key)
        if purchase is None:
            raise Http404
        lines = lines_of(workshop, branch, purchase)
        saved = typed_as(purchase, lines)
        wanted = _with_changes(purchase, saved, typed, changed)
        kept = kept_change(workshop, branch, change_key)
        if kept is not None:
            if kept.record_key != purchase.pk:
                raise Http404
            is_again = _is_saved_as(purchase, lines, wanted, answers)
            if not is_again or kept.reason != tidy_spaces(reason):
                raise PurchaseChanged(purchase)
            return purchase
        is_old_page = opened != purchase_stamp(purchase, lines)
        if not is_old_page:
            # What an old page holds is judged with none of someone else's figures (STOCK-29).
            check_typed(wanted)
        moves_goods = answers_move_goods(workshop, branch, wanted, answers, purchase, lines)
        if wanted == saved and not moves_goods:
            return purchase
        if not purchase.shop.is_active:
            raise ShopTurnedOff(purchase.shop)
        moves = moves_goods or _moves_money(saved, wanted)
        if moves and is_old_page:
            raise PurchaseChanged(purchase)
        if moves:
            _needs_why(reason)
        products = lock_products(
            workshop,
            {line.product.pk for line in lines} | {line.product for line in wanted.lines},
        )
        # Read again after that lock, so each product has the name it has now: a rename of this very
        # moment would else read as a line that went and a line that came.
        lines = lines_of(workshop, branch, purchase)
        check = check_purchase(
            workshop, branch, purchase.shop, wanted, answers, purchase=purchase, lines=lines
        )
        # Before anything is asked, because no answer can save it.
        there = [line.movement for line in lines]
        check_goods_may_move(products, there, _goods_of(lines, wanted, check.moments))
        if check.questions.still_open:
            raise Asks(check)
        before = _kept_figures(purchase, lines)
        purchase.bill_number, purchase.bill_date = wanted.bill_number, wanted.bill_date
        _keep_figures(purchase, check.figures)
        purchase.full_clean()
        purchase.save(
            update_fields=[
                "bill_number",
                "bill_date",
                "bill_total",
                "total",
                "gst",
                "other_charge",
                "discount",
            ]
        )
        _set_lines(purchase, lines, wanted, check, products, by)
        after = _kept_figures(purchase, lines_of(workshop, branch, purchase))
        if before != after:
            _needs_why(reason)
            _keep(
                workshop,
                branch,
                purchase,
                change_key,
                by,
                before=before,
                after=after,
                reason=reason,
            )
    return purchase


def _with_changes(purchase, saved, typed, changed):
    """A saved purchase as this person wants it: only what they changed, over what it holds now
    (STOCK-29). `saved` is it as a person would type it. With another figure the page reads the bill
    again (STOCK-28), so its GST is then what the page holds: another bill of this shop, saved
    meanwhile, may have changed which one is likely."""
    if not changed.isdisjoint(FIGURES_OF_A_BILL):
        changed = changed | {"gst"}
    wanted = replace(saved, **{box: getattr(typed, box) for box in changed})
    return as_it_counts(purchase.workshop, purchase.branch, purchase.shop, wanted, purchase)


def _moves_money(saved, wanted):
    return any(getattr(wanted, box) != getattr(saved, box) for box in MONEY_OF_A_PURCHASE)


def moves_money(purchase, lines, typed, changed):
    """Whether these boxes of a change, as they are typed, move something of its purchase that is
    money or goods, so it asks why (STOCK-28): just as change_purchase() finds it. A figure that was
    put back moves nothing."""
    saved = typed_as(purchase, lines)
    return _moves_money(saved, _with_changes(purchase, saved, typed, changed))


def turned_off_goods(
    workshop, branch, typed, answers, products, *, purchase=None, lines=(), changed=()
):
    """Which of these products are turned off, and have goods on the shelf that a save of this would
    move, so the page says of each what the save would (STOCK-5). For a change, `changed` names the
    boxes this person changed. While the bill has no date, its goods stand on the one it had, or on
    today."""
    if all(product.is_active for product in products):
        return []
    if purchase is not None:
        typed = _with_changes(purchase, typed_as(purchase, lines), typed, changed)
    if typed.bill_date is None:
        today = timezone.localdate()
        typed = replace(typed, bill_date=purchase.bill_date if purchase is not None else today)
    moments = moments_of(workshop, branch, typed, answers, purchase, lines)
    there = [line.movement for line in lines]
    moved = goods_that_move(there, _goods_of(lines, typed, moments))
    return [one for one in products if not one.is_active and one.pk in moved]


def _needs_why(reason):
    if not tidy_spaces(reason):
        raise ValidationError({"reason": [WHY_PURCHASE_CHANGES]})


def _is_saved_as(purchase, lines, typed, answers):
    """Whether a saved purchase holds just what this send does, so it is a double tap (STOCK-29):
    the same boxes, the same figures under the lines, and the same answers. The figures are
    compared as the purchase keeps them, because one GST may be the page's own or typed."""
    place = purchase.workshop, purchase.branch
    if _boxes_of(typed_as(purchase, lines)) != _boxes_of(typed):
        return False
    if foot_of(*place, purchase.shop, typed, purchase).figures != purchase.figures:
        return False
    return stands_as_answered(*place, lines, answers)


def _boxes_of(typed):
    """What was typed over its total, with each line's key left out: a new line has none yet."""
    lines = tuple((line.product, line.quantity, line.amount) for line in typed.lines)
    return kept_as_typed(typed.bill_number), typed.bill_date, lines


def _keep_figures(purchase, figures):
    purchase.bill_total, purchase.total = figures.bill_total, figures.total
    purchase.gst = figures.gst
    purchase.other_charge, purchase.discount = figures.other_charge, figures.discount


def _kept_figures(purchase, lines):
    """A purchase as the change history keeps it, and for each line the day of the count that has
    its goods in it, so a changed answer is kept too, because it moves them (STOCK-28)."""
    counted_on = counts_that_hold(purchase.workshop, purchase.branch, lines)
    return purchase_figures(purchase, lines, counted_on)


def _set_lines(purchase, saved, typed, check, products, by):
    """Makes a purchase's lines, and its goods on the shelf, just what was typed, in the purchase's
    own save (STOCK-57, ADR-0046). Each line's goods cost its share of what is owed for the
    purchase (STOCK-44). A new line and its stock movement have one key, each in its own table."""
    workshop, branch = purchase.workshop, purchase.branch
    costs = costs_of([line.amount for line in typed.lines], purchase.total)
    goods = _goods_of(saved, typed, check.moments, costs)
    there = {line.pk: line for line in saved}
    # A line points down to its movement, so it goes first.
    gone = there.keys() - {line.key for line in typed.lines}
    rows = PurchaseLine.objects.for_workshop(workshop).for_branch(branch)
    rows.filter(pk__in=gone).delete()
    movements = [line.movement for line in saved]
    set_goods(workshop, branch, by, products=products, saved=movements, goods=goods)
    new = []
    for one, line in zip(goods, typed.lines, strict=True):
        if line.key not in there:
            new.append(
                PurchaseLine(
                    id=one.key,
                    workshop=workshop,
                    branch=branch,
                    purchase=purchase,
                    movement_id=one.key,
                    amount=line.amount,
                )
            )
        elif there[line.key].amount != line.amount:
            there[line.key].amount = line.amount
            there[line.key].save(update_fields=["amount"])
    PurchaseLine.objects.for_workshop(workshop).for_branch(branch).bulk_create(new)


def _goods_of(saved, typed, moments, costs=None):
    """The goods of each line typed, for the shelf: a saved line's own stock movement, or a new key
    for a new line. With no `costs` they only ask whether they may move (check_goods_may_move())."""
    there = {line.pk: line.movement_id for line in saved}
    costs = [ZERO] * len(typed.lines) if costs is None else costs
    return [
        GoodsIn(there.get(line.key) or uuid.uuid7(), line.product, line.quantity, moment, cost)
        for line, moment, cost in zip(typed.lines, moments, costs, strict=True)
    ]


def delete_purchase(workshop, branch, key, change_key, by, *, reason):
    """Deletes a purchase with its lines and its goods, at any time, and keeps it whole in the
    change history (STOCK-28, CHANGE-19). The shelf of a turned-off product does not move, so one of
    those raises ProductTurnedOff (STOCK-5)."""
    return _delete(workshop, branch, Purchase, key, change_key, by, reason=reason)


# ---------------------------------------------------------------------------------------
# Deleting a part, a payment, a discount or a purchase (SHOP-31, SHOP-60 to SHOP-62, STOCK-28)
# ---------------------------------------------------------------------------------------


def delete_part(workshop, branch, key, change_key, by, *, reason):
    """Deletes a part in hand, like one given back to the shop, at any time (SHOP-31, CHANGE-19).
    One at Cash purchase goes with its payment, by Office within the edit window while its day is
    one Office may date money on (SHOP-71, CHANGE-21)."""
    return _delete(workshop, branch, ShopPart, key, change_key, by, reason=reason)


def delete_payment(workshop, branch, key, change_key, by, *, reason):
    """Deletes a payment to a shop with the discount saved with it, to be typed again when one of
    the two was wrong, because neither is ever changed (SHOP-60): by Office within the edit window
    while its day is one Office may date money on, by an owner at any time (SHOP-61, CHANGE-21)."""
    return _delete(workshop, branch, ShopPayment, key, change_key, by, reason=reason)


def delete_discount(workshop, branch, key, change_key, by, *, reason):
    """Deletes a discount that was saved alone, as delete_payment() does a payment (SHOP-60,
    SHOP-61). One saved with a payment is not found: it goes with that payment."""
    return _delete(workshop, branch, ShopDiscount, key, change_key, by, reason=reason)


def _delete(workshop, branch, model, key, change_key, by, *, reason):
    """Deletes one of a shop's records after its question, and keeps its figures in the change
    history, with the reason, in the same transaction (SHOP-31, SHOP-62). It answers with the
    change that kept the delete.

    A repeat, the same delete with the same reason, gets the one kept first. A record someone else
    deleted is not found, and the page asks kept_delete() who did (SHOP-82). Who may not delete it
    is refused with PastTheWindow, which carries why (delete_refusal()). What was saved with a
    record goes with it, and is kept in its one change: the payment of a part paid on the spot
    (SHOP-71), and the discount of a payment (SHOP-60).
    """
    with transaction.atomic():
        record = _locked_record(workshop, branch, model, key)
        if record is None:
            kept = kept_change(workshop, branch, change_key)
            if kept is None or not _is_this_delete(kept, model, key, reason):
                raise Http404
            return kept
        entry = saved_pay(workshop, branch, key) if model in MONEY_RECORDS else None
        if entry is not None and entry.record != record:
            # A discount saved with a payment: no page offers its delete alone.
            raise Http404
        if not record.shop.is_active:
            raise ShopTurnedOff(record.shop)
        if (refusal := delete_refusal(workshop, branch, by, record)) is not None:
            raise PastTheWindow(refusal)
        if not tidy_spaces(reason):
            raise ValidationError({"reason": [WHY_DELETED[model]]})
        payment = paid_on_the_spot(workshop, branch, record) if model is ShopPart else None
        if model is Purchase:
            before = _take_goods_away(workshop, branch, record, by)
        elif entry is not None:
            before = entry.kept_figures()
            if entry.discount_with_it:
                entry.discount.delete()
        else:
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


def _take_goods_away(workshop, branch, purchase, by):
    """Takes a purchase's lines and their goods away, for its delete, and answers with all its
    figures, to keep it whole (STOCK-28)."""
    lines = lines_of(workshop, branch, purchase)
    products = lock_products(workshop, {line.product.pk for line in lines})
    # Read again after that lock, as set_goods() asks.
    lines = lines_of(workshop, branch, purchase)
    before = _kept_figures(purchase, lines)
    rows = PurchaseLine.objects.for_workshop(workshop).for_branch(branch)
    rows.filter(purchase=purchase).delete()
    movements = [line.movement for line in lines]
    set_goods(workshop, branch, by, products=products, saved=movements, goods=())
    return before


def _is_this_delete(kept, model, key, reason):
    """Whether a kept change is the delete this send asks for again (SHOP-33, SHOP-62)."""
    return (
        kept.deleted
        and (kept.what, kept.record_key) == (model.CHANGED_AS, key)
        and kept.reason == tidy_spaces(reason)
    )


def _locked_record(workshop, branch, model, key):
    """The shop part, the purchase, the payment or the discount with this key, with its shop, both
    locked until the transaction ends; None when there is none. The shop's row first (SHOP-43), then
    the record's, read again after both locks, so a save that waited sees it as it is now. Its shop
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
