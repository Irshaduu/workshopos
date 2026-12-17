"""Reads for suppliers: rules that read data, never change it (ADR-0005).

What is to pay to a shop has one home here, ShopMoney, worked out from its rows each time it is
read (SHOP-40): the Spare shops list, a shop's page, its paid marks, its statement, Pay and Turn
off all ask it (SHOP-42).
"""

import datetime
import itertools
import uuid
from collections import defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal
from urllib.parse import urlencode

from django.db import models
from django.db.models import Count, F, Max, Q, Sum, Value, Window
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.audit.models import Change
from apps.audit.selectors import kept_change, kept_delete, limits, money_change_refusal
from apps.core.money import PaymentMethod
from apps.core.pages import PAGE, one_page
from apps.core.periods import PERIOD, Chosen, Period
from apps.core.text import named_file
from apps.suppliers.models import PAID_BY, Shop, ShopDiscount, ShopPart, ShopPayment

ZERO = Decimal("0")

#: The periods of a shop's page, every one, This year first, as v1's shop ledgers (SHOP-45,
#: PERIOD-2).
SHOP_PERIODS = tuple(Period.values)
SHOP_FIRST_PERIOD = Period.THIS_YEAR
#: The parts of a shop's purchase history to a page, as v1 (SHOP-46).
HISTORY_PAGE_SIZE = 45
#: The name the history's switch takes in the page's address (SHOP-28).
SEEN_BY = "by"
#: The order the payments cover the parts in: by the day ordered, then by when they were typed
#: (SHOP-63).
OLDEST_FIRST = ("ordered_on", "typed_at", "pk")
#: Parts, the newest ordered first, and of one day the newest typed: the same order turned round,
#: so the paid marks read in order down the page (SHOP-35, SHOP-46).
NEWEST_FIRST = tuple(f"-{column}" for column in OLDEST_FIRST)
#: The payments and discounts to a page of their card, v1's own (SHOP-47).
PAYMENTS_PAGE_SIZE = 15
#: The most lines of one statement, about 40 pages (SHOP-88). Its PDF is laid out in memory, about
#: 0.2 MB for each line (measured on 2026-12-17), so one with no limit could stop a small server.
STATEMENT_LINES = 1000
#: What a refusal says first (CHANGE-12): of a payment or a discount (SHOP-61), and of a part paid
#: on the spot (SHOP-71).
TYPED_AGO = _("Typed %(ago)s.")
PRICE_TYPED_AGO = _("Its price was typed %(ago)s.")
#: What such a part's payment says in place of its Delete (SHOP-71).
PAID_WITH_ITS_PART = _("Paid with its part. Change or delete the part instead.")


class SeenBy(models.TextChoices):
    """The day a shop's purchase history is seen by, v1's switch (SHOP-28). Ordered comes first,
    because the shop's own bill has that day."""

    ORDERED = "ordered", _("Ordered")
    RECEIVED = "received", _("Received")


def shop_of(workshop, key, **only):
    """The shop with this key, turned on or off. Any other record answers "not found"
    (SHOP-3, SHOP-12). Edit shop and Turn off ask for one that is not Cash purchase
    (SHOP-67)."""
    return get_object_or_404(Shop.objects.for_workshop(workshop).filter(**only), pk=key)


def saved_shop(workshop, key):
    """The shop saved under this key; None when none is. A form that makes a new record asks
    this first (SHOP-6)."""
    return Shop.objects.for_workshop(workshop).filter(pk=key).first()


def shops_to_choose(workshop):
    """The shops a part may be bought from: those turned on, by name (SHOP-14), and Cash purchase
    last, because it is for a part from none of them (SHOP-66)."""
    turned_on = Shop.objects.for_workshop(workshop).filter(is_active=True)
    return turned_on.order_by("is_cash_purchase", Lower("name"))


def has_cash_purchase(workshop):
    """Whether the workshop's Cash purchase is made yet (SHOP-68)."""
    return Shop.objects.for_workshop(workshop).filter(is_cash_purchase=True).exists()


