"""Reads for inventory: rules that read data, never change it (ADR-0005).

How many of a product are on the shelf is never stored: it is worked out from the product's stock
movements each time it is read (STOCK-7). PostgreSQL works it out for a whole list, in one query
(on_the_shelf), and walk() for one product, movement by movement, so its history can explain it. A
test holds the two together (ADR-0046).
"""

import datetime
import itertools
import uuid
from collections import namedtuple
from dataclasses import dataclass, replace
from decimal import Decimal

from django.db.models import Case, DecimalField, F, Max, OuterRef, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Lower
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.pages import Chip, list_query, one_page
from apps.core.quantity import QUANTITY_PLACES, quantity_words
from apps.core.text import kept_as_typed
from apps.inventory.models import (
    NUMBER_DIGITS,
    Category,
    MovementKind,
    Product,
    StockMovement,
    Unit,
    unit_word,
    with_unit,
)
from apps.workshops.models import Branch

ZERO = Decimal("0")

#: The products of the Stock list, and of Count stock, to a page (STOCK-53, STOCK-9).
PRODUCTS_TO_A_PAGE = 100
#: The rows of a product's stock history, and of Count history, to a page (STOCK-13, STOCK-56).
HISTORY_PAGE_SIZE = 45
#: The name the Stock list's chip takes in its address, which list_query() writes from its `show`,
#: and its two chips beside All (STOCK-53).
SHOW = "show"
LOW_STOCK = "low"
BELOW_ZERO = "below"

#: A number of a product, which adds up many quantities.
NUMBER = DecimalField(max_digits=NUMBER_DIGITS, decimal_places=QUANTITY_PLACES)
#: What a movement that is no count adds to the number, or takes off it.
MOVED_BY = Case(
    When(kind=MovementKind.CAME_IN, then=F("quantity")),
    default=-F("quantity"),
    output_field=NUMBER,
)
#: Before every movement there can be: where a product with no count is added up from.
BEFORE_ALL = datetime.datetime(1, 1, 1, tzinfo=datetime.UTC)
#: The smallest step of a moment PostgreSQL keeps.
A_MOMENT = datetime.timedelta(microseconds=1)
#: Of one moment, goods come first, then what was used, then a count: so a count holds all that
#: happened up to it (STOCK-46).
PLACE = {MovementKind.CAME_IN: 0, MovementKind.USED: 1, MovementKind.COUNTED: 2}


# ---------------------------------------------------------------------------------------
# Products and categories (STOCK-1 to STOCK-6)
# ---------------------------------------------------------------------------------------


def product_of(workshop, key):
    """The product with this key and its category, turned on or off. Any other record answers "not
    found"."""
    return get_object_or_404(
        Product.objects.for_workshop(workshop).select_related("category"), pk=key
    )


def saved_product(workshop, key):
    """The product saved under this key, with its category; None when none is. New product asks
    this first (STOCK-6)."""
    products = Product.objects.for_workshop(workshop).select_related("category")
    return products.filter(pk=key).first()


def category_named(workshop, name):
    """The category with this name, whatever the capitals; None when there is none. PostgreSQL makes
    both small, as it does for the rule that a name is there once (STOCK-2)."""
    found = Category.objects.for_workshop(workshop).alias(small=Lower("name"))
    return found.filter(small=Lower(Value(kept_as_typed(name)))).first()


def same_named(workshop, name, but):
    """The other products with this name, whatever the capitals, in every category, those turned on
    first (STOCK-3). `but` is the key of the product being saved, which is never one of them."""
    named = (
        Product.objects.for_workshop(workshop)
        .select_related("category")
        .alias(small=Lower("name"))
        .filter(small=Lower(Value(kept_as_typed(name))))
        .order_by("-is_active", Lower("category__name"))
    )
    return list(named.exclude(pk=but))


def has_moved(workshop, product):
    """Whether anything moved this product, on any shelf: its unit is fixed from then on, because
    its old numbers would change their meaning (STOCK-4)."""
    # not for_branch: a product is shared, so its unit is fixed by what moved it anywhere.
    return StockMovement.objects.for_workshop(workshop).filter(product=product).exists()


def categories_with_products(workshop):
    """The categories that hold a product, turned on or off, by name: the ones a person can see,
    so the ones to choose from (STOCK-2)."""
    used = Product.objects.for_workshop(workshop).values("category")
    return Category.objects.for_workshop(workshop).filter(pk__in=used).order_by(Lower("name"))


