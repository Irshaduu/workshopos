"""A ready list of names, the same for every workshop, and what a box offers from it beside the
workshop's own names (docs/rules/names.md, NAME-1 to NAME-20).

The lists themselves are plain files of the apps that type such a name: the parts in
apps/inventory/ready_parts.py, the jobs and the concerns in apps/jobs/ready_names.py. Here stands
what they are made of, a name with the other words people say for it and its sides; which of its
names a typed text asks for, and in what order; and which of a text's words nobody knows, for the
mark Check spelling.
"""

import itertools
from dataclasses import dataclass
from typing import NamedTuple

from apps.core.names import (
    SLIPS,
    TOGETHER,
    WAYS,
    Name,
    fits,
    is_a_slip,
    read,
    start_together,
    starts_a_word,
    words_in,
)
from apps.core.text import name_key

#: The most names that such a box shows (NAME-1).
MOST_NAMES = 8

#: The sides of a part, two by two, in the order that a name has them (NAME-16). A part has one of
#: each two at most: nothing is front and rear.
ENDS = ("front", "rear")
HANDS = ("left", "right")
LEVELS = ("upper", "lower")
FACES = ("inner", "outer")
CORNERS = (*ENDS, *HANDS)
SIDES = (*ENDS, *HANDS, *LEVELS, *FACES)
#: What people also type for a side. Only the whole word counts, so a b is never read as back.
ALSO_SIDES = {
    "frt": "front",
    "back": "rear",
    "rr": "rear",
    "lh": "left",
    "lhs": "left",
    "rh": "right",
    "rhs": "right",
    "top": "upper",
    "bottom": "lower",
    "inside": "inner",
    "outside": "outer",
}
SIDE_WORDS = frozenset([*SIDES, *ALSO_SIDES])


# ---------------------------------------------------------------------------------------
# What a list is made of (NAME-15, NAME-16, NAME-18)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReadyName:
    """A name on a ready list, as a bill prints it. The other names people say for it only find it
    (NAME-15). Its `sides` are those that a person may type with it, so it is on the list once, and
    not once for each side (NAME-16). A job made from a part has its `work` after the part's name,
    and the other words people type for that work (NAME-18)."""

    name: str
    also: tuple[str, ...] = ()
    sides: tuple[str, ...] = ()
    work: str = ""
    work_words: str = ""

    def with_sides(self, sides=()):
        """The whole name: its sides first, then the name with no capital of its own, but for one
        like that of ABS."""
        name = self.name
        if sides:
            name = " ".join([*sides, no_capital(name)])
            name = name[0].upper() + name[1:]
        return f"{name} {self.work}".rstrip()


def no_capital(name):
    """A name as it stands inside a line, with no capital at its start, but for one like ABS."""
    return name[0].lower() + name[1:] if name[1:2].islower() else name


def ready(name, *also, sides=()):
    """One line of a ready list."""
    return ReadyName(name, also, sides)


class Text(NamedTuple):
    """A text that a ready name is found by: its own name or another one for it, and the words for
    what is done to it."""

    one: ReadyName
    also: str
    name: Name
    work: Name


class ReadyList:
    """The names that every workshop is offered from its first day, in the order they are offered:
    the `usual` ones, which most visits need, then the others."""

    def __init__(self, usual, others):
        self.names = (*usual, *others)
        self.usual = frozenset(usual)
        self.texts = [
            Text(one, also, read(also or one.name), read(f"{one.work} {one.work_words}"))
            for one in self.names
            for also in ("", *one.also)
        ]
        #: The words for what is done to a part. Nearly every job has one, so it says the least.
        self.work_words = words_of(
            {text for one in self.names for text in (one.work, one.work_words)}
        )
        #: Every word in the list, so none of these is a wrong one (NAME-20).
        self.words = self.work_words | words_of(
            text for one in self.names for text in (one.name, *one.also)
        )
        self._by_key = {name_key(one.with_sides()): one for one in self.names}

    def spelling(self, name):
        """A name that a workshop typed, as this list spells it, with its sides, whatever the
        capitals it was typed in (NAME-4). One that is not on the list stays as it is, but for a
        capital at its start when it has none at all."""
        words = name.split()
        for at in range(len(words)):
            sides = [name_key(word) for word in words[:at]]
            if not set(sides) <= set(SIDES):
                break
            one = self._by_key.get(name_key(" ".join(words[at:])))
            if one and set(sides) <= set(one.sides):
                return one.with_sides(sides)
        return name[:1].upper() + name[1:] if name.islower() else name

    def names_of(self, name):
        """Every name that people say for the thing with this one, its own first (NAME-15). A name
        that is not on the list, or has a side, is alone."""
        one = self._by_key.get(name_key(name))
        return (one.with_sides(), *one.also) if one else (name,)


# ---------------------------------------------------------------------------------------
# What a box offers (NAME-1, NAME-3)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NameOffered:
    """A name as its box shows it, and the other name for it that was typed, when that found it."""

    name: str
    also: str = ""


def names_offered(typed, used, ready_list, ways=WAYS):
    """The names that fit what was typed, MOST_NAMES at most; none while nothing is (NAME-22).

    The ones that the workshop `used` come first, in the order they come, which is the most used
    first. Then those of the ready list, the nearest first (_how_near). `ways` are those in which a
    name may fit here (apps/core/names.py)."""
    words = words_in(typed)
    if not words:
        return []
    for way in ways:
        own = _own_names(words, used, ready_list, way)
        others = _ready_names(words, ready_list, way)
        if own or others:
            return _the_first([*_in_order(own), *_in_order(others)])
    return []


def _in_order(found):
    return [offered for _place, offered in sorted(found, key=lambda pair: pair[0])]


