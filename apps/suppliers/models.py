"""The shops the workshop buys from, each part bought for a car, each purchase of stock, and what is
paid to the shops (docs/rules/shops.md, docs/rules/stock.md, ADR-0044, ADR-0046)."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Round
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _

from apps.audit.models import LABEL_MAX_LENGTH, ChangedRecord
from apps.core.days import wrong_day
from apps.core.money import BIGGEST_AMOUNT, DECIMAL_PLACES, MoneyField, PaymentMethod, rounded
from apps.core.quantity import (
    QUANTITY_ABOVE_ZERO,
    QUANTITY_DIGITS,
    QUANTITY_PLACES,
    SMALLEST_QUANTITY,
    quantity_words,
)
from apps.core.text import kept_as_typed
from apps.inventory.models import StockMovement, with_unit
from apps.suppliers.purchase_money import ZERO, BillFigures, price_per_unit
from apps.workshops.constraints import SameBranch, SameWorkshop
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
#: The name Cash purchase is stored under (SHOP-67). A page shows its word through shown_name().
CASH_PURCHASE = "Cash purchase"
NAME_OF_CASH_PURCHASE = _(
    "Cash purchase is the name of a ready-made shop, for what is paid on the spot. Give this shop "
    "another name."
)


class ShopKind(models.TextChoices):
    """What a shop sells to the workshop: parts for one car, or what it keeps on its shelf. It
    comes from the list the shop is added from, and nobody is asked (SHOP-2)."""

    SPARE = "spare", _("Spare shop")
    STOCK = "stock", _("Stock shop")


class Shop(WorkshopModel):
    """A place the workshop buys from, shared by its branches like a customer (SHOP-1, SHOP-3).

    Every kind of shop has this one record and the same money rules (ADR-0044). Its kind never
    changes: a shop that sells both is two shops, one on each list, with two accounts (SHOP-2).

    One of a workshop's spare shops is ready-made: Cash purchase, for parts paid on the spot at any
    shop (SHOP-66). Nobody types it, changes it or turns it off (SHOP-67).
    """

    kind = models.CharField(_("kind"), max_length=10, choices=ShopKind, editable=False)
    name = models.CharField(_("name"), max_length=NAME_MAX_LENGTH)
    phone = models.CharField(_("phone"), max_length=PHONE_MAX_LENGTH, blank=True)
    address = models.CharField(_("address"), max_length=ADDRESS_MAX_LENGTH, blank=True)
    # False means turned off. A shop is never deleted, because what was bought from it and paid
    # to it points to it (SHOP-9).
    is_active = models.BooleanField(_("turned on"), default=True, db_default=True)
    is_cash_purchase = models.BooleanField(
        _("Cash purchase"), default=False, db_default=False, editable=False
    )

    class Meta(WorkshopModel.Meta):
        verbose_name = _("shop")
        verbose_name_plural = _("shops")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.CheckConstraint(
                condition=Q(kind__in=ShopKind.values), name="suppliers_shop_kind_known"
            ),
            # Cash purchase is always as it was made, and no other shop has its name. A name is used
            # once on each list, so this holds each list to one Cash purchase too (SHOP-66).
            models.CheckConstraint(
                condition=Q(
                    is_cash_purchase=True, name=CASH_PURCHASE, phone="", address="", is_active=True
                )
                | (Q(is_cash_purchase=False) & ~Q(name__iexact=CASH_PURCHASE)),
                name="suppliers_shop_cash_purchase_ready_made",
                violation_error_message=NAME_OF_CASH_PURCHASE,
            ),
            # Once on each list, and a turned-off shop's name counts too: a shop used again is
            # turned on (SHOP-5).
            models.UniqueConstraint(
                Lower("name"),
                "workshop",
                "kind",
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

    def shown_name(self):
        """Its name on every screen: Cash purchase in the reader's own language, any other shop's as
        it was typed (SHOP-67). The change history keeps the stored one."""
        return _("Cash purchase") if self.is_cash_purchase else self.name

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
#: The boxes of a part, in their order on its card. Its shop is never one of them (SHOP-29).
PART_BOXES = ("name", "ordered_for", "quantity", "shop_price", "ordered_on", "received_on")
#: Those that are money: together they make its amount (SHOP-23, SHOP-82).
MONEY_BOXES = ("quantity", "shop_price")
#: The box of how a part at Cash purchase is paid, Paid by: its payment's, not its own (SHOP-69).
PAID_BY = "method"

TYPE_THE_PART = _("Type the part.")
TYPE_THE_ORDERED_DAY = _("Type the day it was ordered.")
RECEIVED_TOO_EARLY = _("Received is before Ordered. Fix one of the two days.")
AMOUNT_TOO_BIG = _("This quantity and price come to too much. Check both.")


def amount_of(quantity, shop_price):
    """A part's amount: its quantity times its price per unit, rounded half up to the paisa; None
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


