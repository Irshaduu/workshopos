from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class InventoryConfig(AppConfig):
    """The stock: the products on the workshop's shelf, and all that moved them
    (docs/rules/stock.md)."""

    name = "apps.inventory"
    verbose_name = _("Inventory")

    def ready(self):
        # Hands inventory's own modules and permissions to the two lists, as every app does
        # from its ready() (ADR-0026).
        from apps.accounts.roles import add_permissions
        from apps.inventory import modules, permissions
        from apps.workshops.modules import add_modules

        add_modules(*modules.MODULES)
        add_permissions(self.label, permissions.PERMISSIONS)
