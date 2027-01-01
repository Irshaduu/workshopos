"""Reads for inventory: rules that read data, never change it (ADR-0005).

How many of a product are on the shelf, and what one of it costs, are never stored: they are worked
out from the product's stock movements each time they are read (STOCK-7, STOCK-45). PostgreSQL works
the number out for a whole list, in one query (on_the_shelf), and walk() for one product, movement
by movement, so its history can explain it. A test holds the two together (ADR-0046). The cost has
one working, the walk.
"""

import datetime
import itertools
import uuid
from collections import defaultdict, namedtuple
from dataclasses import dataclass, replace
from decimal import Decimal

from django.db.models import Case, DecimalField, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Lower
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.money import rounded, whole_percent
from apps.core.names import names_that_fit
from apps.core.pages import Chip, list_query, one_page
from apps.core.quantity import QUANTITY_PLACES, quantity_words
from apps.core.text import kept_as_typed, letters_and_digits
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

#: The products of the Stock list to a page (STOCK-53).
PRODUCTS_TO_A_PAGE = 100
#: The rows of a product's stock history, and of Count history, to a page (STOCK-13, STOCK-56).
HISTORY_PAGE_SIZE = 45
#: The name the Stock list's chip takes in its address, which list_query() writes from its `show`,
#: and its three chips beside All (STOCK-53).
SHOW = "show"
LOW_STOCK = "low"
BELOW_ZERO = "below"
COST_WENT_UP = "cost-went-up"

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
    """The product with this key, with its category and who typed its selling price, turned on or
    off. Any other record answers "not found"."""
    products = Product.objects.for_workshop(workshop)
    return get_object_or_404(products.select_related("category", "selling_price_typed_by"), pk=key)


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


def named_alike(workshop, name, but):
    """The other products a person may mean by this name, in every category: those whose letters and
    digits are the same, so 5W30 and 5W-30 are one oil (STOCK-3). `but` is the key of the product
    being saved, which is never one of them.

    Those turned on come first, then those of the very same name. Each says in `has_this_name`
    whether its name is that: PostgreSQL reads it, whatever the capitals, as its own rule that a
    category has a name once does. One query, which reads every product's name."""
    products = (
        Product.objects.for_workshop(workshop)
        .select_related("category")
        .alias(small=Lower("name"))
        .annotate(has_this_name=Q(small=Lower(Value(kept_as_typed(name)))))
        .order_by("-is_active", "-has_this_name", Lower("category__name"), "small", "pk")
    )
    key = letters_and_digits(name)
    return [one for one in products.exclude(pk=but) if letters_and_digits(one.name) == key]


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


@dataclass(frozen=True)
class CategoriesOffered:
    """What the Category box of a product's card offers (NAME-25, NAME-26)."""

    names: list[str]
    #: What was typed, as it would be kept, when no category a person can see has that name.
    new: str = ""


def categories_offered(workshop, typed):
    """The categories that fit what was typed, from A to Z, or all of them while nothing is
    (NAME-25). A name that none of them has is a new category, and is said to be one before it is
    saved, as the save would read it (NAME-26, STOCK-2)."""
    there = list(categories_with_products(workshop))
    name = kept_as_typed(typed)
    return CategoriesOffered(
        names=names_that_fit(name, [category.name for category in there]),
        new="" if category_named(workshop, name) in there else name,
    )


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
            system_said=Subquery(last_count.values("said")[:1]),
        )
        .annotate(
            on_the_shelf=Coalesce("counted", ZERO, output_field=NUMBER)
            + Coalesce(Subquery(since), ZERO, output_field=NUMBER)
        )
    )


#: One movement as the walk reads it. `cost` is what goods that came in cost, None for a use and a
#: count.
Step = namedtuple("Step", ["key", "kind", "quantity", "happened_at", "typed_at", "cost"])


def worth_of(quantity, cost_per_unit):
    """What so many are worth, with no sign, rounded half up to the paisa here, where the figure is
    shown or added up, and never before (STOCK-38). None while what one costs is not known, never 0
    (STOCK-42)."""
    return None if cost_per_unit is None else rounded(abs(quantity) * cost_per_unit)


@dataclass(frozen=True)
class Walked:
    """One movement of a product, with how many were there before it and after it, and what one of
    them cost after it, at full precision: None while that is not known (STOCK-38, STOCK-42)."""

    step: Step
    before: Decimal
    after: Decimal
    cost_per_unit: Decimal | None

    @property
    def worth(self):
        """The movement in rupees: what its goods cost; and for a use or a count, as many as it
        moved at what one cost at its own moment, which neither changes (STOCK-40, STOCK-43)."""
        if self.step.kind == MovementKind.CAME_IN:
            return self.step.cost
        return worth_of(self.after - self.before, self.cost_per_unit)


