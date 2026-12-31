"""What a person typed from a shop's bill, and what its save has to ask (docs/rules/stock.md,
STOCK-11, STOCK-24, STOCK-36, STOCK-37 and STOCK-64).

A usual purchase is saved with no question at all. Any other says what it needs while it is typed,
each thing at its own place on the page: a bill that is here already, goods whose product was
counted since the bill's day, and what its total leaves to explain (purchase_foot.py). The page
asks ask_on_the_page() and read_bill(), and the service check_purchase(), under its locks. The three
stand on the same functions, twin_of(), _places() and foot_of(), so they always answer the same. It
only reads (ADR-0005).
"""

import datetime
import hashlib
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.days import short_day
from apps.core.periods import financial_year_days, financial_year_of
from apps.core.quantity import quantity_words
from apps.core.text import letters_and_digits
from apps.inventory.models import with_unit
from apps.inventory.selectors import (
    Placed,
    ShelfThen,
    counted_when,
    right_after,
    shelves_then,
    start_of,
)
from apps.suppliers.models import Purchase
from apps.suppliers.purchase_foot import BillFoot, foot_of
from apps.suppliers.purchase_money import ZERO, BillFigures, prices_for_one
from apps.suppliers.selectors import PURCHASES_NEWEST_FIRST, lines_of


@dataclass(frozen=True)
class TypedLine:
    """One line as it was typed: how many of which product, and the amount the bill prints. `key` is
    the key of a line that is saved already, None for a new one."""

    product: uuid.UUID
    quantity: Decimal
    amount: Decimal
    key: uuid.UUID | None = None


@dataclass(frozen=True)
class TypedPurchase:
    """What a person typed from a shop's bill (STOCK-19, STOCK-26). Its date and its total are None
    while they are still missing, as the page reads it.

    Under its products (STOCK-24): the charge and the discount as the bill prints them, 0 for none;
    the GST that a person typed, 0 when they said that the bill adds none, and None while the page
    works it out (STOCK-59); and the amount that was ticked as parts for a car, 0 for none."""

    bill_date: datetime.date | None
    total: Decimal | None
    lines: tuple[TypedLine, ...]
    bill_number: str = ""
    charge: Decimal = ZERO
    discount: Decimal = ZERO
    gst: Decimal | None = None
    car_parts: Decimal = ZERO

    @property
    def lines_sum(self):
        return sum((line.amount for line in self.lines), ZERO)

    @property
    def goods(self):
        """How many of each product it has, by the product's key: two lines of one oil together."""
        found = defaultdict(Decimal)
        for line in self.lines:
            found[line.product] += line.quantity
        return found


def typed_as(purchase, lines):
    """A saved purchase as a person would type it, so it compares with what was typed, and says the
    figures it keeps. Its GST is one that a person typed only where the page would now work out
    another one (as_it_counts())."""
    typed = TypedPurchase(
        bill_date=purchase.bill_date,
        total=purchase.bill_total,
        lines=tuple(
            TypedLine(line.product.pk, line.quantity, line.amount, line.pk) for line in lines
        ),
        bill_number=purchase.bill_number,
        charge=purchase.other_charge,
        discount=purchase.discount,
        gst=purchase.gst,
        car_parts=purchase.figures.car_parts,
    )
    return as_it_counts(purchase.workshop, purchase.branch, purchase.shop, typed, purchase)


def as_it_counts(workshop, branch, shop, typed, purchase=None):
    """The same bill with only what counts of it, so two that are one bill compare as one: its GST
    is left to the page when a person typed the very one that the page works out, and a tick on
    parts for a car goes when it is for another amount than is left, because it only waits
    (STOCK-37). While something is left, nothing of it goes."""
    if typed.gst is None and not typed.car_parts:
        return typed
    foot = foot_of(workshop, branch, shop, typed, purchase)
    gst = None if typed.gst == foot.own.gst else typed.gst
    car_parts = typed.car_parts if foot.is_open or foot.has_car_parts else ZERO
    return replace(typed, gst=gst, car_parts=car_parts)


class Came(models.TextChoices):
    """Whether goods came before their product was last counted, or after it (STOCK-11): the answers
    to a CountQuestion, and the side of the count that saved goods stand on (ADR-0048). Goods that
    came before a count are in it, also when some were used by then."""

    BEFORE = "before", _("Yes, before it")
    AFTER = "after", _("No, after it")


