"""Reads for suppliers: rules that read data, never change it (ADR-0005).

What is to pay to a shop has one home here, ShopMoney, worked out from its rows each time it is
read (SHOP-40): the Spare shops list, a shop's page, its paid marks, its statement, Pay and Turn
off all ask it (SHOP-42).
"""

import datetime
import itertools
import uuid
from collections import defaultdict
from dataclasses import astuple, dataclass, field, replace
from decimal import Decimal
from urllib.parse import urlencode

from django.db import models
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Sum, Value, Window
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from apps.audit.models import DATE, MONEY, QUANTITY, Change, RowFigure
from apps.audit.selectors import (
    figures_after,
    figures_before,
    kept_change,
    kept_delete,
    limits,
    money_change_refusal,
    money_day_refusal,
)
from apps.core.days import short_day, wrong_day
from apps.core.money import PaymentMethod, rounded
from apps.core.pages import PAGE, one_page
from apps.core.periods import PERIOD, Chosen, Period
from apps.core.quantity import quantity_words
from apps.core.stamps import stamp_of
from apps.core.text import named_file
from apps.inventory.models import Product, Unit
from apps.inventory.selectors import (
    Placed,
    ShelfThen,
    Source,
    shelves_then,
)
from apps.suppliers.models import (
    PAID_BY,
    Purchase,
    PurchaseLine,
    Shop,
    ShopDiscount,
    ShopKind,
    ShopPart,
    ShopPayment,
)
from apps.suppliers.purchase_money import is_far_from, is_news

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
#: The same two orders for the purchases of a stock shop, by their bill's date (STOCK-17). The
#: newest one is also the shop's last bill (STOCK-59).
PURCHASES_OLDEST_FIRST = ("bill_date", "typed_at", "pk")
PURCHASES_NEWEST_FIRST = tuple(f"-{column}" for column in PURCHASES_OLDEST_FIRST)
#: The payments and discounts to a page of their card, v1's own (SHOP-47).
PAYMENTS_PAGE_SIZE = 15
#: The most lines of one statement, about 40 pages (SHOP-88). Its PDF is laid out in memory, about
#: 0.2 MB for each line (measured on 2026-12-17), so one with no limit could stop a small server.
#: The heaviest line is a stock shop's purchase of one product (STOCK-31).
STATEMENT_LINES = 1000
#: What a refusal says first (CHANGE-12): of a payment or a discount (SHOP-61), and of a part paid
#: on the spot (SHOP-71).
TYPED_AGO = _("Typed %(ago)s.")
PRICE_TYPED_AGO = _("Its price was typed %(ago)s.")
#: What such a part's payment says in place of its Delete (SHOP-71).
PAID_WITH_ITS_PART = _("Paid with its part. Change or delete the part instead.")
#: How many days apart two payments of one sum still look like one payment typed twice (SHOP-90).
#: Weekly payments made from Friday to Sunday stand at least 5 days apart, so 3 names none of them.
LIKE_PAYMENT_DAYS = 3


class SeenBy(models.TextChoices):
    """The day a shop's purchase history is seen by, v1's switch (SHOP-28). Ordered comes first,
    because the shop's own bill has that day."""

    ORDERED = "ordered", _("Ordered")
    RECEIVED = "received", _("Received")


def shop_of(workshop, key, **only):
    """The shop with this key, turned on or off. Any other record answers "not found"
    (SHOP-3, SHOP-12). A page asks for a shop of its own list's kind (SHOP-2), and Edit shop and
    Turn off for one that is not Cash purchase (SHOP-67)."""
    return get_object_or_404(Shop.objects.for_workshop(workshop).filter(**only), pk=key)


def saved_shop(workshop, key):
    """The shop saved under this key; None when none is. A form that makes a new record asks
    this first (SHOP-6)."""
    return Shop.objects.for_workshop(workshop).filter(pk=key).first()


def shops_to_choose(workshop):
    """The shops a part may be bought from: the spare shops turned on, by name (SHOP-14), and Cash
    purchase last, because it is for a part from none of them (SHOP-66)."""
    turned_on = Shop.objects.for_workshop(workshop).filter(kind=ShopKind.SPARE, is_active=True)
    return turned_on.order_by("is_cash_purchase", Lower("name"))


def has_cash_purchase(workshop):
    """Whether the spare shops' Cash purchase is made yet (SHOP-68)."""
    spare = Shop.objects.for_workshop(workshop).filter(kind=ShopKind.SPARE)
    return spare.filter(is_cash_purchase=True).exists()


def saved_record(workshop, branch, model, key):
    """The shop part, the purchase, the payment or the discount saved under this key, with its shop;
    None when none is. Another branch's is not found (SHOP-3)."""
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
    many parts and how many purchases of stock were bought from it, all their amounts added up, how
    many parts are not priced, the day the last thing was bought, what was paid to it, and what it
    let the workshop off. A shop with no rows yet has them all at nothing."""

    items: int = 0
    purchases: int = 0
    purchased: Decimal = ZERO
    not_priced: int = 0
    last_bought: datetime.date | None = None
    #: Cash only: a discount is never in it (SHOP-55).
    paid: Decimal = ZERO
    discount: Decimal = ZERO

    @property
    def has_bought(self):
        """Whether anything was ever bought from the shop, so its page has a history to show."""
        return self.items + self.purchases > 0

    @property
    def has_any(self):
        """Whether anything was ever bought from the shop or paid to it, so it has a period to
        choose and a statement to make (SHOP-86)."""
        return self.has_bought or self.covered > 0

    @property
    def covered(self):
        """What the payments and the discounts cover together, the oldest part or purchase first
        (SHOP-63, STOCK-62)."""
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

    def __add__(self, other):
        """The figures of a shop's two accounts together (STOCK-16)."""
        days = [day for day in (self.last_bought, other.last_bought) if day is not None]
        return ShopMoney(
            items=self.items + other.items,
            purchases=self.purchases + other.purchases,
            purchased=self.purchased + other.purchased,
            not_priced=self.not_priced + other.not_priced,
            last_bought=max(days, default=None),
            paid=self.paid + other.paid,
            discount=self.discount + other.discount,
        )


def _rows_of(workshop, branch, **only):
    """The rows a shop's balance is worked out from, in this branch: the parts, the purchases of
    stock, the payments and the discounts (SHOP-40). Both kinds of thing bought are read whatever
    the shop's kind, so no money is ever left out."""
    return (
        ShopPart.objects.for_workshop(workshop).for_branch(branch).filter(**only),
        Purchase.objects.for_workshop(workshop).for_branch(branch).filter(**only),
        ShopPayment.objects.for_workshop(workshop).for_branch(branch).filter(**only),
        ShopDiscount.objects.for_workshop(workshop).for_branch(branch).filter(**only),
    )