def saved_record(workshop, branch, model, key):
    """The shop part, the payment or the discount saved under this key, with its shop; None when
    none is. Another branch's is not found (SHOP-3)."""
    return (
        model.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_related("shop")
        .filter(pk=key)
        .first()
    )


def saved_part(workshop, branch, key):
    """The part saved under this key, with its shop; None when none is. A form that makes a new
    record asks this first (SHOP-33)."""
    return saved_record(workshop, branch, ShopPart, key)


def was_deleted(workshop, branch, key, *models):
    """Whether a record saved under this key was deleted since. Its key stays used, so an old page
    never saves it a second time (SHOP-33, SHOP-54)."""
    return any(kept_delete(workshop, branch, model.CHANGED_AS, key) is not None for model in models)


# ---------------------------------------------------------------------------------------
# A part paid on the spot (SHOP-69 to SHOP-71)
# ---------------------------------------------------------------------------------------


def paid_on_the_spot(workshop, branch, part):
    """The payment made with a part at Cash purchase; None while the part is not priced, for a free
    one, and at any other shop (SHOP-69)."""
    if not part.shop.is_cash_purchase:
        return None
    return ShopPayment.objects.for_workshop(workshop).for_branch(branch).filter(part=part).first()


def is_as_typed(part, payment, typed):
    """Whether a part holds just what a form typed, every box the form has, so a send that brings
    nothing new is a double tap (SHOP-33). Floor's has no price, so one Office typed since is no
    difference (SHOP-32). How a part was paid counts while it has its `payment` (SHOP-69)."""
    if any(getattr(part, box) != value for box, value in typed.items() if box != PAID_BY):
        return False
    return payment is None or PAID_BY not in typed or payment.method == typed[PAID_BY]


def kept_payment(figures):
    """How a part was paid on the spot, and how much, from the figures of its kept change; None when
    they hold no payment (SHOP-71)."""
    return next(
        (
            (PaymentMethod(name), amount)
            for name, amount in figures.items()
            if name in PaymentMethod.values and amount is not None
        ),
        None,
    )


@dataclass(frozen=True)
class SavedCard:
    """What a part's card saved under its key: the change it kept, the payment of a price it typed
    at Cash purchase, or both, when the part was free before (SHOP-30, SHOP-69)."""

    kept: Change | None
    payment: ShopPayment | None


def saved_by_card(workshop, branch, part, change_key):
    """What a part's card saved already under its key; None for a card not saved yet (SHOP-33). A
    first price keeps no change (CHANGE-7), so at Cash purchase its payment is all that says it was
    saved. A key kept for another part is not found."""
    kept = kept_change(workshop, branch, change_key)
    if kept is not None and kept.record_key != part.pk:
        raise Http404
    payment = paid_on_the_spot(workshop, branch, part)
    if payment is not None and payment.pk != change_key:
        payment = None
    return SavedCard(kept, payment) if kept or payment else None


# ---------------------------------------------------------------------------------------
# What is to pay to a shop (SHOP-40 to SHOP-42)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShopMoney:
    """A shop's figures, over all time, because a debt is not a period (SHOP-40, SHOP-44): how
    many parts were bought from it, their amounts added up, how many are not priced, the day the
    last one was ordered, what was paid to it, and what it let the workshop off. A shop with no
    rows yet has them all at nothing."""

    items: int = 0
    purchased: Decimal = ZERO
    not_priced: int = 0
    last_ordered: datetime.date | None = None
    #: Cash only: a discount is never in it (SHOP-55).
    paid: Decimal = ZERO
    discount: Decimal = ZERO

    @property
    def covered(self):
        """What the payments and the discounts cover together, the oldest parts first (SHOP-63)."""
        return self.paid + self.discount

    @property
    def balance(self):
        """What was bought, less what was paid and what was let off (SHOP-40). Below zero, the
        shop holds an advance."""
        return self.purchased - self.covered

    @property
    def to_pay(self):
        """What the workshop still owes the shop, never below zero (SHOP-41)."""
        return max(self.balance, ZERO)

    @property
    def advance(self):
        """What was paid beyond what was bought, never with a minus (SHOP-41)."""
        return max(-self.balance, ZERO)


