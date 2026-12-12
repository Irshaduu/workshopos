"""The modules of accounts (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    Module("sign_in", _("Sign-in"), core=True),
    # The tab bar, the menu and the sidebar.
    Module("roles", _("Roles"), core=True),
    # Logins and devices, where New code makes each staff login (ADR-0041). Always on:
    # with it off, no Office or Floor device could ever sign in (ADR-0027).
    Module("staff_logins_and_devices", _("Staff logins and devices"), core=True),
)