def walk(steps):
    """Walks a product's movements in the order they happened, and answers with each, the number it
    left and what one cost then (STOCK-7, STOCK-38). A count holds: whatever was there is in it
    already, so it starts the number again (STOCK-10), and leaves the cost as it was (STOCK-43). The
    same movements always give the same answer, whatever order they were typed in."""
    number, cost, walked = ZERO, None, []
    in_order = sorted(
        steps, key=lambda step: (step.happened_at, PLACE[step.kind], step.typed_at, step.key)
    )
    # The goods of one moment join as one, so neither is first (STOCK-39, STOCK-46).
    for (_moment, kind), some in itertools.groupby(
        in_order, key=lambda step: (step.happened_at, step.kind)
    ):
        together = list(some)
        if kind == MovementKind.CAME_IN:
            cost = cost_once_joined(number, cost, together)
        for step in together:
            before = number
            if kind == MovementKind.COUNTED:
                number = step.quantity
            elif kind == MovementKind.CAME_IN:
                number += step.quantity
            else:
                number -= step.quantity
            walked.append(Walked(step, before, number, cost))
    return walked


def cost_once_joined(number, cost, goods):
    """What one costs once these goods, all of one moment, have joined the `number` that were there
    at `cost` each: the average of what was really paid (STOCK-32, STOCK-39).

    With none there, or fewer than none, every one now there came with them, so they take their own
    price, and free goods cost 0. When what was there has no known cost, all of it takes the first
    price that comes. Free goods alone are no such price: they say nothing of what the others cost,
    and not known is never 0 (STOCK-42)."""
    came, paid = sum(step.quantity for step in goods), sum(step.cost for step in goods)
    if number > 0 and cost is not None:
        return (number * cost + paid) / (number + came)
    return paid / came if number <= 0 or paid else None


