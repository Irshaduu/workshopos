"""The money of a purchase: how a shop's bill adds up to its total, what that leaves to explain,
what each line of goods cost, and what one of them costs beside the last bill (docs/rules/stock.md,
STOCK-23 to STOCK-25, STOCK-33, STOCK-44, STOCK-49 and STOCK-59, ADR-0049).

Plain sums, with no query and no page behind them, so each rule is one small function with a table
of tests. Every amount is in rupees and paise, as it was typed or rounded.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import product

from apps.core.money import rounded

ZERO = Decimal("0")
ONE_RUPEE = Decimal("1")
#: The GST that a shop's bill adds, in percent: the usual one, and the one of a few things a
#: workshop buys, like cotton waste, cloth and soap (STOCK-59).
USUAL_GST = Decimal("18")
LOW_GST = Decimal("5")
#: How far from the last bill's a price for one has to be before that one is said beside it, and
#: before it turns amber and asks: a share of the last one, up or down (STOCK-23).
NEWS_FROM = Decimal("0.02")
FAR_FROM = Decimal("0.3")


def gst_of(amount, rate):
    """The GST at this rate on an amount, as a shop's bill prints it: CGST and SGST, each half of
    it, each rounded half up (STOCK-59)."""
    return 2 * rounded(amount * rate / 200)


@dataclass(frozen=True)
class AddedUp:
    """How a bill adds up: its lines, and what stands under them, each as the bill prints it, with
    the GST that counts and its rate, None for one that a person typed (STOCK-24, STOCK-59)."""

    lines: Decimal
    charge: Decimal
    discount: Decimal
    gst: Decimal
    rate: Decimal | None = None

    @property
    def explained(self):
        """What it all comes to. Paise under nothing are a round-off too: of a credit that pays the
        bill whole, after its shop rounded it."""
        made = self.lines + self.charge - self.discount + self.gst
        return ZERO if -ONE_RUPEE < made < 0 else made

    def left_of(self, total):
        """How much of the bill's total this does not explain: above zero, the bill says more;
        below, less; 0 when it is under a rupee, which is the bill's round-off (STOCK-24, STOCK-49).

        It is counted from whole rupees when the total is one, as shops round: products of 7,627.10
        with a GST of 1,372.88 and a total of 8,500 are 500 less, not 499.98."""
        explained = self.explained
        if abs(total - explained) < ONE_RUPEE:
            return ZERO
        if total == total.to_integral_value():
            explained = explained.quantize(ONE_RUPEE, rounding=ROUND_HALF_UP)
        return total - explained


def _ways(lines, charge, discount, rates):
    """Each way a bill with these figures can add up: with its GST on the charge or not, and with
    its discount taken off before the GST or after it. A bill has GST on its transport and takes its
    own discount off before the GST, where a credit note comes off after it. Nobody is asked which:
    the total says it."""
    for rate in rates:
        on_charge = (True, False) if rate and charge else (False,)
        before = (True, False) if rate and discount else (False,)
        for has_charge, has_discount in product(on_charge, before):
            taxed = lines + (charge if has_charge else ZERO) - (discount if has_discount else ZERO)
            yield AddedUp(lines, charge, discount, gst_of(taxed, rate), rate)


def _nearest(ways, total):
    return min(ways, key=lambda way: abs(total - way.explained))


def read_total(lines, total, *, charge=ZERO, discount=ZERO):
    """The way a bill adds up to its total, give or take less than a rupee, with none of its GST
    typed: with no GST, at 18% or at 5%. Of several that fit, as on a bill of a few rupees, the
    nearest one. None when none does, so something is left to explain (STOCK-59)."""
    way = _nearest(_ways(lines, charge, discount, (ZERO, USUAL_GST, LOW_GST)), total)
    return None if way.left_of(total) else way


def likely_reading(lines, total, has_gst, *, charge=ZERO, discount=ZERO):
    """How a bill most likely adds up while its total does not say it: none is typed yet, or it
    leaves something to explain (STOCK-23, STOCK-24). It has the usual GST when this shop's bills
    had one (`has_gst`), and none when they had none. At a shop's first bill, None, nothing says it
    but a total that is no more than what is typed. And no bill comes to less than nothing: a
    discount above its products and its charge says that there is a GST too."""
    if has_gst is None:
        has_gst = total is None or total > lines + charge - discount
    has_gst = has_gst or discount > lines + charge
    every = list(_ways(lines, charge, discount, (USUAL_GST if has_gst else ZERO,)))
    ways = [way for way in every if way.explained >= 0] or every
    return ways[0] if total is None else _nearest(ways, total)


def is_above_the_bill(lines, charge, discount, gst=None):
    """Whether a discount takes off more than there is, so it is a slip (STOCK-24). `gst` is one
    that a person typed; with none, the most that a bill adds counts."""
    if gst is None:
        gst = gst_of(lines + charge, USUAL_GST)
    return AddedUp(lines, charge, discount, gst).explained < 0


@dataclass(frozen=True)
class BillFigures:
    """The figures a purchase keeps under its lines: what is owed for it, and the GST, the other
    charge and the discount of its bill, 0 for one the bill does not have (STOCK-24, STOCK-25).

    `car_parts` is what its bill has for a car: that is owed in Spare shops, so it is no part of the
    total here."""

    total: Decimal
    gst: Decimal = ZERO
    other_charge: Decimal = ZERO
    discount: Decimal = ZERO
    car_parts: Decimal = ZERO

    @property
    def bill_total(self):
        """Total to pay on this bill, as the paper says it."""
        return self.total + self.car_parts

    def round_off(self, lines):
        """The paise between the total and the figures above it, always under a rupee, with a minus
        when it takes off. Worked out, never stored, because it may be below zero (STOCK-49)."""
        return self.total - (lines + self.gst + self.other_charge - self.discount)


def figures_from(reading, total, car_parts=ZERO):
    """The figures a purchase keeps of a bill that adds up to this total, with its parts for a
    car."""
    return BillFigures(total - car_parts, reading.gst, reading.charge, reading.discount, car_parts)


def costs_of(amounts, total):
    """What each line's goods cost: its share, by its amount, of what is owed for the purchase, so
    with the bill's GST and its other charge in it, less its discount, and with its round-off, each
    rounded half up to the paisa (STOCK-25, STOCK-33, STOCK-44). The paise left over go to the
    largest line, and a free line takes none. They add up to the total, so no cost is above it, and
    none is ever below zero."""
    lines = sum(amounts, ZERO)
    if not lines:
        return list(amounts)
    costs = [rounded(total * amount / lines) for amount in amounts]
    left_over = sum(costs) - total
    for index in sorted(range(len(costs)), key=lambda index: amounts[index], reverse=True):
        taken = min(left_over, costs[index])
        costs[index] -= taken
        left_over -= taken
        if not left_over:
            break
    return costs


def prices_for_one(quantities, amounts, total):
    """What one of each line's goods costs on a bill of which this much is owed: its line's cost
    over how many came (STOCK-23), the very figure its product's page then says was paid
    (STOCK-13)."""
    costs = costs_of(amounts, total)
    return [rounded(cost / quantity) for cost, quantity in zip(costs, quantities, strict=True)]


def is_news(price, last):
    """Whether a price for one differs enough from the last bill's for both to be said."""
    return price != last and abs(price - last) >= last * NEWS_FROM


def is_far_from(price, last):
    """Whether it is so far from the last bill's that a slip is likely, as when the price of one is
    typed as the line's amount, or cans as litres."""
    return price != last and abs(price - last) >= last * FAR_FROM
