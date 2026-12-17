"""A list's pages and its address (apps/core/pages.py), the same on every list."""

import pytest

from apps.core.pages import list_query, one_page

ROWS = list(range(1, 11))


def test_a_page_holds_its_rows_and_knows_where_it_is():
    page = one_page(ROWS, 2, 4)

    assert list(page.object_list) == [5, 6, 7, 8]
    assert (page.number, page.paginator.num_pages, page.paginator.count) == (2, 3, 10)


@pytest.mark.parametrize("asked", [None, "", "two", "1.5", "0", -3])
def test_a_page_that_is_not_one_is_the_first(asked):
    assert one_page(ROWS, asked, 4).number == 1


@pytest.mark.parametrize("asked", ["4", 99])
def test_a_page_past_the_end_is_the_last(asked):
    page = one_page(ROWS, asked, 4)

    assert (page.number, list(page.object_list)) == (3, [9, 10])


def test_completed_25_the_address_keeps_the_search_and_the_page():
    assert list_query() == ""
    assert list_query("kl07", 1) == "?search=kl07"
    assert list_query("", 3) == "?page=3"
    assert list_query("arun kumar", 2) == "?search=arun+kumar&page=2"


def test_the_address_keeps_a_lists_other_keys_only_when_it_has_them():
    assert list_query(show="") == ""
    assert list_query("", 2, show="low") == "?show=low&page=2"


def test_an_empty_list_has_one_empty_page():
    page = one_page([], 1, 4)

    assert (page.number, page.paginator.num_pages, list(page.object_list)) == (1, 1, [])