def steps_of(workshop, branch, **only):
    """The stock movements of some products on this branch's shelf, as the walk reads them, by the
    product's key. One query, however many products."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch).filter(**only)
    found = defaultdict(list)
    for product, *step in moves.values_list("product", "pk", *Step._fields[1:]):
        found[product].append(Step(*step))
    return found


def costs_per_unit(workshop, branch, products):
    """What one of each of these products, named by its key, costs now, by that key (STOCK-32). One
    that nothing moved is not in it, and one whose cost is not known is None. One query."""
    steps = steps_of(workshop, branch, product__in=products)
    return {product: walk(some)[-1].cost_per_unit for product, some in steps.items()}


# ---------------------------------------------------------------------------------------
# What is left on each one, and Cost went up (STOCK-51, STOCK-52)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Prices:
    """A product's three prices per unit, for a role that sees them (STOCK-51): what it costs, None
    while that is not known, what it is sold for, None when none is typed, and what is then left on
    each one. Only to read: nothing reads the percent."""

    selling_price: Decimal | None
    cost_per_unit: Decimal | None

    @property
    def shown_cost(self):
        """The cost per unit to the paisa."""
        return None if self.cost_per_unit is None else rounded(self.cost_per_unit)

    @property
    def left(self):
        """The selling price less the cost as it is shown, so the three figures always add up.
        Below zero the product is sold below its cost. None while one of the two is missing."""
        if self.shown_cost is None or self.selling_price is None:
            return None
        return self.selling_price - self.shown_cost

    @property
    def is_loss(self):
        return self.left is not None and self.left < 0

    @property
    def shown_left(self):
        """How much, with no minus: the page says in a word whether it is a profit or a loss."""
        return abs(self.left)

    @property
    def percent(self):
        """The same as a percent of the cost, v1's markup and never a margin: a whole one, rounded
        half up. None when there is no cost to compare with, as for free goods."""
        if self.left is None or not self.shown_cost:
            return None
        return whole_percent(self.shown_left, self.shown_cost)


#: What one cost went up when it is above the one before by more than 2% (STOCK-52).
WENT_UP_ABOVE = Decimal("1.02")


@dataclass(frozen=True)
class CostWentUp:
    """Why a product is marked Cost went up (STOCK-52): its selling price, what one cost before, and
    what one cost on each of its last two purchases, the older first."""

    selling_price: Decimal
    before: Decimal
    last_two: tuple[Decimal, Decimal]
    #: Whether a purchase was typed before the selling price, so `before` is what one cost then.
    #: With none, as for a new product, it is what one cost on the first purchase after it.
    was_known: bool

    @property
    def shown_before(self):
        return rounded(self.before)

    @property
    def shown_last_two(self):
        """The last two prices to the paisa: one figure when both are the same."""
        older, newest = map(rounded, self.last_two)
        return [newest] if older == newest else [older, newest]

    @property
    def now(self):
        """What one cost on the last purchase, to the paisa."""
        return rounded(self.last_two[-1])

    @property
    def by(self):
        """How many times the old price the last one is, so the biggest rise comes first."""
        return self.last_two[-1] / self.before

    @property
    def percent(self):
        """How much more that is, as a whole percent of the old price, from the two as they are
        shown, so the three figures agree (STOCK-53). None when the old one is under half a paisa,
        which shows as 0."""
        if not self.shown_before:
            return None
        return whole_percent(self.now - self.shown_before, self.shown_before)

    @property
    def seen(self):
        """All that the mark says, in a few figures, which Keep sends back, so a yes is about what
        the person saw."""
        figures = (self.selling_price, self.shown_before, *map(rounded, self.last_two))
        return " ".join(f"{figure:.2f}" for figure in figures)


def cost_went_up(product, steps):
    """Why this product is marked Cost went up, None when it is not, from its movements on one
    branch's shelf (STOCK-52): its last two purchases were both typed after its selling price, and
    each cost over 2% more per unit than the last one typed before it. With none typed before it, as
    for a new product, they are compared with the first one after it.

    Before and after go by when a purchase was first typed, because that is what the person who
    typed the selling price could not know yet. Which purchase is the last goes by the day its goods
    stand on. What stands on one day is one purchase: one bill with two can sizes is one, and so are
    two bills. But of one day, what was typed before the selling price and what was typed after it
    are two. Free goods are no price (STOCK-23)."""
    if product.selling_price is None:
        return None
    bought = defaultdict(list)
    for step in steps:
        if step.kind == MovementKind.CAME_IN and step.cost:
            is_since = step.typed_at > product.selling_price_typed_at
            bought[timezone.localdate(step.happened_at), is_since].append(step)
    purchases = [(_price_per_unit(bought[one]), one[1]) for one in sorted(bought)]
    if not purchases:
        return None
    known = [price for price, is_since in purchases if not is_since]
    before = known[-1] if known else purchases[0][0]
    last_two = tuple(price for price, _is_since in purchases[-2:])
    # The one they are compared with may be one of these two itself, when only one was bought since.
    # Then the two are never both above it, and nothing is marked.
    if min(last_two) <= before * WENT_UP_ABOVE:
        return None
    return CostWentUp(product.selling_price, before, last_two, was_known=bool(known))


def _price_per_unit(goods):
    """What one of these goods cost, together."""
    return sum(step.cost for step in goods) / sum(step.quantity for step in goods)


def cost_went_up_of(workshop, branch, product):
    """Why one product is marked Cost went up on this branch's shelf; None when it is not."""
    return costs_went_up(workshop, branch, [product]).get(product.pk)


def costs_went_up(workshop, branch, products):
    """The products among these whose cost went up (STOCK-52), each with why, by the product's key.
    One query, which reads every purchase of those with a selling price. Measured on the laptop for
    100 products with 3,000 purchases in 5 years (2026-12-19): 26 ms; at ten times that 0.4 s, where
    the list's own numbers take as long."""
    priced = {product.pk: product for product in products if product.selling_price is not None}
    steps = steps_of(workshop, branch, product__in=priced, kind=MovementKind.CAME_IN)
    marks = {key: cost_went_up(priced[key], some) for key, some in steps.items()}
    return {key: mark for key, mark in marks.items() if mark is not None}


# ---------------------------------------------------------------------------------------
# Goods that come in, and the last count of them (STOCK-10, STOCK-11, STOCK-46)
# ---------------------------------------------------------------------------------------


def start_of(day):
    """The first moment of a day, India time. The goods of a bill of that day stand there, before
    all that was used or counted on it (STOCK-46)."""
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def right_after(moment):
    """The next moment there is: where goods stand that came after a count, though their bill is
    older (STOCK-11)."""
    return moment + A_MOMENT


