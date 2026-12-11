"""The modules of billing (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    # The bill page belongs here: it is where a bill is settled. Its PDF is Printed bill's.
    Module("settle_bill", _("Settle bill")),
    Module("printed_bill", _("Printed bill")),
    # Its records are workshops', and its page is here, beside the bill it fills (ADR-0040).
    Module("workshop_profile", _("Workshop profile")),
    # Its first, plain Paid bills now (SETTLE-53); the rest of it in Phase 6.
    Module("pending_and_paid_bills", _("Pending and paid bills")),
)
