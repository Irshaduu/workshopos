"""The shops the workshop buys from, and each part bought from them (docs/rules/shops.md,
ADR-0044)."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Round
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.translation import gettext_lazy as _

from apps.core.money import BIGGEST_AMOUNT, DECIMAL_PLACES, MoneyField, rounded
from apps.core.text import kept_as_typed
from apps.workshops.constraints import SameWorkshop
from apps.workshops.models import BranchModel, WorkshopModel

NAME_MAX_LENGTH = 150
PHONE_MAX_LENGTH = 20
ADDRESS_MAX_LENGTH = 300

TYPE_A_NAME = _("Type a name.")
#: Says what to do about a turned-off shop too, because the list keeps those closed (SHOP-5,
#: SHOP-13).
NAME_TAKEN = _(
    "A shop with this name is already on the list. If it is turned off, turn it on again."
)


class Shop(WorkshopModel):
    """A place the workshop buys from, shared by its branches like a customer (SHOP-1, SHOP-3).

    Every kind of shop has this one record and the same money rules (ADR-0044). Until Stock
    shops are built, every shop is a spare shop, so there is no column for its kind yet.
    """

    name = models.CharField(_("name"), max_length=NAME_MAX_LENGTH)
    phone = models.CharField(_("phone"), max_length=PHONE_MAX_LENGTH, blank=True)
    address = models.CharField(_("address"), max_length=ADDRESS_MAX_LENGTH, blank=True)
    # False means turned off. A shop is never deleted, because what was bought from it and paid
    # to it points to it (SHOP-9).
    is_active = models.BooleanField(_("turned on"), default=True, db_default=True)

    class Meta(WorkshopModel.Meta):
        verbose_name = _("shop")
        verbose_name_plural = _("shops")
        constraints = [
            *WorkshopModel.Meta.constraints,
            # A turned-off shop's name counts too: a shop used again is turned on (SHOP-5).
            models.UniqueConstraint(
                Lower("name"),
                "workshop",
                name="suppliers_shop_name_once",
                violation_error_message=NAME_TAKEN,
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"\S"),
                name="suppliers_shop_name_given",
                violation_error_message=TYPE_A_NAME,
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        # Here, so every service that checks a shop before saving tidies it, whoever calls it,
        # and before the check that the name is free. The capitals stay as typed (SHOP-4).
        self.name = kept_as_typed(self.name)
        self.phone = kept_as_typed(self.phone)
        self.address = kept_as_typed(self.address)


# ---------------------------------------------------------------------------------------
# A shop part (SHOP-18 to SHOP-34, ADR-0044)
# ---------------------------------------------------------------------------------------

PART_NAME_MAX_LENGTH = 100
ORDERED_FOR_MAX_LENGTH = 255
#: A quantity holds up to 999999.99, v1's most, so 6.5 litres can be typed (SHOP-21).
QUANTITY_DIGITS = 8
QUANTITY_PLACES = 2
SMALLEST_QUANTITY = Decimal("0.01")
#: The boxes of a part that are money: together they make its amount (SHOP-23, SHOP-82).
MONEY_BOXES = ("quantity", "shop_price")

TYPE_THE_PART = _("Type the part.")
QUANTITY_ABOVE_ZERO = _("Type a quantity above zero.")
TYPE_THE_ORDERED_DAY = _("Type the day it was ordered.")
DAY_IN_THE_FUTURE = _("This day is in the future. Check the year.")
RECEIVED_TOO_EARLY = _("Received is before Ordered. Fix one of the two days.")
AMOUNT_TOO_BIG = _("This quantity and price come to too much. Check both.")


def amount_of(quantity, shop_price):
    """A part's amount: its quantity times its price each, rounded half up to the paisa; None
    while it is not priced (SHOP-23). The same sum as the amount column's, which PostgreSQL works
    out for every saved part: a test holds the two together. This one answers before anything is
    saved, for the sum a card shows while it is typed (SHOP-24) and for a change that moves the
    amount (SHOP-30)."""
    return None if shop_price is None else rounded(quantity * shop_price)


def amount_problem(quantity, shop_price):
    """What is wrong with a quantity and a price together, in words; None when nothing is: their
    amount must fit a money column (SHOP-25)."""
    amount = amount_of(quantity, shop_price)
    return AMOUNT_TOO_BIG if amount is not None and amount > BIGGEST_AMOUNT else None


def days_problems(ordered_on, received_on):
    """What is wrong with a part's two days, by box, in words: neither is in the future, India
    time, and it is never received before it was ordered (SHOP-26). Either may be None."""
    today = timezone.localdate()
    days = {"ordered_on": ordered_on, "received_on": received_on}
    problems = {box: DAY_IN_THE_FUTURE for box, day in days.items() if day and day > today}
    if not problems and ordered_on and received_on and received_on < ordered_on:
        problems["received_on"] = RECEIVED_TOO_EARLY
    return problems


class ShopPart(BranchModel):
    """One part really ordered or bought from a shop, owed from the day it was ordered, priced or
    not (SHOP-18, SHOP-20). It stays this one record until it is on a car (SHOP-19); until Parts
    on the job card is built, every one is a part in hand (SHOP-34), so it has no column for a car
    yet.

    Its amount is PostgreSQL's to work out, for each row, and nobody types it (SHOP-23). Its shop
    never changes: a part typed at the wrong shop is deleted and added again (SHOP-29).
    """

    shop = models.ForeignKey(
        Shop, on_delete=models.PROTECT, related_name="+", verbose_name=_("shop")
    )
    name = models.CharField(_("part"), max_length=PART_NAME_MAX_LENGTH)
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=QUANTITY_DIGITS,
        decimal_places=QUANTITY_PLACES,
        validators=[MinValueValidator(SMALLEST_QUANTITY, QUANTITY_ABOVE_ZERO)],
    )
    #: What the shop asks for one. Empty is Not priced, which adds nothing to what is to pay, and
    #: 0 is a free part (SHOP-22).
    shop_price = MoneyField(_("shop price each"), allow_zero=True, null=True, blank=True)
    #: The quantity times the price each, rounded half up to the paisa on purpose (ADR-0029);
    #: empty while the part is not priced (SHOP-23).
    amount = models.GeneratedField(
        expression=Round(F("quantity") * F("shop_price"), DECIMAL_PLACES),
        output_field=MoneyField(allow_zero=True),
        db_persist=True,
        verbose_name=_("amount"),
    )
    #: The part's day in the money: the balance, the statement and the paid marks read it
    #: (SHOP-28).
    ordered_on = models.DateField(_("ordered"))
    #: Empty while the part is On the way (SHOP-26).
    received_on = models.DateField(_("received"), null=True, blank=True)
    #: The car it was bought for, in words, like BMW X5 KL07AB1234 (SHOP-20).
    ordered_for = models.CharField(_("ordered for"), max_length=ORDERED_FOR_MAX_LENGTH, blank=True)
    typed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("typed by"),
    )
    typed_at = models.DateTimeField(_("typed at"), default=timezone.now, editable=False)

    class Meta(BranchModel.Meta):
        verbose_name = _("shop part")
        verbose_name_plural = _("shop parts")
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("shop", name="suppliers_shoppart_shop_same_workshop"),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"),
                name="suppliers_shoppart_name_given",
                violation_error_message=TYPE_THE_PART,
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="suppliers_shoppart_quantity_above_zero",
                violation_error_message=QUANTITY_ABOVE_ZERO,
            ),
            models.CheckConstraint(
                condition=Q(shop_price__gte=0),
                name="suppliers_shoppart_shop_price_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="suppliers_shoppart_amount_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            models.CheckConstraint(
                condition=Q(received_on__isnull=True) | Q(received_on__gte=F("ordered_on")),
                name="suppliers_shoppart_received_after_ordered",
                violation_error_message=RECEIVED_TOO_EARLY,
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        # Here, so every save keeps one spelling and every rule, whoever calls it. The form says
        # the same beside each box first.
        self.name = kept_as_typed(self.name)
        self.ordered_for = kept_as_typed(self.ordered_for)
        problems = days_problems(self.ordered_on, self.received_on)
        if self.quantity is not None and (
            problem := amount_problem(self.quantity, self.shop_price)
        ):
            problems["shop_price"] = problem
        if problems:
            raise ValidationError(problems)

    @property
    def is_priced(self):
        """Whether its shop price is typed: 0 counts, because it is a free part (SHOP-22)."""
        return self.shop_price is not None

    @property
    def on_the_way(self):
        """Ordered, and not received yet (SHOP-26)."""
        return self.received_on is None

    @property
    def shown_quantity(self):
        """Its quantity as people write it: 4 or 6.5, never 4.00 or 6.50."""
        return quantity_words(self.quantity)


def quantity_words(quantity):
    """A quantity as people write it, with no empty decimals: 4, 6.5, and 1,000 as every number
    is grouped (docs/DESIGN.md)."""
    return number_format(quantity.normalize(), force_grouping=True)
