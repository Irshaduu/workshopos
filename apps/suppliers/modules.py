"""The modules of suppliers (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    # The shops, their money, and each part on a shop's page with its card.
    Module("spare_shop_ledgers", _("Spare shop ledgers")),
    # The shop parts on no car, and Add a part, Floor's too.
    Module("parts_in_hand", _("Parts in hand")),
)
