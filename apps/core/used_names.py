"""The names that a workshop types itself, and the words in them, asked of its own rows
(docs/rules/names.md, NAME-2 to NAME-6, NAME-20).

Nothing is stored, so a name that was put right, or whose job card was cancelled, counts no more at
once. Each app hands over its own rows, which say whose they are and which of them count. Measured
with 93,000 job lines on the laptop: names_used() took 240 ms, and words_used() 60 to 150. That is
many years of a workshop with 30 cars a month; look at both again when one has so many.
"""

import re
from datetime import timedelta

from django.db.models import Count, F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.ready_names import words_not_known

#: On how many rows a name stands before it is offered, and a word before it is known. A slip, or a
#: sentence about one car, is typed once, so nobody else is offered it (NAME-2).
TWICE = 2
#: The names used most in this time come first (NAME-3).
LATELY = timedelta(days=365)
#: A phone number, however it is grouped, or a plate, with its spaces, dashes, dots and slashes: one
#: like KL 07 AB 1234, DL 3C AB 1234 or the older KL 7 1234, or one of the Bharat series, like
#: 22 BH 1234 AA. A name with one is about one person, so it is never offered, however often it was
#: typed (NAME-6). A tyre's size has fewer figures than a phone number.
ABOUT_SOMEONE = re.compile(
    r"""
    (?:\d[ .-]?){10} | \d{7}
    | \b [a-z]{2} [ ./-]? \d{1,2} [ ./-]? (?:[a-z][ ./-]?){0,3} \d{4} \b
    | \b \d{2} [ ./-]? bh [ ./-]? \d{4} [ ./-]? [a-z]{1,2} \b
    """,
    re.IGNORECASE | re.VERBOSE,
)
#: The most words one page asks about. A page with more is typed in a language of its own, where a
#: mark on every row would say nothing.
MOST_WORDS = 50


def names_used(rows, name, day):
    """The names on two of these rows or more, the most used in the last 12 months first. A name is
    one whatever its capitals (NAME-4), and comes in those it has most often. `name` is the column
    it stands in, and `day` the one with its row's day."""
    rows = rows.order_by().annotate(key=Lower(name))
    twice = rows.values("key").annotate(times=Count("pk")).filter(times__gte=TWICE).values("key")
    lately = Q(**{f"{day}__gte": timezone.localdate() - LATELY})
    typed = (
        rows.filter(key__in=twice)
        .values("key", typed=F(name))
        .annotate(times=Count("pk"), lately=Count("pk", filter=lately))
        .order_by("-times", "typed")
    )
    used = {}
    for one in typed:
        # The first of each key has its usual capitals, and the others add up with it.
        as_typed, before, times = used.get(one["key"], (one["typed"], 0, 0))
        used[one["key"]] = (as_typed, before + one["lately"], times + one["times"])
    return [
        as_typed
        for as_typed, _lately, _times in sorted(
            used.values(), key=lambda name: (-name[1], -name[2], name[0])
        )
        if not ABOUT_SOMEONE.search(as_typed)
    ]


def names_to_check(names, known, rows, name):
    """Which of these names have a word that nobody knows: none of the `known` ones, and not on two
    of this workshop's rows either (NAME-20). One question to the database however many names there
    are, and none when every word is known."""
    not_known = {one: words_not_known(one, known) for one in names}
    asked = sorted({word for words in not_known.values() for word in words})[:MOST_WORDS]
    wrong = set(asked) - words_used(rows, name, asked)
    return {one for one, words in not_known.items() if wrong.intersection(words)}


def words_used(rows, name, words):
    """Which of these words stand on two of these rows or more. Each is a whole word of plain small
    letters, as words_not_known() gives it, so it is safe in a pattern."""
    if not words:
        return set()
    column = f"{name}__iregex"
    counts = rows.filter(**{column: rf"\m({'|'.join(words)})\M"}).aggregate(
        **{
            f"rows_{number}": Count("pk", filter=Q(**{column: rf"\m{word}\M"}))
            for number, word in enumerate(words)
        }
    )
    return {word for number, word in enumerate(words) if counts[f"rows_{number}"] >= TWICE}
