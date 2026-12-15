"""Tidying what a person typed, for every app that keeps a name."""

import unicodedata

#: The two joiners that Malayalam and other Indian scripts put between letters. Nobody
#: sees them, and the letters need them.
JOINERS = "\u200c\u200d"


def drop_unseen(typed):
    """What nobody can see goes: control characters, and the marks a chat app or a web page
    puts around copied text, like a zero-width space or one that turns the writing's
    direction. Spaces of every kind stay for tidy_spaces(), and so do the two joiners.
    Not every mark that draws nothing: only the ones copied text carries by itself."""
    return "".join(
        letter for letter in typed if letter.isprintable() or letter.isspace() or letter in JOINERS
    )


def kept_as_typed(typed):
    """What a person typed, kept as it is: only what nobody can see goes, its spaces are
    tidied, and a joiner at an end, where it joins nothing, goes too. A letter that can be stored
    as one character or as two, like an accented one or a Malayalam vowel sign, is kept as one
    (Unicode's NFC), so two names that look the same are the same."""
    plain = tidy_spaces(tidy_spaces(drop_unseen(typed)).strip(JOINERS))
    return unicodedata.normalize("NFC", plain)


def name_key(name):
    """What two names share when a person would read them as one name: capitals, spaces,
    the marks copied text carries and the form its letters are stored in never matter.
    Only to compare names, never to save or show one."""
    plain = kept_as_typed(name).translate({ord(joiner): None for joiner in JOINERS})
    return unicodedata.normalize("NFKC", plain).casefold()


def tidy_spaces(typed):
    """Spaces at the ends and double spaces go, so a second copy cannot hide behind them."""
    return " ".join(typed.split())


def tidy_name(typed):
    """A name as it is saved (STAFF-6).

    A name typed with no capitals gets one at the start of each word. A name typed with
    its own capitals keeps them, and only its first letter is raised, so "anil KP" is
    "Anil KP" and "Mohammed bin Salim" stays. No capital is ever made small, so whatever
    is typed can be kept.
    """
    name = tidy_spaces(typed)
    return name.title() if name.islower() else name[:1].upper() + name[1:]
