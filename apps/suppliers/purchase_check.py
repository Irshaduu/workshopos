"""What a person typed from a shop's bill, and what its save has to ask (docs/rules/stock.md,
STOCK-11, STOCK-24, STOCK-36, STOCK-37, STOCK-59 and STOCK-64).

A usual purchase is saved with no question at all. Any other says what it needs while it is typed,
each thing at its own place on the page: a bill that is here already, and goods whose product was
counted since the bill's day. Why the total says more or less comes on a card, once the rest is
answered. check_purchase() works it all out: the page shows it, and the service asks it again under
its locks, so both always answer the same. It only reads (ADR-0005).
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
from apps.suppliers.purchase_money import (
    WHY_LESS,
    WHY_MORE,
    ZERO,
    BillFigures,
    WhyLeft,
    explained_by,
    left_to_explain,
    likely_figures,
    prices_for_one,
    read_gst,
    usual_gst,
)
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
    while they are still missing, as the page reads it."""

    bill_date: datetime.date | None
    total: Decimal | None
    lines: tuple[TypedLine, ...]
    bill_number: str = ""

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
    """A saved purchase as a person would type it, so it compares with what was typed."""
    return TypedPurchase(
        bill_date=purchase.bill_date,
        total=purchase.bill_total,
        lines=tuple(
            TypedLine(line.product.pk, line.quantity, line.amount, line.pk) for line in lines
        ),
        bill_number=purchase.bill_number,
    )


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
    """What a person answered on a purchase's page (STOCK-37). At their own places: `another`, the
    key of the older bill that this one is said not to be, and `said`, what was picked about each
    product's goods, by its key.

    On the card about the total: `asked` is what that card said, so an answer never counts for a
    question nobody saw, and `reopened` says a person opened the question of a saved purchase's
    figures again (STOCK-28)."""

    another: uuid.UUID | None = None
    said: Mapping[uuid.UUID, Said] = field(default_factory=dict)
    asked: str = ""
    #: The GST in the question's box, 0 for an empty one. None when the card asked nothing of it.
    gst: Decimal | None = None
    why: str = ""
    reopened: bool = False

    @property
    def saves_nothing(self):
        """Whether the card's answer is that something is typed wrong: it needs no other, and
        nothing can make it save (STOCK-37)."""
        return self.why == WhyLeft.WRONG


NO_ANSWERS = Answers()


def figures_of(typed, answers=NO_ANSWERS):
    """The figures a purchase keeps under its lines, from what was typed and answered; None while
    the bill says more or less and nobody has said why (STOCK-24, STOCK-59)."""
    lines = typed.lines_sum
    gst = read_gst(lines, typed.total)
    if gst is not None and not answers.reopened:
        return BillFigures(typed.total, gst)
    gst = answers.gst or ZERO
    left = left_to_explain(lines, gst, typed.total)
    if not left:
        return BillFigures(typed.total, gst)
    if answers.why == WhyLeft.WRONG or answers.why not in why_left(left):
        return None
    return explained_by(lines, gst, typed.total, answers.why)


def why_left(left):
    """The answers that fit what is left: for a bill that says more, or one that says less."""
    return WHY_MORE if left > 0 else WHY_LESS


@dataclass(frozen=True)
class LeftQuestion:
    """Why the bill says more or less than its products and their GST (STOCK-24): their sum, the GST
    in the question's box, and what is then left, 0 when the box explains it all."""

    lines: Decimal
    gst: Decimal
    total: Decimal

    @property
    def left(self):
        return left_to_explain(self.lines, self.gst, self.total)

    @property
    def is_more(self):
        return self.left > 0

    @property
    def amount(self):
        """How much is left, with no minus: the words say more or less."""
        return abs(self.left)

    @property
    def explained(self):
        """What the products and their GST come to."""
        return self.lines + self.gst

    @property
    def usual(self):
        """18% of the products, for the words beside the box."""
        return usual_gst(self.lines)

    @property
    def choices(self):
        return [WhyLeft(why) for why in why_left(self.left)] if self.left else []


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


def last_bill_had_gst(workshop, branch, shop, but=None):
    """Whether this shop's last bill had GST under its products: its newest purchase, by its bill's
    date and then by when it was typed (STOCK-59). None when it has no bill yet, so nothing
    says it either way. One of free goods alone says nothing about GST, but one that a credit paid
    whole does, and `but`, the purchase being changed, is not its own last one."""
    last = (
        Purchase.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .exclude(total=0, gst=0, discount=0)
        .exclude(pk=but.pk if but is not None else None)
        .order_by(*PURCHASES_NEWEST_FIRST)
        .values_list("gst", flat=True)
        .first()
    )
    return None if last is None else last > 0


