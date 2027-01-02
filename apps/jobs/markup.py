"""What a workshop's spare parts markup makes of a shop price (docs/rules/parts.md, PART-32 and
PART-33). It works with the figures it is given, and reads nothing."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

ONE_RUPEE = Decimal("1")
#: What the part costs in the line that says what a markup does: the eye reads the percent off it.
EXAMPLE = Decimal("1000")


def price_with_markup(shop_price, markup):
    """What the customer pays for one: the shop price with the markup on it, up to the next whole
    rupee, as v1 had it, so 3,000 at 40% is 4,200 and 2,967.75 is 4,155 (PART-33). The percent is of
    what the part costs, never of its price: 4,200 is 40% over 3,000."""
    return (shop_price * (100 + markup) / 100).quantize(ONE_RUPEE, rounding=ROUND_CEILING)


@dataclass(frozen=True)
class MarkupLook:
    """What a markup in its box does, for the line under it (PART-32); None is a box left empty,
    which fills nothing."""

    markup: int | None
    #: Its save would change a number that was typed before, so the page asks why (PART-37).
    asks_why: bool

    example = EXAMPLE

    @property
    def priced(self):
        """What a part bought at the example's price costs the customer."""
        return None if self.markup is None else price_with_markup(self.example, self.markup)
