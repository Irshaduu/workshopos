"""What the pages of a job card share (ADR-0005): its one page, new, saved, refused, asking or
ended, with its menu; and a list of job cards, with its search and its page."""

from functools import partial

from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import ngettext

from apps.core.pages import PAGE, list_query, page_number
from apps.jobs.follow_up_selectors import follow_up_of
from apps.jobs.forms import CancelForm, NoChargeForm
from apps.jobs.known_plate_views import known_for
from apps.jobs.names_selectors import jobs_to_check
from apps.jobs.selectors import (
    before_no_charge,
    cancelled_step,
    completed_step,
    held,
    no_charge_offered,
    no_charge_step,
    own_tab_of,
    settled_step,
)

#: What a row of the job card's menu sends with the card's form, so what was typed is saved first:
#: Mark Completed (COMPLETED-12), and Bill while something is not saved (JOB-72).
THEN_COMPLETED = "completed"
THEN_BILL = "bill"
#: The permission that each of them needs, beside the save's own.
THEN_NEEDS = {THEN_COMPLETED: "jobs.mark_completed", THEN_BILL: "billing.see_bill"}


def to_the_card(card):
    """A job card's own page: where a send about the card goes when it is done, with its notice."""
    return redirect("jobs:edit", key=card.pk)


def asked_list(request, search_form):
    """The search and the page a list's address asks for (COMPLETED-25, FOLLOW-11). A search
    longer than its box takes is no search; the selector reads the page."""
    form = search_form(request.GET)
    search = form.cleaned_data["search"] if form.is_valid() else ""
    return search, request.GET.get(PAGE, 1)


def back_to_list(list_page, search, page_asked):
    """A list, on the search and the page it was on (COMPLETED-17, COMPLETED-25, FOLLOW-11).
    The list itself shows its last page when this one is gone."""
    return redirect(reverse(list_page) + list_query(search, page_number(page_asked)))


def list_answer(request, listing, template, list_page):
    """A list under its head and the words a screen reader hears, for the search as it is
    typed. htmx puts them in place, and shows the list's address, tidy, with no new step for
    Back (COMPLETED-25, FOLLOW-11). The head and the question card stay as the page has them."""
    response = render(request, f"{template}#list_answer", {"listing": listing})
    response["HX-Replace-Url"] = reverse(list_page) + listing.query
    return response


def _card_menu(request, card):
    """The rows of a job card's menu, each only for a role that may do it (JOB-65): Mark
    Completed while the card is open; Bill unless it has no bill (SETTLE-4); No charge while it
    has not ended and comes to 0 (NOCHARGE-3); Undo No charge on a No charge card (NOCHARGE-11);
    and Cancel job card while it has not ended. None when no row is left, like Floor on a
    completed card, Office on a No charge card, or a new card."""
    if card is None:
        return None
    user = request.user
    rows = {
        "complete": card.is_open and user.has_perm("jobs.mark_completed"),
        "bill": not card.has_no_bill and user.has_perm("billing.see_bill"),
        "no_charge": user.has_perm("jobs.end_as_no_charge")
        and no_charge_offered(request.workshop, card),
        "undo_no_charge": card.is_no_charge and user.has_perm("jobs.undo_no_charge"),
        "cancel": not card.has_ended and user.has_perm("jobs.cancel_job_card"),
    }
    return rows if any(rows.values()) else None


