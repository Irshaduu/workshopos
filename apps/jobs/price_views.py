"""What the job card's page asks as its prices are typed (ADR-0005, docs/rules/job-card.md,
JOB-76). The page itself is in card_pages.py."""

from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import page
from apps.jobs.card_forms import total_as_typed


@page("job_amounts", "jobs.save_prices")
@require_POST
def card_total(request):
    """The labour charge and the card's total for what the page holds now, each put in its own place
    (JOB-74, JOB-76). It only adds up what was sent, and saves nothing: a card with many jobs is too
    long for a web address. `asked` comes back with them, so the page can tell whether they are for
    what its boxes hold by then."""
    context = {"total": total_as_typed(request.POST), "asked": request.POST.get("asked", "")}
    return render(request, "jobs/_card_total_read.html", context)