def _rows_of(workshop, branch, **only):
    """The rows a shop's balance is worked out from, in this branch: the parts, the payments and
    the discounts (SHOP-40)."""
    return (
        ShopPart.objects.for_workshop(workshop).for_branch(branch).filter(**only),
        ShopPayment.objects.for_workshop(workshop).for_branch(branch).filter(**only),
        ShopDiscount.objects.for_workshop(workshop).for_branch(branch).filter(**only),
    )


def _money_by(group, parts, payments, discounts):
    """The figures these rows make for each shop, or for each branch, by its key: three queries,
    however many rows (SHOP-42). A part not priced has no amount, so it adds nothing (SHOP-22)."""
    asked = (
        parts.order_by()
        .values(group)
        .annotate(
            items=Count("pk"),
            purchased=Sum("amount", default=ZERO),
            not_priced=Count("pk", filter=Q(shop_price__isnull=True)),
            last_ordered=Max("ordered_on"),
        ),
        payments.order_by().values(group).annotate(paid=Sum("amount")),
        discounts.order_by().values(group).annotate(discount=Sum("amount")),
    )
    figures = defaultdict(dict)
    for rows in asked:
        for row in rows:
            figures[row.pop(group)].update(row)
    return {key: ShopMoney(**found) for key, found in figures.items()}


def money_of(workshop, branch, shop):
    """One shop's figures in this branch (SHOP-3, SHOP-40)."""
    return _money_by("shop", *_rows_of(workshop, branch, shop=shop)).get(shop.pk, ShopMoney())


#: The figure of a shop that each of its records counts in (SHOP-40).
COUNTED_IN = {ShopPart: "purchased", ShopPayment: "paid", ShopDiscount: "discount"}


def money_without(workshop, branch, record):
    """A shop's figures as they would be without this part, payment or discount, for the question
    before it is deleted (SHOP-31, SHOP-62)."""
    money = money_of(workshop, branch, record.shop)
    figure = COUNTED_IN[type(record)]
    return replace(money, **{figure: getattr(money, figure) - (record.amount or ZERO)})


def money_with(money, record):
    """A shop's figures with one more of its parts, payments or discounts counted in: what
    _money_by() adds up for all of them at once, one record at a time, for the statement's what is
    to pay after each line (SHOP-72). The records come in the order of their days."""
    figure = COUNTED_IN[type(record)]
    counted = {figure: getattr(money, figure) + (record.amount or ZERO)}
    if isinstance(record, ShopPart):
        counted |= {
            "items": money.items + 1,
            "not_priced": money.not_priced + (not record.is_priced),
            "last_ordered": record.ordered_on,
        }
    return replace(money, **counted)


def to_pay_everywhere(workshop, shop):
    """What is to pay to a shop in every branch: Turn off asks this, because it turns the shop off
    for them all (SHOP-10). Each branch's own is added up, so an advance one branch paid never
    hides what another still has to pay."""
    # not for_branch: a shop is shared, so what any branch owes it keeps it turned on.
    parts = ShopPart.objects.for_workshop(workshop).filter(shop=shop)
    # not for_branch: as its parts.
    payments = ShopPayment.objects.for_workshop(workshop).filter(shop=shop)
    # not for_branch: as its parts.
    discounts = ShopDiscount.objects.for_workshop(workshop).filter(shop=shop)
    by_branch = _money_by("branch", parts, payments, discounts)
    return sum((money.to_pay for money in by_branch.values()), ZERO)


@dataclass(frozen=True)
class ListedShop:
    """One shop's card on the Spare shops list, with its figures (SHOP-15)."""

    shop: Shop
    money: ShopMoney