def _money_by(group, parts, purchases, payments, discounts):
    """The figures these rows make for each shop, or for each branch, by its key: four queries,
    however many rows (SHOP-42). A part not priced has no amount, so it adds nothing (SHOP-22), and
    a purchase of stock adds the total of its bill (STOCK-24)."""
    asked = (
        parts.order_by()
        .values(group)
        .annotate(
            items=Count("pk"),
            parts_amount=Sum("amount", default=ZERO),
            not_priced=Count("pk", filter=Q(shop_price__isnull=True)),
            part_ordered=Max("ordered_on"),
        ),
        purchases.order_by()
        .values(group)
        .annotate(purchases=Count("pk"), goods_amount=Sum("total"), goods_billed=Max("bill_date")),
        payments.order_by().values(group).annotate(paid=Sum("amount")),
        discounts.order_by().values(group).annotate(discount=Sum("amount")),
    )
    figures = defaultdict(dict)
    for rows in asked:
        for row in rows:
            figures[row.pop(group)].update(row)
    return {key: _as_money(**found) for key, found in figures.items()}


def _as_money(
    *, parts_amount=ZERO, goods_amount=ZERO, part_ordered=None, goods_billed=None, **found
):
    """One shop's figures, with its parts and its purchases added up together."""
    days = [day for day in (part_ordered, goods_billed) if day is not None]
    return ShopMoney(
        purchased=parts_amount + goods_amount, last_bought=max(days, default=None), **found
    )


def money_of(workshop, branch, shop):
    """One shop's figures in this branch (SHOP-3, SHOP-40)."""
    return _money_by("shop", *_rows_of(workshop, branch, shop=shop)).get(shop.pk, ShopMoney())


def money_up_to(workshop, branch, shop, day, *, but=None):
    """A shop's figures at the end of a day: what New purchase compares with the old balance on the
    paper, whatever its date (STOCK-60). For today it is the same as money_of(), because nothing has
    a day in the future. `but` is a purchase that is left out: the one that is being changed."""
    rows = (_by_day(some, "lte", day) for some in _rows_of(workshop, branch, shop=shop))
    money = _money_by("shop", *rows).get(shop.pk, ShopMoney())
    return money if but is None or but.day > day else _less(money, but)


#: The figure of a shop that each of its records counts in, and the column that holds it (SHOP-40).
COUNTED_IN = {
    ShopPart: ("purchased", "amount"),
    Purchase: ("purchased", "total"),
    ShopPayment: ("paid", "amount"),
    ShopDiscount: ("discount", "amount"),
}


def _counted(record):
    """Which figure of its shop a record counts in, and how much: nothing for a part not priced."""
    figure, column = COUNTED_IN[type(record)]
    return figure, getattr(record, column) or ZERO


def _less(money, *records):
    """A shop's figures without what these records of it count."""
    for record in records:
        figure, amount = _counted(record)
        money = replace(money, **{figure: getattr(money, figure) - amount})
    return money


def money_without(workshop, branch, *records):
    """A shop's figures as they would be without these records of it, for the question before they
    are deleted: a part, a purchase, or a payment with its discount (SHOP-31, SHOP-62, STOCK-28)."""
    return _less(money_of(workshop, branch, records[0].shop), *records)


def money_with(money, record):
    """A shop's figures with one more of its parts, purchases, payments or discounts counted in:
    what _money_by() adds up for all of them at once, one record at a time, for the statement's what
    is to pay after each line (SHOP-72). The records come in the order of their days."""
    figure, amount = _counted(record)
    counted = {figure: getattr(money, figure) + amount}
    if isinstance(record, ShopPart):
        counted |= {
            "items": money.items + 1,
            "not_priced": money.not_priced + (not record.is_priced),
            "last_bought": record.day,
        }
    elif isinstance(record, Purchase):
        counted |= {"purchases": money.purchases + 1, "last_bought": record.day}
    return replace(money, **counted)


def to_pay_everywhere(workshop, shop):
    """What is to pay to a shop in every branch: Turn off asks this, because it turns the shop off
    for them all (SHOP-10). Each branch's own is added up, so an advance one branch paid never
    hides what another still has to pay."""
    # not for_branch: a shop is shared, so what any branch owes it keeps it turned on.
    parts = ShopPart.objects.for_workshop(workshop).filter(shop=shop)
    # not for_branch: as its parts.
    purchases = Purchase.objects.for_workshop(workshop).filter(shop=shop)
    # not for_branch: as its parts.
    payments = ShopPayment.objects.for_workshop(workshop).filter(shop=shop)
    # not for_branch: as its parts.
    discounts = ShopDiscount.objects.for_workshop(workshop).filter(shop=shop)
    by_branch = _money_by("branch", parts, purchases, payments, discounts)
    return sum((money.to_pay for money in by_branch.values()), ZERO)


#: The list beside each one: a shop that sells both has an account on each (SHOP-2).
OTHER_LIST = {ShopKind.SPARE: ShopKind.STOCK, ShopKind.STOCK: ShopKind.SPARE}
#: Each list's name, as its page and its row in the menu say it (docs/GLOSSARY.md).
LIST_NAMES = {ShopKind.SPARE: _("Spare shops"), ShopKind.STOCK: _("Stock shops")}


@dataclass(frozen=True)
class OtherAccount:
    """The account of a shop of the same name on the other list, only to read (STOCK-16): the shop
    there, its figures, and the figures of the two together. Nothing is joined: the two add up to
    the shop's own book whichever one a payment goes to (SHOP-2)."""

    shop: Shop
    money: ShopMoney
    together: ShopMoney

    @property
    def list_name(self):
        """The list it is on, in the words of that list's page."""
        return LIST_NAMES[self.shop.kind]

    @property
    def adds_up(self):
        """Whether the two together say more than one of them does. With nothing to pay and no
        advance at one, they come to the other's own figure."""
        return self.money.balance not in (ZERO, self.together.balance)


def on_the_other_list(workshop, shop):
    """The shop of the same name on the other list, turned on or off (STOCK-16); None when there is
    none. Capitals never matter, as each list compares its own names (SHOP-5). Cash purchase is no
    shop, so it has none, and no shop has its name (SHOP-66, SHOP-67)."""
    if shop.is_cash_purchase:
        return None
    return (
        Shop.objects.for_workshop(workshop)
        .filter(kind=OTHER_LIST[shop.kind])
        .alias(small_letters=Lower("name"))
        .filter(small_letters=Lower(Value(shop.name)))
        .first()
    )


def other_account_of(workshop, branch, shop, money):
    """The same shop's account on the other list, beside its own figures `money` (STOCK-16); None
    when it has only this one."""
    there = on_the_other_list(workshop, shop)
    if there is None:
        return None
    its_own = money_of(workshop, branch, there)
    return OtherAccount(there, its_own, money + its_own)


