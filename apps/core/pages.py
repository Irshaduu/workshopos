"""A list's address: the names its page and its search take there, the one way a list reads its
page, and the chips that filter it. Tools with no business rule, so lists on every floor use them.
"""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.core.paginator import Paginator

#: The names a list's page and its search take in its address, the same on every list.
PAGE = "page"
SEARCH = "search"


def list_query(search="", page=1, **keys):
    """A list's address keeps its search and its page, and its other keys, like a chip, when it has
    them (COMPLETED-25, FOLLOW-11); nothing for its first page with no search."""
    asked = {name: value for name, value in keys.items() if value}
    if search:
        asked[SEARCH] = search
    if page > 1:
        asked[PAGE] = page
    return f"?{urlencode(asked)}" if asked else ""


@dataclass(frozen=True)
class Chip:
    """One chip of a row that filters a list (templates/components/chips.html): its key, "" for All,
    its word, how many it shows, its address's keys, whether it is the one lit, whether it asks for
    a decision, the one kind of chip with a colour, like the cars nobody holds (BOARD-16), and
    whether what it shows waits for someone, so its count stands in a soft bubble, like Low stock
    (STOCK-53)."""

    key: str
    name: str
    count: int
    query: str = ""
    lit: bool = False
    alert: bool = False
    waits: bool = False


def page_number(asked):
    """The page a list's address asks for, from 1. Anything that is not a page is the first."""
    try:
        return max(int(asked), 1)
    except TypeError, ValueError:
        return 1


def one_page(rows, page, size):
    """One page of a list, `size` rows to a page. A page that is not a number is the first, and
    one past the end is the last (COMPLETED-22, FOLLOW-9, PAID-6, SHOP-46)."""
    return Paginator(rows, size).get_page(page_number(page))