def wrong_days(days):
    """What is wrong with these typed days, by box, in words (SHOP-26, STOCK-27). One may be
    None."""
    problems = {box: wrong_day(day) for box, day in days.items() if day is not None}
    return {box: problem for box, problem in problems.items() if problem}


def days_problems(ordered_on, received_on):
    """What is wrong with a part's two days, by box, in words: as every typed day (wrong_days()),
    and it is never received before it was ordered (SHOP-26). Either may be None."""
    problems = wrong_days({"ordered_on": ordered_on, "received_on": received_on})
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

    #: The name of its day's column: its day in the money (SHOP-28).
    DAY = "ordered_on"
    #: Its kind in the change history (CHANGE-8).
    CHANGED_AS = ChangedRecord.SHOP_PART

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
    #: What the shop asks for one, with GST, as it is paid. Empty is Not priced, which adds nothing
    #: to what is to pay, and 0 is a free part (SHOP-22).
    shop_price = MoneyField(_("shop price per unit"), allow_zero=True, null=True, blank=True)
    #: The quantity times the price per unit, rounded half up to the paisa on purpose (ADR-0029);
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
            # For the payment made with a part, whose branch is the part's (SameBranch).
            models.UniqueConstraint(fields=["branch", "id"], name="suppliers_shoppart_branch_id"),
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

    def change_label(self):
        """It in words, as the change history names it (CHANGE-2)."""
        return f"{self.name}, {self.shop.name}"

    def kept_figures(self):
        """What its delete keeps: its day and its amount, or no amount while it is not priced
        (SHOP-31)."""
        return {"ordered_on": self.ordered_on, "amount": self.amount}

    @property
    def day(self):
        """Its day in the money: the day it was ordered (SHOP-28)."""
        return getattr(self, self.DAY)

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


# ---------------------------------------------------------------------------------------
# What is paid to a shop, and what it lets the workshop off (SHOP-50 to SHOP-62)
# ---------------------------------------------------------------------------------------

NOTE_MAX_LENGTH = 255


class ShopMoneyRecord(BranchModel):
    """What a payment to a shop and a shop's discount both keep: each lowers what is to pay to the
    shop, on its running balance, tied to no part (SHOP-50, SHOP-58). Only a payment made on the
    spot belongs to one (SHOP-69).

    Nobody changes either: it is deleted, and typed again (SHOP-60). One send of Record a payment
    saves a payment, a discount, or both, each under that send's one key, so a payment and the
    discount typed with it have the same key, each in its own table (SHOP-54).
    """

    #: The name of its day's column: a money day (CHANGE-13 to CHANGE-16).
    DAY = ""
    #: Its kind in the change history (CHANGE-8).
    CHANGED_AS = None

    shop = models.ForeignKey(
        Shop, on_delete=models.PROTECT, related_name="+", verbose_name=_("shop")
    )
    amount = MoneyField(_("amount"))
    note = models.CharField(_("note"), max_length=NOTE_MAX_LENGTH, blank=True)
    typed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("typed by"),
    )
    #: The moment it was typed in, which the edit window counts from, never its day (SHOP-61).
    typed_at = models.DateTimeField(_("typed at"), default=timezone.now, editable=False)

    class Meta(BranchModel.Meta):
        abstract = True
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("shop", name="%(app_label)s_%(class)s_shop_same_workshop"),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="%(app_label)s_%(class)s_amount_above_zero",
                violation_error_message=_("Type an amount above zero."),
            ),
        ]

    def __str__(self):
        return f"{self.shown_kind()} {floatformat(self.amount, '-2g')}"

    def clean(self):
        self.note = kept_as_typed(self.note)

    @property
    def day(self):
        """The day the money moved, or the discount was given."""
        return getattr(self, self.DAY)

    def shown_kind(self):
        """What it is, in a list: a payment's method, or the word Discount (SHOP-47)."""
        raise NotImplementedError

    def change_label(self):
        """It in words, as the change history names it (CHANGE-2), like "Kochi Spares, Cash 22,000,
        Weekly collection": it has no number of its own, and its note may be all that says what it
        was for. One name may stand on both lists (SHOP-2), so a stock shop's says which account it
        was: "Malabar Lubes, Stock shop, Cash 5,000". A long note is cut to fit, counted as
        PostgreSQL counts, each sign of a Malayalam letter too."""
        account = "" if self.shop.kind == ShopKind.SPARE else self.shop.get_kind_display()
        words = (self.shop.name, account, self, self.note)
        said = ", ".join(str(part) for part in words if str(part))
        if len(said) <= LABEL_MAX_LENGTH:
            return said
        return f"{said[: LABEL_MAX_LENGTH - 3].rstrip()}..."

    def kept_figures(self):
        """What its delete keeps: its day and its amount (SHOP-62)."""
        return {self.DAY: self.day, "amount": self.amount}