@dataclass(frozen=True)
class Said:
    """What a person picked about a product's goods, "" for nothing and for an answer that stood
    there already, and which question it was picked under, so it never answers another one
    (STOCK-37)."""

    came: str
    about: str


@dataclass(frozen=True)
class Answers:
    """What a person answered on a purchase's page (STOCK-37): `another`, the key of the older bill
    that this one is said not to be, and `said`, what was picked about each product's goods, by its
    key. What the total leaves to explain is no answer but a figure of the bill (STOCK-24)."""

    another: uuid.UUID | None = None
    said: Mapping[uuid.UUID, Said] = field(default_factory=dict)


NO_ANSWERS = Answers()


@dataclass(frozen=True)
class Twin:
    """An older purchase that may be the bill being typed (STOCK-36), with its lines: whether it has
    the same number, or the same date and total; and whether a person said that this is another bill
    than that one."""

    purchase: Purchase
    lines: list
    same_number: bool
    is_another: bool = False


def twin_of(workshop, branch, shop, typed, *, but=None, another=None):
    """The older purchase of this shop that may be the bill being typed, or None (STOCK-36): one
    with its number, in one financial year, or else one with its date and its total. Of several, the
    one with the same number, of those the one with the same date or total, then the newest. Two
    papers are compared, so their totals are those on the bills, whatever is owed for each
    (STOCK-24). With no date typed yet, the number is looked for in this financial year.

    `but` is the purchase being changed: it was asked about all it had when it came, so only what
    the change brings in is looked for, and it is never found itself. `another` is the key of the
    one a person said this is not.
    The numbers are compared here, because PostgreSQL has no letters_and_digits(): one query, of a
    year's bills of one shop, and two more for the one that is found."""
    year = financial_year_of(typed.bill_date or timezone.localdate())
    number, paper = letters_and_digits(typed.bill_number), (typed.bill_date, typed.total)
    if but is not None:
        had = (letters_and_digits(but.bill_number), financial_year_of(but.bill_date))
        if (number, year) == had:
            number = ""
        if paper == (but.bill_date, but.bill_total):
            paper = (None, None)
    if not number and None in paper:
        return None
    purchases = Purchase.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    of_the_year = purchases.filter(bill_date__range=financial_year_days(year))
    found, closest = None, ()
    for older in of_the_year.order_by(*PURCHASES_NEWEST_FIRST).only(
        "bill_number", "bill_date", "bill_total"
    ):
        same_number = bool(number) and letters_and_digits(older.bill_number) == number
        if not same_number and paper != (older.bill_date, older.bill_total):
            continue
        # Two older bills may have one number, and then a yes to the wrong one would let a copy of
        # the other through.
        same = older.bill_date == typed.bill_date, older.bill_total == typed.total
        if (same_number, *same) > closest:
            found, closest = older.pk, (same_number, *same)
    if found is None:
        return None
    purchase = purchases.select_related("typed_by").get(pk=found)
    lines = lines_of(workshop, branch, purchase)
    return Twin(purchase, lines, same_number=closest[0], is_another=found == another)


@dataclass(frozen=True)
class CountChoice:
    """One answer to a count's question: what it sends, its words, and what the shelf says after it,
    with the unit; `stays` when that is what it says now."""

    came: Came
    label: str
    shown_shelf: str
    stays: bool


@dataclass(frozen=True)
class CountQuestion:
    """Whether a product's goods on a bill came before it was last counted (STOCK-11): how `many`
    they are, its lines together, and its `shelf` without them.

    `stands` is the side of that count its saved goods stand on, while nothing on the bill speaks
    against it; "" for new goods, and when a new date says the other side (STOCK-64). `answer` is
    what holds now: what the person picked, or where the goods stand; "" while it is open. `about`
    says which question this is, in a few letters: that count, and how many goods when they are
    new. The bill's date is no part of it, because the answer is about the shelf."""

    many: Decimal
    shelf: ShelfThen
    about: str
    stands: str = ""
    answer: str = ""

    @property
    def product(self):
        return self.shelf.product

    @property
    def is_open(self):
        return not self.answer

    @property
    def is_one(self):
        """Whether its words speak of one: one litre, or one piece."""
        return self.many == 1

    @property
    def moves_goods(self):
        """Whether the person puts right where saved goods stand, with nothing else of the bill
        against it: a change of its own, which asks why (STOCK-28)."""
        return bool(self.stands and self.answer) and self.answer != self.stands

    @property
    def shown_day(self):
        return short_day(self.shelf.counted_on)

    @property
    def shown_counted(self):
        return with_unit(self.shelf.counted, self.product.unit)

    @property
    def shown_many(self):
        return quantity_words(self.many)

    @property
    def choices(self):
        """The two answers. In the count, the goods move no number; after it, they are added."""
        numbers = {Came.BEFORE: self.shelf.then, Came.AFTER: self.shelf.then + self.many}
        return [
            CountChoice(
                side,
                side.label,
                with_unit(number, self.product.unit),
                stays=number == self.shelf.now,
            )
            for side, number in numbers.items()
        ]


