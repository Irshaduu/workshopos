"""Pages of jobs: thin, from the request to the forms, a service and the answer (ADR-0005).

A GET on an address that saves shows a real page: a session can end while someone saves, and
signing in brings them back with a GET (SIGN-38).
"""

import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.accounts.menu import on_the_tab_bar
from apps.core.htmx import asks_for_a_part
from apps.core.pages import PAGE, page_number
from apps.jobs.forms import (
    BoardSearchForm,
    CancelForm,
    CardForms,
    CompletedSearchForm,
    FollowUpForm,
    FollowUpSearchForm,
    HoldForm,
    NoChargeForm,
)
from apps.jobs.selectors import (
    CHIP,
    COMPLETED_LIST,
    NO_MECHANIC,
    bill_total,
    board_query,
    cancelled_step,
    cars_before_an_answered_save,
    completed_list_for,
    completed_step,
    follow_up_list_for,
    follow_up_of,
    held,
    job_card,
    known_car,
    list_query,
    live_board_for,
    no_charge_step,
    nothing_to_settle,
    on_the_follow_up_list,
    own_tab_of,
    saved_job_card,
    settled_step,
    what_the_answers_did,
)
from apps.jobs.services import (
    CarHasOpenCard,
    Question,
    RowRefused,
    add_inspection,
    cancel_job_card,
    change_job_card,
    close_follow_up,
    end_as_no_charge,
    make_job_card,
    mark_completed,
    not_coming_back,
    not_open_words,
    put_on_hold,
    take_off_hold,
    undo_completion,
    undo_no_charge,
)
from apps.vehicles.models import plate_problem, tidy_plate

#: What a row of the job card's menu sends with the card's form, so what was typed is saved first:
#: Mark Completed (COMPLETED-12), and Bill while something is not saved (JOB-72).
THEN_COMPLETED = "completed"
THEN_BILL = "bill"
#: The permission that each of them needs, beside the save's own.
THEN_NEEDS = {THEN_COMPLETED: "jobs.mark_completed", THEN_BILL: "billing.see_bill"}


@page("live_board", "jobs.see_live_board")
@require_GET
def live_board(request):
    """The live board, the home page of every role (BOARD-1). Its address keeps the chip or the
    search (BOARD-17, BOARD-31). An ask from inside the page, the search as it is typed, gets
    only the board under its head (BOARD-32). htmx's own ask to show a page again after Back
    gets the whole page."""
    if asks_for_a_part(request):
        return _board_answer(request, *_asked(request))
    return _board_page(request, *_asked(request))


@page("live_board", "jobs.hold_job_card")
@require_http_methods(["GET", "POST"])
def job_card_hold(request, key):
    """Puts a car on hold (BOARD-20, BOARD-21). Parts holds it at once. Other needs its note,
    typed on the card over the board, which a GET opens for this car, with no script too. Then
    the board, with the same chip or search and a notice (BOARD-27, BOARD-31)."""
    card = job_card(request.workshop, request.branch, key)
    asked = _asked(request)
    if request.method == "GET":
        if not card.can_be_worked_on:
            return _back_to_the_board(*asked)
        return _board_page(request, *asked, hold_card=card)
    form = HoldForm(request.POST)
    if not form.is_valid():
        return _board_page(request, *asked, hold_card=card, hold_form=form)
    try:
        held, changed = put_on_hold(
            request.workshop,
            request.branch,
            key,
            request.user,
            hold=form.cleaned_data["hold"],
            note=form.cleaned_data["note"],
        )
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"plate": held.plate, "why": held.waits_for}
        if changed:
            messages.success(request, _("%(plate)s put on hold: %(why)s.") % words)
        else:
            messages.warning(request, _("%(plate)s is already on hold: %(why)s.") % words)
    return _back_to_the_board(*asked)


@page("live_board", "jobs.hold_job_card")
@require_http_methods(["GET", "POST"])
def job_card_off_hold(request, key):
    """Takes a car off hold, asking nothing (BOARD-22). Then the board, with the same chip or
    search and a notice (BOARD-27, BOARD-31). A GET goes to the board."""
    card = job_card(request.workshop, request.branch, key)
    if request.method == "POST":
        try:
            card, changed = take_off_hold(request.workshop, request.branch, key, request.user)
        except ValidationError as refused:
            messages.error(request, refused.messages[0])
        else:
            words = {"plate": card.plate}
            if changed:
                messages.success(request, _("%(plate)s taken off hold.") % words)
            else:
                messages.warning(request, _("%(plate)s is already off hold.") % words)
    return _back_to_the_board(*_asked(request))