@dataclass(frozen=True)
class Placed:
    """Goods of a purchase as they stand on the shelf: how many of a product, named by its key, and
    from which moment (STOCK-46)."""

    product: uuid.UUID
    quantity: Decimal
    happened_at: datetime.datetime


@dataclass(frozen=True)
class ShelfThen:
    """A product's shelf without some goods of it: what it says now, what it would say then, and its
    last count, when that was, how many were there and what the system said just before it, None
    when it was never counted. A count holds, so goods that stand before it move no number
    (STOCK-10)."""

    product: Product
    now: Decimal
    then: Decimal
    counted_at: datetime.datetime | None = None
    counted: Decimal | None = None
    system_said: Decimal | None = None

    def holds(self, happened_at):
        """Whether the product was counted after this moment, so goods there are in the count."""
        return self.counted_at is not None and happened_at <= self.counted_at

    @property
    def counted_on(self):
        """The day of that count, India time."""
        return timezone.localdate(self.counted_at)

    @property
    def missing(self):
        """How many fewer that count found than the system said, 0 for as many or more."""
        return ZERO if self.system_said is None else max(self.system_said - self.counted, ZERO)

    def is_counted_since(self, day):
        """Whether that count is of this day or later, so a bill of it cannot say whether its goods
        came before it (STOCK-11)."""
        return self.counted_at is not None and self.counted_at >= start_of(day)

    @property
    def shown_now(self):
        """What the shelf says, with the unit, in a sentence: 12 litres."""
        return with_unit(self.now, self.product.unit)

    @property
    def shown_then(self):
        """What it would then say, the same way."""
        return with_unit(self.then, self.product.unit)


def shelves_then(workshop, branch, products, *, gone=()):
    """What the shelf would say of each of these products, by its key, once the goods in `gone` are
    taken away (STOCK-11, STOCK-28, STOCK-48). It reads the numbers as on_the_shelf() does, so a
    page never says two numbers for one product. One query."""
    found = {}
    for product in on_the_shelf(workshop, branch).filter(pk__in=products):
        now = product.on_the_shelf
        count = product.counted_at, product.counted, product.system_said
        shelf = ShelfThen(product, now, now, *count)
        moved = sum(
            goods.quantity
            for goods in gone
            if goods.product == product.pk and not shelf.holds(goods.happened_at)
        )
        found[product.pk] = replace(shelf, then=now - moved)
    return found


def counted_when(workshop, branch, products):
    """When each of these products was counted, every time, by its key. One query."""
    counts = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(product__in=products, kind=MovementKind.COUNTED)
    )
    found = defaultdict(list)
    for product, moment in counts.order_by().values_list("product", "happened_at"):
        found[product].append(moment)
    return found


@dataclass(frozen=True)
class ProductsFound:
    """What a search for one product found: the first few, and whether more match (STOCK-22)."""

    products: list
    has_more: bool


