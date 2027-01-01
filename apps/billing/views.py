"""Pages of billing: thin, from the request to the form, a service and the answer (ADR-0005).

A GET on an address that saves shows a real page: a session can end while someone settles,
and signing in brings them back with a GET (SIGN-38).
"""

import datetime
import uuid
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.audit.selectors import kept_change, limits
from apps.audit.services import PastTheWindow
from apps.billing import services
from apps.billing.forms import (
    CancelBillForm,
    ChangePaymentsForm,
    PaidBillsSearchForm,
    SettleForm,
    WorkshopProfileForm,
)
from apps.billing.models import NO_MONEY, net_of
from apps.billing.pdf import LOGO_ADDRESS, logo_files
from apps.billing.selectors import (
    BACK,
    DISCOUNT_AUDIT_PERIODS,
    OFFICE_PAID_BILLS_DAYS,
    PAID_BILLS_PERIODS,
    bill_by_key,
    bill_of,
    bill_sheet,
    cancel_refusal,
    cancelled_bills_of,
    cancelled_since,
    change_refusal,
    discount_audit_for,
    file_name,
    holds,
    is_kept_as,
    paid_bills_for,
    saved_bill,
)
from apps.billing.services import (
    NOTHING_TO_BILL,
    BillCancelled,
    BillChanged,
    NotOpen,
    PreviewChanged,
    check_change,
    check_settle,
    refuse_a_changed_preview,
    settle_bill,
)
from apps.core.forms import PeriodForm, point_at_the_problem
from apps.core.htmx import asks_for_a_part
from apps.core.money import PaymentMethod
from apps.core.pages import PAGE, page_number
from apps.core.pdf import pdf_answer
from apps.core.periods import Period
from apps.jobs.selectors import (
    SEARCH,
    job_card,
    nothing_to_settle,
    off_the_bill,
    own_tab_of,
    unfilled,
    what_stops_a_settle,
)
from apps.jobs.services import not_open_words
from apps.vehicles.selectors import whatsapp_chat_url
from apps.workshops.models import LOGO_CONTENT_TYPES
from apps.workshops.selectors import letterhead_at, logo_of
from apps.workshops.services import KeyUsed, save_letterhead


@dataclass(frozen=True)
class ListOfBills:
    """A list a settled bill's page can go back to (PAID-11, PAID-20): its page, the permission
    that opens it, what the back control says, its periods with the one it opens on, and
    whether it has a search."""

    page_name: str
    permission: str
    words: str
    periods: tuple
    first_period: str
    searched: bool


#: The lists a settled bill's page can go back to, by the word its address names each by.
LISTS_OF_BILLS = {
    "paid_bills": ListOfBills(
        "billing:paid_bills",
        "billing.see_paid_bills",
        gettext_lazy("Paid bills"),
        PAID_BILLS_PERIODS,
        Period.TODAY,
        searched=True,
    ),
    "discount_audit": ListOfBills(
        "billing:discount_audit",
        "billing.see_discount_audit",
        gettext_lazy("Discount audit"),
        DISCOUNT_AUDIT_PERIODS,
        Period.THIS_YEAR,
        searched=False,
    ),
}


@dataclass(frozen=True)
class Back:
    """Where a settled bill's back control goes, and what it says (PAID-11); `query` is the
    bill page's own keys, so Change payments comes back to a page that still goes back there."""

    address: str
    words: str
    query: str


@page("pending_and_paid_bills", "billing.see_paid_bills")
@require_GET
def paid_bills(request):
    """Paid bills (PAID-3 to PAID-12). Its address keeps the period, the search and the page
    (PERIOD-13). An ask from inside the page, the search as it is typed, gets only the list under
    its head, the words a screen reader hears and the period's rows again, whose links keep the
    new search (PERIOD-14); htmx's own ask to show a page again after Back gets the whole page."""
    form = PaidBillsSearchForm(request.GET)
    listing = paid_bills_for(
        request.workshop,
        request.branch,
        request.user,
        chosen=_chosen(request, LISTS_OF_BILLS["paid_bills"]),
        search=form.cleaned_data["search"] if form.is_valid() else "",
        page=request.GET.get(PAGE, 1),
    )
    context = {
        "listing": listing,
        "search_form": PaidBillsSearchForm(initial={"search": listing.search}),
        "office_days": OFFICE_PAID_BILLS_DAYS,
        **_period_parts(listing),
    }
    if asks_for_a_part(request):
        response = render(request, "billing/paid_bills.html#list_answer", context)
        response["HX-Replace-Url"] = reverse("billing:paid_bills") + listing.query
        return response
    return render(request, "billing/paid_bills.html", context)


