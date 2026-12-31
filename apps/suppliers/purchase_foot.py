"""What stands under a bill's products, and what its total then says (docs/rules/stock.md, STOCK-24,
STOCK-59 and STOCK-65, ADR-0049): how the bill adds up, with the GST that the page works out or the
one a person typed; what is left to explain; and money that is in the shop's account already, typed
into the bill by mistake.

foot_of() works it all out. The page shows it, and the save asks it again (check_purchase()), so
both always answer the same. The sums themselves are in purchase_money.py. It only reads (ADR-0005).
"""

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum

from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.suppliers.models import Purchase
from apps.suppliers.purchase_money import (
    ONE_RUPEE,
    ZERO,
    AddedUp,
    figures_from,
    likely_reading,
    read_total,
)
from apps.suppliers.selectors import PURCHASES_NEWEST_FIRST, ShopMoney

#: How many of a shop's last bills say whether it adds GST under its products (STOCK-59).
LAST_BILLS = 5


class HadGst(models.TextChoices):
    """Whether a shop's bills had GST under their products before, so one is likely on this bill too
    (STOCK-59), with what the page says of it when the bill adds none."""

    THIS_BILL = "this_bill", _("This bill had it before.")
    LAST_BILL = "last_bill", _("The last bill had it.")
    EARLIER_BILL = "earlier_bill", _("An earlier bill had it.")
    #: At a shop's first bill nothing says it either way.
    NO_BILL = "no_bill", ""
    NEVER = "never", ""

    @property
    def is_likely(self):
        """Whether this bill has one too, None when nothing says it."""
        return None if self is HadGst.NO_BILL else self is not HadGst.NEVER


def gst_before(workshop, branch, shop, purchase=None):
    """Where GST was before: on the purchase being changed, as it is saved, or on one of this shop's
    last 5 bills. One query, and none when that purchase says it."""
    if purchase is not None and purchase.gst > 0:
        return HadGst.THIS_BILL
    return _on_the_last_bills(workshop, branch, shop, purchase)


def _on_the_last_bills(workshop, branch, shop, purchase):
    """The same by the shop's last 5 bills alone, the newest by their date and then by when they
    were typed. One of free goods alone says nothing about GST, but one that a credit paid whole
    does, and `purchase` is none of them."""
    last = list(
        Purchase.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .exclude(total=0, gst=0, discount=0)
        .exclude(pk=purchase.pk if purchase is not None else None)
        .order_by(*PURCHASES_NEWEST_FIRST)
        .values_list("gst", flat=True)[:LAST_BILLS]
    )
    if not last:
        return HadGst.NO_BILL
    if last[0] > 0:
        return HadGst.LAST_BILL
    return HadGst.EARLIER_BILL if any(gst > 0 for gst in last) else HadGst.NEVER


class Says(StrEnum):
    """What the page says of a bill's total, in the order it looks (STOCK-24, STOCK-59,
    STOCK-65)."""

    #: The total is what the rest makes, once a box that is in the amounts already is emptied.
    WITHOUT_DISCOUNT = "without_discount"
    WITHOUT_CHARGE = "without_charge"
    WITHOUT_BOTH = "without_both"
    #: Money that is in the shop's account already was typed into the bill.
    OLD_BALANCE = "old_balance"
    ADVANCE = "advance"
    #: The total is more or less than the rest makes, and nothing explains it yet.
    MORE = "more"
    LESS = "less"
    #: It adds up, with no GST where one is likely: a mark, never a question.
    NO_GST = "no_gst"
    MATCHES = "matches"


@dataclass(frozen=True)
class FromTheAccount:
    """Money that is in the shop's account already, typed into a bill (STOCK-65): the old balance or
    an advance, how much of it, how the bill adds up without it, and the bill's own total then, None
    when nothing says it."""

    says: Says
    amount: Decimal
    reading: AddedUp
    alone: Decimal | None


