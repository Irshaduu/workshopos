"""What each role may do in suppliers (ADR-0026, SHOP-76 to SHOP-78).

Each permission names its roles one by one, never "every role", so a role added later
starts with none of them (ROLE-5). They are the shop side of the workshop, kept apart from
the customer side and the stock side, and never one permission for all that Office does. So
a team that buys can later see the shops without the customers' bills, and the other way
round.
"""

from apps.accounts.models import Role

PERMISSIONS = {
    # Seeing the shops, with their money, shop prices and statements, and saving them are two
    # permissions, so a read-only role added later can never save.
    "see_shops": {Role.OWNER, Role.OFFICE},
    # New shop, Edit shop, Turn off and Turn on.
    "save_shop": {Role.OWNER, Role.OFFICE},
    # A shop's phone, on every page and in every form that has it.
    "see_shop_phone": {Role.OWNER, Role.OFFICE},
    # Parts in hand, with no price for a role that does not see the shops' money (SHOP-32).
    "see_parts_in_hand": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # Add a part there. It is the mechanic who takes a delivery, so Floor adds one too.
    "save_part_in_hand": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # Typing a shop price, and changing or deleting a part. It chooses the form with the price
    # box, and shows the pencil and the bin.
    "save_shop_price": {Role.OWNER, Role.OFFICE},
    # Typing a purchase of stock from a shop's bill, changing it and deleting it: its amounts, the
    # shop side's part of it. Its pages need the stock side's permission too (STOCK-35).
    "save_purchase": {Role.OWNER, Role.OFFICE},
    # Paying a shop, typing its discount, and deleting them: Office within the edit window and the
    # back-date limit, an owner at any time (SHOP-61, CHANGE-21).
    "pay_shop": {Role.OWNER, Role.OFFICE},
}
