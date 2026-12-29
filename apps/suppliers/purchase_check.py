"""What a person typed from a shop's bill, and what its save has to ask (docs/rules/stock.md,
STOCK-11, STOCK-24, STOCK-27, STOCK-36, STOCK-37, STOCK-48 and STOCK-59).

A usual purchase is saved with no question at all. Any other gets one card with everything on it, so
a save never asks twice in a row. check_purchase() works it all out: the page shows it, and the
service asks it again under its locks, so both always answer the same. It only reads (ADR-0005).
"""

import datetime
import hashlib
import itertools
import uuid
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.formats import time_format
from django.utils.translation import gettext_lazy as _

from apps.core.periods import financial_year_days, financial_year_of
from apps.inventory.models import Product
from apps.inventory.selectors import (
    Placed,
    last_counts_on,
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
from apps.suppliers.selectors import PURCHASES_NEWEST_FIRST, HeldByCount, lines_of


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
    """What a person typed from a shop's bill (STOCK-19, STOCK-26)."""

    came_on: datetime.date
    total: Decimal
    lines: tuple[TypedLine, ...]
    bill_number: str = ""
    bill_date: datetime.date | None = None

    @property
    def lines_sum(self):
        return sum((line.amount for line in self.lines), ZERO)

    @property
    def bill_day(self):
        """The bill's own day: its date, or the day the goods came when it has none."""
        return self.bill_date or self.came_on


def typed_as(purchase, lines):
    """A saved purchase as a person would type it, so it compares with what was typed."""
    return TypedPurchase(
        came_on=purchase.came_on,
        total=purchase.bill_total,
        lines=tuple(
            TypedLine(line.product.pk, line.quantity, line.amount, line.pk) for line in lines
        ),
        bill_number=purchase.bill_number,
        bill_date=purchase.bill_date,
    )


class IsTwin(models.TextChoices):
    """The answers about an older purchase that may be this bill (STOCK-36)."""

    SAME = "same", _("It is the same bill. Do not save it.")
    CHANGED = "changed", _("The shop changed this bill.")
    OTHER = "other", _("It is another bill. Save it.")


class Came:
    """When goods came on a day their products were counted, as an answer says it (STOCK-11): before
    that day's counts, or after them all. Between two of them it is BETWEEN with how many were
    before the goods, like after-1."""

    BEFORE = "before"
    AFTER = "after"
    BETWEEN = "after-"

    @classmethod
    def counts_before(cls, came, times):
        """The counts that were before the goods, of that day's `times` in their order."""
        if came == cls.AFTER:
            return times
        before = came.removeprefix(cls.BETWEEN)
        return times[: int(before)] if before.isdecimal() else []


@dataclass(frozen=True)
class CameChoice:
    """One answer to when the goods came (STOCK-11): what it sends, its words, and what it does."""

    value: str
    label: str
    then: str


@dataclass(frozen=True)
class Answers:
    """What a person answered on the one card a save asks with (STOCK-37). `asked` is what that card
    said, so an answer never counts for a question nobody saw. `reopened` says a person opened the
    question of a saved purchase's figures again (STOCK-28)."""

    asked: str = ""
    twin: str = ""
    came: str = ""
    #: The GST in the question's box, 0 for an empty one. None when the card asked nothing of it.
    gst: Decimal | None = None
    why: str = ""
    reopened: bool = False

    @property
    def saves_nothing(self):
        """Whether one of them says not to save: it is the same bill, the shop changed it, or
        something is typed wrong. It needs no other, and nothing can make it save (STOCK-37)."""
        return self.twin in (IsTwin.SAME, IsTwin.CHANGED) or self.why == WhyLeft.WRONG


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
    """An older purchase that may be the bill being typed (STOCK-36), with its lines."""

    purchase: Purchase
    lines: list
    same_number: bool
    same_total: bool

    @property
    def choices(self):
        """Two answers, never three: another bill always, and beside it the same bill, or, when the
        number is the same and the total is not, that the shop changed it."""
        if self.same_number and not self.same_total:
            return [IsTwin.CHANGED, IsTwin.OTHER]
        return [IsTwin.SAME, IsTwin.OTHER]


#: How many days apart two bills of one total may be one bill typed twice (STOCK-36).
SAME_TOTAL_DAYS = 60


def twin_of(workshop, branch, shop, typed, but=None):
    """The older purchase of this shop that may be the bill being typed, or None (STOCK-36): one
    with its number, in one financial year, or else one with its total, within 60 days, when the
    paper does not show another bill. Of several, the one with the same number, then the newest.
    Two papers are compared, so their totals are those on the bills, whatever is owed for each
    (STOCK-24). `but` is the purchase being changed: a number it had already was asked about when it
    came, and two bills may share one, so only a new number, or a new day, asks again."""
    day = typed.bill_day
    near = datetime.timedelta(days=SAME_TOTAL_DAYS)
    of_total = Q(bill_total=typed.total, bill_day__range=(day - near, day + near))
    of_number = Q(pk__in=[])
    had_it = but is not None and _same_number(typed, but) and day == (but.bill_date or but.came_on)
    if typed.bill_number and not had_it:
        year = financial_year_days(financial_year_of(day))
        of_number = Q(bill_number__iexact=typed.bill_number, bill_day__range=year)
    older = (
        Purchase.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .annotate(bill_day=Coalesce("bill_date", "came_on"))
        .filter(of_total | of_number)
        .exclude(pk=but.pk if but is not None else None)
        .select_related("typed_by")
        .order_by(*PURCHASES_NEWEST_FIRST)
    )
    year = financial_year_of(day)
    found = None
    for purchase in older:
        same_number = _same_number(typed, purchase) and financial_year_of(purchase.bill_day) == year
        if not same_number and _shows_another(typed, purchase):
            continue
        if found is None or same_number:
            found = Twin(purchase, [], same_number, purchase.bill_total == typed.total)
        if same_number:
            break
    return found and replace(found, lines=lines_of(workshop, branch, found.purchase))


def _same_number(typed, purchase):
    return bool(typed.bill_number) and (
        typed.bill_number.casefold() == purchase.bill_number.casefold()
    )


def _shows_another(typed, purchase):
    """Whether the paper shows another bill: another date, typed on both, or another number, unless
    the date is the same, because then one number may be a slip, like 4521 and 4512."""
    both_dated = typed.bill_date is not None and purchase.bill_date is not None
    if both_dated and typed.bill_date != purchase.bill_date:
        return True
    both_numbered = bool(typed.bill_number and purchase.bill_number)
    return both_numbered and not both_dated and not _same_number(typed, purchase)


def last_bill_had_gst(workshop, branch, shop, but=None):
    """Whether this shop's last bill had GST under its products: its newest purchase, by the day the
    goods came and then by when it was typed (STOCK-59). None when it has no bill yet, so nothing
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
class CountedThen:
    """A product that was counted on the very day its goods came, and when (STOCK-11)."""

    product: Product
    counted_at: datetime.datetime


#: A space that never ends a line, so a narrow phone keeps 4:00 PM whole.
NO_BREAK = "\u00a0"
#: How many letters tell what each half of a card says (Questions.token).
MARK_LETTERS = 16


def _mark(said):
    """What these words and figures say, in a few letters."""
    return hashlib.sha256("|".join(map(str, said)).encode()).hexdigest()[:MARK_LETTERS]


def _two_places(figure):
    return f"{figure:.2f}"


@dataclass(frozen=True)
class Questions:
    """All that a save of a purchase has to ask or to say, on one card (STOCK-37): whether it is
    here already, whether its goods came before or after a count of that day, why the bill says more
    or less, and which counts hold. A usual purchase has none of them."""

    twin: Twin | None = None
    counted_then: list = field(default_factory=list)
    left: LeftQuestion | None = None
    held: list = field(default_factory=list)

    @property
    def any(self):
        return bool(self.twin or self.counted_then or self.left or self.held)

    @property
    def count_times(self):
        """When the products of these goods were counted that day, each time once, in order."""
        return _times_of(one.counted_at for one in self.counted_then)

    @property
    def came_choices(self):
        """The answers to when the goods came: before that day's counts, after them, and between two
        of them when the shelf was counted at more than one time, so one is always true."""
        times = [
            time_format(timezone.localtime(moment)).replace(" ", NO_BREAK)
            for moment in self.count_times
        ]
        if not times:
            return []
        one = len(times) == 1
        stays = _("They are in it already, so the shelf stays as it was counted.")
        added = _("They are added to what was counted.")
        first = _("Before the count") if one else _("Before %(time)s") % {"time": times[0]}
        last = _("After the count") if one else _("After %(time)s") % {"time": times[-1]}
        between = [
            CameChoice(
                f"{Came.BETWEEN}{place}",
                _("After %(from)s and before %(to)s") % {"from": earlier, "to": later},
                _("They are added to what was counted at %(time)s or earlier.") % {"time": earlier},
            )
            for place, (earlier, later) in enumerate(itertools.pairwise(times), start=1)
        ]
        return [
            CameChoice(Came.BEFORE, first, stays),
            *between,
            CameChoice(Came.AFTER, last, added),
        ]

    @property
    def token(self):
        """What this card says, in a few letters, so an answer counts only for the card a person
        saw. Another count, another older bill or another figure makes another card. Its first half
        is all but the question about the total, and its second half is that question, because the
        page draws that one again alone as its GST is typed (with_a_new_total()). Each figure is
        written with its two decimals, so 0 and 0.00 are one card."""
        said = []
        if self.twin:
            older = self.twin.purchase
            said += ["twin", older.pk, *self.twin.choices, _two_places(older.bill_total)]
        asked_about = set()
        for one in self.counted_then:
            asked_about.add(one.product.pk)
            said += ["counted", one.product.pk, one.counted_at.isoformat()]
        for one in self.held:
            # What the shelf will say of a product the card also asks about follows that answer, so
            # it is no part of what was asked.
            held = one.shelf.product.pk
            then = "" if held in asked_about else _two_places(one.shelf.then)
            said += ["held", held, then, one.shelf.counted_at.isoformat()]
        total = []
        if self.left:
            total = map(_two_places, (self.left.lines, self.left.gst, self.left.total))
        return _mark(said) + _mark(total)

    def with_a_new_total(self, card):
        """The token of an open card once only its question about the total is drawn again: the rest
        of it still says what it said when it came. So what changed there meanwhile, like a count
        that was just saved, is asked before anything is saved (STOCK-37)."""
        return card[:MARK_LETTERS] + self.token[MARK_LETTERS:]

    def is_the_rest_of(self, card):
        """Whether a card said just this, but for the question about the total."""
        return card[:MARK_LETTERS] == self.token[:MARK_LETTERS]

    def answered_by(self, answers):
        """Whether these answers are all this card needs, so the purchase may be saved. One that
        says not to save never does, whatever is left to ask by now."""
        if answers.saves_nothing:
            return False
        if not self.any:
            return True
        if answers.asked != self.token:
            return False
        return (
            (self.twin is None or answers.twin == IsTwin.OTHER)
            and (
                not self.counted_then
                or answers.came in [choice.value for choice in self.came_choices]
            )
            and (self.left is None or self._says_why(answers))
        )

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
    moments, counted_then, held = _places(workshop, branch, typed, answers, purchase, lines)
    twin = None
    if purchase is None or _brings_in_paper(typed, purchase):
        twin = twin_of(workshop, branch, shop, typed, but=purchase)
    return PurchaseCheck(figures, moments, Questions(twin, counted_then, left, held))


def _brings_in_paper(typed, purchase):
    """Whether a change brings in a number, a date or a total, which may then be another's
    (STOCK-36)."""
    return (typed.bill_number, typed.bill_date, typed.total) != (
        purchase.bill_number,
        purchase.bill_date,
        purchase.bill_total,
    )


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


def _places(workshop, branch, typed, answers, purchase, lines):
    """The moment each line's goods take on the shelf, the products counted on the very day the
    goods came, and the counts that hold (STOCK-10, STOCK-11, STOCK-27, STOCK-46, STOCK-48).

    Those saved already keep their place while their day stays (STOCK-28)."""
    saved = {line.pk: line for line in lines}
    day_stays = purchase is not None and typed.came_on == purchase.came_on
    to_place = {line.product for line in typed.lines if not (day_stays and line.key in saved)}
    counts = last_counts_on(workshop, branch, to_place, typed.came_on)
    placed = _where_goods_stand(to_place, typed.came_on, counts, answers.came)
    moments = [
        saved[line.key].movement.happened_at
        if day_stays and line.key in saved
        else placed[line.product]
        for line in typed.lines
    ]
    come = [
        Placed(line.product, line.quantity, moment)
        for line, moment in zip(typed.lines, moments, strict=True)
    ]
    gone = [Placed(line.product.pk, line.quantity, line.movement.happened_at) for line in lines]
    shelves = shelves_then(workshop, branch, gone=gone, come=come)
    counted_then = [
        CountedThen(shelves[product].product, counted_at) for product, counted_at in counts.items()
    ]
    # In one order always, because a card is known by what it says (Questions.token).
    counted_then.sort(key=lambda one: _by_its_name(one.product))
    return moments, counted_then, _held(typed, saved, shelves, moments, day_stays, counts)


def _where_goods_stand(products, day, counts, came):
    """The moment the goods of each of these products take on the shelf: the start of the day they
    came, or right after its count of that day, when that count was before them (STOCK-11,
    STOCK-46). `counts` says when each was counted that day, and `came` is the answer."""
    times = Came.counts_before(came, _times_of(counts.values()))
    before = {product for product, counted in counts.items() if _minute_of(counted) in times}
    return {
        product: right_after(counts[product]) if product in before else start_of(day)
        for product in products
    }


def _minute_of(moment):
    return moment.replace(second=0, microsecond=0)


def _times_of(moments):
    """The times of some counts, each once and in order, to the minute, as the card says them: two
    counts of one minute are one time to a person (STOCK-11)."""
    return sorted({_minute_of(moment) for moment in moments})


def stands_as_answered(workshop, branch, day, goods, came):
    """Whether these saved goods stand where an answer to when they came puts them, so a send that
    is sent again is the same one (STOCK-29). `goods` are stock movements."""
    products = {movement.product_id for movement in goods}
    placed = _where_goods_stand(
        products, day, last_counts_on(workshop, branch, products, day), came
    )
    return all(movement.happened_at == placed[movement.product_id] for movement in goods)


def _by_its_name(product):
    return product.name.casefold(), product.pk


def _held(typed, saved, shelves, moments, day_stays, counts):
    """What a count does to these goods, each product said once (STOCK-27, STOCK-48): goods that
    come or move before a later day's count; goods that leave one, which are then added to a number
    that had them already; and goods already there, before any count since, whose quantity changes
    or that go. `counts` are those of the very day, which the card asks about."""
    found = {}
    for line, moment in zip(typed.lines, moments, strict=True):
        shelf = shelves[line.product]
        if not shelf.holds(moment):
            was = saved.get(line.key)
            if was and shelf.holds(was.movement.happened_at) and line.product not in counts:
                found.setdefault(line.product, HeldByCount(shelf, leaves_the_count=True))
            continue
        if not (day_stays and line.key in saved):
            # A count of the very same day is asked about, not told.
            if shelf.counted_on > typed.came_on:
                found.setdefault(line.product, HeldByCount(shelf))
        elif line.quantity != saved[line.key].quantity:
            found[line.product] = HeldByCount(shelf, may_be_given_back=True)
    still_there = {line.key for line in typed.lines}
    for key, line in saved.items():
        shelf = shelves[line.product.pk]
        if key not in still_there and shelf.holds(line.movement.happened_at):
            found[line.product.pk] = HeldByCount(shelf, may_be_given_back=True)
    return sorted(found.values(), key=lambda one: _by_its_name(one.shelf.product))


# ---------------------------------------------------------------------------------------
# What the page says as a bill is typed (STOCK-23, STOCK-24, STOCK-59)
# ---------------------------------------------------------------------------------------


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
        typed = TypedPurchase(came_on=datetime.date.min, total=total, lines=tuple(lines))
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