@page("completed_list", "jobs.mark_completed")
@require_http_methods(["GET", "POST"])
def job_card_mark_completed(request, key):
    """Marks a car completed from the board card's menu, asking nothing (COMPLETED-8). Then the
    board, with the same chip or search and a notice (COMPLETED-10). A GET goes to the board
    (COMPLETED-29)."""
    job_card(request.workshop, request.branch, key)
    if request.method == "POST":
        try:
            card, changed = mark_completed(request.workshop, request.branch, key, request.user)
        except ValidationError as refused:
            messages.error(request, refused.messages[0])
        else:
            words = {"plate": card.plate}
            if changed:
                messages.success(request, _("%(plate)s marked completed.") % words)
            else:
                messages.warning(request, _("%(plate)s is already completed.") % words)
    return _back_to_the_board(*_asked(request))


@page("completed_list", "jobs.see_completed_list")
@require_GET
def completed_list(request):
    """The Completed list (COMPLETED-20): the cars waiting for their bill. Its address keeps the
    search and the page (COMPLETED-25). An ask from inside the page, the search as it is typed,
    gets only the list under its head; htmx's own ask to show a page again after Back gets the
    whole page."""
    asked = _asked_list(request, CompletedSearchForm)
    if asks_for_a_part(request):
        listing = completed_list_for(request.workshop, request.branch, *asked)
        return _list_answer(request, listing, "jobs/completed_list.html", COMPLETED_LIST)
    return _completed_page(request, *asked)


@page("completed_list", "jobs.undo_completion")
@require_http_methods(["GET", "POST"])
def job_card_undo_completion(request, key):
    """Puts a completed car back on the live board, after asking (COMPLETED-15). A GET shows the
    list with the question open for this car, so it works with no script (COMPLETED-29). A
    refusal, for the car's other open card, shows in the question, naming that card
    (COMPLETED-16). Then the list, with its search and page, and a notice (COMPLETED-17)."""
    card = job_card(request.workshop, request.branch, key)
    asked = _asked_list(request, CompletedSearchForm)
    if request.method == "GET":
        if not card.is_completed:
            return _back_to_list(COMPLETED_LIST, *asked)
        return _completed_page(request, *asked, undo_card=card)
    try:
        undone, changed = undo_completion(request.workshop, request.branch, key, request.user)
    except CarHasOpenCard as refused:
        return _completed_page(request, *asked, undo_card=card, open_card=refused.card)
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"plate": undone.plate}
        if changed:
            messages.success(request, _("%(plate)s moved back to the workshop floor.") % words)
        else:
            messages.warning(request, _("%(plate)s is already on the live board.") % words)
    return _back_to_list(COMPLETED_LIST, *asked)


#: The Follow-up list's page (FOLLOW-8).
FOLLOW_UP_LIST = "jobs:follow_up_list"


@page("follow_up", "jobs.see_follow_up")
@require_GET
def follow_up_list(request):
    """The Follow-up list (FOLLOW-8): the cars whose last visit left a job not done, until they
    come back. Its address keeps the search and the page (FOLLOW-11). An ask from inside the
    page, the search as it is typed, gets only the list under its head; htmx's own ask to show a
    page again after Back gets the whole page."""
    asked = _asked_list(request, FollowUpSearchForm)
    if asks_for_a_part(request):
        listing = follow_up_list_for(request.workshop, request.branch, *asked)
        return _list_answer(request, listing, "jobs/follow_up_list.html", FOLLOW_UP_LIST)
    return _follow_up_page(request, *asked)


