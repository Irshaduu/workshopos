"""The stock: the products the workshop keeps on its shelf, and every movement that changed how
many there are (docs/rules/stock.md, ADR-0046)."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Floor, Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext_lazy

from apps.core.money import MoneyField
from apps.core.quantity import (
    QUANTITY_ABOVE_ZERO,
    QUANTITY_BELOW_ZERO,
    QUANTITY_DIGITS,
    QUANTITY_PLACES,
    SMALLEST_QUANTITY,
    quantity_words,
)
from apps.core.text import kept_as_typed
from apps.workshops.constraints import SameWorkshop
from apps.workshops.models import BranchModel, WorkshopModel

NAME_MAX_LENGTH = 100
REASON_MAX_LENGTH = 255
#: A product's number adds up all that moved it, so it has more room than one quantity.
NUMBER_DIGITS = 12

TYPE_A_CATEGORY = _("Type a category.")
TYPE_A_NAME = _("Type a name.")
#: Says what to do about a turned-off product too, because the list keeps those closed (STOCK-5).
NAME_TAKEN = _(
    "This category already has a product with this name. If it is turned off, turn it on again."
)
CATEGORY_TAKEN = _("This category is already there.")
WHOLE_PIECES = _("A piece is a whole number, like 4.")
PRICE_ABOVE_ZERO = _("Type an amount above zero, or leave it empty.")
WHY_DIFFERENT = _("Type why the count is different.")


class Unit(models.TextChoices):
    """What one of a product is (STOCK-4). A can or a bottle is a piece, or its litres are typed.
    Its word here is the one its list, its chip in a box and a new product's card all show."""

    PIECE = "piece", _("piece")
    LITRE = "litre", _("litre")
    KILOGRAM = "kilogram", _("kg")
    METRE = "metre", _("metre")


#: The words beside the price of one, each one whole text, so another language can say it its way.
PER_UNIT = {
    Unit.PIECE: _("per piece"),
    Unit.LITRE: _("per litre"),
    Unit.KILOGRAM: _("per kg"),
    Unit.METRE: _("per metre"),
}

#: The word beside a quantity in a sentence: for one of it, then for any other number.
UNIT_WORDS = {
    Unit.PIECE: ngettext_lazy("piece", "pieces", "many"),
    Unit.LITRE: ngettext_lazy("litre", "litres", "many"),
    Unit.KILOGRAM: ngettext_lazy("kg", "kg", "many"),
    Unit.METRE: ngettext_lazy("metre", "metres", "many"),
}


def unit_word(quantity, unit):
    """The word that stands beside this quantity: litre for 1, and litres for any other number, 0.5
    too."""
    return UNIT_WORDS[Unit(unit)] % {"many": 1 if abs(quantity) == 1 else 2}


def with_unit(quantity, unit):
    """A quantity as a screen says it, with its unit: 12 litres, 1 piece, 6.5 kg (STOCK-4)."""
    return f"{quantity_words(quantity)} {unit_word(quantity, unit)}"


def unit_problem(unit, quantity):
    """What is wrong with a quantity of this unit, in words; None when nothing is: a piece is a
    whole number (STOCK-4)."""
    return WHOLE_PIECES if unit == Unit.PIECE and quantity % 1 else None