class HadGst(models.TextChoices):
    """Where this shop had GST under the products before, so one is likely on this bill too
    (STOCK-24, STOCK-59), with what the page says when the bill adds none."""

    THIS_BILL = "this_bill", _("No GST is added here. This bill had it before.")
    LAST_BILL = "last_bill", _("No GST is added here. The last bill had it.")


def had_gst_before(workshop, branch, shop, purchase):
    """Where GST was before: on the purchase being changed, as it is saved, or on the shop's last
    bill; None when on neither."""
    if purchase is not None and purchase.gst > 0:
        return HadGst.THIS_BILL
    if last_bill_had_gst(workshop, branch, shop, but=purchase):
        return HadGst.LAST_BILL
    return None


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
    """All that a purchase has to ask (STOCK-37). Each at its own place on the page: whether its
    bill is here already, and whether its goods came before their product was counted. And on a
    card, once those are answered, why the bill says more or less. A usual purchase has none of
    them."""

    twin: Twin | None = None
    counts: list = field(default_factory=list)
    left: LeftQuestion | None = None

    @property
    def open_on_the_page(self):
        """How many of those at their own places have no answer yet."""
        is_twin_open = self.twin is not None and not self.twin.is_another
        return is_twin_open + sum(one.is_open for one in self.counts)

    @property
    def token(self):
        """What the card about the total says, in a few letters, so an answer counts only for the
        card a person saw. Each figure is written with its two decimals, so 0 and 0.00 are one
        card; "" when there is no card."""
        if self.left is None:
            return ""
        return _mark(map(_two_places, (self.left.lines, self.left.gst, self.left.total)))

    def answered_by(self, answers):
        """Whether nothing is left to ask, so the purchase may be saved. An answer that says not to
        save never does, whatever is left to ask by now."""
        if answers.saves_nothing or self.open_on_the_page:
            return False
        return self.left is None or (answers.asked == self.token and self._says_why(answers))

    def _says_why(self, answers):
        """Whether the question about the total has both its answers: the GST in its box, which the
        card always sends, and why, while something is left to explain."""
        if answers.gst is None:
            return False
        return not self.left.left or answers.why in self.left.choices


@dataclass(frozen=True)
class PurchaseCheck:
    """What a save would do, worked out before it: its figures, None while the question about them
    is open, the moment each line's goods take on the shelf, and all that has to be asked."""

    figures: BillFigures | None
    moments: list
    questions: Questions


def check_purchase(workshop, branch, shop, typed, answers=NO_ANSWERS, *, purchase=None, lines=()):
    """What a save of this purchase would do and has to ask (STOCK-37). New purchase and a change
    both ask it, and the service asks it again under its locks, so all answer the same. For a
    change, `purchase` and `lines` are the purchase as it is saved now."""
    figures, left = _figures_to_keep(workshop, branch, shop, typed, answers, purchase, lines)
    moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    twin = twin_of(workshop, branch, shop, typed, but=purchase, another=answers.another)
    return PurchaseCheck(figures, moments, Questions(twin, counts, left))


def moments_of(workshop, branch, typed, answers, purchase, lines):
    """The moment that each line's goods take on the shelf, as a save of this puts them there."""
    return _places(workshop, branch, typed, answers, purchase, lines)[0]


def answers_move_goods(workshop, branch, typed, answers, purchase, lines):
    """Whether an answer about a count says another thing of this purchase's saved goods than where
    they stand, so its change moves them (STOCK-64)."""
    _moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    return any(one.moves_goods for one in counts)


def ask_on_the_page(workshop, branch, shop, typed, answers=NO_ANSWERS, *, purchase=None, lines=()):
    """What check_purchase() asks at its own places, for a bill that is still being typed: its date,
    its total or an amount may be missing, and a line needs only its product and how many."""
    _moments, counts = _places(workshop, branch, typed, answers, purchase, lines)
    twin = twin_of(workshop, branch, shop, typed, but=purchase, another=answers.another)
    return Questions(twin, counts)


