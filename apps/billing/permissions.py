"""What each role may do in billing (ADR-0026, docs/rules/settle-bill.md).

Each permission names its roles one by one, never "every role", so a role added later
starts with none of them (ROLE-5).
"""

from apps.accounts.models import Role

PERMISSIONS = {
    # Office does the money (ROLE-19), and Floor never sees a price (ROLE-16, SETTLE-47).
    "see_bill": {Role.OWNER, Role.OFFICE},
    "settle_bill": {Role.OWNER, Role.OFFICE},
    # Cancelling a bill settled by mistake: Office within the edit window and on a day it may
    # date money on, owners at any time (SETTLE-60). Its own permission, so a role added later
    # may settle without cancelling.
    "cancel_bill": {Role.OWNER, Role.OFFICE},
    # Paid bills (PAID-3). Office sees the last 7 days of them, and owners every bill
    # (PAID-4, ROLE-20).
    "see_paid_bills": {Role.OWNER, Role.OFFICE},
    "see_every_paid_bill": {Role.OWNER},
    # The discount audit: owners only, because it shows what the workshop gave away
    # (PAID-16, ROLE-21).
    "see_discount_audit": {Role.OWNER},
    # The bill page's WhatsApp button, which opens the customer's own chat: owners only, the
    # owners' own choice in v1 (PRINT-9). Office still sends the bill with Share.
    "open_whatsapp_chat": {Role.OWNER},
    # The Workshop profile, an owner's page (PROFILE-1). Showing it and saving it are two
    # permissions, so a read-only role added later can never save (ROLE-5).
    "see_workshop_profile": {Role.OWNER},
    "save_workshop_profile": {Role.OWNER},
    # The logo's picture, on the bill page and on the Workshop profile (PROFILE-17).
    "see_logo": {Role.OWNER, Role.OFFICE},
}