@dataclass(frozen=True)
class BillFoot:
    """What stands under a bill's products: its `total`, None while there is none that can be read,
    and how the bill adds up, `reading`, with the GST that counts. `own` is the same with the GST
    that the page works out by itself, which its box holds until a person types another. `ticked` is
    the amount that was ticked as parts for a car, `had_gst` where GST was before, `is_gst_new`
    whether the page found a GST at a shop whose last bills had none (STOCK-59), and `before` what
    was to pay to this shop before this bill, None where nobody asked (STOCK-60)."""

    total: Decimal | None
    reading: AddedUp
    own: AddedUp
    ticked: Decimal = ZERO
    had_gst: HadGst = HadGst.NEVER
    is_gst_new: bool = False
    before: ShopMoney | None = None

    @property
    def left(self):
        """How much of the total nothing explains: above zero the bill says more, below zero less,
        and 0 when it adds up, or while there is no total."""
        return ZERO if self.total is None else self.reading.left_of(self.total)

    @property
    def has_car_parts(self):
        """Whether what is left was ticked as parts for a car: for that very amount (STOCK-37)."""
        return self.ticked > 0 and self.left == self.ticked

    @property
    def is_open(self):
        """Whether something is left that nobody explained, so nothing is saved yet."""
        return bool(self.left) and not self.has_car_parts

    @property
    def figures(self):
        """The figures a purchase keeps of it; None while something is left, or with no total."""
        if self.total is None or self.is_open:
            return None
        return figures_from(self.reading, self.total, self.ticked if self.has_car_parts else ZERO)

    @property
    def is_gst_typed(self):
        """Whether the GST is one that a person typed, and not the page's own."""
        return self.reading.rate is None

    # What the page says of it.

    @property
    def says(self):
        if self.total is None:
            return None
        if self.is_open and (without := self._matches_without()) is not None:
            return without
        if self.from_the_account is not None:
            return self.from_the_account.says
        if self.is_open:
            return Says.MORE if self.left > 0 else Says.LESS
        return Says.NO_GST if self._misses_gst else Says.MATCHES

    @property
    def is_calm(self):
        """Whether nothing under the products asks for a look."""
        return self.says in (None, Says.MATCHES, Says.NO_GST)

    @property
    def is_in_the_amounts(self):
        """Whether a box holds what is in the amounts already, so the total is right without it."""
        return self.says in (Says.WITHOUT_DISCOUNT, Says.WITHOUT_CHARGE, Says.WITHOUT_BOTH)

    @property
    def needs_its_boxes(self):
        """Whether the boxes under the total stand open, also with nothing typed in them: when it
        asks for a look, unless it is the total itself that has to be typed again, because it holds
        money of the account; for the tick that is set; and for a GST at a shop whose last bills had
        none, because a transport may be 5% or 18% of the amounts by chance (STOCK-24, STOCK-59,
        STOCK-65)."""
        is_its_total = self.from_the_account is not None
        asks = not self.is_calm or self.is_gst_new
        return (asks and not is_its_total) or self.has_car_parts

    def _adds_up_to(self, total, **kept):
        """How the bill adds up to this total, with `kept` in place of what its boxes hold; None
        when it does not."""
        reading = replace(self.reading, **kept)
        if self.is_gst_typed:
            return None if reading.left_of(total) else reading
        boxes = {"charge": reading.charge, "discount": reading.discount}
        return read_total(reading.lines, total, **boxes)

    def _matches_without(self):
        """Which of the two boxes the total does not need, as when a scheme that is in the amounts
        already was typed in one; None when emptying them explains nothing."""
        charge, discount = self.reading.charge, self.reading.discount
        for says, kept in (
            (Says.WITHOUT_DISCOUNT, {"charge": charge, "discount": ZERO}),
            (Says.WITHOUT_CHARGE, {"charge": ZERO, "discount": discount}),
            (Says.WITHOUT_BOTH, {"charge": ZERO, "discount": ZERO}),
        ):
            if kept == {"charge": charge, "discount": discount}:
                continue
            if self._adds_up_to(self.total, **kept) is not None:
                return says
        return None

    @property
    def is_from_the_account(self):
        """Whether the box that the total does not need holds the old balance, or the advance."""
        if self.before is None:
            return False
        held = {
            Says.WITHOUT_CHARGE: (self.reading.charge, self.before.to_pay),
            Says.WITHOUT_DISCOUNT: (self.reading.discount, self.before.advance),
        }.get(self.says)
        return held is not None and held[0] == held[1]

    @property
    def from_the_account(self):
        """The old balance or the advance, when the total has it in it, whether or not a box holds
        it too, and the bill adds up without it (STOCK-65); else None. A true transport of the same
        sum is none, because without it the bill does not add up. Where the last bills had no GST,
        an old balance that is 5% or 18% of the amounts was read as one."""
        if self.before is None or self.total is None:
            return None
        to_pay, advance = self.before.to_pay, self.before.advance
        if to_pay:
            return self._typed_in(Says.OLD_BALANCE, to_pay, self.total - to_pay, "charge")
        if advance and self.total:
            return self._typed_in(Says.ADVANCE, advance, self.total + advance, "discount")
        # An advance pays a smaller bill whole, and the rest of it stays with the shop. What is left
        # is what it took, and with nothing left it was typed as a discount.
        taken, whole = -self.left, self.reading
        if not self.left:
            taken, whole = self.reading.discount, replace(self.reading, discount=ZERO)
        if ZERO < taken <= advance:
            return FromTheAccount(Says.ADVANCE, taken, whole, None)
        return None

    def _typed_in(self, says, amount, alone, box):
        ways = [{box: ZERO}] if getattr(self.reading, box) == amount else []
        if ways and self.has_car_parts:
            # The tick takes whatever is left, so no total can say that the bill adds up without it.
            return FromTheAccount(says, amount, replace(self.reading, **ways[0]), alone)
        if self.left or (self.is_gst_new and abs(self.reading.gst - amount) < ONE_RUPEE):
            ways.append({})
        for kept in ways:
            if (reading := self._adds_up_to(alone, **kept)) is not None:
                return FromTheAccount(says, amount, reading, alone)
        return None

    @property
    def _misses_gst(self):
        """Whether the bill adds no GST where one is likely, so its total before GST may have been
        typed. Not when a person said so in the GST box, nor of free goods alone."""
        return (
            not (self.reading.gst or self.is_gst_typed)
            and self.reading.lines > 0
            and self.had_gst != HadGst.NEVER
        )

    @property
    def amount(self):
        """How much of the total nothing explains, with no minus."""
        return abs(self.left)

    @property
    def alone(self):
        """What the typed figures make, to the whole rupee as the total has it."""
        return self.total - self.left

    @property
    def rate(self):
        """The rate of the GST that the page worked out, as people write it: 18; None for no GST."""
        return int(self.own.rate) if self.own.gst else None