@dataclass(frozen=True)
class SpareShops:
    """The Spare shops list (SHOP-13 to SHOP-17): the shops turned on, those turned off, and Cash
    purchase, None while the workshop has none (SHOP-68). It is in no count and no figure of the
    others: each part there is paid with its price, so nothing is ever to pay (SHOP-71)."""

    turned_on: list
    turned_off: list
    cash_purchase: ListedShop | None = None

    @property
    def _shops(self):
        return [*self.turned_on, *self.turned_off]

    @property
    def to_pay(self):
        """What is to pay to every shop together: each shop's own To pay, so an advance at one
        never lowers what the others are owed (SHOP-15)."""
        return sum((row.money.to_pay for row in self._shops), ZERO)

    @property
    def shops_to_pay(self):
        """How many shops something is to pay to (SHOP-15)."""
        return sum(row.money.to_pay > 0 for row in self._shops)

    @property
    def advance(self):
        """What the shops with an advance hold, together (SHOP-15)."""
        return sum((row.money.advance for row in self._shops), ZERO)

    @property
    def shops_with_advance(self):
        """How many shops hold an advance (SHOP-15)."""
        return sum(row.money.advance > 0 for row in self._shops)


def spare_shops_for(workshop, branch):
    """The workshop's spare shops with their figures in this branch. Those turned on come in the
    order they were last bought from, the newest first, then those with nothing bought yet; of one
    day, and with nothing bought, by name, whatever the capitals (SHOP-16). Those turned off come
    by name (SHOP-13), and Cash purchase by itself (SHOP-17). Four queries, however many shops."""
    money = _money_by("shop", *_rows_of(workshop, branch))
    by_name = Shop.objects.for_workshop(workshop).order_by(Lower("name"))
    listed = [ListedShop(shop, money.get(shop.pk, ShopMoney())) for shop in by_name]
    cash_purchase = next((row for row in listed if row.shop.is_cash_purchase), None)
    shops = [row for row in listed if row is not cash_purchase]
    turned_on = [row for row in shops if row.shop.is_active]
    # A stable sort, so shops of one day stay by name.
    turned_on.sort(key=lambda row: row.money.last_ordered or datetime.date.min, reverse=True)
    return SpareShops(turned_on, [row for row in shops if not row.shop.is_active], cash_purchase)


# ---------------------------------------------------------------------------------------
# The paid marks (SHOP-63 to SHOP-65)
# ---------------------------------------------------------------------------------------


class PaidMark(models.TextChoices):
    """How far the payments reach a part (SHOP-63). Worked out when a page is read, never saved."""

    PAID = "paid", _("Paid")
    PART_PAID = "part_paid", _("Part paid")
    NOT_PAID = "not_paid", _("Not paid")
    NOT_PRICED = "not_priced", _("Not priced")
    FREE = "free", _("Free")


@dataclass(frozen=True)
class Reach:
    """How far a shop's payments and discounts reach down its parts, the oldest first (SHOP-63):
    the first part they do not cover whole, by its place in OLDEST_FIRST, and what of it is left to
    pay. A shop whose every part is covered has none: `stops_at` is None (SHOP-65)."""

    stops_at: tuple | None = None
    left: Decimal = ZERO

    def mark_of(self, part):
        """A part's mark, with what is left of one paid in part, or None. At most one part of a shop
        is paid in part, because the payments finish one before they go on to the next."""
        if not part.is_priced:
            return PaidMark.NOT_PRICED, None
        if not part.amount:
            return PaidMark.FREE, None
        place = (part.ordered_on, part.typed_at, part.pk)
        if self.stops_at is None or place < self.stops_at:
            return PaidMark.PAID, None
        if place == self.stops_at and self.left < part.amount:
            return PaidMark.PART_PAID, self.left
        return PaidMark.NOT_PAID, None


def reach_of(workshop, branch, shop, covered):
    """How far `covered`, the shop's payments and discounts together, reaches down its parts
    (SHOP-63). PostgreSQL adds the parts up, the oldest first, and answers with the first one whose
    running total is above what is covered: one query and one row, however many parts."""
    first = (
        ShopPart.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .annotate(up_to=Window(Sum("amount"), order_by=OLDEST_FIRST))
        .filter(up_to__gt=covered)
        .order_by(*OLDEST_FIRST)
        .values_list(*OLDEST_FIRST, "up_to")
        .first()
    )
    if first is None:
        return Reach()
    *place, up_to = first
    return Reach(tuple(place), up_to - covered)