@page("discount_audit", "billing.see_discount_audit")
@require_GET
def discount_audit(request):
    """The discount audit (PAID-13 to PAID-21): the bills settled with a large discount, for
    owners only (PAID-16), This year first (PAID-17). Its address keeps the period and the page
    (PERIOD-13); it has no search."""
    listing = discount_audit_for(
        request.workshop,
        request.branch,
        chosen=_chosen(request, LISTS_OF_BILLS["discount_audit"]),
        page=request.GET.get(PAGE, 1),
    )
    return render(
        request, "billing/discount_audit.html", {"listing": listing, **_period_parts(listing)}
    )


def _chosen(request, bills):
    """The period a list's address asks for, from the list's own periods (PERIOD-9). The
    selector keeps Office to its 7 days whatever is asked (PAID-4)."""
    form = PeriodForm(request.GET, offered=bills.periods, first_period=bills.first_period)
    return form.chosen()


def _period_parts(listing):
    """What the period menu of a list needs (components/period.html): its rows, each keeping the
    list's search (PERIOD-14), the list's address and the search for Custom range's form.
    Nothing for Office, which has no period (PAID-4)."""
    if listing.chosen is None:
        return {}
    address = reverse(listing.page_name)
    keep = {SEARCH: listing.search}
    return {
        "period_menu": listing.chosen.menu(address, keep),
        "period_address": address,
        "period_keep": keep,
    }


def _back_of(request, listed):
    """Where a bill page's back control goes when its address names a list (PAID-11): that list
    as it was left, if this person may open it, with only the list's own keys, each read through
    the list's own forms, so the control can never lead to another page or site. `listed` says
    the page has a row on a list: a settled bill, or a card whose cancelled bill keeps its row on
    Paid bills (PAID-25). None for a page with none, an address that names no list, or a list
    this person may not open."""
    name = request.GET.get(BACK)
    bills = LISTS_OF_BILLS.get(name)
    if not listed or bills is None or not request.user.has_perm(bills.permission):
        return None
    keys = dict(_chosen(request, bills).keys)
    if bills.searched:
        form = PaidBillsSearchForm(request.GET)
        if form.is_valid() and form.cleaned_data["search"]:
            keys[SEARCH] = form.cleaned_data["search"]
    if (number := page_number(request.GET.get(PAGE))) > 1:
        keys[PAGE] = number
    query = urlencode(keys)
    return Back(
        address=reverse(bills.page_name) + (f"?{query}" if query else ""),
        words=str(bills.words),
        query=f"?{urlencode({BACK: name} | keys)}",
    )


@page("settle_bill", "billing.see_bill")
@require_GET
def bill(request, key):
    """A job card's bill: a preview while the card is open, the bill itself once settled
    (SETTLE-2, SETTLE-6)."""
    card = job_card(request.workshop, request.branch, key)
    return _bill_or_card(request, card, new_key=uuid.uuid7())


@page("printed_bill", "billing.see_bill")
@require_GET
def bill_pdf(request, key):
    """The bill as one A4 PDF, the same on every device, named after the car (PRINT-1 to
    PRINT-5). It opens in the browser, so a phone shows it with its own Share and a laptop
    prints it at its true size (PRINT-7). A cancelled or No charge card has no bill (SETTLE-4,
    NOCHARGE-8)."""
    card = job_card(request.workshop, request.branch, key)
    if card.has_no_bill:
        raise Http404
    sheet = bill_sheet(request.workshop, request.branch, card)
    context = {"card": card, "sheet": sheet, "file_name": file_name(sheet, card), "logo_src": ""}
    files = {}
    if sheet.letterhead is not None and sheet.letterhead.has_logo:
        files = logo_files(logo_of(request.workshop, request.branch, sheet.letterhead.pk))
        context["logo_src"] = LOGO_ADDRESS
    return pdf_answer(request, "billing/bill_pdf.html", context, files)