#: How many letters say what a question was about.
MARK_LETTERS = 16


def _mark(said):
    """What these words and figures say, in a few letters."""
    return hashlib.sha256("|".join(map(str, said)).encode()).hexdigest()[:MARK_LETTERS]


def _two_places(figure):
    return f"{figure:.2f}"


@dataclass(frozen=True)
class Questions:
    """All that a purchase has to ask, each at its own place on the page (STOCK-37): whether its
    bill is here already, whether its goods came before their product was counted, and at its foot
    what the total leaves to explain. A usual purchase has none of them."""

    twin: Twin | None = None
    counts: list = field(default_factory=list)
    foot: BillFoot | None = None

    @property
    def still_open(self):
        """How many of them have no answer yet. At 0 the purchase may be saved."""
        is_twin_open = self.twin is not None and not self.twin.is_another
        is_total_open = self.foot is not None and self.foot.is_open
        return is_twin_open + sum(one.is_open for one in self.counts) + is_total_open


@dataclass(frozen=True)
class PurchaseCheck:
    """What a save would do, worked out before it: its figures, None while its total leaves
    something to explain, the moment each line's goods take on the shelf, and all that has to be
    asked."""

    figures: BillFigures | None
    moments: list
    questions: Questions


def check_purchase(workshop, branch, shop, typed, answers=NO_ANSWERS, *, purchase=None, lines=()):
    """What a save of this purchase would do and has to ask (STOCK-37): the service asks it, for a
    new one and for a change, whose `purchase` and `lines` are the purchase as it is saved now."""
    foot = foot_of(workshop, branch, shop, typed, purchase)
    moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    twin = twin_of(workshop, branch, shop, typed, but=purchase, another=answers.another)
    return PurchaseCheck(foot.figures, moments, Questions(twin, counts, foot))


def moments_of(workshop, branch, typed, answers, purchase, lines):
    """The moment that each line's goods take on the shelf, as a save of this puts them there."""
    return _places(workshop, branch, typed, answers, purchase, lines)[0]


def answers_move_goods(workshop, branch, typed, answers, purchase, lines):
    """Whether an answer about a count says another thing of this purchase's saved goods than where
    they stand, so its change moves them (STOCK-64)."""
    _moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    return any(one.moves_goods for one in counts)


def ask_on_the_page(workshop, branch, shop, typed, answers=NO_ANSWERS, *, purchase=None, lines=()):
    """What check_purchase() asks over the total, for a bill that is still being typed: its date,
    its total or an amount may be missing, and a line needs only its product and how many. What the
    total leaves is read_bill()'s, because that needs the amounts."""
    _moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    twin = twin_of(workshop, branch, shop, typed, but=purchase, another=answers.another)
    return Questions(twin, counts)


# ---------------------------------------------------------------------------------------
# Where the goods of a bill stand among the counts (STOCK-11, STOCK-46, STOCK-64, ADR-0048)
# ---------------------------------------------------------------------------------------


def _places(workshop, branch, typed, answers, purchase, lines):
    """The moment each line's goods take on the shelf, and what the last count of each product asks
    about them. Nothing of either while the bill has no date.

    A product's goods stand together: at the start of the bill's day, or where the answer about
    their count puts them. Those saved already stay where they stand while neither the date nor that
    answer changes, so a change of an amount never moves them (STOCK-28)."""
    if typed.bill_date is None:
        return [], []
    there, counts = defaultdict(list), {}
    for line in lines:
        there[line.product.pk].append(line.movement)
    gone = [Placed(line.product.pk, line.quantity, line.movement.happened_at) for line in lines]
    shelves = shelves_then(workshop, branch, typed.goods, gone=gone)
    if purchase is not None and purchase.bill_date != typed.bill_date:
        counts = counted_when(workshop, branch, there)
    places, questions = {}, []
    for product, many in typed.goods.items():
        goods = _Goods(
            shelves[product],
            many,
            typed.bill_date,
            purchase,
            there[product],
            counts.get(product, ()),
        )
        question = goods.question(answers.said.get(product))
        if question is not None:
            questions.append(question)
        places[product] = goods.place(question.answer if question is not None else goods.side)
    return [places[line.product] for line in typed.lines], questions