@page("follow_up", "jobs.close_follow_up")
@require_http_methods(["GET", "POST"])
def follow_up_not_coming_back(request, key):
    """Takes a car off the Follow-up list for good, after asking (FOLLOW-10). A GET shows the
    list with the question open for this car, so it works with no script (FOLLOW-14); a car no
    longer on the list goes back to the list. Then the list, with its search and page, and a
    notice."""
    visit = job_card(request.workshop, request.branch, key)
    asked = _asked_list(request, FollowUpSearchForm)
    if request.method == "GET":
        if not on_the_follow_up_list(request.workshop, request.branch, visit):
            return _back_to_list(FOLLOW_UP_LIST, *asked)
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
    return _back_to_list(FOLLOW_UP_LIST, *asked)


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


def _asked_list(request, search_form):
    """The search and the page a list's address asks for (COMPLETED-25, FOLLOW-11). A search
    longer than its box takes is no search; the selector reads the page."""
    form = search_form(request.GET)
    search = form.cleaned_data["search"] if form.is_valid() else ""
    return search, request.GET.get(PAGE, 1)


def _back_to_list(list_page, search, page_asked):
    """A list, on the search and the page it was on (COMPLETED-17, COMPLETED-25, FOLLOW-11).
    The list itself shows its last page when this one is gone."""
    return redirect(reverse(list_page) + list_query(search, page_number(page_asked)))


def _list_answer(request, listing, template, list_page):
    """A list under its head and the words a screen reader hears, for the search as it is
    typed. htmx puts them in place, and shows the list's address, tidy, with no new step for
    Back (COMPLETED-25, FOLLOW-11). The head and the question card stay as the page has them."""
    response = render(request, f"{template}#list_answer", {"listing": listing})
    response["HX-Replace-Url"] = reverse(list_page) + listing.query
    return response


def _completed_page(request, search, page_asked, *, undo_card=None, open_card=None):
    """The Completed list, with Undo Completion's question open for a car when one is given
    (COMPLETED-15), and, when it was refused, the car's other open card, with a link to it when
    it is in this branch (COMPLETED-16, JOB-4)."""
    listing = completed_list_for(request.workshop, request.branch, search, page_asked)
    context = {
        "listing": listing,
        "search_form": CompletedSearchForm(initial={"search": listing.search}),
        "undo_card": undo_card,
        "open_card": open_card,
        "open_card_here": open_card is not None and open_card.branch_id == request.branch.pk,
        # Undo Completion's address shows this list, so it lights the list's tab (JOB-63).
        "own_tab": COMPLETED_LIST,
    }
    return render(request, "jobs/completed_list.html", context)


def _asked(request):
    """The chip and the search the board's address asks for (BOARD-17, BOARD-31)."""
    return _asked_chip(request), _asked_search(request)


def _asked_chip(request):
    """The chip the address asks for: a mechanic's key, No mechanic, or "" for All. Anything
    else is All, so an address the page makes holds only a key it checked (BOARD-17)."""
    asked = request.GET.get(CHIP, "")
    if asked == NO_MECHANIC:
        return asked
    try:
        return str(uuid.UUID(asked))
    except ValueError:
        return ""


def _asked_search(request):
    """The search the address asks for, its spaces trimmed. One longer than its box takes is
    no search (BOARD-31)."""
    form = BoardSearchForm(request.GET)
    return form.cleaned_data["search"] if form.is_valid() else ""


def _back_to_the_board(chip, search):
    """The board, on the chip or the search it was on (BOARD-17, BOARD-27, BOARD-31)."""
    return redirect(reverse("jobs:live_board") + board_query(chip, search))


def _board_answer(request, chip, search):
    """The board under its head and the words a screen reader hears, for the search as it is
    typed. htmx puts them in place, and shows the board's address, tidy, with no new step for
    Back (BOARD-32). The head, New and the hold card stay as the page has them."""
    board = live_board_for(request.workshop, request.branch, chip, search)
    response = render(request, "jobs/live_board.html#board_answer", {"board": board})
    response["HX-Replace-Url"] = reverse("jobs:live_board") + board.query
    return response


def _board_page(request, chip, search, *, hold_card=None, hold_form=None):
    """The board, with Put On Hold: Other's card open for a car when one is given (BOARD-21).
    Its New shows unless the tab bar already has one (JOB-62). Its search box shows the search
    as the board read it (BOARD-31)."""
    board = live_board_for(request.workshop, request.branch, chip, search)
    context = {
        "board": board,
        "search_form": BoardSearchForm(initial={"search": board.search}),
        "new_on_the_bar": on_the_tab_bar(request, "jobs:new"),
        "hold_card": hold_card,
        "hold_form": hold_form or HoldForm(),
    }
    return render(request, "jobs/live_board.html", context)