# ---------------------------------------------------------------------------------------
# A shop's purchase history (SHOP-28, SHOP-45, SHOP-46)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PartRow:
    """One part on a page, with the keys its pencil and its bin open their cards with, so a change
    or a delete sent twice is kept once (SHOP-33). On a shop's page also its number, which names
    the row while the table scrolls (SHOP-46), and its paid mark, with what is left of a part paid
    in part (SHOP-63)."""

    part: ShopPart
    number: int = 0
    mark: str = ""
    left: Decimal | None = None
    change_key: uuid.UUID = field(default_factory=uuid.uuid7)
    delete_key: uuid.UUID = field(default_factory=uuid.uuid7)


@dataclass(frozen=True)
class HistoryDay:
    """The parts of one day of the history, under that day; None for the parts on the way, when
    the history is seen by the day received (SHOP-28)."""

    day: datetime.date | None
    rows: list


@dataclass(frozen=True)
class HistoryAsk:
    """What a shop's page shows of its history, as its address asks (SHOP-28, SHOP-45): the period,
    the day it is seen by, and the page. Each address keeps the others (PERIOD-13, PERIOD-14)."""

    chosen: Chosen
    seen_by: str = SeenBy.ORDERED
    page: int = 1

    def _keys(self, *, seen_by=None, page=1):
        seen_by = seen_by or self.seen_by
        asked = dict(self.chosen.keys)
        if seen_by != SeenBy.ORDERED:
            asked[SEEN_BY] = seen_by
        if page > 1:
            asked[PAGE] = page
        return asked

    def _query(self, **asked):
        keys = self._keys(**asked)
        return f"?{urlencode(keys)}" if keys else ""

    @property
    def keys(self):
        """This period, day and page as the address's own keys, for an address that holds another
        key too, like a part's card (SHOP-38)."""
        return self._keys(page=self.page)

    @property
    def query(self):
        """This period, day and page, so every action comes back to them (SHOP-38)."""
        return self._query(page=self.page)

    @property
    def by_received(self):
        return self.seen_by == SeenBy.RECEIVED

    @property
    def ordered_query(self):
        return self._query(seen_by=SeenBy.ORDERED)

    @property
    def received_query(self):
        return self._query(seen_by=SeenBy.RECEIVED)

    @property
    def previous_query(self):
        return self._query(page=self.page - 1)

    @property
    def next_query(self):
        return self._query(page=self.page + 1)

    @property
    def all_time_query(self):
        """Every part, whatever its day: offered when the period holds none."""
        keys = {PERIOD: Period.ALL_TIME.value} | self.period_keep
        return f"?{urlencode(keys)}"

    @property
    def period_keep(self):
        """What the period's menu keeps in its addresses: the switch (PERIOD-14)."""
        return {SEEN_BY: self.seen_by} if self.by_received else {}


@dataclass(frozen=True)
class History:
    """One page of a shop's purchase history (SHOP-46): what was asked, with the page that really
    shows, the parts of the period counted, and the page's parts under their days."""

    asked: HistoryAsk
    count: int
    pages: int
    days: list

    @property
    def page(self):
        return self.asked.page

    @property
    def previous_query(self):
        return self.asked.previous_query if self.page > 1 else None

    @property
    def next_query(self):
        return self.asked.next_query if self.page < self.pages else None


def _history_parts(workshop, branch, shop, asked):
    """The day the history is seen by, and its parts in their order (SHOP-28, SHOP-46)."""
    parts = ShopPart.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    day = "received_on" if asked.by_received else "ordered_on"
    if asked.chosen.first is not None:
        inside = Q(**{f"{day}__range": (asked.chosen.first, asked.chosen.last)})
        parts = parts.filter(inside | Q(received_on__isnull=True) if asked.by_received else inside)
    came_last = [F("received_on").desc(nulls_first=True)] if asked.by_received else []
    return day, parts.order_by(*came_last, *NEWEST_FIRST)