# ---------------------------------------------------------------------------------------
# How many are on the shelf (STOCK-7, STOCK-10, STOCK-46)
# ---------------------------------------------------------------------------------------


def on_the_shelf(workshop, branch):
    """The workshop's products, each with `on_the_shelf`: how many of it this branch has. It is the
    last count, then what came in and less what was used after it (STOCK-7). One query, however
    many products."""
    moves = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(product=OuterRef("pk"))
    )
    last_count = moves.filter(kind=MovementKind.COUNTED).order_by("-happened_at")
    since = (
        moves.exclude(kind=MovementKind.COUNTED)
        .filter(happened_at__gt=Coalesce(OuterRef("counted_at"), Value(BEFORE_ALL)))
        .order_by()
        .values("product")
        .annotate(moved=Sum(MOVED_BY))
        .values("moved")
    )
    return (
        Product.objects.for_workshop(workshop)
        .annotate(
            counted_at=Subquery(last_count.values("happened_at")[:1]),
            counted=Subquery(last_count.values("quantity")[:1]),
        )
        .annotate(
            on_the_shelf=Coalesce("counted", ZERO, output_field=NUMBER)
            + Coalesce(Subquery(since), ZERO, output_field=NUMBER)
        )
    )


#: One movement as the walk reads it, and what it left.
Step = namedtuple("Step", ["key", "kind", "quantity", "happened_at", "typed_at"])


@dataclass(frozen=True)
class Walked:
    """One movement of a product, with how many were there before it and after it."""

    step: Step
    before: Decimal
    after: Decimal


def walk(steps):
    """Walks a product's movements in the order they happened, and answers with each and the number
    it left (STOCK-7). A count holds: whatever was there is in it already, so it starts the number
    again (STOCK-10). The same movements always give the same answer, whatever order they were typed
    in."""
    number, walked = ZERO, []
    for step in sorted(
        steps, key=lambda step: (step.happened_at, PLACE[step.kind], step.typed_at, step.key)
    ):
        before = number
        if step.kind == MovementKind.COUNTED:
            number = step.quantity
        elif step.kind == MovementKind.CAME_IN:
            number += step.quantity
        else:
            number -= step.quantity
        walked.append(Walked(step, before, number))
    return walked


