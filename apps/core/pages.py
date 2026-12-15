"""A list's pages: the name a page takes in a list's address, and the one way a list reads it. A
tool with no business rule, so lists on every floor use it."""

from django.core.paginator import Paginator

#: The name a list's page takes in its address, the same on every list.
PAGE = "page"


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