@page("workshop_profile", "billing.see_workshop_profile")
@require_GET
def workshop_profile(request):
    """The Workshop profile: the branch's letterhead as it prints, and its boxes, with the next
    version's key in the form's address (PROFILE-15, PROFILE-16). It has no back control: the
    menu opens it, as the Staff list."""
    letterhead = letterhead_at(request.workshop, request.branch)
    form = WorkshopProfileForm(letterhead=letterhead)
    return _profile_page(request, uuid.uuid7(), form, letterhead)


@page("workshop_profile", "billing.save_workshop_profile")
@require_http_methods(["GET", "POST"])
def workshop_profile_save(request, key):
    """Keeps a new version of the branch's letterhead, once, with what this person changed
    (PROFILE-13 to PROFILE-15). A GET goes to the page, so a session that ended during a save
    is no dead end (SIGN-38)."""
    if request.method == "GET":
        return redirect("billing:workshop_profile")
    letterhead = letterhead_at(request.workshop, request.branch)
    form = WorkshopProfileForm(request.POST, request.FILES, letterhead=letterhead)
    if form.is_valid():
        try:
            saved = save_letterhead(
                request.workshop,
                request.branch,
                key,
                changes=form.changes(),
                logo=form.cleaned_data["logo"],
                remove_logo=form.cleaned_data["remove_logo"],
            )
        except KeyUsed:
            # An old page, like one brought back by Back: the page as it is now, with a new key
            # (PROFILE-15).
            messages.warning(
                request,
                _(
                    "This page was saved already, so what you typed in it after that was not "
                    "saved. Here it is as it is now."
                ),
            )
            return redirect("billing:workshop_profile")
        except ValidationError as refused:
            # Another owner's save, made after this page opened, left a pair that cannot
            # print with this one, like a contact's name with no phone (PROFILE-7).
            form.add_error(None, refused)
        else:
            if saved is None:
                messages.info(request, _("Nothing changed, so nothing was saved."))
                return redirect("billing:workshop_profile")
            return _profile_saved(request)
    form.ask_for_the_logo_again()
    return _profile_page(request, key, form, letterhead)


@page("workshop_profile", "billing.see_logo")
@require_GET
def logo(request, key):
    """One version's logo, as its picture, for the bill page and the Workshop profile. Only a
    version of this workshop and branch is found (PROFILE-17)."""
    found = logo_of(request.workshop, request.branch, key)
    if found is None:
        raise Http404
    data, kind = found
    return HttpResponse(data, content_type=LOGO_CONTENT_TYPES[kind])


def _profile_saved(request):
    messages.success(request, _("Workshop profile saved."))
    return redirect("billing:workshop_profile")


def _profile_page(request, key, form, letterhead):
    context = {
        "key": key,
        "form": form,
        "letterhead": letterhead,
        "logo_src": logo_address(letterhead),
    }
    return render(request, "billing/workshop_profile.html", context)


def logo_address(letterhead):
    """The address of a letterhead's logo picture on a page; nothing when it has none."""
    if letterhead is None or not letterhead.has_logo:
        return ""
    return reverse("billing:logo", args=[letterhead.pk])