class ShopPayment(ShopMoneyRecord):
    """Money paid to a shop (SHOP-50). Paid means cash on every screen and every report, so a
    discount is never one of these (SHOP-55).

    One made on the spot, at Cash purchase, belongs to the part it paid: it is saved with the part's
    price, changes with it, and goes with it (SHOP-69, SHOP-71).
    """

    DAY = "paid_on"
    CHANGED_AS = ChangedRecord.SHOP_PAYMENT

    method = models.CharField(_("payment method"), max_length=20, choices=PaymentMethod)
    paid_on = models.DateField(_("paid"))
    #: The part it paid on the spot; empty for a payment on a shop's running balance.
    part = models.OneToOneField(
        ShopPart,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("part"),
    )

    class Meta(ShopMoneyRecord.Meta):
        verbose_name = _("shop payment")
        verbose_name_plural = _("shop payments")
        constraints = [
            *ShopMoneyRecord.Meta.constraints,
            SameWorkshop("part", name="suppliers_shoppayment_part_same_workshop"),
            SameBranch("part", name="suppliers_shoppayment_part_same_branch"),
            models.CheckConstraint(
                condition=Q(method__in=PaymentMethod.values),
                name="suppliers_shoppayment_method_known",
            ),
        ]

    def shown_kind(self):
        return self.get_method_display()

    def figures_of_its_part(self):
        """What was paid for a part on the spot, as the change history keeps it with that part: its
        day, and its amount under the way it was paid, like a bill's payments (SHOP-71,
        SETTLE-41)."""
        return {"paid_on": self.paid_on, self.method: self.amount}


class ShopDiscount(ShopMoneyRecord):
    """What a shop lets the workshop off, like 150 of 22,150 (SHOP-58). It moves no cash, and it
    never changes a part's cost."""

    DAY = "given_on"
    CHANGED_AS = ChangedRecord.SHOP_DISCOUNT

    given_on = models.DateField(_("given"))

    class Meta(ShopMoneyRecord.Meta):
        verbose_name = _("shop discount")
        verbose_name_plural = _("shop discounts")

    def shown_kind(self):
        return _("Discount")


# ---------------------------------------------------------------------------------------
# A purchase of stock (STOCK-19 to STOCK-29, ADR-0046)
# ---------------------------------------------------------------------------------------

BILL_NUMBER_MAX_LENGTH = 40
NOT_NEGATIVE = _("An amount cannot be negative.")