@page("job_card", "jobs.save_job_card")
@require_http_methods(["GET", "POST"])
def job_card_new(request):
    """The form for a new card, with the new record's key in its address (JOB-42). A send with
    no key has nothing to save under, so it starts again."""
    if request.method == "POST":
        return redirect("jobs:new")
    forms = CardForms.of(request.user, request.workshop, request.branch)
    return _card_page(request, forms, new_key=uuid.uuid7())


@page("known_plate", "jobs.see_known_plate")
@require_GET
def known_plate(request):
    """What the workshop knows about a typed plate, as a part of the job card's page (KNOWN-4,
    KNOWN-19). The customer comes only for a role whose form has the customer (KNOWN-8)."""
    known = _known_for(request, request.GET.get("plate", ""))
    return render(request, "jobs/job_card.html#known_plate", {"known": known})


@page("job_card", "jobs.save_job_card")
@require_http_methods(["GET", "POST"])
def job_card_create(request, key):
    """Makes a job card, once (JOB-42). A save that asks first shows its question (KNOWN-13)."""
    # First, because the form's checks would refuse a repeat as a second open card.
    saved = saved_job_card(request.workshop, request.branch, key)
    if saved is not None:
        return _repeat(request, saved) if request.method == "POST" else _open(saved)
    if request.method == "GET":
        return redirect("jobs:new")
    forms = CardForms.of(request.user, request.workshop, request.branch, data=request.POST)
    answers = request.POST.getlist("answers")
    stopped = {}
    if forms.is_valid():
        typed = forms.main.cleaned_data
        before = cars_before_an_answered_save(request.workshop, answers, plate=typed["plate"])
        try:
            card = make_job_card(
                request.workshop,
                request.branch,
                key,
                request.user,
                typed=typed,
                concerns=forms.concerns.new_rows(),
                job_lines=forms.job_lines.new_rows(),
                answers=answers,
            )
        except Question as asked:
            stopped = {"question": asked}
        except CarHasOpenCard as refused:
            stopped = {"open_card": refused.card, "open_card_box": refused.box}
            forms.refuse(refused)
        except ValidationError as refused:
            forms.refuse(refused)
        else:
            return _made(request, card, what_the_answers_did(request.workshop, before, card))
    return _card_page(request, forms, new_key=key, answers=answers, **stopped)


@page("job_card", "jobs.save_job_card")
@require_http_methods(["GET", "POST"])
def job_card_edit(request, key):
    """A job card: its page, and saving what this person changed (JOB-43, JOB-45). Mark
    Completed in the card's menu sends this form too, so what was typed is saved first, in the
    same step; then the board, with the notice (COMPLETED-12). So does Bill while something is not
    saved; then the bill (JOB-72)."""
    card = job_card(request.workshop, request.branch, key)
    data = request.POST if request.method == "POST" and not card.has_ended else None
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card, data=data)
    if request.method == "GET":
        return _card_page(request, forms, card=card)
    # The row tapped now, or else the one a question kept (KNOWN-13).
    then = request.POST.get("then") or request.POST.get("kept_then")
    if then in THEN_NEEDS and not request.user.has_perm(THEN_NEEDS[then]):
        raise PermissionDenied
    completing = then == THEN_COMPLETED
    if card.has_ended:
        messages.error(request, not_open_words(card))
        return _open(card)
    answers = request.POST.getlist("answers")
    stopped = {}
    if forms.is_valid():
        typed = {
            "changes": forms.main.changes(),
            "saved_concerns": forms.concerns.saved_changes(),
            "new_concerns": forms.concerns.new_rows(),
            "saved_lines": forms.job_lines.saved_changes(),
            "new_lines": forms.job_lines.new_rows(),
            "lines_shown": forms.job_lines.shown(),
            "answers": answers,
        }
        before = cars_before_an_answered_save(
            request.workshop,
            answers,
            card=card,
            vin_emptied=typed["changes"].get("vin") == "",
        )
        try:
            if completing:
                saved, completed_now = mark_completed(
                    request.workshop, request.branch, key, request.user, typed=typed
                )
            else:
                saved = change_job_card(
                    request.workshop, request.branch, key, request.user, **typed
                )
        except Question as asked:
            stopped = {"question": asked}
        except CarHasOpenCard as refused:
            stopped = {"open_card": refused.card, "open_card_box": refused.box}
            forms.refuse(refused)
        except RowRefused as refused:
            forms.refuse_row(refused)
        except ValidationError as refused:
            forms.refuse(refused)
        else:
            _name_what_was_left_out(request, forms, saved, saved=True)
            did = what_the_answers_did(request.workshop, before, saved)
            if completing:
                if completed_now:
                    words = _("%(plate)s marked completed.") % {"plate": saved.plate}
                    messages.success(request, _with(words, did))
                else:
                    words = _("%(plate)s updated. It was already completed.") % {
                        "plate": saved.plate
                    }
                    messages.warning(request, _with(words, did))
                return redirect("jobs:live_board")
            words = _("%(plate)s updated.") % {"plate": saved.plate}
            # The card as read just before this save's lock says whether the save ended its
            # hold. A hold changed by someone else in that moment can make the notice miss it.
            if card.is_on_hold and not saved.is_on_hold:
                words = _("%(plate)s updated. It is off hold now.") % {"plate": saved.plate}
            messages.success(request, _with(words, did))
            return redirect("billing:bill", key=card.pk) if then == THEN_BILL else _open(card)
    # The page comes back without such a row, so its words would be gone for good.
    something_lost = _name_what_was_left_out(request, forms, card, saved=False)
    return _card_page(
        request,
        forms,
        card=card,
        answers=answers,
        then=then,
        something_lost=something_lost,
        **stopped,
    )


