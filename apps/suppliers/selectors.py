"""Reads for suppliers: rules that read data, never change it (ADR-0005).

What is to pay to a shop has one home here, ShopMoney, worked out from its rows each time it is
read (SHOP-40): the Spare shops list, a shop's page and Turn off all ask it (SHOP-42).
"""

import datetime
import itertools
import uuid
from dataclasses import dataclass, field, replace
from decimal import Decimal
from urllib.parse import urlencode

from django.db import models
from django.db.models import Count, F, Max, Q, Sum
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _

from apps.core.pages import PAGE, one_page
from apps.core.periods import PERIOD, Chosen, Period
from apps.suppliers.models import Shop, ShopPart

ZERO = Decimal("0")

#: The periods of a shop's page, every one, This year first, as v1's shop ledgers (SHOP-45,
#: PERIOD-2).
SHOP_PERIODS = tuple(Period.values)
SHOP_FIRST_PERIOD = Period.THIS_YEAR
#: The parts of a shop's purchase history to a page, as v1 (SHOP-46).
HISTORY_PAGE_SIZE = 45
#: The name the history's switch takes in the page's address (SHOP-28).
SEEN_BY = "by"
#: Parts, the newest ordered first, and of one day the newest typed: the paid marks' own order
#: turned round (SHOP-35, SHOP-46, SHOP-63).
NEWEST_FIRST = ("-ordered_on", "-typed_at", "-pk")


class SeenBy(models.TextChoices):
    """The day a shop's purchase history is seen by, v1's switch (SHOP-28). Ordered comes first,
    because the shop's own bill has that day."""

    ORDERED = "ordered", _("Ordered")
    RECEIVED = "received", _("Received")


def shop_of(workshop, key):
    """The shop with this key, turned on or off. Any other record answers "not found"
    (SHOP-3, SHOP-12)."""
    return get_object_or_404(Shop.objects.for_workshop(workshop), pk=key)


def saved_shop(workshop, key):
    """The shop saved under this key; None when none is. A form that makes a new record asks
    this first (SHOP-6)."""
    return Shop.objects.for_workshop(workshop).filter(pk=key).first()


def shops_to_choose(workshop):
    """The shops a part may be bought from: those turned on, by name (SHOP-14)."""
    return Shop.objects.for_workshop(workshop).filter(is_active=True).order_by(Lower("name"))


def saved_part(workshop, branch, key):
    """The part saved under this key, with its shop; None when none is. A form that makes a new
    record asks this first (SHOP-33)."""
    return (
        ShopPart.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_related("shop")
        .filter(pk=key)
        .first()
    )


# ---------------------------------------------------------------------------------------
# What is to pay to a shop (SHOP-40 to SHOP-42)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShopMoney:
    """A shop's figures, over all time, because a debt is not a period (SHOP-40, SHOP-44): how
    many parts were bought from it, their amounts added up, how many are not priced, and the day
    the last one was ordered. A shop with nothing bought has them all at nothing. Its payments and
    discounts join here with theirs."""

    items: int = 0
    purchased: Decimal = ZERO
    not_priced: int = 0
    last_ordered: datetime.date | None = None

    @property
    def to_pay(self):
        """What the workshop still owes the shop: what was bought (SHOP-40)."""
        return self.purchased


def _money_by_shop(parts):
    """Each shop's figures from these parts, by the shop's key: one query, however many shops
    (SHOP-42). A part not priced has no amount, so it adds nothing (SHOP-22)."""
    rows = (
        parts.order_by()
        .values("shop")
        .annotate(
            items=Count("pk"),
            purchased=Sum("amount", default=ZERO),
            not_priced=Count("pk", filter=Q(shop_price__isnull=True)),
            last_ordered=Max("ordered_on"),
        )
    )
    return {row.pop("shop"): ShopMoney(**row) for row in rows}


def money_of(workshop, branch, shop):
    """One shop's figures in this branch (SHOP-3, SHOP-40)."""
    parts = ShopPart.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    return _money_by_shop(parts).get(shop.pk, ShopMoney())


def to_pay_everywhere(workshop, shop):
    """What is to pay to a shop in every branch together: Turn off asks this, because it turns
    the shop off for them all (SHOP-10)."""
    # not for_branch: a shop is shared, so what any branch owes it keeps it turned on.
    parts = ShopPart.objects.for_workshop(workshop).filter(shop=shop)
    return _money_by_shop(parts).get(shop.pk, ShopMoney()).to_pay


@dataclass(frozen=True)
class ListedShop:
    """One shop's card on the Spare shops list, with its figures (SHOP-15)."""

    shop: Shop
    money: ShopMoney


@dataclass(frozen=True)
class SpareShops:
    """The Spare shops list (SHOP-13 to SHOP-17): the shops turned on, and those turned off."""

    turned_on: list
    turned_off: list

    @property
    def _to_pay(self):
        """Each shop's To pay, never an advance, so one shop's advance never lowers what the
        others are owed (SHOP-15)."""
        listed = [*self.turned_on, *self.turned_off]
        return [row.money.to_pay for row in listed if row.money.to_pay > 0]

    @property
    def to_pay(self):
        """What is to pay to every shop together (SHOP-15)."""
        return sum(self._to_pay, ZERO)

    @property
    def shops_to_pay(self):
        """How many shops something is to pay to (SHOP-15)."""
        return len(self._to_pay)


def spare_shops_for(workshop, branch):
    """The workshop's spare shops with their figures in this branch. Those turned on come in the
    order they were last bought from, the newest first, then those with nothing bought yet; of one
    day, and with nothing bought, by name, whatever the capitals (SHOP-16). Those turned off come
    by name (SHOP-13). Two queries, however many shops."""
    parts = ShopPart.objects.for_workshop(workshop).for_branch(branch)
    money = _money_by_shop(parts)
    by_name = Shop.objects.for_workshop(workshop).order_by(Lower("name"))
    listed = [ListedShop(shop, money.get(shop.pk, ShopMoney())) for shop in by_name]
    turned_on = [row for row in listed if row.shop.is_active]
    # A stable sort, so shops of one day stay by name.
    turned_on.sort(key=lambda row: row.money.last_ordered or datetime.date.min, reverse=True)
    return SpareShops(turned_on, [row for row in listed if not row.shop.is_active])


# ---------------------------------------------------------------------------------------
# A shop's purchase history (SHOP-28, SHOP-45, SHOP-46)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PartRow:
    """One part on a page, with the keys its pencil and its bin open their cards with, so a change
    or a delete sent twice is kept once (SHOP-33); and on a shop's page its number, which names
    the row while the table scrolls (SHOP-46)."""

    part: ShopPart
    number: int = 0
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
    def has_previous(self):
        return self.asked.page > 1

    @property
    def has_next(self):
        return self.asked.page < self.pages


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


def history_of(workshop, branch, shop, asked):
    """A shop's purchase history (SHOP-28, SHOP-46): each part of the period under the day it was
    ordered, the newest first, 45 to a page. Seen by the day received, each is under the day its
    package came, and the parts on the way come first, in every period, because they are still to
    come. Two queries, however many parts."""
    day, parts = _history_parts(workshop, branch, shop, asked)
    page = one_page(parts, asked.page, HISTORY_PAGE_SIZE)
    rows = [PartRow(part, number) for number, part in enumerate(page.object_list, start=1)]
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
