"""How a number a person types is read, the same in every box: a money box, a quantity's, a
mileage's and a markup's (ADR-0047). A tool with no business rule, for apps on every floor."""

import re

from django.core.exceptions import ValidationError

#: The whole part of a number, to stand inside brackets: its digits, with a comma only where a bill
#: prints one, before the last three, and before them at each two, as India writes (1,47,500), or at
#: each three (147,500). Three digits after the last comma are what makes one safe: 2,95 may mean
#: 2.95, so it is refused. So is 0,500, a slip for half a kilo: no grouped number starts with 0.
#: The digits are 0 to 9 only, because Python reads those of other scripts too.
DIGITS = r"[0-9]+|[1-9][0-9]?(?:,[0-9]{2})+,[0-9]{3}|[1-9][0-9]{0,2}(?:,[0-9]{3})+"

#: What a person may type: those digits, one point, and a minus so a negative gets its own words.
#: Python reads more than this, like "2_95" as 295 and "1e3" as 1000: the same slip as a comma in
#: the wrong place. Each part starts with a sign of its own, so a very long line is read once and
#: refused at once.
TYPED_NUMBER = re.compile(rf"-?(?:(?:{DIGITS})(?:\.[0-9]*)?|\.[0-9]+)")


def typed_number(text, field):
    """What a person typed, as Python reads a number: with its commas gone. Anything that Python
    would read and a person would not is refused, in the words of the box or the column it is
    for."""
    if not TYPED_NUMBER.fullmatch(text):
        raise ValidationError(field.error_messages["invalid"], code="invalid")
    return text.replace(",", "")