@dataclass(frozen=True)
class WhatIsLeft:
    """What is left to pay to a shop after a payment, a discount or both (SHOP-89), worked out
    before anything is saved. The line under Record a payment, its question and the save all ask
    this, so they say one figure. With neither typed, it is the account as it stands.

    `now` has the shop's figures, and `other` the same shop's account on the other list (STOCK-16):
    the collector's book holds both. `like` is the like payment that is saved already (SHOP-90).
    """

    now: ShopMoney
    other: OtherAccount | None = None
    amount: Decimal | None = None
    discount: Decimal | None = None
    like: ShopPayment | None = None

    @property
    def taken_off(self):
        """What the two take off what is to pay, 0 with neither typed."""
        return (self.amount or ZERO) + (self.discount or ZERO)

    @property
    def problem(self):
        """Why its discount is refused, and what to do, in plain words; None when it is not. With
        one, the two together are never more than what is to pay (SHOP-57).

        It says to lower one of them only when nothing else explains it. A like payment that is
        saved already may be this one, and may have taken what was to pay (SHOP-90). A part of this
        one may belong on the other list, and parts with no price yet may be why (SHOP-89). Both
        figures can be right too, like a payment typed again once later ones have paid the shop:
        then the discount goes first, and the amount may leave an advance."""
        to_pay = self.now.to_pay
        if self.discount is None or self.taken_off <= to_pay:
            return None
        then = ""
        if not to_pay:
            why = _("Nothing is to pay to this shop, so there is no discount to save.")
        elif self.amount is None:
            why = _("This discount is more than the %(to_pay)s to pay.")
        else:
            why = _(
                "The amount and the discount come to %(together)s, more than the %(to_pay)s to pay."
            )
            then = _("Lower one of them.")
            if self.discount <= to_pay:
                then = _(
                    "Lower one of them. If both are right, save the discount first, then the "
                    "amount."
                )
        why %= {
            "together": floatformat(self.taken_off, "-2g"),
            "to_pay": floatformat(to_pay, "-2g"),
        }
        if self.like is not None and not self.like_is_there:
            return f"{self.like_words} {why}"
        explained = (self.belongs_there_words, self.not_priced_words)
        if self.like is None and not any(explained):
            explained = (then,)
        return " ".join(str(words) for words in (self.like_words, why, *explained) if words)

    @property
    def after(self):
        """The shop's figures once it is saved."""
        return replace(
            self.now,
            paid=self.now.paid + (self.amount or ZERO),
            discount=self.now.discount + (self.discount or ZERO),
        )

    @property
    def belongs_there(self):
        """How much of the amount belongs on the other list: what goes above what is to pay on this
        one, as far as something is to pay there. It would else be an advance here, or refused. 0
        for none, and for a discount alone."""
        if self.other is None:
            return ZERO
        above = self.taken_off - self.now.to_pay
        return max(min(above, self.other.money.to_pay, self.amount or ZERO), ZERO)

    @property
    def belongs_there_words(self):
        """Where that part belongs, in plain words; "" for none. It names the part by its figure
        when it is not all that is to pay there, so nobody types more there than was paid. With a
        discount, and nothing to pay here, all of it was typed on the wrong list."""
        to_pay = self.other.money.to_pay if self.other else ZERO
        part = self.belongs_there
        if to_pay and self.discount is not None and not self.now.to_pay:
            said = (
                _("%(to_pay)s is to pay in %(there)s. Type this discount there.")
                if self.amount is None
                else _(
                    "%(to_pay)s is to pay in %(there)s. Type this payment there, with its discount."
                )
            )
        elif not part:
            return ""
        elif part == to_pay:
            said = _("%(to_pay)s is to pay in %(there)s. Type that part there.")
        else:
            said = _("%(to_pay)s is to pay in %(there)s. Type %(part)s of it there.")
        return said % {
            "to_pay": floatformat(to_pay, "-2g"),
            "there": self.other.list_name,
            "part": floatformat(part, "-2g"),
        }

    @property
    def on_both(self):
        """The two accounts together once it is saved; None when the other one has nothing to pay
        and no advance, or when the rest is said to belong there."""
        if self.other is None or not self.other.money.balance or self.belongs_there:
            return None
        return self.after + self.other.money

    @property
    def to_read_out(self):
        """The last figures it says, the ones to compare with the shop's own book."""
        return self.after if self.on_both is None else self.on_both

    @property
    def not_priced(self):
        """How many parts are not priced yet, on both lists: the shop's book has them, and no figure
        here does."""
        return self.now.not_priced + (self.other.money.not_priced if self.other else 0)

    @property
    def not_priced_words(self):
        """That more may be to pay than any figure here says, in plain words; "" with every part
        priced."""
        if not self.not_priced:
            return ""
        return ngettext(
            "%(parts)d part is not priced yet, so more may be to pay.",
            "%(parts)d parts are not priced yet, so more may be to pay.",
            self.not_priced,
        ) % {"parts": self.not_priced}

    @property
    def like_is_there(self):
        """Whether the like payment is on the other list. It may then be the other half of this one,
        split over the two as the page says to, so the question names the sum, not the payment."""
        there = self.other.shop.pk if self.other else None
        return self.like is not None and self.like.shop_id == there

    @property
    def like_words(self):
        """Who saved the like payment, on which list and for which day (SHOP-90); "" for none."""
        if self.like is None:
            return ""
        is_there = self.like_is_there
        if self.like.paid_on == timezone.localdate():
            said = (
                _("%(who)s already saved %(amount)s for this shop in %(there)s today.")
                if is_there
                else _("%(who)s already saved %(amount)s for this shop today.")
            )
        else:
            said = (
                _("%(who)s already saved %(amount)s for this shop in %(there)s, dated %(day)s.")
                if is_there
                else _("%(who)s already saved %(amount)s for this shop, dated %(day)s.")
            )
        return said % {
            "who": self.like.typed_by.shown_name(),
            "amount": floatformat(self.like.amount, "-2g"),
            "there": self.other.list_name if is_there else "",
            "day": date_format(self.like.paid_on),
        }

    @property
    def warns(self):
        """Whether it says something a person must not miss: an advance, or a like payment."""
        return bool(self.after.advance or self.like)

    @property
    def seen(self):
        """All that Pay's question says of the account, in a few figures, which its Yes sends back,
        so a yes is about what the person saw (SHOP-52): what is left on this list and on the other
        one, the parts not priced, and the like payment."""
        there = self.other.money.balance if self.other else ZERO
        like = self.like.pk if self.like else "none"
        return f"{self.after.balance:.2f} {there:.2f} {self.not_priced} {like}"


@dataclass(frozen=True)
class ListedShop:
    """One shop's card on its list, with its figures (SHOP-15), and for a stock shop how many
    different products were ever bought there (STOCK-15)."""

    shop: Shop
    money: ShopMoney
    products: int = 0


@dataclass(frozen=True)
class ShopList:
    """The list of one kind of shop (SHOP-13 to SHOP-17, STOCK-15): the shops turned on, those
    turned off, and Cash purchase, None while the list has none (SHOP-68). It is in no count and no
    figure of the others: each part there is paid with its price, so nothing is ever to pay
    (SHOP-71)."""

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