def _name_what_was_left_out(request, forms, card, *, saved):
    """A notice for each change this send made that is not on the card (JOB-37, JOB-71). It answers
    whether there was one."""
    left_out = forms.left_out(card, saved=saved)
    for words in left_out:
        messages.warning(request, words)
    return bool(left_out)


@page("job_card", "jobs.cancel_job_card")
@require_http_methods(["GET", "POST"])
def job_card_cancel(request, key):
    """Cancels a job card, after asking, with a reason (JOB-50). A GET shows the job card with
    that question open, so the menu's row works with no script."""
    card = job_card(request.workshop, request.branch, key)
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
    if request.method == "GET":
        return _card_page(request, forms, card=card, asking_to_cancel=True)
    if card.has_ended:
        return _open(card)
    cancel_form = CancelForm(request.POST)
    if not cancel_form.is_valid():
        return _card_page(request, forms, card=card, cancel_form=cancel_form)
    ended = cancel_job_card(
        request.workshop, request.branch, key, request.user, cancel_form.cleaned_data["reason"]
    )
    if ended.is_cancelled:
        messages.success(request, _("%(number)s cancelled.") % {"number": card.number})
    else:
        # A settle or a No charge took the card's lock first, so nothing was cancelled
        # (SETTLE-37, NOCHARGE-1).
        messages.warning(request, not_open_words(ended))
    return _open(card)


@page("no_charge", "jobs.end_as_no_charge")
@require_http_methods(["GET", "POST"])
def job_card_no_charge(request, key):
    """Ends a job card as No charge, after asking, with a reason (NOCHARGE-5). A GET shows the
    job card with that question open, so the menu's row and the bill page's button work with no
    script (NOCHARGE-4); a card that may not end so opens as it is. A refused reason comes back
    in the question. Then the card, with a notice (NOCHARGE-7, NOCHARGE-13)."""
    card = job_card(request.workshop, request.branch, key)
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
    offered = _no_charge_offered(request.workshop, card)
    if request.method == "GET":
        if not offered:
            return _open(card)
        return _card_page(request, forms, card=card, asking_no_charge=True)
    no_charge_form = NoChargeForm(request.POST)
    if not no_charge_form.is_valid() and offered:
        return _card_page(request, forms, card=card, no_charge_form=no_charge_form)
    # A card that may no longer end so is refused by the service before any reason is read.
    reason = no_charge_form.cleaned_data.get("reason", "")
    try:
        ended, changed = end_as_no_charge(
            request.workshop, request.branch, key, request.user, reason
        )
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"number": ended.number}
        if changed:
            messages.success(request, _("%(number)s ended as No charge.") % words)
        else:
            messages.warning(request, _("%(number)s already ended as No charge.") % words)
    return _open(card)


