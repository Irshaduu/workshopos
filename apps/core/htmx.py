"""An ask from inside a page, sent by htmx (ADR-0016): whether a request is one, and how to answer
one with another page. A tool with no business rule, for views on every floor."""

from django.http import HttpResponse
from django.shortcuts import redirect


def asks_for_a_part(request):
    """Whether htmx asks for only a part of this page, like a list as its search is typed or a
    card to open over the page. Its own ask to show a page again after Back gets the whole
    page."""
    return (
        request.headers.get("HX-Request") == "true"
        and "HX-History-Restore-Request" not in request.headers
    )


def typed_in_the_box(request, longest):
    """What the box that asked holds. htmx sends that one box alone, under its own name, which for a
    box of a row has the row in it. No more is read than its column takes."""
    return next(iter(request.GET.values()), "")[:longest]


def whole_page_to(request, address):
    """Sends the whole page to this address, whoever asks: an ask from inside a page never gets
    the next page as a part of this one. htmx's docs ask for a 2xx answer with HX-Redirect, and a
    204 holds no part of a page."""
    if request.headers.get("HX-Request") != "true":
        return redirect(address)
    response = HttpResponse(status=204)
    response["HX-Redirect"] = address
    return response
