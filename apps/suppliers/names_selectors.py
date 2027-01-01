"""Reads for suppliers: the names that a part's box offers as it is typed, and whether a part has a
word that nobody knows (docs/rules/names.md)."""

from apps.core.ready_names import SIDE_WORDS, names_offered
from apps.core.used_names import names_to_check, names_used
from apps.inventory.known_words import PLAIN_WORDS
from apps.inventory.ready_parts import READY_PARTS
from apps.suppliers.models import ShopPart

#: The words that no part is marked for (NAME-20).
WORDS_KNOWN = READY_PARTS.words | PLAIN_WORDS | SIDE_WORDS


def parts_offered(workshop, typed):
    """The part names that fit what was typed: those this workshop bought twice, then the ready
    list's (NAME-2, NAME-3)."""
    return names_offered(typed, names_used(_bought(workshop), "name", "ordered_on"), READY_PARTS)


def part_to_check(workshop, name):
    """Whether a part's name has a word that nobody knows, for its mark, Check spelling
    (NAME-20)."""
    return bool(names_to_check([name], WORDS_KNOWN, _bought(workshop), "name"))


def _bought(workshop):
    # not for_branch: a part has one name in the whole workshop, wherever it was bought (NAME-5).
    return ShopPart.objects.for_workshop(workshop)
