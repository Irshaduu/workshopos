from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SuppliersConfig(AppConfig):
    """The shops the workshop buys from (docs/rules/shops.md)."""

    name = "apps.suppliers"
    verbose_name = _("Suppliers")

    def ready(self):
        # Hands suppliers' own modules and permissions to the two lists, as every app does
        # from its ready() (ADR-0026), and to inventory what names the goods of a purchase on a
        # product's page (ADR-0046).
        from apps.accounts.roles import add_permissions
        from apps.inventory.selectors import add_source
        from apps.suppliers import modules, permissions
        from apps.suppliers.selectors import purchases_behind
        from apps.workshops.modules import add_modules

        add_modules(*modules.MODULES)
        add_permissions(self.label, permissions.PERMISSIONS)
        add_source(purchases_behind)