class Category(WorkshopModel):
    """The word the customer's bill prints for a product, like Engine oil, never its brand
    (STOCK-2). It has no page of its own, and one with no product shows nowhere."""

    name = models.CharField(_("category"), max_length=NAME_MAX_LENGTH)

    class Meta(WorkshopModel.Meta):
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        constraints = [
            *WorkshopModel.Meta.constraints,
            models.UniqueConstraint(
                Lower("name"),
                "workshop",
                name="inventory_category_name_once",
                violation_error_message=CATEGORY_TAKEN,
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"),
                name="inventory_category_name_given",
                violation_error_message=TYPE_A_CATEGORY,
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        self.name = kept_as_typed(self.name)


class Product(WorkshopModel):
    """A thing the workshop keeps on its shelf (STOCK-1), shared by its branches, like a shop.

    What moved it belongs to a branch, and so does how many there are. That number is never kept
    here: it is worked out from the movements each time it is read (STOCK-7).
    """

    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="+", verbose_name=_("category")
    )
    name = models.CharField(_("name"), max_length=NAME_MAX_LENGTH)
    # No default: a unit nobody chose is a wrong one for ever, once the product has moved (STOCK-1).
    unit = models.CharField(_("unit"), max_length=10, choices=Unit)
    #: How many the shelf holds when it is full: Low stock is measured from it (STOCK-14).
    usually_kept = models.DecimalField(
        _("usually kept"),
        max_digits=QUANTITY_DIGITS,
        decimal_places=QUANTITY_PLACES,
        validators=[MinValueValidator(SMALLEST_QUANTITY, QUANTITY_ABOVE_ZERO)],
    )
    #: What a customer usually pays for one, often the MRP; empty for a thing that is never sold or
    #: has no usual price (STOCK-50). Who typed it last and when stand beside it: Cost went up reads
    #: the moment, to tell which purchases came after (STOCK-52).
    selling_price = MoneyField(_("selling price"), null=True, blank=True)
    selling_price_typed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("selling price typed by"),
    )
    selling_price_typed_at = models.DateTimeField(
        _("selling price typed at"), null=True, blank=True, editable=False
    )
    # False means turned off. A product is never deleted, because all that moved it points to it
    # (STOCK-5).
    is_active = models.BooleanField(_("turned on"), default=True, db_default=True)

    class Meta(WorkshopModel.Meta):
        verbose_name = _("product")
        verbose_name_plural = _("products")
        constraints = [
            *WorkshopModel.Meta.constraints,
            SameWorkshop("category", name="inventory_product_category_same_workshop"),
            # A turned-off product's name counts too: one used again is turned on (STOCK-3).
            models.UniqueConstraint(
                Lower("name"),
                "category",
                name="inventory_product_name_once",
                violation_error_message=NAME_TAKEN,
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"),
                name="inventory_product_name_given",
                violation_error_message=TYPE_A_NAME,
            ),
            models.CheckConstraint(
                condition=Q(unit__in=Unit.values), name="inventory_product_unit_known"
            ),
            models.CheckConstraint(
                condition=Q(usually_kept__gt=0),
                name="inventory_product_usually_kept_above_zero",
                violation_error_message=QUANTITY_ABOVE_ZERO,
            ),
            models.CheckConstraint(
                condition=~Q(unit=Unit.PIECE) | Q(usually_kept=Floor("usually_kept")),
                name="inventory_product_whole_pieces",
                violation_error_message=WHOLE_PIECES,
            ),
            models.CheckConstraint(
                condition=Q(selling_price__gt=0),
                name="inventory_product_selling_price_above_zero",
                violation_error_message=PRICE_ABOVE_ZERO,
            ),
            # A selling price always says who typed it and when, and none says neither.
            models.CheckConstraint(
                condition=Q(
                    selling_price__isnull=True,
                    selling_price_typed_by__isnull=True,
                    selling_price_typed_at__isnull=True,
                )
                | Q(
                    selling_price__isnull=False,
                    selling_price_typed_by__isnull=False,
                    selling_price_typed_at__isnull=False,
                ),
                name="inventory_product_selling_price_whole",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        # Here, so every save keeps one spelling and every rule, whoever calls it. The form says
        # the same beside each box first.
        self.name = kept_as_typed(self.name)
        if self.usually_kept is not None:
            problem = unit_problem(self.unit, self.usually_kept)
            if problem:
                raise ValidationError({"usually_kept": problem})

    @property
    def per_unit(self):
        """What stands beside the price or the cost of one: per litre (STOCK-4)."""
        return PER_UNIT[self.unit]

    @property
    def units(self):
        """Its unit's word for many, where a line of words names it: litres."""
        return unit_word(2, self.unit)

    @property
    def shown_usually(self):
        """How many are usually kept, with the unit: 20 litres."""
        return with_unit(self.usually_kept, self.unit)


class MovementKind(models.TextChoices):
    """What moved a product's number (ADR-0046): goods of a purchase came in, a job card used
    some, or someone counted the shelf. A new kind joins here, like goods given back to a shop."""

    CAME_IN = "came_in", _("Came in")
    USED = "used", _("Used")
    COUNTED = "counted", _("Counted")


class StockMovement(BranchModel):
    """One thing that changed how many of a product are on a branch's shelf (STOCK-7, STOCK-46).

    It keeps two moments: when it happened, which is its place in the order, and when it was
    typed. Only inventory's services make one, change one or take one away, so a number can always
    be explained by its movements (ADR-0046). A purchase's line, and later a job card's shelf
    part, point down to theirs; a count stands alone.
    """

    # Its index is the one below, which starts with it.
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,
        verbose_name=_("product"),
    )
    kind = models.CharField(_("what happened"), max_length=10, choices=MovementKind)
    #: How many came in or were used, or for a count how many were there.
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=QUANTITY_DIGITS,
        decimal_places=QUANTITY_PLACES,
        validators=[MinValueValidator(Decimal("0"), QUANTITY_BELOW_ZERO)],
    )
    happened_at = models.DateTimeField(_("happened at"))
    typed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("typed by"),
    )
    typed_at = models.DateTimeField(_("typed at"), default=timezone.now, editable=False)
    #: What the goods that came in cost: their share of what is owed for their bill. `suppliers`
    #: works it out and hands it down, in the same save (STOCK-44). 0 is goods that cost nothing.
    cost = MoneyField(_("cost"), allow_zero=True, null=True, blank=True)
    #: For a count: what the system said just before it, and why it differs (STOCK-12).
    said = models.DecimalField(
        _("the system said"),
        max_digits=NUMBER_DIGITS,
        decimal_places=QUANTITY_PLACES,
        null=True,
        blank=True,
    )
    reason = models.CharField(_("reason"), max_length=REASON_MAX_LENGTH, blank=True)
    #: The key of the send that saved a count. One send may count many products, each its own
    #: movement under that one key, so a double tap finds them all (STOCK-9, STOCK-12).
    count_key = models.UUIDField(_("count's key"), null=True, blank=True, editable=False)

    class Meta(BranchModel.Meta):
        verbose_name = _("stock movement")
        verbose_name_plural = _("stock movements")
        indexes = [
            models.Index(
                fields=["product", "branch", "happened_at"], name="inventory_movement_in_order"
            ),
        ]
        constraints = [
            *BranchModel.Meta.constraints,
            SameWorkshop("product", name="inventory_stockmovement_product_same_workshop"),
            # For a purchase's line, whose branch is its movement's (SameBranch).
            models.UniqueConstraint(
                fields=["branch", "id"], name="inventory_stockmovement_branch_id"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=MovementKind.values),
                name="inventory_stockmovement_kind_known",
            ),
            # An empty shelf is counted as 0; nothing comes in or is used by 0.
            models.CheckConstraint(
                condition=Q(quantity__gt=0) | Q(kind=MovementKind.COUNTED, quantity=0),
                name="inventory_stockmovement_quantity_above_zero",
                violation_error_message=QUANTITY_ABOVE_ZERO,
            ),
            models.CheckConstraint(
                condition=Q(cost__gte=0),
                name="inventory_stockmovement_cost_not_negative",
                violation_error_message=_("An amount cannot be negative."),
            ),
            # Goods are typed from their bill, so what came in always has its cost, and nothing
            # else has one (STOCK-20).
            models.CheckConstraint(
                condition=Q(kind=MovementKind.CAME_IN, cost__isnull=False)
                | (~Q(kind=MovementKind.CAME_IN) & Q(cost__isnull=True)),
                name="inventory_stockmovement_cost_came_in",
            ),
            # What a count keeps, and nothing else does (STOCK-12).
            models.CheckConstraint(
                condition=Q(kind=MovementKind.COUNTED, said__isnull=False, count_key__isnull=False)
                | (
                    ~Q(kind=MovementKind.COUNTED)
                    & Q(said__isnull=True, count_key__isnull=True, reason="")
                ),
                name="inventory_stockmovement_count_whole",
            ),
            models.CheckConstraint(
                condition=~Q(kind=MovementKind.COUNTED)
                | Q(quantity=F("said"))
                | Q(reason__regex=r"\S"),
                name="inventory_stockmovement_count_says_why",
                violation_error_message=WHY_DIFFERENT,
            ),
            models.UniqueConstraint(
                fields=["count_key", "product"], name="inventory_stockmovement_count_once"
            ),
            # Two counts of one product never share a moment, so which came last is never in
            # doubt. Its index finds the last count at once, however much was used since.
            models.UniqueConstraint(
                fields=["product", "branch", "happened_at"],
                condition=Q(kind=MovementKind.COUNTED),
                name="inventory_stockmovement_counts_in_order",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {quantity_words(self.quantity)}"

    def clean(self):
        self.reason = kept_as_typed(self.reason)

    @property
    def shown_reason(self):
        """Why a count differed, as a sentence: with a full stop when it has no end of its own."""
        return self.reason if self.reason.endswith((".", "!", "?")) else f"{self.reason}."
