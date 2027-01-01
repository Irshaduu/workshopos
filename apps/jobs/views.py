"""Pages of jobs: thin, from the request to the forms, a service and the answer (ADR-0005). The live
board, the Completed list, and a job card: made, changed and ended. Known plate's page and
Follow-up's are in files of their own, and what these files share is in card_pages.py.

A GET on an address that saves shows a real page: a session can end while someone saves, and
signing in brings them back with a GET (SIGN-38).
"""

import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.accounts.menu import on_the_tab_bar
from apps.core.htmx import asks_for_a_part
from apps.jobs.card_forms import CardForms, taken_off
from apps.jobs.card_pages import (
    THEN_BILL,
    THEN_COMPLETED,
    THEN_NEEDS,
    asked_list,
    back_to_list,
    card_page,
    list_answer,
    to_the_card,
)
from apps.jobs.forms import (
    BoardSearchForm,
    CancelForm,
    CompletedSearchForm,
    HoldForm,
    NoChargeForm,
)
from apps.jobs.known_plate_selectors import cars_before_an_answered_save, what_the_answers_did
from apps.jobs.known_plate_services import CarHasOpenCard, Question
from apps.jobs.selectors import (
    CHIP,
    COMPLETED_LIST,
    NO_MECHANIC,
    board_query,
    completed_list_for,
    job_card,
    live_board_for,
    no_charge_offered,
    saved_job_card,
)
from apps.jobs.services import (
    JobsChanged,
    RowsRefused,
    cancel_job_card,
    change_job_card,
    end_as_no_charge,
    make_job_card,
    mark_completed,
    not_open_words,
    put_on_hold,
    take_off_hold,
    undo_completion,
    undo_no_charge,
)
from apps.vehicles.models import tidy_plate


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
    asked = asked_list(request, CompletedSearchForm)
    if asks_for_a_part(request):
        listing = completed_list_for(request.workshop, request.branch, *asked)
        return list_answer(request, listing, "jobs/completed_list.html", COMPLETED_LIST)
    return _completed_page(request, *asked)


@page("completed_list", "jobs.undo_completion")
@require_http_methods(["GET", "POST"])
def job_card_undo_completion(request, key):
    """Puts a completed car back on the live board, after asking (COMPLETED-15). A GET shows the
    list with the question open for this car, so it works with no script (COMPLETED-29). A
    refusal, for the car's other open card, shows in the question, naming that card
    (COMPLETED-16). Then the list, with its search and page, and a notice (COMPLETED-17)."""
    card = job_card(request.workshop, request.branch, key)
    asked = asked_list(request, CompletedSearchForm)
    if request.method == "GET":
        if not card.is_completed:
            return back_to_list(COMPLETED_LIST, *asked)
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
    return back_to_list(COMPLETED_LIST, *asked)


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
    return card_page(request, forms, new_key=uuid.uuid7())