def products_found(workshop, search, most):
    """The products turned on that have every typed word in their name or their category, by
    category and then by name, as the Stock list's search finds them (STOCK-53), and at most `most`
    of them: for a page that takes one from a few, like a new purchase (STOCK-22). None while
    nothing is typed that a name can hold."""
    words = words_to_find(search)
    if not words:
        return None
    products = _by_name(Product.objects.for_workshop(workshop).filter(is_active=True))
    # One more than is shown says whether there are more.
    found = list(itertools.islice((one for one in products if _is_found(one, words)), most + 1))
    return ProductsFound(found[:most], has_more=len(found) > most)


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
    """A product and how many of it are on the shelf, with what that says (STOCK-8, STOCK-14), and
    why its cost went up, for a role that sees prices (STOCK-52)."""

    product: Product
    number: Decimal
    went_up: CostWentUp | None = None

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
    first, and so is Cost went up, the biggest rise first."""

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


def words_to_find(search):
    """The words of a search as they are looked for: their letters and digits alone, so 5W30 and
    5w-30 find one oil. A word with neither, like a dash, counts for nothing (STOCK-53)."""
    return [word for word in map(letters_and_digits, search.split()) if word]


def _is_found(product, words):
    """Whether every one of these words is in the product's name or its category, whatever the
    capitals, the spaces and the signs there (STOCK-53)."""
    names = f"{letters_and_digits(product.name)}\n{letters_and_digits(product.category.name)}"
    return all(word in names for word in words)


def _emptiest_first(rows):
    return sorted(rows, key=lambda row: row.share)


def _waiting_chip(key, name, rows):
    """A chip whose products wait for someone, to buy, to type a bill or to look at a price: its
    count stands in a bubble while there is any (STOCK-53)."""
    return Chip(key, name, len(rows), list_query(show=key), waits=bool(rows))


def _by_category(rows):
    """The rows under their categories, in the order they come."""
    groups = itertools.groupby(rows, key=lambda row: row.product.category)
    return [Shelf(category.name, list(shelf)) for category, shelf in groups]


def stock_list_for(workshop, branch, show="", search="", page=1, *, with_prices=False):
    """The Stock list (STOCK-53): the products turned on, by category and then by name, 100 to a
    page, with how many of each are on this branch's shelf; and those turned off, closed under their
    count (STOCK-5).

    `show` lights a chip: Low stock, or one that is there only while a product is in it: Below zero
    and, `with_prices`, for a role that sees them, Cost went up (STOCK-52). One that is not there
    shows All. `search` looks in the whole list, so it lights All, and the chips still count every
    product. One query, however many products, and one more for the prices."""
    products = list(_by_name(on_the_shelf(workshop, branch)))
    turned_on = [product for product in products if product.is_active]
    marks = costs_went_up(workshop, branch, turned_on) if with_prices else {}
    rows = [
        OnTheShelf(product, product.on_the_shelf, marks.get(product.pk)) for product in turned_on
    ]
    turned_off = [product for product in products if not product.is_active]
    any_turned_off = bool(turned_off)
    low = [row for row in rows if row.is_low]
    below = [row for row in rows if row.is_below_zero]
    dearer = sorted(
        (row for row in rows if row.went_up), key=lambda row: row.went_up.by, reverse=True
    )
    chips = [Chip("", _("All"), len(rows)), _waiting_chip(LOW_STOCK, _("Low stock"), low)]
    if below:
        chips.append(_waiting_chip(BELOW_ZERO, _("Below zero"), below))
    if dearer:
        chips.append(_waiting_chip(COST_WENT_UP, _("Cost went up"), dearer))
    words = words_to_find(search)
    if words or show not in {chip.key for chip in chips}:
        show = ""
    shown = {
        "": rows,
        LOW_STOCK: _emptiest_first(low),
        BELOW_ZERO: _emptiest_first(below),
        COST_WENT_UP: dearer,
    }[show]
    if words:
        shown = [row for row in shown if _is_found(row.product, words)]
        turned_off = [product for product in turned_off if _is_found(product, words)]
    found = one_page(shown, page, PRODUCTS_TO_A_PAGE)
    return StockList(
        count=len(rows),
        chips=[replace(chip, lit=chip.key == show) for chip in chips] if rows else [],
        show=show,
        # As it was typed, for its box and the address. One that looks for nothing is no search.
        search=kept_as_typed(search) if words else "",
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
    difference, and what that is worth, are read from the movements as they are now, so each row
    always explains the next: a purchase typed later, for a day before the count, may have filled
    it."""

    movement: StockMovement
    walked: Walked
    unit: str
    #: What it came from, when this person may see it: a purchase, named by its shop (STOCK-13).
    source: Source | None = None

    @property
    def after(self):
        return self.walked.after

    @property
    def is_count(self):
        return self.movement.kind == MovementKind.COUNTED

    @property
    def is_goods(self):
        return self.movement.kind == MovementKind.CAME_IN

    @property
    def shown_paid(self):
        """What was paid for one of the goods that came in, with its share of the bill's GST and of
        its discount, to the paisa; 0 for free goods (STOCK-44). Never called cost there: that is
        the average (STOCK-51)."""
        return rounded(self.movement.cost / self.movement.quantity)

    @property
    def worth(self):
        """What a count found more or less, in rupees (STOCK-43); nothing while the cost is not
        known."""
        return self.walked.worth

    @property
    def shown_counted(self):
        return with_unit(self.movement.quantity, self.unit)

    @property
    def difference(self):
        """How a count differs from the movements before it, in words; nothing when it does not."""
        moved = self.after - self.walked.before
        return difference_words(moved, self.unit) if self.is_count and moved else ""

    @property
    def said_then(self):
        """What the system said when this count was typed, where it says another number now, because
        a bill of an earlier day was typed since; else nothing (STOCK-13)."""
        said = self.movement.said
        return quantity_words(said) if self.is_count and said != self.walked.before else ""

    @property
    def shown_change(self):
        return signed(self.after - self.walked.before)

    @property
    def shown_after(self):
        return quantity_words(self.after)