@page("settle_bill", "billing.settle_bill")
@require_http_methods(["GET", "POST"])
def settle(request, key, new_key):
    """Settles a job card's bill once (SETTLE-14 to SETTLE-25). The settle box sends a stamp of
    all that its bill showed (SETTLE-75). A send with a discount is answered first with the check
    (SETTLE-20), whose Settle bill button sends the same box again."""
    card = job_card(request.workshop, request.branch, key)
    # First, because the box's checks would refuse a repeat as a card already settled.
    saved = saved_bill(request.workshop, request.branch, new_key)
    if saved is not None:
        if saved.job_card_id != card.pk:
            raise Http404
        if request.method == "GET":
            return redirect("billing:bill", key=card.pk)
        # A box sent again after its bill was cancelled settles nothing (SETTLE-63).
        if saved.is_cancelled:
            return _cancelled_first(request, card, saved)
        form = SettleForm(request.POST, workshop=request.workshop, user=request.user, job_card=card)
        # Sent again the next day, a repeat is still one: its day is saved already (CHANGE-20).
        form.saved_days = (saved.date,)
        if _is_repeat(request, form, saved):
            return _settled(request, saved, card)
        return _ended(request, card)
    if request.method == "GET":
        return _bill_or_card(request, card, new_key=new_key)
    if card.has_ended:
        return _ended(request, card)
    # A box opened before a cancel of this card's bill settles nothing, whatever its key:
    # first, so a refused box is never shown again as if it were new (SETTLE-63).
    cancels = _cancels_seen(request.POST)
    if (gone := cancelled_since(request.workshop, request.branch, card, cancels)) is not None:
        return _cancelled_first(request, card, gone)

    form = SettleForm(request.POST, workshop=request.workshop, user=request.user, job_card=card)
    # Read once, and shown again with any answer, so the box that comes back sends the stamp of
    # the very bill that was judged here.
    sheet = bill_sheet(request.workshop, request.branch, card)
    seen = request.POST.get("seen", "")
    if not form.is_valid():
        # A box that comes back for a slip also says when its bill changed meanwhile, or its next
        # send would settle one that nobody was told of (SETTLE-75).
        try:
            refuse_a_changed_preview(sheet, seen)
        except PreviewChanged as changed:
            form.add_error(None, changed)
        return _not_settled(request, card, sheet, new_key, form)
    paid_on, payments = form.cleaned_data["paid_on"], form.payments()
    try:
        discount = check_settle(
            request.workshop, request.user, card, sheet, paid_on, payments, seen=seen
        )
    except ValidationError as refused:
        form.add_error(None, refused)
        return _not_settled(request, card, sheet, new_key, form)

    if discount and "checked" not in request.POST:
        check = Check(sheet.total, _labelled(payments), discount, paid_on)
        return _bill_page(request, card, sheet=sheet, new_key=new_key, form=form, check=check)
    try:
        saved = settle_bill(
            request.workshop,
            request.branch,
            key,
            new_key,
            request.user,
            paid_on=paid_on,
            payments=payments,
            seen=seen,
            cancels_seen=cancels,
        )
    except NotOpen as ended:
        return _ended(request, ended.card)
    except BillCancelled as gone:
        return _cancelled_first(request, card, gone.bill)
    except ValidationError as refused:
        form.add_error(None, refused)
    else:
        return _settled(request, saved, card)
    # Read again, so the box shows the bill as it is now.
    card = job_card(request.workshop, request.branch, key)
    sheet = bill_sheet(request.workshop, request.branch, card)
    return _not_settled(request, card, sheet, new_key, form)


def _not_settled(request, card, sheet, new_key, form):
    """A settle that was refused: the box opens again on this bill, with what was typed and why. A
    bill that comes to 0 by now has no box to say it in, nor has one whose card has an amount still
    to type, so a notice says that nothing was saved, and the page why (SETTLE-18, SETTLE-55,
    SETTLE-75)."""
    if nothing_to_settle(sheet.total) or what_stops_a_settle(request.workshop, card):
        messages.warning(request, _("Nothing was saved."))
    return _bill_page(request, card, sheet=sheet, new_key=new_key, form=form)


