"""The money of a purchase: what its page reads from a shop's bill, what is left to ask about, what
each line of goods cost, and what one of them costs beside the last bill (docs/rules/stock.md,
STOCK-23 to STOCK-25, STOCK-44, STOCK-49 and STOCK-59).

Plain sums, with no query and no page behind them, so each rule is one small function with a table
of tests. Every amount is in rupees and paise, as it was typed or rounded.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.money import rounded

ZERO = Decimal("0")
ONE_RUPEE = Decimal("1")
#: CGST and SGST, the two halves of the usual 18%, as a shop's bill prints them (STOCK-59).
HALF_OF_THE_GST = Decimal("0.09")
#: How far from the last bill's a price for one has to be before that one is said beside it, and
#: before it turns amber and asks: a share of the last one, up or down (STOCK-23).
NEWS_FROM = Decimal("0.02")
FAR_FROM = Decimal("0.3")


def usual_gst(lines):
    """The usual GST under lines that come to this: 18%, as twice 9%, each half rounded half up, as
    a shop's bill prints CGST and SGST (STOCK-59)."""
    return 2 * rounded(lines * HALF_OF_THE_GST)


def read_gst(lines, total):
    """The GST the page reads by itself from the lines' sum and Total on the bill: the usual one
    when the total is that much above the lines, and 0 when the two are the same, each give or take
    less than a rupee. When both fit, as on a bill of a few rupees, the nearer one is taken. None
    when neither fits, so the page has to ask (STOCK-59)."""
    gst = usual_gst(lines)
    with_none, with_the_usual = abs(total - lines), abs(total - lines - gst)
    if min(with_none, with_the_usual) >= ONE_RUPEE:
        return None
    return ZERO if with_none <= with_the_usual else gst


def left_to_explain(lines, gst, total):
    """How much of the total the lines and their GST do not explain: above zero, the bill says more;
    below, less; 0 when it is under a rupee, which is the bill's round-off (STOCK-24, STOCK-49).

    It is counted from whole rupees when the total is one, as shops round: products of 7,627.10 with
    a GST of 1,372.88 and a total of 8,500 are 500 less, not 499.98."""
    explained = lines + gst
    if abs(total - explained) < ONE_RUPEE:
        return ZERO
    if total == total.to_integral_value():
        explained = explained.quantize(ONE_RUPEE, rounding=ROUND_HALF_UP)
    return total - explained


class WhyLeft(models.TextChoices):
    """What the bill's total has besides the lines and their GST: a person's answer (STOCK-24)."""

    CHARGE = "charge", _("Another charge, like transport")
    CAR = "car", _("Parts for a car are on the same bill")
    DISCOUNT = "discount", _("A discount or a credit on the bill")
    BACK = "back", _("Goods given back to the shop are taken off")
    WRONG = "wrong", _("Something is typed wrong")


#: The answers for a bill that says more, and for one that says less. Wrong saves nothing.
WHY_MORE = (WhyLeft.CHARGE, WhyLeft.CAR, WhyLeft.WRONG)
WHY_LESS = (WhyLeft.DISCOUNT, WhyLeft.BACK, WhyLeft.WRONG)


@dataclass(frozen=True)
class BillFigures:
    """The figures a purchase keeps under its lines: what is owed for it, and the GST, the other
    charge and the discount of its bill, 0 for one the bill does not have (STOCK-24, STOCK-25).

    `elsewhere` is what its bill has that is typed somewhere else: above zero the parts for a car,
    owed in Spare shops, and below zero the goods given back, taken off the purchase they came
    with."""

    total: Decimal
    gst: Decimal = ZERO
    other_charge: Decimal = ZERO
    discount: Decimal = ZERO
    elsewhere: Decimal = ZERO

    @property
    def bill_total(self):
        """Total on the bill, as the paper says it."""
        return self.total + self.elsewhere

    @property
    def car_parts(self):
        """The parts for a car on the bill, which belong in Spare shops; 0 for none."""
        return max(self.elsewhere, ZERO)

    @property
    def given_back(self):
        """What the bill takes off for goods given back, which come off the purchase they came with;
        0 for none."""
        return max(-self.elsewhere, ZERO)

    def round_off(self, lines):
        """The paise between the total and the figures above it, always under a rupee, with a minus
        when it takes off. Worked out, never stored, because it may be below zero (STOCK-49)."""
        return self.total - (lines + self.gst + self.other_charge - self.discount)


def explained_by(lines, gst, total, why):
    """The figures a purchase keeps once a person said why the bill has more or less (STOCK-24).

    Another charge is kept with it, and so is a discount. Parts for a car are owed in Spare shops,
    so only the rest of the total is owed here; goods given back come off the purchase they came
    with, so this one is owed whole."""
    left = left_to_explain(lines, gst, total)
    if why == WhyLeft.CHARGE:
        return BillFigures(total, gst, other_charge=left)
    if why == WhyLeft.DISCOUNT:
        return BillFigures(total, gst, discount=-left)
    return BillFigures(total - left, gst, elsewhere=left)


def costs_of(amounts, figures):
    """What each line's goods cost: its amount, and its share of the bill's GST, other charge and
    round-off by its amount, rounded half up to the paisa (STOCK-25, STOCK-44). The paise left over
    go to the largest line, and a free line takes none. They add up to the total, with the discount
    on top, because a discount never changes a cost (STOCK-33), and none is ever below zero."""
    lines = sum(amounts, ZERO)
    if not lines:
        return list(amounts)
    shared = figures.gst + figures.other_charge + figures.round_off(lines)
    costs = [amount + rounded(shared * amount / lines) for amount in amounts]
    left_over = sum(costs) - (figures.total + figures.discount)
    for index in sorted(range(len(costs)), key=lambda index: amounts[index], reverse=True):
        taken = min(left_over, costs[index])
        costs[index] -= taken
        left_over -= taken
        if not left_over:
            break
    return costs


def likely_figures(lines, total, has_gst):
    """The figures a price for one counts with while the total does not say them: it is not typed
    yet, or it leaves something to explain (STOCK-23). They have the usual GST when this shop's
    bills have it under their products (`has_gst`), and none when they do not. At a shop's first
    bill, None, nothing says it but a total that is no more than the lines."""
    if has_gst is None:
        has_gst = total is None or total > lines
    gst = usual_gst(lines) if has_gst else ZERO
    return BillFigures(lines + gst, gst)


def prices_for_one(quantities, amounts, figures):
    """What one of each line's goods costs on a bill, with GST: its line's cost over how many came
    (STOCK-23), the very figure its product's page then says was paid (STOCK-13)."""
    costs = costs_of(amounts, figures)
    return [rounded(cost / quantity) for cost, quantity in zip(costs, quantities, strict=True)]


def is_news(price, last):
    """Whether a price for one differs enough from the last bill's for both to be said."""
    return price != last and abs(price - last) >= last * NEWS_FROM


def is_far_from(price, last):
    """Whether it is so far from the last bill's that a slip is likely, as when the price of one is
    typed as the line's amount, or cans as litres."""
    return price != last and abs(price - last) >= last * FAR_FROM


def price_per_unit(amount, quantity):
    """What one costs on the bill as its shop's page shows it: the line's amount over its quantity,
    before any tax at the bill's bottom (STOCK-17)."""
    return rounded(amount / quantity)
