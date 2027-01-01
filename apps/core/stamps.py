"""A stamp: what a page showed, in a few letters. The page sends it back with a save, so the save
can tell whether what the person saw is still so, and nobody confirms what they did not see."""

import hashlib
from decimal import Decimal

#: How many letters a stamp has: enough that two things a page can show never share one.
STAMP_LETTERS = 32


def stamp_of(shown):
    """What these words and figures say, in a few letters: a list or a tuple of plain values, or of
    such lists. Another word, another figure or another order is another stamp."""
    return hashlib.sha256(repr(_plain(shown)).encode()).hexdigest()[:STAMP_LETTERS]


def _plain(value):
    """A value as a stamp reads it. A figure always has two decimals, so 43000 as it was typed and
    43000.00 as it was saved are one; and a word of a list of choices is its plain word."""
    if isinstance(value, list | tuple):
        return [_plain(one) for one in value]
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value) if isinstance(value, str) else value
