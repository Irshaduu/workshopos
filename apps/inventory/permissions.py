"""What each role may do in inventory (ADR-0026, STOCK-34).

Each permission names its roles one by one, never "every role", so a role added later starts with
none of them (ROLE-5). They are the stock side of the workshop, kept apart from the shop side and
the customer side, so a Parts Manager later is one list of permissions.
"""

from apps.accounts.models import Role

PERMISSIONS = {
    # The Stock list, Low stock and a product's page. A price on them asks for its own permission.
    "see_stock": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # What a product costs: its cost per unit, what goods that came in cost, and what a count found
    # more or less is worth. It is a shop's price in another form, so with What Office sees the two
    # are hidden together (STOCK-34).
    "see_cost": {Role.OWNER, Role.OFFICE},
    # What a product is sold for, and typing it on the product's card (STOCK-50): whoever types it
    # sees it. What is left on each one, and Cost went up, say the cost too, so they ask for both.
    "see_selling_price": {Role.OWNER, Role.OFFICE},
    "save_selling_price": {Role.OWNER, Role.OFFICE},
    # New product, Edit product, Turn off and Turn on, and Change a category.
    "save_product": {Role.OWNER, Role.OFFICE},
    # Typing how many are really there. A permission of its own, so a workshop may keep it to its
    # owners later (STOCK-9).
    "count_stock": {Role.OWNER, Role.OFFICE},
    # Typing how many came in: a purchase's quantities, the stock side's part of it (STOCK-35).
    "save_goods": {Role.OWNER, Role.OFFICE},
    # Every count that differed, with its reason and who counted (STOCK-56).
    "see_count_history": {Role.OWNER, Role.OFFICE},
}
