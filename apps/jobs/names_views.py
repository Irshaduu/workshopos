"""What the boxes of a job card's concerns and jobs ask as they are typed (docs/rules/names.md). The
page itself is in card_pages.py."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.decorators import page
from apps.core.htmx import typed_in_the_box
from apps.jobs.models import CONCERN_MAX_LENGTH, JOB_MAX_LENGTH
from apps.jobs.names_selectors import concerns_offered, jobs_offered, jobs_to_check


@page("job_card", "jobs.see_names")
@require_GET
def concern_names(request):
    """The concerns that fit what was typed (NAME-1)."""
    typed = typed_in_the_box(request, CONCERN_MAX_LENGTH)
    names = concerns_offered(request.workshop, typed)
    return render(request, "components/name_rows.html", {"names": names})


@page("job_card", "jobs.see_names")
@require_GET
def job_names(request):
    """The jobs that fit what was typed."""
    names = jobs_offered(request.workshop, typed_in_the_box(request, JOB_MAX_LENGTH))
    return render(request, "components/name_rows.html", {"names": names})


@page("job_card", "jobs.see_names")
@require_GET
def job_spelling(request):
    """The mark of a job that was changed and left: Check spelling when it has a word that nobody
    knows, else nothing (NAME-20)."""
    typed = typed_in_the_box(request, JOB_MAX_LENGTH)
    to_check = bool(jobs_to_check(request.workshop, [typed]))
    return render(request, "components/spelling_mark.html", {"to_check": to_check})
