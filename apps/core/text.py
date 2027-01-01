"""Tidying what a person typed, for every app that keeps a name or gives a file one."""

import re
import unicodedata

#: The two joiners that Malayalam and other Indian scripts put between letters. Nobody
#: sees them, and the letters need them.
JOINERS = "\u200c\u200d"

#: What may reach a file's name: letters, digits, spaces and dashes, so no app refuses the file
#: and no device renames it (PRINT-4, v1's safe_filename).
NOT_IN_A_FILE_NAME = re.compile(r"[^A-Za-z0-9 \-]")
#: A file's longest name: room for any car or shop and what follows it, and short enough that no
#: device cuts it (PRINT-4).
FILE_NAME_LENGTH = 120
#: Every dash a person may type or paste, read as the plain one, so Mercedes–Benz keeps its dash.
DASHES = dict.fromkeys(range(0x2010, 0x2016), "-") | {0x2212: "-"}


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


def letters_and_digits(text):
    """Only the letters of a text and its digits, all small, so 5W30, "5w 30" and 5W-30 are one: a
    person means one thing by them, and each bill prints its own (STOCK-3, STOCK-53). Only to
    compare, never to save or show; empty for a text with neither."""
    return "".join(char for char in name_key(text) if is_letter_or_digit(char))


def is_letter_or_digit(char):
    """Whether this is a letter or a digit, or a sign that belongs to a letter, as a Malayalam vowel
    does."""
    return unicodedata.category(char)[0] in "LMN"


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


def file_word(text):
    """Text as a file's name may hold it: an accent dropped from its letter, so Škoda reads
    Skoda; anything else but letters, digits, spaces and dashes taken out, not replaced, so A/4
    reads A4; and its spaces tidied (PRINT-4)."""
    plain = unicodedata.normalize("NFKD", str(text or "")).translate(DASHES)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return tidy_spaces(NOT_IN_A_FILE_NAME.sub("", tidy_spaces(plain)))


def named_file(words, ending):
    """A file's name, with no ".pdf": what it is about, in words people typed, like a car or a
    shop, then an ending that says which one, like a bill's number or a statement's days. A word
    that is missing is left out. The ending is never cut: the words are cut to fit (PRINT-4,
    SHOP-74). Empty when nothing is left."""
    start = " ".join(word for word in map(file_word, words) if word)
    ending = file_word(ending)
    if not ending:
        return start[:FILE_NAME_LENGTH].strip()
    start = start[: FILE_NAME_LENGTH - len(ending) - 1].strip()
    return f"{start} {ending}" if start else ending
