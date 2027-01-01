"""What the Category box of a product's card asks as it is typed, on every card that has it
(docs/rules/names.md)."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.decorators import page
from apps.core.htmx import typed_in_the_box
from apps.inventory.models import NAME_MAX_LENGTH
from apps.inventory.names_selectors import categories_offered


@page("stock_list", "inventory.see_stock")
@require_GET
def category_names(request):
    """The categories that fit what was typed, or all of them with nothing typed, and the ready
    names for a new one (NAME-25 to NAME-27)."""
    offered = categories_offered(request.workshop, typed_in_the_box(request, NAME_MAX_LENGTH))
    return render(request, "inventory/_category_names.html", {"offered": offered})