@dataclass(frozen=True)
class _Goods:
    """The goods of one product on a bill, among the counts of it: its shelf without those that are
    saved already, how many the bill has now, its date, and for a change the purchase as it is
    saved, the stock movements of its goods, and once its date changes when the product was
    counted, every time."""

    shelf: ShelfThen
    many: Decimal
    day: datetime.date
    purchase: Purchase | None
    there: list
    counts: Sequence = ()

    @property
    def stood(self):
        """The moments that the saved goods stand at."""
        return [one.happened_at for one in self.there]

    @property
    def side(self):
        """The side of the last count that the saved goods stand on; "" for none saved, or when some
        of them stand on each side."""
        sides = {Came.BEFORE if self.shelf.holds(moment) else Came.AFTER for moment in self.stood}
        return sides.pop() if len(sides) == 1 else ""

    def question(self, said):
        """What the last count asks, with the answer that holds; None when it asks nothing. A count
        of the bill's day or later asks. With a later date one still does when saved goods stand
        before it (STOCK-64).

        `said` is what a person picked, None for nothing. Once they did, the question stays whatever
        they type then, open again when it is another one, so their word is never dropped in silence
        (STOCK-37). Only a no about another quantity needs no question at a later date, because that
        date says the same."""
        if self.shelf.counted_at is None:
            return None
        asks = self.shelf.is_counted_since(self.day)
        stands = self._stands(asks)
        # Another quantity of goods that are there asks nothing (STOCK-64).
        about = _about(self.shelf.counted_at, None if self.there else self.many)
        answer = _answer(said, about, stands)
        picked = said.came if said is not None else ""
        if picked and (asks or answer or picked == Came.BEFORE):
            is_asked = True
        elif asks:
            is_asked = stands != Came.BEFORE or self._may_have_come_after_it
        else:
            is_asked = self.side == Came.BEFORE or self._are_on_each_side
        return CountQuestion(self.many, self.shelf, about, stands, answer) if is_asked else None

    @property
    def _are_on_each_side(self):
        return bool(self.stood) and not self.side

    @property
    def _may_have_come_after_it(self):
        """Whether something is there to put right about goods that the last count has in it: a
        person was asked about it, because they were typed after it; or it found half of them or
        more missing, so they may have been typed before they came. Else nothing is shown of them,
        and an old purchase opens with no question."""
        if max(one.typed_at for one in self.there) >= self.shelf.counted_at:
            return True
        return self.shelf.missing * 2 >= sum(one.quantity for one in self.there)

    def _stands(self, asks):
        """The side the saved goods keep: the one they stand on, unless the date was changed since
        they were asked about and says the other one now. That a bill is dated on the day of a count
        or before it says nothing against goods that were in it."""
        if not self.stood:
            return ""
        same_as_before = asks == self.shelf.is_counted_since(self.purchase.bill_date)
        return self.side if same_as_before or (asks and self.side == Came.BEFORE) else ""

    def place(self, answer):
        """Where the goods stand once this is answered. Saved ones stay where they are while neither
        the date nor the answer changes, and more of the product join them there; and while the
        question is open, because nobody knows yet whether they move (STOCK-5)."""
        starts = start_of(self.day)
        if self.stood and not answer:
            return max(self.stood)
        if self.stood and answer == self.side:
            stands = max(self.stood)
            if self.day == self.purchase.bill_date:
                return stands
            if answer == Came.BEFORE and self._is_a_count_between(stands, starts):
                # The number stays, and so does what is known of an older count: a new date never
                # says of its own that goods were in it, or were not (STOCK-64).
                return stands
        if answer == Came.AFTER and self.shelf.is_counted_since(self.day):
            return right_after(self.shelf.counted_at)
        if answer == Came.BEFORE and not self.shelf.is_counted_since(self.day):
            # They were counted, though their bill is dated after that count.
            held = [moment for moment in self.stood if self.shelf.holds(moment)]
            return min(held, default=start_of(self.shelf.counted_on))
        return starts

    def _is_a_count_between(self, one, other):
        first, last = sorted((one, other))
        return any(first <= count < last for count in self.counts)