def asked_with(workshop, branch, shop, asked, part):
    """The same history, on the page that holds this part now, for a page that comes back to its
    row after a save (SHOP-38). A part whose new day is outside the period is on none of its
    pages, so the page stays the one that was asked."""
    _day, parts = _history_parts(workshop, branch, shop, asked)
    keys = list(parts.values_list("pk", flat=True))
    if part.pk not in keys:
        return asked
    return replace(asked, page=keys.index(part.pk) // HISTORY_PAGE_SIZE + 1)


def history_of(workshop, branch, shop, asked, covered):
    """A shop's purchase history (SHOP-28, SHOP-46): each part of the period under the day it was
    ordered, the newest first, 45 to a page, each with its paid mark from what is `covered` over
    all time (SHOP-63). Seen by the day received, each is under the day its package came, and the
    parts on the way come first, in every period, because they are still to come. Three queries,
    however many parts."""
    day, parts = _history_parts(workshop, branch, shop, asked)
    page = one_page(parts, asked.page, HISTORY_PAGE_SIZE)
    reach = reach_of(workshop, branch, shop, covered)
    rows = [
        PartRow(part, number, *reach.mark_of(part))
        for number, part in enumerate(page.object_list, start=1)
    ]
    return History(
        asked=HistoryAsk(asked.chosen, asked.seen_by, page.number),
        count=page.paginator.count,
        pages=page.paginator.num_pages,
        days=[
            HistoryDay(group_day, list(group))
            for group_day, group in itertools.groupby(rows, key=lambda row: getattr(row.part, day))
        ],
    )


# ---------------------------------------------------------------------------------------
# A shop's payments and discounts (SHOP-45, SHOP-47, SHOP-54)
# ---------------------------------------------------------------------------------------

#: The two records that lower what is to pay, a payment before the discount typed with it.
MONEY_RECORDS = (ShopPayment, ShopDiscount)


@dataclass(frozen=True)
class SavedPay:
    """What one send of Record a payment saved, under its one key: a payment, a discount, or both
    (SHOP-54, SHOP-56)."""

    payment: ShopPayment | None
    discount: ShopDiscount | None

    @property
    def shop_id(self):
        return (self.payment or self.discount).shop_id


def saved_pay(workshop, branch, key):
    """What was saved under this key; None when nothing was. Pay asks this first, so a double tap
    gets the answer of the first send (SHOP-54)."""
    payment, discount = (saved_record(workshop, branch, model, key) for model in MONEY_RECORDS)
    return SavedPay(payment, discount) if payment or discount else None


def window_refusal(workshop, branch, user, record, own_limits=None):
    """Why this person may not delete this part, payment or discount now, or change the amount of
    this part, in plain words; None when they may (CHANGE-12).

    A payment and a discount keep the edit window, counted from the moment they were typed, never
    from their day (SHOP-61). A part is a purchase, so it has none (CHANGE-19), but one paid on the
    spot is money that moved: its payment's window holds for both, and that payment is never deleted
    alone (SHOP-71). A list reads the workshop's limits once and hands them over as `own_limits`.
    """
    money, happened = record, TYPED_AGO
    if isinstance(record, ShopPart):
        money, happened = paid_on_the_spot(workshop, branch, record), PRICE_TYPED_AGO
        if money is None:
            return None
    elif isinstance(record, ShopPayment) and record.part_id:
        return PAID_WITH_ITS_PART
    return money_change_refusal(
        workshop, user, money.typed_at, happened=happened, own_limits=own_limits
    )


@dataclass(frozen=True)
class MoneyRow:
    """A payment or a discount, as its card lists it (SHOP-47): the record; why this person may not
    delete it now, in words, which the card shows in place of Delete (CHANGE-12); and the key its
    delete is kept under."""

    record: ShopPayment | ShopDiscount
    refusal: str | None
    delete_key: uuid.UUID = field(default_factory=uuid.uuid7)


@dataclass(frozen=True)
class ShopPayments:
    """One page of a shop's payments and discounts of a period (SHOP-47)."""

    chosen: Chosen
    count: int
    page: int
    pages: int
    rows: list

    @property
    def has_previous(self):
        return self.page > 1

    @property
    def has_next(self):
        return self.page < self.pages


def _places_of_payments(workshop, branch, shop, chosen):
    """Which payments and discounts the period holds, each as its kind and its key, the newest day
    first, and of one day the last typed first (SHOP-47). One query of both tables, and only keys,
    so a page reads only its own records."""
    asked = []
    for kind, model in enumerate(MONEY_RECORDS):
        rows = model.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
        if chosen.first is not None:
            rows = rows.filter(**{f"{model.DAY}__range": (chosen.first, chosen.last)})
        asked.append(
            rows.order_by()
            .annotate(kind=Value(kind), on=F(model.DAY))
            .values_list("kind", "pk", "on", "typed_at")
        )
    payments, discounts = asked
    return payments.union(discounts, all=True).order_by("-on", "-typed_at", "kind", "-pk")


def payments_count(workshop, branch, shop, chosen):
    """How many payments and discounts the period holds, for the button that opens them
    (SHOP-47)."""
    return _places_of_payments(workshop, branch, shop, chosen).count()


def payments_of(workshop, branch, user, shop, chosen, page):
    """A shop's payments and discounts of the period, the newest first, 15 to a page as v1, each
    with whether this person may delete it now (SHOP-45, SHOP-47, SHOP-61). The same number of
    queries, however many."""
    found = one_page(_places_of_payments(workshop, branch, shop, chosen), page, PAYMENTS_PAGE_SIZE)
    places = [(kind, key) for kind, key, *_rest in found.object_list]
    records = {}
    for kind, model in enumerate(MONEY_RECORDS):
        for record in (
            model.objects.for_workshop(workshop)
            .for_branch(branch)
            .filter(pk__in=[key for of_kind, key in places if of_kind == kind])
            .select_related("typed_by")
        ):
            records[kind, record.pk] = record
    own_limits = limits(workshop)
    return ShopPayments(
        chosen=chosen,
        count=found.paginator.count,
        page=found.number,
        pages=found.paginator.num_pages,
        rows=[
            MoneyRow(record, window_refusal(workshop, branch, user, record, own_limits))
            # One that someone deleted since its place was read is left out.
            for record in map(records.get, places)
            if record is not None
        ],
    )


# ---------------------------------------------------------------------------------------
# A shop's statement (SHOP-72 to SHOP-75, SHOP-80, SHOP-83 to SHOP-88)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StatementLine:
    """One line of a statement: a part, a payment or a discount, and the shop's figures after it
    (SHOP-72)."""

    record: ShopPart | ShopPayment | ShopDiscount
    after: ShopMoney

    @property
    def is_part(self):
        return isinstance(self.record, ShopPart)

    @property
    def is_payment(self):
        return isinstance(self.record, ShopPayment)


@dataclass(frozen=True)
class Statement:
    """A shop's statement, worked out when it is read (SHOP-72): its days, with no first one for
    All time; the shop's figures before them; and a line for each part, payment and discount. The
    paper reads nothing else of the shop or of the workshop but their names (SHOP-80)."""

    shop: Shop
    first: datetime.date | None
    last: datetime.date
    before: ShopMoney
    lines: list
    made_at: datetime.datetime

    @property
    def day_before(self):
        """The day of its first line: what was to pay before the period (SHOP-84). None before the
        first day there is: a date box takes the year 1."""
        if self.first == datetime.date.min:
            return None
        return self.first - datetime.timedelta(days=1)

    @property
    def after(self):
        """The shop's figures at the end, for its last line."""
        return self.lines[-1].after if self.lines else self.before

    @property
    def parts(self):
        """How many parts it lists, for its head."""
        return self.after.items - self.before.items

    @property
    def purchased(self):
        return self.after.purchased - self.before.purchased

    @property
    def paid(self):
        return self.after.paid - self.before.paid

    @property
    def discount(self):
        return self.after.discount - self.before.discount


def _by_day(rows, compare, day):
    """Of these parts, payments or discounts, those whose day in the money compares so with `day`:
    "lt", "lte" or "gte"."""
    return rows.filter(**{f"{rows.model.DAY}__{compare}": day})


def statement_of(workshop, branch, shop, chosen, now=None):
    """A shop's statement for the chosen period (SHOP-72); None when the period has more lines than
    one statement holds (SHOP-88). It never has a day in the future: it ends today when the period
    ends later. Of one day, the parts come first, then the payments, then the discounts, each as
    they were typed (SHOP-83). Six queries, however many lines."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    last = min(chosen.last or today, today)
    first = min(chosen.first, last) if chosen.first is not None else None
    kinds = _rows_of(workshop, branch, shop=shop)
    before = ShopMoney()
    if first is not None:
        earlier = (_by_day(rows, "lt", first) for rows in kinds)
        before = _money_by("shop", *earlier).get(shop.pk, before)
        kinds = [_by_day(rows, "gte", first) for rows in kinds]
    records = []
    for rows in kinds:
        rows = _by_day(rows, "lte", last).order_by(rows.model.DAY, "typed_at", "pk")
        # One more than it holds is enough to know, so a very long period is never read whole.
        records += rows[: STATEMENT_LINES + 1]
    if len(records) > STATEMENT_LINES:
        return None
    # A stable sort, so the records of one day stay in the order they were read: part, payment,
    # discount, and each as it was typed.
    records.sort(key=lambda record: record.day)
    lines, money = [], before
    for record in records:
        money = money_with(money, record)
        lines.append(StatementLine(record, money))
    return Statement(shop, first, last, before, lines, made_at=now)


def _file_day(day):
    """A day in a file's name, as the paper prints it, like 1-Dec-2026, in English whatever the
    reader's language: only the letters A to Z reach a file's name (PRINT-4)."""
    return f"{day.day}-{day:%b}-{day.year}"


def statement_file_name(statement):
    """The name of the statement's PDF, with no ".pdf": the shop, then the word and the days, which
    are never cut, like Bosch Car Service Kochi Statement 1-Dec-2026 to 15-Dec-2026 (SHOP-74)."""
    last = _file_day(statement.last)
    if statement.first is None:
        days = f"up to {last}"
    elif statement.first == statement.last:
        days = last
    else:
        days = f"{_file_day(statement.first)} to {last}"
    return named_file([statement.shop.name], f"Statement {days}")


# ---------------------------------------------------------------------------------------
# Parts in hand (SHOP-34 to SHOP-39)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShopInHand:
    """One shop's card on Parts in hand: the shop, and its parts in hand (SHOP-35)."""

    shop: Shop
    rows: list


@dataclass(frozen=True)
class PartsInHand:
    """Parts in hand (SHOP-35, SHOP-36): a card for each shop, and the head's figures. The amounts
    are for a role that sees the shops' money; the page leaves them out for Floor (SHOP-32)."""

    shops: list
    count: int
    total: Decimal
    not_priced: int


def parts_in_hand_for(workshop, branch):
    """The shop parts on no car, by shop: the shops by name, whatever the capitals, turned off too
    (SHOP-14), and each shop's parts the newest ordered first (SHOP-35). Until Parts on the job
    card is built, every part is in hand (SHOP-19). One query, however many parts."""
    parts = list(
        ShopPart.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_related("shop")
        .order_by(Lower("shop__name"), *NEWEST_FIRST)
    )
    return PartsInHand(
        shops=[
            ShopInHand(shop, [PartRow(part) for part in group])
            for shop, group in itertools.groupby(parts, key=lambda part: part.shop)
        ],
        count=len(parts),
        total=sum((part.amount for part in parts if part.is_priced), ZERO),
        not_priced=sum(not part.is_priced for part in parts),
    )