def shops_for(workshop, branch, kind):
    """The workshop's shops of one kind with their figures in this branch. Those turned on come in
    the order they were last bought from, the newest first, then those with nothing bought yet; of
    one day, and with nothing bought, by name, whatever the capitals (SHOP-16). Those turned off
    come by name (SHOP-13), and Cash purchase by itself (SHOP-17). The same number of queries,
    however many shops."""
    money = _money_by("shop", *_rows_of(workshop, branch, shop__kind=kind))
    products = products_bought(workshop, branch) if kind == ShopKind.STOCK else {}
    by_name = Shop.objects.for_workshop(workshop).filter(kind=kind).order_by(Lower("name"))
    listed = [
        ListedShop(shop, money.get(shop.pk, ShopMoney()), products.get(shop.pk, 0))
        for shop in by_name
    ]
    cash_purchase = next((row for row in listed if row.shop.is_cash_purchase), None)
    shops = [row for row in listed if row is not cash_purchase]
    turned_on = [row for row in shops if row.shop.is_active]
    # A stable sort, so shops of one day stay by name.
    turned_on.sort(key=lambda row: row.money.last_bought or datetime.date.min, reverse=True)
    return ShopList(turned_on, [row for row in shops if not row.shop.is_active], cash_purchase)


# ---------------------------------------------------------------------------------------
# The paid marks (SHOP-63 to SHOP-65, STOCK-62)
# ---------------------------------------------------------------------------------------


class PaidMark(models.TextChoices):
    """How far the payments reach a part, or a purchase of stock (SHOP-63, STOCK-62). Worked out
    when a page is read, never saved."""

    PAID = "paid", _("Paid")
    PART_PAID = "part_paid", _("Part paid")
    NOT_PAID = "not_paid", _("Not paid")
    NOT_PRICED = "not_priced", _("Not priced")
    FREE = "free", _("Free")


#: What a shop of each kind brings, and the order the payments cover it in. The services never save
#: a part at a stock shop, nor a purchase at a spare shop (SHOP-2).
BOUGHT_AT = {
    ShopKind.SPARE: (ShopPart, OLDEST_FIRST),
    ShopKind.STOCK: (Purchase, PURCHASES_OLDEST_FIRST),
}


@dataclass(frozen=True)
class Reach:
    """How far a shop's payments and discounts reach down what was bought there, the oldest first
    (SHOP-63): the first part, or purchase of stock, that they do not cover whole, by its place in
    that order, and what of it is left to pay. A shop where all is covered has none: `stops_at` is
    None (SHOP-65)."""

    stops_at: tuple | None = None
    left: Decimal = ZERO

    def mark_of(self, bought):
        """The mark of a part or of a purchase, with what is left of one paid in part, or None. At
        most one of a shop is paid in part, because the payments finish one before they go on to the
        next. A purchase is never Not priced: it is typed with its total (STOCK-20)."""
        if isinstance(bought, ShopPart) and not bought.is_priced:
            return PaidMark.NOT_PRICED, None
        _figure, amount = _counted(bought)
        if not amount:
            return PaidMark.FREE, None
        place = (bought.day, bought.typed_at, bought.pk)
        if self.stops_at is None or place < self.stops_at:
            return PaidMark.PAID, None
        if place == self.stops_at and self.left < amount:
            return PaidMark.PART_PAID, self.left
        return PaidMark.NOT_PAID, None