@page("settle_bill", "billing.settle_bill")
@require_http_methods(["GET", "POST"])
def change_payments(request, key, change_key):
    """Changes a settled bill's payments and its date paid, with the reason why (SETTLE-38,
    SETTLE-39, SETTLE-41, SETTLE-42, SETTLE-44 to SETTLE-46, SETTLE-52, SETTLE-54). The box's
    address holds the new change's key, so a double tap shows the change kept the first time.
    A send that leaves a discount is answered first with the check (SETTLE-39), whose Change
    payments button sends the box again. A send for a bill cancelled since saves nothing
    (SETTLE-63)."""
    card = job_card(request.workshop, request.branch, key)
    opened = None
    if request.method == "POST":
        # The bill the box opened on, from its hidden key: first, because the card may have a
        # new bill since, with the same payments and date (SETTLE-63).
        opened = _opened_bill(request, card)
        if opened is not None and opened.is_cancelled:
            return _cancelled_first(request, card, opened)
    settled = bill_of(request.workshop, request.branch, card)
    if settled is None:
        # Only a settled card has a bill to change; its bill page says what the card has.
        return redirect("billing:bill", key=card.pk)
    # First, because the box's checks would refuse a repeat as a bill changed since it opened.
    kept = kept_change(request.workshop, request.branch, change_key)
    if kept is not None:
        if kept.record_key != settled.pk:
            raise Http404
        if request.method == "GET":
            return redirect("billing:bill", key=card.pk)
        form = ChangePaymentsForm(
            request.POST, workshop=request.workshop, user=request.user, job_card=card, bill=settled
        )
        if form.is_valid() and is_kept_as(
            kept,
            form.opening(),
            form.cleaned_data["paid_on"],
            form.payments(),
            form.cleaned_data["reason"],
        ):
            return _changed(request, settled, card)
        return _changed_first(request, key, request.POST.get("reason", ""), BillChanged())
    if request.method == "GET":
        # The menu's Change payments row links here, so with no script the page comes with
        # its box open (docs/DESIGN.md, a card menu's row that asks first).
        return _bill_page(request, card, change_key=change_key, change_open=True)
    if opened is None or opened.pk != settled.pk:
        # A send that does not name the bill its box opened on is refused whole, as a box
        # opened on another bill (SETTLE-52): before the boxes are checked, so a box shown
        # again for a slip never takes the current bill's key (SETTLE-63).
        return _changed_first(request, key, request.POST.get("reason", ""), BillChanged())

    form = ChangePaymentsForm(
        request.POST, workshop=request.workshop, user=request.user, job_card=card, bill=settled
    )
    if not form.is_valid():
        if change_refusal(request.workshop, request.user, settled) is not None:
            # Past the edit window meanwhile, so the page has no box that could say it (SETTLE-46).
            messages.warning(request, _("Nothing was saved."))
            return _to_the_bill(request, card)
        return _bill_page(request, card, change_key=change_key, change_form=form)
    typed = {
        "bill_key": settled.pk,
        "paid_on": form.cleaned_data["paid_on"],
        "payments": form.payments(),
        "opening": form.opening(),
        "reason": form.cleaned_data["reason"],
    }
    checked = {name: value for name, value in typed.items() if name != "bill_key"}
    try:
        change = check_change(request.workshop, request.user, card, settled, **checked)
        if change.moved and change.after["discount"] and "checked" not in request.POST:
            check = Check.of_change(settled.total, change)
            return _bill_page(
                request, card, change_key=change_key, change_form=form, change_check=check
            )
        if change.moved:
            settled, change = services.change_payments(
                request.workshop, request.branch, key, change_key, request.user, **typed
            )
    except PastTheWindow:
        # The bill page says why, in place of the button (SETTLE-46).
        messages.warning(request, _("Nothing was saved."))
        return _to_the_bill(request, card)
    except BillCancelled as gone:
        return _cancelled_first(request, card, gone.bill)
    except BillChanged as changed:
        return _changed_first(request, key, form.cleaned_data["reason"], changed)
    except ValidationError as refused:
        form.add_error(None, refused)
        # Read again, so the box shows the bill as it is now.
        card = job_card(request.workshop, request.branch, key)
        return _bill_page(request, card, change_key=change_key, change_form=form)
    if change is None or change.moved:
        return _changed(request, settled, card)
    messages.info(request, _("Nothing changed, so nothing was saved."))
    return _to_the_bill(request, card)


def _is_repeat(request, form, bill):
    """Whether this settle, sent under a key used already, is a double tap: it holds just what the
    bill holds. Anything else came from an old box, like a page brought back by Back, and is never
    answered as saved (SETTLE-25)."""
    return form.is_valid() and holds(
        request.workshop, bill, form.cleaned_data["paid_on"], form.payments()
    )


def _opened_bill(request, card):
    """The bill a change box opened on, from its hidden key, cancelled or not; None when the
    send names no bill of this card (SETTLE-63)."""
    try:
        key = uuid.UUID(request.POST.get("bill_key", ""))
    except ValueError:
        return None
    return bill_by_key(request.workshop, request.branch, card, key)


