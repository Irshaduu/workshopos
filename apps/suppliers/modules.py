"""The modules of suppliers (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (Module("spare_shop_ledgers", _("Spare shop ledgers")),)