@page("job_card", "jobs.save_job_card")
@require_http_methods(["GET", "POST"])
def job_card_create(request, key):
    """Makes a job card, once (JOB-42). A save that asks first shows its question (KNOWN-13)."""
    # First, because the form's checks would refuse a repeat as a second open card.
    saved = saved_job_card(request.workshop, request.branch, key)
    if saved is not None:
        return _repeat(request, saved) if request.method == "POST" else to_the_card(saved)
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
        except RowsRefused as refused:
            forms.refuse_rows(refused)
        except ValidationError as refused:
            forms.refuse(refused)
        else:
            # Of a job typed twice, what it did not take (JOB-80).
            _name_what_was_left_out(request, forms, card, saved=True)
            return _made(request, card, what_the_answers_did(request.workshop, before, card))
    return card_page(request, forms, new_key=key, answers=answers, **stopped)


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
        return card_page(request, forms, card=card)
    # The row tapped now, or else the one a question kept (KNOWN-13).
    then = request.POST.get("then") or request.POST.get("kept_then")
    if then in THEN_NEEDS and not request.user.has_perm(THEN_NEEDS[then]):
        raise PermissionDenied
    completing = then == THEN_COMPLETED
    if card.has_ended:
        messages.error(request, not_open_words(card))
        return to_the_card(card)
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
        except RowsRefused as refused:
            forms.refuse_rows(refused)
        except ValidationError as refused:
            forms.refuse(refused)
        else:
            _name_what_was_left_out(request, forms, saved, saved=True)
            did = [
                *what_the_answers_did(request.workshop, before, saved),
                *taken_off(saved.taken_off),
            ]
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
            return redirect("billing:bill", key=card.pk) if then == THEN_BILL else to_the_card(card)
    # The page comes back without such a row, so its words would be gone for good.
    something_lost = _name_what_was_left_out(request, forms, card, saved=False)
    return card_page(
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
        return card_page(request, forms, card=card, asking_to_cancel=True)
    if card.has_ended:
        return to_the_card(card)
    cancel_form = CancelForm(request.POST)
    if not cancel_form.is_valid():
        return card_page(request, forms, card=card, cancel_form=cancel_form)
    ended = cancel_job_card(
        request.workshop, request.branch, key, request.user, cancel_form.cleaned_data["reason"]
    )
    if ended.is_cancelled:
        messages.success(request, _("%(number)s cancelled.") % {"number": card.number})
    else:
        # A settle or a No charge took the card's lock first, so nothing was cancelled
        # (SETTLE-37, NOCHARGE-1).
        messages.warning(request, not_open_words(ended))
    return to_the_card(card)


@page("no_charge", "jobs.end_as_no_charge")
@require_http_methods(["GET", "POST"])
def job_card_no_charge(request, key):
    """Ends a job card as No charge, after asking, with a reason (NOCHARGE-5). A GET shows the
    job card with that question open, so the menu's row and the bill page's button work with no
    script (NOCHARGE-4); a card that may not end so opens as it is. A refused reason comes back
    in the question, and so does the question of a card whose jobs changed since it was asked, on
    what is true now. Then the card, with a notice (NOCHARGE-7, NOCHARGE-13)."""
    card = job_card(request.workshop, request.branch, key)
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
    offered = no_charge_offered(request.workshop, card)
    if request.method == "GET":
        if not offered:
            return to_the_card(card)
        return card_page(request, forms, card=card, asking_no_charge=True)
    no_charge_form = NoChargeForm(request.POST)
    if not no_charge_form.is_valid() and offered:
        return card_page(request, forms, card=card, no_charge_form=no_charge_form)
    # A card that may no longer end so is refused by the service before any reason is read.
    reason = no_charge_form.cleaned_data.get("reason", "")
    try:
        ended, changed = end_as_no_charge(
            request.workshop,
            request.branch,
            key,
            request.user,
            reason,
            seen=request.POST.get("seen", ""),
        )
    except JobsChanged as refused:
        no_charge_form.add_error(None, refused)
        card = job_card(request.workshop, request.branch, key)
        forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
        return card_page(request, forms, card=card, no_charge_form=no_charge_form)
    except ValidationError as refused:
        messages.error(request, refused.messages[0])
    else:
        words = {"number": ended.number}
        if changed:
            messages.success(request, _("%(number)s ended as No charge.") % words)
        else:
            messages.warning(request, _("%(number)s already ended as No charge.") % words)
    return to_the_card(card)


@page("no_charge", "jobs.undo_no_charge")
@require_http_methods(["GET", "POST"])
def job_card_undo_no_charge(request, key):
    """Puts a No charge card back to Completed, after asking (NOCHARGE-11). A GET shows the job
    card with that question open, so it works with no script; any other card opens as it is.
    Then the card, with a notice (NOCHARGE-13)."""
    card = job_card(request.workshop, request.branch, key)
    if request.method == "GET":
        if not card.is_no_charge:
            return to_the_card(card)
        forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
        return card_page(request, forms, card=card, asking_to_undo_no_charge=True)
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
    return to_the_card(card)


def _with(words, did):
    """A save's notice, and after it what its answers did (KNOWN-21) and the priced jobs that it
    took off (JOB-36)."""
    return " ".join([str(words), *did])


def _made(request, card, did):
    """The card stays open, with its notice (JOB-45)."""
    words = _("Job card %(number)s saved for %(plate)s.") % {
        "number": card.number,
        "plate": card.plate,
    }
    messages.success(request, _with(words, did))
    return to_the_card(card)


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
        return to_the_card(saved)
    messages.warning(
        request,
        _("This form already made job card %(number)s, so %(plate)s was not saved. Start it again.")
        % {"number": saved.number, "plate": typed},
    )
    return to_the_card(saved)
