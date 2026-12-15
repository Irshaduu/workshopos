"""The shops the workshop buys from (docs/rules/shops.md, ADR-0044)."""

from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.core.text import kept_as_typed
from apps.workshops.models import WorkshopModel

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
