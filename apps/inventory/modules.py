"""The modules of inventory (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    # The Stock list with Low stock, a product's page with its stock history, and a product's card.
    Module("stock_list", _("Stock list and low stock")),
    # Count stock, the count of one product, and Count history. It counts what is on the list.
    Module("count", _("Count"), needs=("stock_list",)),
)
