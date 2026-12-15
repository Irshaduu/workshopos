from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SuppliersConfig(AppConfig):
    """The shops the workshop buys from (docs/rules/shops.md)."""

    name = "apps.suppliers"
    verbose_name = _("Suppliers")

    def ready(self):
        # Hands suppliers' own modules and permissions to the two lists, as every app does
        # from its ready() (ADR-0026).
        from apps.accounts.roles import add_permissions
        from apps.suppliers import modules, permissions
        from apps.workshops.modules import add_modules

        add_modules(*modules.MODULES)
        add_permissions(self.label, permissions.PERMISSIONS)
