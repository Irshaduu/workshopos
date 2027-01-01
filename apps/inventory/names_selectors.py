"""Reads for inventory: what the Category box of a product's card offers as it is typed
(docs/rules/names.md, NAME-25 to NAME-27).

A category is a record that its products share, so a second one for the same thing splits the Stock
list. That is why the workshop's own come first, and why a ready name for a thing that it has a
category for already is never offered as a new one.
"""

from dataclasses import dataclass

from apps.core.names import SLIPS, WAYS, names_that_fit
from apps.core.ready_names import PLURALS, names_offered, no_capital
from apps.core.text import kept_as_typed, letters_and_digits, name_key
from apps.inventory.ready_parts import READY_CATEGORIES
from apps.inventory.selectors import categories_with_products, category_named

#: The ready names fill the list up to this many, so its last row, that a word is new, still shows
#: above a phone's keyboard (NAME-26). The workshop's own all show, however many they are.
NAMES_WITH_READY_ONES = 4


@dataclass(frozen=True)
class CategoryOffered:
    """One row of the list."""

    name: str
    #: The other name for it that was typed, when that found it (NAME-15).
    also: str = ""
    #: No category a person can see has this name yet, so a tap on it makes one.
    is_new: bool = False
    #: It is the word in the box itself, which says that it is new (NAME-26).
    is_typed: bool = False


@dataclass(frozen=True)
class CategoriesOffered:
    """The rows of the list, in their order, and what a screen reader hears of them."""

    rows: list[CategoryOffered]

    @property
    def there(self):
        return [row for row in self.rows if not row.is_new]

    @property
    def ready(self):
        return [row for row in self.rows if row.is_new and not row.is_typed]

    @property
    def typed(self):
        return next((row for row in self.rows if row.is_typed), None)


def categories_offered(workshop, typed):
    """What the box offers for what was typed.

    First the workshop's own categories that fit, from A to Z, or all of them while nothing is typed
    (NAME-25). While the word typed is no category yet, as the save would read it (STOCK-2), then
    the ready part names that fit, each of which would be a new one too (NAME-27), and last the word
    itself (NAME-26); one that is a ready name says so in that name's place."""
    there = list(categories_with_products(workshop))
    names = [category.name for category in there]
    name = kept_as_typed(typed)
    fit = names_that_fit(name, names)
    by_another_name, new = _ready_names(name, names, fit)
    rows = [*map(CategoryOffered, fit), *by_another_name]
    if name and category_named(workshop, name) not in there:
        rows += new[: max(0, NAMES_WITH_READY_ONES - len(rows))]
        if not any(row.is_typed for row in rows):
            rows.append(CategoryOffered(name, is_new=True, is_typed=True))
    return CategoriesOffered(rows)


def _ready_names(typed, names, fit):
    """What the ready part names that fit bring, in two lists. First those of the workshop's own
    `names` that are another name for such a thing, so cabin finds its AC filter; then the ready
    names of things that it has no category for. `fit` are its own that are in the list already. A
    slip asks for a ready name only when it found none of those, because one of them is most likely
    what was meant (NAME-17)."""
    own = {form: name for name in names for form in _forms(name)}
    found, new = {}, []
    for one in names_offered(typed, [], READY_CATEGORIES, WAYS[:SLIPS] if fit else WAYS):
        keys = map(letters_and_digits, READY_CATEGORIES.names_of(one.name))
        mine = next((own[key] for key in keys if key in own), None)
        if mine is None:
            is_typed = name_key(one.name) == name_key(typed)
            new.append(CategoryOffered(one.name, one.also, is_new=True, is_typed=is_typed))
        elif mine not in fit:
            found.setdefault(mine, CategoryOffered(mine, one.also or no_capital(one.name)))
    return list(found.values()), new


def _forms(name):
    """A category's letters and digits, and those of its plain form when it may be a plural, so a
    workshop's Brake pads is the ready list's Brake pad."""
    key = letters_and_digits(name)
    plain = [key.removesuffix(end) + instead for end, instead in PLURALS if key.endswith(end)]
    return [key, *plain]
