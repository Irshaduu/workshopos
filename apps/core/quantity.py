"""A quantity: how many of a thing, or how much of it, like 4 filters or 6.5 litres. Here are the
size every quantity's column has, the one strict box a quantity is typed in, and how it is written
on a screen (SHOP-21, STOCK-4). A tool with no business rule, for apps on every floor."""

import re
from decimal import Decimal

from django import forms
from django.core.validators import MinValueValidator
from django.utils.formats import number_format
from django.utils.translation import gettext_lazy as _

from apps.core.numbers import typed_number

#: A quantity holds up to 999999.99, v1's most, so 6.5 litres can be typed (SHOP-21).
QUANTITY_DIGITS = 8
QUANTITY_PLACES = 2
SMALLEST_QUANTITY = Decimal("0.01")
#: The zeros some bills print after a quantity's second decimal, as in 16.000 Ltr.
PRINTED_ZEROS = re.compile(r"(?<=\.[0-9]{2})0+$")

QUANTITY_ABOVE_ZERO = _("Type a quantity above zero.")
QUANTITY_BELOW_ZERO = _("A quantity cannot be below zero.")
QUANTITY_TOO_LONG = _("A quantity has at most 6 digits before the point and 2 after.")


class QuantityFormField(forms.DecimalField):
    """The box for a quantity (SHOP-21): a text box with a number keypad, read as a money box is,
    and with the zeros a bill prints after its second decimal: 16.000 is 16. A true third decimal is
    refused, never rounded (ADR-0047). With `allow_zero` it takes 0 too, as a count of an empty
    shelf does (STOCK-9)."""

    widget = forms.TextInput(attrs={"inputmode": "decimal"})
    default_error_messages = {
        "required": _("Type a quantity."),
        "invalid": _("Type the quantity in numbers, like 4 or 6.5."),
        "max_digits": QUANTITY_TOO_LONG,
        "max_whole_digits": QUANTITY_TOO_LONG,
        "max_decimal_places": QUANTITY_TOO_LONG,
    }

    def __init__(self, *, allow_zero=False, **kwargs):
        super().__init__(max_digits=QUANTITY_DIGITS, decimal_places=QUANTITY_PLACES, **kwargs)
        lowest, words = SMALLEST_QUANTITY, QUANTITY_ABOVE_ZERO
        if allow_zero:
            lowest, words = Decimal("0"), QUANTITY_BELOW_ZERO
        self.validators.append(MinValueValidator(lowest, words))

    def to_python(self, value):
        if isinstance(value, str) and (value := value.strip()):
            value = PRINTED_ZEROS.sub("", typed_number(value, self))
        return super().to_python(value)

    def prepare_value(self, value):
        """A saved quantity ready to type over: 4.00 shows as 4, and 6.50 as 6.5. What a person
        typed stays as it was."""
        if not isinstance(value, Decimal | int):
            return value
        return f"{Decimal(value).normalize():f}"


def quantity_words(quantity):
    """A quantity as people write it, with no empty decimals: 4, 6.5, and 1,000 as every number
    is grouped (docs/DESIGN.md)."""
    return number_format(quantity.normalize(), force_grouping=True)