def card_page(
    request,
    forms,
    *,
    card=None,
    new_key=None,
    open_card=None,
    open_card_box=None,
    question=None,
    answers=(),
    then=None,
    something_lost=False,
    cancel_form=None,
    asking_to_cancel=False,
    no_charge_form=None,
    asking_no_charge=False,
    asking_to_undo_no_charge=False,
    asking_to_close_follow_up=False,
):
    """The one page of a job card, new, saved, refused, asking, cancelled, No charge or
    settled."""
    bound = forms.main.is_bound
    problems = forms.problems() if bound else []
    locked = card is not None and card.has_ended
    if not locked:
        forms.job_lines.mark(partial(jobs_to_check, request.workshop))
    menu = _card_menu(request, card)
    follow_up = (
        follow_up_of(request.workshop, card)
        if card is not None and request.user.has_perm("jobs.see_follow_up")
        else None
    )
    context = {
        "card": card,
        "new_key": new_key,
        "forms": forms,
        "form": forms.main,
        "problems": problems,
        "problems_word": ngettext(
            "Not saved: %(count)d thing to fix.",
            "Not saved: %(count)d things to fix.",
            len(problems),
        )
        % {"count": len(problems)},
        # Not when a notice over it names what was lost with its row (JOB-71).
        "nothing_lost": not something_lost,
        "question": question,
        # The answers given come back only with the next question. A refused save forgets them,
        # so each can be given again, differently (KNOWN-13).
        "kept_answers": answers if question is not None else (),
        # Mark Completed or Bill comes back with its question too, so the answer goes on as asked.
        # A refused box forgets it: it stopped both (COMPLETED-12, JOB-72).
        "kept_then": then if then in THEN_NEEDS and question is not None else "",
        "then_completed": THEN_COMPLETED,
        "then_bill": THEN_BILL,
        # What can be done to the card, each row for a role that may do it (JOB-65).
        "card_menu": menu,
        # Enter in a box presses the form's first submit button, which a Mark Completed or a Bill
        # row, or a question's answer, would be. A plain one comes first, so Enter only saves
        # (KNOWN-13, COMPLETED-12, JOB-72).
        "enter_saves": question is not None
        or bool(menu and not card.has_ended and (menu["complete"] or menu["bill"])),
        "asking_to_cancel": asking_to_cancel,
        "no_charge_form": no_charge_form or NoChargeForm(),
        "asking_no_charge": asking_no_charge,
        "asking_to_undo_no_charge": asking_to_undo_no_charge,
        "asking_to_close_follow_up": asking_to_close_follow_up,
        # What No charge's question says of the jobs, from the card as saved (NOCHARGE-5,
        # NOCHARGE-9).
        "free": (before_no_charge(request.workshop, card) if menu and menu["no_charge"] else None),
        # Why it ended so, who ended it and when (NOCHARGE-7).
        "no_charge": (
            no_charge_step(request.workshop, card)
            if card is not None and card.is_no_charge
            else None
        ),
        # A page that comes back keeps what the plate found (KNOWN-5, KNOWN-7, KNOWN-9).
        "known": known_for(request, forms.main["plate"].value()) if new_key and bound else None,
        "open_card": open_card,
        "open_card_box": open_card_box,
        "cancel_form": cancel_form or CancelForm(),
        "cancelled": (
            cancelled_step(request.workshop, card)
            if card is not None and card.is_cancelled
            else None
        ),
        # Who settled it and when; its bill's number is on the bill page, because a job card
        # never reads its bill (SETTLE-36).
        "settled": settled_step(request.workshop, card)
        if card is not None and card.is_settled
        else None,
        # Who marked it completed and when; it asks nothing (COMPLETED-5).
        "completed": completed_step(request.workshop, card)
        if card is not None and card.is_completed
        else None,
        # A car on hold says why and for how long, as the board does (JOB-67).
        "held": held(request.workshop, card) if card is not None else None,
        # The car's follow-up, at the card's top, for Office and owners (FOLLOW-4, FOLLOW-14),
        # with a link to its visit when that is in this branch.
        "follow_up": follow_up,
        "follow_up_here": follow_up is not None and follow_up.visit.branch_id == request.branch.pk,
        "locked": locked,
        # The labour charge under the jobs and the total at the card's foot, as the boxes stand
        # (JOB-74, JOB-76). Nobody else's page holds any of it (JOB-54).
        "total": forms.total() if forms.prices else None,
        # A completed card's page lights the Completed tab, for a role that has it (JOB-63).
        "own_tab": own_tab_of(card) if card is not None else None,
    }
    return render(request, "jobs/job_card.html", context)
