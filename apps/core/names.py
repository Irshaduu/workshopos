"""Which names fit what a person types, for a box that offers names under it (docs/rules/names.md).

One rule for every such box. Each app says which names its own box offers, and in what order; here
each name only stays or goes. The box itself is NamesBox (apps/core/forms.py). A box with too many
names to show, like a job's, takes them from a ready list and from what its workshop typed
(apps/core/ready_names.py, apps/core/used_names.py), and a name fits there by the same rule.
"""

import os.path
from functools import lru_cache
from typing import NamedTuple

from apps.core.text import is_letter_or_digit, name_key

#: A typed word shorter than this is never read as a slip: too many others are one letter away.
SHORTEST_SLIP = 4

#: The three ways a name may fit, tried one after the other, each only when the one before it found
#: nothing (NAME-3, NAME-17): every typed word starts a word of it; the words do so only together,
#: with a space too many, like dash board; or each of them does but for a slip.
EACH, TOGETHER, SLIPS = WAYS = range(3)


def names_that_fit(typed, names):
    """The names that fit what was typed, in the order they come (NAME-3); all of them when nothing
    was typed.

    A name fits when every typed word starts one of its words, in any order, whatever the capitals
    and the signs. Only when none does, those come that a small slip hides: a space too many or too
    few, or one wrong letter in a word. So a slip never brings other names beside the ones a person
    is looking for.
    """
    words = words_in(typed)
    names = list(names)
    if not words:
        return names
    for way in WAYS:
        if found := [name for name in names if fits(words, read(name), way)]:
            return found
    return []


class Name(NamedTuple):
    """A name as typed words are compared with it: its letters and digits with no space, its words,
    and each place where a typed word may start, with the end of its word."""

    text: str
    words: tuple
    places: tuple


@lru_cache(maxsize=10_000)
def read(name):
    """A name, to compare typed words with. A word starts after a space or a sign, and at a figure
    inside one, so benz finds Mercedes-Benz and 220 finds C220d. It ends at a space, so mercedesbenz
    finds it too. What was read is kept, because the same names are read again at each key."""
    text, places = "", []
    for word in name_key(name).split():
        starts, before = [], ""
        for char in word:
            if not is_letter_or_digit(char):
                before = ""
                continue
            if not before or (char.isdecimal() and not before.isdecimal()):
                starts.append(len(text))
            text, before = text + char, char
        places += [(start, len(text)) for start in starts]
    return Name(text, tuple(words_in(name)), tuple(places))


def words_in(typed):
    """What stands between the spaces and the signs of a text, all small, so o-ring and o ring look
    for the same names."""
    return "".join(char if is_letter_or_digit(char) else " " for char in name_key(typed)).split()


def fits(words, name, way):
    """Whether typed words fit a name in one of the three WAYS."""
    if way == TOGETHER:
        return start_together(words, name)
    return all(
        starts_a_word(word, name) or (way == SLIPS and is_a_slip(word, name)) for word in words
    )


def starts_a_word(typed, name):
    return any(
        name.text.startswith(typed, start) and start + len(typed) <= end
        for start, end in name.places
    )


def start_together(words, name):
    """Whether these words are one word of a name, or more, typed with a space too many."""
    return len(words) > 1 and any(
        name.text.startswith("".join(words), start) for start, _end in name.places
    )


def is_a_slip(typed, name):
    """Whether a typed word starts a word of this name but for a space too few, like brakepad or
    wd40, or one wrong letter, or is the plural of one, like bushes. A short word has no wrong
    letter, and a figure never is one: 530d is another car than 520d."""
    if any(name.text.startswith(typed, start) for start, _end in name.places):
        return True
    if len(typed) < SHORTEST_SLIP or any(char.isdecimal() for char in typed):
        return False
    return any(
        _is_one_letter_off(typed, name.text[start:])
        for start, _end in name.places
        # With one slip, one of its first two letters is still one of theirs: most names stop here.
        if typed[0] in name.text[start : start + 2] or typed[1] in name.text[start : start + 2]
    ) or (typed.endswith("es") and starts_a_word(typed[:-2], name))


def _is_one_letter_off(typed, text):
    """Whether a text starts with what was typed, but for one letter at most: one too many, one
    missing, another one, or two that changed places."""
    same = len(os.path.commonprefix([typed, text]))
    typed, text = typed[same:], text[same:]
    return (
        text.startswith(typed[1:])
        or text[1:].startswith((typed, typed[1:]))
        or (text[:2] == typed[1::-1] and text[2:].startswith(typed[2:]))
    )
