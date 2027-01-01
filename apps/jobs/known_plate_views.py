"""What the job card's page asks about a typed plate (ADR-0005, docs/rules/known-plate.md, KNOWN-4,
KNOWN-19). The page itself is in card_pages.py."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.decorators import page
from apps.jobs.known_plate_selectors import known_car
from apps.vehicles.models import plate_problem, tidy_plate


@page("known_plate", "jobs.see_known_plate")
@require_GET
def known_plate(request):
    """What the workshop knows about a typed plate, as a part of the job card's page (KNOWN-4,
    KNOWN-19). The customer comes only for a role whose form has the customer (KNOWN-8)."""
    known = known_for(request, request.GET.get("plate", ""))
    return render(request, "jobs/job_card.html#known_plate", {"known": known})


def known_for(request, typed):
    """What the workshop knows about a typed plate (KNOWN-1): nothing for what cannot be a plate,
    and the customer only for a role whose form has the customer (KNOWN-8). A form sent with no
    plate box at all has None here."""
    plate = tidy_plate(typed or "")
    if plate_problem(plate):
        return None
    return known_car(
        request.workshop,
        plate,
        with_customer=request.user.has_perm("jobs.save_customer_and_labour"),
    )