def _about(counted_at, many):
    """Which question a count asks, in a few letters: that count, and how many goods when they are
    new, None for goods that are there."""
    return _mark([counted_at.isoformat(), "" if many is None else _two_places(many)])


def _answer(said, about, stands):
    """The answer that holds: what a person picked under this very question, whatever date they
    typed since, or where the goods stand when nothing was picked. With something picked under
    another one the question is open again (STOCK-37)."""
    if said is None or not said.came:
        return stands
    return said.came if said.about == about else ""


def stands_as_answered(workshop, branch, lines, answers):
    """Whether the goods of these saved lines stand where these answers put them, so a send that
    comes twice is the same one (STOCK-29). Each is held against the count it was about, because
    someone may have counted since. One query, and none when nothing was answered."""
    asked = defaultdict(list)
    for line in lines:
        if (one := answers.said.get(line.product.pk)) is not None and one.came:
            asked[line.product.pk].append(line)
    if not asked:
        return True
    counts = counted_when(workshop, branch, asked)
    return all(
        _stands_as_said(goods, answers.said[product], counts[product])
        for product, goods in asked.items()
    )


def _stands_as_said(goods, said, counts):
    """The same for one product: its lines, what was picked, and when it was counted."""
    many = sum(line.quantity for line in goods)
    about = next(
        (one for one in counts if said.about in (_about(one, None), _about(one, many))), None
    )
    is_in = said.came == Came.BEFORE
    if about is None:
        # It was about another quantity. A yes is asked again before anything is saved, and a no has
        # nothing more to say at a later date (_Goods.question()).
        return not is_in
    return all((line.movement.happened_at <= about) == is_in for line in goods)


# ---------------------------------------------------------------------------------------
# What the page says as a bill is typed (STOCK-23, STOCK-24, STOCK-26)
# ---------------------------------------------------------------------------------------

#: A bill dated further back than this may have its year typed wrong (STOCK-26).
OLD_AFTER_DAYS = 90


def months_back(typed, purchase=None):
    """How many months back a bill is dated, when that is so far that its year may be wrong; None
    for a nearer one, with no date yet, and for the date that a saved purchase has already
    (STOCK-26)."""
    if typed.bill_date is None or (purchase and purchase.bill_date == typed.bill_date):
        return None
    days = (timezone.localdate() - typed.bill_date).days
    return round(days * 12 / 365) if days > OLD_AFTER_DAYS else None


@dataclass(frozen=True)
class BillReading:
    """What a purchase's page says as its bill is typed: how many lines have both their boxes, how
    many products they are, what they come to, what one of each line's goods costs, and what stands
    under them, worked out by the server, because a script never works out money (ADR-0016)."""

    count: int
    products: int
    lines: Decimal
    #: What one of each line's goods costs on this bill, with GST, in the lines' order (STOCK-23).
    prices: list = field(default_factory=list)
    #: None while there is no line, or a total for free goods alone, which no bill has (STOCK-25).
    foot: BillFoot | None = None

    @property
    def is_free(self):
        """Whether nothing is owed for goods that have their amounts, as when a credit paid the bill
        whole: then they cost nothing, and are no price (STOCK-23)."""
        figures = self.foot.figures if self.foot is not None else None
        return figures is not None and not figures.total


def read_bill(workshop, branch, shop, typed, lines, *, purchase=None, before=None):
    """What the page says of a bill as it is typed, with these lines of it, which have both their
    boxes. For a change, `purchase` is the purchase as it is saved; for a new one, `before` is what
    was to pay to this shop before it."""
    typed = replace(typed, lines=tuple(lines))
    goods = [line.product for line in lines]
    reading = BillReading(len(lines), len(set(goods)), typed.lines_sum)
    if not lines:
        return reading
    foot = replace(foot_of(workshop, branch, shop, typed, purchase), before=before)
    # Until the total says what is owed, what the typed figures make is the nearest to it.
    owed = foot.figures.total if foot.figures else max(foot.reading.explained, ZERO)
    prices = prices_for_one(
        [line.quantity for line in lines], [line.amount for line in lines], owed
    )
    return replace(reading, prices=prices, foot=foot)