class Purchase(BranchModel):
    """The goods that came from a stock shop on one day, typed from the shop's own bill, with every
    amount on it (STOCK-19, STOCK-20). Its shop never changes: a purchase typed at the wrong one is
    deleted and typed again (STOCK-28).

    Its total is what is owed for it. That is its bill's own total, unless the bill has parts for a
    car on it or takes off goods given back, which are typed elsewhere (STOCK-24), so both are kept:
    the paper can always be compared, and is known when it is typed again (STOCK-36). The figures
    between its lines and its total are its GST, its other charge and its discount (BillFigures);
    the round-off is worked out from them, never stored (STOCK-49).
    """

    #: The name of its day's column: its day in the money (STOCK-17).
    DAY = "came_on"
    #: Its kind in the change history (CHANGE-8).
    CHANGED_AS = ChangedRecord.PURCHASE

    shop = models.ForeignKey(
        Shop, on_delete=models.PROTECT, related_name="+", verbose_name=_("shop")
    )
    #: The day the goods came, and so their place among the stock movements (STOCK-27).
    came_on = models.DateField(_("came on"))
    #: What the shop's bill prints at its top. Both may stay empty (STOCK-26).
    bill_number = models.CharField(_("bill number"), max_length=BILL_NUMBER_MAX_LENGTH, blank=True)
    bill_date = models.DateField(_("bill date"), null=True, blank=True)
    bill_total = MoneyField(_("total on the bill"), allow_zero=True)
    total = MoneyField(_("total"), allow_zero=True)
    gst = MoneyField(_("GST"), allow_zero=True, default=ZERO)
    other_charge = MoneyField(_("other charge"), allow_zero=True, default=ZERO)
    discount = MoneyField(_("discount"), allow_zero=True, default=ZERO)
    typed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("typed by"),
    )
    typed_at = models.DateTimeField(_("typed at"), default=timezone.now, editable=False)

    class Meta(BranchModel.Meta):
        verbose_name = _("purchase")
        verbose_name_plural = _("purchases")
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("shop", name="suppliers_purchase_shop_same_workshop"),
            # For its lines, whose branch is the purchase's (SameBranch).
            models.UniqueConstraint(fields=["branch", "id"], name="suppliers_purchase_branch_id"),
            models.CheckConstraint(
                condition=Q(bill_total__gte=0),
                name="suppliers_purchase_bill_total_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
            models.CheckConstraint(
                condition=Q(total__gte=0),
                name="suppliers_purchase_total_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
            models.CheckConstraint(
                condition=Q(gst__gte=0),
                name="suppliers_purchase_gst_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
            models.CheckConstraint(
                condition=Q(other_charge__gte=0),
                name="suppliers_purchase_other_charge_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
            models.CheckConstraint(
                condition=Q(discount__gte=0),
                name="suppliers_purchase_discount_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
            # The bill says more than its lines and their GST, or less: never both (STOCK-24).
            models.CheckConstraint(
                condition=Q(other_charge=0) | Q(discount=0),
                name="suppliers_purchase_more_or_less",
            ),
            # What is typed elsewhere is all that was left to explain, so nothing else is kept.
            models.CheckConstraint(
                condition=Q(total=F("bill_total")) | Q(other_charge=0, discount=0),
                name="suppliers_purchase_one_reason",
            ),
        ]

    def __str__(self):
        return self.named()

    def named(self):
        """It in words: its bill's number, or the day its goods came when the bill has none."""
        if self.bill_number:
            return _("bill %(number)s") % {"number": self.bill_number}
        return date_format(self.came_on)

    def clean(self):
        self.bill_number = kept_as_typed(self.bill_number)
        if problems := wrong_days({"came_on": self.came_on, "bill_date": self.bill_date}):
            raise ValidationError(problems)

    def change_label(self):
        """It in words, as the change history names it (CHANGE-2, STOCK-28): its shop, its bill's
        number or its day, and its total, like "Malabar Lubes, bill 4521, 29,100"."""
        return f"{self.shop.name}, {self.named()}, {floatformat(self.total, '-2g')}"

    @property
    def day(self):
        """Its day in the money: the day its goods came (STOCK-17)."""
        return getattr(self, self.DAY)

    @property
    def figures(self):
        """What it keeps under its lines."""
        elsewhere = self.bill_total - self.total
        return BillFigures(self.total, self.gst, self.other_charge, self.discount, elsewhere)


class PurchaseLine(BranchModel):
    """One line of a purchase: the amount its bill prints for it, 0 for free goods (STOCK-19,
    STOCK-20). The product and how many came are its stock movement's, one floor lower, so each fact
    has one home (ADR-0046). One product may have two lines, as a bill lists one oil in two can
    sizes (STOCK-22)."""

    purchase = models.ForeignKey(
        Purchase, on_delete=models.PROTECT, related_name="lines", verbose_name=_("purchase")
    )
    movement = models.OneToOneField(
        StockMovement,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("stock movement"),
    )
    amount = MoneyField(_("amount"), allow_zero=True)

    class Meta(BranchModel.Meta):
        verbose_name = _("purchase line")
        verbose_name_plural = _("purchase lines")
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("purchase", name="suppliers_purchaseline_purchase_same_workshop"),
            SameBranch("purchase", name="suppliers_purchaseline_purchase_same_branch"),
            SameWorkshop("movement", name="suppliers_purchaseline_movement_same_workshop"),
            SameBranch("movement", name="suppliers_purchaseline_movement_same_branch"),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="suppliers_purchaseline_amount_not_negative",
                violation_error_message=NOT_NEGATIVE,
            ),
        ]

    def __str__(self):
        return f"{self.product.name} {self.shown_quantity}"

    @property
    def product(self):
        return self.movement.product

    @property
    def quantity(self):
        return self.movement.quantity

    @property
    def shown_quantity(self):
        """How many came, with the unit: 20 litres (STOCK-4)."""
        return with_unit(self.quantity, self.product.unit)

    @property
    def price_per_unit(self):
        """What one cost on the bill, before any tax at its bottom (STOCK-23)."""
        return price_per_unit(self.amount, self.quantity)