@page("settle_bill", "billing.cancel_bill")
@require_http_methods(["GET", "POST"])
def cancel_bill(request, key, bill_key):
    """Cancels a bill settled by mistake, after its question, with the reason (SETTLE-56 to
    SETTLE-67). The address names the bill, so a late send never cancels the bill made after it
    (SETTLE-62). A GET shows the bill page with the question open, so it works with no script
    (SETTLE-61)."""
    card = job_card(request.workshop, request.branch, key)
    bill = bill_by_key(request.workshop, request.branch, card, bill_key)
    if bill is None:
        raise Http404
    if bill.is_cancelled:
        return _cancelled_already(request, card, bill)
    if request.method == "GET":
        return _bill_page(request, card, cancel_open=True)
    form = CancelBillForm(request.POST)
    if not form.is_valid():
        return _bill_page(request, card, cancel_form=form)
    try:
        bill, changed = services.cancel_bill(
            request.workshop,
            request.branch,
            key,
            bill_key,
            request.user,
            reason=form.cleaned_data["reason"],
        )
    except PastTheWindow:
        # The bill page says why, in place of Cancel bill (SETTLE-60).
        messages.warning(request, _("Nothing was saved."))
        return _to_the_bill(request, card)
    except ValidationError as refused:
        form.add_error(None, refused)
        return _bill_page(request, card, cancel_form=form)
    if not changed:
        return _cancelled_already(request, card, bill)
    # The card's bill is a Preview again, waiting to be settled (SETTLE-67).
    messages.success(
        request,
        _("%(number)s is cancelled. %(plate)s waits on the Completed list, to be settled again.")
        % {"number": bill.number, "plate": card.plate},
    )
    return _to_the_bill(request, card)


def _to_the_bill(request, card):
    """The job card's bill page, which still goes back to the list it was opened from, with only
    that list's own keys (PAID-11, PAID-25)."""
    back = _back_of(request, listed=True)
    return redirect(reverse("billing:bill", kwargs={"key": card.pk}) + (back.query if back else ""))


def _cancel_words(bill):
    """Who cancelled a bill and when, for the words of a send that finds it cancelled."""
    return {
        "number": bill.number,
        "who": bill.cancelled_by.shown_name(),
        "when": date_format(timezone.localtime(bill.cancelled_at), "DATETIME_FORMAT"),
    }


def _cancelled_already(request, card, bill):
    """A cancel sent again, or late: the bill is cancelled already, and nothing changes
    (SETTLE-62)."""
    messages.info(
        request,
        _("%(number)s is cancelled already, by %(who)s on %(when)s.") % _cancel_words(bill),
    )
    return _to_the_bill(request, card)


def _cancelled_first(request, card, bill):
    """A settle or a change sent for a bill cancelled since, like from a tab left open: nothing
    is saved, and the page says who cancelled it and when (SETTLE-63)."""
    messages.warning(
        request,
        _("%(number)s was cancelled by %(who)s on %(when)s, so nothing was saved.")
        % _cancel_words(bill),
    )
    return _to_the_bill(request, card)


def _bill_gone(request, card):
    """A card read as settled whose bill was cancelled at that same moment: nothing is saved,
    and the page says who cancelled it and when (SETTLE-63)."""
    gone = cancelled_since(request.workshop, request.branch, card, 0)
    if gone is None:
        return redirect("billing:bill", key=card.pk)
    return _cancelled_first(request, card, gone)


def _changed(request, settled, card):
    """The bill as changed, with its notice and its sound, for the first send and for a
    double tap alike (SETTLE-52). Back on the bill, which still goes back to its list."""
    messages.success(
        request,
        _("The payments of %(number)s are changed. The change is kept in the change history.")
        % {"number": settled.number},
    )
    return _to_the_bill(request, card)


def _changed_first(request, key, reason, changed):
    """The bill changed after this box opened: the box opens again with the bill as it is now,
    and with the reason as it was typed (SETTLE-52). Under a new key, because this one may have
    kept a change already. A bill cancelled at that same moment says so instead (SETTLE-63). Past
    the edit window the page has no box to open, so a notice says that nothing was saved
    (SETTLE-46)."""
    card = job_card(request.workshop, request.branch, key)
    settled = bill_of(request.workshop, request.branch, card)
    if settled is None:
        return _bill_gone(request, card)
    if change_refusal(request.workshop, request.user, settled) is not None:
        messages.warning(request, _("Nothing was saved."))
        return _to_the_bill(request, card)
    fresh = ChangePaymentsForm(
        initial={"reason": reason},
        workshop=request.workshop,
        user=request.user,
        job_card=card,
        bill=settled,
    )
    return _bill_page(
        request, card, change_key=uuid.uuid7(), change_form=fresh, change_problem=changed.words
    )


