"""What the box of a part's name asks as it is typed, on Add a part and on a part's card
(docs/rules/names.md)."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.decorators import page
from apps.core.htmx import typed_in_the_box
from apps.suppliers.models import PART_NAME_MAX_LENGTH
from apps.suppliers.names_selectors import part_to_check, parts_offered


@page("parts_in_hand", "suppliers.see_parts_in_hand")
@require_GET
def part_names(request):
    """The part names that fit what was typed (NAME-1)."""
    names = parts_offered(request.workshop, typed_in_the_box(request, PART_NAME_MAX_LENGTH))
    return render(request, "components/name_rows.html", {"names": names})


@page("parts_in_hand", "suppliers.see_parts_in_hand")
@require_GET
def part_spelling(request):
    """The mark of a part that was changed and left: Check spelling when it has a word that nobody
    knows, else nothing (NAME-20)."""
    to_check = part_to_check(request.workshop, typed_in_the_box(request, PART_NAME_MAX_LENGTH))
    return render(request, "components/spelling_mark.html", {"to_check": to_check})
