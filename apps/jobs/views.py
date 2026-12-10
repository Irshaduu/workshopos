"""Pages of jobs: thin, from the request to the forms, a service and the answer (ADR-0005).

A GET on an address that saves shows a real page: a session can end while someone saves, and
signing in brings them back with a GET (SIGN-38).
"""

import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.accounts.menu import on_the_tab_bar
from apps.jobs.forms import BoardSearchForm, CancelForm, CardForms, HoldForm
from apps.jobs.selectors import (
    CHIP,
    NO_MECHANIC,
    board_query,
    cancelled_step,
    job_card,
    known_car,
    live_board_for,
    saved_job_card,
    settled_step,
)
from apps.jobs.services import (
    CarHasOpenCard,
    Question,
    RowRefused,
    cancel_job_card,
    change_job_card,
    make_job_card,
    not_open_words,
    put_on_hold,
    take_off_hold,
)
from apps.vehicles.models import plate_problem, tidy_plate


@page("live_board", "jobs.see_live_board")
@require_GET
def live_board(request):
    """The live board, the home page of every role (BOARD-1). Its address keeps the chip or the
    search (BOARD-17, BOARD-31). An ask from inside the page, the search as it is typed, gets
    only the board under its head (BOARD-32). htmx's own ask to show a page again after Back
    gets the whole page."""
    asks_for_the_part = "HX-History-Restore-Request" not in request.headers
    if request.headers.get("HX-Request") == "true" and asks_for_the_part:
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
        try:
            card = make_job_card(
                request.workshop,
                request.branch,
                key,
                request.user,
                typed=forms.main.cleaned_data,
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
            return _made(request, card)
    return _card_page(request, forms, new_key=key, answers=answers, **stopped)


@page("job_card", "jobs.save_job_card")
@require_http_methods(["GET", "POST"])
def job_card_edit(request, key):
    """A job card: its page, and saving what this person changed (JOB-43, JOB-45)."""
    card = job_card(request.workshop, request.branch, key)
    data = request.POST if request.method == "POST" and card.is_open else None
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card, data=data)
    if request.method == "GET":
        return _card_page(request, forms, card=card)
    if not card.is_open:
        messages.error(request, not_open_words(card))
        return _open(card)
    answers = request.POST.getlist("answers")
    stopped = {}
    if forms.is_valid():
        try:
            saved = change_job_card(
                request.workshop,
                request.branch,
                key,
                request.user,
                changes=forms.main.changes(),
                saved_concerns=forms.concerns.saved_changes(),
                new_concerns=forms.concerns.new_rows(),
                saved_lines=forms.job_lines.saved_changes(),
                new_lines=forms.job_lines.new_rows(),
                answers=answers,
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
            words = _("%(plate)s updated.") % {"plate": saved.plate}
            # The card as read just before this save's lock says whether the save ended its
            # hold. A hold changed by someone else in that moment can make the notice miss it.
            if card.is_on_hold and not saved.is_on_hold:
                words = _("%(plate)s updated. It is off hold now.") % {"plate": saved.plate}
            messages.success(request, words)
            return _open(card)
    return _card_page(request, forms, card=card, answers=answers, **stopped)


@page("job_card", "jobs.cancel_job_card")
@require_http_methods(["GET", "POST"])
def job_card_cancel(request, key):
    """Cancels a job card, after asking, with a reason (JOB-50)."""
    card = job_card(request.workshop, request.branch, key)
    forms = CardForms.of(request.user, request.workshop, request.branch, card=card)
    if request.method == "GET":
        return _card_page(request, forms, card=card)
    if not card.is_open:
        return _open(card)
    cancel_form = CancelForm(request.POST)
    if not cancel_form.is_valid():
        return _card_page(request, forms, card=card, cancel_form=cancel_form)
    ended = cancel_job_card(
        request.workshop, request.branch, key, request.user, cancel_form.cleaned_data["reason"]
    )
    if ended.is_settled:
        # A settle took the card's lock first, so nothing was cancelled (SETTLE-37).
        messages.warning(request, not_open_words(ended))
    else:
        messages.success(request, _("%(number)s cancelled.") % {"number": card.number})
    return _open(card)


def _open(card):
    return redirect("jobs:edit", key=card.pk)


def _made(request, card):
    """The card stays open, with its notice (JOB-45)."""
    messages.success(
        request,
        _("Job card %(number)s saved for %(plate)s.")
        % {"number": card.number, "plate": card.plate},
    )
    return _open(card)


def _repeat(request, saved):
    """A send whose key is already saved (JOB-42). The same plate is a double tap, and gets the
    same notice. Another plate came from an old form, like a page brought back by Back: it was
    not saved, and the notice must say so."""
    typed = tidy_plate(request.POST.get("plate", ""))
    if not typed or typed == saved.plate:
        return _made(request, saved)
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
    cancel_form=None,
):
    """The one page of a job card, new, saved, refused, asking, cancelled or settled."""
    bound = forms.main.is_bound
    problems = forms.problems() if bound else []
    context = {
        "card": card,
        "new_key": new_key,
        "forms": forms,
        "form": forms.main,
        "problems": problems,
        "problems_word": ngettext(
            "Not saved: %(count)d thing to fix. Nothing you typed was lost.",
            "Not saved: %(count)d things to fix. Nothing you typed was lost.",
            len(problems),
        )
        % {"count": len(problems)},
        "question": question,
        # The answers given come back only with the next question. A refused save forgets them,
        # so each can be given again, differently (KNOWN-13).
        "kept_answers": answers if question is not None else (),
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
        "locked": card is not None and not card.is_open,
    }
    return render(request, "jobs/job_card.html", context)