def _the_first(offered):
    """The first MOST_NAMES of them, each name once, whatever its capitals (NAME-4)."""
    found = {}
    for one in offered:
        found.setdefault(name_key(one.name), one)
        if len(found) == MOST_NAMES:
            break
    return list(found.values())


def _own_names(words, used, ready_list, way):
    """The workshop's own names that fit, each with its place in the order: those last that have a
    typed word only as what is done to a part, like the r of replacement."""
    found = []
    for name in used:
        own = read(name)
        if fits(words, own, way):
            last = any(_only_says_the_work(word, own, ready_list.work_words) for word in words)
            found.append((last, NameOffered(ready_list.spelling(name))))
    return found


def _only_says_the_work(typed, name, work_words):
    found = [word for word in name.words if word.startswith(typed)]
    return bool(found) and work_words.issuperset(found)


def _ready_names(words, ready_list, way):
    """The ready list's names that fit, each with its place in the order. A name has the sides that
    were typed, before it or after it, and it comes twice when a word may mean two of them, like the
    r of wheel bearing r."""
    found = []
    for text in ready_list.texts:
        fit = _fit_together(words, text) if way == TOGETHER else _fit(words, text, way)
        if fit is not None:
            place = _how_near(fit, text, ready_list)
            found += [
                (place, NameOffered(text.one.with_sides(chosen), text.also))
                for chosen in _each_choice(fit.sides)
            ]
    return found


class _Fit(NamedTuple):
    """How typed words fit a ready name: those that are of its name, the sides that each other one
    may mean, and whether one of them is only what is done to it."""

    of_the_name: list
    sides: list
    only_work: bool


#: What a typed word is of a ready name, when it is not one of its sides.
NAME, WORK = "name", "work"


def _fit(words, text, way):
    """How these words fit a ready name, each by itself; None as soon as one does not. Sides alone
    ask for the usual parts that have them, once they are typed in full: an f still asks for a
    fuse."""
    meant = []
    for word in words:
        what = _meaning(word, text, starts_a_word)
        if not what and way == SLIPS:
            what = _meaning(word, text, is_a_slip)
        if not what:
            return None
        meant.append((word, what))
    sides = [what for _word, what in meant if what not in (NAME, WORK)]
    if len(sides) == len(words) and not SIDE_WORDS.issuperset(words):
        return None
    return _Fit(
        of_the_name=[word for word, what in meant if what == NAME],
        sides=sides,
        only_work=any(what == WORK for _word, what in meant),
    )


def _meaning(word, text, meets):
    """What a typed word is of a ready name: NAME, WORK, or the sides it may mean, none when it is
    nothing of it."""
    if meets(word, text.name):
        return NAME
    if meets(word, text.work):
        return WORK
    return [
        side for side in text.one.sides if meets(word, read(side)) or ALSO_SIDES.get(word) == side
    ]


def _fit_together(words, text):
    """How these words fit a ready name with a space too many in it, like front dash board."""
    sides = [ALSO_SIDES.get(word, word) for word in words if word in SIDE_WORDS]
    rest = [word for word in words if word not in SIDE_WORDS]
    if not set(sides) <= set(text.one.sides) or not start_together(rest, text.name):
        return None
    return _Fit(of_the_name=rest, sides=[[side] for side in sides], only_work=False)


def _how_near(fit, text, ready_list):
    """The place of a ready name among those that fit; names with one place keep the list's order.
    First a usual one that starts with what was typed of its name, or has it as a word, so oil asks
    for engine oil; then one whose name, or other name, is typed in full; then one that starts with
    it; and last those found only by another name. One that has a typed word only as what is done to
    it comes after them all: nearly every job ends in replacement, and who types an r wants a
    radiator."""
    first = fit.of_the_name[0] if fit.of_the_name else ""
    starts = text.name.text.startswith(first)
    usual = text.one in ready_list.usual and not text.also and (starts or first in text.name.words)
    in_full = "".join(fit.of_the_name) == text.name.text
    return (fit.only_work, not usual, not in_full, bool(text.also), not (usual or starts))


def _each_choice(sides):
    """Every way to take one side for each word, in the order a name has them, and never both of
    two, like front and rear. A word typed again says nothing new: without that, a row of r's would
    have a choice for each, twice as many with every one."""
    for chosen in itertools.product(*dict.fromkeys(map(tuple, sides))):
        if not any(set(pair) <= set(chosen) for pair in (ENDS, HANDS, LEVELS, FACES)):
            yield [side for side in SIDES if side in chosen]


# ---------------------------------------------------------------------------------------
# A word that nobody knows (NAME-20)
# ---------------------------------------------------------------------------------------


#: The endings of a plural, each with what stands there in its plain form: batteries is battery.
PLURALS = (("s", ""), ("es", ""), ("ies", "y"))
#: Those of a word's other forms, the same way: leaks, leaked and leaking are leak, and removing is
#: remove.
ENDINGS = (
    *PLURALS,
    ("ed", ""),
    ("d", ""),
    ("ing", ""),
    ("ing", "e"),
    ("ly", ""),
)


def words_of(texts):
    """Every word of these texts, as words_not_known() compares them."""
    return frozenset(itertools.chain.from_iterable(map(words_in, texts)))


def words_not_known(text, known):
    """The words of a name that are none of the `known` ones, each in small letters. A single letter
    and a word with a figure in it, like O ring's O and 5W30, are never a wrong word, nor is one in
    another script, like Malayalam: nobody here can tell."""
    return [
        word
        for word in words_in(text)
        if len(word) > 1 and word.isascii() and word.isalpha() and not _is_known(word, known)
    ]


def _is_known(word, known):
    return word in known or any(
        word.endswith(ending) and word.removesuffix(ending) + plain in known
        for ending, plain in ENDINGS
    )
