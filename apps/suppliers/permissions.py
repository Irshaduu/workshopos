"""What each role may do in suppliers (ADR-0026, SHOP-76 to SHOP-78).

Each permission names its roles one by one, never "every role", so a role added later
starts with none of them (ROLE-5). They are the shop side of the workshop, kept apart from
the customer side and the stock side, and never one permission for all that Office does. So
a team that buys can later see the shops without the customers' bills, and the other way
round.
"""

from apps.accounts.models import Role

PERMISSIONS = {
    # Seeing the shops and saving them are two permissions, so a read-only role added later
    # can never save.
    "see_shops": {Role.OWNER, Role.OFFICE},
    # New shop, Edit shop, Turn off and Turn on.
    "save_shop": {Role.OWNER, Role.OFFICE},
    # A shop's phone, on every page and in every form that has it.
    "see_shop_phone": {Role.OWNER, Role.OFFICE},
}