@dataclass(frozen=True)
class StockHistory:
    """One page of a product's stock history, the newest first, with how many are on the shelf now,
    and what one costs now, None while that is not known (STOCK-13, STOCK-32)."""

    shelf: OnTheShelf
    cost_per_unit: Decimal | None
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
    history is walked, because each number, and each cost, stands on the ones before it. The same
    number of queries, however many movements."""
    steps = steps_of(workshop, branch, product=product)[product.pk]
    walked = walk(steps)
    number, cost = (walked[-1].after, walked[-1].cost_per_unit) if walked else (ZERO, None)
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
        # Nobody sells a turned-off product, so nothing is marked on it.
        shelf=OnTheShelf(
            product, number, cost_went_up(product, steps) if product.is_active else None
        ),
        cost_per_unit=cost,
        count=found.paginator.count,
        rows=[
            HistoryRow(movements[row.step.key], row, product.unit, sources.get(row.step.key))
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


def count_was_saved(workshop, branch, key):
    """Whether a count was saved under this key already, so a card opened with it again would be
    refused (STOCK-12)."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch)
    return moves.filter(count_key=key).exists()


@dataclass(frozen=True)
class TypedCount:
    """One product's count as it was sent: how many were counted, and what the system said as the
    card opened; None when the send does not say it (STOCK-12)."""

    product: uuid.UUID
    counted: Decimal
    said: Decimal | None


@dataclass(frozen=True)
class CountLook:
    """What the number typed on a count's card would change, over what the system says now
    (STOCK-9). `cost_per_unit` is what one costs now, for a role that sees prices; None for another
    role, or while it is not known."""

    product: Product
    counted: Decimal
    said: Decimal
    cost_per_unit: Decimal | None = None

    @property
    def difference(self):
        """How many more or fewer, in words; nothing when the count is as the system says."""
        differs = self.counted - self.said
        return difference_words(differs, self.product.unit) if differs else ""

    @property
    def worth(self):
        """What the difference is worth, in rupees (STOCK-43)."""
        return worth_of(self.counted - self.said, self.cost_per_unit)

    @property
    def is_more(self):
        """More than the system says: a purchase may not be typed yet, and a count would hide it."""
        return self.counted > self.said


def look_at(workshop, branch, shelf, counted, *, with_cost=False):
    """What this many counted would change on a product's shelf; `with_cost`, for a role that sees
    it, also what the difference is worth (STOCK-9). One query, for the cost alone."""
    look = CountLook(shelf.product, counted, shelf.number)
    if with_cost and look.difference:
        costs = costs_per_unit(workshop, branch, [shelf.product.pk])
        look = replace(look, cost_per_unit=costs.get(shelf.product.pk))
    return look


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
    """A count that differed, as Count history shows it (STOCK-56): what the system said when it
    was typed, as the person who counted saw it, and how it differs from the movements before it as
    they are now, as on the product's own page (STOCK-13). A bill typed since may have filled it."""

    movement: StockMovement
    walked: Walked
    #: Whether this person sees what a product costs, so what the difference is worth.
    with_cost: bool = False

    @property
    def worth(self):
        """What it differs by now is worth, at the cost of its moment; nothing while that is not
        known, or for a role that sees no cost (STOCK-43)."""
        return self.walked.worth if self.with_cost else None

    @property
    def says_now(self):
        """What the system says now before the count, where that is not what it said then; else
        nothing."""
        before = self.walked.before
        return quantity_words(before) if before != self.movement.said else ""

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
        return signed(self.walked.after - self.walked.before)


def count_history_for(workshop, branch, page=1, *, with_costs=False):
    """Every count on this branch's shelf that was not what the system said, the newest first, 45 to
    a page (STOCK-56), each with how it differs now; `with_costs`, for a role that sees them, also
    what that is worth. Its products are walked for that, in one more query."""
    differed = (
        StockMovement.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(kind=MovementKind.COUNTED)
        .exclude(quantity=F("said"))
        .select_related("product__category", "typed_by")
        .order_by("-happened_at", "-pk")
    )
    found = one_page(differed, page, HISTORY_PAGE_SIZE)
    products = {movement.product_id for movement in found.object_list}
    walked = {}
    for steps in steps_of(workshop, branch, product__in=products).values():
        walked |= {row.step.key: row for row in walk(steps)}
    return CountHistory(
        count=found.paginator.count,
        rows=[CountRow(one, walked[one.pk], with_costs) for one in found.object_list],
        page=found.number,
        pages=found.paginator.num_pages,
    )