def _figures_to_keep(workshop, branch, shop, typed, answers, purchase, lines):
    """The figures under the lines, and the question about them, None when there is none. A saved
    purchase keeps its own until an amount or its total changes, or a person opens the question
    again (STOCK-28)."""
    stays = purchase is not None and (typed.lines_sum, typed.total) == (
        sum((line.amount for line in lines), ZERO),
        purchase.bill_total,
    )
    if stays and not answers.reopened:
        return purchase.figures, None
    reopened = answers.reopened and purchase is not None
    if not reopened and (gst := read_gst(typed.lines_sum, typed.total)) is not None:
        return BillFigures(typed.total, gst), None
    gst = answers.gst
    if gst is None:
        # The question opens on what the purchase keeps, or on the usual GST when this shop's bills
        # have it under their products, so it is only about what is left (STOCK-24).
        had_it = had_gst_before(workshop, branch, shop, purchase)
        gst = purchase.gst if stays else usual_gst(typed.lines_sum) if had_it else ZERO
    question = LeftQuestion(typed.lines_sum, gst, typed.total)
    return figures_of(typed, replace(answers, gst=gst, reopened=True)), question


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
# What the page says as a bill is typed (STOCK-23, STOCK-24, STOCK-26, STOCK-59)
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
    """What a purchase's page says as its bill is typed: how many lines have both their boxes, what
    they come to, what one of each line's goods costs, and what the total then says, worked out by
    the server, because a script never works out money (ADR-0016). `figures` is None, and `question`
    says what is left, while the page would ask; both are None until there is a total."""

    count: int
    lines: Decimal
    #: What one of each line's goods costs on this bill, with GST, in the lines' order (STOCK-23).
    prices: list = field(default_factory=list)
    figures: BillFigures | None = None
    question: LeftQuestion | None = None
    #: Where GST was before, when this bill adds none, so the total before GST may have been typed:
    #: a mark in amber, never a question (STOCK-59).
    missing_gst: HadGst | None = None

    @property
    def gst(self):
        """The GST under the products: read, kept, or the one the question would start with."""
        return self.question.gst if self.question else self.figures.gst if self.figures else ZERO

    @property
    def is_usual_gst(self):
        """Whether it is the usual 18%, so the line may say so."""
        return bool(self.gst) and self.gst == usual_gst(self.lines)

    @property
    def round_off(self):
        return self.figures.round_off(self.lines) if self.figures else ZERO

    @property
    def says_something(self):
        """Whether the line under the total names a figure. Nothing, when the two are the same."""
        return bool(
            self.missing_gst
            or self.question
            or self.gst
            or self.round_off
            or (self.figures and _has_more_than_gst(self.figures))
        )


def _has_more_than_gst(figures):
    """Whether a bill has something besides its lines, their GST and its round-off (STOCK-24)."""
    return bool(figures.other_charge or figures.discount or figures.elsewhere)


def read_bill(workshop, branch, shop, lines, total, *, purchase=None, saved=()):
    """What the page says of these lines, with this total, None while it cannot be read. For a
    change, `purchase` and `saved` are the purchase and its lines as they are saved now."""
    amounts = [line.amount for line in lines]
    reading = BillReading(len(lines), sum(amounts, ZERO))
    if not lines:
        return reading
    figures = question = missing = None
    if total is not None and (reading.lines or not total):
        typed = TypedPurchase(bill_date=None, total=total, lines=tuple(lines))
        figures, question = _figures_to_keep(
            workshop, branch, shop, typed, NO_ANSWERS, purchase, saved
        )
        plain = figures is not None and not (figures.gst or _has_more_than_gst(figures))
        if plain and reading.lines > 0:
            missing = had_gst_before(workshop, branch, shop, purchase)
    counted = figures
    if counted is None:
        has_gst = _has_gst(workshop, branch, shop, purchase)
        counted = likely_figures(reading.lines, total, has_gst)
    prices = prices_for_one([line.quantity for line in lines], amounts, counted)
    return replace(reading, prices=prices, figures=figures, question=question, missing_gst=missing)


def _has_gst(workshop, branch, shop, purchase):
    """Whether this bill has GST under its products, as far as anything says, as the question about
    its total asks it (STOCK-24): this very one had some before its change, or else the shop's last
    one. None at a shop's first bill (STOCK-23)."""
    if purchase is not None and purchase.gst > 0:
        return True
    return last_bill_had_gst(workshop, branch, shop, but=purchase)
