"""Which names fit what a person types, for a box that offers names under it (docs/rules/names.md).

One rule for every such box. Each app says which names its own box offers, and in what order; here
each name only stays or goes. The box itself is NamesBox (apps/core/forms.py).
"""

import os.path

from apps.core.text import is_letter_or_digit, name_key

#: A typed word shorter than this is never read as a slip: too many others are one letter away.
SHORTEST_SLIP = 4


def names_that_fit(typed, names):
    """The names that fit what was typed, in the order they come (NAME-3); all of them when nothing
    was typed.

    A name fits when every typed word starts one of its words, in any order, whatever the capitals
    and the signs. Only when none does, those come that a small slip hides: one wrong letter in a
    word, or a space too many or too few. So a slip never brings other names beside the ones a
    person is looking for.
    """
    words = _words(typed)
    if not words:
        return list(names)
    read = [(name, *_places(name)) for name in names]
    return [name for name, text, places in read if _starts_words(words, text, places)] or [
        name for name, text, places in read if _nearly_starts_words(words, text, places)
    ]


def _words(typed):
    """What stands between the spaces and the signs of a typed text, all small, so o-ring and o ring
    look for the same names."""
    return "".join(char if is_letter_or_digit(char) else " " for char in name_key(typed)).split()


def _places(name):
    """A name as one text of letters and digits, and each place in it where a typed word may start,
    with the end of its word. A word starts after a space or a sign, and at a figure inside one, so
    benz finds Mercedes-Benz and 220 finds C220d. It ends at a space, so mercedesbenz finds it
    too."""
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
    return text, places


def _starts_words(words, text, places):
    return all(_starts_a_word(word, text, places) for word in words)


def _starts_a_word(typed, text, places):
    return any(text.startswith(typed, start) and start + len(typed) <= end for start, end in places)


def _nearly_starts_words(words, text, places):
    """Whether these words are this name but for a small slip: a space too many, like dash board,
    or for each of them one wrong letter or a space too few, like brakepad."""
    whole = "".join(words)
    return any(text.startswith(whole, start) for start, _end in places) or all(
        _starts_a_word(word, text, places) or _is_a_slip(word, text, places) for word in words
    )


def _is_a_slip(typed, text, places):
    """A short word is no slip, and a figure never is: 530d is another car than 520d."""
    if len(typed) < SHORTEST_SLIP or any(char.isdecimal() for char in typed):
        return False
    return any(_is_one_letter_off(typed, text[start:]) for start, _end in places)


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