@page("no_charge", "jobs.undo_no_charge")
@require_http_methods(["GET", "POST"])
def job_card_undo_no_charge(request, key):
    """Puts a No charge card back to Completed, after asking (NOCHARGE-11). A GET shows the job
    card with that question open, so it works with no script; any other card opens as it is.
    Then the card, with a notice (NOCHARGE-13)."""
    card = job_card(request.workshop, request.branch, key)
    if request.method == "GET":
        if not card.is_no_charge:
            return _open(card)
        forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
        return _card_page(request, forms, card=card, asking_to_undo_no_charge=True)
    try:
        undone, changed = undo_no_charge(request.workshop, request.branch, key, request.user)
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"number": undone.number}
        if changed:
            messages.success(
                request,
                _("%(number)s is back on the Completed list, waiting for its bill.") % words,
            )
        else:
            messages.warning(request, _("%(number)s is already on the Completed list.") % words)
    return _open(card)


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
    job card. Then the card, with a notice that its charge is typed as the owners say."""
    return _note_button(
        request,
        key,
        add_inspection,
        done=_(
            "The inspection of %(number)s is on this card. Type its charge in the labour charge, "
            "as the owners say."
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
        return _card_page(request, forms, card=card, asking_to_close_follow_up=asks)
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
    return _open(card)


def _open(card):
    return redirect("jobs:edit", key=card.pk)


def _no_charge_offered(workshop, card):
    """Whether this card may end as No charge now: it has not ended, and it comes to 0, worked
    out as its bill's total is, so No charge never shows beside Settle (NOCHARGE-3). The
    service asks the same again under the card's lock."""
    return not card.has_ended and nothing_to_settle(bill_total(workshop, card))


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
        and _no_charge_offered(request.workshop, card),
        "undo_no_charge": card.is_no_charge and user.has_perm("jobs.undo_no_charge"),
        "cancel": not card.has_ended and user.has_perm("jobs.cancel_job_card"),
    }
    return rows if any(rows.values()) else None


def _with(words, did):
    """A save's notice, with what its answers did after it (KNOWN-21)."""
    return " ".join([str(words), *did])


def _made(request, card, did):
    """The card stays open, with its notice (JOB-45)."""
    words = _("Job card %(number)s saved for %(plate)s.") % {
        "number": card.number,
        "plate": card.plate,
    }
    messages.success(request, _with(words, did))
    return _open(card)


def _repeat(request, saved):
    """A send whose key is already saved (JOB-42), like a double tap, or an old form brought back
    by Back with something else typed in it. So the notice never says that it was saved: the card
    opens as it is now, and another plate is named as not saved."""
    typed = tidy_plate(request.POST.get("plate", ""))
    if not typed or typed == saved.plate:
        messages.info(
            request,
            _("This form already made job card %(number)s. Here it is as it is now.")
            % {"number": saved.number},
        )
        return _open(saved)
    messages.warning(
        request,
        _("This form already made job card %(number)s, so %(plate)s was not saved. Start it again.")
        % {"number": saved.number, "plate": typed},
    )
    return _open(saved)


def _known_for(request, typed):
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


def _card_page(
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
        # No charge's question names the jobs not done that stay, from the card as saved
        # (NOCHARGE-5, NOCHARGE-9): the saved rows' ticks, with no query of their own.
        "jobs_not_done": (
            sum(1 for row in forms.job_lines.saved if not row.initial["done"])
            if menu and menu["no_charge"]
            else 0
        ),
        # Why it ended so, who ended it and when (NOCHARGE-7).
        "no_charge": (
            no_charge_step(request.workshop, card)
            if card is not None and card.is_no_charge
            else None
        ),
        # A page that comes back keeps what the plate found (KNOWN-5, KNOWN-7, KNOWN-9).
        "known": _known_for(request, forms.main["plate"].value()) if new_key and bound else None,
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
        "locked": card is not None and card.has_ended,
        # A completed card's page lights the Completed tab, for a role that has it (JOB-63).
        "own_tab": own_tab_of(card) if card is not None else None,
    }
    return render(request, "jobs/job_card.html", context)