@dataclass(frozen=True)
class Check:
    """What the server worked out, shown before anything is saved (SETTLE-20). A change's
    check also shows what each changed figure was (SETTLE-39): each payment is its word, its
    amount and what it was, or None when it did not move."""

    total: Decimal
    payments: list
    discount: Decimal
    paid_on: datetime.date
    discount_was: Decimal | None = None
    paid_on_was: datetime.date | None = None

    @property
    def net(self):
        return net_of(self.total, self.discount)

    @property
    def net_was(self):
        return None if self.discount_was is None else net_of(self.total, self.discount_was)

    @property
    def today(self):
        return self.paid_on == timezone.localdate()

    @classmethod
    def of_change(cls, total, change):
        """The check of a change: each method paid before or after, as it will be, with what
        it was when it moved. A method left empty shows 0.00, so the sum still adds up."""
        before, after = change.before, change.after

        def was(name):
            """What a figure was, when it moved; None when it did not. A way to pay that was not
            used was 0.00, and so was a discount that there was not."""
            return None if before[name] == after[name] else (before[name] or NO_MONEY)

        payments = [
            (PaymentMethod(method).label, after[method] or NO_MONEY, was(method))
            for method in PaymentMethod.values
            if before[method] is not None or after[method] is not None
        ]
        return cls(
            total,
            payments,
            after["discount"],
            after["paid_on"],
            discount_was=was("discount"),
            paid_on_was=was("paid_on"),
        )


def _labelled(payments):
    """Each payment typed, as its method's word and its amount, in the box's order. A settle
    has nothing it was."""
    return [(PaymentMethod(method).label, amount, None) for method, amount in payments.items()]


def _cancels_seen(data):
    """How many cancelled bills of the card the settle box knew of when it opened (SETTLE-63):
    0 when the send says none, or says something that is not a count, so a send from a box
    that cannot say is refused once the card has a cancelled bill."""
    try:
        return max(int(data.get("cancels_seen", "0")), 0)
    except ValueError:
        return 0


def _settled(request, saved, card):
    """The settled bill, with its notice and its sound, for the first send and for a double
    tap alike (SETTLE-24, SETTLE-25)."""
    messages.success(
        request,
        _("%(plate)s settled. Its bill number is %(number)s.")
        % {"plate": card.plate, "number": saved.number},
    )
    return redirect("billing:bill", key=card.pk)


def _ended(request, card):
    """A send to a card that was settled, ended as No charge or cancelled first: nothing is
    saved, and the page says so, with who settled it and when (SETTLE-25, NOCHARGE-8)."""
    if not card.is_settled:
        messages.warning(request, not_open_words(card))
        return redirect("jobs:edit", key=card.pk)
    settled = bill_of(request.workshop, request.branch, card)
    if settled is None:
        # Its bill was cancelled at this same moment (SETTLE-63).
        return _bill_gone(request, card)
    messages.warning(
        request,
        _("%(who)s settled this bill on %(when)s, so nothing was saved.")
        % {
            "who": settled.settled_by.shown_name(),
            "when": date_format(timezone.localtime(settled.settled_at), "DATETIME_FORMAT"),
        },
    )
    return redirect("billing:bill", key=card.pk)


def _bill_or_card(request, card, *, new_key):
    """A cancelled or No charge card has no bill, so its bill's address opens the card
    (SETTLE-4, NOCHARGE-8). One whose bill was cancelled before it ended shows that bill's line
    alone, so the bill its Paid bills row names is still found (SETTLE-66, PAID-25)."""
    if card.has_no_bill and cancelled_since(request.workshop, request.branch, card, 0) is None:
        return redirect("jobs:edit", key=card.pk)
    return _bill_page(request, card, new_key=new_key)


def _bill_page(
    request,
    card,
    *,
    sheet=None,
    new_key=None,
    form=None,
    check=None,
    change_key=None,
    change_form=None,
    change_check=None,
    change_problem="",
    change_open=False,
    cancel_form=None,
    cancel_open=False,
):
    """The one page of a bill: a preview with its settle box, or the settled bill with its
    change box and its cancel question, or the words that say why it has none. `sheet` is the bill
    when the page just read it. change_open and cancel_open send that box open. A card's cancelled
    bills each have a line (SETTLE-66)."""
    for box in (form, change_form):
        if box is not None:
            _point_at_a_box(box)
    sheet = sheet or bill_sheet(request.workshop, request.branch, card)
    cancelled = cancelled_bills_of(request.workshop, request.branch, card)
    # A bill opened from a list goes back to it as it was left (PAID-11): a settled bill, or a
    # card whose cancelled bill keeps its row on Paid bills (PAID-25).
    back = _back_of(request, sheet.settled or bool(cancelled))
    context = {
        "card": card,
        "sheet": sheet,
        "back": back,
        "back_query": back.query if back else "",
        "check": check,
        "change_check": change_check,
        "change_open": change_open,
        "cancel_open": cancel_open,
        "cancelled_bills": cancelled,
        # A completed card's bill lights the Completed tab, as its job card does (JOB-63).
        "own_tab": own_tab_of(card),
        # The PDF's name, for Share's file, which an iPhone saves under it (PRINT-4, PRINT-8).
        "pdf_name": f"{file_name(sheet, card)}.pdf",
        "whatsapp_url": _whatsapp_of(request, card),
        "logo_src": logo_address(sheet.letterhead),
    }
    if sheet.settled:
        context |= _settled_parts(
            request, card, sheet.bill, change_form, change_problem, cancel_form
        )
        context["change_key"] = change_key or uuid.uuid7()
    else:
        context |= _settle_parts(request, card, sheet, new_key or uuid.uuid7(), form)
    return render(request, "billing/bill.html", context)