def _reading_that_fits(typed):
    """How the bill adds up when its total says it, with no GST that a person typed; else None."""
    if typed.total is None:
        return None
    return read_total(typed.lines_sum, typed.total, charge=typed.charge, discount=typed.discount)


def _reading_as_before(typed, had_gst):
    """How it most likely adds up while its total does not say it (STOCK-23, STOCK-59)."""
    boxes = {"charge": typed.charge, "discount": typed.discount}
    return likely_reading(typed.lines_sum, typed.total, had_gst.is_likely, **boxes)


def foot_of(workshop, branch, shop, typed, purchase=None):
    """What stands under the products of this bill, as it is typed (STOCK-24). For a change,
    `purchase` is the purchase as it is saved."""
    had_gst = gst_before(workshop, branch, shop, purchase)
    own = _reading_that_fits(typed) or _reading_as_before(typed, had_gst)
    reading = own
    if typed.gst is not None and (typed.gst != own.gst or not typed.gst):
        # The page's very figure is its own, but a 0 is a person's word that the bill adds none.
        reading = replace(own, gst=typed.gst, rate=None)
    # Only a GST that the page found by itself may be there by chance.
    is_found, others = typed.gst is None and own.gst > 0, had_gst
    if is_found and had_gst == HadGst.THIS_BILL:
        others = _on_the_last_bills(workshop, branch, shop, purchase)
    is_gst_new = is_found and others == HadGst.NEVER
    return BillFoot(typed.total, reading, own, typed.car_parts, had_gst, is_gst_new)
