"""The modules of suppliers (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    # The shops, their money, each part on a shop's page with its card, and paying a shop.
    Module("spare_shop_ledgers", _("Spare shop ledgers")),
    # A shop's discount is typed beside the amount paid, on the same page (SHOP-56).
    Module("shop_discounts", _("Shop discounts")),
    # The shop parts on no car, and Add a part, Floor's too.
    Module("parts_in_hand", _("Parts in hand")),
    # A shop's statement: its page and its PDF.
    Module("printed_shop_statement", _("Printed shop statement")),
)