def _point_at_a_box(form):
    """A settle or change box that comes back refused gives the keyboard to its first wrong box,
    never to Close (docs/DESIGN.md, Components). When the payments are wrong together, that is the
    first money box this person typed in, or the first one when all are empty."""
    point_at_the_problem(form)
    if form.non_field_errors() and not any(box in form.errors for box in form.fields):
        methods = PaymentMethod.values
        typed = [box for box in methods if box in form.changed_data and form[box].value()]
        form.fields[(typed or methods)[0]].widget.attrs["autofocus"] = True


def _whatsapp_of(request, card):
    """The customer's own WhatsApp chat, for the roles that may open it (PRINT-9): "" when the
    card has no customer, or a number that is not an Indian mobile."""
    if not request.user.has_perm("billing.open_whatsapp_chat") or card.customer is None:
        return ""
    return whatsapp_chat_url(card.customer.contact_number)


def _settle_parts(request, card, sheet, new_key, form):
    """What a preview offers: its settle box, for the roles that settle."""
    offered = not card.has_ended and request.user.has_perm("billing.settle_bill")
    # A bill of 0.00 is never settled, so it offers no box that could only be refused; the
    # page says why instead (SETTLE-18, ROLE-12).
    nothing = offered and nothing_to_settle(sheet.total)
    was_sent = form is not None
    if not offered or nothing:
        form = None
    elif form is None:
        form = SettleForm(workshop=request.workshop, user=request.user, job_card=card)
    found = unfilled(request.workshop, card) if form is not None else []
    stops = [thing for thing in found if thing.stops]
    return {
        "new_key": new_key,
        "form": form,
        # What stops the settle is named first, with no way on, and then there is no box to open:
        # it could only be refused (SETTLE-55, SETTLE-72). A send that was refused for it opens the
        # card that names it at once.
        "stops": stops,
        "looks": [thing for thing in found if not thing.stops],
        "stops_open": bool(stops) and was_sent,
        "nothing_to_bill": NOTHING_TO_BILL if nothing else "",
        "off_the_bill": None if card.has_ended else off_the_bill(request.workshop, card),
    }


def _settled_parts(request, card, settled, change_form, change_problem, cancel_form):
    """What a settled bill offers who may change it now: its change box to the roles that settle
    (SETTLE-38), and its cancel question to the roles that cancel (SETTLE-60, SETTLE-61). For
    Office past the edit window, the words that say why not, in place of both (SETTLE-46,
    ROLE-12); and for Office on a bill of a day too far back, in place of Cancel bill alone."""
    may_change = request.user.has_perm("billing.settle_bill")
    may_cancel = request.user.has_perm("billing.cancel_bill")
    if not (may_change or may_cancel):
        return {}
    own_limits = limits(request.workshop)
    late = change_refusal(request.workshop, request.user, settled, own_limits)
    if late is not None:
        return {"refusal": late}
    parts = {}
    if may_change:
        parts["change_form"] = change_form or ChangePaymentsForm(
            workshop=request.workshop, user=request.user, job_card=card, bill=settled
        )
        parts["change_problem"] = change_problem
    if may_cancel:
        too_far_back = cancel_refusal(request.workshop, request.user, settled, own_limits)
        if too_far_back is not None:
            parts["refusal"] = too_far_back
        else:
            parts["cancel_form"] = cancel_form or CancelBillForm()
    return parts