def walk_of(workshop, branch, product):
    """The walk of one product's movements on this branch's shelf, the first first."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch).filter(product=product)
    return walk(Step(*row) for row in moves.values_list("pk", *Step._fields[1:]))


# ---------------------------------------------------------------------------------------
# Goods that come in, and the counts around them (STOCK-10, STOCK-11, STOCK-27, STOCK-46)
# ---------------------------------------------------------------------------------------


def start_of(day):
    """The first moment of a day, India time. Goods that came on it stand there, before all that was
    used or counted that day (STOCK-46)."""
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def right_after(moment):
    """The next moment there is: where goods stand that came after a count of their own day
    (STOCK-11)."""
    return moment + A_MOMENT


def last_counts_on(workshop, branch, products, day):
    """When each of these products, named by its key, was last counted on that day, India time. One
    not counted that day is not in it (STOCK-11)."""
    counts = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(
            product__in=products,
            kind=MovementKind.COUNTED,
            happened_at__gte=start_of(day),
            happened_at__lt=start_of(day + datetime.timedelta(days=1)),
        )
    )
    return dict(counts.order_by().values_list("product").annotate(last=Max("happened_at")))


@dataclass(frozen=True)
class Placed:
    """Goods of a purchase as they stand on the shelf: how many of a product, named by its key, and
    from which moment (STOCK-46)."""

    product: uuid.UUID
    quantity: Decimal
    happened_at: datetime.datetime


@dataclass(frozen=True)
class ShelfThen:
    """A product's shelf as a purchase would leave it: what it says now, what it would say then, and
    when the product was last counted, None when never. A count holds, so goods that stand before it
    move no number (STOCK-10)."""

    product: Product
    now: Decimal
    then: Decimal
    counted_at: datetime.datetime | None

    def holds(self, happened_at):
        """Whether the product was counted after this moment, so goods there are in the count."""
        return self.counted_at is not None and happened_at <= self.counted_at

    @property
    def counted_on(self):
        """The day of that count, India time."""
        return timezone.localdate(self.counted_at)

    @property
    def shown_then(self):
        """What the shelf would then say, with the unit, in a sentence: 12 litres."""
        return with_unit(self.then, self.product.unit)


def shelves_then(workshop, branch, *, gone=(), come=()):
    """What the shelf would say of each product, by its key, once the goods in `gone` are taken away
    and those in `come` are there (STOCK-27, STOCK-28, STOCK-48). It reads the numbers as
    on_the_shelf() does, so a page never says two numbers for one product. One query."""
    keys = {goods.product for goods in (*gone, *come)}
    found = {}
    for product in on_the_shelf(workshop, branch).filter(pk__in=keys):
        shelf = ShelfThen(product, product.on_the_shelf, product.on_the_shelf, product.counted_at)
        moved = sum(
            sign * goods.quantity
            for sign, some in ((-1, gone), (1, come))
            for goods in some
            if goods.product == product.pk and not shelf.holds(goods.happened_at)
        )
        found[product.pk] = replace(shelf, then=shelf.now + moved)
    return found


def products_found(workshop, search, most):
    """The products turned on that have every typed word in their name or their category, by
    category and then by name, as the Stock list's search finds them (STOCK-53), and at most `most`
    of them: for a page that takes one from a few, like a new purchase (STOCK-22). With nothing
    typed, none."""
    words = [word.casefold() for word in kept_as_typed(search).split()]
    if not words:
        return []
    products = _by_name(Product.objects.for_workshop(workshop).filter(is_active=True))
    return list(itertools.islice((one for one in products if _is_found(one, words)), most))


# ---------------------------------------------------------------------------------------
# Where a movement came from (STOCK-13, ADR-0046)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """What a stock movement came from, for a product's history: its words, like a shop's name, and
    the address that opens it, like the purchase (STOCK-13)."""

    words: str
    address: str


#: What names the movements that an app above made. A purchase and a job card are above inventory,
#: so each such app hands over one function from its AppConfig.ready(), as it does its permissions
#: (ADR-0026, ADR-0046). It gets the workshop, the branch, the person and the movements' keys, and
#: answers with the Source of each of its own that this person may see, by the movement's key.
SOURCES = []


def add_source(names):
    """Adds an app's function to the list."""
    SOURCES.append(names)


def sources_of(workshop, branch, user, keys):
    """The source of each of these movements that an app names and this person may see. One query
    for each app, however many movements."""
    found = {}
    for names in SOURCES:
        found |= names(workshop, branch, user, keys)
    return found


# ---------------------------------------------------------------------------------------
# What a number says (STOCK-8, STOCK-14)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OnTheShelf:
    """A product and how many of it are on the shelf, with what that says (STOCK-8, STOCK-14)."""

    product: Product
    number: Decimal

    @property
    def is_below_zero(self):
        """More was used than was typed in. It is never Low stock, because ordering is not the
        answer (STOCK-8)."""
        return self.number < 0

    @property
    def is_none_left(self):
        return self.number == 0

    @property
    def is_low(self):
        """A quarter or less of what is usually kept, none left too; and for pieces the last one,
        when more than one is usually kept (STOCK-14)."""
        if self.is_below_zero:
            return False
        kept = self.product.usually_kept
        last_piece = self.product.unit == Unit.PIECE and kept > 1 and self.number <= 1
        return last_piece or self.number * 4 <= kept

    @property
    def share(self):
        """How full the shelf is: 1 is as many as are usually kept."""
        return self.number / self.product.usually_kept

    @property
    def fill(self):
        """The same for the row's fill, from 0 to 100, cut down, so only a full shelf looks full
        (STOCK-53)."""
        return int(min(max(self.share, ZERO), Decimal(1)) * 100)

    @property
    def shown(self):
        """The number alone, where its unit stands beside it: 12, 6.5 or -2."""
        return quantity_words(self.number)

    @property
    def unit_word(self):
        """The unit's word under the number: litres, or litre for 1."""
        return unit_word(self.number, self.product.unit)

    @property
    def shown_with_unit(self):
        """The number with its unit, in a sentence: 12 litres."""
        return with_unit(self.number, self.product.unit)


def shelf_of(workshop, branch, product):
    """One product with how many of it are on this branch's shelf."""
    number = on_the_shelf(workshop, branch).values_list("on_the_shelf", flat=True)
    return OnTheShelf(product, number.get(pk=product.pk))