def reach_of(workshop, branch, shop, covered):
    """How far `covered`, the shop's payments and discounts together, reaches down its parts, or a
    stock shop's purchases (SHOP-63, STOCK-62). PostgreSQL adds them up, the oldest first, and
    answers with the first one whose running total is above what is covered: one query and one row,
    however many."""
    model, oldest_first = BOUGHT_AT[shop.kind]
    _figure, column = COUNTED_IN[model]
    first = (
        model.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .annotate(up_to=Window(Sum(column), order_by=oldest_first))
        .filter(up_to__gt=covered)
        .order_by(*oldest_first)
        .values_list(*oldest_first, "up_to")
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
class HistoryPage:
    """One page of a shop's purchase history: what was asked, with the page that really shows, and
    how much the period holds, on how many pages."""

    asked: HistoryAsk
    count: int
    pages: int

    @property
    def page(self):
        return self.asked.page

    @property
    def previous_query(self):
        return self.asked.previous_query if self.page > 1 else None

    @property
    def next_query(self):
        return self.asked.next_query if self.page < self.pages else None


@dataclass(frozen=True)
class History(HistoryPage):
    """A spare shop's: the page's parts under their days (SHOP-46)."""

    days: list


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
# A stock shop's purchases (STOCK-15 to STOCK-18)
# ---------------------------------------------------------------------------------------

#: The products New purchase lists by itself: those bought from this shop in this many days, and at
#: most so many (STOCK-22).
USUAL_PRODUCTS_DAYS = 365
USUAL_PRODUCTS_MOST = 100
#: How many products the search for another one shows (STOCK-22).
FOUND_MOST = 8


def products_bought(workshop, branch, **only):
    """How many different products were ever bought from each stock shop, by the shop's key,
    whatever is turned off since (STOCK-15, STOCK-17). One query."""
    lines = PurchaseLine.objects.for_workshop(workshop).for_branch(branch).filter(**only)
    found = lines.order_by().values_list("purchase__shop")
    return dict(found.annotate(products=Count("movement__product", distinct=True)))


def lines_of(workshop, branch, *purchases):
    """The lines of these purchases, as they were typed, each with its product and how many came.
    One query, however many purchases."""
    return list(_lines_of(workshop, branch, purchases))


def _lines_of(workshop, branch, purchases):
    """The same, still to be asked, so a statement reads no more of them than one holds."""
    return (
        PurchaseLine.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(purchase__in=purchases)
        .select_related("movement__product__category")
        .order_by("pk")
    )


@dataclass(frozen=True)
class PurchaseGoods:
    """A purchase with its lines, as its shop's page and a statement show it (STOCK-17,
    STOCK-31)."""

    purchase: Purchase
    lines: list

    @property
    def products(self):
        """How many products it has: one on two lines, as in two can sizes, is one."""
        return len({line.product.pk for line in self.lines})

    @property
    def round_off(self):
        """The paise its bill took off or added, 0 for none (STOCK-49)."""
        return self.purchase.figures.round_off(sum(line.amount for line in self.lines))


@dataclass(frozen=True)
class PurchaseRow(PurchaseGoods):
    """One purchase on its shop's page: also its paid mark, with what is left of one paid in part
    (STOCK-62), and the key its Change opens under, so a change sent twice is kept once
    (STOCK-29)."""

    mark: str = ""
    left: Decimal | None = None
    change_key: uuid.UUID = field(default_factory=uuid.uuid7)


@dataclass(frozen=True)
class PurchaseHistory(HistoryPage):
    """A stock shop's: the page's purchases, the newest first (STOCK-17)."""

    rows: list


def _purchases_asked(workshop, branch, shop, chosen):
    """A shop's purchases of a period, by their bill's date, the newest first."""
    purchases = Purchase.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    if chosen.first is not None:
        purchases = purchases.filter(bill_date__range=(chosen.first, chosen.last))
    return purchases.order_by(*PURCHASES_NEWEST_FIRST)


def purchases_of(workshop, branch, shop, asked, covered):
    """A stock shop's purchase history: the purchases of the period, the newest first, 45 to a page,
    each with its lines (STOCK-17), and its paid mark from what is `covered` over all time
    (STOCK-62). Four queries, however many purchases."""
    purchases = _purchases_asked(workshop, branch, shop, asked.chosen).select_related("typed_by")
    page = one_page(purchases, asked.page, HISTORY_PAGE_SIZE)
    lines = _by_purchase(lines_of(workshop, branch, *page.object_list))
    reach = reach_of(workshop, branch, shop, covered)
    return PurchaseHistory(
        asked=replace(asked, page=page.number),
        count=page.paginator.count,
        pages=page.paginator.num_pages,
        rows=[
            PurchaseRow(purchase, lines[purchase.pk], *reach.mark_of(purchase))
            for purchase in page.object_list
        ],
    )


def _by_purchase(lines):
    """These lines under their purchase's key, each purchase's as they were typed."""
    found = defaultdict(list)
    for line in lines:
        found[line.purchase_id].append(line)
    return found


def asked_with_purchase(workshop, branch, shop, asked, purchase):
    """The same history, on the page that holds this purchase now, as asked_with() does for a part.
    One outside the period is on none of its pages, so the page stays the one that was asked."""
    purchases = _purchases_asked(workshop, branch, shop, asked.chosen)
    keys = list(purchases.values_list("pk", flat=True))
    if purchase.pk not in keys:
        return asked
    return replace(asked, page=keys.index(purchase.pk) // HISTORY_PAGE_SIZE + 1)


def purchases_behind(workshop, branch, user, keys):
    """What names the goods that came in on a product's page: their shop, and the purchase they came
    with, for a person who may see the shops, never Floor (STOCK-13, STOCK-34). Goods that stand on
    another day than their bill's say its date too (STOCK-11). Handed to inventory from apps.py
    (ADR-0046). One query."""
    if not user.has_perm("suppliers.see_shops"):
        return {}
    lines = (
        PurchaseLine.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(movement__in=keys)
        .select_related("purchase__shop", "movement")
    )
    return {
        line.movement_id: Source(
            _shop_and_bill(line),
            reverse("suppliers:purchase", kwargs={"key": line.purchase_id}),
        )
        for line in lines
    }


def _shop_and_bill(line):
    """Where a line's goods came from, in words: Malabar Lubes, or Malabar Lubes, bill of 19 Dec."""
    shop, dated = line.purchase.shop.shown_name(), line.purchase.bill_date
    if timezone.localdate(line.movement.happened_at) == dated:
        return shop
    return _("%(shop)s, bill of %(day)s") % {"shop": shop, "day": short_day(dated)}


# ---------------------------------------------------------------------------------------
# What New purchase starts from (STOCK-22, STOCK-23, STOCK-63)
# ---------------------------------------------------------------------------------------


def _bought_lately(workshop, branch, shop):
    """The lines of this shop's last 12 months (STOCK-22)."""
    since = timezone.localdate() - datetime.timedelta(days=USUAL_PRODUCTS_DAYS)
    return (
        PurchaseLine.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(purchase__shop=shop, purchase__bill_date__gte=since)
    )


def has_usual_products(workshop, branch, shop):
    """Whether New purchase lists any product by itself (STOCK-22)."""
    lines = _bought_lately(workshop, branch, shop)
    return lines.filter(movement__product__is_active=True).exists()


def brought_nothing_lately(workshop, branch, shop):
    """Whether nothing was bought from this shop in the last 12 months, also nothing that is turned
    off since, so New purchase may say so (STOCK-22)."""
    return not _bought_lately(workshop, branch, shop).exists()


def usual_products(workshop, branch, shop):
    """The products New purchase lists by itself: those turned on that were bought from this shop in
    the last 12 months, the most often bought first, then the last bought, then by name, and at most
    100 (STOCK-22). Two queries."""
    times = (
        _bought_lately(workshop, branch, shop)
        .filter(movement__product__is_active=True)
        .order_by()
        .values("movement__product")
        .annotate(times=Count("purchase", distinct=True), last=Max("purchase__bill_date"))
        .order_by("-times", "-last", Lower("movement__product__name"), "movement__product")
    )
    keys = [row["movement__product"] for row in times[:USUAL_PRODUCTS_MOST]]
    return products_by_key(workshop, keys)


def products_by_key(workshop, keys):
    """These products in the order of their keys, each with its category. One that is not this
    workshop's is left out. One query."""
    found = Product.objects.for_workshop(workshop).select_related("category").in_bulk(keys)
    return [found[key] for key in keys if key in found]


def product_is_off_words(product):
    """Why the goods of a turned-off product do not move (STOCK-5)."""
    return _("%(name)s is turned off. Turn it on first, on its own page.") % {"name": product.name}


@dataclass(frozen=True)
class LastBill:
    """What the last bill that had a product says of it: how many came, the amount the paper prints
    for them before GST, and what they cost, with the bill's GST and less its discount. One product
    on two of its lines, as in two can sizes, counts together, and goods that cost nothing are no
    price (STOCK-23)."""

    quantity: Decimal
    amount: Decimal
    cost: Decimal

    @property
    def price_for_one(self):
        """What one cost, with GST, to the paisa."""
        return rounded(self.cost / self.quantity)

    def amount_for(self, quantity):
        """The amount before GST that this bill makes for so many (STOCK-63)."""
        return rounded(self.amount * quantity / self.quantity)


def last_bills(workshop, branch, products, *, shop=None, but=None):
    """What the last bill that had each of these products says of it, by the product's key: the last
    bill of any shop, whose price stands beside the one a line makes (STOCK-23), or with a `shop`
    that shop's own, whose amount is offered (STOCK-63). A bill where it was free is passed over.
    `but` is the purchase being changed, or its key, because it is never its own last bill. One
    query."""
    lines = (
        PurchaseLine.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(movement__product__in=products, amount__gt=0, movement__cost__gt=0)
        .exclude(purchase=but)
    )
    if shop is not None:
        lines = lines.filter(purchase__shop=shop)

    def on_one_bill(column):
        return Window(Sum(column), partition_by=[F("movement__product"), F("purchase")])

    found = (
        lines.annotate(
            many=on_one_bill("movement__quantity"),
            paper=on_one_bill("amount"),
            paid=on_one_bill("movement__cost"),
        )
        .order_by("movement__product", "-purchase__bill_date", "-purchase__typed_at", "-purchase")
        .distinct("movement__product")
        .values_list("movement__product", "many", "paper", "paid")
    )
    return {product: LastBill(*figures) for product, *figures in found}


@dataclass(frozen=True)
class LinePrice:
    """What a row of a purchase's page says beside its two boxes: what one of its goods costs on
    this bill, with what one cost on the last (STOCK-23), or, while its amount is empty, the amount
    this shop's own last bill makes (STOCK-63)."""

    product: Product
    #: How many are typed, None until they can be read.
    quantity: Decimal | None = None
    #: What one costs on this bill, with GST; None until both boxes hold a figure.
    price: Decimal | None = None
    #: The last bill that had the product, of any shop, and this shop's own; None for no bill.
    last: LastBill | None = None
    here: LastBill | None = None
    amount_is_empty: bool = False
    #: Goods that cost nothing: the bill gives them with 0 as their amount, or a credit paid it
    #: whole. They are no price. One that only rounds to 0 is, as when a line's two figures were
    #: typed in each other's box.
    is_free: bool = False

    @property
    def offer(self):
        """The amount that this shop's own last bill makes for the quantity typed; None when there
        is nothing to offer."""
        if self.quantity is None or self.here is None or not self.amount_is_empty:
            return None
        return self.here.amount_for(self.quantity)

    @property
    def shown_last(self):
        """What one cost on the last bill, where the row says it: under an offer, on the bill the
        offer is from; and beside a price, only when the two differ. Free goods are compared with
        nothing. None when it is not said."""
        if self.offer is not None:
            return self.here.price_for_one
        if self.last is None or self.is_free:
            return None
        last = self.last.price_for_one
        return last if self.price is None or is_news(self.price, last) else None

    @property
    def is_far(self):
        """Whether the price is so far from the last bill's that it turns amber and asks."""
        if self.price is None or self.is_free or self.last is None:
            return False
        return is_far_from(self.price, self.last.price_for_one)

    @property
    def asks_about_cans(self):
        """Whether cans may have been typed for litres with no older price to show it: at the first
        bill of a product kept in litres."""
        is_first = self.price is not None and not self.is_free and self.last is None
        return is_first and self.product.unit == Unit.LITRE

    @property
    def shown_quantity(self):
        """How many, as people write it: 2, 24.5."""
        return quantity_words(self.quantity)


# ---------------------------------------------------------------------------------------
# A purchase as it is saved, for its change and its delete (STOCK-28, STOCK-29, STOCK-48)
# ---------------------------------------------------------------------------------------


#: What the change history calls a line's quantity, and the day of the count that has its goods in
#: it (STOCK-28).
HOW_MANY = "quantity"
COUNTED_ON = "counted_on"


@dataclass(frozen=True)
class OnceDeleted:
    """What the shelf would say of a product once a purchase of it is deleted (STOCK-28), and
    whether a count holds its goods, so the number stays though they go (STOCK-48)."""

    shelf: ShelfThen
    is_held: bool


def shelves_without(workshop, branch, lines):
    """The same for each product of a purchase, for the question of its delete, in the order of its
    lines."""
    gone = [Placed(line.product.pk, line.quantity, line.movement.happened_at) for line in lines]
    products = list(dict.fromkeys(goods.product for goods in gone))
    shelves = shelves_then(workshop, branch, products, gone=gone)
    held = {goods.product for goods in gone if shelves[goods.product].holds(goods.happened_at)}
    return [OnceDeleted(shelves[key], is_held=key in held) for key in products]


def counts_that_hold(workshop, branch, lines):
    """The day of the last count that has the goods of each of these lines in it, by the line's key;
    a line whose goods came after it, or whose product was never counted, is not in it (STOCK-10).
    One query."""
    shelves = shelves_then(workshop, branch, {line.product.pk for line in lines})
    return {
        line.pk: shelves[line.product.pk].counted_on
        for line in lines
        if shelves[line.product.pk].holds(line.movement.happened_at)
    }


@dataclass(frozen=True)
class NumberSaid:
    """What the notice after a save says of a product whose last count stands near its goods
    (STOCK-48). `stays` when that count has them in it, so the number is as it was; `by` is then how
    many more of them a change has, below 0 for fewer: some may have come, or gone back, after that
    count. Else an answer put goods after the count, or in it, and the number moved."""

    shelf: ShelfThen
    stays: bool
    by: Decimal = ZERO

    @property
    def words(self):
        """The same in plain words. The number that stays is the count's own, unless something moved
        the shelf since; and a change names that count, because it may be long ago."""
        said = {
            "name": self.shelf.product.name,
            "now": self.shelf.shown_now,
            "day": short_day(self.shelf.counted_on),
        }
        if not self.stays:
            return _("%(name)s is %(now)s now.") % said
        words = _("%(name)s stays at %(now)s, as it was counted.")
        if self.by or self.shelf.now != self.shelf.counted:
            words = _(
                "%(name)s stays at %(now)s, because the count of %(day)s had these goods in it."
            )
        again = ""
        if self.by > 0:
            again = _("If some came after that, count it again.")
        elif self.by < 0:
            again = _("If goods went back to the shop after that, count it again.")
        return f"{words % said} {again}".rstrip()


def numbers_after(workshop, branch, purchase):
    """What the notice says of a purchase that was just saved: each product that was counted on its
    bill's day or later, in the order of its lines, because its person was asked about that count
    (STOCK-48). Two queries."""
    lines = lines_of(workshop, branch, purchase)
    shelves = shelves_then(workshop, branch, {line.product.pk for line in lines})
    found = {}
    for line in lines:
        shelf = shelves[line.product.pk]
        is_held = shelf.holds(line.movement.happened_at)
        if is_held or shelf.is_counted_since(purchase.bill_date):
            found[line.product.pk] = NumberSaid(shelf, stays=is_held)
    return list(found.values())


def numbers_after_change(workshop, branch, purchase, kept, products):
    """The same for a change: a product that it has another quantity of, though its number stays,
    and one whose goods it put on the other side of the last count. `kept` is the change as it was
    kept, so the first send and a second one say the same, and `products` the product of each row
    the page sent, by the row's id, because a line that was taken off is gone. Two queries."""
    lines = {line.pk: line for line in lines_of(workshop, branch, purchase)}
    products = products | {key: line.product.pk for key, line in lines.items()}
    shelves = shelves_then(workshop, branch, set(products.values()))
    before, after = figures_before(kept), figures_after(kept)
    had, has = _of_each_line(before, HOW_MANY), _of_each_line(after, HOW_MANY)
    was_in, now_in = _of_each_line(before, COUNTED_ON), _of_each_line(after, COUNTED_ON)
    # Of each product: how many more the purchase has, how many more of them count on the shelf, and
    # whether they stood in the count before, and stand in it now, however its rows changed.
    more, moved = defaultdict(Decimal), defaultdict(Decimal)
    stood, stand = defaultdict(set), defaultdict(set)
    for key, product in products.items():
        line, shelf = lines.get(key), shelves[product]
        many = line.quantity if line else ZERO
        is_in = line is not None and shelf.holds(line.movement.happened_at)
        # A figure that did not move was not kept, so it is what it is now.
        was, now = had.get(key, many) or ZERO, has.get(key, many) or ZERO
        is_from, is_to = bool(was_in.get(key, is_in)), bool(now_in.get(key, is_in))
        more[product] += now - was
        moved[product] += (ZERO if is_to else now) - (ZERO if is_from else was)
        if was:
            stood[product].add(is_from)
        if now:
            stand[product].add(is_to)
    found = []
    for key, by in more.items():
        shelf = shelves[key]
        went_over = stand[key] and stand[key] != stood[key]
        if shelf.counted_at is None:
            continue
        if not moved[key] and by:
            found.append(NumberSaid(shelf, stays=True, by=by if stood[key] else ZERO))
        elif moved[key] and went_over:
            # New goods were asked about only when the count is of the bill's day or later.
            if stood[key] or shelf.is_counted_since(purchase.bill_date):
                found.append(NumberSaid(shelf, stays=False))
    return found


def _of_each_line(figures, name):
    """One figure of each line in a kept change, like how many, by the line's key."""
    return {
        figure.row: value
        for figure, value in figures.items()
        if isinstance(figure, RowFigure) and figure.name == name
    }


def purchase_stamp(purchase, lines):
    """The money and the goods of a saved purchase in a few letters: its date, its figures, and each
    line with where its goods stand on the shelf. A page keeps it as it opens, so a change sent
    after someone else changed one of them is refused whole (STOCK-29, SHOP-82)."""
    money = [
        purchase.bill_date,
        astuple(purchase.figures),
        [
            (line.pk, line.product.pk, line.quantity, line.amount, line.movement.happened_at)
            for line in lines
        ],
    ]
    return stamp_of(money)


def purchase_figures(purchase, lines, counted_on):
    """The figures of a purchase as the change history keeps them (STOCK-28, CHANGE-4): its date,
    its total, the figures under its lines and the parts for a car on its bill, None for one its
    bill does not have; and of each line how many, their amount, and the day of the count that holds
    them, None for none (counts_that_hold()). With its total they say what its paper says."""
    figures = purchase.figures
    kept = {
        "bill_date": purchase.bill_date,
        "total": figures.total,
        "gst": figures.gst or None,
        "other_charge": figures.other_charge or None,
        "discount": figures.discount or None,
        "car_parts": figures.car_parts or None,
    }
    for line in lines:
        name = line.product.name
        # The unit stands with the quantity, because the change outlives the product's card.
        words = f"{name}, {line.product.units}"
        kept[RowFigure(HOW_MANY, QUANTITY, of=words, row=line.pk)] = line.quantity
        kept[RowFigure("amount", MONEY, of=name, row=line.pk)] = line.amount
        kept[RowFigure(COUNTED_ON, DATE, of=name, row=line.pk)] = counted_on.get(line.pk)
    return kept


# ---------------------------------------------------------------------------------------
# A shop's payments and discounts (SHOP-45, SHOP-47, SHOP-54)
# ---------------------------------------------------------------------------------------

#: The two records that lower what is to pay, a payment before the discount typed with it.
MONEY_RECORDS = (ShopPayment, ShopDiscount)


@dataclass(frozen=True)
class SavedPay:
    """One entry of a shop's payments: what one send of Record a payment saved, under its one key, a
    payment, a discount, or both (SHOP-54, SHOP-56). The two are one row, one in the count, and one
    delete (SHOP-47, SHOP-60)."""

    payment: ShopPayment | None
    discount: ShopDiscount | None

    @property
    def record(self):
        """The record that stands for the entry: its payment, or a discount saved alone."""
        return self.payment or self.discount

    @property
    def discount_with_it(self):
        """The discount that goes with its payment; None for one saved alone."""
        return self.discount if self.payment else None

    @property
    def records(self):
        return [record for record in (self.payment, self.discount) if record is not None]

    @property
    def shop_id(self):
        return self.record.shop_id

    @property
    def day(self):
        return self.record.day

    def kept_figures(self):
        """What its delete keeps, as one change: the day and the amount of its record, and of a
        payment also the discount that goes with it (SHOP-62)."""
        figures = self.record.kept_figures()
        if self.discount_with_it:
            figures["discount"] = self.discount.amount
        return figures


def saved_pay(workshop, branch, key):
    """What was saved under this key; None when nothing was. Pay asks this first, so a double tap
    gets the answer of the first send (SHOP-54)."""
    payment, discount = (saved_record(workshop, branch, model, key) for model in MONEY_RECORDS)
    return SavedPay(payment, discount) if payment or discount else None


def like_payment(workshop, branch, shops, amount, day):
    """The payment saved already that looks like this one, typed again by another person (SHOP-90);
    None when there is none. It has the same amount and a day at most 3 days away, whoever typed it
    and however it was paid, at one of these `shops`: the shop to pay, then its account on the other
    list. Of two, the one of the nearest day, then the one on this list, because the other one may
    be the other half of one payment, then the last typed. A day that is refused, like one in the
    year 1, has none."""
    if wrong_day(day) is not None:
        return None
    near = datetime.timedelta(days=LIKE_PAYMENT_DAYS)
    found = (
        ShopPayment.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop__in=shops, amount=amount, paid_on__range=(day - near, day + near))
        .select_related("shop", "typed_by")
        .order_by("-typed_at", "-pk")
    )
    here = shops[0].pk
    return min(
        found,
        key=lambda payment: (abs(payment.paid_on - day), payment.shop_id != here),
        default=None,
    )


def left_after(workshop, branch, shop, *, amount=None, discount=None, day=None):
    """What this amount, this discount, or both would leave to pay to the shop, for the line that
    says it while they are typed and for the save (SHOP-89). For an amount it also looks for the
    like payment near its `day` that is saved already (SHOP-90)."""
    now = money_of(workshop, branch, shop)
    other = other_account_of(workshop, branch, shop, now)
    like = None
    if amount is not None:
        accounts = [shop] if other is None else [shop, other.shop]
        like = like_payment(workshop, branch, accounts, amount, day)
    return WhatIsLeft(now, other, amount, discount, like)


def window_refusal(workshop, branch, user, part):
    """Why this person may not change the amount of this part now, in plain words; None when they
    may (CHANGE-12). A part is a purchase, so no edit window holds it (CHANGE-19); but one paid on
    the spot is money that moved, and its payment's window holds for its price too (SHOP-71)."""
    payment = paid_on_the_spot(workshop, branch, part)
    if payment is None:
        return None
    return money_change_refusal(workshop, user, payment.typed_at, happened=PRICE_TYPED_AGO)


def delete_refusal(workshop, branch, user, record, own_limits=None):
    """Why this person may not delete this part, payment, discount or purchase now, in plain words;
    None when they may (CHANGE-12).

    A payment and a discount keep the edit window, counted from the moment they were typed
    (SHOP-61), and their day must be one this person may date money on, because what was wrong is
    typed again (CHANGE-21). A part at Cash purchase goes with its payment, so both hold for it, and
    that payment is never deleted alone (SHOP-71); with no price yet it has none, but its day is a
    money day already (SHOP-70). Any other part is a purchase, and so is a purchase of stock: each
    is checked against the shop's paper days later, so neither holds (CHANGE-19, STOCK-28). A list
    reads the workshop's limits once and hands them over as `own_limits`.
    """
    if isinstance(record, ShopPayment) and record.part_id:
        return PAID_WITH_ITS_PART
    money, happened = record, TYPED_AGO
    if isinstance(record, ShopPart | Purchase):
        if not record.shop.is_cash_purchase:
            return None
        money, happened = paid_on_the_spot(workshop, branch, record), PRICE_TYPED_AGO
    late = money and money_change_refusal(
        workshop, user, money.typed_at, happened=happened, own_limits=own_limits
    )
    return late or money_day_refusal(workshop, user, record.day, own_limits=own_limits)


@dataclass(frozen=True)
class MoneyRow:
    """One entry of a shop's payments, as its card lists it (SHOP-47): why this person may not
    delete it now, in words, which the card shows in place of Delete (CHANGE-12); and the key its
    delete is kept under."""

    entry: SavedPay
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
    """Which entries the period holds, each as its key, the newest day first, and of one day the
    last typed first (SHOP-47): the payments, and the discounts saved alone. One query of both
    tables, and only keys, so a page reads only its own records."""
    asked = []
    its_payment = ShopPayment.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
    for kind, model in enumerate(MONEY_RECORDS):
        rows = model.objects.for_workshop(workshop).for_branch(branch).filter(shop=shop)
        if model is ShopDiscount:
            # One saved with a payment has that payment's key, and stands in its row.
            rows = rows.exclude(Exists(its_payment.filter(pk=OuterRef("pk"))))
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
    """How many entries the period holds, a payment with its discount as one, for the button that
    opens them (SHOP-47)."""
    return _places_of_payments(workshop, branch, shop, chosen).count()


def payments_of(workshop, branch, user, shop, chosen, page):
    """A shop's payments and discounts of the period, the newest first, 15 to a page as v1, a
    payment with the discount saved with it as one entry, each with whether this person may delete
    it now (SHOP-45, SHOP-47, SHOP-61). The same number of queries, however many."""
    found = one_page(_places_of_payments(workshop, branch, shop, chosen), page, PAYMENTS_PAGE_SIZE)
    keys = [key for _kind, key, *_rest in found.object_list]
    # An entry's key finds its payment, its discount, or both.
    payments, discounts = (
        model.objects.for_workshop(workshop)
        .for_branch(branch)
        .filter(shop=shop)
        .select_related("typed_by")
        .in_bulk(keys)
        for model in MONEY_RECORDS
    )
    own_limits = limits(workshop)
    entries = [SavedPay(payments.get(key), discounts.get(key)) for key in keys]
    return ShopPayments(
        chosen=chosen,
        count=found.paginator.count,
        page=found.number,
        pages=found.paginator.num_pages,
        rows=[
            MoneyRow(entry, delete_refusal(workshop, branch, user, entry.record, own_limits))
            # One that someone deleted since its place was read is left out.
            for entry in entries
            if entry.record is not None
        ],
    )


# ---------------------------------------------------------------------------------------
# A shop's statement (SHOP-72 to SHOP-75, SHOP-80, SHOP-83 to SHOP-88, STOCK-31)
# ---------------------------------------------------------------------------------------

#: The most goods of a purchase in one row of a statement. A row never splits (SHOP-85), so a longer
#: purchase goes on in the next row, which may stand on the next page (STOCK-31). In one row, a long
#: first one would leave page 1 with nothing but the shop's name.
GOODS_IN_A_ROW = 10


@dataclass(frozen=True)
class StatementLine:
    """One line of a statement: a part, a purchase of stock with its goods, a payment or a discount,
    and the shop's figures after it (SHOP-72, STOCK-31)."""

    record: ShopPart | Purchase | ShopPayment | ShopDiscount
    after: ShopMoney
    goods: PurchaseGoods | None = None

    @property
    def is_part(self):
        return isinstance(self.record, ShopPart)

    @property
    def is_payment(self):
        return isinstance(self.record, ShopPayment)

    @property
    def goods_by_row(self):
        """The goods of a purchase, as many to a row as one may hold (STOCK-31)."""
        return list(itertools.batched(self.goods.lines, GOODS_IN_A_ROW, strict=False))


@dataclass(frozen=True)
class Statement:
    """A shop's statement, worked out when it is read (SHOP-72): its days, with no first one for
    All time; the shop's figures before them; and a line for each part, or purchase of stock, each
    payment and each discount. The paper reads nothing else of the shop or of the workshop but their
    names (SHOP-80), and whether the shop has an account on the other list too, which has a
    statement of its own (STOCK-61)."""

    shop: Shop
    first: datetime.date | None
    last: datetime.date
    before: ShopMoney
    lines: list
    made_at: datetime.datetime
    is_one_of_two: bool = False

    @property
    def is_of_stock(self):
        """Whether it is a stock shop's, which lists purchases where a spare shop's lists parts."""
        return self.shop.kind == ShopKind.STOCK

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
    def purchases(self):
        """How many purchases of stock it lists, for a stock shop's head."""
        return self.after.purchases - self.before.purchases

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
    """Of these parts, purchases, payments or discounts, those whose day in the money compares so
    with `day`: "lt", "lte" or "gte"."""
    return rows.filter(**{f"{rows.model.DAY}__{compare}": day})


def statement_of(workshop, branch, shop, chosen, now=None):
    """A shop's statement for the chosen period (SHOP-72); None when the period has more lines than
    one statement holds (SHOP-88), where a purchase of stock counts as its own lines (STOCK-31).
    It never has a day in the future: it ends today when the period ends later. Of one day, what was
    bought comes first, then the payments, then the discounts, each as they were typed (SHOP-83).
    At most 14 queries, however many lines."""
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
    purchases = [record for record in records if isinstance(record, Purchase)]
    bought = _lines_of(workshop, branch, purchases)[: STATEMENT_LINES + 1]
    if len(records) - len(purchases) + len(bought) > STATEMENT_LINES:
        return None
    goods = _by_purchase(bought)
    # A stable sort, so the records of one day stay in the order they were read: part, purchase,
    # payment, discount, and each as it was typed.
    records.sort(key=lambda record: record.day)
    lines, money = [], before
    for record in records:
        money = money_with(money, record)
        its_goods = None
        if isinstance(record, Purchase):
            its_goods = PurchaseGoods(record, goods[record.pk])
        lines.append(StatementLine(record, money, its_goods))
    there = on_the_other_list(workshop, shop)
    is_one_of_two = there is not None and money_of(workshop, branch, there).has_any
    return Statement(shop, first, last, before, lines, made_at=now, is_one_of_two=is_one_of_two)


def _file_day(day):
    """A day in a file's name, as the paper prints it, like 1-Dec-2026, in English whatever the
    reader's language: only the letters A to Z reach a file's name (PRINT-4)."""
    return f"{day.day}-{day:%b}-{day.year}"


def statement_file_name(statement):
    """The name of the statement's PDF, with no ".pdf": the shop, then the word and the days, which
    are never cut, like Bosch Car Service Kochi Statement 1-Dec-2026 to 15-Dec-2026 (SHOP-74). A
    shop with two accounts gets two papers, so each says which one it is (STOCK-61)."""
    word = "Statement"
    if statement.is_one_of_two:
        word += " for stock" if statement.is_of_stock else " for car parts"
    last = _file_day(statement.last)
    if statement.first is None:
        days = f"up to {last}"
    elif statement.first == statement.last:
        days = last
    else:
        days = f"{_file_day(statement.first)} to {last}"
    return named_file([statement.shop.name], f"{word} {days}")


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
