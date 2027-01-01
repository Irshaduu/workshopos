"""Pages of Follow-up (ADR-0005, docs/rules/follow-up.md): its list, with Not coming back, and the
two buttons of the note on a job card, which answer with that card's page.

A GET on an address that saves shows a real page (SIGN-38).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.core.htmx import asks_for_a_part
from apps.jobs.card_forms import CardForms
from apps.jobs.card_pages import asked_list, back_to_list, card_page, list_answer, to_the_card
from apps.jobs.follow_up_forms import FollowUpForm, FollowUpSearchForm
from apps.jobs.follow_up_selectors import follow_up_list_for, on_the_follow_up_list
from apps.jobs.follow_up_services import add_inspection, close_follow_up, not_coming_back
from apps.jobs.selectors import job_card

#: The Follow-up list's page (FOLLOW-8).
FOLLOW_UP_LIST = "jobs:follow_up_list"


@page("follow_up", "jobs.see_follow_up")
@require_GET
def follow_up_list(request):
    """The Follow-up list (FOLLOW-8): the cars whose last visit left a job not done, until they
    come back. Its address keeps the search and the page (FOLLOW-11). An ask from inside the
    page, the search as it is typed, gets only the list under its head; htmx's own ask to show a
    page again after Back gets the whole page."""
    asked = asked_list(request, FollowUpSearchForm)
    if asks_for_a_part(request):
        listing = follow_up_list_for(request.workshop, request.branch, *asked)
        return list_answer(request, listing, "jobs/follow_up_list.html", FOLLOW_UP_LIST)
    return _follow_up_page(request, *asked)


@page("follow_up", "jobs.close_follow_up")
@require_http_methods(["GET", "POST"])
def follow_up_not_coming_back(request, key):
    """Takes a car off the Follow-up list for good, after asking (FOLLOW-10). A GET shows the
    list with the question open for this car, so it works with no script (FOLLOW-14); a car no
    longer on the list goes back to the list. Then the list, with its search and page, and a
    notice."""
    visit = job_card(request.workshop, request.branch, key)
    asked = asked_list(request, FollowUpSearchForm)
    if request.method == "GET":
        if not on_the_follow_up_list(request.workshop, request.branch, visit):
            return back_to_list(FOLLOW_UP_LIST, *asked)
        return _follow_up_page(request, *asked, asking=visit)
    try:
        closed, changed = not_coming_back(request.workshop, request.branch, key, request.user)
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"plate": closed.plate}
        if changed:
            messages.success(request, _("%(plate)s is off the Follow-up list.") % words)
        else:
            messages.warning(request, _("%(plate)s is already off the Follow-up list.") % words)
    return back_to_list(FOLLOW_UP_LIST, *asked)


def _follow_up_page(request, search, page_asked, *, asking=None):
    """The Follow-up list, with Not coming back's question open for a car when one is given
    (FOLLOW-10)."""
    listing = follow_up_list_for(request.workshop, request.branch, search, page_asked)
    context = {
        "listing": listing,
        "search_form": FollowUpSearchForm(initial={"search": listing.search}),
        "asking": asking,
    }
    return render(request, "jobs/follow_up_list.html", context)


@page("follow_up", "jobs.close_follow_up")
@require_http_methods(["GET", "POST"])
def job_card_close_follow_up(request, key):
    """Do not show again, on a job card's follow-up note, after asking: hides its car's follow-up
    for good (FOLLOW-7). A GET shows the job card with that question open, so it works with no
    script. Then the card, with a notice."""
    return _note_button(
        request,
        key,
        close_follow_up,
        done=_("The follow-up of %(number)s is closed. It will not show again."),
        already=_("The follow-up of %(number)s is closed already."),
        asks=True,
    )


@page("follow_up", "jobs.close_follow_up")
@require_http_methods(["GET", "POST"])
def job_card_add_inspection(request, key):
    """Add the inspection to this card, on a job card's follow-up note (FOLLOW-6). A GET shows the
    job card. Then the card, with a notice that its amount is typed as the owners say."""
    return _note_button(
        request,
        key,
        add_inspection,
        done=_(
            "The inspection of %(number)s is on this card. Type its amount, as the owners say: 0 "
            "when it is not charged."
        ),
        already=_("The inspection of %(number)s is on this card already."),
    )


def _note_button(request, key, act, *, done, already, asks=False):
    """A button of a job card's follow-up note (FOLLOW-6, FOLLOW-7). A GET shows the job card, with
    Do not show again's question open when it is the one that `asks`, so a session that ended in
    between comes back to a real page (SIGN-38). A send names the visit whose follow-up it closes,
    and the service refuses one that changed in between, so a send with no visit is refused there
    too (FOLLOW-3)."""
    card = job_card(request.workshop, request.branch, key)
    if request.method == "GET":
        forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
        return card_page(request, forms, card=card, asking_to_close_follow_up=asks)
    form = FollowUpForm(request.POST)
    visit = form.cleaned_data["visit"] if form.is_valid() else None
    try:
        closed, changed = act(request.workshop, request.branch, key, request.user, visit=visit)
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"number": closed.number}
        if changed:
            messages.success(request, done % words)
        else:
            messages.warning(request, already % words)
    return to_the_card(card)