@dataclass(frozen=True)
class StillThere:
    """A branch whose shelf is not at 0, which keeps a product turned on (STOCK-5)."""

    branch: Branch
    shelf: OnTheShelf


def still_there(workshop, product):
    """Every branch whose shelf is not at 0 for this product: Turn off asks this, because it turns
    the product off for them all (STOCK-5)."""
    branches = Branch.objects.for_workshop(workshop).order_by("pk")
    shelves = [StillThere(branch, shelf_of(workshop, branch, product)) for branch in branches]
    return [found for found in shelves if found.shelf.number]


# ---------------------------------------------------------------------------------------
# The Stock list (STOCK-5, STOCK-14, STOCK-53)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Shelf:
    """A category on the Stock list, with the products of it that the page shows."""

    category: str
    rows: list


@dataclass(frozen=True)
class StockList:
    """The Stock list as one person asked for it (STOCK-53): how many products are turned on, the
    chips, the chip or the search, how many products it shows on all its pages, and one page of
    them. All and a search stand by category; Low stock and Below zero are one list, the emptiest
    first."""

    count: int
    chips: list
    show: str
    search: str
    found: int
    shelves: list
    rows: list
    turned_off: list
    #: Whether any is turned off, found by the search or not, for the way to them in the menu.
    any_turned_off: bool
    page: int
    pages: int

    @property
    def nothing_found(self):
        """A search that found no product that is turned on."""
        return bool(self.search) and not self.found

    def _query(self, page):
        return list_query(self.search, page, show=self.show)

    @property
    def query(self):
        """This chip or search, on this page, in an address."""
        return self._query(self.page)

    @property
    def previous_query(self):
        return self._query(self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return self._query(self.page + 1) if self.page < self.pages else None


def _by_name(products):
    """Products by category, then by name, whatever the capitals (STOCK-53)."""
    return products.select_related("category").order_by(
        Lower("category__name"), Lower("name"), "pk"
    )


def _is_found(product, words):
    """Whether every typed word is in the product's name or its category, whatever the capitals
    (STOCK-53)."""
    names = f"{product.name}\n{product.category.name}".casefold()
    return all(word in names for word in words)


def _emptiest_first(rows):
    return sorted(rows, key=lambda row: row.share)


def _by_category(rows):
    """The rows under their categories, in the order they come."""
    groups = itertools.groupby(rows, key=lambda row: row.product.category)
    return [Shelf(category.name, list(shelf)) for category, shelf in groups]


def stock_list_for(workshop, branch, show="", search="", page=1):
    """The Stock list (STOCK-53): the products turned on, by category and then by name, 100 to a
    page, with how many of each are on this branch's shelf; and those turned off, closed under their
    count (STOCK-5).

    `show` lights a chip: Low stock, or Below zero, which is there only while a product is. One that
    is not there shows All. `search` looks in the whole list, so it lights All, and the chips still
    count every product. One query, however many products."""
    products = list(_by_name(on_the_shelf(workshop, branch)))
    rows = [OnTheShelf(product, product.on_the_shelf) for product in products if product.is_active]
    turned_off = [product for product in products if not product.is_active]
    any_turned_off = bool(turned_off)
    low = [row for row in rows if row.is_low]
    below = [row for row in rows if row.is_below_zero]
    chips = [
        Chip("", _("All"), len(rows)),
        Chip(LOW_STOCK, _("Low stock"), len(low), list_query(show=LOW_STOCK)),
    ]
    if below:
        chips.append(Chip(BELOW_ZERO, _("Below zero"), len(below), list_query(show=BELOW_ZERO)))
    # Read as the names are kept, so a letter stored in two parts is found too.
    typed = kept_as_typed(search).split()
    if typed or show not in {chip.key for chip in chips}:
        show = ""
    shown = {"": rows, LOW_STOCK: _emptiest_first(low), BELOW_ZERO: _emptiest_first(below)}[show]
    if typed:
        words = [word.casefold() for word in typed]
        shown = [row for row in shown if _is_found(row.product, words)]
        turned_off = [product for product in turned_off if _is_found(product, words)]
    found = one_page(shown, page, PRODUCTS_TO_A_PAGE)
    return StockList(
        count=len(rows),
        chips=[replace(chip, lit=chip.key == show) for chip in chips] if rows else [],
        show=show,
        search=" ".join(typed),
        found=found.paginator.count,
        shelves=[] if show else _by_category(found.object_list),
        rows=found.object_list if show else [],
        turned_off=turned_off,
        any_turned_off=any_turned_off,
        page=found.number,
        pages=found.paginator.num_pages,
    )


def list_page_of(workshop, product):
    """The page of the Stock list this product is on now, so the list can come back to its row once
    it is added."""
    turned_on = _by_name(Product.objects.for_workshop(workshop).filter(is_active=True))
    keys = list(turned_on.values_list("pk", flat=True))
    return keys.index(product.pk) // PRODUCTS_TO_A_PAGE + 1 if product.pk in keys else 1


# ---------------------------------------------------------------------------------------
# A product's stock history (STOCK-13)
# ---------------------------------------------------------------------------------------


def difference_words(difference, unit):
    """How many more or fewer were counted, with the unit: 3 pieces fewer, 1.2 litres less, or
    2 pieces more (STOCK-9)."""
    shown = {"shown": with_unit(abs(difference), unit)}
    if difference > 0:
        return _("%(shown)s more") % shown
    # Pieces are counted, and litres are measured.
    return (_("%(shown)s fewer") if unit == Unit.PIECE else _("%(shown)s less")) % shown


def signed(number):
    """By how many a number moved: +20, -6.5 or 0."""
    return f"+{quantity_words(number)}" if number > 0 else quantity_words(number)


@dataclass(frozen=True)
class HistoryRow:
    """One movement in a product's stock history, with the number after it (STOCK-13). A count's
    difference is read from the movements as they are now, so each row always explains the next: a
    purchase typed later, for a day before the count, may have filled it."""

    movement: StockMovement
    before: Decimal
    after: Decimal
    unit: str
    #: What it came from, when this person may see it: a purchase, named by its shop (STOCK-13).
    source: Source | None = None

    @property
    def is_count(self):
        return self.movement.kind == MovementKind.COUNTED

    @property
    def shown_counted(self):
        return with_unit(self.movement.quantity, self.unit)

    @property
    def difference(self):
        """How a count differs from the movements before it, in words; nothing when it does not."""
        moved = self.after - self.before
        return difference_words(moved, self.unit) if self.is_count and moved else ""

    @property
    def shown_change(self):
        return signed(self.after - self.before)

    @property
    def shown_after(self):
        return quantity_words(self.after)


@dataclass(frozen=True)
class StockHistory:
    """One page of a product's stock history, the newest first, and how many are on the shelf now
    (STOCK-13)."""

    shelf: OnTheShelf
    count: int
    rows: list
    page: int
    pages: int

    @property
    def previous_query(self):
        return list_query(page=self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return list_query(page=self.page + 1) if self.page < self.pages else None


def stock_history_of(workshop, branch, user, product, page=1):
    """All that moved a product on this branch's shelf, the newest first, 45 to a page, each with
    the number after it, and what it came from when this person may see it (STOCK-13). The whole
    history is walked, because each number stands on the ones before it. The same number of queries,
    however many movements."""
    walked = walk_of(workshop, branch, product)
    number = walked[-1].after if walked else ZERO
    walked.reverse()
    found = one_page(walked, page, HISTORY_PAGE_SIZE)
    keys = [row.step.key for row in found.object_list]
    movements = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_related("typed_by")
        .in_bulk(keys)
    )
    sources = sources_of(workshop, branch, user, keys)
    return StockHistory(
        shelf=OnTheShelf(product, number),
        count=found.paginator.count,
        rows=[
            HistoryRow(
                movements[row.step.key],
                row.before,
                row.after,
                product.unit,
                sources.get(row.step.key),
            )
            # One that someone took away since the walk was read is left out.
            for row in found.object_list
            if row.step.key in movements
        ],
        page=found.number,
        pages=found.paginator.num_pages,
    )


# ---------------------------------------------------------------------------------------
# Counting (STOCK-9, STOCK-12, STOCK-56)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CountList:
    """One page of Count stock: the Stock list again, with a box in each row (STOCK-9)."""

    shelves: list
    page: int
    pages: int

    @property
    def rows(self):
        return [row for shelf in self.shelves for row in shelf.rows]

    @property
    def previous_query(self):
        return list_query(page=self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return list_query(page=self.page + 1) if self.page < self.pages else None


def count_list_for(workshop, branch, page=1, keys=None):
    """The products to count, as the Stock list has them (STOCK-9): those turned on, 100 to a page.
    With `keys`, just those products, turned on or off, for a page that comes back with what was
    typed. One query."""
    products = _by_name(on_the_shelf(workshop, branch))
    products = products.filter(is_active=True) if keys is None else products.filter(pk__in=keys)
    rows = [OnTheShelf(product, product.on_the_shelf) for product in products]
    found = one_page(rows, page, PRODUCTS_TO_A_PAGE if keys is None else max(len(rows), 1))
    return CountList(
        shelves=_by_category(found.object_list),
        page=found.number,
        pages=found.paginator.num_pages,
    )


def count_was_saved(workshop, branch, key):
    """Whether a count was saved under this key already, so a page opened with it again needs a new
    one (STOCK-12)."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch)
    return moves.filter(count_key=key).exists()


@dataclass(frozen=True)
class TypedCount:
    """One product's box as it was sent: how many were counted, and what the system said as the page
    opened; None when the send does not say it (STOCK-12)."""

    product: uuid.UUID
    counted: Decimal
    said: Decimal | None


@dataclass(frozen=True)
class CountDiffers:
    """A product whose count is not what the system says: what the look before the save shows, and
    what the count's card shows as the number is typed (STOCK-9)."""

    product: Product
    counted: Decimal
    said: Decimal

    @property
    def difference(self):
        return difference_words(self.counted - self.said, self.product.unit)

    @property
    def is_more(self):
        """More than the system says: a purchase may not be typed yet, and a count would hide it."""
        return self.counted > self.said

    @property
    def shown_counted(self):
        return with_unit(self.counted, self.product.unit)

    @property
    def shown_said(self):
        return quantity_words(self.said)


@dataclass(frozen=True)
class CountLook:
    """What a count would change, before anything is saved (STOCK-9): each product that differs, and
    how many are as the system says."""

    differing: list
    same: int

    @property
    def has_more(self):
        return any(row.is_more for row in self.differing)


def moved_since(rows, typed):
    """The products of these boxes whose number is no longer what the page said as it opened, or
    that the send says nothing of, so they are to be counted again (STOCK-12)."""
    said = {count.product: count.said for count in typed}
    return [
        row.product for row in rows if row.product.pk in said and said[row.product.pk] != row.number
    ]


def look_at(rows, typed):
    """What these counts would change, over the numbers as `rows` has them."""
    counted = {count.product: count.counted for count in typed}
    looks = [
        CountDiffers(row.product, counted[row.product.pk], row.number)
        for row in rows
        if row.product.pk in counted
    ]
    differing = [look for look in looks if look.counted != look.said]
    return CountLook(differing, same=len(looks) - len(differing))


@dataclass(frozen=True)
class CountHistory:
    """One page of Count history (STOCK-56)."""

    count: int
    rows: list
    page: int
    pages: int

    @property
    def previous_query(self):
        return list_query(page=self.page - 1) if self.page > 1 else None

    @property
    def next_query(self):
        return list_query(page=self.page + 1) if self.page < self.pages else None


@dataclass(frozen=True)
class CountRow:
    """A count that differed, as Count history shows it: with what the system said when it was
    typed, as the person who counted saw it (STOCK-56)."""

    movement: StockMovement

    @property
    def product(self):
        return self.movement.product

    @property
    def shown_counted(self):
        return with_unit(self.movement.quantity, self.product.unit)

    @property
    def shown_said(self):
        return quantity_words(self.movement.said)

    @property
    def shown_change(self):
        return signed(self.movement.quantity - self.movement.said)


def count_history_for(workshop, branch, page=1):
    """Every count on this branch's shelf that was not what the system said, the newest first, 45 to
    a page (STOCK-56)."""
    differed = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(kind=MovementKind.COUNTED)
        .exclude(quantity=F("said"))
        .select_related("product__category", "typed_by")
        .order_by("-happened_at", "-pk")
    )
    found = one_page(differed, page, HISTORY_PAGE_SIZE)
    return CountHistory(
        count=found.paginator.count,
        rows=[CountRow(movement) for movement in found.object_list],
        page=found.number,
        pages=found.paginator.num_pages,
    )
